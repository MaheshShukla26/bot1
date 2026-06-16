"""Database models for the Boti outreach system."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Lead categories
NEW = "new"
HOT = "hot"
WARM = "warm"
COLD = "cold"

# Channels
WHATSAPP = "whatsapp"
SMS = "sms"
EMAIL = "email"

# Directions
OUTBOUND = "outbound"
INBOUND = "inbound"


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    interests: Mapped[str] = mapped_column(String(400), default="")
    goals: Mapped[str] = mapped_column(String(400), default="")

    # Lead lifecycle
    category: Mapped[str] = mapped_column(String(16), default=NEW)
    engagement_score: Mapped[int] = mapped_column(Integer, default=0)

    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_outbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    nudged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", order_by="Message.created_at"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "phone": self.phone,
            "email": self.email,
            "interests": self.interests,
            "goals": self.goals,
            "category": self.category,
            "engagement_score": self.engagement_score,
            "last_activity_at": _iso(self.last_activity_at),
            "last_inbound_at": _iso(self.last_inbound_at),
            "last_outbound_at": _iso(self.last_outbound_at),
            "nudged_at": _iso(self.nudged_at),
            "created_at": _iso(self.created_at),
            "message_count": len(self.messages),
        }


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16))
    direction: Mapped[str] = mapped_column(String(12))
    body: Mapped[str] = mapped_column(Text)
    # Free-form label e.g. "intro", "reply", "nudge", "email:roadmap"
    kind: Mapped[str] = mapped_column(String(40), default="")
    simulated: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    student: Mapped["Student"] = relationship(back_populates="messages")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "student_id": self.student_id,
            "channel": self.channel,
            "direction": self.direction,
            "body": self.body,
            "kind": self.kind,
            "simulated": bool(self.simulated),
            "created_at": _iso(self.created_at),
        }


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()
