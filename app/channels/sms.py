"""SMS channel — Fast2SMS provider."""
from __future__ import annotations

import logging
import os

import requests

from .base import Channel, DeliveryResult

log = logging.getLogger("boti.channels.sms")

_FAST2SMS_API_KEY = os.getenv("FAST2SMS_API_KEY", "")
_FAST2SMS_SENDER_ID = os.getenv("FAST2SMS_SENDER_ID", "FSTSMS")
_FAST2SMS_ROUTE = os.getenv("FAST2SMS_ROUTE", "q")  # "q" = Quick SMS, "dlt" = DLT


class SMSChannel(Channel):
    name = "sms"

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        # Strip country code prefix if present (Fast2SMS expects 10-digit Indian numbers).
        number = to.lstrip("+").removeprefix("91") if to else ""
        if not number:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No phone number provided")
        try:
            resp = requests.post(
                "https://www.fast2sms.com/dev/bulkV2",
                headers={"authorization": _FAST2SMS_API_KEY},
                json={
                    "route": _FAST2SMS_ROUTE,
                    "sender_id": _FAST2SMS_SENDER_ID,
                    "message": body,
                    "language": "english",
                    "numbers": number,
                },
                timeout=10,
            )
            data = resp.json()
            if data.get("return"):
                mid = str(data.get("request_id", ""))
                log.info("Fast2SMS sent to %s, request_id=%s", number, mid)
                return DeliveryResult(ok=True, provider_message_id=mid, simulated=False)
            detail = str(data.get("message", data))
            log.warning("Fast2SMS failed for %s: %s", number, detail)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=detail)
        except Exception as exc:
            log.error("Fast2SMS exception: %s", exc)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=str(exc))
