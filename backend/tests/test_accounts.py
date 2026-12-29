"""The management account: one year only, it balances, and only directors see it."""
import secrets
from datetime import date

import pytest
from fastapi.testclient import TestClient

import accounts
import auth
import borang_b
import main
import pdf_generator
import storage
import tax

PW = secrets.token_urlsafe(12)


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        for name, role in (("maboss", "director"), ("mastaff", "admin")):
            storage.create_user(name, *auth.hash_new(PW), role)
        c.post("/api/login", json={"username": "maboss", "password": PW})
        yield c


@pytest.fixture(autouse=True)
def pdf_as_html(monkeypatch):
    monkeypatch.setattr(pdf_generator, "_render", lambda h: h.encode())


def add(co, *rows):
    with storage.use_company(co):
        return [storage.insert_transaction(*r) for r in rows]


def get(co, year, today=date(2050, 1, 1)):
    with storage.use_company(co):
        return accounts.management_account(year, today)


def balances(d):
    assert d["total_assets"] == pytest.approx(d["total_liabilities"] + d["equity"])
    assert d["equity"] == pytest.approx(
        d["opening"] + d["capital_in"] + d["profit"] - d["drawings"] + d["adjustment"])


def test_one_year_without_loans_or_neighbours(client):
    add("cts", ("2040-12-31", "Old", "in", "Consulting Revenue", 700),
        ("2041-01-01", "Project", "in", "Consulting Revenue", 10000),
        ("2041-02-01", "Refund", "out", "Refund Given", 500),
        ("2041-03-01", "Bank loan", "in", "Loan Received", 5000),
        ("2041-04-01", "Instalment", "out", "Loan Repayment", 1000),
        ("2041-05-01", "Own money", "in", "Capital Introduced", 300),
        ("2041-06-01", "Ads", "out", "Marketing", 2000),
        ("2041-12-31", "Took out", "out", "Owner Withdrawal", 400),
        ("2042-01-01", "New", "in", "Consulting Revenue", 9000))
    d = get("cts", 2041)
    assert (d["gross_sales"], d["returns"], d["sales"]) == (10000, 500, 9500)
    assert d["expenses"] == [("Marketing", 2000)] and d["profit"] == 7500
    assert (d["opening"], d["loans"], d["cash"]) == (700, 4000, 12100)
    assert (d["capital_in"], d["drawings"], d["adjustment"]) == (300, 400, 0)
    assert (d["start"], d["end"], d["finished"]) == ("2041-01-01", "2041-12-31", True)
    balances(d)


def test_asset_bought_later_and_debtors(client):
    for a in ({"name": "Later", "cost": 3000, "purchased": "2042-01-05"},
              {"name": "Then", "cost": 1000, "purchased": "2041-02-05"}):
        assert client.post("/api/assets?co=cts", json={**a, "category": "IT"}).status_code == 200
    d = get("cts", 2041)
    assert d["fixed_assets"] == 1000 and d["adjustment"] == 1000
    balances(d)


def test_wages_and_personal_costs_are_not_business(client):
    pay, food, _ = add("cnc", ("2061-01-05", "Job pay", "in", "Other Income", 4000),
                       ("2061-01-06", "Groceries", "out", "Supplies", 150),
                       ("2061-01-07", "Class", "in", "Course Revenue", 1000))
    before = get("cnc", 2061)
    assert before["profit"] == 4850
    with storage.use_company("cnc"):
        borang_b.save_inputs(2061, {"wages": [pay], "personal": [food]})
        assert tax.form_b_worksheet(2061)["pl"]["net_profit"] == 4850      # the ledger itself is untouched
    d = get("cnc", 2061)
    assert (d["sales"], d["other_income"], d["expenses"], d["profit"]) == (1000, [], [], 1000)
    assert d["equity"] == before["equity"]
    assert (d["capital_in"], d["drawings"], d["adjustment"]) == (
        before["capital_in"] + 4000, before["drawings"] + 150, before["adjustment"])
    balances(d)


def test_seeded_year_matches_form_b(client):
    d = get("cnc", 2026)
    with storage.use_company("cnc"):
        ws = tax.form_b_worksheet(2026)
    assert d["sales"] == pytest.approx(ws["pl"]["turnover"])
    assert d["profit"] == pytest.approx(ws["pl"]["net_profit"])
    assert d["equity"] == pytest.approx(ws["balance_sheet"]["capital_cf"])
    assert d["start"] >= "2026-03-14"
    balances(d)


def test_year_in_progress_says_so(client):
    d = get("cts", 2041, date(2041, 7, 1))
    assert not d["finished"] and d["end"] == "2041-12-31"                  # last entry is later than today
    html = pdf_generator.render_management_account_pdf(d).decode()
    assert "year to date" in html


def test_pdf_company_and_access(client):
    r = client.get("/api/accounts/2041/pdf?co=cts")
    assert r.status_code == 200 and "Management-Account-2041.pdf" in r.headers["content-disposition"]
    assert "CNC TECHNOLOGY AND SOLUTION" in r.text and "CODE N CODE" not in r.text and "RM 9,500.00" in r.text
    assert "CODE N CODE SOLUTION" in client.get("/api/accounts/2061/pdf").text
    assert client.get("/api/accounts/2039/pdf?co=cts").status_code == 404
    assert client.get("/api/accounts/1/pdf").status_code == 404
    staff = TestClient(main.app)
    assert staff.get("/api/accounts/2041/pdf").status_code == 401
    staff.post("/api/login", json={"username": "mastaff", "password": PW})
    assert staff.get("/api/accounts/2041/pdf").status_code == 403
