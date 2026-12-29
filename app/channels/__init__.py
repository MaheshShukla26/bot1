"""Messaging channels (WhatsApp, SMS, Email).

Uses Fast2SMS Official WhatsApp Business API for WhatsApp messaging.
100k messages/day, zero ban risk, template-based outreach.
"""
from .base import Channel, DeliveryResult
from .fast2sms_whatsapp import Fast2SMSWhatsAppChannel
from .sms import SMSChannel
from .email import EmailChannel

whatsapp = Fast2SMSWhatsAppChannel()
sms = SMSChannel()
email = EmailChannel()

__all__ = ["Channel", "DeliveryResult", "whatsapp", "sms", "email"]
