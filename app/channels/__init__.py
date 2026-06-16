"""Messaging channels (WhatsApp, SMS, Email).

Each channel implements a common ``send`` interface. In ``simulation`` mode
nothing leaves the machine -- delivery is logged and reported as successful so
the full outreach flow can run end to end without provider accounts. Swap in
real providers (Twilio, WhatsApp Business API, SMTP) inside the respective
modules and flip CHANNEL_MODE=live.
"""
from .base import Channel, DeliveryResult
from .whatsapp import WhatsAppChannel
from .sms import SMSChannel
from .email import EmailChannel

whatsapp = WhatsAppChannel()
sms = SMSChannel()
email = EmailChannel()

__all__ = ["Channel", "DeliveryResult", "whatsapp", "sms", "email"]
