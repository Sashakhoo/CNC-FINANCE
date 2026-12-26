"""
CNC Finance Telegram bot — send a message or a receipt photo, confirm what got
parsed, and it logs the transaction plus generates the matching PDF
(Receipt for cash in, Payment Voucher for cash out, Cash Voucher on
request) straight back into the chat.

Deploy: same GitHub + Railway pipeline as your other bots. Set the env
vars from .env.example in Railway's dashboard, then run the /set-webhook
step described in README.md once after deploying.
"""
import asyncio
import os
import re
from html import escape
from datetime import date as _date, datetime as _datetime

import pathlib

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import storage
import seed
import migrations
import auth
import companies
import gemini_parser
import pdf_generator
import lms_sync
import receipts
import borang_b
import reminders
import stamp_store
import stamp_api
import quote_store
import quote_api
from api import router as api_router

FRONTEND_DIR = pathlib.Path(__file__).resolve().parent.parent / "frontend"

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
TELEGRAM_FILE_API = f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}"
TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
ALLOWED_USER_IDS = {
    int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").split(",") if x.strip()
}

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


# --- which company a request is for ----------------------------------------
class CompanyMiddleware:
    """`?co=<key>` picks the company; without it, the main one. This only
    selects the books: auth.require_auth checks the account may open them."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        key = Request(scope).query_params.get("co") or storage.MAIN_COMPANY
        if key not in storage.COMPANY_KEYS:
            if scope["path"].startswith("/api/"):
                return await JSONResponse({"detail": "Unknown company"}, status_code=404)(scope, receive, send)
            key = storage.MAIN_COMPANY
        with storage.use_company(key):
            await self.app(scope, receive, send)


app.add_middleware(CompanyMiddleware)


# --- security headers ------------------------------------------------------
@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    # The dashboard is a single self-contained file plus Google Fonts.
    resp.headers.setdefault("Content-Security-Policy", (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline'; "
        "worker-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ))
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    if proto == "https":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp

# In-memory "pending confirmation" store: message_id -> parsed transaction.
# Fine for a single-instance deploy; move to Redis/DB if you scale to
# multiple workers or want pending items to survive a restart.
PENDING = {}

# Same idea, separate store, for /student registrations pending confirmation
# before they're pushed to the LMS (kept apart from PENDING/transactions so
# the confirm/cancel callback_data prefixes can never collide).
PENDING_STUDENTS = {}


@app.on_event("startup")
def on_startup():
    storage.init_db()
    companies.init_db()
    quote_store.init_db()
    receipts.init_db()
    borang_b.init_db()
    reminders.init_db()
    auth.seed_users()
    if seed.seed_if_empty():
        print("Seeded historical ledger (Apr-Aug 2026) into an empty database.")
    migrations.run_migrations()
    stamp_store.init_db()
    stamp_api.seed_defaults()
    # The other companies: the same tables in their own file. No historical
    # ledger, no one-off corrections, no main-company chop or catalogue.
    for key in storage.COMPANY_KEYS:
        if key != storage.MAIN_COMPANY:
            with storage.use_company(key):
                storage.init_db()
                quote_store.init_db()
                receipts.init_db()
                borang_b.init_db()
                stamp_store.init_db()
                stamp_api.seed_defaults()


async def _reminder_loop():
    while True:
        try:
            await reminders.run(tg_send_message, ALLOWED_USER_IDS)
        except Exception as e:
            print(f"reminder check failed: {type(e).__name__}")
        await asyncio.sleep(15 * 60)


@app.on_event("startup")
async def start_reminders():
    if not TELEGRAM_TOKEN:
        return
    if not ALLOWED_USER_IDS:
        print("Tax reminders are off: set ALLOWED_USER_IDS so the bot knows who to remind.")
        return
    app.state.reminders = asyncio.create_task(_reminder_loop())    # keep a reference, or it can be collected


app.include_router(api_router)
app.include_router(stamp_api.router)
app.include_router(quote_api.router)


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return FileResponse(FRONTEND_DIR / "dashboard.html")


# --- Document Centre -------------------------------------------------------

@app.get("/document-centre", response_class=HTMLResponse)
def document_centre(request: Request):
    if not auth.is_authed(request):
        return RedirectResponse("/", status_code=302)
    return FileResponse(FRONTEND_DIR / "document-centre.html", headers={"Cache-Control": "no-store"})


@app.get("/quotations", response_class=HTMLResponse)
def quotations_page(request: Request):
    if not auth.is_authed(request):
        return RedirectResponse("/", status_code=302)
    return FileResponse(FRONTEND_DIR / "quotations.html", headers={"Cache-Control": "no-store"})


# Public: anyone holding a stamped document can check it. No login.
@app.get("/verify", response_class=HTMLResponse)
@app.get("/verify/{document_id}", response_class=HTMLResponse)
def verify_page(document_id: str = ""):
    return FileResponse(FRONTEND_DIR / "verify.html", headers={"Cache-Control": "no-store"})


# Public: a person asked to sign opens their private link here. No login.
@app.get("/sign/{token}", response_class=HTMLResponse)
def sign_page(token: str):
    return FileResponse(FRONTEND_DIR / "sign.html", headers={"Cache-Control": "no-store",
                                                             "Referrer-Policy": "no-referrer"})


@app.get("/favicon.ico")
def favicon():
    return FileResponse(FRONTEND_DIR / "assets" / "favicon.ico")


# --- Telegram helpers -------------------------------------------------------

async def tg_send_message(chat_id, text, reply_markup=None):
    async with httpx.AsyncClient(timeout=20) as client:
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        r = await client.post(f"{TELEGRAM_API}/sendMessage", json=payload)
        return r.json()


async def tg_send_document(chat_id, filename, file_bytes, caption=None):
    async with httpx.AsyncClient(timeout=30) as client:
        files = {"document": (filename, file_bytes, "application/pdf")}
        data = {"chat_id": chat_id}
        if caption:
            data["caption"] = caption
        await client.post(f"{TELEGRAM_API}/sendDocument", data=data, files=files)


async def tg_answer_callback(callback_id, text=None):
    async with httpx.AsyncClient(timeout=20) as client:
        payload = {"callback_query_id": callback_id}
        if text:
            payload["text"] = text
        await client.post(f"{TELEGRAM_API}/answerCallbackQuery", json=payload)


async def tg_get_file_bytes(file_id):
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(f"{TELEGRAM_API}/getFile", params={"file_id": file_id})
        file_path = r.json()["result"]["file_path"]
        r2 = await client.get(f"{TELEGRAM_FILE_API}/{file_path}")
        return r2.content, file_path


def confirm_keyboard(pending_key):
    return {
        "inline_keyboard": [[
            {"text": "✅ Confirm", "callback_data": f"confirm:{pending_key}"},
            {"text": "❌ Cancel", "callback_data": f"cancel:{pending_key}"},
        ]]
    }


def document_keyboard(tx_id, tx_type):
    if tx_type == "in":
        return {"inline_keyboard": [[
            {"text": "🧾 Receipt", "callback_data": f"doc:receipt:{tx_id}"},
            {"text": "📗 Cash Voucher", "callback_data": f"doc:cash:{tx_id}"},
        ]]}
    return {"inline_keyboard": [[
        {"text": "📕 Payment Voucher", "callback_data": f"doc:payment:{tx_id}"},
    ]]}


def format_pending_summary(parsed):
    arrow = "IN ⬆️" if parsed["type"] == "in" else "OUT ⬇️"
    return (
        f"<b>{arrow}</b>  RM {parsed['amount']:,.2f}\n"
        f"📅 {parsed['date']}\n"
        f"🏷 {parsed['category']}\n"
        f"👤 {parsed.get('payer_or_payee') or '—'}\n"
        f"📝 {parsed['description']}\n\n"
        f"Log this?"
    )


def format_missing_receipts(year: int) -> str:
    rows = receipts.missing(year)
    if not rows:
        return f"✅ Every {year} expense that needs a receipt has one."
    lines = [f"<b>#{t['id']}</b> {t['date']} · RM {t['amount']:,.2f} · {escape(t['description'][:60])}" for t in rows[:15]]
    more = f"\n…and {len(rows) - 15} more (see the dashboard)" if len(rows) > 15 else ""
    return (f"📎 <b>{len(rows)} expense(s) in {year} have no receipt</b> "
            f"(RM {sum(t['amount'] for t in rows):,.2f})\n\n" + "\n".join(lines) + more +
            f"\n\nSend the photo or PDF with the number as the caption, e.g. <code>#{rows[0]['id']}</code>")


def reminder_command(text: str) -> str:
    command, *args = text.split()
    command, arg = command.split("@")[0], (args[0].lower() if args else "")
    today = _datetime.now(reminders.TZ).date()
    if command == "/cp500":
        if arg not in ("on", "off"):
            return "Send <code>/cp500 on</code> if LHDN sent you a CP500 notice, or <code>/cp500 off</code> to stop."
        reminders.set_cp500(arg == "on")
        return f"CP500 reminders are {arg}.\n\n" + reminders.overview(today)
    if command == "/renewal":
        # The name may have spaces; the last word is the date or "off".
        name, when = " ".join(args[:-1])[:80], args[-1].lower() if args else ""
        if name and when == "off":
            found = reminders.remove_renewal(name)
            return f"Removed {escape(name)}." if found else f"{escape(name)} isn't on the list. Send <code>/deadlines</code> to see it."
        try:
            expires = _date.fromisoformat(when)
        except ValueError:
            expires = None
        if not name or not expires or expires < today:
            return ("Send a name and its coming expiry date, e.g. <code>/renewal codencode.my 2029-11-11</code>, "
                    "or <code>/renewal codencode.my off</code> to stop.")
        reminders.set_renewal(name, expires)
        return f"✅ I'll remind you before {escape(name)} expires on {expires.day} {expires:%B %Y}."
    if command == "/filed":
        form, args = ("P", args[1:]) if arg == "p" else ("B", args)
        arg = args[0].lower() if args else ""
        if not re.fullmatch(r"20\d\d", arg) or int(arg) > today.year:
            return f"Send the year you filed for, e.g. <code>/filed {today.year - 1}</code>."
        undo = len(args) > 1 and args[1].lower() == "undo"
        reminders.set_filed(int(arg), not undo, form)
        typed = f"p {arg}" if form == "P" else arg
        return (f"Borang {form} reminders for {arg} are back on." if undo else
                f"✅ Borang {form} for {arg} marked as filed. No more reminders for it.\n"
                f"Keep the acknowledgement and all receipts for 7 years.\n"
                f"Sent by mistake? <code>/filed {typed} undo</code>")
    return reminders.overview(today)


async def attach_to_existing(chat_id, tx_id: int, data: bytes):
    tx = storage.get_transaction(tx_id)
    if not tx:
        await tg_send_message(chat_id, f"There's no entry #{tx_id}, so I didn't save that. Send /receipts to see the numbers.")
        return
    rid = receipts.attach(tx_id, data)
    await tg_send_message(
        chat_id,
        f"📎 Receipt saved to <b>#{tx_id}</b>\n{tx['date']} · RM {tx['amount']:,.2f}\n{escape(tx['description'])}",
        reply_markup={"inline_keyboard": [[{"text": "↩️ Wrong entry, remove", "callback_data": f"runlink:{rid}"}]]},
    )


def is_allowed(user_id):
    return not ALLOWED_USER_IDS or user_id in ALLOWED_USER_IDS


def _safe_float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_doc_fields(body: str) -> dict:
    """Parses the multi-line /invoice and /quote field format:
        Contact: Name        (or "Name:")
        Email: optional
        Phone: optional
        Due: YYYY-MM-DD      (or "Valid:" for /quote) — optional
        Discount: 10
        Remarks: free text
        Item: description, qty, unit price   (repeatable — or "Course:")
    """
    fields = {"items": []}
    for line in body.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key in ("item", "course"):
            # Split from the right so a description containing its own
            # commas (e.g. "Claude - Chat, Code & Cowork") isn't broken up —
            # only the trailing qty and unit price are peeled off.
            parts = [p.strip() for p in value.rsplit(",", 2)]
            try:
                price = float(parts[-1]) if len(parts) >= 3 else 0.0
            except ValueError:
                price = 0.0
            try:
                qty = float(parts[-2]) if len(parts) >= 2 else 1.0
            except ValueError:
                qty = 1.0
            desc = parts[0] if len(parts) >= 3 else value
            if not desc:
                continue
            fields["items"].append({"description": desc, "qty": qty, "unit_price": price})
        elif key == "discount":
            try:
                fields["discount"] = float(value.replace("%", "").strip())
            except ValueError:
                pass
        elif key in ("contact", "name"):
            fields["contact"] = value
        elif key in ("email", "phone", "due", "valid", "remarks"):
            fields[key] = value
    return fields


# Bilingual (Chinese/English) label -> field aliases for /student. Matches
# registration slips like:
#   姓名：许玟涵 Koh Wen Han          Name: Celeste Lee
#   电话号码：0108212528              Phone: +65 91174188
#   邮件：whkoh12@gmail.com          Email: celesteleeling@gmail.com
#   course : AI for workplace        workshop/course: AI for workplace
#   Date : 12/9/2026                 Date : 12/9/2026
#   Time : 2PM-6PM                   Time: 2PM-6 PM
_STUDENT_LABEL_ALIASES = {
    "name": ("姓名", "名字", "name"),
    "phone": ("电话号码", "电话", "手机号码", "手机", "phone", "tel"),
    "email": ("邮件", "邮箱", "email", "e-mail"),
    "course": ("课程", "workshop/course", "workshop", "course"),
    "date": ("日期", "date"),
    "time": ("时间", "time"),
}


def _parse_student_fields(body: str) -> dict:
    """Parses a free-form 'label: value' registration slip (Chinese and/or
    English labels, half- or full-width colon) into
    {name, phone, email, course, date, time} — whichever fields are present.
    Unrecognised lines (e.g. "我需要一些资料") are ignored."""
    fields = {}
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) != 2:
            continue
        label, value = parts[0].strip().lower(), parts[1].strip()
        if not value:
            continue
        for key, aliases in _STUDENT_LABEL_ALIASES.items():
            if label in aliases:
                fields[key] = value
                break
    return fields


def format_student_pending(f: dict) -> str:
    return (
        f"<b>New student registration</b>\n"
        f"👤 {f.get('name') or '—'}\n"
        f"✉️ {f.get('email') or '—'}\n"
        f"📱 {f.get('phone') or '—'}\n"
        f"📚 {f.get('course') or '—'}\n"
        f"📅 {f.get('date') or '—'}  ⏰ {f.get('time') or '—'}\n\n"
        f"Create this student in the LMS?"
    )


def student_confirm_keyboard(pending_key):
    return {
        "inline_keyboard": [[
            {"text": "✅ Confirm", "callback_data": f"sconfirm:{pending_key}"},
            {"text": "❌ Cancel", "callback_data": f"scancel:{pending_key}"},
        ]]
    }


def _parse_payroll_fields(body: str) -> dict:
    """Parses the /payroll multi-line format:
        Period: September 2026
        Teacher: Tan Rou Ka
        Item: description, qty, rate[, pcb]   (repeatable; pcb optional,
                                                only meaningful for an
                                                employee — ignored for a
                                                freelance teacher, whose
                                                deductions are always 0)
    """
    fields = {"items": []}
    for line in body.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "item":
            parts = [p.strip() for p in value.split(",")]
            desc = parts[0] if parts else value
            try:
                qty = float(parts[1]) if len(parts) >= 2 else 1.0
            except ValueError:
                qty = 1.0
            try:
                rate = float(parts[2]) if len(parts) >= 3 else 0.0
            except ValueError:
                rate = 0.0
            try:
                pcb = float(parts[3]) if len(parts) >= 4 else 0.0
            except ValueError:
                pcb = 0.0
            if desc:
                fields["items"].append({"description": desc, "qty": qty, "rate": rate, "pcb": pcb})
        elif key in ("period", "teacher"):
            fields[key] = value
    return fields


# --- Webhook -----------------------------------------------------------------

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    # Telegram echoes the secret set via setWebhook(secret_token=...) in this
    # header — reject anything that doesn't carry it, so the endpoint can't be
    # driven by random POSTs (which would still cost Gemini calls).
    if TELEGRAM_WEBHOOK_SECRET:
        if request.headers.get("x-telegram-bot-api-secret-token") != TELEGRAM_WEBHOOK_SECRET:
            return JSONResponse({"ok": False}, status_code=403)

    update = await request.json()

    if "callback_query" in update:
        await handle_callback(update["callback_query"])
        return {"ok": True}

    if "message" not in update:
        return {"ok": True}

    msg = update["message"]
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]

    if not is_allowed(user_id):
        await tg_send_message(chat_id, "This bot is restricted. Ask the owner to add your Telegram user ID to ALLOWED_USER_IDS.")
        return {"ok": True}

    today = _date.today().isoformat()

    if "text" in msg and msg["text"].startswith("/start"):
        await tg_send_message(
            chat_id,
            "👋 Send me a transaction as text (e.g. \"received RM800 from Ali for vibe coding class\") "
            "or send a photo or PDF of a receipt, and I'll parse it, log it, keep the original, and "
            "generate the matching PDF (Receipt / Cash Voucher / Payment Voucher).\n\n"
            "<b>Receipts still missing</b>: <code>/receipts</code> (or <code>/receipts 2026</code>)\n"
            "To add a receipt to an entry that's already logged, send the file with its number "
            "as the caption, e.g. <code>#57</code>\n\n"
            "<b>Quick invoice</b> (one line item):\n"
            "<code>/invoice ContactName Amount YYYY-MM-DD</code>\n"
            "e.g. <code>/invoice Sinar Retail 4200 2026-09-24</code>\n"
            "or with a description: <code>/invoice Contact | Amount | YYYY-MM-DD | Description</code>\n\n"
            "<b>Multi-line invoice</b> (several line items, like a quotation — "
            "Name:/Course: also work instead of Contact:/Item:, and Due: is optional):\n"
            "<code>/invoice\nName: Sinar Retail\n"
            "Course: AI for Automation, 3, 288\nCourse: Vibe Coding, 3, 800\n"
            "Discount: 10\nRemarks: Weekly Saturday sessions</code>\n\n"
            "<b>Quotation</b> (same multi-line format, never logged to the ledger):\n"
            "<code>/quote\nContact: Sinar Retail\nValid: 2026-09-24\n"
            "Item: AI for Automation, 3, 288</code>\n\n"
            "Don't want to match any of these exactly? Just write it naturally, "
            "e.g. <code>/invoice Samuel Kam, Python Fundamentals RM1500, "
            "loadinginterestexe@gmail.com</code> — I'll read it either way.\n\n"
            "<b>Mark an invoice paid</b> (posts the income transaction + clears their balance):\n"
            "<code>/paid INV-164</code> (or just <code>/paid 164</code>)\n\n"
            "<b>Tax and renewal dates</b>: <code>/deadlines</code> (reminders come by themselves)\n\n"
            "<b>New student</b> (creates/enrolls in the LMS — Chinese or English labels, any order):\n"
            "<code>/student\n姓名：许玟涵 Koh Wen Han\n电话号码：0108212528\n"
            "邮件：whkoh12@gmail.com\ncourse : AI for workplace\n"
            "Date : 12/9/2026\nTime : 2PM-6PM</code>\n\n"
            "<b>Certificate</b> (looks up completion on the LMS, generates the PDF here):\n"
            "<code>/cert Celeste Lee</code> or <code>/cert celesteleeling@gmail.com | AI for Workplace</code>\n\n"
            "<b>Payroll</b> (drafts a line for an existing teacher — review/post in the dashboard):\n"
            "<code>/payroll\nPeriod: September 2026\nTeacher: Tan Rou Ka\n"
            "Item: Vibe Coding session, 1, 240</code>"
        )
        return {"ok": True}

    if "text" in msg and msg["text"].startswith("/receipts"):
        arg = msg["text"][len("/receipts"):].strip()
        await tg_send_message(chat_id, format_missing_receipts(int(arg) if re.fullmatch(r"\d{4}", arg) else _date.today().year))
        return {"ok": True}

    if "text" in msg and re.match(r"/(deadlines|cp500|filed|renewal)\b", msg["text"]):
        await tg_send_message(chat_id, reminder_command(msg["text"]))
        return {"ok": True}

    if "text" in msg and msg["text"].startswith("/student"):
        body = msg["text"][len("/student"):].strip()
        fields = _parse_student_fields(body)
        missing = [k for k in ("name", "email", "course") if not fields.get(k)]
        if missing:
            await tg_send_message(
                chat_id,
                f"Missing {', '.join(missing)}. Send /student with no arguments to see the format."
            )
            return {"ok": True}
        key = f"{chat_id}:{msg['message_id']}"
        PENDING_STUDENTS[key] = fields
        await tg_send_message(chat_id, format_student_pending(fields), reply_markup=student_confirm_keyboard(key))
        return {"ok": True}

    if "text" in msg and msg["text"].startswith("/cert"):
        body = msg["text"][len("/cert"):].strip()
        if not body:
            await tg_send_message(
                chat_id,
                "Usage: <code>/cert Name or email</code>\n"
                "or <code>/cert Name or email | Course title</code> to pick a specific "
                "course when the student completed more than one."
            )
            return {"ok": True}
        identifier, _, course_filter = body.partition("|")
        identifier, course_filter = identifier.strip(), course_filter.strip()

        data, err = lms_sync.lookup_student_completion(identifier)
        if not data or not data.get("courses"):
            await tg_send_message(chat_id, f"⚠️ {err or 'Student not found in the LMS.'}")
            return {"ok": True}

        courses = data["courses"]
        if course_filter:
            courses = [c for c in courses if course_filter.lower() in c.get("title", "").lower()]
            if not courses:
                titles = ", ".join(c.get("title", "") for c in data["courses"])
                await tg_send_message(chat_id, f"No completed course matching \"{course_filter}\". "
                                                 f"Completed courses on file: {titles}")
                return {"ok": True}

        course = sorted(courses, key=lambda c: c.get("completed_at") or "", reverse=True)[0]
        extra_note = ""
        if len(courses) > 1 and not course_filter:
            others = ", ".join(c.get("title", "") for c in courses if c is not course)
            extra_note = f" (most recent completion; also completed: {others} — add \"| course title\" to pick one)"

        cert_no = course.get("certificate_no")
        if not cert_no:
            await tg_send_message(
                chat_id,
                f"{data.get('name') or identifier} completed <b>{course.get('title')}</b> but no "
                f"certificate has been issued for it in the LMS yet — issue it there first, "
                f"then /cert will be able to fetch it."
            )
            return {"ok": True}

        # Relayed byte-for-byte — the number and QR verify link are the LMS's
        # own, never regenerated locally (see lms_sync.fetch_certificate_pdf).
        pdf, err = lms_sync.fetch_certificate_pdf(cert_no)
        if not pdf:
            await tg_send_message(chat_id, f"⚠️ {err or 'Could not fetch that certificate.'}")
            return {"ok": True}
        await tg_send_document(chat_id, f"{cert_no}.pdf", pdf,
                                caption=f"{cert_no} — {data.get('name')} — {course.get('title')}{extra_note}")
        return {"ok": True}

    if "text" in msg and msg["text"].startswith("/payroll"):
        body = msg["text"][len("/payroll"):].strip()
        if not body:
            await tg_send_message(
                chat_id,
                "Usage:\n<code>/payroll\nPeriod: September 2026\nTeacher: Tan Rou Ka\n"
                "Item: Vibe Coding session, 1, 240</code>\n\n"
                "Item format: <code>description, qty, rate[, pcb]</code> — pcb only matters for "
                "an Employee teacher (a Freelance teacher's deductions are always 0). "
                "The teacher must already exist — add them in the dashboard's Payroll tab first. "
                "This only adds a draft line — nothing hits the ledger until someone posts the "
                "run from the dashboard."
            )
            return {"ok": True}
        fields = _parse_payroll_fields(body)
        period, teacher_name, items = fields.get("period"), fields.get("teacher"), fields.get("items", [])
        if not period or not teacher_name or not items:
            await tg_send_message(chat_id, "Need Period:, Teacher:, and at least one Item: line. "
                                             "Send /payroll with no arguments to see the format.")
            return {"ok": True}
        teacher = storage.find_teacher_by_name(teacher_name)
        if not teacher:
            names = ", ".join(t["name"] for t in storage.list_teachers()) or "(none yet)"
            await tg_send_message(chat_id, f"No teacher named \"{teacher_name}\" found. "
                                             f"Known teachers: {names}")
            return {"ok": True}
        run_id = storage.find_or_create_payroll_run(period)
        added = []
        for it in items:
            storage.add_payroll_item(run_id, teacher["id"], it["description"], it["qty"], it["rate"], it["pcb"])
            added.append(it)
        run = storage.get_payroll_run(run_id)
        new_items = [i for i in run["items"] if i["teacher_id"] == teacher["id"]][-len(added):]
        lines_txt = "\n".join(
            f"  {i['description']}: gross RM {i['gross']:,.2f} → net RM {i['net']:,.2f}" for i in new_items
        )
        await tg_send_message(
            chat_id,
            f"Added to <b>{period}</b> payroll run for <b>{teacher['name']}</b>:\n{lines_txt}\n\n"
            f"Open the dashboard's Payroll tab to review and Post to Ledger."
        )
        return {"ok": True}

    if "text" in msg and (msg["text"].startswith("/invoice") or msg["text"].startswith("/quote")):
        is_quote = msg["text"].startswith("/quote")
        cmd = "/quote" if is_quote else "/invoice"
        body = msg["text"][len(cmd):].strip()

        # 1) Cheap legacy positional parse for /invoice — unchanged, no AI
        #    involved, only when the message is plainly in that exact shape
        #    (no "Key:" labels at all — those go through the parsers below).
        if not is_quote and body and ":" not in body:
            description = ""
            if "|" in body:
                parts_pipe = [f.strip() for f in body.split("|")]
                if len(parts_pipe) >= 3:
                    contact_name, amount_str, due = parts_pipe[0], parts_pipe[1], parts_pipe[2]
                    description = parts_pipe[3] if len(parts_pipe) > 3 else ""
                    amount = _safe_float(amount_str)
                else:
                    contact_name = amount = due = None
            else:
                parts = body.split()
                if len(parts) >= 3:
                    due, amount_str = parts[-1], parts[-2]
                    contact_name = " ".join(parts[:-2])
                    amount = _safe_float(amount_str)
                else:
                    contact_name = amount = due = None
            if contact_name and amount is not None:
                storage.find_or_create_contact(contact_name, "debtor")
                no = storage.next_document_number("INV")
                storage.insert_invoice(no, contact_name, today, due, amount, status="Pending", description=description)
                pdf = pdf_generator.render_invoice_pdf(no, contact_name, today, due, amount, description=description)
                await tg_send_document(chat_id, f"{no}.pdf", pdf,
                                        caption=f"{no} — {contact_name} — RM {amount:,.2f}, due {due}")
                return {"ok": True}
            # Didn't cleanly fit the legacy shape — fall through to the
            # structured/AI parse below instead of erroring immediately.

        # 2) Structured "Key: value" parse (free, no AI) — Contact:/Name:,
        #    Item:/Course:, Email:, Phone:, Due:/Valid:, Discount:, Remarks:.
        fields = _parse_doc_fields(body) if body else {"items": []}

        # 3) If that didn't find both a contact and at least one item, let
        #    Gemini read the free-form text instead of rejecting it — the
        #    message doesn't have to follow any particular line format.
        if body and (not fields.get("contact") or not fields.get("items")):
            try:
                ai_fields = await gemini_parser.parse_invoice_fields(body, today)
            except Exception as exc:
                ai_fields = {}
                await tg_send_message(chat_id, f"⚠️ Couldn't reach Gemini to read that: {exc}")
                return {"ok": True}
            fields = {
                "contact": fields.get("contact") or ai_fields.get("contact") or "",
                "email": fields.get("email") or ai_fields.get("email"),
                "phone": fields.get("phone") or ai_fields.get("phone"),
                "due": fields.get("due") or ai_fields.get("due") or "",
                "valid": fields.get("valid") or ai_fields.get("due") or "",
                "discount": fields.get("discount") or ai_fields.get("discount") or 0.0,
                "remarks": fields.get("remarks") or ai_fields.get("remarks"),
                "items": fields.get("items") or ai_fields.get("items") or [],
            }

        contact_name = fields.get("contact", "")
        items = fields.get("items", [])
        when = fields.get("valid" if is_quote else "due", "")
        if not contact_name or not items:
            await tg_send_message(chat_id, "Couldn't find enough info for an invoice — I need at least "
                                             "a customer name and one course/item (with a price if you "
                                             "have it). Send it however reads naturally, e.g. \"Invoice "
                                             "Samuel Kam, Python Fundamentals RM1500\".")
            return {"ok": True}
        discount = fields.get("discount", 0.0)
        remarks = fields.get("remarks")
        email = fields.get("email")
        phone = fields.get("phone")

        if is_quote:
            no = storage.next_document_number("QUO")
            storage.insert_quotation({"contact": contact_name, "date": today, "valid_until": when or None,
                                      "discount_pct": discount or 0, "remarks": remarks or "",
                                      "email": email or "", "phone": phone or ""}, items, number=no)
            pdf = pdf_generator.render_quotation_pdf(no, contact_name, today, when, items,
                                                      discount_pct=discount, remarks=remarks,
                                                      email=email, phone=phone)
        else:
            storage.find_or_create_contact(contact_name, "debtor", email=email or "", phone=phone or "")
            no = storage.next_document_number("INV")
            iid = storage.insert_invoice(no, contact_name, today, when, 0, status="Pending",
                                          remarks=remarks or "", discount_pct=discount, items=items)
            inv = storage.get_invoice(iid)
            pdf = pdf_generator.render_invoice_pdf(no, contact_name, today, when, inv["amount"],
                                                    status="Pending", email=email, phone=phone,
                                                    discount_pct=discount, remarks=remarks, items=items)
        total = sum((i.get("qty", 1) or 1) * (i.get("unit_price", 0) or 0) for i in items)
        total *= (1 - (discount or 0) / 100)
        await tg_send_document(chat_id, f"{no}.pdf", pdf,
                                caption=f"{no} — {contact_name} — RM {total:,.2f}")
        return {"ok": True}

    if "text" in msg and msg["text"].startswith("/paid"):
        number = msg["text"][len("/paid"):].strip()
        if not number:
            await tg_send_message(chat_id, "Usage: <code>/paid INV-164</code> (or just <code>/paid 164</code>)")
            return {"ok": True}
        inv = storage.get_invoice_by_number(number)
        if not inv:
            await tg_send_message(chat_id, f"Couldn't find an invoice matching \"{number}\" — check the number and try again.")
            return {"ok": True}
        if inv["status"] == "Paid":
            await tg_send_message(chat_id, f"{inv['number']} ({inv['contact']}) is already marked Paid — nothing to do.")
            return {"ok": True}
        updated = storage.mark_invoice_paid(inv["id"])
        tx_id = updated.pop("_transaction_id", None)
        await tg_send_message(
            chat_id,
            f"✅ {updated['number']} marked <b>Paid</b>\n"
            f"👤 {updated['contact']}\n"
            f"💰 RM {updated.get('_posted', updated['amount']):,.2f} posted"
            + (f" (after RM {updated['deposit']:,.2f} deposit)" if updated.get("deposit") else "") + "\n"
            f"Logged to the ledger and their balance is cleared."
        )
        if tx_id:
            tx = storage.get_transaction(tx_id)
            rcp_no = storage.get_or_create_document_number("receipt", tx_id, "RCP")
            pdf = pdf_generator.render_receipt_pdf(rcp_no, tx["date"], tx["payer_payee"], tx["description"], tx["amount"],
                                                   invoice=storage.invoice_for_payment(tx["description"]))
            await tg_send_document(chat_id, f"{rcp_no}.pdf", pdf, caption=f"{rcp_no} — RM {tx['amount']:,.2f}")

        # Same LMS auto-enroll sync the dashboard's "mark paid" button
        # triggers — fire-and-log, never blocks the invoice update itself.
        contact = storage.get_contact_by_name(updated["contact"], "debtor")
        note = lms_sync.sync_invoice_to_lms(
            updated, "Paid",
            email=(contact or {}).get("email", ""),
            phone=(contact or {}).get("phone", ""),
        )
        storage.set_invoice_lms_sync(updated["id"], note)
        await tg_send_message(chat_id, f"🔗 LMS: {note}")
        return {"ok": True}

    file_bytes = None
    if "photo" in msg or "document" in msg:
        # photo[-1] is the largest size; "document" is a PDF or uncompressed image
        tg_file = msg["photo"][-1] if "photo" in msg else msg["document"]
        try:
            if (tg_file.get("file_size") or 0) > receipts.MAX_BYTES:
                raise receipts.ReceiptError("That file is over 20 MB.")
            file_bytes, _ = await tg_get_file_bytes(tg_file["file_id"])
            mime = receipts.MIME[receipts.check(file_bytes)]
        except receipts.ReceiptError as e:
            await tg_send_message(chat_id, f"⚠️ {e} Nothing was saved.")
            return {"ok": True}
        except Exception as e:
            print(f"telegram file download failed: {type(e).__name__}")  # the URL in str(e) holds the bot token
            await tg_send_message(chat_id, "⚠️ I couldn't download that file from Telegram. Nothing was saved, please send it again.")
            return {"ok": True}
        ref = re.fullmatch(r"#(\d{1,9})", msg.get("caption", "").strip())
        if ref:
            await attach_to_existing(chat_id, int(ref.group(1)), file_bytes)
            return {"ok": True}

    try:
        if file_bytes is not None:
            parsed = await gemini_parser.parse_image(file_bytes, mime, msg.get("caption", ""), today)
        elif "text" in msg:
            parsed = await gemini_parser.parse_text(msg["text"], today)
        else:
            await tg_send_message(chat_id, "I can only read text messages, photos and PDFs right now.")
            return {"ok": True}
    except Exception as e:
        await tg_send_message(chat_id, f"⚠️ Couldn't reach Gemini: {e}")
        return {"ok": True}

    if not parsed.get("amount"):
        await tg_send_message(chat_id, "🤔 I couldn't confidently find an amount in that — try rephrasing with the figure spelled out, e.g. \"RM250\".\n\n"
                              "If the receipt is in US dollars or another currency, send it again with the ringgit amount "
                              "from your bank or card statement as the caption, e.g. \"RM95.20 Claude\".")
        return {"ok": True}

    key = f"{chat_id}:{msg['message_id']}"
    PENDING[key] = {**parsed, "chat_id": chat_id}
    summary = format_pending_summary(parsed)
    if file_bytes is not None:
        dup = receipts.find_duplicate(file_bytes)
        receipts.save_pending(key, file_bytes, parsed)
        if dup:
            summary = (f"⚠️ <b>You already sent this file</b> for #{dup['id']} "
                       f"({dup['date']}, RM {dup['amount']:,.2f}).\n\n") + summary
    await tg_send_message(chat_id, summary, reply_markup=confirm_keyboard(key))
    return {"ok": True}


async def handle_callback(cb):
    callback_id = cb["id"]
    chat_id = cb["message"]["chat"]["id"]
    data = cb["data"]

    if data.startswith("confirm:"):
        key = data.split(":", 1)[1]
        parsed = PENDING.pop(key, None)
        receipt = receipts.claim_pending(key)
        if not parsed and receipt:
            parsed = receipt["parsed"]  # the bot restarted since the receipt was sent
        if not parsed:
            await tg_answer_callback(callback_id, "This entry already expired.")
            return
        tx_id = storage.insert_transaction(
            date=parsed["date"], description=parsed["description"], tx_type=parsed["type"],
            category=parsed["category"], amount=parsed["amount"],
            payer_payee=parsed.get("payer_or_payee"), chat_id=chat_id,
        )
        if receipt:
            receipts.link(receipt["id"], tx_id)
        await tg_answer_callback(callback_id, "Logged ✅")
        saved = f"Logged to the ledger as #{tx_id}" + (", receipt saved 📎." if receipt else ".")
        await tg_send_message(chat_id, f"{saved} Generate a document for it?",
                               reply_markup=document_keyboard(tx_id, parsed["type"]))
        return

    if data.startswith("cancel:"):
        key = data.split(":", 1)[1]
        PENDING.pop(key, None)
        receipts.discard_pending(key)
        await tg_answer_callback(callback_id, "Cancelled")
        await tg_send_message(chat_id, "Discarded — nothing was logged.")
        return

    if data.startswith("runlink:"):
        receipts.delete(int(data.split(":", 1)[1]))
        await tg_answer_callback(callback_id, "Removed")
        await tg_send_message(chat_id, "Receipt removed. Send it again with the right number as the caption.")
        return

    if data.startswith("sconfirm:"):
        key = data.split(":", 1)[1]
        f = PENDING_STUDENTS.pop(key, None)
        if not f:
            await tg_answer_callback(callback_id, "This entry already expired.")
            return
        await tg_answer_callback(callback_id, "Creating…")
        note = lms_sync.create_student(
            name=f.get("name", ""), email=f.get("email", ""), phone=f.get("phone", ""),
            course=f.get("course", ""), session_date=f.get("date", ""), session_time=f.get("time", ""),
        )
        await tg_send_message(chat_id, f"👤 <b>{f.get('name')}</b>\n{note}")
        return

    if data.startswith("scancel:"):
        key = data.split(":", 1)[1]
        PENDING_STUDENTS.pop(key, None)
        await tg_answer_callback(callback_id, "Cancelled")
        await tg_send_message(chat_id, "Discarded — no student created.")
        return

    if data.startswith("doc:"):
        _, doc_type, tx_id = data.split(":")
        tx = storage.get_transaction(int(tx_id))
        if not tx:
            await tg_answer_callback(callback_id, "Transaction not found.")
            return
        payer = tx["payer_payee"] or "—"

        if doc_type == "receipt":
            no = storage.next_document_number("RCP")
            pdf = pdf_generator.render_receipt_pdf(no, tx["date"], payer, tx["description"], tx["amount"],
                                                   invoice=storage.invoice_for_payment(tx["description"]))
            filename = f"{no}.pdf"
        elif doc_type == "cash":
            no = storage.next_document_number("CV")
            pdf = pdf_generator.render_voucher_pdf(no, "cash", tx["date"], payer, tx["description"], tx["category"], tx["amount"])
            filename = f"{no}.pdf"
        else:  # payment
            no = storage.next_document_number("PV")
            pdf = pdf_generator.render_voucher_pdf(no, "payment", tx["date"], payer, tx["description"], tx["category"], tx["amount"])
            filename = f"{no}.pdf"

        await tg_answer_callback(callback_id, "Generating…")
        await tg_send_document(chat_id, filename, pdf, caption=f"{filename} — RM {tx['amount']:,.2f}")
        return


# --- One-off setup helper: run `python main.py` locally to register the
# webhook with Telegram after you've deployed and have a PUBLIC_URL. -------
if __name__ == "__main__":
    import asyncio

    async def set_webhook():
        public_url = os.environ["PUBLIC_URL"].rstrip("/")
        payload = {"url": f"{public_url}/telegram/webhook"}
        if TELEGRAM_WEBHOOK_SECRET:
            payload["secret_token"] = TELEGRAM_WEBHOOK_SECRET
        else:
            print("note: TELEGRAM_WEBHOOK_SECRET not set — webhook will accept unauthenticated POSTs.")
        async with httpx.AsyncClient() as client:
            r = await client.post(f"{TELEGRAM_API}/setWebhook", json=payload)
            print(r.json())

    asyncio.run(set_webhook())
