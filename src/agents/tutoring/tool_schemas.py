"""OpenAI Function Calling 工具 Schema；只读工具注册到继承的 ToolRegistry。"""

from __future__ import annotations

from agents.tutoring.booking_service import BookingService
from inherit.llm.tool_registry import ToolDef, ToolRegistry


def _noop(**kwargs):
    raise RuntimeError("写工具只能通过确认控制器预演与提交")


def build_registry(service: BookingService) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ToolDef(
        name="find_bookings",
        description="按学生、日期范围和状态查询预约及该学生当前余额。学生不确定时可先不传学生。",
        parameters={
            "student_id": {"type": "string", "description": "学生编号，如 stu_wang"},
            "date_from": {"type": "string", "description": "可选起始日期 YYYY-MM-DD"},
            "date_to": {"type": "string", "description": "可选结束日期 YYYY-MM-DD"},
            "status": {"type": "string", "enum": ["booked", "cancelled", "completed"], "description": "可选预约状态"},
        },
        func=service.find_bookings,
    ))
    registry.register(ToolDef(
        name="find_available_slots",
        description="查询教师可用时段，至多返回 3 个候选；只检查时间和教师冲突，不检查余额。",
        parameters={
            "date_from": {"type": "string", "description": "起始日期 YYYY-MM-DD"},
            "date_to": {"type": "string", "description": "可选结束日期 YYYY-MM-DD"},
            "duration_min": {"type": "integer", "description": "预约时长，正整数分钟"},
            "earliest": {"type": "string", "description": "可选最早开始时间 HH:MM"},
            "latest": {"type": "string", "description": "可选最晚结束时间 HH:MM"},
        },
        required=["date_from", "duration_min"],
        func=service.find_available_slots,
    ))
    registry.register(ToolDef(
        name="get_student_balance",
        description="查询学生购买、已用、冻结、可用分钟数；传 lesson_minutes 时由程序计算可约次数。",
        parameters={
            "student_id": {"type": "string", "description": "学生编号"},
            "lesson_minutes": {"type": "integer", "description": "可选课长，正整数分钟"},
        },
        required=["student_id"],
        func=service.get_student_balance,
    ))
    return registry


def write_tool_schemas() -> list[dict]:
    tools = [
        ToolDef(
            name="create_booking",
            description="为已有有效课时包的学生预约并冻结课时。调用后系统先预演并请求用户确认，不会立即写入。",
            parameters={
                "student_id": {"type": "string", "description": "学生编号"},
                "date": {"type": "string", "description": "日期 YYYY-MM-DD"},
                "start": {"type": "string", "description": "开始时间 HH:MM，24 小时制"},
                "duration_min": {"type": "integer", "description": "预约时长，正整数分钟"},
            },
            required=["student_id", "date", "start", "duration_min"],
            func=_noop,
        ),
        ToolDef(
            name="reschedule_booking",
            description="把一条 booked 预约改到新日期与开始时间，保持编号和时长。先预演，用户确认后提交。",
            parameters={
                "booking_id": {"type": "string", "description": "预约编号，如 B001"},
                "new_date": {"type": "string", "description": "新日期 YYYY-MM-DD"},
                "new_start": {"type": "string", "description": "新开始时间 HH:MM"},
            },
            required=["booking_id", "new_date", "new_start"],
            func=_noop,
        ),
        ToolDef(
            name="cancel_booking",
            description="取消一条 booked 预约并释放冻结分钟。先预演，用户确认后提交。",
            parameters={
                "booking_id": {"type": "string", "description": "预约编号"},
            },
            required=["booking_id"],
            func=_noop,
        ),
        ToolDef(
            name="complete_lesson",
            description="对已经结束的 booked 预约按实际分钟消课。先预演，用户确认后提交；未结束课程会被拒绝。",
            parameters={
                "booking_id": {"type": "string", "description": "预约编号"},
                "actual_minutes": {"type": "integer", "description": "实际完成的正整数分钟"},
            },
            required=["booking_id", "actual_minutes"],
            func=_noop,
        ),
    ]
    return [tool.to_openai_tool() for tool in tools]


def build_tools(service: BookingService) -> list[dict]:
    read_tools = [tool.to_openai_tool() for tool in build_registry(service).list()]
    return read_tools + write_tool_schemas()
