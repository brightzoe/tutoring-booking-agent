#!/usr/bin/env python3
"""独立教师约课与课时台账智能体 CLI。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from app import create_agent
from config import AppConfig
from agents.tutoring.booking_service import BookingService
from agents.tutoring.storage import PROFILES, RuntimeStore


def parse_now(value: str | None) -> datetime:
    if not value:
        return datetime.now().replace(microsecond=0)
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"--now 格式错误：{exc}") from exc


def print_status(service: BookingService) -> None:
    data = service.status_snapshot()
    print("\n== 当前台账 ==")
    print(f"教师：{data['teacher']['name']}（{data['teacher']['course']}） state_rev={data['state_rev']}")
    for student in data["students"]:
        print(
            f"{student['name']}({student['student_id']}) "
            f"购买 {student['purchased_minutes']} / 已用 {student['used_minutes']} / "
            f"冻结 {student['reserved_minutes']} / 可用 {student['available_minutes']} 分钟"
        )
    print("预约：")
    for booking in data["bookings"]:
        print(
            f"  {booking['booking_id']} {booking['student_id']} "
            f"{booking['date']} {booking['start']}-{booking['end']} "
            f"{booking['duration_min']}分钟 [{booking['status']}]"
        )
    print("消课记录：")
    for record in data["lesson_records"]:
        print(
            f"  {record['record_id']} {record['booking_id']} "
            f"实际 {record['actual_minutes']} 分钟 @ {record['completed_at']}"
        )


def confirm_in_terminal(preview: dict) -> bool:
    print("\n—— 待确认操作明细 ——")
    print(json.dumps(preview, ensure_ascii=False, indent=2))
    try:
        answer = input("确认执行？[y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes", "是"}


def run_turn_or_exit(agent, user_input: str) -> None:
    try:
        agent.run_turn(user_input, confirm_fn=confirm_in_terminal)
    except Exception as exc:
        print(f"模型调用失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="独立教师约课与课时台账智能体")
    parser.add_argument("--session", "-s", default="default", help="会话编号；不同会话共享学生偏好")
    parser.add_argument("--now", default=None, help="固定当前时间，如 2026-12-29T14:00:00；默认取系统时间")
    parser.add_argument("--reset-demo", action="store_true", help="显式重置业务状态、会话记忆和偏好到指定种子")
    parser.add_argument("--profile", choices=list(PROFILES), default="demo", help="配合 --reset-demo 选择种子")
    parser.add_argument("--status", action="store_true", help="打印当前业务台账")
    parser.add_argument("--once", default=None, help="只处理一条用户输入后退出")
    args = parser.parse_args()

    now = parse_now(args.now)
    store = RuntimeStore()
    if args.reset_demo:
        store.reset(args.profile)
        print(f"已重置为种子：{args.profile}")
    else:
        store.ensure_initialized(args.profile)

    service = BookingService(store, now)
    if args.status:
        print_status(service)
        return

    config = AppConfig.load()
    agent = create_agent(config, store, args.session, now, echo=True)

    if args.once is not None:
        run_turn_or_exit(agent, args.once)
        return

    print("独立教师约课与课时台账智能体。输入 exit 退出。")
    while True:
        try:
            user_input = input("\n教师> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "退出"}:
            break
        run_turn_or_exit(agent, user_input)


if __name__ == "__main__":
    main()
