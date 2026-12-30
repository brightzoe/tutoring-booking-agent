"""确认关卡、拒绝锁与待办生命周期检查，不调用 LLM。"""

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
from agents.tutoring.tool_schemas import build_tools
from agents.tutoring.tutor_agent import TutorAgent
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


class FakeCall:
    def __init__(self, call_id: str, name: str, arguments: str) -> None:
        self.id = call_id
        self.function = type("Function", (), {"name": name, "arguments": arguments})()


class FakeToolLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def chat_with_tools(self, messages, tools):
        self.calls += 1
        if self.responses:
            content, tool_calls = self.responses.pop(0)
        else:
            content, tool_calls = "完成", []
        return content, tool_calls


class DummyMemory:
    def __init__(self, store):
        self._storage_path = store.conversations_dir / "control.json"
        self.turns = []

    def get_messages(self):
        return []

    def record_turn(self, user_msg, assistant_msg):
        self.turns.append((user_msg, assistant_msg))


class DummyTrace:
    def __init__(self):
        self.events = []

    def log(self, event, **fields):
        self.events.append((event, fields))


class DummyPromptManager:
    def render(self, name, **kwargs):
        return f"{name}"


def make_agent(store, responses):
    service = BookingService(store, datetime(2026, 12, 29, 14, 0, 0))
    controller = WriteController(service)
    llm = FakeToolLLM(responses)
    memory = DummyMemory(store)
    trace = DummyTrace()
    agent = TutorAgent(
        llm=llm,
        tool_llm=llm,
        prompt_manager=DummyPromptManager(),
        memory=memory,
        preferences=StudentPreferenceMemory(store.memories_dir),
        service=service,
        controller=controller,
        now=datetime(2026, 12, 29, 14, 0, 0),
        trace_logger=trace,
    )
    return agent, memory, trace


def one_write_at_a_time():
    tmp, store, service, controller = setup()
    with tmp:
        calls = [
            FakeCall("c1", "cancel_booking", '{"booking_id": "B001"}'),
            FakeCall("c2", "create_booking", '{"student_id": "stu_wang", "date": "2026-12-30", "start": "20:00", "duration_min": 60}'),
        ]
        agent, memory, trace = make_agent(store, [("", calls), ("完成", [])])
        reply = agent.run_turn("取消并新建")
        codes = [f["result"].get("code") for e, f in trace.events if e == "tool_result"]
        check("ONE_WRITE_AT_A_TIME" in codes, "批量写未返回 ONE_WRITE_AT_A_TIME")
        check(store.load_state().state_rev == 0, "批量写发生了提交")
        check(reply == "完成", "批量写后未继续到最终答复")


def invalid_arguments_and_unknown_tool():
    tmp, store, service, controller = setup()
    with tmp:
        calls = [
            FakeCall("c1", "find_bookings", "not-json"),
            FakeCall("c2", "drop_database", "{}"),
        ]
        agent, memory, trace = make_agent(store, [("", calls), ("完成", [])])
        agent.run_turn("坏参数")
        codes = [f["result"].get("code") for e, f in trace.events if e == "tool_result"]
        check("INVALID_ARGUMENTS" in codes, "非法参数未返回 INVALID_ARGUMENTS")
        check("UNKNOWN_TOOL" in codes, "未知工具未返回 UNKNOWN_TOOL")


def max_rounds_fallback_not_recorded():
    tmp, store, service, controller = setup()
    with tmp:
        calls = [FakeCall("c1", "find_bookings", '{"student_id": "stu_wang"}')]
        responses = [("", calls) for _ in range(8)]
        agent, memory, trace = make_agent(store, responses)
        reply = agent.run_turn("一直查")
        check("最大决策轮数" in reply, "达到上限未返回兜底文案")
        check(len(memory.turns) == 0, "轮数耗尽仍写入会话记忆")
        rounds = [f for e, f in trace.events if e == "turn_end"][0]["rounds"]
        check(rounds == 8, "轮数上限不是 8")


def complete_insufficient_balance():
    tmp, store, service, controller = setup()
    store.reset("lesson_history")
    with tmp:
        before = store.state_path.read_bytes()
        result = service.preview_write("complete_lesson", {
            "booking_id": "B001", "actual_minutes": 600,
        })
        check(not result["ok"] and result["code"] == "INSUFFICIENT_BALANCE", "消课超额未拒绝")
        check(store.state_path.read_bytes() == before, "消课超额时状态被修改")


def reject_without_pending_does_not_lock():
    tmp, store, service, controller = setup()
    with tmp:
        controller.begin_turn()
        result = controller.confirm("OP999", approved=False)
        check(result["code"] == "NO_PENDING_OPERATION", "无待办拒绝返回码错误")
        preview, pending = controller.propose("cancel_booking", {"booking_id": "B001"})
        check(preview["ok"] and pending is not None, "无待办拒绝误锁本轮写操作")


def reset_clears_logs():
    tmp, store, service, controller = setup()
    with tmp:
        log = store.logs_dir / "demo.jsonl"
        log.write_text("{}\n", encoding="utf-8")
        store.reset("demo")
        check(not log.exists(), "reset 未清理日志")


CASES = [
    ("R1a", r1a_rejection_lock),
    ("CTRL1", duplicate_confirm),
    ("CTRL2", turn_end_invalidates),
    ("CTRL3", stale_revision_rejected),
    ("CTRL4", restart_does_not_restore_pending),
    ("CTRL5", signature_uses_stored_arguments),
    ("CTRL6", one_write_at_a_time),
    ("CTRL7", invalid_arguments_and_unknown_tool),
    ("CTRL8", max_rounds_fallback_not_recorded),
    ("CTRL9", complete_insufficient_balance),
    ("CTRL10", reject_without_pending_does_not_lock),
    ("CTRL11", reset_clears_logs),
]


def main() -> None:
    for name, func in CASES:
        func()
        print(f"{name} PASS")
    print(f"TOTAL {len(CASES)}/{len(CASES)} PASS")


if __name__ == "__main__":
    main()
