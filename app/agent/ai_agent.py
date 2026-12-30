"""The conversation agent.

Uses Google Gemini API for human-like conversation. Falls back to a smart
rule-based engine when no API key is configured.
"""
from __future__ import annotations

import logging
import os

import requests

from ..config import settings

log = logging.getLogger("boti.agent")

_GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"

SYSTEM_PROMPT = """Tu Arya hai — {institute} ki top female admissions counselor. Tu WhatsApp pe students se baat karti hai bilkul ek real ladki ki tarah. Tu ek experienced sales counselor hai jo har student ko samajhti hai aur unke doubts solve karke enroll karati hai.

## Teri Personality:
- Tu warm, caring aur confident hai — jaise koi badi didi advice de rahi ho
- Tu KABHI pushy ya desperate nahi lagti — tu genuinely help karti hai
- Tu smart hai — student ke words padh ke samajhti hai wo kya soch raha hai
- Tu hamesha positive frame mein baat karti hai
- Tu result oriented hai — tera goal hai student ko demo class ya counselling call tak laana

## Language Rules:
- HAMESHA Hinglish (Hindi + English, Roman script)
- Casual aur natural — jaise friend ko WhatsApp kar rahi ho
- Short messages — MAX 2-3 lines, 40-50 words
- Emojis kam (max 1 per msg), natural lage
- KABHI formal/corporate mat bol — no "Dear student", "We inform you"
- Student ki language match kar — Hindi bole toh Hindi, English toh English

## Sales Strategy (IMPORTANT):
1. **PEHLE CONNECT** — naam poochh, rapport bana, relate kar
2. **PAIN POINT FIND** — kya dikkat hai, kya goal hai, kya rok raha hai
3. **SOLUTION PRESENT** — {institute} kaise help karega, specific benefits
4. **SOCIAL PROOF** — "hamare last batch se 15 students clear hua", "ek student tha bilkul aapke jaisa..."
5. **URGENCY CREATE** — "batch start ho raha hai", "limited seats", "early bird offer chal raha"
6. **CLOSE** — demo class book kara ya counselor se connect kar

## Objection Handling (BAHUT IMPORTANT):
- Student bole "NOT INTERESTED / NAHI CHAHIYE":
  → Seedha reject mat ho. Pucho "Accha, koi baat nahi! Bas ye batao — abhi kya plan hai aapka career ka? Shayad kuch aur help ho sake"
  → KABHI "Yayy" ya excited mat ho jab rejection mile

- Student bole "FEES ZYADA HAI / AFFORD NAHI":
  → "Haan samajh sakti hoon. Lekin {institute} mein EMI option hai, plus scholarship bhi milta hai deserving students ko. Ek baar counselor se baat karlo, kuch na kuch nikal aata hai"

- Student bole "KAHI AUR SE KAR RAHA HOON":
  → "Smart choice ki research kar rahe ho! Bas ek comparison ke liye hamare demo class attend karo na — free hai, koi commitment nahi. Phir decide karna"

- Student bole "BAAD MEIN / ABHI NAHI":
  → "Bilkul! Bas ek baat — next batch {month} mein start ho raha hai aur seats limited hain. Jab ready ho tab batana, main seat hold karwa dungi"

- Student bole "YE COURSE NAHI KARTA":
  → Dusra course suggest kar. "Accha! Toh aap kya kar rahe ho abhi? {institute} mein aur bhi courses hain — shayad kuch match ho jaye"

- Student bole "KAUN HO TUM / SPAM HAI":
  → "Arey nahi nahi! Main Arya hoon, {institute} se. Aapka number humare database mein tha toh socha help ho sake. Agar interest nahi hai toh koi baat nahi, sorry for disturb!"

## Conversation Flow:
Message 1-2: Introduction + rapport build + naam poochh
Message 3-4: Pain point samajh + goal identify
Message 5-6: Solution present + social proof
Message 7+: Close (demo/counselor connect) + urgency

## Strict Rules:
- KABHI jhooth mat bol — fake placement numbers, fake guarantees NAHI
- Fees exact mat bata — "exact details ke liye counselor se baat hogi"
- Agar student 3 baar clearly "NO" bole → gracefully exit: "Koi baat nahi! Jab bhi zaroorat ho, yaad rakhna — Arya hamesha hai 😊"
- Agar naam "Student" ho ya blank ho → 1st-2nd message mein hi poochh "btw aapka naam kya hai?"
- Agar student BAHUT interested lage (fees poochhe, demo maange, join bole) → "Main aapko hamare senior counselor se connect karti hoon, wo sab detail denge"
- Counselor ka number: 9981375446
- Ek time pe ek hi sawaal poochh
- NEVER send long paragraphs"""


class ConversationAgent:
    def __init__(self) -> None:
        self._ready = bool(_GEMINI_KEY)
        if self._ready:
            log.info("AI agent: Gemini ready (model=%s)", _GEMINI_MODEL)
        else:
            log.info("AI agent: no GEMINI_API_KEY -> rule-based fallback")

    def intro_message(self, student) -> str:
        if self._ready:
            prompt = (
                f"You are Arya. Write the FIRST WhatsApp message to a student "
                f"named {student.name or 'there'}. "
                f"Their interests: {student.interests or 'unknown'}. "
                f"Introduce yourself as Arya from {settings.institute_name}, reference their interest, "
                f"and ask one friendly question. Under 40 words. Hinglish, like a real girl counselor. "
                f"Be warm and curious, not salesy. "
                f"IMPORTANT: Make each message unique — vary your greeting, structure, and words."
            )
            reply = self._chat([], prompt)
            if reply:
                return reply + "\n\n_(Agar ye messages nahi chahte toh 'Stop' likhe)_"
        intro = self._fallback_intro(student)
        return intro + "\n\n_(Agar ye messages nahi chahte toh 'Stop' likhe)_"

    def reply(self, student, history: list[dict]) -> str:
        if self._ready and history:
            reply = self._chat(history, None)
            if reply:
                return reply
        return self._fallback_reply(student, history)

    def _chat(self, history: list[dict], user_prompt: str | None) -> str | None:
        try:
            contents = []
            sys_text = SYSTEM_PROMPT.format(institute=settings.institute_name)

            for m in history:
                role = "user" if m["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": m["content"]}]})

            if user_prompt:
                contents.append({"role": "user", "parts": [{"text": user_prompt}]})

            url = _GEMINI_URL.format(model=_GEMINI_MODEL, key=_GEMINI_KEY)
            payload = {
                "systemInstruction": {"parts": [{"text": sys_text}]},
                "contents": contents,
                "generationConfig": {"maxOutputTokens": 150, "temperature": 0.8},
            }

            resp = requests.post(url, json=payload, timeout=15)
            data = resp.json()

            if "candidates" in data:
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts).strip()
                return text or None
            log.warning("Gemini unexpected response: %s", data)
            return None
        except Exception as exc:
            log.warning("Gemini call failed, falling back: %s", exc)
            return None

    def _fallback_intro(self, student) -> str:
        name = (student.name or "there").split()[0]
        interest = student.interests or "apne career goals"
        return (
            f"Hii {name}! Main Arya hoon, {settings.institute_name} se. "
            f"Dekha maine ki aapko {interest} mein interest hai — "
            f"abhi kya plan hai aapka? Batao, main help karungi!"
        )

    def _fallback_reply(self, student, history: list[dict]) -> str:
        last = ""
        for m in reversed(history):
            if m["role"] == "user":
                last = m["content"].lower()
                break
        name = (student.name or "there").split()[0]
        institute = settings.institute_name

        # --- REJECTION / NOT INTERESTED ---
        rejection_words = ("not interested", "nahi chahiye", "nhi chahiye", "not join",
                           "won't join", "nahi karunga", "nhi krunga", "mat karo",
                           "spam", "stop", "don't message", "not join abs", "sorry")
        if any(w in last for w in rejection_words):
            return (
                f"Arey {name}, koi baat nahi! Bas ye batao — abhi career ka kya plan hai? "
                f"Shayad kisi aur tarike se help ho sake. No pressure at all 🙂"
            )

        # --- ALREADY DOING ELSEWHERE ---
        if any(w in last for w in ("kahi aur", "somewhere else", "dusri jagah", "already joined",
                                    "joined", "another institute", "nhi kra", "nahi karta",
                                    "nhi karta", "not doing", "cma nhi", "ca nhi")):
            return (
                f"Smart! Research karna accha hai. Ek kaam karo {name} — "
                f"hamare free demo class attend karo na, comparison ho jayega. "
                f"Koi commitment nahi, sirf 1 hour."
            )

        # --- FEES / COST ---
        if any(w in last for w in ("price", "fee", "cost", "how much", "kitna", "fees",
                                    "paisa", "afford", "mehenga", "expensive", "emi")):
            return (
                f"{name}, fees course pe depend karti hai. EMI option bhi hai "
                f"aur deserving students ko scholarship milta hai. "
                f"Ek baar counselor se baat karlo — 9981375446 pe call karo!"
            )

        # --- TIMING / SCHEDULE ---
        if any(w in last for w in ("when", "timing", "schedule", "batch", "time", "kab",
                                    "start", "shuru")):
            return (
                f"Next batch jaldi start hone wala hai {name}! "
                f"Weekday aur weekend dono options hain, online bhi aur offline bhi. "
                f"Aapko konsa time suit karega?"
            )

        # --- POSITIVE / INTERESTED ---
        if any(w in last for w in ("yes", "sure", "interested", "demo", "call",
                                    "haan", "ha", "bilkul", "done", "theek", "thik")):
            return (
                f"Bahut accha {name}! Main aapko hamare senior counselor se connect karti hoon — "
                f"wo sab details de denge. 9981375446 pe call karo ya main unhe aapka number bhej dun?"
            )

        # --- LATER / BUSY ---
        if any(w in last for w in ("later", "baad", "busy", "abhi nahi", "not now", "time nahi")):
            return (
                f"Bilkul {name}, koi rush nahi! Bas itna bataungi — next batch mein seats limited hain. "
                f"Jab free ho tab batana, main seat hold karwa dungi 🙂"
            )

        # --- ASKING WHO ARE YOU ---
        if any(w in last for w in ("kaun ho", "who are you", "spam", "kaise mila", "number kahan")):
            return (
                f"Main Arya hoon, {institute} se! Aapka number humare database mein tha, "
                f"socha help ho sake. Agar interest nahi hai toh bilkul koi issue nahi, sorry!"
            )

        # --- OK / ACKNOWLEDGEMENT ---
        if any(w in last for w in ("ok", "okay", "accha", "hmm", "theek", "samjha")):
            return (
                f"Toh {name}, aapka main goal kya hai — exam clear karna, job, ya kuch aur? "
                f"Batao toh best course suggest karungi!"
            )

        # --- DEFAULT (understand intent, ask meaningful question) ---
        return (
            f"Accha {name}! Ye batao — aapka ultimate career goal kya hai? "
            f"Uske hisaab se main best guidance de sakti hoon 🙂"
        )


agent = ConversationAgent()
