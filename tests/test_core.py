"""业务内核检查 T1–T12，不调用 LLM。"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents.tutoring.booking_service import BookingService
from agents.tutoring.preferences import StudentPreferenceMemory
from agents.tutoring.storage import RuntimeStore
from agents.tutoring.write_controller import WriteController

NOW = datetime(2026, 12, 29, 14, 0, 0)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def setup(profile: str = "demo"):
    tmp = tempfile.TemporaryDirectory()
    store = RuntimeStore(Path(tmp.name))
    store.reset(profile)
    service = BookingService(store, NOW)
    controller = WriteController(service)
    return tmp, store, service, controller


def write(service, controller, action, args, approved=True):
    controller.begin_turn()
    preview, pending = controller.propose(action, args)
    check(pending is not None, f"预演未生成待确认操作：{preview}")
    result = controller.confirm(pending.operation_id, approved)
    controller.end_turn()
    return preview, result


def balance(service, student_id):
    return service.get_student_balance(student_id)


def test_t1_create():
    tmp, store, service, controller = setup()
    with tmp:
        _, result = write(service, controller, "create_booking", {
            "student_id": "stu_wang", "date": "2026-12-30", "start": "20:00", "duration_min": 60,
        })
        state = store.load_state()
        b = service.find_bookings(student_id="stu_wang")["bookings"]
        new = next(x for x in b if x["booking_id"] == "B005")
        bal = balance(service, "stu_wang")
        check(result["ok"] and result["status"] == "committed", "T1 未提交")
        check(new["start"] == "20:00" and new["end"] == "21:00", "T1 新预约时间错误")
        check(bal["reserved_minutes"] == 120 and bal["available_minutes"] == 420, "T1 余额错误")
        check(state.bookings[-1].booking_id == "B005", "T1 编号错误")


def test_t2_missing_fields():
    tmp, store, service, controller = setup()
    with tmp:
        before = store.state_path.read_bytes()
        result = service.preview_write("create_booking", {"student_id": "stu_wang"})
        check(not result["ok"] and result["code"] == "INVALID_TIME", "T2 缺字段未拒绝")
        check(store.state_path.read_bytes() == before, "T2 状态被修改")


def test_t3_conflict():
    tmp, store, service, controller = setup()
    with tmp:
        before = store.state_path.read_bytes()
        result = service.preview_write("create_booking", {
            "student_id": "stu_wang", "date": "2026-12-30", "start": "19:00", "duration_min": 60,
        })
        check(not result["ok"] and result["code"] == "TIME_CONFLICT", "T3 未识别跨学生冲突")
        check(store.state_path.read_bytes() == before, "T3 冲突时状态被修改")
        slots = service.find_available_slots(date_from="2026-12-30", duration_min=60)
        check(any(s["start"] == "20:00" for s in slots["slots"]), "T3 未给出 20:00 候选")


def test_t4_reschedule_conflict():
    tmp, store, service, controller = setup()
    with tmp:
        before = store.load_state().bookings[0].model_dump()
        result = service.preview_write("reschedule_booking", {
            "booking_id": "B001", "new_date": "2026-12-31", "new_start": "18:00",
        })
        check(not result["ok"] and result["code"] == "TIME_CONFLICT", "T4 未拒绝冲突改期")
        now = store.load_state().bookings[0].model_dump()
        check(now == before, "T4 冲突后原预约被修改")


def test_t5_cancel():
    tmp, store, service, controller = setup()
    with tmp:
        before = balance(service, "stu_li")
        _, result = write(service, controller, "cancel_booking", {"booking_id": "B002"})
        after = balance(service, "stu_li")
        check(result["ok"], "T5 取消未成功")
        check(before["reserved_minutes"] == 120 and before["available_minutes"] == 60, "T5 取消前余额错误")
        check(after["reserved_minutes"] == 60 and after["available_minutes"] == 120, "T5 取消后余额错误")
        check(after["used_minutes"] == before["used_minutes"], "T5 取消改变了已用分钟")
        check(store.load_state().bookings[1].status == "cancelled", "T5 状态错误")


def test_t6_complete_idempotent():
    tmp, store, service, controller = setup("lesson_history")
    with tmp:
        preview, result = write(service, controller, "complete_lesson", {
            "booking_id": "B001", "actual_minutes": 50,
        })
        check(preview["preview"]["released_reserved_minutes"] == 60, "T6 释放冻结错误")
        check(preview["preview"]["actual_deducted_minutes"] == 50, "T6 实扣错误")
        check(preview["preview"]["available_change_minutes"] == 10, "T6 可用增量错误")
        check(result["ok"], "T6 首次消课失败")
        bal = balance(service, "stu_wang")
        check(bal["used_minutes"] == 110 and bal["available_minutes"] == 490, "T6 消课后余额错误")
        check(bal["reserved_minutes"] == 0 and len(store.load_state().lesson_records) == 2, "T6 记录错误")
        rev = store.load_state().state_rev
        second = service.preview_write("complete_lesson", {"booking_id": "B001", "actual_minutes": 50})
        check(not second["ok"] and second["code"] == "INVALID_STATUS", "T6 重复消课未拒绝")
        check(store.load_state().state_rev == rev and len(store.load_state().lesson_records) == 2, "T6 重复扣减")


def test_t7_insufficient_balance():
    tmp, store, service, controller = setup()
    with tmp:
        before = store.state_path.read_bytes()
        result = service.preview_write("create_booking", {
            "student_id": "stu_li", "date": "2026-12-31", "start": "19:00", "duration_min": 90,
        })
        check(not result["ok"] and result["code"] == "INSUFFICIENT_BALANCE", "T7 未拒绝余额不足")
        check(store.state_path.read_bytes() == before, "T7 余额不足时状态被修改")


def test_t8_restart_persistence():
    tmp, store, service, controller = setup()
    with tmp:
        write(service, controller, "create_booking", {
            "student_id": "stu_wang", "date": "2026-12-30", "start": "20:00", "duration_min": 60,
        })
        rev = store.load_state().state_rev
        restarted = RuntimeStore(store.data_dir)
        restarted.ensure_initialized("demo")
        service2 = BookingService(restarted, NOW)
        check(restarted.load_state().state_rev == rev, "T8 重启后状态被重置")
        check(any(b.booking_id == "B005" for b in restarted.load_state().bookings), "T8 新预约丢失")
        check(balance(service2, "stu_wang")["available_minutes"] == 420, "T8 重启余额错误")


def test_t9_preferences_cross_session_and_not_overwritten():
    tmp, store, service, controller = setup()
    with tmp:
        prefs = StudentPreferenceMemory(store.memories_dir)
        check(prefs.get_preference("student:stu_wang:default_duration").value == "60", "T9 种子偏好未加载")
        prefs.record_preference("student:stu_wang:default_duration", "90")
        store.ensure_initialized("demo")
        check(prefs.get_preference("student:stu_wang:default_duration").value == "90", "T9 正常启动覆盖偏好")
        session_2 = StudentPreferenceMemory(store.memories_dir)
        check(session_2.student_context("stu_wang")[0]["value"] == "90", "T9 新会话未读到共享偏好")
        check(store.preferences_path.parent == store.memories_dir, "T9 偏好位置错误")


def test_t10_partial_overlap_and_adjacent():
    tmp, store, service, controller = setup()
    with tmp:
        conflict = service.preview_write("create_booking", {
            "student_id": "stu_wang", "date": "2026-12-31", "start": "18:30", "duration_min": 60,
        })
        check(not conflict["ok"] and conflict["code"] == "TIME_CONFLICT", "T10 部分重叠未拒绝")
        # 李同学 18:00-19:00 已有预约，19:00-20:00 与它相邻不算重叠。
        _, result = write(service, controller, "create_booking", {
            "student_id": "stu_li", "date": "2026-12-31", "start": "19:00", "duration_min": 60,
        })
        check(result["ok"] and result["booking"]["start"] == "19:00", "T10 相邻时段被误判冲突")


def test_t11_reschedule_success():
    tmp, store, service, controller = setup()
    with tmp:
        _, result = write(service, controller, "reschedule_booking", {
            "booking_id": "B001", "new_date": "2026-12-31", "new_start": "20:00",
        })
        state = store.load_state()
        b = next(x for x in state.bookings if x.booking_id == "B001")
        bal = balance(service, "stu_wang")
        check(result["ok"] and len(state.bookings) == 4, "T11 改期产生新预约或失败")
        check(b.booking_id == "B001" and b.status == "booked", "T11 编号或状态改变")
        check(b.date == "2026-12-31" and b.start == "20:00" and b.end == "21:00", "T11 新时段错误")
        check(bal["reserved_minutes"] == 60 and bal["available_minutes"] == 480, "T11 改期改变余额")
        occupied = service.preview_write("create_booking", {
            "student_id": "stu_li", "date": "2026-12-31", "start": "20:00", "duration_min": 60,
        })
        check(not occupied["ok"] and occupied["code"] == "TIME_CONFLICT", "T11 新时段未占用")


def test_t12_future_lesson_rejected():
    tmp, store, service, controller = setup()
    with tmp:
        before = store.state_path.read_bytes()
        result = service.preview_write("complete_lesson", {"booking_id": "B001", "actual_minutes": 50})
        check(not result["ok"] and result["code"] == "LESSON_NOT_ENDED", "T12 未拒绝提前消课")
        check(store.state_path.read_bytes() == before, "T12 提前消课时状态被修改")


CASES = [
    ("T1", test_t1_create),
    ("T2", test_t2_missing_fields),
    ("T3", test_t3_conflict),
    ("T4", test_t4_reschedule_conflict),
    ("T5", test_t5_cancel),
    ("T6", test_t6_complete_idempotent),
    ("T7", test_t7_insufficient_balance),
    ("T8", test_t8_restart_persistence),
    ("T9", test_t9_preferences_cross_session_and_not_overwritten),
    ("T10", test_t10_partial_overlap_and_adjacent),
    ("T11", test_t11_reschedule_success),
    ("T12", test_t12_future_lesson_rejected),
]


def main() -> None:
    for name, func in CASES:
        func()
        print(f"{name} PASS")
    print(f"TOTAL {len(CASES)}/{len(CASES)} PASS")


if __name__ == "__main__":
    main()
