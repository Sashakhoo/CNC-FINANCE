"""Borang P and CP30: the split LHDN describes, and only for the partnership."""
import secrets
from datetime import date

import pytest
from fastapi.testclient import TestClient

import auth
import companies
import main
import pdf_generator
import reminders
import storage

PW = secrets.token_urlsafe(12)
A, B = (p["name"] for p in companies.DEFAULTS["cts"]["partners"])


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        for name, role in (("bpboss", "director"), ("bpstaff", "admin")):
            storage.create_user(name, *auth.hash_new(PW), role)
        c.post("/api/login", json={"username": "bpboss", "password": PW})
        yield c


@pytest.fixture(autouse=True)
def pdf_as_html(monkeypatch):
    monkeypatch.setattr(pdf_generator, "_render", lambda h: h.encode())


def add(*rows):
    with storage.use_company("cts"):
        return [storage.insert_transaction(*r) for r in rows]


def url(year, path=""):
    return f"/api/tax/borang-p{path}?co=cts&year={year}"


def test_split_with_salary_and_allowance(client):
    _, _, fine, _ = add(("2031-02-01", "Project", "in", "Consulting Revenue", 100000),
                        ("2031-03-01", "Partner salary", "out", "Payroll", 24000),
                        ("2031-04-01", "Fine", "out", "Other Expense", 500),
                        ("2031-05-01", "Laptop", "out", "Supplies", 5000))
    aid = client.post("/api/assets?co=cts", json={"name": "Laptop", "category": "IT", "cost": 5000, "expensed": True,
                                                  "purchased": "2031-05-01", "ca_class": "ict"}).json()["id"]
    r = client.put(url(2031), json={"disallowed": [fine], "partners": {A: {"a3": 24000}}})
    assert r.status_code == 200, r.text
    d = r.json()
    # 100,000 - 24,000 - 500 - 5,000 = 70,500; + 500 fine + 5,000 laptop = 76,000 to divide
    assert (d["fields"]["A2"], d["fields"]["A3"], d["fields"]["A5"]) == (76000, 24000, 3000)
    a, b = d["cp30"]
    assert (a["fields"]["A1"], a["fields"]["A12"], a["fields"]["A13"], a["fields"]["A15"], a["statutory"]) == (38000, 24000, 62000, 1500, 60500)
    assert (b["fields"]["A13"], b["statutory"]) == (38000, 36500)
    assert a["statutory"] + b["statutory"] == 97000 == d["fields"]["A2"] + d["fields"]["A3"] - d["fields"]["A5"]
    h = d["h"]
    assert (h["H2"], h["H24"], h["H25"], h["H26"]) == (100000, 29500, 70500, 5500)
    assert h["H40"] == h["H44"] + h["H45"] + h["H49"]
    client.delete(f"/api/assets/{aid}?co=cts")


def test_salary_logged_as_withdrawal_gives_the_same_answer(client):
    add(("2032-02-01", "Project", "in", "Consulting Revenue", 100000), ("2032-03-01", "To A", "out", "Owner Withdrawal", 24000))
    d = client.put(url(2032), json={"amounts": {"drawn": 24000}, "partners": {A: {"a3": 24000}}}).json()
    assert d["fields"]["A2"] == 76000 and [c["statutory"] for c in d["cp30"]] == [62000, 38000]
    assert not any("Owner Withdrawal" in w for w in d["warnings"])


def test_loss_and_other_income(client):
    add(("2033-01-05", "Rent", "out", "Rental", 9001), ("2033-02-01", "Bank interest", "in", "Other Income", 101))
    d = client.put(url(2033), json={"amounts": {"b1": 101}, "partners": {B: {"a3": 6000}}}).json()
    assert d["fields"]["A2"] == -9001 and d["fields"]["B1"] == 101
    a, b = d["cp30"]
    assert a["fields"]["A1"] + b["fields"]["A1"] == -9001 and a["loss"] == 4500 and a["statutory"] == 0
    assert b["fields"]["A13"] == 1499 == b["statutory"] and b["loss"] == 0
    assert a["fields"]["B1"] + b["fields"]["B1"] == 101
    page = client.get(f"/api/tax/cp30/1?co=cts&year=2033").text
    assert "B15" in page and "4,500.00" in page and A in page and B not in page       # nothing about the other partner


def test_first_year_period_and_pdf(client):
    d = client.get(url(2026)).json()
    assert d["period"] == ["2026-12-15", "2026-12-31"] and any("First year" in w for w in d["warnings"])
    assert any("no Borang P for 2025" in w for w in client.get(url(2025)).json()["warnings"])
    page = client.get(url(2026, "/pdf")).text
    assert "Not the official form" in page and "15 December 2026" in page and "H49" in page and "CODE N CODE" not in page


def test_each_company_has_its_own_form_only(client):
    assert client.get("/api/tax/borang-p?year=2026").status_code == 422
    assert client.get("/api/tax/cp30/1?year=2026").status_code == 422
    assert client.get("/api/tax/borang-b?year=2026&co=cts").status_code == 422
    assert client.get("/api/tax/borang-b?year=2026").status_code == 200


def test_bad_input_and_access(client):
    for bad in ({"amounts": {"zz": 1}}, {"partners": {"Nobody": {"a3": 1}}}, {"partners": {A: {"a3": -1}}}, {"partners": {A: {"a1": 5}}}):
        assert client.put(url(2034), json=bad).status_code == 422, bad
    assert client.get("/api/tax/cp30/3?co=cts&year=2034").status_code == 404
    staff = TestClient(main.app)
    staff.post("/api/login", json={"username": "bpstaff", "password": PW})
    for u in (url(2031), url(2031, "/pdf"), "/api/tax/cp30/1?co=cts&year=2031"):
        assert staff.get(u).status_code == 403


def test_partnership_loss_reaches_the_partners_borang_b(client):
    storage.insert_transaction("2035-01-01", "Fees", "in", "Course Revenue", 30000)
    f = client.put("/api/tax/borang-b?year=2035", json={"amounts": {"loss_p": 4500}}).json()["fields"]
    assert f["B15"] == 4500 and f["B16"] == 25500


def test_reminder_and_filed(client):
    with storage.get_conn() as conn:
        conn.execute("DELETE FROM reminder_log")
    titles = lambda: [d["title"] for d in reminders.deadlines(date(2027, 6, 1))]
    assert "Borang P for 2026: CNC Technology and Solution" in titles()
    assert "Borang P for 2026" in main.reminder_command("/filed p 2026")
    assert not any("Borang P for 2026" in t for t in titles()) and any("Borang B for 2026 is due" == t for t in titles())
    main.reminder_command("/filed P 2026 undo")
    main.reminder_command("/filed 2026")
    assert any("Borang P for 2026" in t for t in titles()) and not any("Borang B for 2026" in t for t in titles())
    main.reminder_command("/filed 2026 undo")
    assert "Send the year" in main.reminder_command("/filed p")
