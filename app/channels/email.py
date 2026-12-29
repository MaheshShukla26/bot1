"""Email channel — Brevo (formerly Sendinblue) SMTP provider."""
from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

from .base import Channel, DeliveryResult

log = logging.getLogger("boti.channels.email")

_BREVO_SMTP_HOST = "smtp-relay.brevo.com"
_BREVO_SMTP_PORT = 587
_BREVO_LOGIN = os.getenv("BREVO_SMTP_LOGIN", "")   # your Brevo account email
_BREVO_PASSWORD = os.getenv("BREVO_SMTP_KEY", "")  # SMTP key from Brevo dashboard
_FROM_EMAIL = os.getenv("FROM_EMAIL", _BREVO_LOGIN)
_FROM_NAME = os.getenv("INSTITUTE_NAME", "Coaching Institute")


class EmailChannel(Channel):
    name = "email"

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        if not to:
            return DeliveryResult(ok=False, provider_message_id="", simulated=False,
                                  detail="No email address provided")
        try:
            msg = EmailMessage()
            msg["Subject"] = f"Message from {_FROM_NAME}"
            msg["From"] = f"{_FROM_NAME} <{_FROM_EMAIL}>"
            msg["To"] = to
            msg.set_content(body)

            with smtplib.SMTP(_BREVO_SMTP_HOST, _BREVO_SMTP_PORT) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.login(_BREVO_LOGIN, _BREVO_PASSWORD)
                smtp.send_message(msg)

            log.info("Brevo email sent to %s", to)
            return DeliveryResult(ok=True, provider_message_id=f"brevo-{to}", simulated=False)
        except Exception as exc:
            log.error("Brevo email exception: %s", exc)
            return DeliveryResult(ok=False, provider_message_id="", simulated=False, detail=str(exc))
