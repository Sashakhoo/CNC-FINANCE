"""Sales team: lead assignment, monthly targets, a rep's "My Day" and the manager's team view."""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.analytics import ACTIVE_STAGES, live_companies, live_contacts
from app.api.common import iso, num, paging
from app.core.auth import CurrentUser, require_admin, require_editor
from app.core.db import get_session
from app.models import Activity, Company, Contact, FinanceInvoice, SalesTarget, User
from app.models.base import PipelineStatus, Role
from app.services.audit import audit
from app.services.crm import log_activity

router = APIRouter(prefix="/api/sales", tags=["sales"])

# Days, weeks and months start at Malaysian midnight, not UTC.
TZ = timezone(timedelta(hours=8))
STUCK_DAYS = 14
CLOSED = [PipelineStatus.WON, PipelineStatus.LOST, PipelineStatus.REJECTED, PipelineStatus.DO_NOT_CONTACT]
SELLERS = [Role.ADMIN, Role.SALES]
# Share of the sale amount paid to the lead's owner, by type of deal.
COMMISSION_RATES = {"TRAINING": 0.10, "CONSULTANCY": 0.20, "DEVELOPMENT": 0.20}


def _today() -> date:
    return datetime.now(TZ).date()


def _local(d: datetime) -> date:
    return d.astimezone(TZ).date()


def _start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=TZ)


def _periods(today: date) -> tuple[date, date, date]:
    """(first day of this week, first day of this month, first day of next month)."""
    month = today.replace(day=1)
    return today - timedelta(days=today.weekday()), month, (month + timedelta(days=32)).replace(day=1)


async def _target(db: AsyncSession, user_id: int, month: date) -> SalesTarget | None:
    """This month's target, or the most recent earlier one (targets carry forward)."""
    return (await db.execute(select(SalesTarget).where(SalesTarget.user_id == user_id, SalesTarget.month <= month)
                             .order_by(SalesTarget.month.desc()).limit(1))).scalar_one_or_none()


def _owned():
    """Live contacts with their company."""
    return (select(Contact, Company).join(Company, Company.id == Contact.company_id)
            .where(live_contacts(), live_companies()))


async def _won_by_owner(db: AsyncSession, month: date, next_month: date) -> dict[int | None, list[dict]]:
    """Deals won this month per lead owner. A company counts once, for whoever owns its first won contact."""
    rows = (await db.execute(
        _owned().where(Contact.status == PipelineStatus.WON, Contact.status_changed_at >= _start(month),
                       Contact.status_changed_at < _start(next_month))
        .order_by(Contact.status_changed_at, Contact.id))).all()
    invoiced = dict((await db.execute(select(FinanceInvoice.company_id, FinanceInvoice.amount))).all())
    seen, out = set(), {}
    for c, co in rows:
        if co.id in seen:
            continue
        seen.add(co.id)
        amount = float(invoiced.get(co.id) or co.deal_value or 0)
        out.setdefault(c.owner_id, []).append(
            {"company": co.legal_name, "deal_type": co.deal_type, "amount": amount,
             "commission": round(amount * COMMISSION_RATES[co.deal_type], 2)})
    return out


def _total(deals: list[dict], key: str) -> float:
    return round(sum(d[key] for d in deals), 2)


async def _actuals(db: AsyncSession, user_id: int, today: date, won: dict) -> dict:
    week, month, next_month = _periods(today)

    async def count(types, since):
        return await db.scalar(select(func.count()).select_from(Activity).where(
            Activity.user_id == user_id, Activity.activity_type.in_(types), Activity.created_at >= _start(since)))

    # Proposals are credited to the lead's owner, whoever moved the stage.
    moved = (await db.execute(
        select(Activity.contact_id, Activity.meta).join(Contact, Contact.id == Activity.contact_id)
        .where(Contact.owner_id == user_id, live_contacts(), Activity.activity_type == "status",
               Activity.created_at >= _start(month)))).all()
    return {"calls": await count(("call", "email"), week), "meetings": await count(("meeting",), month),
            "proposals": len({cid for cid, meta in moved if (meta or {}).get("to") == "PROPOSAL"}),
            "sales": _total(won.get(user_id, []), "amount"),
            "commission": _total(won.get(user_id, []), "commission")}


def _target_out(t: SalesTarget | None) -> dict:
    if t is None:
        return {"calls": 0, "meetings": 0, "proposals": 0, "sales": 0.0}
    return {"calls": t.calls, "meetings": t.meetings, "proposals": t.proposals, "sales": float(t.sales)}


async def _open_leads(db: AsyncSession) -> list[tuple[Contact, Company, date]]:
    """Open, assigned leads with the date each was last touched."""
    last = dict((await db.execute(select(Activity.contact_id, func.max(Activity.created_at))
                                  .where(Activity.contact_id.is_not(None)).group_by(Activity.contact_id))).all())
    rows = (await db.execute(_owned().where(Contact.owner_id.is_not(None), Contact.status.not_in(CLOSED)))).all()
    return [(c, co, _local(max(d for d in (c.status_changed_at, c.last_contacted_at, last.get(c.id)) if d)))
            for c, co in rows]


def _bucket(c: Contact, touched: date, today: date) -> str | None:
    if c.follow_up_at:
        due = _local(c.follow_up_at)
        if due < today:
            return "overdue"
        if due == today:
            return "today"
        if due <= today + timedelta(days=7):
            return "week"
        return None
    if c.status in ACTIVE_STAGES and (today - touched).days >= STUCK_DAYS:
        return "stuck"
    return None


def _lead_out(c: Contact, co: Company, touched: date, today: date) -> dict:
    return {"id": c.id, "full_name": c.full_name, "company": co.legal_name, "phone": c.phone or co.phone,
            "status": c.status.value, "deal_value": num(co.deal_value), "follow_up_at": iso(c.follow_up_at),
            "days_overdue": max((today - _local(c.follow_up_at)).days, 0) if c.follow_up_at else 0,
            "idle_days": (today - touched).days}


@router.get("/my-day")
async def my_day(user_id: int | None = None, user: CurrentUser = Depends(require_editor),
                 db: AsyncSession = Depends(get_session)):
    if user_id and user_id != user.id and user.role != Role.ADMIN:
        raise HTTPException(403, "Only an admin can open someone else's day")
    rep = await db.get(User, user_id or user.id)
    if not rep:
        raise HTTPException(404, "User not found")
    today = _today()
    _, month, next_month = _periods(today)
    buckets: dict[str, list] = {"overdue": [], "today": [], "week": [], "stuck": []}
    mine = 0
    for c, co, touched in await _open_leads(db):
        if c.owner_id != rep.id:
            continue
        mine += 1
        if b := _bucket(c, touched, today):
            buckets[b].append(_lead_out(c, co, touched, today))
    for key in ("overdue", "today", "week"):
        buckets[key].sort(key=lambda x: x["follow_up_at"])
    buckets["stuck"].sort(key=lambda x: -x["idle_days"])
    won = await _won_by_owner(db, month, next_month)
    return {"user": {"id": rep.id, "username": rep.finance_username}, "month": month.isoformat(),
            "days_left": (next_month - today).days, "target": _target_out(await _target(db, rep.id, month)),
            "actual": await _actuals(db, rep.id, today, won), "open_leads": mine,
            "rates": COMMISSION_RATES, "deals": won.get(rep.id, []), **buckets}


@router.get("/team")
async def team(_: CurrentUser = Depends(require_admin), db: AsyncSession = Depends(get_session)):
    today = _today()
    _, month, next_month = _periods(today)
    users = (await db.execute(select(User).where(User.role.in_(SELLERS)).order_by(User.finance_username))).scalars().all()
    leads = await _open_leads(db)
    won = await _won_by_owner(db, month, next_month)
    reps = []
    for u in users:
        mine = [(c, co, t) for c, co, t in leads if c.owner_id == u.id]
        overdue = sum(_bucket(c, t, today) == "overdue" for c, _, t in mine)
        scheduled = sum(c.follow_up_at is not None for c, _, _ in mine)
        reps.append({"id": u.id, "username": u.finance_username, "role": u.role.value,
                     "target": _target_out(await _target(db, u.id, month)),
                     "actual": await _actuals(db, u.id, today, won), "open_leads": len(mine), "overdue": overdue,
                     "on_schedule": round((scheduled - overdue) / scheduled * 100) if scheduled else None})
    pipeline = {co.id: float(co.deal_value or 0) for c, co, _ in leads if c.status in ACTIVE_STAGES}
    unassigned = await db.scalar(select(func.count()).select_from(
        _owned().where(Contact.owner_id.is_(None), Contact.status.not_in(CLOSED)).subquery()))
    return {"month": month.isoformat(), "days_left": (next_month - today).days, "reps": reps,
            "totals": {"sales": sum(_total(deals, "amount") for deals in won.values()), "sales_target": sum(r["target"]["sales"] for r in reps),
                       "pipeline_value": sum(pipeline.values()), "overdue": sum(r["overdue"] for r in reps),
                       "unassigned": unassigned}}


class TargetIn(BaseModel):
    calls: int = Field(ge=0, le=10_000)
    meetings: int = Field(ge=0, le=10_000)
    proposals: int = Field(ge=0, le=10_000)
    sales: float = Field(ge=0, le=1_000_000_000)


@router.put("/targets/{user_id}")
async def set_target(user_id: int, body: TargetIn, request: Request, admin: CurrentUser = Depends(require_admin),
                     db: AsyncSession = Depends(get_session)):
    """Sets this month's target; it carries forward until changed."""
    rep = await db.get(User, user_id)
    if not rep or rep.role not in SELLERS:
        raise HTTPException(404, "Sales user not found")
    month = _today().replace(day=1)
    t = (await db.execute(select(SalesTarget).where(SalesTarget.user_id == user_id,
                                                    SalesTarget.month == month))).scalar_one_or_none()
    if t is None:
        t = SalesTarget(user_id=user_id, month=month)
        db.add(t)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    audit(db, admin.id, "sales_target_set", "user", user_id, {"month": month.isoformat(), **body.model_dump()}, request)
    await db.commit()
    return body


@router.get("/leads")
async def assignable_leads(owner: str = Query("none", pattern=r"^(none|all|\d{1,12})$"),
                           q: str | None = Query(None, max_length=200), pg: tuple[int, int] = Depends(paging),
                           _: CurrentUser = Depends(require_admin), db: AsyncSession = Depends(get_session)):
    page, size = pg
    query = _owned().add_columns(User.finance_username).outerjoin(User, User.id == Contact.owner_id).where(
        Contact.status.not_in(CLOSED))
    if owner == "none":
        query = query.where(Contact.owner_id.is_(None))
    elif owner != "all":
        query = query.where(Contact.owner_id == int(owner))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(Contact.full_name.ilike(like) | Company.legal_name.ilike(like))
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await db.execute(query.order_by(Company.legal_name, Contact.id).offset((page - 1) * size).limit(size))).all()
    return {"items": [{"id": c.id, "full_name": c.full_name, "company": co.legal_name, "status": c.status.value,
                       "owner": name} for c, co, name in rows], "total": total, "page": page, "page_size": size}


class AssignIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    owner_id: int | None


@router.post("/assign")
async def assign(body: AssignIn, request: Request, admin: CurrentUser = Depends(require_admin),
                 db: AsyncSession = Depends(get_session)):
    rep = None
    if body.owner_id is not None:
        rep = await db.get(User, body.owner_id)
        if not rep or rep.role not in SELLERS:
            raise HTTPException(422, "Leads can only be assigned to an admin or sales user")
    rows = (await db.execute(select(Contact).where(Contact.id.in_(body.ids), live_contacts()))).scalars().all()
    changed = 0
    for c in rows:
        if c.owner_id == body.owner_id:
            continue
        old, c.owner_id = c.owner_id, body.owner_id
        changed += 1
        log_activity(db, "activity", f"Assigned to {rep.finance_username}" if rep else "Unassigned",
                     contact_id=c.id, company_id=c.company_id, user_id=admin.id)
        audit(db, admin.id, "lead_assigned", "contact", c.id, {"from": old, "to": body.owner_id}, request)
    await db.commit()
    return {"changed": changed}
