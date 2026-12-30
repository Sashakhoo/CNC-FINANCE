"""Clock in and out for marketing: the server's time, a photo, and where the person was.

Lives under /api/content/ because that is the only area marketing accounts may reach."""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.content import _creator, _month, _next, require_content
from app.api.sales import _start
from app.core.auth import CurrentUser, require_role
from app.core.db import get_session
from app.core.security import rate_limit
from app.models import ClockEvent, User
from app.models.base import Role
from app.services.audit import audit

router = APIRouter(prefix="/api/content/clock", tags=["clock"])

MAX_PHOTO = 1024 * 1024
MAX_SHIFT = timedelta(hours=16)  # a clock-in older than this was never clocked out


async def _open(db: AsyncSession, owner_id: int, now: datetime) -> ClockEvent | None:
    """The clock-in still running, if any."""
    last = await db.scalar(select(ClockEvent).where(ClockEvent.owner_id == owner_id)
                           .order_by(ClockEvent.at.desc(), ClockEvent.id.desc()).limit(1))
    return last if last and last.kind == "IN" and now - last.at < MAX_SHIFT else None


def _event(e: ClockEvent | None) -> dict | None:
    return e and {"id": e.id, "at": e.at, "latitude": e.latitude, "longitude": e.longitude, "accuracy_m": e.accuracy_m}


def _sessions(events: list[ClockEvent]) -> list[dict]:
    """Pairs each clock-in with the clock-out after it. One without a pair keeps `out` empty."""
    out: list[dict] = []
    for e in events:
        if e.kind == "IN":
            out.append({"in": e, "out": None})
        elif out and out[-1]["out"] is None:
            out[-1]["out"] = e
    return out


@router.get("")
async def clock_view(month: str | None = Query(None, pattern=r"^20\d\d-(0[1-9]|1[0-2])$"), user_id: int | None = None,
                     user: CurrentUser = Depends(require_content), db: AsyncSession = Depends(get_session)):
    creator = await _creator(db, user, user_id)
    now = datetime.now(timezone.utc)
    first = _month(month)
    start, end = _start(first), _start(_next(first))
    # Read a little past the month so a shift over midnight on the last day keeps its clock-out.
    events = (await db.execute(select(ClockEvent).where(
        ClockEvent.owner_id == creator.id, ClockEvent.at >= start, ClockEvent.at < end + MAX_SHIFT)
        .order_by(ClockEvent.at, ClockEvent.id))).scalars().all()
    sessions = [s for s in _sessions(list(events)) if s["in"].at < end]
    running = await _open(db, creator.id, now)
    minutes = [int((s["out"].at - s["in"].at).total_seconds() // 60) if s["out"] else None for s in sessions]
    return {"month": first.isoformat()[:7], "running": _event(running), "total_minutes": sum(m or 0 for m in minutes),
            "sessions": [{"in": _event(s["in"]), "out": _event(s["out"]), "minutes": m}
                         for s, m in zip(sessions, minutes)][::-1]}


@router.post("", dependencies=[Depends(rate_limit("clock", 20))])
async def clock(request: Request, kind: Literal["IN", "OUT"] = Form(...), photo: UploadFile = File(...),
                latitude: float | None = Form(None, ge=-90, le=90, allow_inf_nan=False),
                longitude: float | None = Form(None, ge=-180, le=180, allow_inf_nan=False),
                accuracy_m: float | None = Form(None, ge=0, le=10_000_000, allow_inf_nan=False),
                user: CurrentUser = Depends(require_role(Role.MARKETING)), db: AsyncSession = Depends(get_session)):
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "That photo is too large")
    if not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(422, "Take a photo first")
    if latitude is None or longitude is None:
        latitude = longitude = accuracy_m = None
    # One at a time per person, so a double tap can't record two clock-ins.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    now = datetime.now(timezone.utc)
    running = await _open(db, user.id, now)
    if kind == "IN" and running:
        raise HTTPException(409, "You are already clocked in")
    if kind == "OUT" and not running:
        raise HTTPException(409, "You are not clocked in")
    e = ClockEvent(owner_id=user.id, kind=kind, at=now, latitude=latitude, longitude=longitude,
                   accuracy_m=None if accuracy_m is None else round(accuracy_m), photo=data)
    db.add(e)
    await db.flush()
    audit(db, user.id, "clock_in" if kind == "IN" else "clock_out", "clock_event", e.id,
          {"location": latitude is not None}, request)
    await db.commit()
    return {"id": e.id, "at": now}


@router.get("/{event_id}/photo")
async def clock_photo(event_id: int, user: CurrentUser = Depends(require_content),
                      db: AsyncSession = Depends(get_session)):
    row = (await db.execute(select(ClockEvent.owner_id, ClockEvent.photo).where(ClockEvent.id == event_id))).first()
    if not row or (user.role != Role.ADMIN and row.owner_id != user.id):
        raise HTTPException(404, "Photo not found")
    return Response(row.photo, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
