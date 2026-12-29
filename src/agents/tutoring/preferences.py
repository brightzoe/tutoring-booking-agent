"""读取共享学生偏好；复用实验 16 的 PreferenceMemory，一个文件跨会话共用。"""

from __future__ import annotations

from pathlib import Path

from inherit.memory.preference_memory import PreferenceMemory


class StudentPreferenceMemory(PreferenceMemory):
    def __init__(self, storage_dir: Path) -> None:
        super().__init__(Path(storage_dir), "shared")

    @property
    def _storage_path(self) -> Path:
        return self._storage_dir / "preferences.json"

    def student_context(self, student_id: str) -> list[dict]:
        prefix = f"student:{student_id}:"
        return [
            {"tag": entry.tag, "value": entry.value}
            for entry in self._store.preferences
            if entry.tag.startswith(prefix)
        ]
