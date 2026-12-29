"""写确认关卡：预演、确认、拒绝锁与待办失效。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from agents.tutoring.booking_service import BookingService

WRITE_ACTIONS = {
    "create_booking",
    "reschedule_booking",
    "cancel_booking",
    "complete_lesson",
}
READ_ACTIONS = {
    "find_bookings",
    "find_available_slots",
    "get_student_balance",
}


@dataclass
class PendingOperation:
    operation_id: str
    action_name: str
    normalized_arguments: dict
    state_rev: int
    preview: dict
    summary: str


class WriteController:
    def __init__(self, service: BookingService) -> None:
        self.service = service
        self.pending: PendingOperation | None = None
        self.write_locked = False
        self._counter = 0
        self._consumed: set[str] = set()

    def begin_turn(self) -> None:
        if self.pending is not None:
            self.pending = None
        self.write_locked = False

    def end_turn(self) -> None:
        self.pending = None

    def signature(self, action_name: str, normalized_arguments: dict) -> str:
        canonical = json.dumps(
            {"action_name": action_name, "arguments": normalized_arguments},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return canonical

    def propose(self, action_name: str, args: dict) -> tuple[dict, PendingOperation | None]:
        if self.write_locked:
            return {
                "ok": False,
                "code": "WRITE_LOCKED_AFTER_REJECTION",
                "message": "用户已拒绝本轮写操作，必须等待用户提出新请求",
            }, None
        result = self.service.preview_write(action_name, args)
        if not result.get("ok"):
            return result, None
        self._counter += 1
        operation = PendingOperation(
            operation_id=f"OP{self._counter:03d}",
            action_name=action_name,
            normalized_arguments=result["normalized_arguments"],
            state_rev=self.service._state().state_rev,
            preview=result["preview"],
            summary=result["summary"],
        )
        self.pending = operation
        return {
            **result,
            "operation_id": operation.operation_id,
            "signature": self.signature(action_name, operation.normalized_arguments),
        }, operation

    def confirm(self, operation_id: str, approved: bool) -> dict:
        if not approved:
            if self.pending is not None:
                self.pending = None
            self.write_locked = True
            return {
                "ok": False,
                "status": "cancelled",
                "code": "USER_CANCELLED",
                "message": "用户拒绝执行，未修改任何数据；本轮不能再次提交写操作",
            }
        operation = self.pending
        if operation is None:
            if operation_id in self._consumed:
                return {"ok": False, "code": "OPERATION_CONSUMED", "message": "待确认操作已消费，不能重复提交"}
            return {"ok": False, "code": "NO_PENDING_OPERATION", "message": "没有待确认操作"}
        if operation.operation_id != operation_id:
            self.pending = None
            return {"ok": False, "code": "OPERATION_MISMATCH", "message": "确认编号与待办不匹配"}
        self.pending = None
        self._consumed.add(operation_id)
        return self.service.commit_write(
            operation.action_name,
            operation.normalized_arguments,
            operation.state_rev,
        )

    def confirm_again(self, operation_id: str) -> dict:
        return self.confirm(operation_id, approved=True)
