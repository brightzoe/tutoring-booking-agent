"""项目配置；真实密钥只放本地 config.yaml。"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from inherit.utils.path import get_prj_root


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    base_url: str
    model: str
    api_key: str


class GenerationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=1)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm: LLMConfig
    generation: GenerationConfig

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = Path(path) if path else get_prj_root() / "config.yaml"
        if not target.exists():
            raise FileNotFoundError("缺少 config.yaml，请从 config.yaml.example 复制并填写")
        return cls.model_validate(yaml.safe_load(target.read_text(encoding="utf-8")))
