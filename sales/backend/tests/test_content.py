from app.api.content import DEFAULT_PLAN, pay_for, score
from tests.test_crm import _admin
from tests.test_sales import _login

LINK = "https://drive.example.com/v"


async def _creator(client, finance):
    me = await _login(client, finance, "sabrina", "admin")
    await _admin(client, finance)
    assert (await client.patch(f"/api/auth/users/{me['id']}", json={"role": "MARKETING"})).status_code == 200
    return me["id"]


def test_score_matches_the_tracker():
    t = DEFAULT_PLAN["targets"]
    full = {"normal": 12, "ai_standard": 6, "ai_premium": 2, "scripts": 20, "storyboards": 8, "ideas": 24,
            "reports": 4, "first_pass": 90, "on_time": 95}
    assert score(full, t) == 100
    assert score({**full, "normal": 6}, t) == 90


def test_pay_per_video_plus_full_bonus():
    def pay(n):
        return pay_for({"normal": n, "ai_standard": 0, "ai_premium": 0}, DEFAULT_PLAN)

    assert (pay(19)["video_pay"], pay(19)["bonus"]) == (1330, 0)
    assert (pay(20)["video_pay"], pay(20)["bonus"], pay(20)["total_pay"]) == (1400, 200, 1600)


async def test_footage_to_approval(client, finance, db):
    rep = await _creator(client, finance)
    r = await client.post("/api/content/videos", json={"title": "Promo", "video_type": "NORMAL", "owner_id": rep,
                                                        "footage_url": LINK, "note": "Cut to 60s"})
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    bad = await client.patch(f"/api/content/videos/{vid}", json={"video_url": "javascript:alert(1)"})
    assert bad.status_code == 422

    await _login(client, finance, "sabrina", "admin")
    assert (await client.post(f"/api/content/videos/{vid}/submit")).status_code == 422  # no video link yet
    files = {"file": ("board.pdf", b"%PDF-1.4 demo", "application/pdf")}
    assert (await client.post(f"/api/content/videos/{vid}/files/storyboard", files=files)).status_code == 200
    got = await client.get(f"/api/content/videos/{vid}/files/storyboard")
    assert got.content == b"%PDF-1.4 demo" and got.headers["content-disposition"].startswith("attachment")
    html = {"file": ("x.html", b"<script>", "text/html")}
    assert (await client.post(f"/api/content/videos/{vid}/files/script", files=html)).status_code == 422
    await client.patch(f"/api/content/videos/{vid}", json={"video_url": LINK, "note": "changed by her"})
    assert (await client.post(f"/api/content/videos/{vid}/submit")).status_code == 200
    # She can't approve her own work, or see the CRM.
    assert (await client.post(f"/api/content/videos/{vid}/review", json={"approve": True})).status_code == 403
    for path in ("/api/companies", "/api/sales/my-day", "/api/auth/users", "/api/prospects"):
        assert (await client.get(path)).status_code == 403, path
    assert (await client.put("/api/content/report", json={"ideas": 6})).status_code == 200

    await _admin(client, finance)
    assert (await client.post(f"/api/content/videos/{vid}/review", json={"approve": False})).status_code == 422
    ok = await client.post(f"/api/content/videos/{vid}/review", json={"approve": True})
    assert ok.status_code == 200, ok.text
    view = (await client.get("/api/content/month", params={"user_id": rep})).json()
    assert view["stats"]["normal"] == 1 and view["stats"]["storyboards"] == 1 and view["stats"]["first_pass"] == 100
    assert (view["video_pay"], view["bonus"], view["total_pay"]) == (70, 0, 70)
    assert view["videos"][0]["note"] == "Cut to 60s" and view["videos"][0]["files"]["storyboard"] == "board.pdf"
    assert (await client.patch(f"/api/content/videos/{vid}", json={"title": "Other"})).status_code == 409

    url = f"/api/content/months/{rep}/{view['month']}"
    assert (await client.put(url, json={"closed": True})).status_code == 200
    plan = {**DEFAULT_PLAN, "per_video": 9999}
    assert (await client.put(f"/api/content/plan/{rep}", json=plan)).status_code == 200
    closed = (await client.get("/api/content/month", params={"user_id": rep})).json()
    assert closed["closed"] and closed["per_video"] == 70  # a closed month keeps its figures


async def test_sales_cannot_see_content(client, finance, db):
    rep = await _creator(client, finance)
    await _login(client, finance, "aina", "admin")
    assert (await client.get("/api/content/month", params={"user_id": rep})).status_code == 403
    assert (await client.get("/api/content/creators")).status_code == 403


async def test_finance_marketing_role_needs_no_setup(client, finance, db):
    me = await _login(client, finance, "newcreator", "marketing")
    assert me["role"] == "MARKETING" and not me["can_edit"]
    assert (await client.get("/api/content/month")).status_code == 200
    assert (await client.get("/api/companies")).status_code == 403


async def test_template_counts_once_filled(client, finance, db):
    rep = await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    vid = (await client.post("/api/content/videos", json={"title": "Own idea", "video_type": "NORMAL"})).json()["id"]
    path = f"/api/content/videos/{vid}"

    async def stats():
        s = (await client.get("/api/content/month")).json()["stats"]
        return s["scripts"], s["storyboards"]

    scene = {"visual": "Teacher at the board", "voice": "Hi", "seconds": 5}
    half = {"hook": "Can your child code?", "scenes": [scene, scene]}
    assert (await client.patch(path, json={"pack": half})).status_code == 200
    assert await stats() == (0, 0)  # unfinished template
    full = {**half, "points": "Three projects", "cta": "Book a trial", "scenes": [scene] * 3, "caption": "#coding"}
    assert (await client.patch(path, json={"pack": full})).status_code == 200
    assert await stats() == (1, 1)
    saved = (await client.get("/api/content/month")).json()["videos"][0]
    assert saved["pack"] == full
    pdf = {"file": ("t.pdf", b"%PDF-1.4", "application/pdf")}
    assert (await client.post(f"{path}/files/thumbnail", files=pdf)).status_code == 422
    png = {"file": ("t.png", b"png", "image/png")}
    assert (await client.post(f"{path}/files/thumbnail", files=png)).status_code == 200
