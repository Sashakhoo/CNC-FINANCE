"""Vouchers, payslips, statements, quotations and tax drafts share the
invoice/receipt sheet, for both companies."""
import pytest

import borang_b
import companies
import pdf_generator as pg
import receipts
import storage
import tax


@pytest.fixture(autouse=True)
def html(monkeypatch):
    for key in storage.COMPANY_KEYS:
        with storage.use_company(key):
            storage.init_db()
            receipts.init_db()
            borang_b.init_db()
    companies.init_db()
    monkeypatch.setattr(pg, "_render", lambda h: h)


ITEM = {"description": "Python class", "qty": 4, "rate": 500, "gross": 2000, "epf_employee": 220, "epf_employer": 260,
        "socso_employee": 10, "socso_employer": 35, "eis_employee": 4, "eis_employer": 4, "pcb": 15, "net": 1751}


def documents():
    return {
        "payment": pg.render_voucher_pdf("PV-1", "payment", "2026-12-26", "Tan <b>", "Teaching", "Payroll", 240.5),
        "cash": pg.render_voucher_pdf("CV-1", "cash", "2026-12-26", "Ali", "Course fee", "Course Revenue", 800),
        "payslip": pg.render_payslip_pdf("PS-1", "December 2026", {"name": "Siti", "employment_type": "employee", "epf_no": "E1"}, ITEM),
        "advice": pg.render_payslip_pdf("PS-2", "December 2026", {"name": "Siti", "employment_type": "freelance"}, {**ITEM, "net": 2000}),
        "statement": pg.render_tutor_statement_pdf("ST-1", 2026, {"name": "Tan", "ic": "123"}, [
            {"date": "2026-08-30", "description": "Class", "type": "out", "amount": 240},
            {"date": "2026-09-01", "description": "Returned", "type": "in", "amount": 40}]),
        "quote": pg.render_quotation_pdf("QUO-1", "Ali", "2026-12-26", "2027-01-09",
                                         [{"description": "Workshop", "qty": 2, "unit_price": 500}], discount_pct=10),
        "worksheet": pg.render_form_b_worksheet_pdf(tax.form_b_worksheet(2026)),
        "borang": pg.render_borang_b_pdf(borang_b.draft(2026)),
    }


def test_all_use_the_sheet():
    for name, h in documents().items():
        assert "Space Mono" in h and 'class="foot"' in h and 'class="head"' in h, name


def test_figures():
    d = documents()
    assert "Two Hundred Forty and Sen Fifty Only" in d["payment"] and "Approved by" in d["payment"] and "Tan &lt;b&gt;" in d["payment"]
    assert "RECEIVED FROM" in d["cash"] and "Approved by" not in d["cash"]
    assert "- RM 249.00" in d["payslip"] and "RM 1,751.00" in d["payslip"] and "E1" in d["payslip"]
    assert "Payment Advice" in d["advice"] and "STATUTORY" not in d["advice"]
    assert "(40.00)" in d["statement"] and "RM 200.00" in d["statement"] and "2 payments" in d["statement"]
    assert "- RM 100.00" in d["quote"] and "RM 900.00" in d["quote"]


def test_partnership_documents_carry_only_its_own_details():
    main = companies.DEFAULTS["cnc"]
    with storage.use_company("cts"):
        for name, h in documents().items():
            assert "CNC TECHNOLOGY AND SOLUTION" in h and "202603331631" in h, name
            for other in (main["name"], main["reg_no"], main["bank_account_no"], "Codencode.", "codencode.my"):
                assert other not in h, (name, other)
