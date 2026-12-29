"""WhatsApp channel — Fast2SMS Official WhatsApp Business API."""
from __future__ import annotations

import logging
import os

import requests

from .base import Channel, DeliveryResult

log = logging.getLogger("boti.channels.fast2sms_wa")

_API_KEY = os.getenv("FAST2SMS_API_KEY", "")
_PHONE_NUMBER_ID = os.getenv("FAST2SMS_WA_PHONE_NUMBER_ID", "")
_WABA_ID = os.getenv("FAST2SMS_WA_WABA_ID", "")
_BASE_URL = "https://www.fast2sms.com/dev/whatsapp/v26.0"


def _normalize_phone(phone: str) -> str:
    number = phone.lstrip("+").replace(" ", "").replace("-", "")
    if len(number) == 10 and number[0] in "6789":
        number = f"91{number}"
    return number


class Fast2SMSWhatsAppChannel(Channel):
    name = "whatsapp"

    def _send_live(self, to: str, body: str) -> DeliveryResult:
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No phone number provided")
        if not _API_KEY or not _PHONE_NUMBER_ID:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="Fast2SMS WhatsApp API credentials not configured")

        number = _normalize_phone(to)
        return self._send_text(number, body)

    def _send_text(self, number: str, body: str) -> DeliveryResult:
        url = f"{_BASE_URL}/{_PHONE_NUMBER_ID}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": f"+{number}",
            "type": "text",
            "text": {"preview_url": False, "body": body}
        }
        return self._post(url, payload, number)

    def send_template(self, to: str, template_name: str,
                      params: list[str] | None = None,
                      language: str = "en") -> DeliveryResult:
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No phone number")
        if not _API_KEY or not _PHONE_NUMBER_ID:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="Fast2SMS credentials not configured")

        number = _normalize_phone(to)
        url = f"{_BASE_URL}/{_PHONE_NUMBER_ID}/messages"

        template_obj: dict = {
            "name": template_name,
            "language": {"code": language},
        }
        if params:
            template_obj["components"] = [{
                "type": "body",
                "parameters": [{"type": "text", "text": p} for p in params],
            }]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": f"+{number}",
            "type": "template",
            "template": template_obj,
        }
        return self._post(url, payload, number)

    def send_media(self, to: str, media_url: str, caption: str = "",
                   media_type: str = "image") -> DeliveryResult:
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No phone")
        if not _API_KEY or not _PHONE_NUMBER_ID:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No credentials")

        number = _normalize_phone(to)
        url = f"{_BASE_URL}/{_PHONE_NUMBER_ID}/messages"

        media_key = "image" if media_type == "image" else "video"
        media_obj: dict = {"link": media_url}
        if caption:
            media_obj["caption"] = caption

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": f"+{number}",
            "type": media_key,
            media_key: media_obj,
        }
        return self._post(url, payload, number)

    def _post(self, url: str, payload: dict, number: str) -> DeliveryResult:
        headers = {
            "Authorization": _API_KEY,
            "Content-Type": "application/json",
        }
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=15)
            data = resp.json()

            if resp.status_code in (200, 201) and "messages" in data:
                mid = data["messages"][0].get("id", "")
                log.info("Fast2SMS WA sent to %s, id=%s", number, mid)
                return DeliveryResult(ok=True, provider_message_id=mid, simulated=False)

            detail = data.get("error", {}).get("message", str(data))
            log.warning("Fast2SMS WA failed for %s: %s", number, detail)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail=detail)
        except Exception as exc:
            log.error("Fast2SMS WA exception: %s", exc)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail=str(exc))


def mark_as_read(message_id: str) -> None:
    if not _API_KEY or not _PHONE_NUMBER_ID:
        return
    url = f"{_BASE_URL}/{_PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": _API_KEY, "Content-Type": "application/json"}
    try:
        requests.post(url, json={
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }, headers=headers, timeout=10)
    except Exception:
        pass
