"""
JSON API for the CNC dashboard. Every endpoint mirrors one of the
dashboard's old in-memory array operations (addTransaction, deleteContact,
markPaid, addAsset, saveNotes …) — the dashboard now fetch()es these
instead of mutating JS arrays.

PDF documents (receipt / cash voucher / payment voucher / invoice) are
rendered by the SAME backend.pdf_generator functions the Telegram bot
uses, with numbers drawn from the SAME storage.counters sequences, so
both surfaces produce byte-identical documents.
"""
import hmac
import os
import tempfile
from datetime import date as _date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

import storage
import pdf_generator
import accounts
import auth
import companies
import lms_sync
import crm
import lms_invoices
import lms_quotes
import tax
import receipts
import borang_b
import borang_p
import stamp_store
import quote_store
import quote_pdf
import stamp_api

router = APIRouter(prefix="/api")


# --- auth ----------------------------------------------------------------

class Login(BaseModel):
    username: str
    password: str


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


def _audit(request: Request, event: str, user: dict = None, **meta):
    """Account events go to the same append-only trail the Document Centre uses."""
    try:
        with storage.use_company(storage.MAIN_COMPANY):     # accounts are shared, so is their trail
            stamp_store.audit(event, user=user, ip=_client_ip(request),
                              user_agent=request.headers.get("user-agent", ""), metadata=meta)
    except Exception as exc:
        print(f"audit failed: {exc}")


def _set_session_cookie(resp: JSONResponse, request: Request, username: str):
    token = auth.issue_token(username)
    forwarded = request.headers.get("x-forwarded-proto", "")
    is_https = request.url.scheme == "https" or forwarded == "https"
    resp.set_cookie(
        auth.COOKIE_NAME, token, max_age=auth.MAX_AGE, httponly=True,
        samesite="lax", secure=is_https, path="/", domain=auth.COOKIE_DOMAIN,
    )


@router.get("/setup")
def setup_status():
    return {"needs_setup": auth.needs_setup()}


class Setup(BaseModel):
    username: str
    password: str


@router.post("/setup")
def do_setup(body: Setup, request: Request):
    ip = _client_ip(request)
    if auth.register_login_attempt(ip):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a few minutes.")
    username = auth.create_first_account(body.username, body.password)
    auth.clear_login_attempts(ip)
    resp = JSONResponse({"ok": True, **auth.account(storage.get_user(username))})
    _set_session_cookie(resp, request, username)
    return resp


@router.post("/login")
def login(body: Login, request: Request):
    ip = _client_ip(request)
    if auth.register_login_attempt(ip):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a few minutes and try again.")
    try:
        username = auth.authenticate(body.username, body.password)
    except auth.NoAccess:
        raise HTTPException(status_code=403, detail="This account has no access. Ask the director.")
    if not username:
        _audit(request, "LOGIN_FAILED", attempted=(body.username or "").strip()[:40])
        raise HTTPException(status_code=401, detail="Invalid username or password")
    auth.clear_login_attempts(ip)
    account = storage.get_user(username)
    _audit(request, "LOGIN", {"id": account["id"], "username": username})
    resp = JSONResponse({"ok": True, **auth.account(account)})
    _set_session_cookie(resp, request, username)
    return resp


@router.post("/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE_NAME, path="/")
    if auth.COOKIE_DOMAIN:
        resp.delete_cookie(auth.COOKIE_NAME, path="/", domain=auth.COOKIE_DOMAIN)
    return resp


@router.get("/me")
def me(user: dict = Depends(auth.require_auth)):
    return user


# --- companies -----------------------------------------------------------

@router.get("/companies")
def list_companies(request: Request):
    """The companies this account may open (names only), for the switcher."""
    user = auth.session_user(request)
    if not user:
        raise HTTPException(401, "Not authenticated")
    keys = ("key", "short_name", "name", "is_main", "is_partnership")
    return [{k: p[k] for k in keys} for p in map(companies.profile, user["companies"])]


def _company_editor(request: Request) -> dict:
    user = auth.require_auth(request)
    if user["role"] != "director":
        raise HTTPException(403, "Only a director can change company details")
    return user


def _company_view() -> dict:
    return {**companies.profile(), "logo_uri": companies.logo_uri()}


@router.get("/company")
def get_company(user: dict = Depends(auth.require_finance)):
    out = _company_view()
    if "ledger" not in user["caps"]:            # how profit is split is the partners' business
        out["partners"] = [{"name": p["name"]} for p in out["partners"]]
    return out


class Partner(BaseModel):
    name: str = Field(max_length=120)
    share: float = Field(ge=0, le=100)


class CompanyIn(BaseModel):
    short_name: str = Field(max_length=60)
    name: str = Field(max_length=120)
    reg_no: str = Field(max_length=60)
    business_type: str = Field(max_length=60)
    nature: str = Field("", max_length=300)
    address: str = Field("", max_length=400)
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=120)
    website: str = Field("", max_length=120)
    bank_name: str = Field("", max_length=60)
    bank_account_name: str = Field("", max_length=120)
    bank_account_no: str = Field("", max_length=40)
    commenced: str = Field("", max_length=10)
    registered: str = Field("", max_length=10)
    expires: str = Field("", max_length=10)
    partners: list[Partner] = Field([], max_length=20)


@router.put("/company")
def put_company(body: CompanyIn, request: Request, user: dict = Depends(_company_editor)):
    v = body.model_dump()
    for k, x in v.items():
        if isinstance(x, str):
            v[k] = "\n".join(l.strip() for l in x.splitlines() if l.strip()) if k == "address" else x.strip()
    if not v["name"] or not v["short_name"] or not v["reg_no"]:
        raise HTTPException(422, "Company name, short name and registration number are required")
    bank = [v[k] for k in ("bank_name", "bank_account_name", "bank_account_no")]
    if any(bank) and not all(bank):
        raise HTTPException(422, "Fill in the bank, account name and account number, or leave all three blank")
    v["partners"] = [{"name": p["name"].strip(), "share": p["share"]} for p in v["partners"] if p["name"].strip()]
    if v["partners"] and abs(sum(p["share"] for p in v["partners"]) - 100) > 0.01:
        raise HTTPException(422, "The partners' shares must add up to 100%")
    before = companies.profile()
    after = companies.save_profile(v)
    _audit(request, "COMPANY_UPDATED", user, company=before["key"],
           changed=sorted(k for k in v if before[k] != after[k]))
    return _company_view()


@router.put("/company/logo")
async def put_company_logo(request: Request, user: dict = Depends(_company_editor)):
    companies.save_logo(stamp_api.clean_image(await stamp_api.read_body(request, stamp_api.MAX_IMAGE_BYTES)))
    _audit(request, "COMPANY_UPDATED", user, company=storage.current_company(), changed=["logo"])
    return _company_view()


@router.delete("/company/logo")
def delete_company_logo(request: Request, user: dict = Depends(_company_editor)):
    companies.save_logo(None)
    _audit(request, "COMPANY_UPDATED", user, company=storage.current_company(), changed=["logo"])
    return _company_view()


# --- account: change your own password ----------------------------------

class PwChange(BaseModel):
    current_password: str
    new_password: str


@router.post("/account/password")
def change_own_password(body: PwChange, user: dict = Depends(auth.require_auth)):
    if auth.authenticate(user["username"], body.current_password) != user["username"]:
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < 6:
        raise HTTPException(422, "New password must be at least 6 characters")
    salt, h = auth.hash_new(body.new_password)
    storage.set_user_password(user["id"], salt, h)
    return {"ok": True}


# --- users (director only) ---------------------------------------------

class UserIn(BaseModel):
    username: str
    password: str
    role: str = "admin"


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None
    password: str | None = None
    companies: dict[str, str] | None = None        # {company key: role}


def _users() -> list:
    return [{**u, "companies": companies.roles_for(u)} for u in storage.list_users()]


@router.get("/users", dependencies=[Depends(auth.require_cap("users"))])
def list_users():
    return _users()


@router.post("/users", dependencies=[Depends(auth.require_cap("users"))])
def create_user(body: UserIn, request: Request, me: dict = Depends(auth.require_auth)):
    name = body.username.strip()
    if not name or len(name) > 40:
        raise HTTPException(422, "Username must be 1-40 characters")
    if body.role not in auth.ASSIGNABLE_ROLES:
        raise HTTPException(422, f"Role must be one of {auth.ASSIGNABLE_ROLES}")
    if len(body.password) < 6:
        raise HTTPException(422, "Password must be at least 6 characters")
    if storage.get_user(name):
        raise HTTPException(409, "That username already exists")
    salt, h = auth.hash_new(body.password)
    uid = storage.create_user(name, salt, h, body.role)
    _audit(request, "USER_CREATED", me, username=name, role=body.role)
    return next(u for u in _users() if u["id"] == uid)


@router.patch("/users/{uid}", dependencies=[Depends(auth.require_cap("users"))])
def patch_user(uid: int, body: UserPatch, request: Request, me: dict = Depends(auth.require_auth)):
    target = storage.get_user_by_id(uid)
    if not target:
        raise HTTPException(404, "User not found")

    if body.companies is not None:
        if not body.companies or set(body.companies) - set(storage.COMPANY_KEYS):
            raise HTTPException(422, "Choose at least one company")
        if set(body.companies.values()) - set(auth.ASSIGNABLE_ROLES):
            raise HTTPException(422, f"Role must be one of {auth.ASSIGNABLE_ROLES}")
        if uid == me["id"]:
            raise HTTPException(400, "You can't change your own access")
        companies.set_roles(uid, body.companies)
        _audit(request, "USER_ACCESS_CHANGED", me, username=target["username"], companies=body.companies)

    if body.role is not None:
        if body.role not in auth.ASSIGNABLE_ROLES:
            raise HTTPException(422, f"Role must be one of {auth.ASSIGNABLE_ROLES}")
        if target["role"] == "director" and body.role != "director" \
                and storage.count_active_directors(exclude_id=uid) == 0:
            raise HTTPException(400, "There must be at least one active director")
        # One role for the account: the same in every company it can already open.
        companies.set_roles(uid, {k: body.role for k in companies.roles_for({**target, "role": body.role})})

    if body.active is not None:
        if not body.active and uid == me["id"]:
            raise HTTPException(400, "You can't deactivate your own account")
        if not body.active and target["role"] == "director" \
                and storage.count_active_directors(exclude_id=uid) == 0:
            raise HTTPException(400, "There must be at least one active director")
        storage.update_user(uid, active=body.active)
        if not body.active and target["active"]:
            _audit(request, "USER_DISABLED", me, username=target["username"])

    if body.password is not None:
        if len(body.password) < 6:
            raise HTTPException(422, "Password must be at least 6 characters")
        salt, h = auth.hash_new(body.password)
        storage.set_user_password(uid, salt, h)

    return next(u for u in _users() if u["id"] == uid)


@router.delete("/users/{uid}", dependencies=[Depends(auth.require_cap("users"))])
def remove_user(uid: int, request: Request, me: dict = Depends(auth.require_auth)):
    target = storage.get_user_by_id(uid)
    if not target:
        return {"ok": True}
    if uid == me["id"]:
        raise HTTPException(400, "You can't delete your own account")
    if target["role"] == "director" and storage.count_active_directors(exclude_id=uid) == 0:
        raise HTTPException(400, "There must be at least one active director")
    storage.delete_user(uid)
    _audit(request, "USER_DISABLED", me, username=target["username"], deleted=True)
    return {"ok": True}


# --- aggregate state (one call the dashboard loads on startup) ----------

def _contacts_for(user: dict) -> list:
    """Contacts, without balances unless the user may see the ledger."""
    contacts = storage.list_contacts()
    if auth.can(user["role"], "ledger"):
        return contacts
    return [{k: v for k, v in c.items() if k != "balance"} for c in contacts]


TEACHER_PUBLIC = ("id", "name", "phone", "email", "employment_type", "active")


def _teachers_for(user: dict) -> list:
    """Teachers, without pay rates or EPF/SOCSO numbers unless the user runs payroll."""
    teachers = storage.list_teachers()
    if auth.can(user["role"], "payroll"):
        return teachers
    return [{k: t[k] for k in TEACHER_PUBLIC} for t in teachers]


@router.get("/state")
def state(user: dict = Depends(auth.require_finance)):
    if not auth.can(user["role"], "ledger"):
        # Same shape, no ledger data: hiding it in the page alone would still
        # leave every figure readable in the response.
        payments = storage.invoice_payments()
        return {
            "transactions": [], "assets": [], "category_codes": {}, "notes": None,
            "teachers": _teachers_for(user),
            "contacts": _contacts_for(user),
            "invoices": [{**i, "payments": payments.get(i["number"], [])} for i in storage.list_invoices()],
            "quotations": quote_store.list_quotations(),
        }
    return {
        "transactions": storage.list_transactions(),
        "contacts": storage.list_contacts(),
        "invoices": storage.list_invoices(),
        "quotations": quote_store.list_quotations(),
        "assets": storage.list_assets(),
        "teachers": storage.list_teachers(),
        "category_codes": storage.list_category_codes(),
        "receipts": receipts.by_transaction(),
        "no_receipt_needed": sorted(receipts.NO_RECEIPT_NEEDED),
        "notes": storage.get_notes(),
    }


# --- transactions ------------------------------------------------------

class TxIn(BaseModel):
    date: str
    description: str
    type: str
    category: str
    amount: float
    payer_payee: str | None = None


@router.get("/transactions", dependencies=[Depends(auth.require_cap("ledger"))])
def get_transactions():
    return storage.list_transactions()


@router.post("/transactions", dependencies=[Depends(auth.require_cap("transactions"))])
def create_transaction(body: TxIn):
    if body.type not in ("in", "out"):
        raise HTTPException(422, "type must be 'in' or 'out'")
    tx_id = storage.insert_transaction(
        body.date, body.description, body.type, body.category, body.amount,
        payer_payee=body.payer_payee,
    )
    return storage.get_transaction(tx_id)


class TxPatch(BaseModel):
    date: str | None = None
    description: str | None = None
    type: str | None = None
    category: str | None = None
    amount: float | None = None
    payer_payee: str | None = None


@router.patch("/transactions/{tx_id}", dependencies=[Depends(auth.require_cap("transactions"))])
def edit_transaction(tx_id: int, body: TxPatch):
    if not storage.get_transaction(tx_id):
        raise HTTPException(404, "Transaction not found")
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "Nothing to update")
    if "type" in fields and fields["type"] not in ("in", "out"):
        raise HTTPException(422, "type must be 'in' or 'out'")
    # category_code() needs a type; fall back to the row's current type
    if "category" in fields and "type" not in fields:
        fields["type"] = storage.get_transaction(tx_id)["type"]
    storage.update_transaction(tx_id, fields)
    return storage.get_transaction(tx_id)


@router.delete("/transactions/{tx_id}", dependencies=[Depends(auth.require_cap("transactions"))])
def remove_transaction(tx_id: int):
    storage.delete_row("transactions", tx_id)
    return {"ok": True}


# --- receipt vault (original photos / PDFs) ------------------------------

@router.post("/transactions/{tx_id}/receipts", dependencies=[Depends(auth.require_cap("transactions"))])
async def upload_receipt(tx_id: int, request: Request):
    """Body is the raw file."""
    if not storage.get_transaction(tx_id):
        raise HTTPException(404, "Transaction not found")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > receipts.MAX_BYTES:
            raise HTTPException(413, "That file is over 20 MB.")
    try:
        return {"id": receipts.attach(tx_id, bytes(data))}
    except receipts.ReceiptError as e:
        raise HTTPException(422, str(e))


@router.get("/receipts/export", dependencies=[Depends(auth.require_cap("transactions"))])
def export_receipts(year: int):
    f = tempfile.TemporaryFile()  # on disk: a year of photos may not fit in memory
    receipts.write_zip(year, f)
    f.seek(0)
    return StreamingResponse(iter(lambda: f.read(1 << 20), b""), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="receipts-{year}.zip"'})


@router.get("/receipts/{rid}", dependencies=[Depends(auth.require_cap("ledger"))])
def view_receipt(rid: int):
    rec = receipts.get(rid)
    if not rec or not rec["tx_id"]:
        raise HTTPException(404, "Receipt not found")
    try:
        data, mime = receipts.read(rec)
    except receipts.ReceiptError as e:
        raise HTTPException(404, str(e))
    ext = rec["file_key"].rsplit(".", 1)[1]
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f'inline; filename="receipt-{rec["tx_id"]}-{rid}.{ext}"',
        "Cache-Control": "private, no-store"})


# --- contacts --------------------------------------------------------

class ContactIn(BaseModel):
    name: str
    type: str
    balance: float = 0.0
    email: str | None = None
    phone: str | None = None


@router.get("/contacts")
def get_contacts(user: dict = Depends(auth.require_finance)):
    return _contacts_for(user)


@router.post("/contacts", dependencies=[Depends(auth.require_cap("contacts"))])
def create_contact(body: ContactIn):
    if body.type not in ("debtor", "creditor"):
        raise HTTPException(422, "type must be 'debtor' or 'creditor'")
    return storage.insert_contact(body.name, body.type, body.balance,
                                   email=body.email or "", phone=body.phone or "")


@router.delete("/contacts/{cid}", dependencies=[Depends(auth.require_cap("contacts"))])
def remove_contact(cid: int):
    storage.delete_row("contacts", cid)
    return {"ok": True}


# --- invoices -------------------------------------------------------

class InvoiceItemIn(BaseModel):
    description: str
    qty: float = 1
    unit_price: float = 0


class InvoiceIn(BaseModel):
    contact: str
    date: str
    due: str
    amount: float = 0
    description: str | None = None
    email: str | None = None
    phone: str | None = None
    discount_pct: float = 0.0
    remarks: str | None = None
    items: list[InvoiceItemIn] | None = None
    # Matches the xlsm Invoice template's fields — all optional.
    attention: str | None = None
    company: str | None = None
    address: str | None = None
    reference_no: str | None = None
    sales_type: str | None = None
    sales_person: str | None = None
    tax_pct: float = 0.0


@router.get("/invoices", dependencies=[Depends(auth.require_finance)])
def get_invoices():
    return storage.list_invoices()


@router.post("/invoices", dependencies=[Depends(auth.require_cap("invoices"))])
def create_invoice(body: InvoiceIn):
    storage.find_or_create_contact(body.contact, "debtor", email=body.email or "", phone=body.phone or "")
    number = storage.next_document_number("INV")
    items = [i.model_dump() for i in body.items] if body.items else None
    if not items and not body.amount:
        raise HTTPException(422, "Provide either an amount or at least one line item")
    iid = storage.insert_invoice(number, body.contact, body.date, body.due, body.amount,
                                  status="Pending", description=body.description or "",
                                  discount_pct=body.discount_pct or 0, remarks=body.remarks or "",
                                  items=items, attention=body.attention or "", company=body.company or "",
                                  address=body.address or "", reference_no=body.reference_no or "",
                                  sales_type=body.sales_type or "", sales_person=body.sales_person or "",
                                  tax_pct=body.tax_pct or 0)
    return storage.get_invoice(iid)


@router.put("/invoices/{iid}", dependencies=[Depends(auth.require_cap("invoices"))])
def amend_invoice(iid: int, body: InvoiceIn):
    existing = storage.get_invoice(iid)
    if not existing:
        raise HTTPException(404, "Invoice not found")
    if existing["status"] == "Paid":
        raise HTTPException(409, "Can't amend a Paid invoice — its ledger transaction has already "
                                   "been posted. Delete and recreate it if it's genuinely wrong.")
    storage.find_or_create_contact(body.contact, "debtor", email=body.email or "", phone=body.phone or "")
    items = [i.model_dump() for i in body.items] if body.items else None
    if not items and not body.amount:
        raise HTTPException(422, "Provide either an amount or at least one line item")
    return storage.update_invoice(iid, body.contact, body.date, body.due, body.amount,
                                   description=body.description or "",
                                   discount_pct=body.discount_pct or 0, remarks=body.remarks or "",
                                   items=items)


class QuotationIn(BaseModel):
    contact: str
    date: str
    valid_until: str
    items: list[InvoiceItemIn]
    email: str | None = None
    phone: str | None = None
    discount_pct: float = 0.0
    remarks: str | None = None


@router.post("/quotations/pdf", dependencies=[Depends(auth.require_cap("invoices"))])
def generate_quotation(body: QuotationIn):
    """A quotation is a sales document only — never written to the ledger
    or any table. It shares the INV/PV/CV numbering pool's sibling QUO
    sequence so numbers never collide across document types."""
    if not body.items:
        raise HTTPException(422, "At least one line item is required")
    number = storage.next_document_number("QUO")
    storage.insert_quotation({"contact": body.contact, "date": body.date, "valid_until": body.valid_until,
                              "discount_pct": body.discount_pct or 0, "remarks": body.remarks or "",
                              "email": body.email or "", "phone": body.phone or ""},
                             [i.model_dump() for i in body.items], number=number)
    pdf = pdf_generator.render_quotation_pdf(
        number, body.contact, body.date, body.valid_until,
        [i.model_dump() for i in body.items],
        discount_pct=body.discount_pct or 0, remarks=body.remarks,
        email=body.email, phone=body.phone,
    )
    return _pdf_response(pdf, f"{number}.pdf")


def _sync_invoice_to_lms_if_relevant(inv: dict, status: str):
    """After an invoice moves to Paid or Deposit, push it to the LMS so the
    student profile + enrollment get created automatically. Never lets a
    sync failure affect the invoice update itself."""
    if status not in ("Paid", "Deposit") or not companies.is_main():
        return
    contact = storage.get_contact_by_name(inv["contact"], "debtor")
    note = lms_sync.sync_invoice_to_lms(
        inv, status,
        email=(contact or {}).get("email", ""),
        phone=(contact or {}).get("phone", ""),
    )
    storage.set_invoice_lms_sync(inv["id"], note)


class InvoiceStatusIn(BaseModel):
    status: str


@router.patch("/invoices/{iid}/status", dependencies=[Depends(auth.require_cap("invoices"))])
def update_invoice_status(iid: int, body: InvoiceStatusIn):
    if body.status not in ("Pending", "Deposit", "Paid", "Overdue"):
        raise HTTPException(422, "status must be one of Pending, Deposit, Paid, Overdue")
    inv = storage.set_invoice_status(iid, body.status)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    _sync_invoice_to_lms_if_relevant(inv, body.status)
    return storage.get_invoice(iid)


class DepositIn(BaseModel):
    amount: float
    date: str | None = None
    post_to_ledger: bool = True      # False when the cash-in was already entered by hand
    note: str | None = None


@router.post("/invoices/{iid}/deposit", dependencies=[Depends(auth.require_cap("invoices"))])
def record_deposit(iid: int, body: DepositIn):
    try:
        inv = storage.record_invoice_deposit(iid, body.amount, body.date, body.post_to_ledger,
                                             (body.note or "").strip()[:120])
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not inv:
        raise HTTPException(404, "Invoice not found")
    if inv.get("_adjusted"):                 # deposit added to an already-paid invoice
        out = storage.get_invoice(iid)
        out["adjusted"] = inv["_adjusted"]
        return out
    _sync_invoice_to_lms_if_relevant(inv, "Deposit")
    return storage.get_invoice(iid)


@router.post("/invoices/{iid}/pay", dependencies=[Depends(auth.require_cap("invoices"))])
def pay_invoice(iid: int):
    inv = storage.mark_invoice_paid(iid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    _sync_invoice_to_lms_if_relevant(inv, "Paid")
    return storage.get_invoice(iid)


@router.delete("/invoices/{iid}", dependencies=[Depends(auth.require_cap("invoices"))])
def remove_invoice(iid: int):
    storage.delete_row("invoices", iid)
    return {"ok": True}


# --- assets --------------------------------------------------------

class AssetTax(BaseModel):
    purchased: _date | None = None
    ca_class: str = ""
    expensed: bool = False     # the cost is also in the ledger as an expense


class AssetIn(AssetTax):
    name: str
    category: str
    cost: float
    dep: float = 0.0


def _save_asset_tax(aid: int, body: AssetTax):
    if body.ca_class and body.ca_class not in borang_b.CA_CLASSES:
        raise HTTPException(422, "Unknown asset type")
    if not storage.update_asset_tax(aid, body.purchased.isoformat() if body.purchased else "",
                                    body.ca_class, body.expensed):
        raise HTTPException(404, "Asset not found")
    return next(a for a in storage.list_assets() if a["id"] == aid)


@router.get("/assets", dependencies=[Depends(auth.require_cap("ledger"))])
def get_assets():
    return storage.list_assets()


@router.post("/assets", dependencies=[Depends(auth.require_cap("assets"))])
def create_asset(body: AssetIn):
    if body.ca_class and body.ca_class not in borang_b.CA_CLASSES:
        raise HTTPException(422, "Unknown asset type")
    return _save_asset_tax(storage.insert_asset(body.name, body.category, body.cost, body.dep), body)


@router.patch("/assets/{aid}", dependencies=[Depends(auth.require_cap("assets"))])
def edit_asset_tax(aid: int, body: AssetTax):
    return _save_asset_tax(aid, body)


@router.delete("/assets/{aid}", dependencies=[Depends(auth.require_cap("assets"))])
def remove_asset(aid: int):
    storage.delete_row("assets", aid)
    return {"ok": True}


# --- payroll --------------------------------------------------------
# Salary data is sensitive, so every route here requires the "payroll" cap
# (director-only by default — see auth.ROLE_CAPS). The one exception is the
# teacher list, which admins can read without the pay fields.

class TeacherIn(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    employment_type: str = "freelance"  # 'freelance' | 'employee'
    rate_type: str = "per_session"      # 'per_session' | 'hourly' | 'fixed_monthly'
    rate: float = 0.0
    epf_no: str = ""
    socso_no: str = ""


@router.get("/teachers")
def get_teachers(user: dict = Depends(auth.require_cap("teachers"))):
    return _teachers_for(user)


@router.post("/teachers", dependencies=[Depends(auth.require_cap("payroll"))])
def create_teacher(body: TeacherIn):
    if body.employment_type not in ("freelance", "employee"):
        raise HTTPException(422, "employment_type must be 'freelance' or 'employee'")
    tid = storage.insert_teacher(body.name, body.phone, body.email, body.employment_type,
                                  body.rate_type, body.rate, body.epf_no, body.socso_no)
    return storage.get_teacher(tid)


@router.patch("/teachers/{tid}", dependencies=[Depends(auth.require_cap("payroll"))])
def edit_teacher(tid: int, body: TeacherIn):
    storage.update_teacher(tid, body.model_dump())
    t = storage.get_teacher(tid)
    if not t:
        raise HTTPException(404, "Teacher not found")
    return t


@router.delete("/teachers/{tid}", dependencies=[Depends(auth.require_cap("payroll"))])
def remove_teacher(tid: int):
    storage.delete_row("teachers", tid)
    return {"ok": True}


@router.get("/payroll/runs", dependencies=[Depends(auth.require_cap("payroll"))])
def get_payroll_runs():
    return storage.list_payroll_runs()


@router.get("/payroll/runs/{rid}", dependencies=[Depends(auth.require_cap("payroll"))])
def get_payroll_run(rid: int):
    run = storage.get_payroll_run(rid)
    if not run:
        raise HTTPException(404, "Payroll run not found")
    return run


class PayrollRunIn(BaseModel):
    period_label: str


@router.post("/payroll/runs", dependencies=[Depends(auth.require_cap("payroll"))])
def create_payroll_run(body: PayrollRunIn):
    rid = storage.insert_payroll_run(body.period_label)
    return storage.get_payroll_run(rid)


class PayrollItemIn(BaseModel):
    teacher_id: int
    description: str = ""
    qty: float = 1
    rate: float = 0.0
    pcb: float = 0.0


@router.post("/payroll/runs/{rid}/items", dependencies=[Depends(auth.require_cap("payroll"))])
def add_payroll_item(rid: int, body: PayrollItemIn):
    if not storage.get_payroll_run(rid):
        raise HTTPException(404, "Payroll run not found")
    try:
        storage.add_payroll_item(rid, body.teacher_id, body.description, body.qty, body.rate, body.pcb)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return storage.get_payroll_run(rid)


@router.delete("/payroll/items/{iid}", dependencies=[Depends(auth.require_cap("payroll"))])
def remove_payroll_item(iid: int):
    storage.delete_payroll_item(iid)
    return {"ok": True}


class PayrollPostIn(BaseModel):
    date: str


@router.post("/payroll/runs/{rid}/post", dependencies=[Depends(auth.require_cap("payroll"))])
def post_payroll_run(rid: int, body: PayrollPostIn):
    try:
        return storage.post_payroll_run(rid, body.date)
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.get("/payroll/items/{iid}/payslip", dependencies=[Depends(auth.require_cap("payroll"))])
def get_payslip(iid: int):
    with storage.get_conn() as conn:
        row = conn.execute("SELECT * FROM payroll_items WHERE id = ?", (iid,)).fetchone()
        item = dict(row) if row else None
        run = None
        if item:
            run_row = conn.execute("SELECT * FROM payroll_runs WHERE id = ?", (item["run_id"],)).fetchone()
            run = dict(run_row) if run_row else None
    if not item or not run:
        raise HTTPException(404, "Payslip not found")
    teacher = storage.get_teacher(item["teacher_id"])
    if not teacher:
        raise HTTPException(404, "Teacher not found")
    no = storage.get_or_create_document_number("payslip", iid, "PS")
    pdf = pdf_generator.render_payslip_pdf(no, run["period_label"], teacher, item)
    return _pdf_response(pdf, f"{no}.pdf")


# --- notes --------------------------------------------------------

class NotesIn(BaseModel):
    text: str


@router.get("/notes", dependencies=[Depends(auth.require_cap("ledger"))])
def read_notes():
    return storage.get_notes()


@router.put("/notes", dependencies=[Depends(auth.require_cap("notes"))])
def write_notes(body: NotesIn):
    return storage.save_notes(body.text)


# --- Sales CRM integration (service-to-service, shared secret) ----------

CRM_INTEGRATION_SECRET = os.environ.get("CRM_INTEGRATION_SECRET", "")


class CrmWonIn(BaseModel):
    external_ref: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=300)
    attention: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=320)
    phone: str = Field(default="", max_length=60)
    amount: float = Field(gt=0, le=10_000_000)
    program: str = Field(default="Corporate training", max_length=200)
    sales_person: str = Field(default="", max_length=80)


@router.post("/integrations/crm/won")
def crm_won(body: CrmWonIn, request: Request):
    supplied = request.headers.get("x-crm-secret", "")
    if not CRM_INTEGRATION_SECRET or not hmac.compare_digest(supplied, CRM_INTEGRATION_SECRET):
        raise HTTPException(401, "Invalid integration secret")
    return crm.raise_won_invoice(**body.model_dump())


# --- LMS registration invoices (service-to-service, shared secret) --------
# Reuses LMS_SYNC_SECRET, the secret this app already sends to the LMS for the
# "invoice paid -> enrol" sync, so the pair needs no new secret. The LMS sends
# it back as x-lms-secret.

def _check_lms_secret(request: Request):
    supplied = request.headers.get("x-lms-secret", "").strip()
    secret = (lms_sync.LMS_SYNC_SECRET or "").strip()
    if not secret or not hmac.compare_digest(supplied, secret):
        raise HTTPException(401, "Invalid integration secret")


class LmsRegistrationIn(BaseModel):
    external_ref: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(default="", max_length=320)
    phone: str = Field(default="", max_length=60)
    course: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=100)
    timing: str = Field(default="", max_length=200)
    amount: float = Field(default=0, ge=0, le=1_000_000)   # standard price, 0 if none


class LmsAmountIn(BaseModel):
    amount: float = Field(ge=0, le=1_000_000)
    course_title: str = Field(min_length=1, max_length=200)


@router.post("/integrations/lms/registration")
def lms_registration(body: LmsRegistrationIn, request: Request):
    _check_lms_secret(request)
    return lms_invoices.raise_registration_invoice(**body.model_dump())


@router.post("/integrations/lms/registration/{external_ref}/amount")
def lms_registration_amount(external_ref: str, body: LmsAmountIn, request: Request):
    _check_lms_secret(request)
    try:
        out = lms_invoices.set_registration_amount(external_ref=external_ref, **body.model_dump())
    except ValueError as e:
        raise HTTPException(409, str(e))
    if out is None:
        raise HTTPException(404, "No invoice for this registration")
    return out


class LmsParticipantIn(BaseModel):
    name: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=20)


class LmsCorporateIn(BaseModel):
    external_ref: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=300)
    contact_name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=320)
    phone: str = Field(default="", max_length=60)
    pax: int | None = Field(default=None, ge=1, le=10_000)
    hrd_claim: str = Field(default="", max_length=20)
    topics: list[str] = Field(default=[], max_length=20)
    location: str = Field(default="", max_length=100)
    requirements: str = Field(default="", max_length=4000)
    ssm: str = Field(default="", max_length=40)
    mycoid: str = Field(default="", max_length=40)
    contact_role: str = Field(default="", max_length=80)
    mode: str = Field(default="", max_length=40)
    dates: list[str] = Field(default=[], max_length=3)
    start_time: str = Field(default="", max_length=10)
    end_time: str = Field(default="", max_length=10)
    participants: list[LmsParticipantIn] = Field(default=[], max_length=50)


@router.post("/integrations/lms/corporate")
def lms_corporate(body: LmsCorporateIn, request: Request):
    _check_lms_secret(request)
    return lms_quotes.raise_corporate_quote(**body.model_dump())


@router.post("/integrations/lms/registration/{external_ref}/cancel")
def lms_registration_cancel(external_ref: str, request: Request):
    _check_lms_secret(request)
    return lms_invoices.cancel_registration_invoice(external_ref=external_ref)


# --- documents (PDF) --------------------------------------------------

def _payer(tx: dict) -> str:
    if tx.get("payer_payee"):
        return tx["payer_payee"]
    desc = tx.get("description", "")
    return desc.split("—")[1].strip() if "—" in desc else (desc or "—")


def _pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/documents/{kind}/{ref_id}")
def generate_document(kind: str, ref_id: int, user: dict = Depends(auth.require_cap("documents"))):
    # Receipts/vouchers are looked up by transaction id, so without this an
    # admin could walk the ids and read the ledger one PDF at a time.
    if kind not in ("invoice", "quotation") and not auth.can(user["role"], "ledger"):
        allowed = {p["id"] for ps in storage.invoice_payments().values() for p in ps}
        if kind not in ("receipt", "cash-voucher") or ref_id not in allowed:
            raise HTTPException(403, "Your account can only issue receipts for invoice payments")
    try:
        return _generate_document(kind, ref_id)
    except HTTPException:
        raise
    except Exception as e:
        import logging
        logging.getLogger("cnc.pdf").exception("PDF generation failed for %s/%s", kind, ref_id)
        # Authenticated (director/admin) endpoint — surface the cause so the
        # owner can see it without digging through deploy logs.
        raise HTTPException(500, f"PDF generation failed: {type(e).__name__}: {e}")


def _generate_document(kind: str, ref_id: int):
    if kind == "quotation":
        q = quote_store.get_quotation(ref_id)
        if not q:
            raise HTTPException(404, "Quotation not found")
        return _pdf_response(quote_pdf.render_pdf(q), f"{q['number']}.pdf")
    if kind == "invoice":
        inv = storage.get_invoice(ref_id)
        if not inv:
            raise HTTPException(404, "Invoice not found")
        contact = storage.get_contact_by_name(inv["contact"], "debtor") or {}
        pdf = pdf_generator.render_invoice_pdf(
            inv["number"], inv["contact"], inv["date"], inv["due"], inv["amount"],
            description=inv.get("description"), status=inv.get("status"),
            email=contact.get("email"), phone=contact.get("phone"),
            discount_pct=inv.get("discount_pct") or 0, remarks=inv.get("remarks"),
            items=inv.get("items"),
            attention=inv.get("attention"), company=inv.get("company"), address=inv.get("address"),
            reference_no=inv.get("reference_no"), sales_type=inv.get("sales_type"),
            sales_person=inv.get("sales_person"), tax_pct=inv.get("tax_pct") or 0,
            deposit=inv.get("deposit") or 0,
            receipt_no=storage.paid_receipt_number(inv["number"]),
        )
        return _pdf_response(pdf, f"{inv['number']}.pdf")

    tx = storage.get_transaction(ref_id)
    if not tx:
        raise HTTPException(404, "Transaction not found")
    tx = dict(tx)
    party = _payer(tx)

    if kind == "receipt":
        if tx["type"] != "in":
            raise HTTPException(422, "Receipts are only for cash-in transactions")
        no = storage.get_or_create_document_number("receipt", ref_id, "RCP")
        pdf = pdf_generator.render_receipt_pdf(no, tx["date"], party, tx["description"], tx["amount"],
                                               invoice=storage.invoice_for_payment(tx["description"]))
    elif kind == "cash-voucher":
        no = storage.get_or_create_document_number("cash-voucher", ref_id, "CV")
        pdf = pdf_generator.render_voucher_pdf(no, "cash", tx["date"], party, tx["description"], tx["category"], tx["amount"])
    elif kind == "payment-voucher":
        no = storage.get_or_create_document_number("payment-voucher", ref_id, "PV")
        pdf = pdf_generator.render_voucher_pdf(no, "payment", tx["date"], party, tx["description"], tx["category"], tx["amount"])
    else:
        raise HTTPException(404, "Unknown document kind")

    return _pdf_response(pdf, f"{no}.pdf")


# --- tax (Form B worksheet) ----------------------------------------------

@router.get("/tax/form-b-worksheet", dependencies=[Depends(auth.require_cap("transactions"))])
def form_b_worksheet(year: int, epf: float = 0, socso: float = 0, lifestyle: float = 0,
                     other: float = 0, zakat: float = 0):
    if companies.profile()["is_partnership"]:
        raise HTTPException(422, "Form B is for a sole proprietor. A partnership files Form P.")
    ws = tax.form_b_worksheet(year, epf=epf, socso=socso, lifestyle=lifestyle,
                              other_reliefs=other, zakat_paid=zakat)
    return _pdf_response(pdf_generator.render_form_b_worksheet_pdf(ws), f"Form-B-Worksheet-YA{year}.pdf")


# --- management account (one year's P&L and balance sheet) -----------------

@router.get("/accounts/{year}/pdf", dependencies=[Depends(auth.require_cap("transactions"))])
def management_account_pdf(year: int):
    d = accounts.management_account(year) if 2000 <= year <= 2100 else None
    if not d:
        raise HTTPException(404, f"No transactions recorded in {year}")
    return _pdf_response(pdf_generator.render_management_account_pdf(d), f"Management-Account-{year}.pdf")


# --- tax (Borang B draft) -------------------------------------------------

def _sole_proprietor(year: int):
    if companies.profile()["is_partnership"]:
        raise HTTPException(422, "Borang B is for a sole proprietor. A partnership files Borang P.")
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "Unknown year")


@router.get("/tax/borang-b", dependencies=[Depends(auth.require_cap("transactions"))])
def get_borang_b(year: int):
    _sole_proprietor(year)
    return {**borang_b.draft(year), "form": {"other": borang_b.OTHER_INPUTS, "reliefs": borang_b.RELIEFS}}


class BorangBIn(BaseModel):
    amounts: dict[str, float] = {}
    personal: list[int] = Field([], max_length=5000)
    wages: list[int] = Field([], max_length=5000)


@router.put("/tax/borang-b", dependencies=[Depends(auth.require_cap("transactions"))])
def save_borang_b(year: int, body: BorangBIn):
    _sole_proprietor(year)
    try:
        borang_b.save_inputs(year, body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    return get_borang_b(year)


@router.get("/tax/borang-b/pdf", dependencies=[Depends(auth.require_cap("transactions"))])
def borang_b_pdf(year: int):
    _sole_proprietor(year)
    return _pdf_response(pdf_generator.render_borang_b_pdf(borang_b.draft(year)), f"Borang-B-Draft-YA{year}.pdf")


# --- tax (Borang P draft and CP30, partnerships only) ----------------------

def _partnership(year: int):
    if not companies.profile()["is_partnership"]:
        raise HTTPException(422, "Borang P is for a partnership. A sole proprietor files Borang B.")
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "Unknown year")


@router.get("/tax/borang-p", dependencies=[Depends(auth.require_cap("transactions"))])
def get_borang_p(year: int):
    _partnership(year)
    return {**borang_p.draft(year), "form": {"inputs": borang_p.INPUTS, "partner": borang_p.PARTNER_INPUTS}}


class BorangPIn(BaseModel):
    amounts: dict[str, float] = {}
    disallowed: list[int] = Field([], max_length=5000)
    partners: dict[str, dict[str, float]] = {}


@router.put("/tax/borang-p", dependencies=[Depends(auth.require_cap("transactions"))])
def save_borang_p(year: int, body: BorangPIn):
    _partnership(year)
    try:
        borang_p.save_inputs(year, body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    return get_borang_p(year)


@router.get("/tax/borang-p/pdf", dependencies=[Depends(auth.require_cap("transactions"))])
def borang_p_pdf(year: int):
    _partnership(year)
    return _pdf_response(pdf_generator.render_borang_p_pdf(borang_p.draft(year)), f"Borang-P-Draft-YA{year}.pdf")


@router.get("/tax/cp30/{n}", dependencies=[Depends(auth.require_cap("transactions"))])
def cp30_pdf(n: int, year: int):
    _partnership(year)
    d = borang_p.draft(year)
    partner = next((c for c in d["cp30"] if c["n"] == n), None)
    if not partner:
        raise HTTPException(404, "Partner not found")
    return _pdf_response(pdf_generator.render_cp30_pdf(d, partner), f"CP30-YA{year}-Partner-{n}.pdf")


# --- freelance tutors (payment statements) --------------------------------

def _tutor_summary(year: int) -> list:
    out = []
    for name, txs in tax.tutor_payments(year).items():
        tutor = storage.ensure_tutor(name)
        out.append({**tutor, "payments": len(txs), "total": round(tax.tutor_total(txs), 2)})
    return sorted(out, key=lambda t: t["name"].lower())


@router.get("/tutors", dependencies=[Depends(auth.require_cap("transactions"))])
def list_tutors(year: int):
    return _tutor_summary(year)


class TutorPatch(BaseModel):
    ic: str | None = None
    tax_no: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None


@router.patch("/tutors/{tid}", dependencies=[Depends(auth.require_cap("transactions"))])
def edit_tutor(tid: int, body: TutorPatch):
    if not storage.get_tutor(tid):
        raise HTTPException(404, "Tutor not found")
    storage.update_tutor(tid, body.model_dump(exclude_none=True))
    return storage.get_tutor(tid)


@router.get("/tutors/{tid}/statement", dependencies=[Depends(auth.require_cap("transactions"))])
def tutor_statement(tid: int, year: int):
    tutor = storage.get_tutor(tid)
    if not tutor:
        raise HTTPException(404, "Tutor not found")
    txs = next((v for k, v in tax.tutor_payments(year).items() if k.lower() == tutor["name"].lower()), None)
    if not txs:
        raise HTTPException(404, f"No payments to {tutor['name']} in {year}")
    doc_no = f"PS-{year}-{tid:03d}"
    pdf = pdf_generator.render_tutor_statement_pdf(doc_no, year, tutor, txs)
    return _pdf_response(pdf, f"{doc_no}.pdf")
