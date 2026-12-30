"""Marketing content: the creator logs videos and reports; the director sends footage, approves and closes months.

The KPI score follows the 2027 tracker. Video pay is a fixed amount per approved video, plus a bonus once
the month's video target is reached. A video counts in the month it is approved, scripts and storyboards in
the month they are first added."""
import re
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import quote, urlsplit

from docx.image.image import Image as DocxImage
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sales import _today
from app.core.auth import CurrentUser, require_admin, require_role
from app.core.db import get_session
from app.models import ContentFile, ContentImage, ContentMonth, ContentPlan, ContentReport, ContentVideo, User
from app.models.base import Role
from app.services.audit import audit
from app.services.storyboard_doc import build

router = APIRouter(prefix="/api/content", tags=["content"])
require_content = require_role(Role.ADMIN, Role.MARKETING)

MAX_FILE = 8 * 1024 * 1024
FILE_TYPES = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".txt", ".png", ".jpg", ".jpeg"}
Kind = Literal["script", "storyboard", "thumbnail"]
IMAGE_TYPES = {".png", ".jpg", ".jpeg"}
MAX_IMAGE = 2 * 1024 * 1024  # the page shrinks pictures before sending them
MAX_IMAGES = 200
MIN_SCENES = 3  # a filled-in storyboard counts once it has this many scenes
VideoType = Literal["NORMAL", "AI_STANDARD", "AI_PREMIUM"]

VIDEO_KEYS = ("normal", "ai_standard", "ai_premium")
DEFAULT_PLAN = {
    "targets": {"normal": 12, "ai_standard": 6, "ai_premium": 2, "scripts": 20, "storyboards": 8, "ideas": 24,
                "reports": 4, "first_pass": 90, "on_time": 95},
    "per_video": 70,
    "full_bonus": 200,
}
WEIGHTS = {"normal": 20, "ai": 25, "first_pass": 15, "on_time": 5, "ideas": 10, "reports": 5, "scripts": 10,
           "storyboards": 10}


def _month(value: str | None) -> date:
    if not value:
        return _today().replace(day=1)
    year, month = value.split("-")
    return date(int(year), int(month), 1)


def _next(month: date) -> date:
    return (month + timedelta(days=32)).replace(day=1)


def _link(v: str | None) -> str | None:
    """Only web links: anything else (javascript:, file:) must never reach an href."""
    v = (v or "").strip()
    if not v:
        return None
    if urlsplit(v).scheme not in ("http", "https") or not urlsplit(v).netloc:
        raise ValueError("Paste a full link starting with https://")
    return v


def score(stats: dict, targets: dict) -> float:
    def part(key, actual, target):
        return min(1.0, actual / target) * WEIGHTS[key] if target else 0.0

    total = (part("normal", stats["normal"], targets["normal"])
             + part("ai", stats["ai_standard"] + stats["ai_premium"], targets["ai_standard"] + targets["ai_premium"])
             + part("first_pass", stats["first_pass"] or 0, targets["first_pass"])
             + part("on_time", stats["on_time"] or 0, targets["on_time"])
             + sum(part(k, stats[k], targets[k]) for k in ("ideas", "reports", "scripts", "storyboards")))
    return round(total, 1)


def pay_for(stats: dict, plan: dict) -> dict:
    """Per approved video, plus the bonus when all the videos targeted for the month are done."""
    done = sum(stats[k] for k in VIDEO_KEYS)
    needed = sum(plan["targets"][k] for k in VIDEO_KEYS)
    video_pay = done * plan["per_video"]
    bonus = plan["full_bonus"] if needed and done >= needed else 0
    return {"videos_done": done, "videos_target": needed, "video_pay": video_pay, "bonus": bonus,
            "total_pay": video_pay + bonus}


async def _creator(db: AsyncSession, user: CurrentUser, user_id: int | None) -> User:
    """The creator being looked at: yourself, or for the director any marketing user."""
    if user.role != Role.ADMIN:
        if user_id and user_id != user.id:
            raise HTTPException(403, "You can only see your own content")
        user_id = user.id
    creator = await db.get(User, user_id) if user_id else None
    if not creator or creator.role != Role.MARKETING:
        raise HTTPException(404, "Marketing user not found")
    return creator


async def _video(db: AsyncSession, user: CurrentUser, video_id: int) -> ContentVideo:
    v = await db.get(ContentVideo, video_id)
    if not v or (user.role != Role.ADMIN and v.owner_id != user.id):
        raise HTTPException(404, "Video not found")
    return v


def _editable(v: ContentVideo) -> None:
    if v.status == "APPROVED":
        raise HTTPException(409, "This video is approved and can't be changed")


async def _plan(db: AsyncSession, owner_id: int) -> dict:
    row = await db.scalar(select(ContentPlan).where(ContentPlan.owner_id == owner_id))
    return row.plan if row else DEFAULT_PLAN


async def _stats(db: AsyncSession, owner_id: int, month: date) -> dict:
    end = _next(month)

    def within(d: date | None) -> bool:
        return d is not None and month <= d < end

    videos = (await db.execute(select(ContentVideo).where(ContentVideo.owner_id == owner_id))).scalars().all()
    done = [v for v in videos if v.status == "APPROVED" and within(v.approved_on)]
    dated = [v for v in done if v.due_date]
    # A week belongs to the month its Monday falls in.
    reports = (await db.execute(select(ContentReport).where(
        ContentReport.owner_id == owner_id, ContentReport.week_start >= month,
        ContentReport.week_start < end))).scalars().all()
    return {
        "normal": sum(v.video_type == "NORMAL" for v in done),
        "ai_standard": sum(v.video_type == "AI_STANDARD" for v in done),
        "ai_premium": sum(v.video_type == "AI_PREMIUM" for v in done),
        "scripts": sum(within(v.script_ready_on) for v in videos),
        "storyboards": sum(within(v.storyboard_ready_on) for v in videos),
        "ideas": sum(r.ideas for r in reports),
        "reports": len(reports),
        "first_pass": round(sum(v.sent_back == 0 for v in done) / len(done) * 100) if done else None,
        "on_time": round(sum(v.submitted_on <= v.due_date for v in dated) / len(dated) * 100) if dated else None,
    }


async def _result(db: AsyncSession, owner_id: int, month: date) -> dict:
    plan = await _plan(db, owner_id)
    stats = await _stats(db, owner_id, month)
    return {"stats": stats, "targets": plan["targets"], "score": score(stats, plan["targets"]),
            "per_video": plan["per_video"], "full_bonus": plan["full_bonus"],
            **pay_for(stats, plan)}


def _video_out(v: ContentVideo, files: dict) -> dict:
    out = {c: getattr(v, c) for c in (
        "id", "title", "video_type", "status", "due_date", "footage_url", "note", "script_url", "storyboard_url",
        "video_url", "submitted_on", "approved_on", "sent_back", "feedback", "pack")}
    out["files"] = {kind: files.get((v.id, kind)) for kind in ("script", "storyboard", "thumbnail")}
    return out


@router.get("/creators")
async def creators(_: CurrentUser = Depends(require_admin), db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(select(User).where(User.role == Role.MARKETING)
                             .order_by(User.finance_username))).scalars().all()
    return [{"id": u.id, "username": u.finance_username} for u in rows]


@router.get("/month")
async def month_view(month: str | None = Query(None, pattern=r"^20\d\d-(0[1-9]|1[0-2])$"), user_id: int | None = None,
                     user: CurrentUser = Depends(require_content), db: AsyncSession = Depends(get_session)):
    creator = await _creator(db, user, user_id)
    start = _month(month)
    closed = await db.scalar(select(ContentMonth).where(
        ContentMonth.owner_id == creator.id, ContentMonth.month == start, ContentMonth.closed.is_(True)))
    result = closed.result if closed else await _result(db, creator.id, start)
    # Everything still open, plus what was approved in the month being viewed.
    videos = (await db.execute(select(ContentVideo).where(
        ContentVideo.owner_id == creator.id,
        (ContentVideo.status != "APPROVED")
        | ((ContentVideo.approved_on >= start) & (ContentVideo.approved_on < _next(start))))
        .order_by(ContentVideo.due_date.asc().nulls_last(), ContentVideo.id))).scalars().all()
    files = {(f.video_id, f.kind): f.filename for f in (await db.execute(
        select(ContentFile).where(ContentFile.video_id.in_([v.id for v in videos])))).scalars()}
    reports = (await db.execute(select(ContentReport).where(ContentReport.owner_id == creator.id)
                                .order_by(ContentReport.week_start.desc()).limit(8))).scalars().all()
    today = _today()
    return {"creator": {"id": creator.id, "username": creator.finance_username}, "month": start.isoformat()[:7],
            "closed": closed is not None, **result,
            "videos": [_video_out(v, files) for v in videos],
            "this_week": (today - timedelta(days=today.weekday())).isoformat(),
            "reports": [{"week_start": r.week_start, "ideas": r.ideas, "plan_url": r.plan_url, "notes": r.notes}
                        for r in reports]}


class VideoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    video_type: VideoType
    due_date: date | None = None
    footage_url: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=2000)
    owner_id: int | None = None

    _links = field_validator("footage_url")(_link)


@router.post("/videos")
async def add_video(body: VideoIn, request: Request, user: CurrentUser = Depends(require_content),
                    db: AsyncSession = Depends(get_session)):
    """The director uses this to send footage; the creator to log a video of their own."""
    creator = await _creator(db, user, body.owner_id)
    data = body.model_dump(exclude={"owner_id"})
    if user.role != Role.ADMIN:
        data["footage_url"] = data["note"] = None
    v = ContentVideo(owner_id=creator.id, **data)
    db.add(v)
    await db.flush()
    audit(db, user.id, "content_video_added", "content_video", v.id, {"title": v.title}, request)
    await db.commit()
    return {"id": v.id}


class Scene(BaseModel):
    visual: str = Field(default="", max_length=500)  # what is on screen
    voice: str = Field(default="", max_length=1000)  # voiceover or on-screen text
    seconds: int | None = Field(default=None, ge=0, le=3600)
    image_id: int | None = None


class Pack(BaseModel):
    """The standard template every video is filled in with."""
    hook: str = Field(default="", max_length=500)
    points: str = Field(default="", max_length=5000)
    cta: str = Field(default="", max_length=500)
    scenes: list[Scene] = Field(default_factory=list, max_length=60)
    caption: str = Field(default="", max_length=3000)


async def _keep_images(db: AsyncSession, video_id: int, pack: dict) -> None:
    """Scenes may only point at this video's own pictures. Ones left unused for a day are removed."""
    used = {s["image_id"] for s in pack.get("scenes", []) if s.get("image_id")}
    own = set((await db.execute(select(ContentImage.id).where(ContentImage.video_id == video_id))).scalars())
    if used - own:
        raise HTTPException(422, "One of the pictures is missing. Add it again.")
    await db.execute(delete(ContentImage).where(
        ContentImage.video_id == video_id, ContentImage.id.not_in(used),
        ContentImage.created_at < datetime.now(timezone.utc) - timedelta(days=1)))


def _filled(pack: dict, kind: str) -> bool:
    if kind == "script":
        return all(pack.get(k, "").strip() for k in ("hook", "points", "cta"))
    return sum(bool(s.get("visual", "").strip()) for s in pack.get("scenes", [])) >= MIN_SCENES


class VideoPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    video_type: VideoType | None = None
    due_date: date | None = None
    footage_url: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=2000)
    script_url: str | None = Field(default=None, max_length=1000)
    storyboard_url: str | None = Field(default=None, max_length=1000)
    video_url: str | None = Field(default=None, max_length=1000)
    pack: Pack | None = None

    _links = field_validator("footage_url", "script_url", "storyboard_url", "video_url")(_link)


@router.patch("/videos/{video_id}")
async def edit_video(video_id: int, body: VideoPatch, user: CurrentUser = Depends(require_content),
                     db: AsyncSession = Depends(get_session)):
    v = await _video(db, user, video_id)
    _editable(v)
    data = body.model_dump(exclude_unset=True)
    if user.role != Role.ADMIN:
        # The brief and the deadline are the director's once the video is created.
        for key in ("footage_url", "note", "due_date"):
            data.pop(key, None)
    if data.get("pack"):
        await _keep_images(db, v.id, data["pack"])
    for key, value in data.items():
        if value is None and key in ("title", "video_type"):
            continue
        setattr(v, key, value)
    for kind in ("script", "storyboard"):
        added = data.get(f"{kind}_url") or (data.get("pack") and _filled(data["pack"], kind))
        if added and not getattr(v, f"{kind}_ready_on"):
            setattr(v, f"{kind}_ready_on", _today())
    if v.status == "PLANNED" and user.role == Role.MARKETING:
        v.status = "IN_PROGRESS"
    await db.commit()
    return {"ok": True}


@router.post("/videos/{video_id}/files/{kind}")
async def upload(video_id: int, kind: Kind, file: UploadFile = File(...),
                 user: CurrentUser = Depends(require_content), db: AsyncSession = Depends(get_session)):
    v = await _video(db, user, video_id)
    _editable(v)
    name = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if PurePosixPath(name).suffix.lower() not in FILE_TYPES:
        raise HTTPException(422, "Upload a PDF, Word, PowerPoint, text or image file")
    if kind == "thumbnail" and PurePosixPath(name).suffix.lower() not in IMAGE_TYPES:
        raise HTTPException(422, "The thumbnail must be a PNG or JPG image")
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "That file is over 8 MB. Put it in Google Drive and paste the link instead.")
    row = await db.scalar(select(ContentFile).where(ContentFile.video_id == v.id, ContentFile.kind == kind))
    if row is None:
        row = ContentFile(video_id=v.id, kind=kind)
        db.add(row)
    row.filename, row.size, row.data = name[-200:], len(data), data
    if kind != "thumbnail" and not getattr(v, f"{kind}_ready_on"):
        setattr(v, f"{kind}_ready_on", _today())
    if v.status == "PLANNED" and user.role == Role.MARKETING:
        v.status = "IN_PROGRESS"
    await db.commit()
    return {"filename": row.filename}


@router.get("/videos/{video_id}/files/{kind}")
async def download(video_id: int, kind: Kind, user: CurrentUser = Depends(require_content),
                   db: AsyncSession = Depends(get_session)):
    v = await _video(db, user, video_id)
    row = (await db.execute(select(ContentFile.filename, ContentFile.data).where(
        ContentFile.video_id == v.id, ContentFile.kind == kind))).first()
    if not row:
        raise HTTPException(404, "No file uploaded")
    # Always a download, never rendered in our own origin.
    return Response(row.data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename)}"})


@router.post("/videos/{video_id}/images")
async def add_image(video_id: int, file: UploadFile = File(...), user: CurrentUser = Depends(require_content),
                    db: AsyncSession = Depends(get_session)):
    """One storyboard picture. It shows on a scene once the page saves its id there."""
    v = await _video(db, user, video_id)
    _editable(v)
    data = await file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "That picture is too large")
    try:
        if not data.startswith(b"\xff\xd8\xff"):
            raise ValueError
        DocxImage.from_file(BytesIO(data))  # must also open in the exported Word file
    except Exception:
        raise HTTPException(422, "That picture can't be used. Try a PNG or JPG.")
    if (await db.scalar(select(func.count()).where(ContentImage.video_id == v.id))) >= MAX_IMAGES:
        raise HTTPException(409, "This video has too many pictures")
    row = ContentImage(video_id=v.id, data=data)
    db.add(row)
    await db.commit()
    return {"id": row.id}


@router.get("/videos/{video_id}/images/{image_id}")
async def get_image(video_id: int, image_id: int, user: CurrentUser = Depends(require_content),
                    db: AsyncSession = Depends(get_session)):
    v = await _video(db, user, video_id)
    data = await db.scalar(select(ContentImage.data).where(ContentImage.video_id == v.id, ContentImage.id == image_id))
    if data is None:
        raise HTTPException(404, "Picture not found")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/videos/{video_id}/export")
async def export(video_id: int, user: CurrentUser = Depends(require_content), db: AsyncSession = Depends(get_session)):
    """The script and storyboard in the standard Word template."""
    v = await _video(db, user, video_id)
    creator = await db.get(User, v.owner_id)
    ids = [s["image_id"] for s in (v.pack or {}).get("scenes", []) if s.get("image_id")]
    images = {i: d for i, d in (await db.execute(select(ContentImage.id, ContentImage.data).where(
        ContentImage.video_id == v.id, ContentImage.id.in_(ids)))).all()}
    name = re.sub(r"[^\w.-]+", " ", v.title).strip(" .") or "video"
    return Response(build(v, creator.finance_username, images),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name + ' storyboard.docx')}"})


@router.post("/videos/{video_id}/submit")
async def submit(video_id: int, user: CurrentUser = Depends(require_content), db: AsyncSession = Depends(get_session)):
    v = await _video(db, user, video_id)
    _editable(v)
    if not v.video_url:
        raise HTTPException(422, "Add the link to the finished video first")
    v.status = "SUBMITTED"
    v.submitted_on = v.submitted_on or _today()
    await db.commit()
    return {"ok": True}


class ReviewIn(BaseModel):
    approve: bool
    comment: str | None = Field(default=None, max_length=2000)


@router.post("/videos/{video_id}/review")
async def review(video_id: int, body: ReviewIn, request: Request, admin: CurrentUser = Depends(require_admin),
                 db: AsyncSession = Depends(get_session)):
    v = await _video(db, admin, video_id)
    if v.status != "SUBMITTED":
        raise HTTPException(409, "Only a video waiting for approval can be reviewed")
    comment = (body.comment or "").strip() or None
    if body.approve:
        v.status, v.approved_on = "APPROVED", _today()
    else:
        if not comment:
            raise HTTPException(422, "Say what needs fixing")
        v.status, v.sent_back = "REVISIONS", v.sent_back + 1
    v.feedback = comment
    audit(db, admin.id, "content_video_reviewed", "content_video", v.id, {"approved": body.approve}, request)
    await db.commit()
    return {"ok": True}


@router.delete("/videos/{video_id}")
async def delete_video(video_id: int, request: Request, admin: CurrentUser = Depends(require_admin),
                       db: AsyncSession = Depends(get_session)):
    v = await _video(db, admin, video_id)
    audit(db, admin.id, "content_video_deleted", "content_video", v.id, {"title": v.title}, request)
    await db.delete(v)
    await db.commit()
    return {"ok": True}


class ReportIn(BaseModel):
    ideas: int = Field(ge=0, le=1000)
    plan_url: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=5000)

    _links = field_validator("plan_url")(_link)


@router.put("/report")
async def weekly_report(body: ReportIn, user: CurrentUser = Depends(require_content),
                        db: AsyncSession = Depends(get_session)):
    """This week's report from the creator; sending it again replaces it."""
    creator = await _creator(db, user, None if user.role == Role.MARKETING else user.id)
    today = _today()
    week = today - timedelta(days=today.weekday())
    row = await db.scalar(select(ContentReport).where(ContentReport.owner_id == creator.id,
                                                      ContentReport.week_start == week))
    if row is None:
        row = ContentReport(owner_id=creator.id, week_start=week)
        db.add(row)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    await db.commit()
    return {"ok": True}


class Targets(BaseModel):
    normal: int = Field(ge=0, le=1000)
    ai_standard: int = Field(ge=0, le=1000)
    ai_premium: int = Field(ge=0, le=1000)
    scripts: int = Field(ge=0, le=1000)
    storyboards: int = Field(ge=0, le=1000)
    ideas: int = Field(ge=0, le=1000)
    reports: int = Field(ge=0, le=10)
    first_pass: int = Field(ge=0, le=100)
    on_time: int = Field(ge=0, le=100)


class PlanIn(BaseModel):
    targets: Targets
    per_video: float = Field(ge=0, le=100_000)
    full_bonus: float = Field(ge=0, le=1_000_000)


@router.put("/plan/{user_id}")
async def set_plan(user_id: int, body: PlanIn, request: Request, admin: CurrentUser = Depends(require_admin),
                   db: AsyncSession = Depends(get_session)):
    creator = await _creator(db, admin, user_id)
    row = await db.scalar(select(ContentPlan).where(ContentPlan.owner_id == creator.id))
    if row is None:
        row = ContentPlan(owner_id=creator.id)
        db.add(row)
    row.plan = body.model_dump()
    audit(db, admin.id, "content_plan_set", "user", creator.id, {}, request)
    await db.commit()
    return {"ok": True}


class CloseIn(BaseModel):
    closed: bool


@router.put("/months/{user_id}/{month}")
async def close_month(user_id: int, month: str, body: CloseIn, request: Request,
                      admin: CurrentUser = Depends(require_admin), db: AsyncSession = Depends(get_session)):
    creator = await _creator(db, admin, user_id)
    try:
        start = _month(month)
    except ValueError:
        raise HTTPException(422, "Month must look like 2027-01")
    row = await db.scalar(select(ContentMonth).where(ContentMonth.owner_id == creator.id, ContentMonth.month == start))
    if body.closed:
        if start > _today():
            raise HTTPException(422, "That month hasn't started yet")
        result = await _result(db, creator.id, start)
        if row is None:
            row = ContentMonth(owner_id=creator.id, month=start)
            db.add(row)
        row.closed, row.result = True, result
    elif row:
        row.closed = False
    audit(db, admin.id, "content_month_closed" if body.closed else "content_month_reopened", "user", creator.id,
          {"month": month}, request)
    await db.commit()
    return {"ok": True}
