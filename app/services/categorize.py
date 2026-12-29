"""Auto-categorize students into Hot / Warm / Cold leads."""
from __future__ import annotations

import logging
from datetime import timezone

from .. import models
from ..models import COLD, HOT, NEW, WARM, utcnow

log = logging.getLogger("boti.categorize")

COUNSELOR_PHONE = "919981375446"
_notified_ids: set[int] = set()


def _hours_since(dt) -> float | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (utcnow() - dt).total_seconds() / 3600.0


_HOT_KEYWORDS = {
    "fee", "fees", "kitna", "cost", "price", "paisa", "amount",
    "demo", "class", "batch", "join", "enroll", "admission", "register",
    "call", "counselor", "counsellor", "connect", "interested",
    "start", "shuru", "kab", "when", "schedule", "timing",
    "haan", "bilkul", "sure", "yes", "okay", "done",
}


def _has_interest_signal(student: "models.Student") -> bool:
    """Check if student showed genuine interest (fees, demo, join etc.)."""
    for m in student.messages:
        if m.direction != models.INBOUND:
            continue
        words = set(m.body.lower().split())
        if words & _HOT_KEYWORDS:
            return True
    return False


def recompute(student: "models.Student") -> None:
    """Recompute engagement_score and category in place."""
    inbound = [m for m in student.messages if m.direction == models.INBOUND]
    outbound = [m for m in student.messages if m.direction == models.OUTBOUND]

    score = 0
    score += 10 * len(inbound)
    score += 2 * len(outbound)
    if student.goals.strip():
        score += 10
    if _has_interest_signal(student):
        score += 15

    hours_idle = _hours_since(student.last_inbound_at)

    if hours_idle is not None:
        if hours_idle <= 24:
            score += 10
        elif hours_idle <= 72:
            score += 5
        else:
            score -= 10

    student.engagement_score = max(score, 0)

    # Category decision
    if not student.messages:
        student.category = NEW
        return

    has_replied = len(inbound) > 0
    if not has_replied:
        student.category = COLD
        return

    old_cat = student.category

    # HOT = genuine interest: 3+ replies, score 50+, interest keywords, active <48hrs
    if (len(inbound) >= 3
            and student.engagement_score >= 50
            and _has_interest_signal(student)
            and hours_idle is not None and hours_idle <= 48):
        student.category = HOT
    elif hours_idle is not None and hours_idle > 96:
        student.category = COLD
    else:
        student.category = WARM

    # Auto-notify counselor when student first becomes HOT
    if student.category == HOT and old_cat != HOT and student.id not in _notified_ids:
        _notify_counselor(student)
        _notified_ids.add(student.id)


def _notify_counselor(student: "models.Student") -> None:
    try:
        from ..channels import whatsapp as wa

        msgs = student.messages[-6:]
        chat_lines = []
        for m in msgs:
            who = "Student" if m.direction == models.INBOUND else "Arya"
            chat_lines.append(f"{who}: {m.body[:80]}")
        summary = "\n".join(chat_lines)

        text = (
            f"🔥 *HOT Lead — ABS Foundation*\n\n"
            f"👤 *Name:* {student.name}\n"
            f"📱 *Phone:* {student.phone}\n"
            f"📚 *Course:* {student.interests or 'Not specified'}\n"
            f"🎯 *Goal:* {student.goals or 'Not captured'}\n\n"
            f"💬 *Recent chat:*\n{summary}\n\n"
            f"📊 Score: {student.engagement_score} | Msgs: {len(student.messages)}"
        )

        wa.send(COUNSELOR_PHONE, text)
        log.info("Counselor notified about HOT lead: %s (id=%d)", student.name, student.id)
    except Exception as exc:
        log.error("Failed to notify counselor: %s", exc)
