"""Marketing content production: videos, their script and storyboard files, weekly reports and the monthly plan."""
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin
from app.models.system import JSONVariant


class ContentVideo(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_videos"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    video_type: Mapped[str] = mapped_column(String(20))  # NORMAL, AI_STANDARD, AI_PREMIUM
    status: Mapped[str] = mapped_column(String(20), default="PLANNED", server_default="PLANNED")
    due_date: Mapped[date | None] = mapped_column(Date)
    footage_url: Mapped[str | None] = mapped_column(String(1000))  # the founder's recording, to be edited
    note: Mapped[str | None] = mapped_column(Text)  # instructions from the founder
    script_url: Mapped[str | None] = mapped_column(String(1000))
    script_ready_on: Mapped[date | None] = mapped_column(Date)
    storyboard_url: Mapped[str | None] = mapped_column(String(1000))
    storyboard_ready_on: Mapped[date | None] = mapped_column(Date)
    video_url: Mapped[str | None] = mapped_column(String(1000))
    submitted_on: Mapped[date | None] = mapped_column(Date)  # first submission: what "on time" is judged on
    approved_on: Mapped[date | None] = mapped_column(Date)
    sent_back: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    feedback: Mapped[str | None] = mapped_column(Text)
    pack: Mapped[dict | None] = mapped_column(JSONVariant)  # the filled-in script, storyboard and caption


class ContentFile(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_files"

    video_id: Mapped[int] = mapped_column(ForeignKey("content_videos.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))  # script, storyboard, thumbnail
    filename: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))

    __table_args__ = (UniqueConstraint("video_id", "kind", name="uq_content_files_video_id"),)


class ContentImage(IdMixin, TimestampMixin, Base):
    """A picture on a storyboard scene. The scene in ContentVideo.pack points here with `image_id`."""
    __tablename__ = "content_images"

    video_id: Mapped[int] = mapped_column(ForeignKey("content_videos.id", ondelete="CASCADE"), index=True)
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))


class ContentReport(IdMixin, TimestampMixin, Base):
    """One weekly report: the ideas planned that week are counted from here."""
    __tablename__ = "content_reports"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    week_start: Mapped[date] = mapped_column(Date)
    ideas: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    plan_url: Mapped[str | None] = mapped_column(String(1000))
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("owner_id", "week_start", name="uq_content_reports_owner_id"),)


class ContentPlan(IdMixin, TimestampMixin, Base):
    """Targets and video pay for one creator. Its own table so pay never shows in CRM settings."""
    __tablename__ = "content_plans"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    plan: Mapped[dict] = mapped_column(JSONVariant)


class ContentMonth(IdMixin, TimestampMixin, Base):
    """A closed month keeps the figures it was closed with."""
    __tablename__ = "content_months"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    month: Mapped[date] = mapped_column(Date)
    closed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    result: Mapped[dict] = mapped_column(JSONVariant)

    __table_args__ = (UniqueConstraint("owner_id", "month", name="uq_content_months_owner_id"),)
