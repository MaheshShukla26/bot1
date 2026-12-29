"""Background listener that polls Green API for incoming WhatsApp messages."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time

import requests

from .. import models
from ..database import SessionLocal
from . import outreach

log = logging.getLogger("boti.whatsapp_listener")

_INSTANCE_ID = os.getenv("GREENAPI_INSTANCE_ID", "")
_API_TOKEN = os.getenv("GREENAPI_API_TOKEN", "")
_API_URL = os.getenv("GREENAPI_API_URL", "https://api.green-api.com")

POLL_INTERVAL = 5
HEALTH_CHECK_INTERVAL = 300  # 5 minutes

_processed_ids: set[str] = set()
_last_reply: dict[str, float] = {}
COOLDOWN = 15
_last_health_check: float = 0
_was_connected: bool = True


def _receive() -> dict | None:
    url = f"{_API_URL}/waInstance{_INSTANCE_ID}/receiveNotification/{_API_TOKEN}"
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200 and resp.text.strip():
            return resp.json()
    except Exception as exc:
        log.warning("Poll error: %s", exc)
    return None


def _delete(receipt_id: int) -> None:
    url = f"{_API_URL}/waInstance{_INSTANCE_ID}/deleteNotification/{_API_TOKEN}/{receipt_id}"
    try:
        requests.delete(url, timeout=10)
    except Exception as exc:
        log.warning("Delete notification error: %s", exc)


def _extract_phone(chat_id: str) -> str:
    return re.sub(r"[^0-9]", "", chat_id.split("@")[0])


def _handle_notification(notif: dict) -> None:
    receipt_id = notif.get("receiptId")
    # Delete receipt FIRST to prevent Green API from re-delivering
    if receipt_id:
        _delete(receipt_id)

    body = notif.get("body", {})
    type_webhook = body.get("typeWebhook", "")

    if type_webhook != "incomingMessageReceived":
        return

    msg_id = body.get("idMessage", "")
    if msg_id in _processed_ids:
        log.debug("Skipping duplicate message %s", msg_id)
        return
    _processed_ids.add(msg_id)
    if len(_processed_ids) > 500:
        oldest = list(_processed_ids)[:250]
        for x in oldest:
            _processed_ids.discard(x)

    # Skip messages older than 2 minutes (stale queue)
    timestamp = body.get("timestamp")
    if timestamp:
        msg_age = time.time() - int(timestamp)
        if msg_age > 120:
            log.info("Skipping old message (age=%ds) from queue", msg_age)
            return

    msg_data = body.get("messageData", {})
    type_msg = msg_data.get("typeMessage", "")

    if type_msg == "textMessage":
        text = msg_data.get("textMessageData", {}).get("textMessage", "")
    elif type_msg == "extendedTextMessage":
        text = msg_data.get("extendedTextMessageData", {}).get("text", "")
    else:
        return

    if not text.strip():
        return

    sender = body.get("senderData", {})
    chat_id = sender.get("chatId", "")
    sender_name = sender.get("senderName", "")

    # Ignore group messages — only handle personal chats
    if "@g.us" in chat_id:
        return

    phone = _extract_phone(chat_id)

    if not phone or len(phone) > 15:
        return

    log.info("Incoming WhatsApp from %s: %s", phone, text[:80])

    # Check cooldown — still record the message but skip auto-reply
    now = time.time()
    in_cooldown = phone in _last_reply and (now - _last_reply[phone]) < COOLDOWN

    db = SessionLocal()
    try:
        student = db.query(models.Student).filter(
            models.Student.phone.contains(phone[-10:])
        ).first()

        if not student:
            student = models.Student(
                name=sender_name or f"WhatsApp {phone}",
                phone=phone,
                interests="",
            )
            db.add(student)
            db.commit()
            db.refresh(student)
            log.info("New student auto-created: id=%d, phone=%s", student.id, phone)
        elif phone not in student.phone:
            student.phone = phone
            db.commit()

        # Auto-capture name if student name is generic
        if student.name.startswith("Student") or student.name.startswith("WhatsApp"):
            _try_capture_name(student, text.strip(), sender_name, db)

        if in_cooldown:
            # Record message but don't send reply (avoid multiple replies)
            from . import messaging
            messaging.record_inbound(db, student, models.WHATSAPP, text.strip())
            log.info("Cooldown: message recorded for %s but reply skipped (%ds left)",
                     phone, int(COOLDOWN - (now - _last_reply[phone])))
        else:
            outreach.handle_inbound(db, student, text.strip())
            _last_reply[phone] = time.time()
            log.info("Auto-reply sent to %s", phone)
    except Exception as exc:
        log.error("Error handling inbound: %s", exc)
    finally:
        db.close()


def _try_capture_name(student, text: str, sender_name: str, db) -> None:
    """Try to extract a real name from the reply or WhatsApp sender name."""
    # Use sender_name from WhatsApp profile first
    if sender_name and not sender_name.startswith("+") and len(sender_name) > 1:
        student.name = sender_name
        db.commit()
        log.info("Name captured from profile: %s (id=%d)", sender_name, student.id)
        return

    # Try to extract from short replies like "Rahul", "My name is Priya", "Mai Amit"
    text_lower = text.lower().strip()
    for prefix in ["my name is ", "i am ", "i'm ", "mera naam ", "mai ", "main ", "naam "]:
        if text_lower.startswith(prefix):
            name = text[len(prefix):].strip().split()[0].title()
            if len(name) >= 2:
                student.name = name
                db.commit()
                log.info("Name captured from text: %s (id=%d)", name, student.id)
                return

    # Single word reply of 2-15 chars could be a name
    words = text.strip().split()
    if len(words) <= 2 and all(w.isalpha() and 2 <= len(w) <= 15 for w in words):
        student.name = " ".join(w.title() for w in words)
        db.commit()
        log.info("Name captured (short reply): %s (id=%d)", student.name, student.id)


def check_connection() -> bool:
    global _last_health_check, _was_connected
    now = time.time()
    if now - _last_health_check < HEALTH_CHECK_INTERVAL:
        return _was_connected
    _last_health_check = now
    try:
        url = f"{_API_URL}/waInstance{_INSTANCE_ID}/getStateInstance/{_API_TOKEN}"
        resp = requests.get(url, timeout=10)
        state = resp.json().get("stateInstance", "")
        connected = state == "authorized"
        if not connected and _was_connected:
            log.error("WhatsApp DISCONNECTED! State: %s — QR re-scan needed", state)
        elif connected and not _was_connected:
            log.info("WhatsApp reconnected successfully")
        _was_connected = connected
        return connected
    except Exception as exc:
        log.warning("Health check failed: %s", exc)
        return _was_connected


async def poll_loop() -> None:
    if not _INSTANCE_ID or not _API_TOKEN:
        log.warning("Green API credentials missing — WhatsApp listener disabled")
        return

    log.info("WhatsApp listener started (polling every %ds)", POLL_INTERVAL)
    while True:
        try:
            if not check_connection():
                log.warning("WhatsApp not connected — skipping poll, retrying in 30s")
                await asyncio.sleep(30)
                continue
            notif = _receive()
            if notif is not None:
                _handle_notification(notif)
                await asyncio.sleep(2)  # always pause after handling
            else:
                await asyncio.sleep(POLL_INTERVAL)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.error("Listener loop error: %s", exc)
            await asyncio.sleep(POLL_INTERVAL)
