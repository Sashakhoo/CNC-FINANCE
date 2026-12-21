"""Admins run invoices and receipts but never see the ledger or company totals."""
import pytest

import pdf_generator
import storage
from test_stamp import ORIGIN, app_client, boss, staff, reader  # noqa: F401


@pytest.fixture(autouse=True)
def fake_pdfs(monkeypatch):
    """Permissions are under test here, not WeasyPrint (absent on some dev machines)."""
    for name in ("render_receipt_pdf", "render_voucher_pdf", "render_invoice_pdf", "render_form_b_worksheet_pdf"):
        monkeypatch.setattr(pdf_generator, name, lambda *a, **k: b"%PDF-fake")


def make_invoice(c, contact, amount=800):
    r = c.post("/api/invoices", json={"contact": contact, "date": "2026-10-01", "due": "2026-10-31",
                                      "items": [{"description": "Course", "qty": 1, "unit_price": amount}]},
               headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


def state_invoice(c, iid):
    return next(i for i in c.get("/api/state").json()["invoices"] if i["id"] == iid)


def test_admin_state_has_no_ledger_data(boss, staff):
    storage.insert_transaction("2026-10-01", "Secret consulting income", "in", "Other Income", 98765.43)
    storage.insert_contact("Secret Creditor", "creditor", 4321)
    storage.insert_contact("Owing Customer", "debtor", 5678)
    storage.save_notes("private note")
    r = staff.get("/api/state")
    s = r.json()
    assert r.status_code == 200
    assert s["transactions"] == [] and s["assets"] == [] and s["teachers"] == [] and not s["notes"]
    assert any(c["name"] == "Owing Customer" for c in s["contacts"])
    assert all("balance" not in c for c in s["contacts"])
    for secret in ("98765.43", "Secret", "private note"):
        assert secret not in r.text
    assert "Secret" not in staff.get("/api/contacts").text
    full = boss.get("/api/state").json()
    assert any(t["amount"] == 98765.43 for t in full["transactions"])
    assert any(c.get("balance") == 4321 for c in full["contacts"])


def test_admin_blocked_from_ledger_endpoints(boss, staff):
    for path in ("transactions", "assets", "notes", "tutors?year=2026", "teachers", "tax/form-b-worksheet?year=2026"):
        assert staff.get(f"/api/{path}").status_code == 403, path
        assert boss.get(f"/api/{path}").status_code == 200, path


def test_admin_invoices_and_receipts(staff):
    inv = make_invoice(staff, "Receipt Customer")
    assert state_invoice(staff, inv["id"])["payments"] == []
    r = staff.put(f"/api/invoices/{inv['id']}", json={"contact": "Receipt Customer", "date": "2026-10-01",
                  "due": "2026-11-30", "items": [{"description": "Course", "qty": 1, "unit_price": 900}]}, headers=ORIGIN)
    assert r.status_code == 200
    assert staff.post(f"/api/invoices/{inv['id']}/deposit", json={"amount": 100, "date": "2026-10-05"},
                      headers=ORIGIN).status_code == 200
    assert staff.post(f"/api/invoices/{inv['id']}/pay", headers=ORIGIN).status_code == 200
    pays = state_invoice(staff, inv["id"])["payments"]
    assert sorted(p["amount"] for p in pays) == [100, 800]
    for p in pays:
        r = staff.get(f"/api/documents/receipt/{p['id']}")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert staff.get(f"/api/documents/invoice/{inv['id']}").status_code == 200


def test_admin_cannot_walk_transaction_ids_through_documents(boss, staff):
    income = storage.insert_transaction("2026-10-02", "Other money", "in", "Other Income", 5000)
    out = storage.insert_transaction("2026-10-02", "Salary", "out", "Payroll", 3000)
    assert staff.get(f"/api/documents/receipt/{income}").status_code == 403
    assert staff.get(f"/api/documents/cash-voucher/{income}").status_code == 403
    assert staff.get(f"/api/documents/payment-voucher/{out}").status_code == 403
    assert staff.get("/api/documents/receipt/999999").status_code == 403
    assert boss.get(f"/api/documents/receipt/{income}").status_code == 200
    assert boss.get(f"/api/documents/payment-voucher/{out}").status_code == 200


def test_caps(boss, staff, reader):
    assert "ledger" in boss.get("/api/me").json()["caps"]
    assert "ledger" not in staff.get("/api/me").json()["caps"]
    assert reader.get("/api/contacts").status_code == 403
