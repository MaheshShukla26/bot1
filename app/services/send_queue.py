"""Campaign sender — Fast2SMS Official WhatsApp Business API.

Official API = no ban risk, 100k msgs/day limit.
Uses approved templates for first contact.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("boti.send_queue")

IST = timezone(timedelta(hours=5, minutes=30))

SEND_START_HOUR = 9
SEND_END_HOUR = 21
MIN_DELAY = 3
MAX_DELAY = 5

STOP_PHRASE = "\n\n_(Agar aap ye messages nahi chahte toh 'Stop' likhe)_"

STATE_FILE = Path(os.getenv("BOTI_DATA_DIR", ".")) / "send_state.json"

DEFAULT_TEMPLATE = "cma_admission_intro"
FOLLOWUP_TEMPLATE = "cma_followup"


def _now_ist() -> datetime:
    return datetime.now(IST)


def _today_str() -> str:
    return _now_ist().strftime("%Y-%m-%d")


class SendTracker:
    def __init__(self):
        self.daily_history: dict[str, int] = {}
        self.total_sent_all_time: int = 0
        self._load()

    def _load(self):
        try:
            if STATE_FILE.exists():
                data = json.loads(STATE_FILE.read_text())
                self.daily_history = data.get("daily_history", {})
                self.total_sent_all_time = data.get("total_sent_all_time", 0)
        except Exception as e:
            log.warning("Could not load send state: %s", e)

    def save(self):
        try:
            STATE_FILE.write_text(json.dumps({
                "daily_history": self.daily_history,
                "total_sent_all_time": self.total_sent_all_time,
            }, indent=2))
        except Exception as e:
            log.warning("Could not save send state: %s", e)

    def record_sent(self):
        today = _today_str()
        self.daily_history[today] = self.daily_history.get(today, 0) + 1
        self.total_sent_all_time += 1
        self.save()

    def today_sent(self) -> int:
        return self.daily_history.get(_today_str(), 0)

    def status_dict(self) -> dict:
        return {
            "daily_limit": 100000,
            "today_sent": self.today_sent(),
            "total_sent_all_time": self.total_sent_all_time,
            "api": "Fast2SMS Official WhatsApp API",
            "ban_risk": "none",
        }


warmup = SendTracker()

MAX_ATTEMPTS_NO_REPLY = 2


def should_skip_student(db, student_model, student) -> bool:
    if student.notes and "[OPTED OUT" in student.notes:
        return True
    outbound_count = 0
    has_reply = False
    for m in student.messages:
        if m.direction == "outbound":
            outbound_count += 1
        elif m.direction == "inbound":
            has_reply = True
    if outbound_count >= MAX_ATTEMPTS_NO_REPLY and not has_reply:
        return True
    return False


@dataclass
class CampaignJob:
    campaign_id: int
    student_ids: list[int]
    intro_message: str = ""
    media_type: str = ""
    media_url: str = ""
    media_caption: str = ""
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    total: int = 0
    status: str = "queued"
    today_sent: int = 0
    send_date: str = ""
    template_name: str = ""


_jobs: dict[int, CampaignJob] = {}
_queue: asyncio.Queue | None = None
_worker_task: asyncio.Task | None = None


def _is_business_hours() -> bool:
    h = _now_ist().hour
    return SEND_START_HOUR <= h < SEND_END_HOUR


def get_job(campaign_id: int) -> CampaignJob | None:
    return _jobs.get(campaign_id)


def get_all_jobs() -> list[dict]:
    result = []
    for j in _jobs.values():
        result.append({
            "campaign_id": j.campaign_id, "sent": j.sent, "failed": j.failed,
            "skipped": j.skipped, "total": j.total, "status": j.status,
            "today_sent": warmup.today_sent(),
            "daily_limit": 100000,
            "api": "Fast2SMS",
        })
    return result


async def enqueue(job: CampaignJob) -> None:
    global _queue, _worker_task
    if _queue is None:
        _queue = asyncio.Queue()
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(_worker())

    job.total = len(job.student_ids)
    job.status = "queued"
    job.send_date = _today_str()
    job.today_sent = 0
    if not job.template_name:
        job.template_name = DEFAULT_TEMPLATE

    _jobs[job.campaign_id] = job
    await _queue.put(job)
    log.info("Campaign %d queued: %d students via Fast2SMS Official API (template: %s)",
             job.campaign_id, job.total, job.template_name)


async def _worker() -> None:
    while True:
        try:
            job: CampaignJob = await _queue.get()
        except Exception:
            await asyncio.sleep(10)
            continue

        job.status = "sending"
        log.info("Campaign %d: starting send to %d students via Fast2SMS",
                 job.campaign_id, job.total)

        from ..database import SessionLocal
        from .. import models
        from ..services import messaging
        from ..channels import whatsapp as wa

        db = SessionLocal()
        try:
            camp = db.get(models.Campaign, job.campaign_id)
            if not camp:
                job.status = "error"
                continue

            for sid in job.student_ids:
                if not _is_business_hours():
                    job.status = "paused_night"
                    log.info("Campaign %d: outside business hours, waiting", job.campaign_id)
                    await _wait_for_business_hours()
                    job.status = "sending"

                s = db.get(models.Student, sid)
                if not s or not s.phone:
                    job.failed += 1
                    continue

                if should_skip_student(db, models, s):
                    job.skipped += 1
                    continue

                if s.last_outbound_at:
                    job.skipped += 1
                    continue

                try:
                    name = s.name or "there"
                    if name.lower() in ("student", "unknown", ""):
                        name = "there"
                    first_name = name.split()[0]

                    course = s.interests or camp.course or "Inter"

                    result = wa.send_template(
                        s.phone,
                        job.template_name,
                        params=[first_name, course],
                    )

                    if result.ok:
                        body = f"[Template: {job.template_name}] Hi {first_name}! ABS Studies Foundation mein CMA {course} ke liye admissions open hain."
                        msg = models.Message(
                            student_id=s.id, channel=models.WHATSAPP,
                            direction=models.OUTBOUND, body=body,
                            kind="intro", simulated=0,
                        )
                        db.add(msg)
                        s.last_outbound_at = models.utcnow()
                        s.last_activity_at = models.utcnow()
                        db.commit()

                        job.sent += 1
                        warmup.record_sent()
                    else:
                        job.failed += 1
                        log.warning("Template send failed for %s: %s", s.phone, result.detail)

                except Exception as exc:
                    job.failed += 1
                    log.warning("Send failed for %s: %s", s.phone, exc)

                delay = random.uniform(MIN_DELAY, MAX_DELAY)
                await asyncio.sleep(delay)

                if (job.sent + job.failed) % 50 == 0:
                    log.info("Campaign %d progress: %d/%d sent, %d failed, %d skipped",
                             job.campaign_id, job.sent, job.total, job.failed, job.skipped)

            camp.status = "active"
            db.commit()
            job.status = "done"
            log.info("Campaign %d complete: %d sent, %d failed, %d skipped",
                     job.campaign_id, job.sent, job.failed, job.skipped)
        except Exception as exc:
            job.status = "error"
            log.error("Campaign %d worker error: %s", job.campaign_id, exc)
        finally:
            db.close()


async def _wait_for_business_hours() -> None:
    while not _is_business_hours():
        await asyncio.sleep(300)
