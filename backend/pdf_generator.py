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

import course_outlines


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


# --- the sheet every document here is printed on --------------------------------
# The owner's own invoice/receipt layout: Space Mono, mint rule, two columns,
# optional course details. (The quotation builder has its own, in quote_pdf.py.)

FONT_DIR = pathlib.Path(__file__).resolve().parent / "fonts"

SHEET_CSS = "".join(
    f"@font-face {{ font-family: 'Space Mono'; font-weight: {w}; src: url('{(FONT_DIR / f).as_uri()}'); }}\n"
    for w, f in ((400, "SpaceMono-Regular.ttf"), (700, "SpaceMono-Bold.ttf"))
) + """
@page { size: A4; margin: 45pt 48pt 104pt 48pt; @bottom-center { content: element(foot); width: 100%; } }
* { box-sizing: border-box; }
body { font-family: 'Space Mono', 'DejaVu Sans Mono', 'Courier New', 'Noto Sans CJK SC', monospace;
       margin: 0; color: #111; font-size: 9.375pt; line-height: 15pt; }
table { width: 100%; border-collapse: collapse; }
td, th { padding: 0; vertical-align: top; text-align: left; font-weight: normal; }
.r { text-align: right; }
.head { border-bottom: 2.25pt solid #00dcb4; }
.head td { padding-bottom: 16pt; }
.logo { height: 24pt; max-width: 200pt; display: block; margin-bottom: 5pt; }
.co { font-weight: bold; font-size: 11.25pt; }
.small { font-size: 8.25pt; line-height: 13pt; color: #555; }
.no { font-weight: bold; font-size: 12.75pt; line-height: 19pt; margin-bottom: 4pt; }
.lbl { font-size: 8.25pt; line-height: 12pt; letter-spacing: .75pt; color: #6b6b6b;
       border-bottom: .75pt solid #e5e5e5; padding-bottom: 5pt; margin: 20pt 0 8pt; }
.parties td { width: 50%; }
.parties td:first-child { padding-right: 9pt; }
.parties td:last-child { padding-left: 9pt; }
.name { font-weight: bold; font-size: 11.25pt; line-height: 17pt; }
.pre { white-space: pre-line; }
.topics { margin-top: 7pt; }
.topics td { border-bottom: .75pt solid #f0f0f0; padding: 5pt 0; color: #444; }
.topics tr { page-break-inside: avoid; }
.topics td.n { width: 16.5pt; font-weight: bold; color: #00866b; }
.topics b { color: #111; }
.lines { margin-top: 18pt; }
.lines th { font-size: 8.25pt; letter-spacing: .75pt; color: #6b6b6b; padding-bottom: 6pt; }
.lines th, .lines td { border-bottom: .75pt solid #e5e5e5; }
.lines td { padding: 6.5pt 8pt 6.5pt 0; }
.lines td:last-child { padding-right: 0; }
.lines th.r:not(:last-child) { padding-right: 8pt; }
.lines tr, .sums, .paid-box { page-break-inside: avoid; }
.sums { width: 232.5pt; margin: 10.5pt 0 0 auto; }
.sums td { padding: 3pt 0; }
.sums tr.b td.r { font-weight: bold; }
.sums .due { margin-top: 5pt; background: #effcf9; border-top: 2.25pt solid #00dcb4; }
.sums .due td { padding: 9pt; font-size: 12pt; font-weight: bold; color: #00866b; }
.paid-box { margin-top: 19pt; background: #effcf9; border-left: 3pt solid #00dcb4; }
.paid-box td { padding: 11pt 15pt; vertical-align: middle; }
.big { font-size: 21pt; line-height: 28pt; font-weight: bold; color: #00866b; }
.pill { display: inline-block; background: #167a27; color: #fff; font-weight: bold; border-radius: 11pt; padding: 3pt 12pt; }
.bank td { padding: 1pt 0; }
.bank td:first-child { width: 110pt; color: #6b6b6b; }
.box { margin-top: 19pt; }
.sign { margin-top: 62pt; page-break-inside: avoid; }
.sign td { width: 50%; }
.sign div { border-top: .75pt solid #111; padding-top: 5pt; margin-right: 18pt; }
.lines tr.sub td { color: #555; font-size: 8.25pt; padding: 1.5pt 8pt 1.5pt 0; border-bottom: none; }
.lines tr.sub td.i { padding-left: 14pt; }
.lines tr.sub td.r { padding-right: 0; }
.lines tr.total td { font-weight: bold; }
.lines tr.key td { font-weight: bold; background: #effcf9; color: #00866b; }
.lines.tight { margin-top: 0; }
.lines.tight td { padding-top: 4pt; padding-bottom: 4pt; }
.lines .nw { white-space: nowrap; }
.warn { margin: 0; padding-left: 14pt; }
.acct .lbl { margin: 11pt 0 3pt; }
.acct .lines td { padding-top: 1pt; padding-bottom: 1pt; line-height: 13pt; }
.acct .lines tr.total, .acct .lines tr.key { page-break-before: avoid; }
.acct .sign { margin-top: 48pt; }
.foot { position: running(foot); border-top: .75pt solid #e5e5e5; padding-top: 10pt; text-align: center;
        font-size: 7.875pt; line-height: 12.6pt; color: #666; }
"""

_ONES = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen")
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    for size, name in ((1_000_000, "Million"), (1000, "Thousand"), (100, "Hundred")):
        if n >= size:
            rest = _words(n % size)
            return f"{_words(n // size)} {name}" + (f" {rest}" if rest else "")


def amount_in_words(amount: float) -> str:
    """1015.20 -> "One Thousand Fifteen and Sen Twenty Only"."""
    ringgit, sen = divmod(round(float(amount) * 100), 100)
    parts = [_words(ringgit)] if ringgit else ([] if sen else ["Zero"])
    if sen:
        parts.append(f"Sen {_words(sen)}")
    return " and ".join(parts) + " Only"


def _phone(v: str) -> str:
    return f"{v[:3]}-{v[3:6]} {v[6:]}" if v.isdigit() and len(v) == 10 and v.startswith("01") else v


def _sheet_head(kind: str, no: str, meta: list) -> str:
    biz, logo_uri = _biz(), _companies().logo_uri()
    logo = f'<img class="logo" src="{logo_uri}">' if logo_uri else ""
    name = "" if biz["is_main"] else f'<div class="co">{_esc(biz["name"])}</div>'
    rows = "".join(f"<div>{_esc(k)}: {_esc(v)}</div>" for k, v in meta)
    return f"""<table class="head"><tr><td>{logo}{name}
        <div class="small">{_esc(kind)} · SSM No. {_esc(biz["reg_no"])}</div></td>
      <td class="r"><div class="no">{_esc(no)}</div><div class="small">{rows}</div></td></tr></table>"""


def _sheet_columns(label: str, name: str, details: list, right_label: str, right: str) -> str:
    left = "".join(f'<div class="pre">{_esc(d)}</div>' for d in details if d)
    return f"""<table class="parties"><tr>
        <td><div class="lbl">{_esc(label)}</div><div class="name">{_esc(name)}</div>{left}</td>
        <td><div class="lbl">{_esc(right_label)}</div>{right}</td></tr></table>"""


def _sheet_parties(label: str, name: str, details: list, courses: list, note: str = "") -> str:
    main = _biz()["is_main"]
    right, courses = "", list(dict.fromkeys(courses))
    more = len(courses) - 3 if len(courses) > 4 else 0
    for line in courses[:3] if more else courses:
        course, fmt = course_outlines.split_format(line) if main else (line, "")
        right += f'<div class="name">{_esc(course)}</div>' + (f"<div>Format: {_esc(fmt)}</div>" if fmt else "")
    if more:
        right += f"<div>and {more} more</div>"
    if note:
        right += f"<div>{_esc(note)}</div>"
    return _sheet_columns(label, name, details, "COURSE" if main else "SERVICE", right)


def _sheet_lines(head: list, rows: list) -> str:
    """head: (title, is it a number?). Cells are text; the first column is bold."""
    th = "".join(f'<th{" class=r" if num else ""}>{_esc(t)}</th>' for t, num in head)
    body = "".join("<tr>" + "".join(
        f'<td class="r nw">{_esc(c)}</td>' if num else f"<td>{f'<b>{_esc(c)}</b>' if i == 0 else _esc(c)}</td>"
        for i, (c, (_, num)) in enumerate(zip(row, head))) + "</tr>" for row in rows)
    return f'<table class="lines"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def _sheet_sums(sums: list, due_label: str = "", due=None) -> str:
    """sums: (label, text, class). `due` is the highlighted line at the end."""
    rows = "".join(f'<tr class="{c}"><td>{_esc(k)}</td><td class="r">{_esc(v)}</td></tr>' for k, v, c in sums)
    box = "" if due is None else (f'<table class="due"><tr><td>{_esc(due_label)}</td>'
                                  f'<td class="r">{_rm(due)}</td></tr></table>')
    return f'<div class="sums"><table>{rows}</table>{box}</div>'


def _sheet_amount(label: str, amount: float, pill: str = "") -> str:
    tag = f'<td class="r"><span class="pill">{_esc(pill)}</span></td>' if pill else ""
    return f"""<table class="paid-box"><tr><td>
              <div>{_esc(label)}</div><div class="big">{_rm(amount)}</div>
              <div>Ringgit Malaysia: {_esc(amount_in_words(amount))}</div>
            </td>{tag}</tr></table>"""


def _sheet_outline(courses: list) -> str:
    if not _biz()["is_main"]:
        return ""
    out = ""
    found = course_outlines.find(courses)
    for o in found:
        topics = "".join(f'<tr><td class="n">{i}</td><td>{f"<b>{_esc(t)}</b><br>{_esc(d)}" if d else _esc(t)}</td></tr>'
                         for i, (t, d) in enumerate(o["topics"], 1))
        out += (f'<div class="lbl">COURSE DETAILS{f" · {_esc(o['name'].upper())}" if len(found) > 1 else ""}</div><div>{_esc(o["intro"])}</div>'
                f'<table class="topics">{topics}</table>')
    return out


def _sheet_payment(reference: str, slip: bool = True) -> str:
    biz = _biz()
    rows = [("Bank", biz["bank_name"]), ("Account name", biz["bank_account_name"]),
            ("Account no.", biz["bank_account_no"])]
    if not biz["bank_account_no"]:           # no account yet: never show another company's
        rows = [("Bank", "Please contact us for payment details.")]
    rows.append(("Reference", reference))
    cells = "".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in rows)
    return (f'<div style="page-break-inside: avoid"><div class="lbl">PAYMENT</div><table class="bank">{cells}</table>'
            + ('<div class="small" style="margin-top: 6pt">Please send your payment slip by WhatsApp or email '
               'after payment.</div>' if slip else "") + "</div>")


def _sheet(title: str, *sections: str, thanks: str) -> bytes:
    biz = _biz()
    address = ", ".join(l.strip().rstrip(",") for l in biz["address"].splitlines() if l.strip())
    address = address.replace(" Darul Ta'zim, Malaysia", "")          # keeps it to one line
    reach = " · ".join(x for x in (biz["website"], _phone(biz["phone"] or "")) if x)
    # The footer comes first so WeasyPrint repeats it from page 1 on.
    foot = f"""<div class="foot"><div><b>{_esc(biz["name"])}</b> · SSM No. {_esc(biz["reg_no"])}</div>
      <div>{_esc(address)}</div><div>{_esc(reach)}</div><div>{_esc(thanks)}</div></div>"""
    return _render(f"<html><head><meta charset='utf-8'><title>{_esc(title)}</title><style>{SHEET_CSS}</style></head>"
                   f"<body>{foot}{''.join(sections)}</body></html>")


ITEM_HEAD = [("DESCRIPTION", False), ("QTY", True), ("UNIT (RM)", True), ("AMOUNT (RM)", True)]


def _item_cells(rows: list) -> list:
    return [(d, q, f"{float(u):,.2f}", f"{float(t):,.2f}") for d, q, u, t in rows]


# --- public API -------------------------------------------------------------

def render_receipt_pdf(receipt_no: str, date: str, payer: str, description: str, amount: float,
                       invoice: dict = None) -> bytes:
    """`invoice` is the invoice this money was paid against, if any: the
    receipt then names its courses instead of the ledger description."""
    note = ""
    if invoice:
        lines = [it["description"] for it in invoice.get("items") or []] or [invoice.get("description") or description]
        part = "Deposit for" if (description or "").startswith("Deposit") else "Payment for"
        note = f"{part} {invoice['number']}"
    else:
        lines = [description or "—"]
    return _sheet(
        receipt_no,
        _sheet_head("Official Receipt", receipt_no, [("Issued", _fmt_date(date))]),
        _sheet_parties("RECEIVED FROM", payer or "—", [], lines, note),
        _sheet_outline(lines),
        _sheet_amount("Amount Paid", amount, "PAID"),
        thanks="This is an official receipt. Please retain for your records.",
    )


def render_invoice_pdf(invoice_no: str, contact: str, date: str, due: str, amount: float,
                       description: str = None, status: str = "Pending",
                       email: str = None, phone: str = None,
                       discount_pct: float = 0.0, remarks: str = None,
                       items: list = None, attention: str = None, company: str = None,
                       address: str = None, reference_no: str = None, sales_type: str = None,
                       sales_person: str = None, tax_pct: float = 0.0, deposit: float = 0.0,
                       receipt_no: str = None) -> bytes:
    """`items`, if given, is a list of {description, qty, unit_price} dicts
    rendered as separate rows (matching a multi-service quotation/invoice).
    Falls back to a single row built from description/amount otherwise.

    attention/company/address/reference_no/sales_type/sales_person/tax_pct
    mirror the xlsm Invoice template's fields — each is optional and simply
    omitted from the PDF when blank. `receipt_no` is the receipt already
    issued for a single full payment."""
    paid = (status or "").lower() == "paid"
    deposit = float(deposit or 0)
    if items:
        rows = [(it["description"], it.get("qty", 1) or 1, it.get("unit_price", 0) or 0,
                 (it.get("qty", 1) or 1) * (it.get("unit_price", 0) or 0)) for it in items]
    else:
        rows = [(description or ("Course / consulting services" if _biz()["is_main"] else "Services"), 1, amount, amount)]
    subtotal = sum(r[3] for r in rows)
    discount = subtotal * (discount_pct or 0) / 100
    tax = (subtotal - discount) * (tax_pct or 0) / 100
    total = subtotal - discount + tax
    deposit = min(deposit, total)
    balance = 0.0 if paid else total - deposit

    sums = []
    if discount or tax:
        sums.append(("Subtotal", _rm(subtotal), ""))
    if discount:
        sums.append((f"Discount {discount_pct:g}%", f"- {_rm(discount)}", ""))
    if tax:
        sums.append((f"Tax {tax_pct:g}%", _rm(tax), ""))
    sums.append(("Total", _rm(total), "b"))
    if deposit:
        sums.append(("Deposit paid", f"- {_rm(deposit)}", ""))
    if paid and total - deposit > 0.004:
        label = "Balance paid" if deposit else (f"Paid ({receipt_no})" if receipt_no else "Paid")
        sums.append((label, f"- {_rm(total - deposit)}", ""))

    meta = [("Issued", _fmt_date(date))]
    if not paid and due:
        meta.append(("Due", _fmt_date(due)))
    meta += [(k, v) for k, v in (("Reference", reference_no), ("Sales type", sales_type),
                                 ("Sales person", sales_person)) if v]
    lines = [r[0] for r in rows]
    return _sheet(
        invoice_no,
        _sheet_head("Invoice", invoice_no, meta),
        _sheet_parties("BILL TO", company or contact or "—",
                       [attention and f"Attn: {attention}", address, email, phone], lines),
        _sheet_outline(lines),
        _sheet_lines(ITEM_HEAD, _item_cells(rows)),
        _sheet_sums(sums, "Balance Due", balance),
        f'<div class="lbl">REMARKS</div><div class="pre">{_esc(remarks)}</div>' if remarks else "",
        "" if paid else _sheet_payment(invoice_no),
        thanks="Thank you for learning with Codencode." if _biz()["is_main"] else "Thank you for your business.",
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
        meta.append(("Valid until", _fmt_date(valid_until)))
    meta += [(k, v) for k, v in (("Reference", reference_no), ("Sales person", sales_person)) if v]
    discount = subtotal * (discount_pct or 0) / 100
    sums = [("Subtotal", _rm(subtotal), "")] if discount or tax_pct else []
    if discount:
        sums.append((f"Discount {discount_pct:g}%", f"- {_rm(discount)}", ""))
    if tax_pct:
        sums.append((f"Tax {tax_pct:g}%", _rm((subtotal - discount) * tax_pct / 100), ""))
    validity = (f"This quotation is valid until {_fmt_date(valid_until)}." if valid_until
                else "This quotation is valid for 14 days from the issue date.")
    lines = [r[0] for r in rows]
    return _sheet(
        quote_no,
        _sheet_head("Quotation (accepted)" if status == "Accepted" else "Quotation", quote_no, meta),
        _sheet_parties("QUOTED TO", company or contact or "—",
                       [attention and f"Attn: {attention}", address, email, phone], lines),
        _sheet_outline(lines),
        _sheet_lines(ITEM_HEAD, _item_cells(rows)),
        _sheet_sums(sums, "Quotation Total", total),
        f'<div class="lbl">REMARKS</div><div class="pre">{_esc(remarks)}</div>' if remarks else "",
        f'<div class="small" style="margin-top: 10pt">{_esc(validity)} To go ahead, please confirm by WhatsApp or email.</div>',
        _sheet_payment(quote_no, slip=False),
        thanks="Thank you for considering Codencode." if _biz()["is_main"] else "Thank you for your interest.",
    )


def render_voucher_pdf(voucher_no: str, voucher_type: str, date: str, party: str,
                       description: str, category: str, amount: float) -> bytes:
    """"payment" = money paid out; "cash" = money received."""
    out = voucher_type == "payment"
    sign = ('<table class="sign"><tr><td><div class="small">Prepared by</div></td>'
            '<td><div class="small">Approved by</div></td></tr></table>') if out else ""
    return _sheet(
        voucher_no,
        _sheet_head("Payment Voucher" if out else "Cash Voucher", voucher_no, [("Date", _fmt_date(date))]),
        _sheet_columns("PAID TO" if out else "RECEIVED FROM", party or "—", [],
                       "CATEGORY", f'<div class="name">{_esc(category)}</div>'),
        _sheet_lines([("DESCRIPTION", False), ("AMOUNT (RM)", True)], [(description, f"{float(amount):,.2f}")]),
        _sheet_amount("Amount Paid" if out else "Amount Received", amount, "PAID" if out else "RECEIVED"),
        sign,
        thanks="Please retain this voucher for your records.",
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

def render_payslip_pdf(payslip_no: str, period_label: str, teacher: dict, item: dict) -> bytes:
    """teacher: a storage.get_teacher()-shaped dict (name/employment_type/
    epf_no/socso_no). item: a storage.get_payroll_items()-shaped row (gross/
    epf_employee/epf_employer/socso_employee/socso_employer/eis_employee/
    eis_employer/pcb/net/description/qty/rate).

    For a freelance teacher, deductions are all zero (see payroll.py) so the
    slip just shows gross = net with no statutory section — it's really a
    payment advice rather than a payslip, but uses the same layout."""
    is_employee = teacher.get("employment_type") == "employee"
    details = ["Employee" if is_employee else "Freelance / Contract"]
    if is_employee:
        details += [f"{label} {teacher[key]}" for label, key in (("EPF No.", "epf_no"), ("SOCSO No.", "socso_no"))
                    if teacher.get(key)]
    deductions = ""
    if is_employee:
        rows = [("EPF", "epf"), ("SOCSO", "socso"), ("EIS", "eis")]
        money = lambda v: f"{float(v):,.2f}"
        table = [(n, money(item[f"{k}_employee"]), money(item[f"{k}_employer"])) for n, k in rows]
        table.append(("PCB (income tax)", money(item["pcb"]), "-"))
        deductions = (_sheet_lines([("STATUTORY", False), ("DEDUCTED FROM PAY (RM)", True), ("PAID BY EMPLOYER (RM)", True)], table)
                      + _sheet_sums([("Gross pay", _rm(item["gross"]), ""),
                                     ("Total deductions", f"- {_rm(float(item['gross']) - float(item['net']))}", "")]))
    return _sheet(
        payslip_no,
        _sheet_head("Payslip" if is_employee else "Payment Advice", payslip_no,
                    [("Issued", _fmt_date(_date.today().isoformat()))]),
        _sheet_columns("PAID TO", teacher.get("name") or "—", details,
                       "PERIOD", f'<div class="name">{_esc(period_label)}</div>'),
        _sheet_lines([("EARNINGS", False), ("QTY", True), ("RATE (RM)", True), ("AMOUNT (RM)", True)],
                     _item_cells([(item.get("description") or "Wages", item.get("qty", 1), item.get("rate", 0), item["gross"])])),
        deductions,
        _sheet_amount("Net Pay", item["net"]),
        thanks="This is a computer-generated document. No signature is required.",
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
        body += f'<tr class="{cls}"><td class="i">{_esc(label)}</td><td class="r nw">{val}</td></tr>'
    return (f'<table class="lines tight"><tr><th>{_esc(head[0])}</th><th class="r">{_esc(head[1])}</th></tr>'
            f'{body}</table>')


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
        _sheet_head("Form B Worksheet", f"YA {ya}", [("Basis period", f"1 Jan – 31 Dec {ya}"), ("Prepared", today)])
        + '<div class="small box">Figures for LHDN MyTax e-Filing (Form B, individual with business income). '
          'Copy each amount into the matching field. This worksheet is not submitted to LHDN.</div>'
        + '<div class="lbl">1. PROFIT &amp; LOSS (FINANCIAL PARTICULARS OF BUSINESS)</div>' + _ws_table(pl_rows)
        + '<div class="lbl">2. BUSINESS INCOME ADJUSTMENT</div>' + _ws_table(adj_rows)
        + '<div class="lbl">3. RELIEFS</div>' + _ws_table(rel_rows)
        + '<div class="lbl">4. TAX COMPUTATION</div>' + _ws_table(tax_rows)
        + '<div class="lbl">5. BALANCE SHEET (FINANCIAL PARTICULARS OF BUSINESS)</div>' + _ws_table(bs_rows)
        + '<div class="small" style="margin-top:6pt">Cash is the ledger balance at year end. Debtors, creditors and fixed assets are the '
          'values currently recorded in the system. Keep receipts for every expense and relief claimed for 7 years. '
          f'Form B for YA {ya} is due 30 June {int(ya) + 1}. Estimate only — confirm on MyTax before submitting.</div>'
    )
    return _sheet(doc_no, body, thanks=f"{doc_no} · Not for submission")


def _bb_table(rows: list, form: str = "Borang B") -> str:
    """rows: (field number, label, amount, css class). None = a sub-heading."""
    out = ""
    for no, label, amt, cls in rows:
        val = "" if amt is None else f"({_rm(-amt)})" if amt < 0 else _rm(amt)
        out += (f'<tr class="{cls}"><td style="width:42pt"><b>{_esc(no)}</b></td><td class="i">{_esc(label)}</td>'
                f'<td class="r nw">{val}</td></tr>')
    return (f'<table class="lines tight"><tr><th>Field</th><th>{_esc(form)}</th><th class="r">Amount</th></tr>'
            f'{out}</table>')


def render_borang_b_pdf(d: dict) -> bytes:
    """`d` comes from borang_b.draft(). Something to copy into MyTax, laid out
    in the form's order. Not a copy of the form, and never submitted."""
    ya, b, biz, band, pay = d["year"], d["fields"], d["business"], d["band"], d["payments"]
    today = _date.today().strftime("%d %B %Y")

    work = [("", "Net profit in the ledger", biz["ledger_profit"], "")]
    if biz["wages"]:
        work.append(("", "Less job wages logged as business income (see B7)", -biz["wages"], ""))
    if biz["personal"]:
        work.append(("", "Add personal costs (not deductible)", biz["personal"], ""))
    if biz["assets_added_back"]:
        work.append(("", "Add equipment logged as an expense (claimed as capital allowance)", biz["assets_added_back"], ""))
    work.append(("", "Adjusted income" if biz["adjusted"] >= 0 else "Adjusted loss", biz["adjusted"], "total"))
    work += [("", f"{r['name']}: bought {r['purchased']}, RM {r['base']:,.2f} at {r['rate']}", r["claim"], "sub")
             for r in d["ca"]["rows"]]
    work.append(("", "Less capital allowance", -biz["ca_used"], ""))
    work.append(("B1", "Statutory income from business", b["B1"], "key"))

    income = [("B1", "Business income", b["B1"], ""), ("B2", "Partnership income", b["B2"], ""),
              ("B4", "Total business income", b["B4"], "total"), ("B5", "Less losses brought forward", b["B5"], ""),
              ("B6", "B4 - B5", b["B6"], ""), ("B7", "Employment income", b["B7"], ""),
              ("B9", "Rental income", b["B9"], ""), ("B10", "Interest, royalties and similar", b["B10"], ""),
              ("B12", "Aggregate income", b["B12"], "total"), ("B14", "B12 - B13", b["B14"], ""),
              ("B15", "Less this year's business loss", b["B15"], ""), ("B16", "B14 - B15", b["B16"], ""),
              ("B18", "Less approved donations", b["B18"], ""), ("B19", "B16 - B17 - B18", b["B19"], ""),
              ("B21", "Total income (self)", b["B21"], "total"), ("B23", "Combined total income", b["B23"], ""),
              ("B24", "Total reliefs (from H23)", b["B24"], ""), ("B25", "Chargeable income", b["B25"], "key")]
    reliefs = [(r["field"], r["label"] + (f" (you entered RM {r['claimed']:,.2f}; limited)"
                if r["claimed"] > r["allowed"] + 1 else ""), r["allowed"], "") for r in d["reliefs"]]
    reliefs.append(("H23", "Total reliefs", b["B24"], "key"))
    taxes = [("B28a", f"Tax on the first RM {band['first']:,.0f}", b["B28a"], ""),
             ("B28b", f"Tax on the remaining RM {band['rest']:,.0f} at {band['rate']:g}%", b["B28b"], ""),
             ("B30", "Total income tax (also B29 and B31)", b["B30"], "total"),
             ("B32", f"Less rebates: self RM {d['rebate']:,.2f}, zakat RM {d['zakat']:,.2f}", b["B32"], ""),
             ("B33", "Tax charged", b["B33"], ""), ("B36", "Tax payable", b["B36"], "total"),
             ("B38", f"Already paid: PCB RM {pay['pcb']:,.2f}, section 107D RM {pay['s107d']:,.2f}, "
                     f"CP500 RM {pay['cp500']:,.2f}", b["B38"], ""),
             ("B39", "Balance to pay" if b["B39"] >= 0 else "Overpaid (tick X on the form)", abs(b["B39"]), "key")]
    carry = [(t, v) for t, v in (("Business loss to carry forward", biz["loss_cf"]),
                                 ("Older losses still unused", biz["losses_bf_left"]),
                                 ("Capital allowance to carry forward", biz["ca_cf"])) if v]
    warn = "".join(f"<li>{_esc(w)}</li>" for w in d["warnings"])
    body = (
        _sheet_head("Borang B Draft", f"YA {ya}", [("Basis period", f"1 Jan – 31 Dec {ya}"), ("Prepared", today)])
        + '<div class="small box"><b>Not the official form and not for submission.</b> LHDN accepts Borang B online only. '
          'Copy each amount into the same field number at mytax.hasil.gov.my. Fields not listed here are nil or not covered.</div>'
        + (f'<div class="lbl">CHECK BEFORE FILING</div><ul class="warn small">{warn}</ul>' if warn else "")
        + '<div class="lbl">HOW B1 IS WORKED OUT</div>' + _bb_table(work)
        + '<div class="lbl">BAHAGIAN BA: CHARGEABLE INCOME</div>' + _bb_table(income)
        + '<div class="lbl">BAHAGIAN H: RELIEFS</div>' + _bb_table(reliefs)
        + '<div class="lbl">BAHAGIAN BB AND BC: TAX</div>' + _bb_table(taxes)
        + (f'<div class="lbl">CARRY FORWARD TO YA {ya + 1}</div>' + _bb_table([("", t, v, "") for t, v in carry]) if carry else "")
        + '<div class="lbl">TYPE STRAIGHT INTO MYTAX</div><div class="small" style="margin-top:6pt">Name, IC and tax number (TIN), Bahagian A '
          'details, spouse and children, phone, email and addresses (Bahagian D), bank account for refunds (D10), and '
          'e-commerce (D6). For the business profit and loss and balance sheet, use the Form B Worksheet.</div>'
        + '<div class="small" style="margin-top:6pt">Not covered: joint assessment, dividends above RM100,000, foreign income, incentives, '
          'section 132/133 relief, child relief split 50/50 between parents, and assets sold during the year. '
          f'Capital allowance assumes it was claimed every year since purchase. Borang B for YA {ya} is due '
          f'30 June {ya + 1}. Keep records for 7 years. Estimate only; confirm with your tax agent.</div>'
    )
    return _sheet(f"BORANG-B-YA{ya}", body, thanks=f"BORANG-B-YA{ya} · Not for submission")


def _sec(title: str) -> str:
    return f'<div class="lbl">{_esc(title)}</div>'


def _draft_note(form: str, extra: str = "") -> str:
    return (f'<div class="small box"><b>Not the official form and not for submission.</b> {extra}Copy each amount into '
            f'the same field number of {_esc(form)}. Fields not listed here are nil or not covered.</div>')


def _period(d: dict) -> str:
    return f"{_fmt_date(d['period'][0])} – {_fmt_date(d['period'][1])}"


def render_borang_p_pdf(d: dict) -> bytes:
    """`d` comes from borang_p.draft()."""
    ya, f, w, h = d["year"], d["fields"], d["work"], d["h"]
    no = f"BORANG-P-YA{ya}"
    work = [("", "Net profit in the ledger" if w["profit"] >= 0 else "Net loss in the ledger", w["profit"], "")]
    work += [("", label, amt, "") for label, amt in (
        ("Less interest and rent received (B1, B2)", -w["not_business"]),
        ("Add expenses LHDN doesn't allow", w["disallowed"]), ("Add donations (claimed in C3)", w["donations"]),
        ("Add equipment logged as an expense (claimed as capital allowance)", w["assets_added_back"]),
        ("Less partner benefits logged as withdrawals", -w["drawn"])) if amt]
    work.append(("A2", "Divisible income" if f["A2"] >= 0 else "Divisible loss (tick X)", f["A2"], "key"))
    income = [("A2", "Divisible income / loss", f["A2"], ""), ("A3", "Partners' benefits", f["A3"], ""),
              ("A4", "Balancing charge", f["A4"], ""), ("A5", "Balancing allowance and capital allowance", f["A5"], "")]
    income += [("", f"{r['name']}: bought {r['purchased']}, RM {r['base']:,.2f} at {r['rate']}", r["claim"], "sub")
               for r in d["ca"]["rows"]]
    income += [("B1", "Interest and discounts", f["B1"], ""), ("B2", "Rent, royalties and premiums", f["B2"], ""),
               ("C3", "Donations to approved institutions", f["C3"], "")]
    partners = [(f"G{c['n']}", f"{c['name']}, {c['share']:g}%: " +
                 ("adjusted loss (f ii)" if c["loss"] else "statutory income (f i)"), -c["loss"] if c["loss"] else c["statutory"], "")
                for c in d["cp30"]]
    labels = {"H2": "Sales or turnover", "H6": "Cost of sales", "H7": "Gross profit", "H10": "Interest and discounts",
              "H11": "Rent, royalties and premiums", "H12": "Other income", "H13": "Total other income",
              "H14": "Loan interest", "H15": "Salaries and wages", "H16": "Rental / lease", "H18": "Commissions",
              "H22": "Promotion and advertising", "H23": "Other expenses", "H24": "Total expenses",
              "H25": "Net profit / loss", "H26": "Non-allowable expenses", "H28": "Plant and machinery", "H29": "Vehicles",
              "H31": "Total non-current assets", "H34": "Trade debtors", "H37": "Cash at bank", "H39": "Total current assets",
              "H40": "Total assets", "H41": "Loans and overdraft", "H42": "Trade creditors", "H44": "Total liabilities",
              "H45": "Capital account", "H46": "Current account brought forward (balancing figure)",
              "H47": "Profit / loss for the year", "H48": "Drawings", "H49": "Current account carried forward"}
    totals = {"H7", "H13", "H24", "H31", "H39", "H40", "H44"}
    rows = [(k, v, h[k], "key" if k in ("H25", "H49") else "total" if k in totals else "") for k, v in labels.items()]
    split = next(i for i, r in enumerate(rows) if r[0] == "H28")
    warn = "".join(f"<li>{_esc(x)}</li>" for x in d["warnings"])
    form = "Borang P"
    return _sheet(
        no,
        _sheet_head("Borang P Draft", f"YA {ya}", [("Period", _period(d)), ("Prepared", _fmt_date(_date.today().isoformat()))]),
        _draft_note("Borang P in MyTax", "The partnership itself pays no income tax. "),
        (_sec("CHECK BEFORE FILING") + f'<ul class="warn small">{warn}</ul>') if warn else "",
        _sec("HOW A2 IS WORKED OUT"), _bb_table(work, form),
        _sec("BAHAGIAN A, B AND C: INCOME TO DIVIDE"), _bb_table(income, form),
        _sec("BAHAGIAN G: PARTNERS"), _bb_table(partners, form),
        '<div class="small" style="margin-top:6pt">G1 is the precedent partner (pekongsi utama), who files this form and '
        'gives every partner a CP30. The order comes from the Company page.</div>',
        _sec("BAHAGIAN H: PROFIT AND LOSS"), _bb_table(rows[:split], form),
        _sec("BAHAGIAN H: BALANCE SHEET"), _bb_table(rows[split:], form),
        f"""<div class="small box"><b>Type straight into MyTax:</b> the partnership's tax number (TIN), business code, partners'
            IC and tax numbers, addresses (F1 to F4), and the CP30 issue date (L1).<br>
            <b>Not covered:</b> pioneer status, foreign income, incentives, withholding tax, other partnerships, and assets
            sold during the year. Debtors, creditors and assets are the values recorded now.<br>
            <b>Due 30 June {ya + 1}.</b> Keep the CP30s and records for 7 years. Estimate only; confirm with your tax agent.</div>""",
        thanks=f"{no} · Not for submission",
    )


def render_cp30_pdf(d: dict, c: dict) -> bytes:
    """One partner's CP30 draft. It shows nothing about the other partners."""
    ya, f = d["year"], c["fields"]
    no = f"CP30-YA{ya}-{c['n']}"
    names = {"A2": "Interest", "A3": "Allowance, salary, bonus, EPF", "A4": "Stock taken", "A5": "Cash taken",
             "A6": "Travel / accommodation", "A7": "Vehicle benefit", "A8": "Telephone", "A9": "Fees", "A10": "Medical",
             "A11": "General expenses"}
    rows = [("A1", f"Divisible income / loss ({c['share']:g}% share)", f["A1"], "")]
    rows += [(k, v, f[k], "") for k, v in names.items() if f[k]]
    rows += [("A12", "Total benefits", f["A12"], "total"), ("A13", "Adjusted income / loss", f["A13"], "total"),
             ("A15", "Capital allowance", f["A15"], "")]
    rows += [(k, v, f[k], "") for k, v in (("B1", "Interest and discounts"), ("B2", "Rent, royalties and premiums"),
                                           ("C3", "Donations to approved institutions")) if f[k]]
    own = [("B2", "Income from partnership", c["statutory"], "key")]
    own += [(k, v, amt, "") for k, v, amt in (
        ("B15", "Partnership loss this year", c["loss"]), ("B9", "Rent (add to any other rent)", f["B2"]),
        ("B10", "Interest (add to any other interest)", f["B1"]), ("B18", "Donations (add to your own)", f["C3"])) if amt]
    note = f"B2 is A13 less capital allowance of RM {c['ca_used']:,.2f}."
    if c["ca_cf"]:
        note += f" RM {c['ca_cf']:,.2f} of capital allowance is left for YA {ya + 1}."
    return _sheet(
        no,
        _sheet_head("CP30 Draft", f"YA {ya}", [("Period", _period(d)), ("Prepared", _fmt_date(_date.today().isoformat()))]),
        _sheet_columns("PARTNER", c["name"], [], "SHARE", f'<div class="name">{c["share"]:g}%</div>'),
        _draft_note("the CP30"),
        _sec("CP30: YOUR SHARE OF THE PARTNERSHIP"), _bb_table(rows, "CP30"),
        _sec("WHAT TO ENTER IN YOUR OWN BORANG B"), _bb_table(own),
        f'<div class="small" style="margin-top:6pt">{_esc(note)}</div>',
        f"""<div class="small box">File your own Borang B by 30 June {ya + 1}. Keep the CP30 for 7 years; it isn't sent to LHDN.
            Estimate only; confirm with your tax agent.</div>""",
        '<table class="sign"><tr><td><div class="small">Prepared by (precedent partner)</div></td>'
        '<td><div class="small">Date</div></td></tr></table>',
        thanks=f"{no} · Draft",
    )


def _accounts_table(rows: list) -> str:
    """rows: (label, amount, css class)."""
    return '<table class="lines tight">' + "".join(
        f'<tr class="{cls}"><td>{_esc(label)}</td><td class="r nw">{f"({_rm(-amt)})" if amt < 0 else _rm(amt)}</td></tr>'
        for label, amt, cls in rows) + "</table>"


def render_management_account_pdf(d: dict) -> bytes:
    """`d` comes from accounts.management_account(). Two pages, unaudited, to
    be signed by the owner or a partner."""
    no = f"MA-{d['year']}"
    end = _fmt_date(d["end"])
    period = f"{_fmt_date(d['start'])} to {end}"
    meta = [("Prepared", _fmt_date(d["prepared"])), ("Status", "Unaudited" if d["finished"] else "Unaudited, year to date")]
    owner = "Partners'" if d["is_partnership"] else "Owner's"

    sales = [("Sales", d["gross_sales"], "")]
    if d["returns"]:
        sales.append(("Less refunds to customers", -d["returns"], ""))
    sales.append(("Total sales (turnover)", d["sales"], "key"))
    other = [(c, a, "") for c, a in d["other_income"]]
    if other:
        other.append(("Total income", d["total_income"], "total"))
    costs = [(c, a, "") for c, a in d["expenses"]] + [("Total expenses", d["total_expenses"], "total")]
    result = [("Net profit" if d["profit"] >= 0 else "Net loss", d["profit"], "key")]

    assets = [("Equipment and other assets (net book value)", d["fixed_assets"], ""), ("Trade debtors", d["debtors"], ""),
              ("Cash and bank", d["cash"], ""), ("Total assets", d["total_assets"], "key")]
    owed = [("Trade creditors", d["creditors"], ""), ("Loans", d["loans"], ""),
            ("Total liabilities", d["total_liabilities"], "total")]
    equity = [("Brought forward from earlier years", d["opening"], ""), ("Capital introduced", d["capital_in"], ""),
              (result[0][0] + " for the period", d["profit"], ""), ("Less drawings", -d["drawings"], ""),
              ("Debtors, creditors and assets not in profit (balancing figure)", d["adjustment"], "")]
    equity = [r for r in equity if r[1]] + [(f"Total {owner.lower()} equity", d["equity"], "total"),
              ("Total liabilities and equity", d["total_liabilities"] + d["equity"], "key")]
    return _sheet(
        f"Management Account {d['year']}", '<div class="acct">',
        _sheet_head("Management Account", "Profit and Loss", meta),
        _sheet_columns("BUSINESS", d["name"], [d["business_type"], d["nature"]],
                       "PERIOD", f'<div class="name">{period}</div>'),
        _sec("SALES"), _accounts_table(sales),
        (_sec("OTHER INCOME") + _accounts_table(other)) if other else "",
        _sec("EXPENSES"), _accounts_table(costs + result),     # one table: the result never lands on its own page
        '</div><div class="acct" style="page-break-before: always">',
        _sheet_head("Management Account", "Balance Sheet", meta),
        _sheet_columns("BUSINESS", d["name"], [], "AS AT", f'<div class="name">{end}</div>'),
        _sec("ASSETS"), _accounts_table(assets),
        _sec("LIABILITIES"), _accounts_table(owed),
        _sec(f"{owner.upper()} EQUITY"), _accounts_table(equity),
        f"""<div class="small box">Prepared by the business from its own records and not audited. Sales and expenses are
            counted when money is received or paid. Loans are not counted as sales. Debtors, creditors and asset values
            are those recorded on {_fmt_date(d["prepared"])}.</div>""",
        f"""<table class="sign"><tr><td><div class="small">{"Partner" if d["is_partnership"] else "Owner"}: name, signature
            and stamp</div></td><td><div class="small">Date</div></td></tr></table>""",
        "</div>",
        thanks=f"{no} · Unaudited",
    )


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
    contact = " · ".join(v for v in (tutor.get("phone"), tutor.get("email")) if v)
    if contact:
        lines.append(contact)

    rows, total = [], 0.0
    for t in payments:
        amt = float(t["amount"]) * (1 if t["type"] == "out" else -1)
        total += amt
        rows.append((_fmt_date(t["date"]), t["description"], f"{amt:,.2f}" if amt >= 0 else f"({-amt:,.2f})"))
    return _sheet(
        doc_no,
        _sheet_head("Payment Statement", doc_no, [("Issued", _fmt_date(_date.today().isoformat()))]),
        _sheet_columns("PAID TO", tutor["name"], lines, "PERIOD",
                       f'<div class="name">1 Jan – 31 Dec {year}</div><div>{len(rows)} payment{"" if len(rows) == 1 else "s"}</div>'),
        _sheet_lines([("DATE", False), ("DESCRIPTION", False), ("AMOUNT (RM)", True)], rows),
        _sheet_amount(f"Total Fees Paid in {year}", total),
        f"""<div class="small box"><b>Nature of payment:</b> Fees for teaching services provided as an independent
            (freelance) tutor, paid per class. This is not employment income; no EPF, SOCSO or PCB was deducted.<br>
            <b>For your tax return:</b> Declare this amount as your own business / other income for YA {year}.</div>""",
        thanks="Thank you for teaching with us!",
    )
