from datetime import datetime, timedelta, timezone

from tests.conftest import finance_session
from tests.test_crm import _admin, _company, _contact


async def _login(client, finance, username, role):
    client.cookies.clear()
    from app.core import auth
    auth._cache.clear()
    client.cookies.update(finance_session(finance, username=username, role=role, token=f"tok-{username}"))
    return (await client.get("/api/auth/me")).json()


def _at(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


async def test_assign_targets_and_my_day(client, finance, db):
    rep = await _login(client, finance, "aina", "admin")          # Finance "admin" → CRM SALES
    await _admin(client, finance)
    co = await _company(client, deal_value=None)
    await client.patch(f"/api/companies/{co['id']}", json={"deal_value": 8000})
    lead = await _contact(client, co["id"])
    assert (await client.post("/api/sales/assign", json={"ids": [lead["id"]], "owner_id": rep["id"]})).json() == {"changed": 1}
    assert (await client.patch(f"/api/contacts/{lead['id']}", json={"follow_up_at": _at(-3)})).status_code == 200
    r = await client.put(f"/api/sales/targets/{rep['id']}", json={"calls": 40, "meetings": 12, "proposals": 5, "sales": 30000})
    assert r.status_code == 200, r.text

    await _login(client, finance, "aina", "admin")
    await client.post("/api/activities", json={"activity_type": "call", "text": "Rang", "contact_id": lead["id"]})
    await client.post(f"/api/contacts/{lead['id']}/status", json={"status": "PROPOSAL"})
    day = (await client.get("/api/sales/my-day")).json()
    assert day["actual"] == {"calls": 1, "meetings": 0, "proposals": 1, "sales": 0.0, "commission": 0}
    assert day["target"]["meetings"] == 12 and day["open_leads"] == 1
    assert [x["id"] for x in day["overdue"]] == [lead["id"]] and day["overdue"][0]["days_overdue"] >= 2

    await _admin(client, finance)
    team = (await client.get("/api/sales/team")).json()
    row = next(x for x in team["reps"] if x["id"] == rep["id"])
    assert row["overdue"] == 1 and row["on_schedule"] == 0 and row["open_leads"] == 1
    assert team["totals"]["pipeline_value"] == 8000 and team["totals"]["sales_target"] == 30000
    assert team["totals"]["unassigned"] == 0


async def test_won_deal_counts_for_the_owner(client, finance, db):
    rep = await _login(client, finance, "aina", "admin")
    await _admin(client, finance)
    co = await _company(client)
    await client.patch(f"/api/companies/{co['id']}", json={"deal_value": 8000})
    lead = await _contact(client, co["id"])
    await client.post("/api/sales/assign", json={"ids": [lead["id"]], "owner_id": rep["id"]})
    # The admin closes it; the rep still gets the credit. Finance being unreachable doesn't undo the win.
    finance.post(url__regex=r".*").respond(500, json={"detail": "down"})
    assert (await client.post(f"/api/contacts/{lead['id']}/status", json={"status": "WON"})).status_code == 200
    row = next(x for x in (await client.get("/api/sales/team")).json()["reps"] if x["id"] == rep["id"])
    assert row["actual"]["sales"] == 8000 and row["open_leads"] == 0
    assert row["actual"]["commission"] == 800  # training, 10%


async def test_sales_rep_cannot_manage(client, finance, db):
    boss = await _login(client, finance, "owner", "director")
    await _login(client, finance, "aina", "admin")
    assert (await client.get("/api/sales/team")).status_code == 403
    assert (await client.get("/api/sales/leads")).status_code == 403
    assert (await client.post("/api/sales/assign", json={"ids": [1], "owner_id": None})).status_code == 403
    body = {"calls": 1, "meetings": 1, "proposals": 1, "sales": 1}
    assert (await client.put(f"/api/sales/targets/{boss['id']}", json=body)).status_code == 403
    assert (await client.get("/api/sales/my-day", params={"user_id": boss["id"]})).status_code == 403
