"""Pydantic request schemas."""
from __future__ import annotations

from pydantic import BaseModel


class StudentCreate(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    interests: str = ""
    goals: str = ""


class ReplyIn(BaseModel):
    body: str


class EmailIn(BaseModel):
    # One of: "roadmap", "course_details", "brochure"
    template: str = "course_details"
