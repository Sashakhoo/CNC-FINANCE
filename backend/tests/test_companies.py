"""Two companies in one app: records never mix, and access is per company."""
import io
import os

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import auth
import companies
import main
import pdf_generator
import quote_pdf
import stamp_files
import storage

O = {"Origin": "http://testserver"}
PW = "test-password-1"


def client(name):
    c = TestClient(main.app)
    r = c.post("/api/login", json={"username": name, "password": PW})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture(scope="module")
def app():
    with TestClient(main.app):
        for name, role, keys in (("boss", "director", None), ("staff", "admin", None),
                                 ("both", "admin", {"cnc": "admin", "cts": "admin"}),
                                 ("partner", "director", {"cts": "director"}),
                                 ("sales", "admin", {"cnc": "admin", "cts": "director"}),
                                 ("clerk", "admin", {"cts": "admin"})):
            salt, h = auth.hash_new(PW)
            uid = storage.create_user(name, salt, h, role)
            if keys:
                companies.set_roles(uid, keys)
        yield


@pytest.fixture(autouse=True)
def html_pdfs(monkeypatch):
    """WeasyPrint may be missing here: return the page the PDF is made from."""
    monkeypatch.setattr(pdf_generator, "_render", lambda html: html.encode())
    monkeypatch.setattr(main.stamp_api, "_rate_limit", lambda ip: None)


INVOICE = {"contact": "Second Co Customer", "date": "2026-12-20", "due": "2027-01-19", "amount": 1000,
           "items": [{"description": "Website", "qty": 1, "unit_price": 1000}]}


def test_new_company_starts_empty(app):
    c = client("boss")
    s = c.get("/api/state?co=cts").json()
    for k in ("transactions", "contacts", "invoices", "quotations", "assets", "teachers"):
        assert s[k] == [], k
    assert len(c.get("/api/state").json()["transactions"]) > 50      # the main ledger is still there
    meta = c.get("/api/quotes/meta?co=cts").json()
    assert (meta["courses"], meta["programmes"], meta["clients"], meta["hrdc"]) == ([], [], [], False)
    assert meta["settings"]["tp_number"] == "" and meta["settings"]["trainers"] == []
    stamps = c.get("/api/stamp/stamps?co=cts").json()
    assert "Company Chop" not in str(stamps)


def test_records_and_numbering_stay_apart(app):
    c = client("boss")
    before = c.get("/api/state").json()
    inv = c.post("/api/invoices?co=cts", json=INVOICE, headers=O).json()
    assert inv["number"] == "CTS-INV-001"
    paid = c.patch(f"/api/invoices/{inv['id']}/status?co=cts", json={"status": "Paid"}, headers=O)
    assert paid.status_code == 200, paid.text
    c.post("/api/transactions?co=cts", json={"date": "2026-12-20", "description": "Hosting", "type": "out",
                                             "category": "Supplies", "amount": 40}, headers=O)
    c.put("/api/notes?co=cts", json={"text": "second"}, headers=O)
    assert c.get("/api/state").json() == before                       # nothing moved in the first
    s = c.get("/api/state?co=cts").json()
    assert sorted(t["amount"] for t in s["transactions"]) == [40, 1000]
    assert {t["category"] for t in s["transactions"]} == {"Supplies", "Consulting Revenue"}
    assert s["invoices"][0]["status"] == "Paid" and s["notes"]["text"] == "second"
    main_inv = c.post("/api/invoices", json=INVOICE, headers=O).json()
    assert not main_inv["number"].startswith("CTS")
    c.delete(f"/api/invoices/{main_inv['id']}", headers=O)
    assert len(c.get("/api/state?co=cts").json()["invoices"]) == 1
    assert os.path.basename(storage.db_path("cts")) == "company-cts.db"


def unpaid_invoice_html(c, co="cts"):
    iid = c.post(f"/api/invoices?co={co}", json=INVOICE, headers=O).json()["id"]
    html = c.get(f"/api/documents/invoice/{iid}?co={co}").text
    c.delete(f"/api/invoices/{iid}?co={co}", headers=O)
    return html


def test_documents_carry_the_right_letterhead(app):
    c = client("boss")
    second = c.get("/api/state?co=cts").json()
    iid, tid = second["invoices"][0]["id"], next(t["id"] for t in second["transactions"] if t["type"] == "in")
    html = c.get(f"/api/documents/invoice/{iid}?co=cts").text
    assert "CNC TECHNOLOGY AND SOLUTION" in html and "202603331631 (003918079-P)" in html
    assert "PAYMENT</div>" not in html                                # paid: no bank details to pay into
    assert "contact us for payment details" in unpaid_invoice_html(c)
    receipt = c.get(f"/api/documents/receipt/{tid}?co=cts").text
    assert "CTS-RCP-001" in receipt
    q = c.post("/api/quotes/preview?co=cts", json={"company": "X", "show_address": True, "items": [
        {"title": "App", "qty": 1, "unit_price": 5}]}, headers=O).json()["html"]
    assert "CNC Technology and Solution" in q and "Room 10" in q and "CTS-QUO-###" in q
    first = companies.DEFAULTS["cnc"]
    for page in (html, receipt, q):
        for private in ("name", "short_name", "reg_no", "bank_account_no", "phone", "email"):
            assert first[private] not in page, private
    old = c.get(f"/api/documents/invoice/{c.get('/api/state').json()['invoices'][0]['id']}").text
    assert first["bank_account_no"] in unpaid_invoice_html(c, "cnc")
    assert first["name"] in old and "CNC TECHNOLOGY" not in old


def test_hrdc_and_form_b_only_where_they_apply(app):
    c = client("boss")
    body = {"qtype": "hrdc", "company": "X", "items": [{"title": "A", "qty": 1, "unit_price": 5}]}
    assert c.post("/api/quotes?co=cts", json=body, headers=O).status_code == 422
    assert c.post("/api/quotes/preview?co=cts", json=body, headers=O).status_code == 422
    assert c.post("/api/quotes", json=body, headers=O).status_code == 200
    assert c.get("/api/tax/form-b-worksheet?year=2026&co=cts").status_code == 422
    assert c.get("/api/tax/form-b-worksheet?year=2026").status_code == 200


def test_access_is_per_company(app):
    staff, clerk, both = client("staff"), client("clerk"), client("both")
    paths = ("/api/me", "/api/state", "/api/company", "/api/quotes", "/api/quotes/meta", "/api/stamp/config",
             "/api/stamp/documents", "/api/documents/invoice/1")
    for p in paths:
        assert staff.get(f"{p}?co=cts").status_code == 403, p
        assert clerk.get(p).status_code == 403, p
        assert clerk.get(f"{p}?co=cnc").status_code == 403, p
    assert staff.post("/api/invoices?co=cts", json=INVOICE, headers=O).status_code == 403
    assert clerk.post("/api/invoices", json=INVOICE, headers=O).status_code == 403
    assert [x["key"] for x in staff.get("/api/companies").json()] == ["cnc"]
    assert [x["key"] for x in clerk.get("/api/companies").json()] == ["cts"]
    assert both.get("/api/me").status_code == both.get("/api/me?co=cts").status_code == 200
    # the role's limits hold in the second company too
    assert clerk.get("/api/state?co=cts").json()["transactions"] == []
    assert clerk.get("/api/transactions?co=cts").status_code == 403
    assert "share" not in str(clerk.get("/api/company?co=cts").json()["partners"])
    assert clerk.get("/api/state?co=nope").status_code == 404
    anon = TestClient(main.app)
    assert anon.get("/api/companies").status_code == anon.get("/api/state?co=cts").status_code == 401


def test_limited_director_runs_one_company_only(app):
    p = client("partner")
    assert p.get("/api/state?co=cts").json()["transactions"]
    assert "users" not in p.get("/api/me?co=cts").json()["caps"]
    uid = p.get("/api/me?co=cts").json()["id"]
    for r in (p.get("/api/users?co=cts"), p.get("/api/users"),
              p.patch(f"/api/users/{uid}?co=cts", json={"companies": {"cnc": "director", "cts": "director"}}, headers=O),
              p.post("/api/users?co=cts", json={"username": "x", "password": PW, "role": "director"}, headers=O)):
        assert r.status_code == 403
    names = p.get("/api/stamp/config?co=cts").json()["users"]
    assert "staff" not in names and "partner" in names


def test_admin_in_one_company_director_in_the_other(app):
    s = client("sales")
    first, second = s.get("/api/me").json(), s.get("/api/me?co=cts").json()
    assert (first["role"], second["role"]) == ("admin", "director")
    assert "ledger" not in first["caps"] and "ledger" in second["caps"]
    assert "users" not in first["caps"] + second["caps"]
    # Code N Code Solution: invoices, but no totals and no company settings
    assert s.get("/api/state").json()["transactions"] == []
    assert s.get("/api/transactions").status_code == s.get("/api/payroll/runs").status_code == 403
    assert s.get("/api/stamp/settings").status_code == s.get("/api/users").status_code == 403
    assert s.delete("/api/company/logo", headers=O).status_code == 403
    # CNC Technology and Solution: everything but accounts
    assert s.get("/api/state?co=cts").json()["transactions"]
    assert s.get("/api/payroll/runs?co=cts").status_code == s.get("/api/stamp/settings?co=cts").status_code == 200
    assert s.delete("/api/company/logo?co=cts", headers=O).status_code == 200
    assert s.get("/api/company?co=cts").json()["partners"][1]["share"] == 50
    uid = first["id"]
    for co in ("", "?co=cts"):
        assert s.get(f"/api/users{co}").status_code == 403
        assert s.patch(f"/api/users/{uid}{co}", json={"companies": {"cnc": "director"}}, headers=O).status_code == 403
    login = TestClient(main.app).post("/api/login?co=cts", json={"username": "sales", "password": PW}).json()
    assert login["role"] == "director"


def test_director_grants_access(app):
    c = client("boss")
    users = {u["username"]: u for u in c.get("/api/users").json()}
    assert users["staff"]["companies"] == {"cnc": "admin"}
    assert users["boss"]["companies"] == {"cnc": "director", "cts": "director"}
    url = f"/api/users/{users['staff']['id']}"
    assert c.patch(url, json={"companies": {}}, headers=O).status_code == 422
    assert c.patch(url, json={"companies": {"nope": "admin"}}, headers=O).status_code == 422
    assert c.patch(f"/api/users/{users['boss']['id']}", json={"companies": {"cts": "director"}}, headers=O).status_code == 400
    assert c.patch(url, json={"companies": {"cnc": "owner"}}, headers=O).status_code == 422
    assert c.patch(url, json={"companies": {"cnc": "admin", "cts": "viewer"}}, headers=O).json()["companies"] == {
        "cnc": "admin", "cts": "viewer"}
    assert client("staff").get("/api/stamp/documents?co=cts").status_code == 200
    assert client("staff").get("/api/state?co=cts").status_code == 403      # a viewer has no finance pages
    c.patch(url, json={"companies": {"cnc": "admin"}}, headers=O)
    assert client("staff").get("/api/state?co=cts").status_code == 403
    # a limited director doesn't count as someone who can manage accounts
    assert storage.count_active_directors(exclude_id=users["boss"]["id"]) == 0


def test_company_details_can_be_edited(app):
    c = client("boss")
    keep = c.get("/api/company?co=cts").json()
    body = {k: keep[k] for k in companies.DEFAULTS["cts"]}
    assert client("clerk").put("/api/company?co=cts", json=body, headers=O).status_code == 403
    bad = {**body, "partners": [{"name": "A", "share": 60}, {"name": "B", "share": 30}]}
    assert c.put("/api/company?co=cts", json=bad, headers=O).status_code == 422
    assert c.put("/api/company?co=cts", json={**body, "bank_name": "CIMB"}, headers=O).status_code == 422
    new = c.put("/api/company?co=cts", json={**body, "short_name": 'CNC <Intelligence>";}', "bank_name": "CIMB",
                                             "bank_account_name": "CNC TECH", "bank_account_no": "123"}, headers=O).json()
    assert new["bank_account_no"] == "123"
    # a nickname never replaces the registered name on a document
    q = c.post("/api/quotes/preview?co=cts", json={"company": "X", "items": []}, headers=O).json()["html"]
    assert "CNC TECHNOLOGY AND SOLUTION" in q and "Intelligence" not in q
    assert "CIMB" in unpaid_invoice_html(c)
    assert c.get("/api/company").json()["bank_name"] == companies.DEFAULTS["cnc"]["bank_name"]
    png = io.BytesIO(); Image.new("RGB", (40, 20), "red").save(png, "PNG")
    main_logo = c.get("/api/company").json()["logo_uri"]
    assert c.put("/api/company/logo?co=cts", content=png.getvalue(), headers=O).json()["has_logo"]
    assert c.put("/api/company/logo?co=cts", content=b"<svg onload=x>", headers=O).status_code == 400
    assert c.get("/api/company").json()["logo_uri"] == main_logo
    assert c.delete("/api/company/logo?co=cts", headers=O).json()["logo_uri"] == main_logo
    c.put("/api/company?co=cts", json=body, headers=O)


def test_stamped_documents_stay_apart_but_public_checks_find_both(app):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); pdf = canvas.Canvas(buf); pdf.drawString(80, 700, "Agreement"); pdf.save()
    c, anon = client("boss"), TestClient(main.app)
    r = c.post("/api/stamp/documents?co=cts&filename=a.pdf", content=buf.getvalue(), headers=O)
    assert r.status_code == 200, r.text
    did = r.json()["document_id"]
    assert c.get(f"/api/stamp/documents/{did}").status_code == 404
    assert c.get(f"/api/stamp/documents/{did}?co=cts").status_code == 200
    with storage.use_company("cts"):
        assert stamp_files.storage_root().endswith("company-cts")
        assert any(f.endswith(".pdf") for _, _, fs in os.walk(stamp_files.storage_root()) for f in fs)
    stamp = next(s for s in c.get("/api/stamp/config?co=cts").json()["stamps"] if s["name"] == "Approved")
    draft = {"items": [{"kind": "stamp", "stamp_id": stamp["id"], "page": 1, "pages": "all", "x": .1, "y": .1,
                        "w": .2, "h": .06}]}
    done = c.post(f"/api/stamp/documents/{did}/finalize?co=cts", json=draft, headers=O)
    assert done.status_code == 200, done.text
    by_id = anon.get(f"/api/verify/{did}").json()                      # the public link names no company
    assert (by_id["status"], by_id["company"]) == ("REGISTERED", "CNC TECHNOLOGY AND SOLUTION")
    stamped = c.get(f"/api/stamp/documents/{did}/download?co=cts").content
    assert anon.post("/api/verify", content=stamped).json()["status"] == "VERIFIED"
    assert anon.get("/api/verify/CNC-20260101-ZZZZZZ").json()["status"] == "NOT_FOUND"
    assert storage.current_company() == "cnc"


def test_signing_link_opens_the_right_company(app):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); pdf = canvas.Canvas(buf); pdf.drawString(80, 700, "Deal"); pdf.save()
    c, anon = client("boss"), TestClient(main.app)
    did = c.post("/api/stamp/documents?co=cts&filename=b.pdf", content=buf.getvalue(), headers=O).json()["document_id"]
    items = [{"kind": "signer", "signer_name": "Client", "field": "signature", "page": 1, "pages": "all",
              "x": .1, "y": .7, "w": .25, "h": .06}]
    r = c.post(f"/api/stamp/documents/{did}/send-for-signature?co=cts", json={"items": items}, headers=O)
    assert r.status_code == 200, r.text
    token = r.json()["links"][0]["url"].rsplit("/", 1)[1]
    info = anon.get(f"/api/sign/{token}").json()
    assert (info["company"], info["document_id"]) == ("CNC TECHNOLOGY AND SOLUTION", did)
    assert anon.get(f"/api/sign/{token}/file").content.startswith(b"%PDF-")
    assert anon.post(f"/api/sign/{token}/decline", json={"reason": "No"}).json()["status"] == "DECLINED"
    assert c.get(f"/api/stamp/documents/{did}?co=cts").json()["signing"]["declined"] == 1
    assert anon.get("/api/sign/not-a-real-token").status_code == 404


def test_service_integrations_use_the_main_company(app):
    import lms_sync
    called = []
    orig, lms_sync.sync_invoice_to_lms = lms_sync.sync_invoice_to_lms, lambda *a, **k: called.append(1) or "ok"
    try:
        c = client("boss")
        for co in ("?co=cts", ""):
            inv = c.post(f"/api/invoices{co}", json=INVOICE, headers=O).json()
            c.patch(f"/api/invoices/{inv['id']}/status{co}", json={"status": "Paid"}, headers=O)
            assert len(called) == (0 if co else 1)
    finally:
        lms_sync.sync_invoice_to_lms = orig


def test_restart_changes_nothing(app):
    c = client("boss")
    first, second = c.get("/api/state").json(), c.get("/api/state?co=cts").json()
    main.on_startup()
    assert c.get("/api/state").json() == first and c.get("/api/state?co=cts").json() == second
