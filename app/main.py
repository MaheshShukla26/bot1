"""Boti — AI student outreach & lead-conversion engine (FastAPI).
Powered by Fast2SMS Official WhatsApp Business API.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

log = logging.getLogger("boti.main")
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from fastapi import Query

from . import models, schemas, seed as seed_module
from .config import settings
from .database import get_db, init_db
from .services import email_engine, inactivity, outreach, send_queue
from .services.categorize import recompute
from .services.webhook_listener import verify_webhook, handle_webhook

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).parent / "static"

init_db()


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Boti started — Fast2SMS Official WhatsApp API")
    yield


app = FastAPI(title="Boti", description="AI student outreach & lead-conversion engine",
              lifespan=lifespan)


# ----------------------------------------------------------------- webhook

@app.get("/webhook/whatsapp")
def webhook_verify(request: Request):
    mode = request.query_params.get("hub.mode", "")
    token = request.query_params.get("hub.verify_token", "")
    challenge = request.query_params.get("hub.challenge", "")
    result = verify_webhook(mode, token, challenge)
    if result:
        return PlainTextResponse(result)
    raise HTTPException(403, "Verification failed")


@app.post("/webhook/whatsapp")
async def webhook_receive(request: Request):
    payload = await request.json()
    handle_webhook(payload)
    return {"status": "ok"}


# --------------------------------------------------------------------- helpers

def _get_student(db: Session, student_id: int) -> models.Student:
    s = db.get(models.Student, student_id)
    if s is None:
        raise HTTPException(404, "Student not found")
    return s


# ------------------------------------------------------------------ dashboard

@app.get("/")
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


# ----------------------------------------------------------------------- stats

@app.get("/api/stats")
def stats(db: Session = Depends(get_db)):
    from sqlalchemy import func
    total = db.query(func.count(models.Student.id)).scalar() or 0
    contacted = db.query(func.count(models.Student.id)).filter(models.Student.last_outbound_at.isnot(None)).scalar() or 0
    replied = db.query(func.count(models.Student.id)).filter(models.Student.last_inbound_at.isnot(None)).scalar() or 0

    cats = db.query(models.Student.category, func.count(models.Student.id)).group_by(models.Student.category).all()
    by_cat = {models.HOT: 0, models.WARM: 0, models.COLD: 0, models.NEW: 0}
    for cat, cnt in cats:
        by_cat[cat] = cnt

    reply_rate = round(100 * replied / contacted, 1) if contacted else 0.0
    conversion = round(100 * by_cat[models.HOT] / contacted, 1) if contacted else 0.0

    total_msgs = db.query(func.count(models.Message.id)).scalar() or 0

    queue_jobs = send_queue.get_all_jobs()

    return {
        "total_students": total,
        "contacted": contacted,
        "replied": replied,
        "reply_rate": reply_rate,
        "conversion_rate": conversion,
        "by_category": by_cat,
        "total_messages": total_msgs,
        "ai_enabled": settings.ai_enabled,
        "channel_mode": settings.channel_mode,
        "institute_name": settings.institute_name,
        "send_queue": queue_jobs,
        "warmup": send_queue.warmup.status_dict(),
    }


# -------------------------------------------------------------------- students

@app.get("/api/students")
def list_students(
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=100),
    category: str = Query("", description="Filter by category"),
    search: str = Query("", description="Search name/phone"),
    campaign_id: int = Query(0, description="Filter by campaign"),
):
    q = db.query(models.Student)
    if category:
        q = q.filter(models.Student.category == category)
    if campaign_id:
        q = q.filter(models.Student.campaign_id == campaign_id)
    if search:
        q = q.filter(
            models.Student.name.ilike(f"%{search}%")
            | models.Student.phone.ilike(f"%{search}%")
        )
    total = q.count()
    students = (q.order_by(models.Student.engagement_score.desc())
                .offset((page - 1) * per_page).limit(per_page).all())
    return {
        "students": [s.to_dict() for s in students],
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
    }


@app.post("/api/students", status_code=201)
def create_student(payload: schemas.StudentCreate, db: Session = Depends(get_db)):
    s = models.Student(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return s.to_dict()


@app.delete("/api/students/{student_id}")
def delete_student(student_id: int, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    db.query(models.Message).filter(models.Message.student_id == student_id).delete()
    db.delete(s)
    db.commit()
    return {"deleted": student_id}


@app.get("/api/students/{student_id}")
def get_student(student_id: int, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    return s.to_dict()


@app.get("/api/students/{student_id}/messages")
def get_messages(student_id: int, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    return [m.to_dict() for m in s.messages]


# ---------------------------------------------------------------------- actions

@app.post("/api/students/{student_id}/outreach")
def outreach_action(student_id: int, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    msg = outreach.send_intro(db, s)
    return {"message": msg.to_dict(), "student": s.to_dict()}


@app.post("/api/students/{student_id}/reply")
def reply_action(student_id: int, payload: schemas.ReplyIn, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    if not payload.body.strip():
        raise HTTPException(400, "Empty message")
    return outreach.handle_inbound(db, s, payload.body.strip())


@app.post("/api/students/{student_id}/email")
def email_action(student_id: int, payload: schemas.EmailIn, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    msg = email_engine.send_email(db, s, payload.template)
    return {"message": msg.to_dict(), "student": s.to_dict()}


@app.post("/api/bulk-outreach")
def bulk_outreach(payload: schemas.BulkOutreachIn, db: Session = Depends(get_db)):
    results = []
    for sid in payload.student_ids:
        s = db.get(models.Student, sid)
        if not s:
            results.append({"student_id": sid, "status": "not_found"})
            continue
        if not s.phone:
            results.append({"student_id": sid, "status": "no_phone"})
            continue
        try:
            msg = outreach.send_intro(db, s)
            results.append({"student_id": sid, "status": "sent", "message_id": msg.id})
        except Exception as exc:
            results.append({"student_id": sid, "status": "error", "detail": str(exc)})
    sent = sum(1 for r in results if r["status"] == "sent")
    return {"total": len(payload.student_ids), "sent": sent, "results": results}


@app.post("/api/bulk-media")
def bulk_media(payload: schemas.BulkMediaIn, db: Session = Depends(get_db)):
    from .channels import whatsapp as wa_channel
    results = []
    for sid in payload.student_ids:
        s = db.get(models.Student, sid)
        if not s:
            results.append({"student_id": sid, "status": "not_found"})
            continue
        if not s.phone:
            results.append({"student_id": sid, "status": "no_phone"})
            continue
        try:
            r = wa_channel.send_media(s.phone, payload.media_url, payload.caption, payload.media_type)
            if r.ok:
                msg = models.Message(
                    student_id=s.id, channel=models.WHATSAPP, direction=models.OUTBOUND,
                    body=f"[{payload.media_type}] {payload.caption or payload.media_url}",
                    kind="media", simulated=0,
                )
                db.add(msg)
                s.last_outbound_at = models.utcnow()
                s.last_activity_at = models.utcnow()
                db.commit()
                results.append({"student_id": sid, "status": "sent"})
            else:
                results.append({"student_id": sid, "status": "error", "detail": r.detail})
        except Exception as exc:
            results.append({"student_id": sid, "status": "error", "detail": str(exc)})
    sent = sum(1 for r in results if r["status"] == "sent")
    return {"total": len(payload.student_ids), "sent": sent, "results": results}


# ------------------------------------------------------------------ campaigns

@app.get("/api/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    camps = db.query(models.Campaign).order_by(models.Campaign.created_at.desc()).all()
    return [c.to_dict() for c in camps]


@app.post("/api/campaigns", status_code=201)
def create_campaign(payload: schemas.CampaignCreate, db: Session = Depends(get_db)):
    camp = models.Campaign(
        name=payload.name, course=payload.course, intro_message=payload.intro_message,
        media_type=payload.media_type, media_url=payload.media_url, media_caption=payload.media_caption,
    )
    db.add(camp)
    db.commit()
    db.refresh(camp)

    added = 0
    if payload.phones.strip():
        for line in payload.phones.strip().split("\n"):
            phone = line.strip().replace(" ", "").replace("-", "")
            if not phone:
                continue
            if len(phone) == 10 and phone[0] in "6789":
                phone = f"91{phone}"
            existing = db.query(models.Student).filter(
                models.Student.phone.contains(phone[-10:])
            ).first()
            if existing:
                existing.campaign_id = camp.id
                if payload.course and not existing.interests:
                    existing.interests = payload.course
            else:
                s = models.Student(
                    name=f"Student",
                    phone=phone,
                    interests=payload.course,
                    campaign_id=camp.id,
                )
                db.add(s)
            added += 1
        db.commit()

    return {**camp.to_dict(), "students_added": added}


@app.post("/api/campaigns/{campaign_id}/launch")
async def launch_campaign(campaign_id: int, db: Session = Depends(get_db)):
    camp = db.get(models.Campaign, campaign_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")

    student_ids = [s.id for s in camp.students if s.phone and not s.last_outbound_at]
    if not student_ids:
        raise HTTPException(400, "No students to send to")

    camp.status = "sending"
    db.commit()

    job = send_queue.CampaignJob(
        campaign_id=campaign_id,
        student_ids=student_ids,
        intro_message=camp.intro_message,
        media_type=camp.media_type or "",
        media_url=camp.media_url or "",
        media_caption=camp.media_caption or "",
        template_name=send_queue.DEFAULT_TEMPLATE,
    )
    await send_queue.enqueue(job)

    return {
        "status": "queued",
        "total": len(student_ids),
        "message": f"Sending to {len(student_ids)} students via Fast2SMS Official API (3-5s per msg)",
    }


@app.get("/api/campaigns/{campaign_id}/send-status")
def campaign_send_status(campaign_id: int):
    job = send_queue.get_job(campaign_id)
    if not job:
        return {"status": "not_found"}
    return {"campaign_id": job.campaign_id, "sent": job.sent, "failed": job.failed,
            "total": job.total, "status": job.status}


@app.post("/api/campaigns/{campaign_id}/relaunch")
async def relaunch_campaign(campaign_id: int, db: Session = Depends(get_db)):
    camp = db.get(models.Campaign, campaign_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")

    resend_ids = []
    for s in camp.students:
        if not s.phone:
            continue
        if s.last_inbound_at:
            continue
        s.last_outbound_at = None
        db.query(models.Message).filter(
            models.Message.student_id == s.id,
            models.Message.direction == models.OUTBOUND,
        ).delete()
        s.engagement_score = 0
        resend_ids.append(s.id)

    db.commit()

    if not resend_ids:
        return {"status": "nothing_to_resend", "total": 0}

    camp.status = "sending"
    db.commit()

    job = send_queue.CampaignJob(
        campaign_id=campaign_id,
        student_ids=resend_ids,
        intro_message=camp.intro_message,
        media_type=camp.media_type or "",
        media_url=camp.media_url or "",
        media_caption=camp.media_caption or "",
        template_name=send_queue.DEFAULT_TEMPLATE,
    )
    await send_queue.enqueue(job)

    return {
        "status": "queued",
        "resend_count": len(resend_ids),
        "skipped_replied": len(camp.students) - len(resend_ids),
        "message": f"Re-sending to {len(resend_ids)} students via Fast2SMS Official API",
    }


@app.get("/api/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    camp = db.get(models.Campaign, campaign_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")
    return camp.to_dict()


@app.get("/api/campaigns/{campaign_id}/students")
def get_campaign_students(
    campaign_id: int, db: Session = Depends(get_db),
    page: int = Query(1, ge=1), per_page: int = Query(30, ge=1, le=100),
):
    camp = db.get(models.Campaign, campaign_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")
    q = db.query(models.Student).filter(models.Student.campaign_id == campaign_id)
    total = q.count()
    students = (q.order_by(models.Student.engagement_score.desc())
                .offset((page - 1) * per_page).limit(per_page).all())
    return {
        "students": [s.to_dict() for s in students],
        "total": total, "page": page, "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
    }


# -------------------------------------------------------------- counselor forward

COUNSELOR_PHONE = "919981375446"

@app.post("/api/students/{student_id}/forward-to-counselor")
def forward_to_counselor(student_id: int, db: Session = Depends(get_db)):
    s = _get_student(db, student_id)
    from .channels import whatsapp as wa_channel

    msgs = s.messages[-10:]
    chat_lines = []
    for m in msgs:
        who = "Student" if m.direction == models.INBOUND else "Arya"
        chat_lines.append(f"{who}: {m.body[:100]}")
    chat_summary = "\n".join(chat_lines[-6:])

    text = (
        f"🔥 *HOT Lead Alert — ABS Foundation*\n\n"
        f"👤 *Name:* {s.name}\n"
        f"📱 *Phone:* {s.phone}\n"
        f"📚 *Course:* {s.interests or 'Not specified'}\n"
        f"🎯 *Goal:* {s.goals or 'Not captured yet'}\n\n"
        f"💬 *Chat Summary:*\n{chat_summary}\n\n"
        f"📊 Score: {s.engagement_score} | "
        f"Msgs: {len(s.messages)} | "
        f"Category: {s.category.upper()}"
    )

    result = wa_channel.send(COUNSELOR_PHONE, text)
    return {"sent": result.ok, "detail": result.detail if not result.ok else "Forwarded to counselor"}


@app.post("/api/monitor/inactivity")
def run_inactivity(db: Session = Depends(get_db)):
    return inactivity.sweep(db)


@app.post("/api/recategorize")
def recategorize(db: Session = Depends(get_db)):
    students = db.query(models.Student).all()
    for s in students:
        recompute(s)
    db.commit()
    return {"updated": len(students)}


@app.get("/api/whatsapp-status")
def whatsapp_status():
    return {
        "connected": True,
        "status": "Fast2SMS Official API",
        "api": "Fast2SMS WhatsApp Business API",
        "daily_limit": "100k messages/day",
        "ban_risk": "none",
    }


@app.get("/health")
def health():
    return {"status": "alive", "api": "Fast2SMS Official WhatsApp API"}


@app.post("/api/test-template-send")
def test_template_send(db: Session = Depends(get_db)):
    from .channels import whatsapp as wa
    try:
        s = db.query(models.Student).filter(models.Student.last_outbound_at.is_(None)).first()
        if not s:
            return {"error": "no unsent student"}
        course = s.interests or "CMA Inter"
        result = wa.send_template(s.phone, send_queue.DEFAULT_TEMPLATE, params=[course])
        if result.ok:
            s.last_outbound_at = models.utcnow()
            s.last_activity_at = models.utcnow()
            msg = models.Message(
                student_id=s.id, channel=models.WHATSAPP,
                direction=models.OUTBOUND,
                body=f"[Template: {send_queue.DEFAULT_TEMPLATE}] {course} outreach",
                kind="intro", simulated=0,
            )
            db.add(msg)
            db.commit()
        return {"student": s.name, "phone": s.phone, "ok": result.ok, "detail": result.detail,
                "template": send_queue.DEFAULT_TEMPLATE}
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/seed")
def seed_endpoint(reset: bool = False, db: Session = Depends(get_db)):
    added = seed_module.seed(reset=reset)
    return {"added": added, "reset": reset}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
