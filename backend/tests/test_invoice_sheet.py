"""The owner's invoice and receipt layout."""
import pytest

import companies
import course_outlines
import pdf_generator as pg
import storage


@pytest.fixture(autouse=True)
def html(monkeypatch):
    storage.init_db()
    companies.init_db()
    monkeypatch.setattr(pg, "_render", lambda h: h)


def invoice(**k):
    args = dict(items=[{"description": "AIGC 1-to-1 private class", "qty": 1, "unit_price": 700}], status="Paid")
    return pg.render_invoice_pdf("INV-1", "Camelia Lee", "2026-12-23", "2027-01-06", 700, **{**args, **k})


def test_paid_invoice():
    h = invoice(receipt_no="RCP-9")
    assert "Paid (RCP-9)" in h and "- RM 700.00" in h and "RM 0.00" in h
    assert "Format: 1-to-1 private class" in h and "AI Video Editing" in h
    assert "PAYMENT</div>" not in h and "Due: " not in h


def test_unpaid_invoice_keeps_bank_details_and_due_date():
    h = invoice(status="Pending", deposit=200, discount_pct=10)
    assert "Due: 06 January 2027" in h and pg.BANK["Account No."] in h
    assert "- RM 70.00" in h and "- RM 200.00" in h and "RM 430.00" in h


def test_deposit_then_paid():
    h = invoice(deposit=200)
    assert "Deposit paid" in h and "Balance paid" in h and "- RM 500.00" in h and "RM 0.00" in h


@pytest.mark.parametrize("line,names", [
    ("AIGC 1-to-1 private class", ["AIGC"]), ("AIGC", []), ("AI Skills for Research", []),
    ("Vibe Coding — course registration", ["Vibe Coding"]), ("Python Fundamentals", ["Python"]),
    ("Advanced Python", []), ("Machine Learning with Python", ["Machine Learning"]),
    ("Python + Cybersecurity", ["Python", "Cybersecurity"]), ("AI FOR WORKPLACE AND PRODUCTIVITY", ["Workplace"]),
    ("AI for Workplace Productivity — course fee (Johor Bahru)", ["Workplace"]), ("AI for Marketing", ["Marketing"]),
    ("AI 智能客服与工作流程自动化培训", []), ("Course / consulting services", [])])
def test_course_topics(line, names):
    assert [o["name"] for o in course_outlines.find([line])] == names


def test_private_class_wording_and_format():
    topics = lambda l: [t for t, _ in course_outlines.find([l])[0]["topics"]]
    assert "Data preparation" in topics("Machine Learning 1-to-1") and "Data preparation" not in topics("Machine Learning")
    assert course_outlines.split_format("Vibe Coding — course fee") == ("Vibe Coding", "")
    assert course_outlines.split_format("Python (1-to-1 class)") == ("Python", "1-to-1 class")


def test_receipt_names_the_invoice_course():
    inv = {"number": "INV-7", "items": [{"description": "Vibe Coding — course fee"}]}
    h = pg.render_receipt_pdf("RCP-1", "2026-12-23", "Ann", "Deposit — Invoice INV-7 — Ann", 1015.2, invoice=inv)
    assert ">Vibe Coding<" in h and "Deposit for INV-7" in h and "RM 1,015.20" in h
    assert "One Thousand Fifteen and Sen Twenty Only" in h


@pytest.mark.parametrize("n,words", [
    (700, "Seven Hundred Only"), (0.5, "Sen Fifty Only"), (0, "Zero Only"), (10000, "Ten Thousand Only"),
    (19166.04, "Nineteen Thousand One Hundred Sixty-Six and Sen Four Only"), (1128, "One Thousand One Hundred Twenty-Eight Only")])
def test_amount_in_words(n, words):
    assert pg.amount_in_words(n) == words


def test_invoice_finds_its_receipt():
    storage.find_or_create_contact("Zed", "debtor")
    iid = storage.insert_invoice("INV-T77", "Zed", "2026-12-01", "2026-12-15", 50)
    tid = storage.mark_invoice_paid(iid)["_transaction_id"]
    no = storage.get_or_create_document_number("receipt", tid, "RCP")
    assert storage.paid_receipt_number("INV-T77") == no
    assert storage.invoice_for_payment(storage.get_transaction(tid)["description"])["number"] == "INV-T77"
    assert storage.invoice_for_payment("Course fees — Gan") is None and storage.paid_receipt_number("INV-NONE") is None
