"""教师、课时包、预约与消课的数据模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AvailabilityRule(BaseModel):
    weekday: int = Field(ge=0, le=6, description="星期一为 0，星期日为 6")
    start: str
    end: str


class Teacher(BaseModel):
    name: str
    course: str
    availability: list[AvailabilityRule]


class Student(BaseModel):
    student_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    default_course: str


class Package(BaseModel):
    package_id: str
    student_id: str
    course: str
    purchased_minutes: int
    used_minutes: int
    status: Literal["active", "closed"] = "active"


class Booking(BaseModel):
    booking_id: str
    student_id: str
    package_id: str
    course: str
    date: str
    start: str
    end: str
    duration_min: int
    status: Literal["booked", "cancelled", "completed"]
    created_at: str
    updated_at: str


class LessonRecord(BaseModel):
    record_id: str
    booking_id: str
    student_id: str
    actual_minutes: int
    completed_at: str


class BusinessState(BaseModel):
    teacher: Teacher
    students: list[Student]
    packages: list[Package]
    bookings: list[Booking]
    lesson_records: list[LessonRecord]
    state_rev: int = 0
