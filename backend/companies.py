"""
The companies this app keeps books for.

Each company has its own SQLite file (see storage.current_company), so
invoices, cash, numbering, quotations and stamped documents never mix. Sign-in
accounts, which accounts may open which company, and the letterhead details
below live in the main database.

The first company (storage.MAIN_COMPANY) is the original one: the Telegram
bot, the LMS, the Sales CRM and HRDC quotations only ever use it.
"""
import base64
import json
from datetime import datetime, timezone

import pdf_generator as _pg
import storage

# Defaults from each company's SSM registration. A director can change them on
# the Company page; changes are saved in the `companies` table.
_PHONE, _EMAIL = _pg.BUSINESS_CONTACT.split(" • ")
DEFAULTS = {
    "cnc": {
        "short_name": "Code N Code Solution",
        "name": _pg.BUSINESS_NAME,
        "reg_no": _pg.BUSINESS_REG_NO,
        "business_type": "Sole Proprietorship",
        "nature": "Education in Computer Knowledge",
        "address": "\n".join(_pg.BUSINESS_ADDRESS),
        "phone": _PHONE,
        "email": _EMAIL,
        "website": _pg.BUSINESS_SITE,
        "bank_name": _pg.BANK["Bank"],
        "bank_account_name": _pg.BANK["Account Name"],
        "bank_account_no": _pg.BANK["Account No."],
        "commenced": "2026-03-14", "registered": "2026-03-16", "expires": "2027-03-15",
        "partners": [],
    },
    "cts": {
        "short_name": "CNC Technology and Solution",
        "name": "CNC TECHNOLOGY AND SOLUTION",
        "reg_no": "202603331631 (003918079-P)",
        "business_type": "Partnership",
        "nature": "AI and IT consultancy, software development, automation and technology training",
        "address": "1st Floor - Room 10, 117\nJalan Mutiara Emas 10/19\nTaman Mount Austin\n"
                   "81100 Johor Bahru\nJohor Darul Ta'zim, Malaysia",
        "phone": "01131652854",
        "email": "",
        "website": "",
        "bank_name": "", "bank_account_name": "", "bank_account_no": "",
        "commenced": "2026-12-15", "registered": "2026-12-16", "expires": "2027-12-15",
        "partners": [{"name": "Natasya Izzaty Khoo", "share": 50}, {"name": "Khor Yee Ran", "share": 50}],
    },
}


def init_db():
    with storage.get_conn(main=True) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS companies (
            key TEXT PRIMARY KEY,
            details_json TEXT NOT NULL DEFAULT '{}',
            logo BLOB,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS company_access (
            user_id INTEGER NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            PRIMARY KEY (user_id, company)
        );
        """)


def is_main() -> bool:
    return storage.current_company() == storage.MAIN_COMPANY


def profile(key: str = None) -> dict:
    key = key or storage.current_company()
    out = {**DEFAULTS[key], "key": key}
    with storage.get_conn(main=True) as conn:
        r = conn.execute("SELECT details_json, logo IS NOT NULL AS has_logo FROM companies WHERE key = ?",
                         (key,)).fetchone()
    if r:
        out.update(json.loads(r["details_json"] or "{}"))
    out["has_logo"] = bool(r and r["has_logo"])
    out["is_main"] = key == storage.MAIN_COMPANY
    out["is_partnership"] = out["business_type"].strip().lower() == "partnership"
    # Mixed case for headings, but never a nickname on a document.
    same = out["short_name"].strip().upper() == out["name"].strip().upper()
    out["document_name"] = out["short_name"] if same else out["name"]
    return out


def _upsert(column: str, value):
    now = datetime.now(timezone.utc).isoformat()
    with storage.get_conn(main=True) as conn:
        conn.execute(f"INSERT INTO companies(key, {column}, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE "
                     f"SET {column} = excluded.{column}, updated_at = excluded.updated_at",
                     (storage.current_company(), value, now))


def save_profile(values: dict) -> dict:
    current = profile()
    _upsert("details_json", json.dumps({k: values.get(k, current[k]) for k in DEFAULTS[current["key"]]}))
    return profile()


def save_logo(png: bytes | None):
    _upsert("logo", png)


def logo_uri() -> str:
    """The uploaded logo, or the codencode wordmark until there is one."""
    with storage.get_conn(main=True) as conn:
        r = conn.execute("SELECT logo FROM companies WHERE key = ?", (storage.current_company(),)).fetchone()
    if r and r["logo"]:
        return "data:image/png;base64," + base64.b64encode(r["logo"]).decode("ascii")
    return _pg.LOGO_URI


# --- who may open which company -------------------------------------------

def roles_for(user: dict) -> dict:
    """{company key: role} for the companies this account may open. The same
    person can be an admin in one company and a director in another. Without
    rows of its own, a director is one everywhere, and anyone else has their
    role in the main company only."""
    with storage.get_conn(main=True) as conn:
        rows = {r["company"]: r["role"] for r in conn.execute(
            "SELECT company, role FROM company_access WHERE user_id = ?", (user["id"],))}
    if rows:
        return {k: rows[k] for k in storage.COMPANY_KEYS if k in rows}
    keys = storage.COMPANY_KEYS if user["role"] == "director" else (storage.MAIN_COMPANY,)
    return {k: user["role"] for k in keys}


def manages_accounts(roles: dict) -> bool:
    """Only a director of every company: anyone less could give themselves the rest."""
    return all(roles.get(k) == "director" for k in storage.COMPANY_KEYS)


def set_roles(user_id: int, roles: dict):
    with storage.get_conn(main=True) as conn:
        conn.execute("DELETE FROM company_access WHERE user_id = ?", (user_id,))
        conn.executemany("INSERT INTO company_access(user_id, company, role) VALUES (?, ?, ?)",
                         [(user_id, k, roles[k]) for k in storage.COMPANY_KEYS if k in roles])
    # The account's own role is what it is in the main company, or the first it has.
    storage.update_user(user_id, role=next(roles[k] for k in storage.COMPANY_KEYS if k in roles))
