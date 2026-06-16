"""The conversation agent.

If ANTHROPIC_API_KEY is configured the agent uses the Anthropic Messages API
(Claude) to drive human-like conversation. Otherwise it falls back to a small
rule-based engine so the whole system still runs end to end with no key.
"""
from __future__ import annotations

import logging

from ..config import settings

log = logging.getLogger("boti.agent")


SYSTEM_PROMPT = """You are an admissions counsellor for {institute}, a coaching \
institute. You chat with prospective students over WhatsApp.

Goals, in order:
1. Be warm, concise and human. Keep replies under ~60 words. One question at a time.
2. Understand the student's goals (target exam/skill, timeline) and current level.
3. Gently clear doubts and recommend the most relevant course or coaching track.
4. Nudge toward a next step (a counselling call, a free demo class, or course details by email).

Never sound robotic or pushy. Use the student's name when you know it. Do not invent \
prices or guarantees."""


class ConversationAgent:
    def __init__(self) -> None:
        self._client = None
        if settings.ai_enabled:
            try:
                import anthropic

                self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
                log.info("AI agent: Anthropic client ready (model=%s)", settings.ai_model)
            except Exception as exc:  # pragma: no cover - defensive
                log.warning("AI agent: failed to init Anthropic, using fallback: %s", exc)
                self._client = None
        else:
            log.info("AI agent: no API key -> rule-based fallback")

    # ------------------------------------------------------------------ public

    def intro_message(self, student) -> str:
        """First personalized outreach message."""
        if self._client:
            prompt = (
                f"Write the very first WhatsApp outreach message to a prospective "
                f"student named {student.name or 'there'}. "
                f"Their stated interests: {student.interests or 'unknown'}. "
                f"Introduce yourself briefly, reference their interest, and ask one "
                f"friendly opening question. Under 45 words."
            )
            reply = self._chat([{"role": "user", "content": prompt}])
            if reply:
                return reply
        return self._fallback_intro(student)

    def reply(self, student, history: list[dict]) -> str:
        """Generate the next reply given conversation history.

        ``history`` is a list of {"role": "user"|"assistant", "content": str}.
        """
        if self._client and history:
            reply = self._chat(history)
            if reply:
                return reply
        return self._fallback_reply(student, history)

    # ----------------------------------------------------------------- claude

    def _chat(self, messages: list[dict]) -> str | None:
        try:
            resp = self._client.messages.create(
                model=settings.ai_model,
                max_tokens=300,
                system=SYSTEM_PROMPT.format(institute=settings.institute_name),
                messages=messages,
            )
            parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
            return "".join(parts).strip() or None
        except Exception as exc:  # pragma: no cover - network/runtime
            log.warning("AI agent: Anthropic call failed, falling back: %s", exc)
            return None

    # --------------------------------------------------------------- fallback

    def _fallback_intro(self, student) -> str:
        name = (student.name or "there").split()[0]
        interest = student.interests or "your goals"
        return (
            f"Hi {name}! \U0001f44b This is the {settings.institute_name} team. "
            f"I saw you're interested in {interest} — we'd love to help. "
            f"What are you hoping to achieve?"
        )

    def _fallback_reply(self, student, history: list[dict]) -> str:
        last = ""
        for m in reversed(history):
            if m["role"] == "user":
                last = m["content"].lower()
                break
        name = (student.name or "there").split()[0]

        if any(w in last for w in ("price", "fee", "cost", "how much")):
            return (
                f"Great question, {name}. Fees depend on the track you choose. "
                f"Can I email you the full course details and a plan that fits your goal?"
            )
        if any(w in last for w in ("when", "timing", "schedule", "batch", "time")):
            return (
                "We run weekday and weekend batches, online and offline. "
                "What timing suits you best, and is your goal short-term or long-term?"
            )
        if any(w in last for w in ("course", "which", "recommend", "suggest", "best")):
            return (
                f"Based on what you've shared, our flagship track looks like the best fit, {name}. "
                "Want me to send a roadmap and a free demo class invite?"
            )
        if any(w in last for w in ("yes", "sure", "ok", "okay", "interested", "demo", "call")):
            return (
                "Awesome! \U0001f389 I'll set that up. "
                "What's the best time for a quick counselling call this week?"
            )
        if any(w in last for w in ("no", "not now", "later", "busy")):
            return (
                "No problem at all. I'll share some details by email so you can look whenever "
                "you're free. Mind telling me your main goal so I send the right thing?"
            )
        return (
            f"Thanks, {name}! That helps. To recommend the right course — "
            "what's your target and rough timeline?"
        )


agent = ConversationAgent()
