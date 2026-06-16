"""Boti — AI student outreach & lead-conversion engine (FastAPI)."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from . import models, schemas, seed as seed_module
from .config import settings
from .database import get_db, init_db
from .services import email_engine, inactivity, outreach
from .services.categorize import recompute

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Boti", description="AI student outreach & lead-conversion engine")

STATIC_DIR = Path(__file__).parent / "static"

# Ensure tables exist as soon as the app module is imported, so the app works
# under any launch path (uvicorn, TestClient, etc.).
init_db()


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
    students = db.query(models.Student).all()
    by_cat = {models.HOT: 0, models.WARM: 0, models.COLD: 0, models.NEW: 0}
    for s in students:
        by_cat[s.category] = by_cat.get(s.category, 0) + 1

    total = len(students)
    contacted = sum(1 for s in students if s.last_outbound_at is not None)
    replied = sum(1 for s in students if s.last_inbound_at is not None)

    msgs = db.query(models.Message).all()
    by_channel: dict[str, int] = {}
    for m in msgs:
        by_channel[m.channel] = by_channel.get(m.channel, 0) + 1

    reply_rate = round(100 * replied / contacted, 1) if contacted else 0.0
    # "Conversion" here = share of contacted leads that turned Hot.
    conversion = round(100 * by_cat[models.HOT] / contacted, 1) if contacted else 0.0

    return {
        "total_students": total,
        "contacted": contacted,
        "replied": replied,
        "reply_rate": reply_rate,
        "conversion_rate": conversion,
        "by_category": by_cat,
        "messages_by_channel": by_channel,
        "total_messages": len(msgs),
        "ai_enabled": settings.ai_enabled,
        "channel_mode": settings.channel_mode,
        "institute_name": settings.institute_name,
    }


# -------------------------------------------------------------------- students

@app.get("/api/students")
def list_students(db: Session = Depends(get_db)):
    students = db.query(models.Student).order_by(models.Student.engagement_score.desc()).all()
    return [s.to_dict() for s in students]


@app.post("/api/students", status_code=201)
def create_student(payload: schemas.StudentCreate, db: Session = Depends(get_db)):
    s = models.Student(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return s.to_dict()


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


@app.post("/api/seed")
def seed_endpoint(reset: bool = False, db: Session = Depends(get_db)):
    added = seed_module.seed(reset=reset)
    return {"added": added, "reset": reset}


# Static assets (js/css) served under /static.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
