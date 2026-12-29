"""Webhook listener for Fast2SMS WhatsApp Business API incoming messages.

Handles both:
1. Fast2SMS custom webhook format (delivery reports, status updates)
2. Meta Cloud API webhook format (incoming messages)
"""
from __future__ import annotations

import logging
import os
import time

from .. import models
from ..database import SessionLocal
from . import outreach
from ..channels.fast2sms_whatsapp import mark_as_read

log = logging.getLogger("boti.webhook_listener")

WEBHOOK_VERIFY_TOKEN = os.getenv("WA_WEBHOOK_VERIFY_TOKEN", "boti_abs_verify_2024")

_processed_ids: set[str] = set()
_last_reply: dict[str, float] = {}
COOLDOWN = 15


def verify_webhook(mode: str, token: str, challenge: str) -> str | None:
    if mode == "subscribe" and token == WEBHOOK_VERIFY_TOKEN:
        log.info("Webhook verified successfully")
        return challenge
    log.warning("Webhook verification failed: mode=%s", mode)
    return None


def handle_webhook(payload: dict) -> None:
    log.info("Webhook received: %s", str(payload)[:300])

    # --- Meta Cloud API format (META DIRECT) ---
    if payload.get("object") == "whatsapp_business_account":
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                if "messages" in value:
                    for msg in value["messages"]:
                        _handle_message(msg, value.get("contacts", []))
                if "statuses" in value:
                    for status in value["statuses"]:
                        _handle_meta_status(status)
        return

    # --- Fast2SMS Standard Webhook: incoming message ---
    webhook_type = payload.get("webhook_type", "")
    if webhook_type == "incoming_message":
        phone = payload.get("from", "")
        text = payload.get("body", "")
        msg_type = payload.get("message_type", "")
        msg_id = payload.get("message_id", "")

        if msg_id and msg_id in _processed_ids:
            return
        if msg_id:
            _processed_ids.add(msg_id)

        if not text and msg_type == "button":
            text = payload.get("body", "")

        if phone and text:
            log.info("Fast2SMS incoming from %s: %s", phone, text[:80])
            _process_incoming(phone, text.strip(), "")
        return

    # --- Fast2SMS Standard Webhook: delivery report ---
    if "request_id" in payload:
        _handle_fast2sms_dlr(payload)
        return

    log.info("Unknown webhook payload: %s", str(payload)[:300])


def _handle_fast2sms_dlr(data: dict) -> None:
    status = data.get("status", "")
    mobile = data.get("mobile", "")
    description = data.get("description", "")
    request_id = data.get("request_id", "")

    if status in ("delivered", "read", "sent"):
        log.debug("Fast2SMS delivery: %s to %s", status, mobile)
    elif status == "failed":
        reason = data.get("failure_reason", "unknown")
        log.warning("Fast2SMS delivery FAILED to %s: %s — %s", mobile, reason, description)
    else:
        log.info("Fast2SMS DLR: status=%s mobile=%s req=%s", status, mobile, request_id)


def _handle_message(msg: dict, contacts: list[dict]) -> None:
    msg_id = msg.get("id", "")
    if msg_id in _processed_ids:
        return
    _processed_ids.add(msg_id)
    if len(_processed_ids) > 1000:
        oldest = list(_processed_ids)[:500]
        for x in oldest:
            _processed_ids.discard(x)

    msg_type = msg.get("type", "")
    phone = msg.get("from", "")

    if msg_type == "text":
        text = msg.get("text", {}).get("body", "")
    elif msg_type == "button":
        text = msg.get("button", {}).get("text", "")
    elif msg_type == "interactive":
        interactive = msg.get("interactive", {})
        if interactive.get("type") == "button_reply":
            text = interactive.get("button_reply", {}).get("title", "")
        elif interactive.get("type") == "list_reply":
            text = interactive.get("list_reply", {}).get("title", "")
        else:
            text = ""
    else:
        log.info("Skipping non-text message type: %s from %s", msg_type, phone)
        return

    if not text.strip():
        return

    sender_name = ""
    for c in contacts:
        if c.get("wa_id") == phone:
            sender_name = c.get("profile", {}).get("name", "")
            break

    log.info("Incoming WhatsApp from %s (%s): %s", phone, sender_name, text[:80])
    mark_as_read(msg_id)
    _process_incoming(phone, text.strip(), sender_name)


def _process_incoming(phone: str, text: str, sender_name: str) -> None:
    now = time.time()
    in_cooldown = phone in _last_reply and (now - _last_reply[phone]) < COOLDOWN

    db = SessionLocal()
    try:
        phone_last10 = phone[-10:] if len(phone) > 10 else phone
        student = db.query(models.Student).filter(
            models.Student.phone.contains(phone_last10)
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

        if student.name.startswith("Student") or student.name.startswith("WhatsApp"):
            if sender_name and not sender_name.startswith("+") and len(sender_name) > 1:
                student.name = sender_name
                db.commit()

        if in_cooldown:
            from . import messaging
            messaging.record_inbound(db, student, models.WHATSAPP, text)
            log.info("Cooldown: message recorded for %s but reply skipped", phone)
        else:
            outreach.handle_inbound(db, student, text)
            _last_reply[phone] = time.time()
            log.info("Auto-reply sent to %s", phone)
    except Exception as exc:
        log.error("Error handling webhook message: %s", exc)
    finally:
        db.close()


def _handle_meta_status(status: dict) -> None:
    status_val = status.get("status", "")
    recipient = status.get("recipient_id", "")
    if status_val == "failed":
        errors = status.get("errors", [])
        error_msg = errors[0].get("message", "") if errors else "unknown"
        log.warning("Message to %s failed: %s", recipient, error_msg)
    elif status_val == "delivered":
        log.debug("Message delivered to %s", recipient)
