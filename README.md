# Boti — AI Student Outreach & Lead-Conversion Engine

Boti turns a student database into conversions by running each lead through an
AI-driven pipeline:

```
Student DB → AI Agent → WhatsApp Outreach → Live Conversation → Email Engine
          → Inactivity Monitor → Auto-categorize (Hot / Warm / Cold) → Dashboard
```

- **AI Agent (Claude)** — human-like conversation logic. Generates personalized
  intro messages and live replies. Falls back to a rule-based engine when no API
  key is set, so the whole system runs end to end out of the box.
- **WhatsApp Outreach** — sends a personalized intro message.
- **Live Conversation** — guides the student, clears doubts, captures goals, and
  suggests the best course.
- **Email Engine** — sends roadmaps, course details and brochures.
- **Inactivity Monitor** — detects silence → SMS nudge (no reply) or SMS
  re-engagement (engaged then quiet).
- **Auto-categorization** — scores engagement and labels each lead Hot / Warm / Cold.
- **Dashboard** — conversion rate, reply rate, channel stats and per-student
  conversation threads.

Messaging runs in **simulation mode** by default: WhatsApp / SMS / Email are
stubbed behind a common interface and logged, so nothing leaves your machine.
Swap in real providers (Twilio, WhatsApp Business API, SMTP) in
`app/channels/*.py` and set `CHANNEL_MODE=live`.

## Quick start (Windows / PowerShell)

```powershell
cd "$env:USERPROFILE\Desktop\boti"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy .env.example .env   # optional: add ANTHROPIC_API_KEY to use real Claude

uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000 and click **Seed sample students**.

## Trying the flow

1. **Seed sample students** to populate the Student DB.
2. Select a student → **WhatsApp outreach** sends the AI intro.
3. Type a reply *as the student* in the composer; the AI agent responds live and
   captures goals.
4. **Email roadmap / course details** sends via the Email Engine.
5. **Run inactivity monitor** to nudge no-reply / quiet students by SMS.
6. **Re-categorize leads** to refresh Hot / Warm / Cold and watch the dashboard.

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | _(empty)_ | Use real Claude; empty = rule-based fallback |
| `AI_MODEL` | `claude-opus-4-8` | Anthropic model id |
| `CHANNEL_MODE` | `simulation` | `simulation` or `live` |
| `INSTITUTE_NAME` | `NewCoaching Institute` | Branding in messages |
| `NUDGE_AFTER_HOURS` | `24` | Silence before a no-reply SMS nudge |
| `REENGAGE_AFTER_HOURS` | `72` | Silence before an SMS re-engagement |
| `DATABASE_URL` | `sqlite:///./boti.db` | Any SQLAlchemy URL |

## Project layout

```
app/
  main.py             FastAPI app + REST API
  config.py           Settings from .env
  database.py         SQLAlchemy engine/session
  models.py           Student, Message
  schemas.py          Request bodies
  seed.py             Sample students
  agent/ai_agent.py   Claude conversation agent (+ fallback)
  channels/           WhatsApp / SMS / Email (simulation + live hook)
  services/
    outreach.py       Intro + live conversation
    email_engine.py   Roadmaps / course details
    inactivity.py     No-reply nudge + re-engagement sweeps
    categorize.py     Hot / Warm / Cold scoring
    messaging.py      Records messages, updates lead state
  static/             Dashboard (HTML/CSS/JS)
```

## API (selected)

| Method | Path | Description |
|---|---|---|
| GET | `/api/stats` | Dashboard metrics |
| GET | `/api/students` | List leads (by engagement) |
| POST | `/api/students` | Add a student |
| POST | `/api/students/{id}/outreach` | Send AI intro (WhatsApp) |
| POST | `/api/students/{id}/reply` | Simulate inbound reply → AI responds |
| POST | `/api/students/{id}/email` | Send email (`roadmap`/`course_details`/`brochure`) |
| POST | `/api/monitor/inactivity` | Run nudge / re-engagement sweep |
| POST | `/api/seed` | Seed sample students (`?reset=true` to wipe) |
