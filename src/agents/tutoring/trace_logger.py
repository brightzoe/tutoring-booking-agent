"""JSONL 工具与状态证据日志，不记录密钥和模型内部推理。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class TraceLogger:
    def __init__(self, path: Path, echo: bool = False) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.echo = echo

    def _echo(self, event: str, fields: dict[str, Any]) -> None:
        if event == "user_input":
            print(f"\n教师：{fields.get('text', '')}")
        elif event == "memory_injected":
            entries = fields.get("entries") or []
            text = "，".join(f"{e['tag']}={e['value']}" for e in entries) or "无"
            print(f"[记忆注入] {text}（{fields.get('preference_file', '')}）")
        elif event == "model_response":
            for call in fields.get("tool_calls") or []:
                print(f"[决策 {fields.get('decision_round')}] 调用 {call['name']} {call['arguments']}")
        elif event == "tool_result":
            result = fields.get("result", {})
            code = result.get("code") if isinstance(result, dict) else None
            status = result.get("status") if isinstance(result, dict) else None
            summary = result.get("summary") if isinstance(result, dict) else None
            if code:
                text = f"code={code} {result.get('message', '')}"
            elif status:
                text = f"status={status} {summary or ''}"
            else:
                brief = json.dumps(result, ensure_ascii=False)
                text = brief if len(brief) <= 300 else brief[:300] + "…"
            print(f"[工具结果] {fields.get('tool')}: {text}")
        elif event == "confirmation_request":
            print(f"[待确认 {fields.get('operation_id')}] {fields.get('summary')}")
        elif event == "confirmation_result":
            result = fields.get("result", {})
            if fields.get("approved"):
                print(f"[确认结果] {'提交成功' if result.get('ok') else result.get('code')}")
            else:
                print(f"[确认结果] 用户拒绝，未修改")
        elif event == "final_answer":
            print(f"助手：{fields.get('text', '')}")

    def log(self, event: str, **fields: Any) -> None:
        record = {
            "event": event,
            "logged_at": datetime.now().isoformat(timespec="seconds"),
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        if self.echo:
            self._echo(event, fields)
