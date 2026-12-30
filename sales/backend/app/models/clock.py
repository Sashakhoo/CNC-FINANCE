"""Marketing attendance: each clock-in or clock-out is one row that is never edited."""
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class ClockEvent(IdMixin, TimestampMixin, Base):
    __tablename__ = "clock_events"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(3))  # IN, OUT
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # the server's time, never the phone's
    latitude: Mapped[float | None] = mapped_column(Float)  # empty when the person or phone gave no location
    longitude: Mapped[float | None] = mapped_column(Float)
    accuracy_m: Mapped[int | None] = mapped_column(Integer)
    photo: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))

    __table_args__ = (Index("ix_clock_events_owner_id_at", "owner_id", "at"),)
