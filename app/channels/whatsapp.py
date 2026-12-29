"""WhatsApp channel — Green API (free, QR-code based)."""
from __future__ import annotations

import logging
import os

import requests

from .base import Channel, DeliveryResult

log = logging.getLogger("boti.channels.whatsapp")

_INSTANCE_ID = os.getenv("GREENAPI_INSTANCE_ID", "")
_API_TOKEN = os.getenv("GREENAPI_API_TOKEN", "")
_API_URL = os.getenv("GREENAPI_API_URL", "https://api.green-api.com")


def configure_safe_sending():
    """Set Green API delay to 15 seconds between queued messages."""
    if not _INSTANCE_ID or not _API_TOKEN:
        return
    try:
        url = f"{_API_URL}/waInstance{_INSTANCE_ID}/setSettings/{_API_TOKEN}"
        requests.post(url, json={"delaySendMessagesMilliseconds": 15000}, timeout=10)
        log.info("Green API delay set to 15000ms")
    except Exception as e:
        log.warning("Could not set Green API delay: %s", e)


class WhatsAppChannel(Channel):
    name = "whatsapp"

    def _send_live(self, to: str, body: str) -> DeliveryResult:
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No phone number provided")

        if not _INSTANCE_ID or not _API_TOKEN:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="Green API credentials not configured")

        number = to.lstrip("+").replace(" ", "").replace("-", "")
        if len(number) == 10 and number[0] in "6789":
            number = f"91{number}"
        chat_id = f"{number}@c.us"

        url = f"{_API_URL}/waInstance{_INSTANCE_ID}/sendMessage/{_API_TOKEN}"
        payload = {"chatId": chat_id, "message": body}

        try:
            resp = requests.post(url, json=payload, timeout=10)
            data = resp.json()
            if resp.status_code == 200 and data.get("idMessage"):
                mid = data["idMessage"]
                log.info("WhatsApp sent to %s, id=%s", number, mid)
                return DeliveryResult(ok=True, provider_message_id=mid, simulated=False)
            detail = str(data)
            log.warning("WhatsApp failed for %s: %s", number, detail)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=detail)
        except Exception as exc:
            log.error("WhatsApp exception: %s", exc)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=str(exc))

    def send_media(self, to: str, media_url: str, caption: str = "", media_type: str = "image") -> DeliveryResult:
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail="No phone")
        if not _INSTANCE_ID or not _API_TOKEN:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail="No credentials")

        number = to.lstrip("+").replace(" ", "").replace("-", "")
        if len(number) == 10 and number[0] in "6789":
            number = f"91{number}"
        chat_id = f"{number}@c.us"

        endpoint = "sendFileByUrl"
        url = f"{_API_URL}/waInstance{_INSTANCE_ID}/{endpoint}/{_API_TOKEN}"
        payload = {
            "chatId": chat_id,
            "urlFile": media_url,
            "fileName": f"media.{'jpg' if media_type == 'image' else 'mp4'}",
            "caption": caption,
        }

        try:
            resp = requests.post(url, json=payload, timeout=30)
            data = resp.json()
            if resp.status_code == 200 and data.get("idMessage"):
                mid = data["idMessage"]
                log.info("WhatsApp media sent to %s, id=%s", number, mid)
                return DeliveryResult(ok=True, provider_message_id=mid, simulated=False)
            detail = str(data)
            log.warning("WhatsApp media failed for %s: %s", number, detail)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=detail)
        except Exception as exc:
            log.error("WhatsApp media exception: %s", exc)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=str(exc))
