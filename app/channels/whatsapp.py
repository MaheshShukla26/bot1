"""WhatsApp channel.

Simulation mode logs the message. To go live, implement ``_send_live`` using the
WhatsApp Business Cloud API or Twilio's WhatsApp sandbox.
"""
from __future__ import annotations

from .base import Channel, DeliveryResult


class WhatsAppChannel(Channel):
    name = "whatsapp"

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        # Example (Twilio):
        #   from twilio.rest import Client
        #   client = Client(account_sid, auth_token)
        #   msg = client.messages.create(
        #       from_="whatsapp:+14155238886", to=f"whatsapp:{to}", body=body)
        #   return DeliveryResult(True, msg.sid, simulated=False)
        raise NotImplementedError("Wire up WhatsApp provider here.")
