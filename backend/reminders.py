"""
Tax deadline and SSM renewal reminders, sent by the Telegram bot to everyone in
ALLOWED_USER_IDS (a private chat's id is the user's id). Main company only,
like the rest of the bot, except for the date a partnership's Borang P is due.

A loop in main.py calls run() every 15 minutes. Each reminder is recorded
before it is sent, so restarts and redeploys never repeat one, and a day
missed while the server was down is caught up. Messages carry no tax or
income figures: people allowed to use the bot may not be allowed the ledger.
"""
from datetime import date, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

import companies
import receipts
import storage

TZ = ZoneInfo("Asia/Kuala_Lumpur")
SEND_HOURS = range(9, 21)


def init_db():
    with storage.get_conn() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS reminder_log (key TEXT PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP)")
        fresh = not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'renewals'").fetchone()
        conn.execute("CREATE TABLE IF NOT EXISTS renewals (name TEXT PRIMARY KEY COLLATE NOCASE, expires TEXT NOT NULL)")
        if fresh:      # registered with Exabytes until this date; changed later with /renewal
            conn.execute("INSERT INTO renewals(name, expires) VALUES ('codencode.my', '2029-11-11')")


def _has(key: str) -> bool:
    with storage.get_conn() as conn:
        return conn.execute("SELECT 1 FROM reminder_log WHERE key = ?", (key,)).fetchone() is not None


def _claim(key: str) -> bool:
    """True for the first caller only."""
    with storage.get_conn() as conn:
        return conn.execute("INSERT OR IGNORE INTO reminder_log(key) VALUES (?)", (key,)).rowcount > 0


def _clear(key: str):
    with storage.get_conn() as conn:
        conn.execute("DELETE FROM reminder_log WHERE key = ?", (key,))


# --- settings ---------------------------------------------------------------

def set_cp500(on: bool):
    _claim("cp500:on") if on else _clear("cp500:on")


def set_filed(year: int, filed: bool = True, form: str = "B"):
    key = f"filed:{year}" if form == "B" else f"filed:{form}:{year}"
    _claim(key) if filed else _clear(key)


def renewals() -> list:
    with storage.get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT name, expires FROM renewals ORDER BY expires")]


def set_renewal(name: str, expires: date):
    with storage.get_conn() as conn:
        conn.execute("INSERT INTO renewals(name, expires) VALUES (?, ?) "
                     "ON CONFLICT(name) DO UPDATE SET expires = excluded.expires", (name, expires.isoformat()))


def remove_renewal(name: str) -> bool:
    with storage.get_conn() as conn:
        return conn.execute("DELETE FROM renewals WHERE name = ?", (name,)).rowcount > 0


# --- the calendar -----------------------------------------------------------

def _first_year(company: str = None) -> int:
    """The first year of assessment: the year the business started."""
    started = str(companies.profile(company).get("commenced") or "")[:4]
    return int(started) if started.isdigit() else 0


def deadlines(today: date) -> list:
    """Coming deadlines, soonest first: {id, date, leads, title, text}.
    `leads` are the days before the date on which a reminder goes out."""
    out = []

    def add(id_, when, leads, title, text, overdue=False):
        if when >= today:
            out.append({"id": id_, "date": when, "leads": leads, "title": title, "text": text, "overdue": overdue})

    try:
        expires = date.fromisoformat(companies.profile().get("expires") or "")
    except ValueError:
        expires = None                                    # blank, or not a date
    if expires:
        # The date is part of the id, so saving the new one starts the next cycle.
        done = "Then save the new expiry date on the Company page, which stops these reminders."
        add(f"ssm:{expires}", expires, (60, 30, 14, 7, 3, 1, 0), "SSM business registration expires",
            f"Renew at ezbiz.ssm.com.my, for 1 to 5 years. {done}")
        if expires < today:
            add(f"ssmlate:{expires}", expires + timedelta(days=14), (13, 7, 0),
                f"SSM registration expired on {_day(expires)}",
                f"Trading with an expired registration is an offence. Renew now at ezbiz.ssm.com.my. {done}", overdue=True)

    for r in renewals():
        name = escape(r["name"])
        add(f"renew:{r['name'].lower()}:{r['expires']}", date.fromisoformat(r["expires"]), (60, 30, 14, 7, 3, 1, 0),
            f"{name} expires", f"Renew it, then send the new date: <code>/renewal {name} YYYY-MM-DD</code>\n"
            f"Not keeping it? <code>/renewal {name} off</code>")

    for key in storage.COMPANY_KEYS:
        partnership = companies.profile(key)
        for ya in (today.year - 1, today.year):
            if partnership["is_partnership"] and ya >= _first_year(key) and not _has(f"filed:P:{ya}"):
                add(f"formp:{ya}:{key}", date(ya + 1, 6, 30), (60, 30, 7, 1, 0),
                    f"Borang P for {ya}: {escape(partnership['short_name'])}",
                    "The first-named partner files it and gives each partner a CP30. Every partner then files their own "
                    f"Borang B. Switch company on the Tax page for the drafts. Done? Send <code>/filed p {ya}</code>.")

    for ya in (today.year - 1, today.year):
        if ya < _first_year():
            continue
        nxt = ya + 1
        add(f"relief:{ya}", date(ya, 12, 31), (14, 3, 0), f"Last day to spend for {ya} tax reliefs",
            f"Only payments made by 31 December count for {ya}. Get the receipts in your name.")
        if _has("cp500:on"):
            for n, when in enumerate([date(ya, m, 1) for m in (3, 5, 7, 9, 11)] + [date(nxt, 1, 1)], 1):
                add(f"cp500:{ya}:{n}", when, (7, 0), f"CP500 instalment {n} of 6 for {ya}",
                    "Pay the amount on your CP500 notice, then add it to B38 on the Tax page. "
                    "The notice has the final date to pay.")
        if _has(f"filed:{ya}"):
            continue
        add(f"books:{ya}", date(nxt, 1, 10), (0,), f"Finish your {ya} records",
            "Add every December payment, and check the ledger against your bank balance on 31 December.")
        add(f"open:{ya}", date(nxt, 3, 1), (0,), f"e-Filing for {ya} usually opens about now",
            "Check your Borang B draft on the Tax page against the new form, then copy it into MyTax.")
        add(f"formb:{ya}", date(nxt, 6, 30), (60, 30, 14, 7, 3, 1, 0), f"Borang B for {ya} is due",
            f"File at mytax.hasil.gov.my and pay any balance. Once it's done, send <code>/filed {ya}</code> to stop "
            "these reminders.")
        add(f"grace:{ya}", date(nxt, 7, 15), (14, 3, 0), f"Borang B for {ya} is not marked as filed",
            f"The due date was 30 June. LHDN has accepted e-Filing until 15 July in past years, so file now. "
            f"Already done? Send <code>/filed {ya}</code>.", overdue=True)
    return sorted(out, key=lambda d: d["date"])


def _when(days: int) -> str:
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def due_now(today: date) -> list:
    """[(key, message)]. The nearest lead that has been reached, so a missed
    day is caught up once and late ones aren't all sent together."""
    out = []
    for d in deadlines(today):
        days = (d["date"] - today).days
        lead = min((l for l in d["leads"] if l >= days), default=None)
        if lead is None:
            continue
        when = "" if d["id"].startswith("ssmlate") else f"{_day(d['date'])} ({_when(days)})\n"
        text = f"⏰ <b>{d['title']}</b>\n{when}\n{d['text']}"
        kind, ya = d["id"].split(":")[:2]
        missing = 0 if kind in ("cp500", "ssm", "ssmlate", "renew", "formp") else len(receipts.missing(int(ya)))
        if missing:
            text += f"\n\n📎 {missing} expense(s) in {ya} have no receipt. Send <code>/receipts {ya}</code> for the list."
        out.append((f"sent:{d['id']}:{lead}", text))
    return out


def overview(today: date) -> str:
    lines = [f"• <b>{_day(d['date'])}</b> ({_when((d['date'] - today).days)})\n  {d['title']}" for d in deadlines(today)
             if not d["overdue"]]
    cp500 = "on. Send <code>/cp500 off</code> to stop them" if _has("cp500:on") else \
        "off. If LHDN sends you a CP500 notice, send <code>/cp500 on</code>"
    return ("📅 <b>Tax and renewal dates</b>\n\n" + "\n".join(lines) + f"\n\nCP500 reminders are {cp500}.\n"
            "After you file, send <code>/filed</code> with the year, e.g. "
            f"<code>/filed {today.year - 1 if today.month < 9 else today.year}</code>.")


# --- sending ----------------------------------------------------------------

async def run(send, chat_ids, now: datetime = None) -> int:
    """`send` is main.tg_send_message. Returns how many messages went out."""
    now = now or datetime.now(TZ)
    if now.hour not in SEND_HOURS:
        return 0
    sent = 0
    for key, text in due_now(now.date()):
        for chat in sorted(chat_ids):
            mine = f"{key}:{chat}"
            if not _claim(mine):
                continue
            try:
                reply = await send(chat, text)
            except Exception as e:
                _clear(mine)                              # network trouble: try again next time
                print(f"reminder not sent: {type(e).__name__}")   # str(e) would hold the bot token
                continue
            if reply.get("ok"):
                sent += 1
            elif reply.get("error_code") in (400, 403):   # blocked, or never started the bot
                print(f"reminder refused by Telegram: {reply.get('error_code')}")
            else:
                _clear(mine)
    return sent
