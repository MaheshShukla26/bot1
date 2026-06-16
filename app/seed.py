"""Seed sample students into the Student Database."""
from __future__ import annotations

from .database import SessionLocal
from . import models

SAMPLE = [
    {"name": "Aarav Sharma", "phone": "+919800000001", "email": "aarav@example.com",
     "interests": "JEE / Engineering entrance", "goals": ""},
    {"name": "Diya Patel", "phone": "+919800000002", "email": "diya@example.com",
     "interests": "NEET / Medical", "goals": ""},
    {"name": "Rohan Mehta", "phone": "+919800000003", "email": "rohan@example.com",
     "interests": "Data Science & Python", "goals": ""},
    {"name": "Sara Khan", "phone": "+919800000004", "email": "sara@example.com",
     "interests": "Spoken English / IELTS", "goals": ""},
    {"name": "Vikram Reddy", "phone": "+919800000005", "email": "vikram@example.com",
     "interests": "UPSC Civil Services", "goals": ""},
]


def seed(reset: bool = False) -> int:
    db = SessionLocal()
    try:
        if reset:
            db.query(models.Message).delete()
            db.query(models.Student).delete()
            db.commit()
        added = 0
        for row in SAMPLE:
            exists = db.query(models.Student).filter_by(phone=row["phone"]).first()
            if exists:
                continue
            db.add(models.Student(**row))
            added += 1
        db.commit()
        return added
    finally:
        db.close()


if __name__ == "__main__":
    from .database import init_db

    init_db()
    n = seed()
    print(f"Seeded {n} students.")
