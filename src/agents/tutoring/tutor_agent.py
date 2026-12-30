"""ReAct 工具反馈循环、确认续跑与 JSONL 证据记录。"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from inherit.llm.client import LLMClient
from inherit.llm.tool_client import ToolLLMClient
from inherit.memory.conversation_memory import ConversationMemory
from inherit.prompt.prompt_manager import PromptManager

from agents.tutoring.booking_service import BookingService
from agents.tutoring.preferences import StudentPreferenceMemory
from agents.tutoring.tool_schemas import build_registry, build_tools
from agents.tutoring.write_controller import READ_ACTIONS, WRITE_ACTIONS, WriteController
from inherit.utils.path import get_prj_root

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


class TutorAgent:
    max_rounds = 8

    def __init__(
        self,
        llm: LLMClient,
        tool_llm: ToolLLMClient,
        prompt_manager: PromptManager,
        memory: ConversationMemory,
        preferences: StudentPreferenceMemory,
        service: BookingService,
        controller: WriteController,
        now: datetime,
        trace_logger,
    ) -> None:
        self.llm = llm
        self.tool_llm = tool_llm
        self.prompt_manager = prompt_manager
        self.memory = memory
        self.preferences = preferences
        self.service = service
        self.controller = controller
        self.now = now
        self.trace = trace_logger
        self.registry = build_registry(service)
        self.tools = build_tools(service)

    def _now_text(self) -> tuple[str, str]:
        today = f"当前时间：{self.now.isoformat(timespec='seconds')}（{WEEKDAYS[self.now.weekday()]}）。"
        rows = ["日期映射："]
        for offset in range(0, 8):
            day = self.now + timedelta(days=offset)
            label = "今天" if offset == 0 else ("明天" if offset == 1 else ("后天" if offset == 2 else f"未来第{offset}天"))
            rows.append(f"- {day.date().isoformat()} {WEEKDAYS[day.weekday()]}（{label}）")
        return today, "\n".join(rows)

    def _preference_lines(self) -> list[dict]:
        return [
            {"tag": entry.tag, "value": entry.value}
            for entry in self.preferences.get_preferences()
        ]

    def _build_initial_messages(self, user_input: str) -> tuple[list[dict], list[dict]]:
        now_text, date_map = self._now_text()
        students = [s.model_dump() for s in self.service._state().students]
        system_prompt = self.prompt_manager.render(
            "agents/tutoring/system.j2",
            now_text=now_text,
            date_map=date_map,
            students=students,
        )
        pref_lines = self._preference_lines()
        if pref_lines:
            context = self.prompt_manager.render(
                "agents/tutoring/context.j2",
                preference_lines=pref_lines,
            )
        else:
            context = ""
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        if context:
            messages.append({"role": "system", "content": context})
        messages.extend(self.memory.get_messages())
        messages.append({"role": "user", "content": user_input})
        return messages, pref_lines

    def _tool_result_json(self, data: Any) -> str:
        return json.dumps(data, ensure_ascii=False, default=str)

    def _record_tool_call(self, messages: list[dict], call_id: str, content: str) -> None:
        messages.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": content,
        })

    def _relative_path(self, path: Path | str) -> str:
        try:
            relative = os.path.relpath(path, get_prj_root())
        except ValueError:
            relative = str(path)
        return relative.replace("\\", "/")

    def run_turn(
        self,
        user_input: str,
        confirm_fn: Callable[[dict], bool] | None = None,
    ) -> str:
        self.controller.begin_turn()
        messages, injected = self._build_initial_messages(user_input)
        pref_path = self._relative_path(self.preferences._storage_path)
        self.trace.log(
            "memory_injected",
            preference_file=pref_path,
            entries=injected,
            conversation_file=self._relative_path(self.memory._storage_path),
        )
        self.trace.log("user_input", text=user_input)
        final_text = ""
        completed = False
        rounds = 0
        try:
            while rounds < self.max_rounds:
                rounds += 1
                content, tool_calls = self.tool_llm.chat_with_tools(messages, self.tools)
                content = content or ""
                self.trace.log(
                    "model_response",
                    decision_round=rounds,
                    content=content,
                    tool_calls=[
                        {"name": call.function.name, "arguments": call.function.arguments}
                        for call in tool_calls
                    ],
                )
                if not tool_calls:
                    completed = True
                    final_text = content.strip() or "操作已处理，但模型未返回文字说明。"
                    break

                assistant_msg = {
                    "role": "assistant",
                    "content": content or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.function.name,
                                "arguments": call.function.arguments,
                            },
                        }
                        for call in tool_calls
                    ],
                }
                messages.append(assistant_msg)

                names = [call.function.name for call in tool_calls]
                if any(name in WRITE_ACTIONS for name in names) and len(tool_calls) != 1:
                    error = {
                        "ok": False,
                        "code": "ONE_WRITE_AT_A_TIME",
                        "message": "一次只处理一个写动作，请单独提交一个写工具的调用",
                    }
                    result_json = self._tool_result_json(error)
                    for call in tool_calls:
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": result_json,
                        })
                        self.trace.log("tool_result", decision_round=rounds, tool=call.function.name, result=error)
                    continue

                pending_operation = None
                pending_call_id = None
                pending_args_text = ""
                for call in tool_calls:
                    name = call.function.name
                    args_text = call.function.arguments or "{}"
                    try:
                        args = json.loads(args_text)
                        if not isinstance(args, dict):
                            raise ValueError("arguments must be a JSON object")
                    except (json.JSONDecodeError, ValueError) as exc:
                        error = {
                            "ok": False,
                            "code": "INVALID_ARGUMENTS",
                            "message": f"工具参数不是合法 JSON 对象：{exc}",
                        }
                        self._record_tool_call(messages, call.id, self._tool_result_json(error))
                        self.trace.log("tool_result", decision_round=rounds, tool=name, result=error)
                        continue

                    if name in READ_ACTIONS:
                        raw = self.registry.execute(name, **args)
                        try:
                            parsed = json.loads(raw)
                        except json.JSONDecodeError:
                            parsed = {"ok": False, "code": "TOOL_OUTPUT_ERROR", "message": raw}
                        self._record_tool_call(messages, call.id, raw)
                        self.trace.log(
                            "tool_result",
                            decision_round=rounds,
                            tool=name,
                            arguments=args,
                            result=parsed,
                        )
                    elif name in WRITE_ACTIONS:
                        preview, operation = self.controller.propose(name, args)
                        if operation is None:
                            self._record_tool_call(
                                messages, call.id, self._tool_result_json(preview)
                            )
                            self.trace.log(
                                "tool_result",
                                decision_round=rounds,
                                tool=name,
                                arguments=args,
                                result=preview,
                            )
                        else:
                            pending_operation = operation
                            pending_call_id = call.id
                            pending_args_text = args_text
                            self.trace.log(
                                "confirmation_request",
                                decision_round=rounds,
                                operation_id=operation.operation_id,
                                action=name,
                                arguments=args,
                                summary=operation.summary,
                                state_rev=operation.state_rev,
                            )
                            break
                    else:
                        error = {
                            "ok": False,
                            "code": "UNKNOWN_TOOL",
                            "message": f"未知工具：{name}",
                        }
                        self._record_tool_call(messages, call.id, self._tool_result_json(error))
                        self.trace.log("tool_result", decision_round=rounds, tool=name, result=error)

                if pending_operation is not None:
                    approved = bool(confirm_fn(pending_operation.preview)) if confirm_fn else False
                    result = self.controller.confirm(pending_operation.operation_id, approved)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": pending_call_id,
                        "content": self._tool_result_json(result),
                    })
                    self.trace.log(
                        "confirmation_result",
                        decision_round=rounds,
                        operation_id=pending_operation.operation_id,
                        approved=approved,
                        result=result,
                    )
                    continue
        finally:
            self.controller.end_turn()
            self.trace.log("turn_end", rounds=rounds, state_rev=self.service._state().state_rev)

        if not completed:
            final_text = "本轮达到最大决策轮数，任务尚未完全结束；未得到最终答复前不会继续写入。"
        else:
            self.memory.record_turn(user_input, final_text)
        self.trace.log(
            "final_answer",
            text=final_text,
            rounds=rounds,
            state_rev=self.service._state().state_rev,
        )
        return final_text
