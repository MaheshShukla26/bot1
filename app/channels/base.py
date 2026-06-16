"""Channel interface shared by all messaging providers."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from ..config import settings

log = logging.getLogger("boti.channels")


@dataclass
class DeliveryResult:
    ok: bool
    provider_message_id: str
    simulated: bool
    detail: str = ""


class Channel:
    """Base class. Subclasses set ``name`` and may override ``_send_live``."""

    name: str = "channel"

    def send(self, to: str, body: str) -> DeliveryResult:
        if settings.channel_mode == "live":
            return self._send_live(to, body)
        return self._send_simulated(to, body)

    def _send_simulated(self, to: str, body: str) -> DeliveryResult:
        mid = f"sim-{self.name}-{uuid.uuid4().hex[:10]}"
        preview = body.replace("\n", " ")
        log.info("[SIMULATED %s -> %s] %s", self.name, to or "(no address)", preview[:120])
        return DeliveryResult(ok=True, provider_message_id=mid, simulated=True,
                              detail="simulation mode")

    def _send_live(self, to: str, body: str) -> DeliveryResult:  # pragma: no cover
        raise NotImplementedError(
            f"Live mode not wired for channel '{self.name}'. "
            f"Implement _send_live in app/channels/{self.name}.py."
        )
