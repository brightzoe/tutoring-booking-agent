"""运行时数据目录、种子初始化与原子状态保存。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from agents.tutoring.models import BusinessState
from inherit.utils.path import get_prj_root


PROJECT_ROOT = get_prj_root()
DATA_ROOT = PROJECT_ROOT / "data"
PROFILES = {
    "demo": "seed_demo.json",
    "lesson_history": "seed_lesson_history.json",
}


class RuntimeStore:
    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DATA_ROOT / "runtime"
        self.state_path = self.data_dir / "state.json"
        self.memories_dir = self.data_dir / "memories"
        self.conversations_dir = self.memories_dir / "conversations"
        self.preferences_path = self.memories_dir / "preferences.json"
        self.logs_dir = self.data_dir / "logs"
        self.memories_dir.mkdir(parents=True, exist_ok=True)
        self.conversations_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def _read_seed(self, profile: str) -> dict:
        if profile not in PROFILES:
            raise ValueError(f"未知种子配置：{profile}")
        path = DATA_ROOT / PROFILES[profile]
        return json.loads(path.read_text(encoding="utf-8"))

    def _seed_preferences(self, preferences: list[dict]) -> None:
        entries = []
        for item in preferences:
            tag = f"student:{item['student_id']}:{item['key']}"
            entries.append({"tag": tag, "value": str(item["value"])})
        self.preferences_path.write_text(
            json.dumps({"preferences": entries}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def ensure_initialized(self, profile: str = "demo") -> None:
        seed = self._read_seed(profile)
        if not self.state_path.exists():
            self._write_json(self.state_path, seed["business"])
        if not self.preferences_path.exists():
            self._seed_preferences(seed["preferences"])

    def reset(self, profile: str) -> None:
        seed = self._read_seed(profile)
        self._write_json(self.state_path, seed["business"])
        self._seed_preferences(seed["preferences"])
        for path in self.conversations_dir.glob("*.json"):
            path.unlink()
        for path in self.logs_dir.glob("*.jsonl"):
            path.unlink()

    @staticmethod
    def _write_json(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f"{path.name}.tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)

    def load_state(self) -> BusinessState:
        return BusinessState.model_validate_json(self.state_path.read_text(encoding="utf-8"))

    def save_state(self, state: BusinessState) -> None:
        self._write_json(self.state_path, state.model_dump())
