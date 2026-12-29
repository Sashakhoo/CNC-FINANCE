"""A marketing account signs in (for the Sales CRM) but reaches nothing in Finance."""
from fastapi.testclient import TestClient

import auth
import main
from test_stamp import ORIGIN, app_client, boss  # noqa: F401


def test_marketing_has_only_crm(boss):
    r = boss.post("/api/users", json={"username": "creator", "password": "marketing-pass-123", "role": "marketing"},
                  headers=ORIGIN)
    assert r.status_code == 200, r.text
    creator = TestClient(main.app)  # not the shared director client
    r = creator.post("/api/login", json={"username": "creator", "password": "marketing-pass-123"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert creator.get("/api/me").json()["caps"] == ["crm"]
    for path in ("state", "contacts", "company", "stamp/overview", "stamp/config", "stamp/documents", "quotations",
                 "transactions", "teachers", "users"):
        assert creator.get(f"/api/{path}").status_code in (403, 404, 405), path
    assert auth.caps_for("marketing") == ["crm"]
