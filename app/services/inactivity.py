"""Inactivity Monitor.

Two sweeps:
  * no-reply nudge   -- we reached out, the student never replied, and enough
                        time has passed -> send an SMS nudge.
  * re-engagement    -- the student engaged before but has gone quiet -> send an
                        SMS re-engagement message.

Each student is nudged at most once per silence window (tracked by nudged_at,
which is cleared whenever a fresh inbound reply arrives).
"""
from __future__ import annotations

from datetime import timezone

from sqlalchemy.orm import Session

from .. import models
from ..config import settings
from ..models import utcnow
from . import messaging


def _hours_since(dt) -> float | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (utcnow() - dt).total_seconds() / 3600.0


def sweep(db: Session) -> dict:
    """Run the inactivity monitor across all students. Returns a summary."""
    students = db.query(models.Student).all()
    nudged: list[dict] = []
    reengaged: list[dict] = []

    for s in students:
        if s.last_outbound_at is None:
            continue  # we never reached out, nothing to chase
        if s.nudged_at is not None:
            continue  # already nudged this silence window

        idle_since_us = _hours_since(s.last_outbound_at)
        replied = s.last_inbound_at is not None

        if not replied and idle_since_us is not None and idle_since_us >= settings.nudge_after_hours:
            body = _nudge_text(s)
            messaging.record_outbound(db, s, models.SMS, body, kind="nudge")
            s.nudged_at = utcnow()
            db.commit()
            nudged.append(s.to_dict())
            continue

        if replied:
            idle = _hours_since(s.last_inbound_at)
            if idle is not None and idle >= settings.reengage_after_hours:
                body = _reengage_text(s)
                messaging.record_outbound(db, s, models.SMS, body, kind="reengage")
                s.nudged_at = utcnow()
                db.commit()
                reengaged.append(s.to_dict())

    return {
        "nudged": nudged,
        "reengaged": reengaged,
        "nudged_count": len(nudged),
        "reengaged_count": len(reengaged),
    }


def _nudge_text(s: models.Student) -> str:
    name = (s.name or "there").split()[0]
    return (
        f"Hi {name}, it's {settings.institute_name}. We messaged you on WhatsApp "
        f"about your goals but didn't hear back — still interested? Reply YES and "
        f"we'll help you get started. \U0001f680"
    )


def _reengage_text(s: models.Student) -> str:
    name = (s.name or "there").split()[0]
    return (
        f"Hi {name}! Just checking in from {settings.institute_name}. "
        f"Our next batch is filling up — want me to hold a seat or send more details?"
    )
