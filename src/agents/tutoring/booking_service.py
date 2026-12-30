"""预约、改期、取消与课时台账的确定性业务规则。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from agents.tutoring.models import (
    Booking,
    BusinessState,
    LessonRecord,
    Package,
    Student,
)
from agents.tutoring.storage import RuntimeStore


def hhmm(value: str) -> time:
    return time.fromisoformat(value)


def is_overlap(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> bool:
    return start_a < end_b and start_b < end_a


def has_teacher_conflict(
    start: datetime,
    end: datetime,
    existing_bookings: list[Booking],
    exclude_booking_id: str | None = None,
) -> bool:
    for booking in existing_bookings:
        if booking.status != "booked":
            continue
        if exclude_booking_id and booking.booking_id == exclude_booking_id:
            continue
        b_start = datetime.combine(date.fromisoformat(booking.date), hhmm(booking.start))
        b_end = datetime.combine(date.fromisoformat(booking.date), hhmm(booking.end))
        if is_overlap(start, end, b_start, b_end):
            return True
    return False


class BookingService:
    def __init__(self, store: RuntimeStore, now: datetime) -> None:
        self.store = store
        self.now = now

    def _state(self) -> BusinessState:
        return self.store.load_state()

    def _error(self, code: str, message: str) -> dict:
        return {"ok": False, "code": code, "message": message}

    def _student(self, state: BusinessState, student_id: str) -> Student | None:
        return next((s for s in state.students if s.student_id == student_id), None)

    def _package(self, state: BusinessState, student_id: str) -> Package:
        packages = [
            p for p in state.packages
            if p.student_id == student_id and p.status == "active"
        ]
        if not packages:
            raise LookupError("PACKAGE_NOT_FOUND")
        if len(packages) > 1:
            raise LookupError("PACKAGE_AMBIGUOUS")
        return packages[0]

    def _balance_for(
        self,
        state: BusinessState,
        student_id: str,
        lesson_minutes: int | None = None,
    ) -> dict:
        package = self._package(state, student_id)
        reserved = sum(
            b.duration_min for b in state.bookings
            if b.package_id == package.package_id and b.status == "booked"
        )
        available = package.purchased_minutes - package.used_minutes - reserved
        data: dict[str, Any] = {
            "student_id": student_id,
            "package_id": package.package_id,
            "course": package.course,
            "purchased_minutes": package.purchased_minutes,
            "used_minutes": package.used_minutes,
            "reserved_minutes": reserved,
            "available_minutes": available,
        }
        if lesson_minutes is not None:
            data["lesson_minutes"] = lesson_minutes
            data["bookable_sessions"] = available // lesson_minutes
        return data

    def _booking_view(self, booking: Booking) -> dict:
        return booking.model_dump()

    def _parse_interval(self, date_text: str, start_text: str) -> datetime:
        return datetime.combine(date.fromisoformat(date_text), hhmm(start_text))

    def _check_availability(self, state: BusinessState, start: datetime, end: datetime) -> bool:
        if end.date() != start.date():
            return False
        for rule in state.teacher.availability:
            if rule.weekday != start.weekday():
                continue
            if start.time() >= hhmm(rule.start) and end.time() <= hhmm(rule.end):
                return True
        return False

    def _common_slot_checks(
        self,
        state: BusinessState,
        date_text: str,
        start_text: str,
        duration_min: int,
    ) -> tuple[datetime, datetime] | dict:
        try:
            start = self._parse_interval(date_text, start_text)
        except ValueError:
            return self._error("INVALID_TIME", "日期或开始时间格式不正确")
        if not isinstance(duration_min, int) or isinstance(duration_min, bool) or duration_min <= 0:
            return self._error("INVALID_DURATION", "时长必须是正整数分钟")
        end = start + timedelta(minutes=duration_min)
        if start < self.now:
            return self._error("INVALID_TIME", "预约开始时间不得早于当前时间")
        if not self._check_availability(state, start, end):
            return self._error("OUTSIDE_AVAILABILITY", "该时段不在教师可授课时间内")
        return start, end

    def normalize_arguments(self, action: str, args: dict) -> dict:
        if action == "create_booking":
            return {
                "student_id": str(args.get("student_id", "")),
                "date": str(args.get("date", "")),
                "start": str(args.get("start", "")),
                "duration_min": args.get("duration_min"),
            }
        if action == "reschedule_booking":
            return {
                "booking_id": str(args.get("booking_id", "")).upper(),
                "new_date": str(args.get("new_date", "")),
                "new_start": str(args.get("new_start", "")),
            }
        if action == "cancel_booking":
            return {"booking_id": str(args.get("booking_id", "")).upper()}
        if action == "complete_lesson":
            return {
                "booking_id": str(args.get("booking_id", "")).upper(),
                "actual_minutes": args.get("actual_minutes"),
            }
        return dict(args)

    def preview_write(self, action: str, args: dict) -> dict:
        state = self._state()
        normalized = self.normalize_arguments(action, args)
        if action == "create_booking":
            return self._preview_create(state, normalized)
        if action == "reschedule_booking":
            return self._preview_reschedule(state, normalized)
        if action == "cancel_booking":
            return self._preview_cancel(state, normalized)
        if action == "complete_lesson":
            return self._preview_complete(state, normalized)
        return self._error("UNKNOWN_ACTION", f"未知写操作：{action}")

    def commit_write(self, action: str, normalized: dict, expected_rev: int) -> dict:
        state = self._state()
        if state.state_rev != expected_rev:
            return self._error("STALE_OPERATION", "业务状态已变化，请重新查询并预演")
        preview = self.preview_write(action, normalized)
        if not preview.get("ok"):
            return preview
        updated = state.model_copy(deep=True)
        try:
            if action == "create_booking":
                result = self._commit_create(updated, normalized, preview)
            elif action == "reschedule_booking":
                result = self._commit_reschedule(updated, normalized)
            elif action == "cancel_booking":
                result = self._commit_cancel(updated, normalized)
            elif action == "complete_lesson":
                result = self._commit_complete(updated, normalized)
            else:
                return self._error("UNKNOWN_ACTION", f"未知写操作：{action}")
        except (LookupError, ValueError) as exc:
            return self._error(str(exc), f"提交校验失败：{exc}")
        if not result.get("ok"):
            return result
        updated.state_rev += 1
        self.store.save_state(updated)
        result["state_rev"] = updated.state_rev
        return result

    # ---------- create ----------

    def _preview_create(self, state: BusinessState, args: dict) -> dict:
        student = self._student(state, args["student_id"])
        if not student:
            return self._error("STUDENT_NOT_FOUND", "找不到该学生")
        try:
            package = self._package(state, student.student_id)
        except LookupError as exc:
            code = str(exc)
            return self._error(code, "该学生没有唯一有效课时包")
        checked = self._common_slot_checks(
            state, args["date"], args["start"], args["duration_min"]
        )
        if isinstance(checked, dict):
            return checked
        start, end = checked
        if has_teacher_conflict(start, end, state.bookings):
            return self._error("TIME_CONFLICT", "该时段与教师已有预约冲突")
        balance = self._balance_for(state, student.student_id)
        if balance["available_minutes"] < args["duration_min"]:
            return self._error("INSUFFICIENT_BALANCE", "剩余可用课时不足")
        after = {
            "reserved_minutes": balance["reserved_minutes"] + args["duration_min"],
            "available_minutes": balance["available_minutes"] - args["duration_min"],
        }
        return {
            "ok": True,
            "status": "pending_confirmation",
            "action": "create_booking",
            "normalized_arguments": args,
            "summary": (
                f"为{student.name}预约 {args['date']} {args['start']}-{end.strftime('%H:%M')}，"
                f"{args['duration_min']} 分钟；冻结 {args['duration_min']} 分钟，"
                f"可用 {balance['available_minutes']}→{after['available_minutes']} 分钟"
            ),
            "preview": {
                "student": {"student_id": student.student_id, "name": student.name},
                "package_id": package.package_id,
                "course": package.course,
                "date": args["date"],
                "start": args["start"],
                "end": end.strftime("%H:%M"),
                "duration_min": args["duration_min"],
                "balance_before": balance,
                "balance_after": after,
            },
        }

    def _commit_create(self, state: BusinessState, args: dict, preview: dict) -> dict:
        ids = [int(b.booking_id[1:]) for b in state.bookings if b.booking_id.startswith("B") and b.booking_id[1:].isdigit()]
        booking_id = f"B{max(ids, default=0) + 1:03d}"
        booking = Booking(
            booking_id=booking_id,
            student_id=args["student_id"],
            package_id=preview["preview"]["package_id"],
            course=state.teacher.course,
            date=args["date"],
            start=args["start"],
            end=preview["preview"]["end"],
            duration_min=args["duration_min"],
            status="booked",
            created_at=self.now.isoformat(),
            updated_at=self.now.isoformat(),
        )
        state.bookings.append(booking)
        return {
            "ok": True,
            "status": "committed",
            "action": "create_booking",
            "message": "预约已创建并回读",
            "booking": booking.model_dump(),
            "balance": self._balance_for(state, args["student_id"]),
        }

    # ---------- reschedule ----------

    def _preview_reschedule(self, state: BusinessState, args: dict) -> dict:
        booking = next((b for b in state.bookings if b.booking_id == args["booking_id"]), None)
        if not booking:
            return self._error("BOOKING_NOT_FOUND", "找不到该预约")
        if booking.status != "booked":
            return self._error("INVALID_STATUS", "只有待上预约可以改期")
        checked = self._common_slot_checks(
            state, args["new_date"], args["new_start"], booking.duration_min
        )
        if isinstance(checked, dict):
            return checked
        start, end = checked
        if has_teacher_conflict(start, end, state.bookings, exclude_booking_id=booking.booking_id):
            return self._error("TIME_CONFLICT", "目标时段与教师已有预约冲突")
        student = self._student(state, booking.student_id)
        return {
            "ok": True,
            "status": "pending_confirmation",
            "action": "reschedule_booking",
            "normalized_arguments": args,
            "summary": (
                f"将{student.name if student else booking.student_id}的 {booking.booking_id} "
                f"从 {booking.date} {booking.start}-{booking.end} 改到 "
                f"{args['new_date']} {args['new_start']}-{end.strftime('%H:%M')}"
            ),
            "preview": {
                "booking": booking.model_dump(),
                "new": {
                    "date": args["new_date"],
                    "start": args["new_start"],
                    "end": end.strftime("%H:%M"),
                },
                "reserved_minutes": booking.duration_min,
            },
        }

    def _find_booking(self, state: BusinessState, booking_id: str) -> Booking:
        booking = next((b for b in state.bookings if b.booking_id == booking_id), None)
        if booking is None:
            raise LookupError("BOOKING_NOT_FOUND")
        return booking

    def _find_package(self, state: BusinessState, package_id: str) -> Package:
        package = next((p for p in state.packages if p.package_id == package_id), None)
        if package is None:
            raise LookupError("PACKAGE_NOT_FOUND")
        return package

    def _commit_reschedule(self, state: BusinessState, args: dict) -> dict:
        booking = self._find_booking(state, args["booking_id"])
        end = (
            datetime.combine(date.fromisoformat(args["new_date"]), hhmm(args["new_start"]))
            + timedelta(minutes=booking.duration_min)
        )
        booking.date = args["new_date"]
        booking.start = args["new_start"]
        booking.end = end.strftime("%H:%M")
        booking.updated_at = self.now.isoformat()
        return {
            "ok": True,
            "status": "committed",
            "action": "reschedule_booking",
            "message": "预约已改期并回读",
            "booking": booking.model_dump(),
            "balance": self._balance_for(state, booking.student_id),
        }

    # ---------- cancel ----------

    def _preview_cancel(self, state: BusinessState, args: dict) -> dict:
        booking = next((b for b in state.bookings if b.booking_id == args["booking_id"]), None)
        if not booking:
            return self._error("BOOKING_NOT_FOUND", "找不到该预约")
        if booking.status != "booked":
            return self._error("INVALID_STATUS", "只有待上预约可以取消")
        student = self._student(state, booking.student_id)
        before = self._balance_for(state, booking.student_id)
        after = {
            "reserved_minutes": before["reserved_minutes"] - booking.duration_min,
            "available_minutes": before["available_minutes"] + booking.duration_min,
            "used_minutes": before["used_minutes"],
        }
        return {
            "ok": True,
            "status": "pending_confirmation",
            "action": "cancel_booking",
            "normalized_arguments": args,
            "summary": (
                f"取消{student.name if student else booking.student_id}的 {booking.booking_id} "
                f"{booking.date} {booking.start}-{booking.end}；释放冻结 {booking.duration_min} 分钟，"
                f"可用 {before['available_minutes']}→{after['available_minutes']} 分钟"
            ),
            "preview": {"booking": booking.model_dump(), "balance_before": before, "balance_after": after},
        }

    def _commit_cancel(self, state: BusinessState, args: dict) -> dict:
        booking = self._find_booking(state, args["booking_id"])
        booking.status = "cancelled"
        booking.updated_at = self.now.isoformat()
        return {
            "ok": True,
            "status": "committed",
            "action": "cancel_booking",
            "message": "预约已取消并回读",
            "booking": booking.model_dump(),
            "balance": self._balance_for(state, booking.student_id),
        }

    # ---------- complete ----------

    def _preview_complete(self, state: BusinessState, args: dict) -> dict:
        booking = next((b for b in state.bookings if b.booking_id == args["booking_id"]), None)
        if not booking:
            return self._error("BOOKING_NOT_FOUND", "找不到该预约")
        if booking.status != "booked":
            return self._error("INVALID_STATUS", "只有待上预约可以消课")
        actual = args["actual_minutes"]
        if not isinstance(actual, int) or isinstance(actual, bool) or actual <= 0:
            return self._error("INVALID_DURATION", "实际分钟必须是正整数")
        booking_end = datetime.combine(date.fromisoformat(booking.date), hhmm(booking.end))
        if booking_end > self.now:
            return self._error("LESSON_NOT_ENDED", "课程尚未结束，不能完成消课")
        package = self._find_package(state, booking.package_id)
        before = self._balance_for(state, booking.student_id)
        reserved_after = before["reserved_minutes"] - booking.duration_min
        used_after = package.used_minutes + actual
        available_after = package.purchased_minutes - used_after - reserved_after
        if available_after < 0:
            return self._error("INSUFFICIENT_BALANCE", "实际课时超过剩余可用课时")
        student = self._student(state, booking.student_id)
        fields = {
            "reserved_before_minutes": before["reserved_minutes"],
            "released_reserved_minutes": booking.duration_min,
            "actual_deducted_minutes": actual,
            "available_change_minutes": available_after - before["available_minutes"],
            "reserved_after_minutes": reserved_after,
            "used_before_minutes": package.used_minutes,
            "used_after_minutes": used_after,
            "available_before_minutes": before["available_minutes"],
            "available_after_minutes": available_after,
        }
        return {
            "ok": True,
            "status": "pending_confirmation",
            "action": "complete_lesson",
            "normalized_arguments": args,
            "summary": (
                f"{student.name if student else booking.student_id}的 {booking.booking_id} 实际 {actual} 分钟；"
                f"释放冻结 {booking.duration_min}，实扣 {actual}，"
                f"可用 {before['available_minutes']}→{available_after} 分钟"
            ),
            "preview": {
                "booking": booking.model_dump(),
                **fields,
            },
        }

    def _commit_complete(self, state: BusinessState, args: dict) -> dict:
        booking = self._find_booking(state, args["booking_id"])
        package = self._find_package(state, booking.package_id)
        ids = [
            int(r.record_id[2:]) for r in state.lesson_records
            if r.record_id.startswith("LR") and r.record_id[2:].isdigit()
        ]
        record = LessonRecord(
            record_id=f"LR{max(ids, default=0) + 1:03d}",
            booking_id=booking.booking_id,
            student_id=booking.student_id,
            actual_minutes=args["actual_minutes"],
            completed_at=self.now.isoformat(),
        )
        package.used_minutes += args["actual_minutes"]
        booking.status = "completed"
        booking.updated_at = self.now.isoformat()
        state.lesson_records.append(record)
        balance = self._balance_for(state, booking.student_id)
        return {
            "ok": True,
            "status": "committed",
            "action": "complete_lesson",
            "message": "消课已记录并回读",
            "booking": booking.model_dump(),
            "lesson_record": record.model_dump(),
            "released_reserved_minutes": booking.duration_min,
            "actual_deducted_minutes": args["actual_minutes"],
            "balance": balance,
        }

    # ---------- reads ----------

    def find_bookings(
        self,
        student_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        status: str | None = None,
    ) -> dict:
        state = self._state()
        if student_id and not self._student(state, student_id):
            return self._error("STUDENT_NOT_FOUND", "找不到该学生")
        try:
            d_from = date.fromisoformat(date_from) if date_from else None
            d_to = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            return self._error("INVALID_DATE", "日期格式应为 YYYY-MM-DD")
        if status and status not in {"booked", "cancelled", "completed"}:
            return self._error("INVALID_STATUS", "状态应为 booked、cancelled 或 completed")
        rows = []
        for b in state.bookings:
            if student_id and b.student_id != student_id:
                continue
            if status and b.status != status:
                continue
            b_date = date.fromisoformat(b.date)
            if d_from and b_date < d_from:
                continue
            if d_to and b_date > d_to:
                continue
            rows.append(self._booking_view(b))
        data: dict[str, Any] = {"ok": True, "bookings": rows}
        if student_id:
            try:
                data["balance"] = self._balance_for(state, student_id)
            except LookupError as exc:
                return self._error(str(exc), "该学生没有有效课时包")
        return data

    def find_available_slots(
        self,
        date_from: str,
        date_to: str | None = None,
        duration_min: int = 60,
        earliest: str | None = None,
        latest: str | None = None,
        max_results: int = 3,
    ) -> dict:
        state = self._state()
        if not isinstance(duration_min, int) or isinstance(duration_min, bool) or duration_min <= 0:
            return self._error("INVALID_DURATION", "时长必须是正整数分钟")
        try:
            start_date = date.fromisoformat(date_from)
            end_date = date.fromisoformat(date_to) if date_to else start_date
            earliest_t = hhmm(earliest) if earliest else None
            latest_t = hhmm(latest) if latest else None
        except ValueError:
            return self._error("INVALID_DATE", "日期或时间格式不正确")
        if end_date < start_date or (end_date - start_date).days > 13:
            return self._error("INVALID_DATE", "查询日期范围不合法")
        slots = []
        day = start_date
        while day <= end_date and len(slots) < max_results:
            for rule in state.teacher.availability:
                if rule.weekday != day.weekday():
                    continue
                lower = max(hhmm(rule.start), earliest_t) if earliest_t else hhmm(rule.start)
                upper = min(hhmm(rule.end), latest_t) if latest_t else hhmm(rule.end)
                cursor = datetime.combine(day, lower)
                limit = datetime.combine(day, upper)
                while cursor + timedelta(minutes=duration_min) <= limit and len(slots) < max_results:
                    end = cursor + timedelta(minutes=duration_min)
                    if cursor >= self.now and not has_teacher_conflict(cursor, end, state.bookings):
                        slots.append({
                            "date": cursor.date().isoformat(),
                            "start": cursor.strftime("%H:%M"),
                            "end": end.strftime("%H:%M"),
                        })
                        cursor = end
                    else:
                        cursor += timedelta(minutes=30)
            day += timedelta(days=1)
        if not slots:
            return self._error("NO_SLOT", "查询范围内没有可用时段")
        return {"ok": True, "slots": slots}

    def get_student_balance(self, student_id: str, lesson_minutes: int | None = None) -> dict:
        state = self._state()
        if not self._student(state, student_id):
            return self._error("STUDENT_NOT_FOUND", "找不到该学生")
        if lesson_minutes is not None:
            if not isinstance(lesson_minutes, int) or isinstance(lesson_minutes, bool) or lesson_minutes <= 0:
                return self._error("INVALID_DURATION", "课长必须是正整数分钟")
        try:
            balance = self._balance_for(state, student_id, lesson_minutes)
        except LookupError as exc:
            return self._error(str(exc), "该学生没有唯一有效课时包")
        return {"ok": True, **balance}

    def status_snapshot(self) -> dict:
        state = self._state()
        return {
            "teacher": state.teacher.model_dump(),
            "state_rev": state.state_rev,
            "students": [
                {
                    "student_id": s.student_id,
                    "name": s.name,
                    **self._balance_for(state, s.student_id),
                }
                for s in state.students
            ],
            "bookings": [self._booking_view(b) for b in state.bookings],
            "lesson_records": [r.model_dump() for r in state.lesson_records],
        }
