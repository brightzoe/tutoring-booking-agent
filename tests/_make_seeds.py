"""种子与运行时 JSON 文件。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _dump(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def build_business(history: bool) -> dict:
    first_date = "2026-12-24" if history else "2026-12-30"
    return {
        "teacher": {
            "name": "林老师",
            "course": "数学",
            "availability": [
                {"weekday": 2, "start": "18:00", "end": "21:00"},
                {"weekday": 3, "start": "18:00", "end": "21:00"},
            ],
        },
        "students": [
            {
                "student_id": "stu_wang",
                "name": "王同学",
                "aliases": ["小王", "王子涵"],
                "default_course": "数学",
            },
            {
                "student_id": "stu_li",
                "name": "李同学",
                "aliases": ["小李", "李思远"],
                "default_course": "数学",
            },
        ],
        "packages": [
            {
                "package_id": "P001",
                "student_id": "stu_wang",
                "course": "数学",
                "purchased_minutes": 600,
                "used_minutes": 60,
                "status": "active",
            },
            {
                "package_id": "P002",
                "student_id": "stu_li",
                "course": "数学",
                "purchased_minutes": 240,
                "used_minutes": 60,
                "status": "active",
            },
        ],
        "bookings": [
            {
                "booking_id": "B001",
                "student_id": "stu_wang",
                "package_id": "P001",
                "course": "数学",
                "date": first_date,
                "start": "18:00",
                "end": "19:00",
                "duration_min": 60,
                "status": "booked",
                "created_at": "2026-12-20T10:00:00",
                "updated_at": "2026-12-20T10:00:00",
            },
            {
                "booking_id": "B002",
                "student_id": "stu_li",
                "package_id": "P002",
                "course": "数学",
                "date": "2026-12-30",
                "start": "19:00",
                "end": "20:00",
                "duration_min": 60,
                "status": "booked",
                "created_at": "2026-12-20T10:05:00",
                "updated_at": "2026-12-20T10:05:00",
            },
            {
                "booking_id": "B003",
                "student_id": "stu_li",
                "package_id": "P002",
                "course": "数学",
                "date": "2026-12-31",
                "start": "18:00",
                "end": "19:00",
                "duration_min": 60,
                "status": "booked",
                "created_at": "2026-12-20T10:10:00",
                "updated_at": "2026-12-20T10:10:00",
            },
            {
                "booking_id": "B004",
                "student_id": "stu_wang",
                "package_id": "P001",
                "course": "数学",
                "date": "2026-12-24",
                "start": "19:00",
                "end": "20:00",
                "duration_min": 60,
                "status": "completed",
                "created_at": "2026-12-20T10:15:00",
                "updated_at": "2026-12-24T20:00:00",
            },
        ],
        "lesson_records": [
            {
                "record_id": "LR001",
                "booking_id": "B004",
                "student_id": "stu_wang",
                "actual_minutes": 60,
                "completed_at": "2026-12-24T20:00:00",
            }
        ],
        "state_rev": 0,
    }


def main() -> None:
    prefs = [
        {"student_id": "stu_wang", "key": "default_duration", "value": 60},
        {"student_id": "stu_wang", "key": "preferred_start", "value": "19:00"},
    ]
    _dump(ROOT / "data" / "seed_demo.json", {"business": build_business(False), "preferences": prefs})
    _dump(
        ROOT / "data" / "seed_lesson_history.json",
        {"business": build_business(True), "preferences": prefs},
    )


if __name__ == "__main__":
    main()
