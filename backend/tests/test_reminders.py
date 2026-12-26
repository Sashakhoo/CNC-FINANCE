"""Tax reminders: right days, never twice, retried after a failure."""
import asyncio
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

import companies
import main
import reminders
import storage


@pytest.fixture(autouse=True)
def app():
    with TestClient(main.app):
        with storage.get_conn() as conn:
            conn.execute("DELETE FROM reminder_log")
        renewed("")                                       # SSM has its own tests below
        for ya in range(2026, 2031):                      # Borang P is tested in test_borang_p.py
            reminders.set_filed(ya, form="P")
        yield
        renewed("2027-03-15")


def renewed(expires):
    companies.save_profile({**companies.profile(), "expires": expires})


def at(y, m, d, hour=10):
    return datetime(y, m, d, hour, tzinfo=reminders.TZ)


def run(now, reply=None, chats=(7,)):
    out = []

    async def send(chat, text):
        if isinstance(reply, Exception):
            raise reply
        out.append((chat, text))
        return reply or {"ok": True}
    asyncio.run(reminders.run(send, chats, now))
    return out


def titles(d):
    return [x["title"] for x in reminders.deadlines(d)]


def test_year_end_is_caught_up_once():
    [(chat, text)] = run(at(2026, 12, 26))             # between the 14 and 3 day marks
    assert chat == 7 and "31 December 2026 (in 5 days)" in text and "/receipts 2026" in text
    assert run(at(2026, 12, 26, 11)) == [] and run(at(2026, 12, 27)) == []
    assert len(run(at(2026, 12, 28))) == 1             # 3 days left
    assert "(today)" in run(at(2026, 12, 31))[0][1]


def test_a_whole_season():
    days = [date.fromordinal(n) for n in range(date(2027, 1, 1).toordinal(), date(2027, 8, 1).toordinal())]
    got = [d.isoformat()[5:] for d in days for _ in run(at(d.year, d.month, d.day))]
    # 1 July: 14 days before 15 July, and the return still is not marked as filed
    assert got == ["01-10", "03-01", "05-01", "05-31", "06-16", "06-23", "06-27", "06-29", "06-30", "07-01", "07-12", "07-15"]


def test_filed_stops_and_undo_restarts():
    assert "marked as filed" in main.reminder_command("/filed 2026")
    assert run(at(2027, 6, 30)) == [] and run(at(2027, 7, 14)) == []
    main.reminder_command("/filed 2026 undo")
    assert len(run(at(2027, 6, 30))) == 1
    assert "Send the year" in main.reminder_command("/filed") and "Send the year" in main.reminder_command("/filed 2099")


def test_cp500_is_opt_in():
    assert not any("CP500" in t for t in titles(date(2027, 2, 1)))
    main.reminder_command("/cp500@cnc_bot on")
    assert sum("CP500" in t for t in titles(date(2027, 2, 1))) == 6
    assert "instalment 6 of 6 for 2026" in run(at(2027, 1, 1))[0][1]
    main.reminder_command("/cp500 off")
    assert not any("CP500" in t for t in titles(date(2027, 2, 1)))


def test_nothing_before_the_business_started():
    assert not any("2025" in t for t in titles(date(2026, 4, 1)))


def test_quiet_hours_failures_and_blocked_users():
    assert run(at(2026, 12, 31, 3)) == []
    assert run(at(2026, 12, 31), RuntimeError("https://api.telegram.org/botSECRET")) == []
    assert run(at(2026, 12, 31), {"ok": False, "error_code": 429})   # attempted, will be retried
    assert len(run(at(2026, 12, 31), chats=(7, 8))) == 2
    assert run(at(2026, 12, 31), chats=(7, 8)) == []
    assert run(at(2027, 3, 1), {"ok": False, "error_code": 403})
    assert run(at(2027, 3, 1)) == []                                 # blocked: not tried again


def test_failure_never_prints_the_token(capsys):
    run(at(2026, 12, 31), RuntimeError("https://api.telegram.org/botSECRET"))
    assert "SECRET" not in capsys.readouterr().out


def test_overview():
    text = reminders.overview(date(2026, 12, 26))
    assert "30 June 2027" in text and "/cp500 on" in text and "CP500 instalment" not in text


def test_ssm_renewal():
    renewed("2027-03-15")
    main.reminder_command("/filed 2026")
    days = [date.fromordinal(n) for n in range(date(2027, 1, 1).toordinal(), date(2027, 5, 1).toordinal())]
    got = [(d.isoformat()[5:], t) for d in days for _, t in run(at(d.year, d.month, d.day))]
    assert [d for d, _ in got] == ["01-14", "02-13", "03-01", "03-08", "03-12", "03-14", "03-15", "03-16", "03-22", "03-29"]
    assert "15 March 2027 (in 60 days)" in got[0][1] and "receipt" not in got[0][1]
    assert "expired on 15 March 2027" in got[7][1] and "29 March" not in got[7][1]


def test_saving_the_new_date_starts_the_next_cycle():
    renewed("2027-03-15")
    assert "15 March 2027" in reminders.overview(date(2026, 12, 26))
    main.reminder_command("/filed 2026")
    assert len(run(at(2027, 3, 14))) == 1
    renewed("2028-03-15")
    assert run(at(2027, 3, 16)) == []
    assert "15 March 2028" in run(at(2028, 1, 15))[0][1]


def test_domain_renewal():
    assert {"name": "codencode.my", "expires": "2029-11-11"} in reminders.renewals()
    assert "11 November 2029" in reminders.overview(date(2026, 12, 26))
    for y in (2027, 2028):
        assert not any("codencode.my" in t for _, t in run(at(y, 11, 11)))      # paid up until 2029
    main.reminder_command("/filed 2028")
    [(_, text)] = run(at(2029, 9, 12))
    assert "codencode.my expires" in text and "(in 60 days)" in text and "receipt" not in text
    assert "I'll remind you" in main.reminder_command("/renewal CODENCODE.MY 2032-11-11")
    assert run(at(2029, 11, 11)) == []
    reminders.init_db()                                                        # a restart keeps the new date
    assert [r["expires"] for r in reminders.renewals()] == ["2032-11-11"]
    main.reminder_command("/renewal codencode.my 2029-11-11")


def test_renewal_command_input():
    for bad in ("/renewal", "/renewal codencode.my", "/renewal x 31/12/2029", "/renewal x 2001-01-01", "/renewal off"):
        assert "Send a name" in main.reminder_command(bad), bad
    assert "&lt;b&gt;" in main.reminder_command("/renewal <b> plan 2090-01-01")
    assert "&lt;b&gt; plan" in reminders.overview(date(2026, 12, 26))
    assert "Removed" in main.reminder_command("/renewal <b> plan off")
    assert "isn't on the list" in main.reminder_command("/renewal nothing off")
