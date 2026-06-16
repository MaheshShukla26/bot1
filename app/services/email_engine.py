"""Email Engine: send PDFs, roadmaps and course details."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models
from ..config import settings
from . import messaging

TEMPLATES = {
    "roadmap": (
        "Subject: Your personalized learning roadmap\n\n"
        "Hi {name},\n\n"
        "As promised, here's a step-by-step roadmap toward {goal}. It breaks the "
        "journey into 3 phases with weekly milestones.\n"
        "\U0001f4ce roadmap.pdf (attached)\n\n"
        "Reply with any questions — happy to help!\n— Team {institute}"
    ),
    "course_details": (
        "Subject: Course details & next batch\n\n"
        "Hi {name},\n\n"
        "Here are the full details for the track we discussed, including syllabus, "
        "schedule and mentor profiles.\n"
        "\U0001f4ce course-details.pdf (attached)\n\n"
        "Want to join the next demo class? Just reply 'demo'.\n— Team {institute}"
    ),
    "brochure": (
        "Subject: {institute} brochure\n\n"
        "Hi {name},\n\n"
        "Sharing our brochure with all programs, success stories and fee options.\n"
        "\U0001f4ce brochure.pdf (attached)\n\n"
        "— Team {institute}"
    ),
}


def send_email(db: Session, student: models.Student, template: str) -> models.Message:
    tpl = TEMPLATES.get(template, TEMPLATES["course_details"])
    body = tpl.format(
        name=(student.name or "there").split()[0],
        goal=student.goals or "your goal",
        institute=settings.institute_name,
    )
    return messaging.record_outbound(db, student, models.EMAIL, body, kind=f"email:{template}")
