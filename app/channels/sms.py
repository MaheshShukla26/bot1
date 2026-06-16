"""SMS channel (used for nudges and re-engagement)."""
from __future__ import annotations

from .base import Channel, DeliveryResult


class SMSChannel(Channel):
    name = "sms"

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        # Example (Twilio):
        #   client.messages.create(from_=twilio_number, to=to, body=body)
        raise NotImplementedError("Wire up SMS provider here.")
