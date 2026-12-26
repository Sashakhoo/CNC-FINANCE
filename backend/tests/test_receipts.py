"""Receipt vault: Telegram photo/PDF -> confirm -> stored original -> export."""
import csv
import io
import secrets
import zipfile

import pytest
from fastapi.testclient import TestClient

import auth
import gemini_parser
import main
import receipts
import storage

PW = secrets.token_urlsafe(12)
JPG = b"\xff\xd8\xff\xe0" + b"photo"
PDF = b"%PDF-1.4\nreceipt"
CHAT = 42


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        for name, role in (("rboss", "director"), ("rstaff", "admin"), ("rviewer", "viewer")):
            salt, h = auth.hash_new(PW)
            storage.create_user(name, salt, h, role)
        yield c


@pytest.fixture
def bot(client, monkeypatch):
    """Drives the webhook with Telegram and Gemini faked."""
    class Bot:
        sent, file, n = [], JPG, 0
        parsed = {"date": "2031-03-05", "type": "out", "category": "Supplies", "amount": 88.5,
                  "payer_or_payee": "Popular", "description": "=Whiteboard markers"}

        def send(self, **msg):
            Bot.n += 1
            r = client.post("/telegram/webhook", json={"message": {
                "message_id": Bot.n, "chat": {"id": CHAT}, "from": {"id": 1}, **msg}})
            assert r.status_code == 200
            return f"{CHAT}:{Bot.n}"

        def tap(self, data):
            r = client.post("/telegram/webhook", json={"callback_query": {
                "id": "x", "from": {"id": 1}, "message": {"chat": {"id": CHAT}}, "data": data}})
            assert r.status_code == 200

    b = Bot()
    b.sent = []

    async def send_message(chat_id, text, reply_markup=None):
        b.sent.append((text, reply_markup))

    async def answer(*a, **k):
        pass

    async def get_file(file_id):
        return b.file, "x"

    async def parse(data, mime, caption, today):
        b.mime = mime
        return dict(b.parsed)

    monkeypatch.setattr(main, "tg_send_message", send_message)
    monkeypatch.setattr(main, "tg_answer_callback", answer)
    monkeypatch.setattr(main, "tg_get_file_bytes", get_file)
    monkeypatch.setattr(gemini_parser, "parse_image", parse)
    monkeypatch.setattr(main, "TELEGRAM_WEBHOOK_SECRET", "")
    monkeypatch.setattr(main, "ALLOWED_USER_IDS", set())
    return b


def login(client, name):
    client.cookies.clear()
    assert client.post("/api/login", json={"username": name, "password": PW}).status_code == 200


def newest_tx():
    return max(storage.list_transactions(), key=lambda t: t["id"])


def test_photo_is_kept_and_viewable(client, bot):
    key = bot.send(photo=[{"file_id": "s"}, {"file_id": "l"}])
    bot.tap(f"confirm:{key}")
    tx = newest_tx()
    assert tx["amount"] == 88.5
    [rid] = receipts.by_transaction()[tx["id"]]
    login(client, "rboss")
    r = client.get(f"/api/receipts/{rid}")
    assert r.content == JPG and r.headers["content-type"] == "image/jpeg"
    assert client.get("/api/state").json()["receipts"][str(tx["id"])] == [rid]


def test_pdf_survives_restart_and_double_tap(bot):
    bot.file = PDF
    key = bot.send(document={"file_id": "d", "mime_type": "image/png"})
    assert bot.mime == "application/pdf"      # from contents, not the claim
    main.PENDING.clear()                      # restart
    before = len(storage.list_transactions())
    bot.tap(f"confirm:{key}")
    bot.tap(f"confirm:{key}")
    assert len(storage.list_transactions()) == before + 1
    assert len(receipts.by_transaction()[newest_tx()["id"]]) == 1


def test_cancel_removes_file(bot):
    bot.file = JPG + b"cancel"
    key = bot.send(photo=[{"file_id": "l"}])
    with storage.get_conn() as c:
        fk = c.execute("SELECT file_key FROM receipts WHERE pending_key=?", (key,)).fetchone()[0]
    bot.tap(f"cancel:{key}")
    import os
    assert not os.path.exists(receipts._path(fk))


def test_duplicate_warning(bot):
    bot.file = JPG + b"dup"
    bot.tap("confirm:" + bot.send(photo=[{"file_id": "l"}]))
    bot.send(photo=[{"file_id": "l"}])
    assert "already sent this file" in bot.sent[-1][0]


def test_bad_file_rejected(bot):
    bot.file = b"<svg onload=alert(1)>"
    bot.send(document={"file_id": "d"})
    assert "Nothing was saved" in bot.sent[-1][0]


def test_attach_by_caption_missing_and_undo(bot):
    tid = storage.insert_transaction("2032-01-02", "Hall <A>", "out", "Rental", 500)
    storage.insert_transaction("2032-01-03", "Drawings", "out", "Owner Withdrawal", 900)
    bot.send(text="/receipts 2032")
    assert "1 expense(s)" in bot.sent[-1][0] and f"#{tid}" in bot.sent[-1][0] and "&lt;A&gt;" in bot.sent[-1][0]
    bot.send(photo=[{"file_id": "l"}], caption=f"#{tid}")
    assert receipts.missing(2032) == []
    bot.tap(bot.sent[-1][1]["inline_keyboard"][0][0]["callback_data"])
    assert len(receipts.missing(2032)) == 1
    bot.send(photo=[{"file_id": "l"}], caption="#99999999")
    assert "no entry" in bot.sent[-1][0]


def test_upload_export_and_permissions(client):
    tid = storage.insert_transaction("2033-04-05", "=cmd()", "out", "Supplies", 12)
    gone = storage.insert_transaction("2033-04-06", "No receipt", "out", "Supplies", 13)
    login(client, "rstaff")
    assert client.post(f"/api/transactions/{tid}/receipts", content=PDF).status_code == 403
    assert client.get("/api/receipts/export?year=2033").status_code == 403
    login(client, "rboss")
    assert client.post(f"/api/transactions/{tid}/receipts", content=b"hello").status_code == 422
    rid = client.post(f"/api/transactions/{tid}/receipts", content=PDF).json()["id"]
    r = client.get("/api/receipts/export?year=2033")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.read(f"receipts/2033-04-05_{tid}_1.pdf") == PDF
    rows = {x["ID"]: x for x in csv.DictReader(io.StringIO(z.read("index.csv").decode("utf-8-sig")))}
    assert rows[str(tid)]["Description"] == "'=cmd()" and rows[str(gone)]["Receipt"] == "MISSING"
    for name in ("rstaff", "rviewer"):      # the ledger is director-only
        login(client, name)
        assert client.get(f"/api/receipts/{rid}").status_code == 403
    client.cookies.clear()
    assert client.get(f"/api/receipts/{rid}").status_code == 401


def test_companies_do_not_mix(client):
    with storage.use_company("cts"):
        tid = storage.insert_transaction("2034-01-01", "Second company", "out", "Supplies", 5)
    login(client, "rboss")
    rid = client.post(f"/api/transactions/{tid}/receipts?co=cts", content=PDF).json()["id"]
    assert client.get(f"/api/receipts/{rid}?co=cts").content == PDF
    with storage.use_company("cts"):
        rec = receipts.get(rid)
        assert "company-cts" in receipts._path(rec["file_key"])
    with pytest.raises(receipts.ReceiptError):
        receipts.read(rec)                  # the main company can't reach the file
    main_zip = zipfile.ZipFile(io.BytesIO(client.get("/api/receipts/export?year=2034").content))
    assert main_zip.namelist() == ["index.csv"]
