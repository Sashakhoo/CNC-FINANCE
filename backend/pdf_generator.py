"""
Renders receipts, payment/cash vouchers, and invoices to PDF bytes with
WeasyPrint, matching the house style already used by learn.codencode.my's
documents: codencode.my wordmark, monospace body, thick mint rule under the
letterhead, mint section underlines, a mint "Balance Due" bar, and the
standard PAYMENT / footer block.

Public API (unchanged — the Telegram bot and the dashboard API both call
these):
    render_receipt_pdf(receipt_no, date, payer, description, amount)
    render_voucher_pdf(voucher_no, voucher_type, date, party, description, category, amount)
    render_invoice_pdf(invoice_no, contact, date, due, amount)
"""
import base64
import html as _html
import pathlib
from datetime import date as _date, datetime


def _render(html: str) -> bytes:
    # Imported lazily so the app can boot (and the dashboard/API run) on a
    # machine without the native Pango/Cairo libs — only PDF calls need them.
    from weasyprint import HTML
    return HTML(string=html).write_pdf()


def _logo_data_uri() -> str:
    p = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "assets" / "logo-wordmark.png"
    try:
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
    except OSError:
        return ""


LOGO_URI = _logo_data_uri()

# --- the main company, from its SSM extract. Pages read companies.profile(), which
# starts from these; other companies are in companies.py --------------------------------
BUSINESS_NAME = "CODE N CODE SOLUTION"
BUSINESS_REG_NO = "202603072017 (AS0511861-M)"
BUSINESS_ADDRESS = [
    "1st Floor - Room 16, 117",
    "Jalan Mutiara Emas 10/19",
    "Taman Mount Austin",
    "81100 Johor Bahru",
    "Johor Darul Ta'zim, Malaysia",
]
BUSINESS_CONTACT = "0196811628 • codencodemy@gmail.com"
BUSINESS_SITE = "codencode.my"
BANK = {
    "Bank": "MAYBANK",
    "Account Name": "CODE N CODE SOLUTION",
    "Account No.": "5512 7610 6077",
}


def _companies():
    import companies               # companies.py takes its defaults from the constants above
    return companies


def _biz() -> dict:
    return _companies().profile()


def ssm_line(biz: dict) -> str:
    return f"SSM / Business Registration No.: {biz['reg_no']}"


def contact_line(biz: dict) -> str:
    return " • ".join(x for x in (biz["phone"], biz["email"]) if x)


MINT = "#12d69a"
INK = "#15141a"

BASE_CSS = f"""
@page {{ size: A4; margin: 40px 46px 44px 46px; }}
* {{ box-sizing: border-box; }}
body {{ font-family: 'DejaVu Sans Mono', 'Courier New', 'Noto Sans CJK SC', monospace; color: {INK};
        font-size: 9pt; line-height: 1.5; }}
.head {{ display: flex; justify-content: space-between; align-items: flex-start; }}
.head .logo {{ height: 22px; margin-bottom: 10px; }}
.biz-name {{ font-weight: bold; font-size: 11pt; letter-spacing: 0.5px; }}
.biz-line {{ font-size: 7.5pt; color: #555; }}
.doc-side {{ text-align: right; min-width: 210px; }}
.doc-type {{ font-weight: bold; font-size: 20pt; letter-spacing: 3px; }}
.doc-no {{ font-weight: bold; font-size: 10pt; margin-top: 6px; }}
.doc-meta {{ font-size: 8pt; color: #555; margin-top: 4px; }}
.status {{ display: inline-block; margin-top: 6px; padding: 2px 10px; border-radius: 100px;
          font-size: 7.5pt; font-weight: bold; letter-spacing: 0.5px; }}
.status.paid {{ background: {MINT}; color: #063d2c; }}
.status.pending {{ background: #ffe08a; color: #4a3402; }}
.rule {{ height: 6px; background: {INK}; margin: 14px 0 18px; }}
.rule.mint {{ background: {MINT}; }}
h2.sec {{ font-size: 8pt; font-weight: bold; letter-spacing: 1px; margin: 20px 0 6px;
          padding-bottom: 5px; border-bottom: 2px solid {MINT}; }}
.party-name {{ font-weight: bold; font-size: 10.5pt; margin-bottom: 2px; }}
.muted {{ color: #555; }}
table.items {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
table.items th {{ background: {MINT}; color: #063d2c; text-align: left; padding: 7px 10px;
                  font-size: 8pt; letter-spacing: 0.5px; }}
table.items th.r, table.items td.r {{ text-align: right; }}
table.items td {{ padding: 9px 10px; border-bottom: 1px solid #e6e2d6; vertical-align: top; }}
.subnote {{ color: #555; font-size: 8pt; margin-top: 6px; }}
.totals {{ margin-top: 10px; }}
.totals .row {{ display: flex; justify-content: space-between; padding: 6px 10px; font-size: 9pt; }}
.totals .row.grand {{ font-weight: bold; border-top: 1px solid #cfcabb; }}
.totals .row.due {{ background: {MINT}; color: #063d2c; font-weight: bold; margin-top: 4px;
                    padding: 9px 10px; }}
.pay-grid {{ display: grid; grid-template-columns: 120px 1fr; row-gap: 3px; font-size: 8.5pt; }}
.pay-grid b {{ font-weight: bold; }}
.terms {{ font-size: 8pt; color: #555; margin-top: 12px; }}
.sig-row {{ display: flex; gap: 40px; margin-top: 46px; }}
.sig {{ flex: 1; border-top: 1px solid {INK}; padding-top: 5px; font-size: 8pt; color: #555; }}
.foot {{ margin-top: 26px; padding-top: 12px; border-top: 1px solid #e6e2d6;
         text-align: center; font-size: 7.5pt; color: #777; line-height: 1.7; }}
.foot .strong {{ color: {INK}; font-weight: bold; }}
"""


def _esc(v) -> str:
    return _html.escape(str(v if v is not None else ""))


def _fmt_date(v: str) -> str:
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y"):
        try:
            return datetime.strptime(str(v), f).strftime("%d %B %Y")
        except (ValueError, TypeError):
            pass
    return _esc(v)


def _rm(n) -> str:
    return f"RM {float(n):,.2f}"


def _header(doc_type: str, doc_no: str, meta_rows: list, status: tuple | None) -> str:
    biz = _biz()
    addr = "<br>".join(_esc(l) for l in biz["address"].splitlines())
    logo_uri = _companies().logo_uri()
    logo = f'<img class="logo" src="{logo_uri}">' if logo_uri else ""
    meta = "".join(f"<div>{_esc(k)}: <b>{_esc(v)}</b></div>" for k, v in meta_rows)
    status_html = ""
    if status:
        label, cls = status
        status_html = f'<div class="doc-meta">Status: <span class="status {cls}">{_esc(label)}</span></div>'
    return f"""
    <div class="head">
      <div>
        {logo}
        <div class="biz-name">{_esc(biz["name"])}</div>
        <div class="biz-line">{_esc(ssm_line(biz))}</div>
        <div class="biz-line">{addr}</div>
        <div class="biz-line">{_esc(contact_line(biz))}</div>
        <div class="biz-line">{_esc(biz["website"])}</div>
      </div>
      <div class="doc-side">
        <div class="doc-type">{_esc(doc_type)}</div>
        <div class="doc-no">{_esc(doc_no)}</div>
        <div class="doc-meta">{meta}</div>
        {status_html}
      </div>
    </div>
    <div class="rule"></div>
    """


def _party_block(label: str, name: str, lines: list) -> str:
    extra = "".join(f'<div class="muted">{_esc(l)}</div>' for l in lines if l)
    return f'<h2 class="sec">{_esc(label)}</h2><div class="party-name">{_esc(name)}</div>{extra}'


def _items_table(rows: list, subnotes: list) -> str:
    body = ""
    for desc, qty, unit, amt in rows:
        body += (f'<tr><td>{_esc(desc)}</td><td class="r">{_esc(qty)}</td>'
                 f'<td class="r">{_rm(unit)}</td><td class="r">{_rm(amt)}</td></tr>')
    notes = "".join(f'<div class="subnote">{_esc(n)}</div>' for n in subnotes if n)
    return f"""
    <h2 class="sec">{"COURSE / SERVICE" if _biz()["is_main"] else "SERVICE"}</h2>
    <table class="items">
      <tr><th>Description</th><th class="r">Qty</th><th class="r">Unit Price</th><th class="r">Amount</th></tr>
      {body}
    </table>
    {notes}
    """


def _totals(subtotal: float, total: float, paid: float | None, due_label: str, due: float | None,
           discount_pct: float = 0.0, tax_pct: float = 0.0, paid_label: str = "Amount Paid:",
           paid_rows: list = None) -> str:
    rows = [f'<div class="row"><span>Subtotal:</span><span>{_rm(subtotal)}</span></div>']
    if discount_pct:
        discount_amt = subtotal * discount_pct / 100
        rows.append(f'<div class="row"><span>Discount {discount_pct:g}%:</span><span>-{_rm(discount_amt)}</span></div>')
    if tax_pct:
        after_discount = subtotal * (1 - (discount_pct or 0) / 100)
        tax_amt = after_discount * tax_pct / 100
        rows.append(f'<div class="row"><span>Tax {tax_pct:g}%:</span><span>+{_rm(tax_amt)}</span></div>')
    rows.append(f'<div class="row grand"><span>Total:</span><span>{_rm(total)}</span></div>')
    if paid_rows:                      # e.g. deposit + balance, shown separately
        for label, value in paid_rows:
            rows.append(f'<div class="row"><span>{_esc(label)}</span><span>{_rm(value)}</span></div>')
    elif paid is not None:
        rows.append(f'<div class="row"><span>{_esc(paid_label)}</span><span>{_rm(paid)}</span></div>')
    if due is not None:
        rows.append(f'<div class="row due"><span>{_esc(due_label)}</span><span>{_rm(due)}</span></div>')
    return f'<h2 class="sec">AMOUNT</h2><div class="totals">{"".join(rows)}</div>'


def _remarks_block(remarks: str) -> str:
    if not remarks:
        return ""
    return f'<h2 class="sec">REMARKS</h2><div class="muted">{_esc(remarks)}</div>'


def _payment_block(reference: str) -> str:
    biz = _biz()
    bank = {"Bank": biz["bank_name"], "Account Name": biz["bank_account_name"], "Account No.": biz["bank_account_no"]}
    if not biz["bank_account_no"]:           # no account yet: never show another company's
        bank = {"Bank": "Please contact us for payment details."}
    cells = "".join(f"<b>{_esc(k)}:</b><span>{_esc(v)}</span>" for k, v in bank.items())
    cells += f'<b>Reference:</b><span>{_esc(reference)}</span>'
    return f'<h2 class="sec">PAYMENT</h2><div class="pay-grid">{cells}</div>'


def _footer(doc_no: str, extra_terms: str = "", payment_terms: bool = True,
            thanks: str = None) -> str:
    biz = _biz()
    if thanks is None:
        thanks = "Thank you for learning with us!" if biz["is_main"] else "Thank you for your business!"
    reach = " • ".join(x for x in (biz["website"], biz["email"], biz["phone"]) if x)
    today = _date.today().strftime("%d %B %Y")
    standard_terms = (
        '<div><b>Payment Terms:</b> Payment is due within 14 days from the issue date.</div>'
        '<div><b>Proof of Payment:</b> Kindly send your payment receipt via WhatsApp or email after payment.</div>'
    ) if payment_terms else ""
    return f"""
    <div class="terms">
      {extra_terms}
      {standard_terms}
    </div>
    <div class="foot">
      <div><span class="strong">{_esc(biz["name"])}</span> • SSM No.: {_esc(biz["reg_no"])}</div>
      <div>{_esc(reach)}</div>
      {f"<div>{_esc(thanks)}</div>" if thanks else ""}
      <div><i>This is a computer-generated document. No signature is required.</i></div>
      <div>{_esc(doc_no)} • Generated {today}</div>
    </div>
    """


def _page(*sections: str) -> bytes:
    body = "".join(sections)
    return _render(f"<html><head><meta charset='utf-8'><style>{BASE_CSS}</style></head>"
                   f"<body>{body}</body></html>")


# --- public API -------------------------------------------------------------

def render_receipt_pdf(receipt_no: str, date: str, payer: str, description: str, amount: float) -> bytes:
    d = _fmt_date(date)
    return _page(
        _header("RECEIPT", receipt_no,
                [("Issued", d), ("Date Paid", d)], ("PAID", "paid")),
        _party_block("BILL TO", payer or "—", []),
        _items_table([(description, 1, amount, amount)],
                     [f"Payment Method: Bank Transfer", f"Date Paid: {d}"]),
        _totals(amount, amount, amount, "Balance Due:", 0.0),
        _payment_block(receipt_no),
        _footer(receipt_no),
    )


def render_invoice_pdf(invoice_no: str, contact: str, date: str, due: str, amount: float,
                       description: str = None, status: str = "Pending",
                       email: str = None, phone: str = None,
                       discount_pct: float = 0.0, remarks: str = None,
                       items: list = None, attention: str = None, company: str = None,
                       address: str = None, reference_no: str = None, sales_type: str = None,
                       sales_person: str = None, tax_pct: float = 0.0, deposit: float = 0.0) -> bytes:
    """`items`, if given, is a list of {description, qty, unit_price} dicts
    rendered as separate rows (matching a multi-service quotation/invoice).
    Falls back to a single row built from description/amount otherwise.

    attention/company/address/reference_no/sales_type/sales_person/tax_pct
    mirror the xlsm Invoice template's fields — each is optional and simply
    omitted from the PDF when blank."""
    paid = (status or "").lower() == "paid"
    deposit = float(deposit or 0)
    status_pill = ("PAID", "paid") if paid else (("DEPOSIT PAID", "pending") if deposit else ("PENDING", "pending"))
    if items:
        rows = [(it["description"], it.get("qty", 1) or 1, it.get("unit_price", 0) or 0,
                 (it.get("qty", 1) or 1) * (it.get("unit_price", 0) or 0)) for it in items]
        subtotal = sum(r[3] for r in rows)
    else:
        rows = [(description or ("Course / consulting services" if _biz()["is_main"] else "Services"), 1, amount, amount)]
        subtotal = amount
    after_discount = subtotal * (1 - (discount_pct or 0) / 100)
    total = after_discount * (1 + (tax_pct or 0) / 100)
    meta_rows = [("Issued", _fmt_date(date)), ("Due", _fmt_date(due))]
    if reference_no:
        meta_rows.append(("Reference No", reference_no))
    if sales_type:
        meta_rows.append(("Sales Type", sales_type))
    if sales_person:
        meta_rows.append(("Sales Person", sales_person))
    party_name = company or contact or "—"
    party_lines = [attention and f"Attn: {attention}", address, email, phone]
    return _page(
        _header("INVOICE", invoice_no, meta_rows, status_pill),
        _party_block("BILL TO", party_name, party_lines),
        _items_table(rows, []),
        _totals(subtotal, total, total if paid else min(deposit, total), "Balance Due:",
                0.0 if paid else max(0.0, total - deposit), discount_pct, tax_pct,
                paid_label="Less: Deposit Paid:" if deposit and not paid else "Amount Paid:",
                paid_rows=[("Deposit Paid:", min(deposit, total)), ("Balance Paid:", max(0.0, total - deposit))]
                if paid and deposit else None),
        _remarks_block(remarks),
        _payment_block(invoice_no),
        _footer(invoice_no),
    )


def render_quotation_pdf(quote_no: str, contact: str, date: str, valid_until: str,
                         items: list, discount_pct: float = 0.0, remarks: str = None,
                         email: str = None, phone: str = None, tax_pct: float = 0.0,
                         attention: str = None, company: str = None, address: str = None,
                         reference_no: str = None, sales_person: str = None, status: str = None) -> bytes:
    """A quotation is not billed and never touches the ledger — it's a sales
    document only. `items`: list of {description, qty, unit_price}."""
    rows = [(it["description"], it.get("qty", 1) or 1, it.get("unit_price", 0) or 0,
             (it.get("qty", 1) or 1) * (it.get("unit_price", 0) or 0)) for it in items]
    subtotal = sum(r[3] for r in rows)
    total = subtotal * (1 - (discount_pct or 0) / 100) * (1 + (tax_pct or 0) / 100)
    meta = [("Issued", _fmt_date(date))]
    if valid_until:
        meta.append(("Valid Until", _fmt_date(valid_until)))
    if reference_no:
        meta.append(("Reference No", reference_no))
    if sales_person:
        meta.append(("Sales Person", sales_person))
    pill = ("ACCEPTED", "paid") if status == "Accepted" else ("QUOTATION", "pending")
    validity = (f"This quotation is valid until {_esc(_fmt_date(valid_until))}." if valid_until
                else "This quotation is valid for 14 days from the issue date.")
    return _page(
        _header("QUOTATION", quote_no, meta, pill),
        _party_block("QUOTED TO", company or contact or "—",
                     [attention and f"Attn: {attention}", address, email, phone]),
        _items_table(rows, []),
        _totals(subtotal, total, None, "Quotation Total:", total, discount_pct, tax_pct),
        _remarks_block(remarks),
        _payment_block(quote_no),
        _footer(quote_no, payment_terms=False, extra_terms=(
            f'<div><b>Quotation Validity:</b> {validity}</div>'
            '<div><b>Confirmation:</b> Kindly confirm acceptance via WhatsApp or email to proceed with scheduling.</div>'
        )),
    )


def render_voucher_pdf(voucher_no: str, voucher_type: str, date: str, party: str,
                       description: str, category: str, amount: float) -> bytes:
    is_payment = voucher_type == "payment"
    doc_type = "PAYMENT VOUCHER" if is_payment else "CASH VOUCHER"
    party_label = "PAID TO" if is_payment else "RECEIVED FROM"
    due_label = "Amount Paid:" if is_payment else "Amount Received:"
    sig = ""
    if is_payment:
        sig = ('<div class="sig-row"><div class="sig">Prepared By</div>'
               '<div class="sig">Approved By</div></div>')
    return _page(
        _header(doc_type, voucher_no, [("Date", _fmt_date(date))], None),
        _party_block(party_label, party or "—", [f"Account / Category: {category}"]),
        _items_table([(description, 1, amount, amount)], []),
        _totals(amount, amount, None, due_label, amount),
        _payment_block(voucher_no) if not is_payment else "",
        sig,
        _footer(voucher_no),
    )

# NOTE: certificates are NOT generated here. learn.codencode.my already
# issues them (its own "Certificate of Achievement" design, its own
# CC-### numbering, a real learn.codencode.my/verify/<no> page per
# certificate) — regenerating a lookalike PDF locally would risk a fake or
# mismatched number/QR link on a document meant to prove something. The
# Telegram bot's /cert command instead fetches the exact already-issued PDF
# via lms_sync.fetch_certificate_pdf() and relays it byte-for-byte.


# --- payslip --------------------------------------------------------------
# Unlike certificates, payslips are entirely this system's own record (no
# external system already issues them), so generating them here is correct.

def _payslip_row(label: str, value, bold: bool = False) -> str:
    cls = ' style="font-weight:bold;"' if bold else ""
    return f'<div class="row"{cls}><span>{_esc(label)}:</span><span>{_rm(value)}</span></div>'


def render_payslip_pdf(payslip_no: str, period_label: str, teacher: dict, item: dict) -> bytes:
    """teacher: a storage.get_teacher()-shaped dict (name/employment_type/
    epf_no/socso_no). item: a storage.get_payroll_items()-shaped row (gross/
    epf_employee/epf_employer/socso_employee/socso_employer/eis_employee/
    eis_employer/pcb/net/description/qty/rate).

    For a freelance teacher, deductions are all zero (see payroll.py) so the
    slip just shows gross = net with no statutory section — it's really a
    payment advice rather than a payslip, but uses the same layout."""
    is_employee = teacher.get("employment_type") == "employee"
    meta_rows = [("Period", period_label), ("Date", _fmt_date(_date.today().isoformat()))]
    id_lines = [f"Employment: {'Employee' if is_employee else 'Freelance / Contract'}"]
    if is_employee and teacher.get("epf_no"):
        id_lines.append(f"EPF No.: {teacher['epf_no']}")
    if is_employee and teacher.get("socso_no"):
        id_lines.append(f"SOCSO No.: {teacher['socso_no']}")

    earnings_rows = f'<tr><td>{_esc(item.get("description") or "Wages")}</td>' \
                    f'<td class="r">{_esc(item.get("qty", 1))}</td>' \
                    f'<td class="r">{_rm(item.get("rate", 0))}</td>' \
                    f'<td class="r">{_rm(item["gross"])}</td></tr>'
    earnings_table = f"""
    <h2 class="sec">EARNINGS</h2>
    <table class="items">
      <tr><th>Description</th><th class="r">Qty</th><th class="r">Rate</th><th class="r">Amount</th></tr>
      {earnings_rows}
    </table>
    """

    deductions_html = ""
    if is_employee:
        deductions_html = f"""
        <h2 class="sec">STATUTORY DEDUCTIONS (EMPLOYEE SHARE)</h2>
        <div class="totals">
          {_payslip_row("EPF", item["epf_employee"])}
          {_payslip_row("SOCSO", item["socso_employee"])}
          {_payslip_row("EIS", item["eis_employee"])}
          {_payslip_row("PCB (income tax)", item["pcb"])}
        </div>
        <h2 class="sec">EMPLOYER CONTRIBUTIONS (not deducted from pay)</h2>
        <div class="totals">
          {_payslip_row("EPF", item["epf_employer"])}
          {_payslip_row("SOCSO", item["socso_employer"])}
          {_payslip_row("EIS", item["eis_employer"])}
        </div>
        """

    net_html = f"""
    <div class="totals" style="margin-top:10px;">
      <div class="row due"><span>Net Pay:</span><span>{_rm(item["net"])}</span></div>
    </div>
    """

    return _page(
        _header("PAYSLIP", payslip_no, meta_rows, None),
        _party_block("PAID TO", teacher.get("name") or "—", id_lines),
        earnings_table,
        deductions_html,
        net_html,
        _footer(payslip_no, payment_terms=False),
    )


def _ws_table(rows: list, head: tuple = ("Form B field", "Amount")) -> str:
    """rows: (label, amount_or_None, css_class) — class '' / 'sub' / 'total'."""
    body = ""
    for label, amt, cls in rows:
        if amt is None:
            val = ""
        elif round(amt, 2) < 0:
            val = f"({_rm(-amt)})"
        else:
            val = _rm(abs(amt))
        body += f'<tr class="{cls}"><td>{_esc(label)}</td><td class="r">{val}</td></tr>'
    return (f'<table class="items ws"><tr><th>{_esc(head[0])}</th><th class="r">{_esc(head[1])}</th></tr>'
            f'{body}</table>')


WS_CSS = """
<style>
table.ws td { padding: 5px 10px; }
table.ws td.r { white-space: nowrap; }
table.ws tr.sub td { color: #555; font-size: 8pt; padding: 2px 10px 2px 26px; border-bottom: none; }
table.ws tr.total td { font-weight: bold; border-top: 1px solid #cfcabb; }
table.ws tr.key td { font-weight: bold; background: #e7f9f2; }
.ws-note { font-size: 7.5pt; color: #555; margin-top: 6px; }
</style>
"""


def render_form_b_worksheet_pdf(ws: dict) -> bytes:
    """Figures for the MyTax e-Filing Form B, laid out in the order the
    form asks for them. `ws` comes from tax.form_b_worksheet()."""
    ya = ws["year"]
    doc_no = f"FORM-B-YA{ya}"
    pl, adj, rel, tax, bs = ws["pl"], ws["adjustment"], ws["reliefs"], ws["tax"], ws["balance_sheet"]
    today = _date.today().strftime("%d %B %Y")

    pl_rows = [("Gross sales / course fees", pl["gross_sales"], "")]
    if pl["returns"]:
        pl_rows.append(("Less refunds to customers", -pl["returns"], ""))
    pl_rows.append(("Sales / turnover", pl["turnover"], "total"))
    pl_rows.append(("Cost of sales (no stock held)", 0.0, ""))
    pl_rows.append(("Gross profit", pl["turnover"], "total"))
    pl_rows.append(("Other business income", pl["total_other_income"], ""))
    if len(pl["other_income"]) > 1:
        pl_rows += [(c, a, "sub") for c, a in pl["other_income"]]
    for label, amt, items in pl["expense_lines"]:
        pl_rows.append((label, amt, ""))
        if len(items) > 1:
            pl_rows += [(c, a, "sub") for c, a in items]
    pl_rows.append(("Total expenses", pl["total_expenses"], "total"))
    pl_rows.append(("Net profit / (loss)", pl["net_profit"], "key"))

    adj_rows = [
        ("Net profit per accounts", adj["net_profit"], ""),
        ("Add: non-allowable expenses (drawings already excluded above)", 0.0, ""),
        ("Adjusted income", adj["adjusted"], "total"),
        ("Less: capital allowances (from your asset schedule, not computed)", 0.0, ""),
        ("Statutory income from business", adj["adjusted"], "key"),
    ]

    rel_rows = [("Individual (automatic)", rel["individual"], "")]
    for key, label in (("epf", "EPF + life insurance"), ("socso", "SOCSO / EIS"),
                       ("lifestyle", "Lifestyle"), ("other", "Other reliefs")):
        if rel[key]:
            rel_rows.append((label, rel[key], ""))
    rel_rows.append(("Total reliefs", rel["total"], "total"))

    tax_rows = [
        ("Total income (statutory business income, no other sources)", adj["adjusted"], ""),
        ("Less total reliefs", -rel["total"], ""),
        ("Chargeable income", tax["chargeable"], "key"),
    ]
    for lower, upper, rate, amt in tax["bands"]:
        span = f"{lower:,.0f} – {upper:,.0f}" if upper != float("inf") else f"above {lower:,.0f}"
        tax_rows.append((f"{rate * 100:g}% on {span}", amt, "sub"))
    tax_rows += [
        ("Income tax on chargeable income", tax["gross"], "total"),
        ("Less rebate (chargeable income ≤ RM35,000)" if tax["chargeable"] <= 35000
         else "Rebate (not eligible, chargeable income > RM35,000)", -tax["rebate"], ""),
        ("Less zakat paid", -tax["zakat"], ""),
        ("Tax payable", tax["payable"], "key"),
    ]

    bs_rows = [
        ("Fixed assets (net book value)", bs["fixed_assets"], ""),
        ("Trade debtors", bs["debtors"], ""),
        ("Cash in hand and at bank", bs["cash"], ""),
        ("Total assets", bs["total_assets"], "total"),
        ("Trade creditors", bs["creditors"], ""),
        ("Loans", bs.get("loans", 0.0), ""),
        ("Total liabilities", bs["creditors"] + bs.get("loans", 0.0), "total"),
        ("Capital brought forward / contributed (balancing figure)", bs["capital_bf"], ""),
        ("Add: capital introduced by owner", bs.get("capital_in", 0.0), ""),
        ("Add: net profit for the year", bs["net_profit"], ""),
        ("Less: drawings", -bs["drawings"], ""),
        ("Capital carried forward", bs["capital_cf"], "key"),
    ]

    body = (
        WS_CSS
        + _header("FORM B WORKSHEET", f"Year of Assessment {ya}",
                  [("Basis period", f"1 Jan – 31 Dec {ya}"), ("Prepared", today)], None)
        + '<div class="muted">Figures for LHDN MyTax e-Filing (Form B, individual with business income). '
          'Copy each amount into the matching field. This worksheet is not submitted to LHDN.</div>'
        + '<h2 class="sec">1. PROFIT &amp; LOSS (FINANCIAL PARTICULARS OF BUSINESS)</h2>' + _ws_table(pl_rows)
        + '<h2 class="sec">2. BUSINESS INCOME ADJUSTMENT</h2>' + _ws_table(adj_rows)
        + '<h2 class="sec">3. RELIEFS</h2>' + _ws_table(rel_rows)
        + '<h2 class="sec">4. TAX COMPUTATION</h2>' + _ws_table(tax_rows)
        + '<h2 class="sec">5. BALANCE SHEET (FINANCIAL PARTICULARS OF BUSINESS)</h2>' + _ws_table(bs_rows)
        + '<div class="ws-note">Cash is the ledger balance at year end. Debtors, creditors and fixed assets are the '
          'values currently recorded in the system. Keep receipts for every expense and relief claimed for 7 years. '
          f'Form B for YA {ya} is due 30 June {int(ya) + 1}. Estimate only — confirm on MyTax before submitting.</div>'
        + _footer(doc_no, payment_terms=False, thanks="")
    )
    return _page(body)


def render_tutor_statement_pdf(doc_no: str, year: int, tutor: dict, payments: list) -> bytes:
    """Yearly statement of fees paid to a freelance tutor (not employment,
    so no EA form). `payments`: ledger transactions; an "in" row is money
    the tutor returned and is shown negative."""
    lines = []
    if tutor.get("ic"):
        lines.append(f"IC No.: {tutor['ic']}")
    if tutor.get("tax_no"):
        lines.append(f"Income Tax No.: {tutor['tax_no']}")
    lines += (tutor.get("address") or "").splitlines()
    contact = " • ".join(v for v in (tutor.get("phone"), tutor.get("email")) if v)
    if contact:
        lines.append(contact)

    body, total = "", 0.0
    for t in payments:
        amt = float(t["amount"]) * (1 if t["type"] == "out" else -1)
        total += amt
        shown = _rm(amt) if amt >= 0 else f"({_rm(-amt)})"
        body += (f'<tr><td>{_fmt_date(t["date"])}</td><td>{_esc(t["description"])}</td>'
                 f'<td class="r">{shown}</td></tr>')
    table = f"""
    <h2 class="sec">FEES PAID IN {year}</h2>
    <table class="items">
      <tr><th>Date</th><th>Description</th><th class="r">Amount</th></tr>
      {body}
    </table>
    """
    totals = (f'<div class="totals"><div class="row due"><span>Total fees paid in {year}:</span>'
              f'<span>{_rm(total)}</span></div></div>')
    terms = (
        f'<div><b>Nature of payment:</b> Fees for teaching services provided as an independent '
        f'(freelance) tutor, paid per class. This is not employment income; no EPF, SOCSO or PCB was deducted.</div>'
        f'<div><b>For your tax return:</b> Declare this amount as your own business / other income for '
        f'YA {year}.</div>'
    )
    return _page(
        _header("PAYMENT STATEMENT", doc_no,
                [("Period", f"1 Jan – 31 Dec {year}"), ("Issued", _date.today().strftime("%d %B %Y"))], None),
        _party_block("PAID TO", tutor["name"], lines),
        table,
        totals,
        _footer(doc_no, extra_terms=terms, payment_terms=False, thanks="Thank you for teaching with us!"),
    )
