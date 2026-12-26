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


# --- invoice and receipt sheet ------------------------------------------------
# The owner's own invoice/receipt layout: Space Mono, mint rule, two columns,
# optional course details. Quotations, vouchers and payslips keep _page().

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
    left = "".join(f'<div class="pre">{_esc(d)}</div>' for d in details if d)
    return f"""<table class="parties"><tr>
        <td><div class="lbl">{_esc(label)}</div><div class="name">{_esc(name)}</div>{left}</td>
        <td><div class="lbl">{"COURSE" if main else "SERVICE"}</div>{right}</td></tr></table>"""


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


def _sheet_payment(reference: str) -> str:
    biz = _biz()
    rows = [("Bank", biz["bank_name"]), ("Account name", biz["bank_account_name"]),
            ("Account no.", biz["bank_account_no"])]
    if not biz["bank_account_no"]:           # no account yet: never show another company's
        rows = [("Bank", "Please contact us for payment details.")]
    rows.append(("Reference", reference))
    cells = "".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in rows)
    return (f'<div style="page-break-inside: avoid"><div class="lbl">PAYMENT</div><table class="bank">{cells}</table>'
            '<div class="small" style="margin-top: 6pt">Please send your payment slip by WhatsApp or email '
            'after payment.</div></div>')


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
        f"""<table class="paid-box"><tr><td>
              <div>Amount Paid</div><div class="big">{_rm(amount)}</div>
              <div>Ringgit Malaysia: {_esc(amount_in_words(amount))}</div>
            </td><td class="r"><span class="pill">PAID</span></td></tr></table>""",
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
    body = "".join(f'<tr><td><b>{_esc(d)}</b></td><td class="r">{_esc(q)}</td>'
                   f'<td class="r">{float(u):,.2f}</td><td class="r">{float(t):,.2f}</td></tr>' for d, q, u, t in rows)
    sum_rows = "".join(f'<tr class="{c}"><td>{_esc(k)}</td><td class="r">{v}</td></tr>' for k, v, c in sums)
    return _sheet(
        invoice_no,
        _sheet_head("Invoice", invoice_no, meta),
        _sheet_parties("BILL TO", company or contact or "—",
                       [attention and f"Attn: {attention}", address, email, phone], lines),
        _sheet_outline(lines),
        f"""<table class="lines"><thead><tr><th>DESCRIPTION</th><th class="r">QTY</th>
              <th class="r">UNIT (RM)</th><th class="r">AMOUNT (RM)</th></tr></thead><tbody>{body}</tbody></table>
            <div class="sums"><table>{sum_rows}</table>
              <table class="due"><tr><td>Balance Due</td><td class="r">{_rm(balance)}</td></tr></table></div>""",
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


def _bb_table(rows: list) -> str:
    """rows: (field number, label, amount, css class). None = a sub-heading."""
    out = ""
    for no, label, amt, cls in rows:
        val = "" if amt is None else f"({_rm(-amt)})" if amt < 0 else _rm(amt)
        out += (f'<tr class="{cls}"><td style="width:46px;"><b>{_esc(no)}</b></td><td>{_esc(label)}</td>'
                f'<td class="r">{val}</td></tr>')
    return ('<table class="items ws"><tr><th>Field</th><th>Borang B</th><th class="r">Amount</th></tr>'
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
        WS_CSS
        + _header("BORANG B DRAFT", f"Year of Assessment {ya}",
                  [("Basis period", f"1 Jan – 31 Dec {ya}"), ("Prepared", today)], None)
        + '<div class="muted"><b>Not the official form and not for submission.</b> LHDN accepts Borang B online only. '
          'Copy each amount into the same field number at mytax.hasil.gov.my. Fields not listed here are nil or not covered.</div>'
        + (f'<h2 class="sec">CHECK BEFORE FILING</h2><ul style="font-size:8.5pt;">{warn}</ul>' if warn else "")
        + '<h2 class="sec">HOW B1 IS WORKED OUT</h2>' + _bb_table(work)
        + '<h2 class="sec">BAHAGIAN BA: CHARGEABLE INCOME</h2>' + _bb_table(income)
        + '<h2 class="sec">BAHAGIAN H: RELIEFS</h2>' + _bb_table(reliefs)
        + '<h2 class="sec">BAHAGIAN BB AND BC: TAX</h2>' + _bb_table(taxes)
        + (f'<h2 class="sec">CARRY FORWARD TO YA {ya + 1}</h2>' + _bb_table([("", t, v, "") for t, v in carry]) if carry else "")
        + '<h2 class="sec">TYPE STRAIGHT INTO MYTAX</h2><div class="ws-note">Name, IC and tax number (TIN), Bahagian A '
          'details, spouse and children, phone, email and addresses (Bahagian D), bank account for refunds (D10), and '
          'e-commerce (D6). For the business profit and loss and balance sheet, use the Form B Worksheet.</div>'
        + '<div class="ws-note">Not covered: joint assessment, dividends above RM100,000, foreign income, incentives, '
          'section 132/133 relief, child relief split 50/50 between parents, and assets sold during the year. '
          f'Capital allowance assumes it was claimed every year since purchase. Borang B for YA {ya} is due '
          f'30 June {ya + 1}. Keep records for 7 years. Estimate only; confirm with your tax agent.</div>'
        + _footer(f"BORANG-B-YA{ya}", payment_terms=False, thanks="")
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
