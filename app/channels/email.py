"""Email channel (used by the Email Engine for PDFs, roadmaps, course details)."""
from __future__ import annotations

from .base import Channel, DeliveryResult


class EmailChannel(Channel):
    name = "email"

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        # Example (SMTP):
        #   import smtplib
        #   from email.message import EmailMessage
        #   ... build and send ...
        raise NotImplementedError("Wire up SMTP/email provider here.")
