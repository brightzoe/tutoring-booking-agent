"""确认关卡、拒绝锁与待办生命周期检查，不调用 LLM。"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents.tutoring.booking_service import BookingService
from agents.tutoring.storage import RuntimeStore
from agents.tutoring.write_controller import WriteController


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def setup():
    tmp = tempfile.TemporaryDirectory()
    store = RuntimeStore(Path(tmp.name))
    store.reset("demo")
    service = BookingService(store, datetime(2026, 12, 29, 14, 0, 0))
    return tmp, store, service, WriteController(service)


def r1a_rejection_lock():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        preview, pending = controller.propose("cancel_booking", {"booking_id": "B001"})
        check(pending is not None and preview["ok"], "R1a 取消预演失败")
        rev = store.load_state().state_rev
        result = controller.confirm(pending.operation_id, approved=False)
        check(result["code"] == "USER_CANCELLED", "R1a 拒绝码错误")
        check(store.load_state().state_rev == rev, "R1a 拒绝后状态变化")
        check(store.load_state().bookings[0].status == "booked", "R1a 原预约状态变化")
        retry, pending2 = controller.propose("cancel_booking", {"booking_id": "B001"})
        check(retry["code"] == "WRITE_LOCKED_AFTER_REJECTION" and pending2 is None, "R1a 同操作重提未锁")
        other, pending3 = controller.propose("create_booking", {
            "student_id": "stu_wang", "date": "2026-12-30", "start": "20:00", "duration_min": 60,
        })
        check(other["code"] == "WRITE_LOCKED_AFTER_REJECTION" and pending3 is None, "R1a 其他写操作未锁")
        controller.begin_turn()
        unlocked, p4 = controller.propose("cancel_booking", {"booking_id": "B001"})
        check(unlocked["ok"] and p4 is not None, "R1a 新 Turn 未解除锁定")


def duplicate_confirm():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        _, pending = controller.propose("cancel_booking", {"booking_id": "B002"})
        first = controller.confirm(pending.operation_id, True)
        second = controller.confirm_again(pending.operation_id)
        check(first["ok"], "重复确认首次失败")
        check(second["code"] == "OPERATION_CONSUMED", "重复确认未返回已消费")
        check(store.load_state().state_rev == 1, "重复确认造成二次写入")


def turn_end_invalidates():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        _, pending = controller.propose("cancel_booking", {"booking_id": "B001"})
        controller.end_turn()
        result = controller.confirm(pending.operation_id, True)
        check(result["code"] == "NO_PENDING_OPERATION", "Turn 结束未清除待办")
        check(store.load_state().state_rev == 0, "Turn 结束后发生提交")


def stale_revision_rejected():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        _, pending = controller.propose("cancel_booking", {"booking_id": "B002"})
        other = WriteController(service)
        other.begin_turn()
        _, p2 = other.propose("create_booking", {
            "student_id": "stu_wang", "date": "2026-12-30", "start": "20:00", "duration_min": 60,
        })
        check(other.confirm(p2.operation_id, True)["ok"], "制造并发状态失败")
        result = controller.confirm(pending.operation_id, True)
        check(result["code"] == "STALE_OPERATION", "旧 state_rev 未拒绝")
        check(store.load_state().bookings[1].status == "booked", "旧预演覆盖了新状态")


def restart_does_not_restore_pending():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        _, pending = controller.propose("cancel_booking", {"booking_id": "B001"})
        restarted = RuntimeStore(store.data_dir)
        service2 = BookingService(restarted, datetime(2026, 12, 29, 14, 0, 0))
        controller2 = WriteController(service2)
        result = controller2.confirm(pending.operation_id, True)
        check(result["code"] == "NO_PENDING_OPERATION", "重启恢复了旧授权")
        check(restarted.load_state().state_rev == 0, "重启后旧确认发生提交")


def signature_uses_stored_arguments():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        _, pending = controller.propose("cancel_booking", {"booking_id": "b002"})
        check(pending.normalized_arguments == {"booking_id": "B002"}, "参数未规范化")
        result = controller.confirm(pending.operation_id, True)
        check(result["ok"] and result["booking"]["booking_id"] == "B002", "提交未使用预演保存参数")
        sig1 = controller.signature("cancel_booking", {"booking_id": "B002", "x": 1})
        sig2 = controller.signature("cancel_booking", {"x": 1, "booking_id": "B002"})
        check(sig1 == sig2, "签名未规范化键顺序")


CASES = [
    ("R1a", r1a_rejection_lock),
    ("CTRL1", duplicate_confirm),
    ("CTRL2", turn_end_invalidates),
    ("CTRL3", stale_revision_rejected),
    ("CTRL4", restart_does_not_restore_pending),
    ("CTRL5", signature_uses_stored_arguments),
]


def main() -> None:
    for name, func in CASES:
        func()
        print(f"{name} PASS")
    print(f"TOTAL {len(CASES)}/{len(CASES)} PASS")


if __name__ == "__main__":
    main()
