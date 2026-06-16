"""Auto-categorize students into Hot / Warm / Cold leads.

Scoring is intentionally simple and explainable:
  - each inbound reply is strong engagement (+10)
  - recent activity boosts the score, stale activity decays it
  - having shared goals signals intent (+10)

Thresholds then map score + recency onto a category.
"""
from __future__ import annotations

from datetime import timezone

from .. import models
from ..models import COLD, HOT, NEW, WARM, utcnow


def _hours_since(dt) -> float | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (utcnow() - dt).total_seconds() / 3600.0


def recompute(student: "models.Student") -> None:
    """Recompute engagement_score and category in place."""
    inbound = [m for m in student.messages if m.direction == models.INBOUND]
    outbound = [m for m in student.messages if m.direction == models.OUTBOUND]

    score = 0
    score += 10 * len(inbound)
    score += 2 * len(outbound)
    if student.goals.strip():
        score += 10

    hours_idle = _hours_since(student.last_inbound_at)

    # Recency adjustment based on last inbound reply.
    if hours_idle is not None:
        if hours_idle <= 24:
            score += 15
        elif hours_idle <= 72:
            score += 5
        else:
            score -= 10

    student.engagement_score = max(score, 0)

    # Category decision.
    if not student.messages:
        student.category = NEW
        return

    has_replied = len(inbound) > 0
    if not has_replied:
        # We reached out but heard nothing back.
        student.category = COLD
        return

    if hours_idle is not None and hours_idle <= 48 and student.engagement_score >= 30:
        student.category = HOT
    elif hours_idle is not None and hours_idle > 96:
        student.category = COLD
    else:
        student.category = WARM
