import struct
from io import BytesIO

from docx import Document

from tests.test_content import _creator
from tests.test_crm import _admin
from tests.test_sales import _login


def jpeg(w=320, h=480) -> bytes:
    """The smallest file that reads as a JPEG of this size."""
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00\x48\x00\x48\x00\x00"
    sof = b"\xff\xc0\x00\x0b\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x00\xff\xd9"


def _file(data):
    return {"file": ("p.jpg", data, "image/jpeg")}


async def _new(client, title="Promo: AI & you"):
    r = await client.post("/api/content/videos", json={"title": title, "video_type": "AI_STANDARD"})
    return f"/api/content/videos/{r.json()['id']}"


def _pack(*scenes):
    return {"pack": {"hook": "Stop <scrolling>", "points": "One\nTwo", "cta": "Sign up", "caption": "#ai 你好",
                     "scenes": list(scenes)}}


async def test_picture_on_a_scene_and_word_export(client, finance, db):
    rep = await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    url = await _new(client)
    img = await client.post(f"{url}/images", files=_file(jpeg()))
    assert img.status_code == 200, img.text
    iid = img.json()["id"]
    got = await client.get(f"{url}/images/{iid}")
    assert got.content == jpeg() and got.headers["content-type"] == "image/jpeg"
    body = _pack({"visual": "Office\x07 at night", "voice": "Hello", "seconds": 75, "image_id": iid}, {"visual": "Desk"})
    assert (await client.patch(url, json=body)).status_code == 200
    r = await client.get(f"{url}/export")
    assert r.status_code == 200 and "Promo%20AI%20you%20storyboard.docx" in r.headers["content-disposition"]
    doc = Document(BytesIO(r.content))
    info, script, board, posting = doc.tables
    assert [c.text for c in info.columns[1].cells][:2] == ["AI standard", "sabrina"]
    assert [c.text for c in script.columns[1].cells] == ["Stop <scrolling>", "One\nTwo", "Sign up"]
    assert [c.text for c in board.rows[1].cells] == ["1", "", "Office at night", "Hello", "75"]
    assert len(board.rows) == 4 and len(doc.inline_shapes) == 1  # always at least 3 scene rows
    assert posting.rows[0].cells[1].text == "#ai 你好" and any("1:15" in p.text for p in doc.paragraphs)

    await _admin(client, finance)
    assert (await client.get(f"{url}/export")).status_code == 200
    assert rep


async def test_an_empty_video_exports_the_blank_template(client, finance, db):
    await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    r = await client.get(f"{await _new(client, '...')}/export")
    assert r.status_code == 200 and len(Document(BytesIO(r.content)).tables) == 4


async def test_pictures_are_checked_and_stay_with_their_video(client, finance, db):
    await _creator(client, finance)
    await _login(client, finance, "sabrina", "admin")
    one, two = await _new(client, "One"), await _new(client, "Two")
    for bad in (b"<svg onload=alert(1)>", b"\xff\xd8\xff junk"):
        assert (await client.post(f"{one}/images", files=_file(bad))).status_code == 422
    assert (await client.post(f"{one}/images", files=_file(jpeg() + b"0" * 2 * 1024 * 1024))).status_code == 413
    iid = (await client.post(f"{one}/images", files=_file(jpeg()))).json()["id"]
    assert (await client.get(f"{two}/images/{iid}")).status_code == 404
    assert (await client.patch(two, json=_pack({"visual": "x", "image_id": iid}))).status_code == 422
    # Saving without it keeps a fresh picture, so a second open window doesn't lose it.
    assert (await client.patch(one, json=_pack({"visual": "x"}))).status_code == 200
    assert (await client.get(f"{one}/images/{iid}")).status_code == 200

    other = await _login(client, finance, "farid", "admin")
    await _admin(client, finance)
    await client.patch(f"/api/auth/users/{other['id']}", json={"role": "MARKETING"})
    await _login(client, finance, "farid", "admin")
    assert (await client.get(f"{one}/images/{iid}")).status_code == 404
    assert (await client.get(f"{one}/export")).status_code == 404
