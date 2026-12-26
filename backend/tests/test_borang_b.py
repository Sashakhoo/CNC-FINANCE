"""Borang B draft: arithmetic, limits, capital allowance, saving, access."""
import secrets

import pytest
from fastapi.testclient import TestClient

import auth
import borang_b
import main
import pdf_generator
import storage

PW = secrets.token_urlsafe(12)


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        for name, role in (("bbboss", "director"), ("bbstaff", "admin")):
            storage.create_user(name, *auth.hash_new(PW), role)
        assert c.post("/api/login", json={"username": "bbboss", "password": PW}).status_code == 200
        yield c


def asset(**k):
    return {"id": 1, "name": "Laptop", "cost": 5000, "purchased": "2040-05-01", "ca_class": "ict", "expensed": 0, **k}


def ca(year, *assets):
    return borang_b.capital_allowance(year, list(assets))["total"]


def test_capital_allowance():
    assert [ca(y, asset()) for y in (2039, 2040, 2041, 2042, 2043)] == [0, 3000, 1000, 1000, 0]
    chair = asset(cost=1000, ca_class="office")
    assert ca(2040, chair) == 1000 and ca(2041, chair) == 0               # small asset: all in year one
    many = [asset(id=i, cost=2000, ca_class="office") for i in range(11)]
    assert ca(2040, *many) == 20000 + 600                                 # the 11th is over the yearly limit
    office = asset(cost=10000, ca_class="office")
    assert sum(ca(y, office) for y in range(2040, 2060)) == 10000         # never more than the cost


def test_car_limits():
    q = borang_b.qualifying_cost
    assert q(60000, "car_new") == 60000 and q(120000, "car_new") == 100000
    assert q(450000, "car_new") == 50000 and q(200000, "car_new") == 50000
    assert q(120000, "car_used") == 50000 and q(120000, "commercial") == 120000


def test_relief_limits():
    rows = {r["field"]: r["allowed"] for r in borang_b.relief_rows(
        {"h17_life": 5000, "h17_epf": 9000, "h9": 9999, "h6_medical": 9500, "h6_dental": 3000, "h16a": 2, "h4": 1})}
    assert rows == {"H1": 9000, "H4": 7000, "H6-H8": 10000, "H9": 2500, "H16": 4000, "H17": 7000}


def test_class_example(client):
    """The tax class example (sales 100,000, costs 45,000, wages 24,000), with
    PCB and zakat taken off the tax, not off the income as the slide did."""
    storage.insert_transaction("2041-03-01", "Sales", "in", "Consulting Revenue", 100000)
    storage.insert_transaction("2041-04-01", "Costs", "out", "Rental", 45000)
    aid = client.post("/api/assets", json={"name": "Desk", "category": "Office", "cost": 1000,
                                           "purchased": "2041-02-01", "ca_class": "office"}).json()["id"]
    body = {"amounts": {"b7": 24000, "h9": 2500, "h10": 500, "h17_life": 3000, "h17_epf": 3000, "h13": 7000,
                        "h18": 3000, "h16a": 2, "pcb": 2400, "zakat": 500}}
    r = client.put("/api/tax/borang-b?year=2041", json=body)
    assert r.status_code == 200, r.text
    f = r.json()["fields"]
    assert (f["B1"], f["B12"], f["B24"], f["B25"]) == (54000, 78000, 32000, 46000)
    assert (f["B28a"], f["B28b"], f["B30"]) == (600, 660, 1260)
    assert (f["B32"], f["B36"], f["B38"], f["B39"]) == (500, 760, 2400, -1640)
    assert client.get("/api/tax/borang-b?year=2041").json()["inputs"]["amounts"] == body["amounts"]
    assert client.get("/api/tax/borang-b?year=2042").json()["inputs"]["amounts"] == {}
    client.delete(f"/api/assets/{aid}")


def test_no_double_claims(client):
    storage.insert_transaction("2045-01-05", "Fees", "in", "Course Revenue", 50000)
    wage = storage.insert_transaction("2045-01-31", "Salary", "in", "Other Income", 3000)
    storage.insert_transaction("2045-02-01", "Laptop", "out", "Supplies", 5000)
    school = storage.insert_transaction("2045-03-01", "School fees", "out", "Other Expense", 800)
    drawn = storage.insert_transaction("2045-03-02", "Drawings", "out", "Owner Withdrawal", 9000)
    aid = client.post("/api/assets", json={"name": "Laptop", "category": "IT", "cost": 5000}).json()["id"]
    url = "/api/tax/borang-b?year=2045"
    d = client.get(url).json()
    assert d["fields"]["B1"] == 47200 and any("Laptop" in w for w in d["warnings"])
    client.patch(f"/api/assets/{aid}", json={"purchased": "2045-02-01", "ca_class": "ict", "expensed": True})
    d = client.put(url, json={"personal": [school, drawn], "wages": [wage]}).json()
    # 47,200 - 3,000 wages + 800 personal + 5,000 laptop - 3,000 allowance; drawings were never an expense
    assert d["fields"]["B1"] == 47000
    assert any("B7 is empty" in w for w in d["warnings"])
    client.delete(f"/api/assets/{aid}")


def test_loss_uses_other_income_then_carries_forward(client):
    storage.insert_transaction("2046-01-05", "Rent", "out", "Rental", 10000)
    d = client.put("/api/tax/borang-b?year=2046", json={"amounts": {"b7": 4000, "ca_bf": 700}}).json()
    assert d["fields"]["B1"] == 0 and d["fields"]["B15"] == 4000 and d["fields"]["B25"] == 0
    assert d["business"]["loss_cf"] == 6000 and d["business"]["ca_cf"] == 700


def test_bad_input_and_access(client, monkeypatch):
    url = "/api/tax/borang-b?year=2047"
    for bad in ({"h9": -1}, {"nope": 5}, {"h22_500": 1, "h22_750": 1}):
        assert client.put(url, json={"amounts": bad}).status_code == 422
    assert client.post("/api/assets", json={"name": "x", "category": "x", "cost": 1, "ca_class": "zz"}).status_code == 422
    assert client.patch("/api/assets/999999", json={}).status_code == 404
    assert client.get(url + "&co=cts").status_code == 422                 # a partnership files Borang P
    monkeypatch.setattr(pdf_generator, "_render", lambda html: html.encode())
    storage.insert_transaction("2047-01-01", "Big", "in", "Course Revenue", 30000)
    page = client.get("/api/tax/borang-b/pdf?year=2047").text
    assert "Not the official form" in page and "B39" in page
    staff = TestClient(main.app)
    staff.post("/api/login", json={"username": "bbstaff", "password": PW})
    for path in (url, "/api/tax/borang-b/pdf?year=2047"):
        assert staff.get(path).status_code == 403
    assert staff.put(url, json={}).status_code == 403
