"""
Receipt vault: the original receipt (photo or PDF) kept against its ledger
transaction. The Income Tax Act requires business records for 7 years.

A file sent to the Telegram bot is saved straight away with a `pending_key`
and the parsed fields, then linked to the transaction on Confirm, so a
restart between the two loses nothing. Files live beside the database (the
same persistent volume in production) under random server-generated names,
with a folder per company because each company has its own database.

Deleting a transaction does NOT delete its receipt: the file and its row
stay on disk, they just stop being listed.
"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import zipfile

import storage

MAX_BYTES = 20 * 1024 * 1024  # Telegram's own bot download limit
MIME = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png",
        "webp": "image/webp", "heic": "image/heic"}
_KEY_RE = re.compile(r"^[a-f0-9]{32}\.(pdf|jpg|png|webp|heic)$")

# Cash-out categories with no supplier receipt to collect.
NO_RECEIPT_NEEDED = {"Owner Withdrawal", "Bank Charges", "Loan Interest", *storage.LOAN_CODES}


class ReceiptError(Exception):
    """Message is safe to show to the user."""


def init_db():
    with storage.get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_id INTEGER,
            pending_key TEXT UNIQUE,
            parsed TEXT,
            file_key TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_receipts_tx ON receipts(tx_id);
        """)


# --- files -----------------------------------------------------------------

def sniff(data: bytes) -> str | None:
    """File type from its contents, never from the name or claimed type."""
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1"):
        return "heic"
    return None


def check(data: bytes) -> str:
    """Returns the extension, or raises ReceiptError."""
    if len(data) > MAX_BYTES:
        raise ReceiptError("That file is over 20 MB.")
    ext = sniff(data)
    if not ext:
        raise ReceiptError("Only PDF, JPG, PNG, WEBP and HEIC files can be saved as receipts.")
    return ext


def _path(file_key: str) -> str:
    if not _KEY_RE.match(file_key or ""):
        raise ReceiptError("Invalid receipt file.")
    root = os.path.join(os.path.dirname(os.path.abspath(storage.DB_PATH)), "receipt_files")
    if storage.current_company() != storage.MAIN_COMPANY:
        root = os.path.join(root, f"company-{storage.current_company()}")
    return os.path.join(root, file_key[:2], file_key)


def _write(data: bytes, ext: str) -> str:
    file_key = f"{secrets.token_hex(16)}.{ext}"
    path = _path(file_key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return file_key


def read(rec: dict) -> tuple[bytes, str]:
    """(bytes, mime type)"""
    try:
        with open(_path(rec["file_key"]), "rb") as f:
            return f.read(), MIME[rec["file_key"].rsplit(".", 1)[1]]
    except FileNotFoundError:
        raise ReceiptError("The receipt file is missing from storage.")


# --- records ---------------------------------------------------------------

def _insert(data: bytes, tx_id=None, pending_key=None, parsed=None) -> int:
    file_key = _write(data, check(data))
    with storage.get_conn() as conn:
        return conn.execute(
            "INSERT INTO receipts(tx_id, pending_key, parsed, file_key, sha256, size) VALUES (?, ?, ?, ?, ?, ?)",
            (tx_id, pending_key, json.dumps(parsed) if parsed else None, file_key,
             hashlib.sha256(data).hexdigest(), len(data)),
        ).lastrowid


def attach(tx_id: int, data: bytes) -> int:
    return _insert(data, tx_id=tx_id)


def save_pending(pending_key: str, data: bytes, parsed: dict) -> int:
    discard_pending(pending_key)  # Telegram redelivers a webhook it thinks failed
    return _insert(data, pending_key=pending_key, parsed=parsed)


def claim_pending(pending_key: str) -> dict | None:
    """Takes the pending receipt, once: a second tap on Confirm gets None."""
    with storage.get_conn() as conn:
        r = conn.execute("SELECT * FROM receipts WHERE pending_key = ?", (pending_key,)).fetchone()
        if not r:
            return None
        cur = conn.execute("UPDATE receipts SET pending_key = NULL WHERE id = ? AND pending_key = ?",
                           (r["id"], pending_key))
        if not cur.rowcount:
            return None
        return {**dict(r), "parsed": json.loads(r["parsed"]) if r["parsed"] else None}


def link(rid: int, tx_id: int):
    with storage.get_conn() as conn:
        conn.execute("UPDATE receipts SET tx_id = ?, parsed = NULL WHERE id = ?", (tx_id, rid))


def get(rid: int) -> dict | None:
    with storage.get_conn() as conn:
        r = conn.execute("SELECT * FROM receipts WHERE id = ?", (rid,)).fetchone()
        return dict(r) if r else None


def delete(rid: int):
    rec = get(rid)
    if not rec:
        return
    with storage.get_conn() as conn:
        conn.execute("DELETE FROM receipts WHERE id = ?", (rid,))
    try:
        os.remove(_path(rec["file_key"]))
    except FileNotFoundError:
        pass


def discard_pending(pending_key: str):
    rec = claim_pending(pending_key)
    if rec:
        delete(rec["id"])


def find_duplicate(data: bytes) -> dict | None:
    """The live transaction this exact file is already attached to, if any."""
    with storage.get_conn() as conn:
        r = conn.execute(
            "SELECT t.* FROM receipts r JOIN transactions t ON t.id = r.tx_id WHERE r.sha256 = ? LIMIT 1",
            (hashlib.sha256(data).hexdigest(),)).fetchone()
        return dict(r) if r else None


def by_transaction() -> dict:
    """{tx_id: [receipt id, ...]}"""
    out: dict = {}
    with storage.get_conn() as conn:
        for r in conn.execute("SELECT id, tx_id FROM receipts WHERE tx_id IS NOT NULL ORDER BY id"):
            out.setdefault(r["tx_id"], []).append(r["id"])
    return out


def _needs_receipt(tx: dict) -> bool:
    return tx["type"] == "out" and tx["category"] not in NO_RECEIPT_NEEDED


def missing(year: int) -> list:
    """Cash-out entries in `year` with no receipt attached, newest first."""
    have = by_transaction()
    return [t for t in storage.list_transactions()
            if str(t["date"]).startswith(str(year)) and _needs_receipt(t) and t["id"] not in have]


# --- yearly export ---------------------------------------------------------

def _cell(v) -> str:
    """Stops a spreadsheet running text such as "=..." as a formula."""
    s = str(v or "")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def write_zip(year: int, fileobj):
    """Every receipt for `year`, plus index.csv listing all transactions
    and which cash-out entries still have no receipt."""
    have = by_transaction()
    rows = io.StringIO()
    w = csv.writer(rows)
    w.writerow(["ID", "Date", "Type", "Category", "Description", "Payer/Payee", "Amount (RM)", "Receipt"])
    with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_STORED) as z:
        txs = [t for t in storage.list_transactions() if str(t["date"]).startswith(str(year))]
        for t in reversed(txs):
            names = []
            for n, rid in enumerate(have.get(t["id"], []), 1):
                rec = get(rid)
                date = re.sub(r"[^0-9-]", "", str(t["date"]))
                name = f"receipts/{date}_{t['id']}_{n}.{rec['file_key'].rsplit('.', 1)[1]}"
                try:
                    z.writestr(name, read(rec)[0])
                    names.append(name)
                except ReceiptError:
                    names.append("FILE LOST FROM STORAGE")
            status = "; ".join(names) or ("MISSING" if _needs_receipt(t) else "")
            w.writerow([t["id"], t["date"], "Cash in" if t["type"] == "in" else "Cash out", _cell(t["category"]),
                        _cell(t["description"]), _cell(t["payer_payee"]), f"{float(t['amount']):.2f}", status])
        z.writestr("index.csv", "\ufeff" + rows.getvalue())  # BOM so Excel reads UTF-8
