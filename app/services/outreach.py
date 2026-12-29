"""Outreach + live conversation orchestration."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models
from ..agent import agent
from . import messaging


def send_intro(db: Session, student: models.Student) -> models.Message:
    """WhatsApp Outreach: send the personalized intro message."""
    body = agent.intro_message(student)
    return messaging.record_outbound(db, student, models.WHATSAPP, body, kind="intro")


STOP_WORDS = {"stop", "unsubscribe", "ruko", "band karo", "mat bhejo"}


def handle_inbound(db: Session, student: models.Student, text: str) -> dict:
    """Live WhatsApp Conversation."""
    messaging.record_inbound(db, student, models.WHATSAPP, text)

    if text.strip().lower() in STOP_WORDS:
        student.category = models.COLD
        student.notes = (student.notes or "") + " [OPTED OUT - Stop]"
        db.commit()
        reply_text = "Bilkul! Aapko aage se koi message nahi aayega. Agar kabhi zaroorat ho toh message kar dena. Take care! 🙂"
        reply_msg = messaging.record_outbound(db, student, models.WHATSAPP, reply_text, kind="reply")
        db.refresh(student)
        return {"reply": reply_msg.to_dict(), "student": student.to_dict()}

    if not student.goals.strip() and len(text.split()) >= 3:
        student.goals = text.strip()[:400]
        db.commit()

    history = _build_history(student)
    reply_text = agent.reply(student, history)
    reply_msg = messaging.record_outbound(db, student, models.WHATSAPP, reply_text, kind="reply")

    db.refresh(student)
    return {"reply": reply_msg.to_dict(), "student": student.to_dict()}


def _build_history(student: models.Student) -> list[dict]:
    """Map stored messages to the agent's role/content format."""
    history: list[dict] = []
    for m in student.messages:
        role = "user" if m.direction == models.INBOUND else "assistant"
        history.append({"role": role, "content": m.body})
    return history
