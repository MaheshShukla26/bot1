"""Shared helper: record a message in the DB after sending via a channel."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import channels, models
from ..models import INBOUND, OUTBOUND, utcnow
from . import categorize


def record_outbound(db: Session, student: models.Student, channel_name: str,
                    body: str, kind: str = "") -> models.Message:
    ch = getattr(channels, channel_name)
    to = student.email if channel_name == models.EMAIL else student.phone
    result = ch.send(to, body)

    msg = models.Message(
        student_id=student.id, channel=channel_name, direction=OUTBOUND,
        body=body, kind=kind, simulated=1 if result.simulated else 0,
    )
    db.add(msg)
    now = utcnow()
    student.last_outbound_at = now
    student.last_activity_at = now
    categorize.recompute(student)
    db.commit()
    db.refresh(msg)
    return msg


def record_inbound(db: Session, student: models.Student, channel_name: str,
                   body: str, kind: str = "reply") -> models.Message:
    msg = models.Message(
        student_id=student.id, channel=channel_name, direction=INBOUND,
        body=body, kind=kind, simulated=1,
    )
    db.add(msg)
    now = utcnow()
    student.last_inbound_at = now
    student.last_activity_at = now
    # A fresh reply clears any pending nudge state.
    student.nudged_at = None
    categorize.recompute(student)
    db.commit()
    db.refresh(msg)
    return msg
