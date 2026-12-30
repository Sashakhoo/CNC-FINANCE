from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update

from app.models import ClockEvent
from tests.test_content import _creator
from tests.test_crm import _admin
from tests.test_sales import _login

JPEG = b"\xff\xd8\xff\xe0 demo"
URL = "/api/content/clock"
JB = {"latitude": "1.4927", "longitude": "103.7414", "accuracy_m": "18.6"}


def _photo(data=JPEG):
    return {"photo": ("p.jpg", data, "image/jpeg")}


async def _press(client, kind, data=JPEG, **form):
    return await client.post(URL, data={"kind": kind, **form}, files=_photo(data))


async def test_clock_in_and_out_records_time_photo_and_place(client, finance, db):
    rep = await _creator(client, finance)
    assert (await _press(client, "IN")).status_code == 403  # only marketing clocks in, not the director
    await _login(client, finance, "sabrina", "admin")
    assert (await _press(client, "OUT")).status_code == 409
    r = await _press(client, "IN", **JB)
    assert r.status_code == 200, r.text
    assert (await _press(client, "IN", **JB)).status_code == 409  # double tap
    view = (await client.get(URL)).json()
    assert view["running"]["id"] == r.json()["id"]
    assert (await _press(client, "OUT")).status_code == 200  # location refused: still saved

    await _admin(client, finance)
    view = (await client.get(URL, params={"user_id": rep})).json()
    assert view["running"] is None and len(view["sessions"]) == 1
    s = view["sessions"][0]
    assert (s["in"]["latitude"], s["in"]["longitude"], s["in"]["accuracy_m"]) == (1.4927, 103.7414, 19)
    assert s["out"]["latitude"] is None and s["minutes"] == 0
    got = await client.get(f"{URL}/{s['in']['id']}/photo")
    assert got.content == JPEG and got.headers["content-type"] == "image/jpeg" and "no-store" in got.headers["cache-control"]


async def test_bad_photo_or_place_is_refused(client, finance, db):
    await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    assert (await client.post(URL, data={"kind": "IN"})).status_code == 422
    assert (await _press(client, "IN", data=b"<svg onload=alert(1)>")).status_code == 422
    assert (await _press(client, "IN", data=JPEG + b"0" * 1024 * 1024)).status_code == 413
    for lat in ("91", "nan", "inf"):
        assert (await _press(client, "IN", latitude=lat, longitude="1")).status_code == 422
    # Half a location is no location.
    assert (await _press(client, "IN", latitude="1.5")).status_code == 200
    assert (await client.get(URL)).json()["running"]["latitude"] is None


async def test_nobody_else_sees_the_photo(client, finance, db):
    await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    eid = (await _press(client, "IN")).json()["id"]
    other = await _login(client, finance, "farid", "admin")
    assert (await client.get(f"{URL}/{eid}/photo")).status_code == 403  # sales role
    await _admin(client, finance)
    await client.patch(f"/api/auth/users/{other['id']}", json={"role": "MARKETING"})
    await _login(client, finance, "farid", "admin")
    assert (await client.get(f"{URL}/{eid}/photo")).status_code == 404
    assert (await client.get(URL)).json()["sessions"] == []


async def test_forgotten_clock_out_does_not_block_the_next_day(client, finance, db):
    await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    first = (await _press(client, "IN")).json()["id"]
    at = await db.scalar(select(ClockEvent.at).where(ClockEvent.id == first))
    await db.execute(update(ClockEvent).where(ClockEvent.id == first).values(at=at - timedelta(hours=20)))
    await db.commit()
    assert (await client.get(URL)).json()["running"] is None
    assert (await _press(client, "OUT")).status_code == 409
    assert (await _press(client, "IN")).status_code == 200
    assert (await _press(client, "OUT")).status_code == 200


def test_the_site_lets_its_own_pages_use_camera_and_location():
    conf = (Path(__file__).parents[2] / "nginx" / "default.conf.template")
    if conf.exists():  # the backend image doesn't include it
        assert "geolocation=(self)" in conf.read_text() and "camera=(self)" in conf.read_text()
