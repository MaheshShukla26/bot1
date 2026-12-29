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


class BulkOutreachIn(BaseModel):
    student_ids: list[int]


class BulkMediaIn(BaseModel):
    student_ids: list[int]
    media_url: str
    caption: str = ""
    media_type: str = "image"  # "image" or "video"


class CampaignCreate(BaseModel):
    name: str
    course: str = ""
    intro_message: str = ""
    media_type: str = ""  # "", "image", "video"
    media_url: str = ""
    media_caption: str = ""
    phones: str = ""  # newline-separated phone numbers


class CampaignLaunch(BaseModel):
    campaign_id: int
