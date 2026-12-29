"""装配真实模型、记忆、业务工具与控制器。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from config import AppConfig
from inherit.llm.client import LLMClient
from inherit.llm.tool_client import ToolLLMClient
from inherit.memory.conversation_memory import ConversationMemory
from inherit.prompt.prompt_manager import PromptManager

from agents.tutoring.booking_service import BookingService
from agents.tutoring.preferences import StudentPreferenceMemory
from agents.tutoring.storage import RuntimeStore
from agents.tutoring.trace_logger import TraceLogger
from agents.tutoring.tutor_agent import TutorAgent
from agents.tutoring.write_controller import WriteController
from inherit.utils.path import get_prj_root


def create_agent(
    config: AppConfig,
    store: RuntimeStore,
    session_id: str,
    now: datetime,
    trace_path: Path | None = None,
    echo: bool = False,
) -> TutorAgent:
    root = get_prj_root()
    llm = LLMClient(
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        model=config.llm.model,
        temperature=config.generation.temperature,
        top_p=config.generation.top_p,
        max_tokens=config.generation.max_tokens,
    )
    tool_llm = ToolLLMClient(
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        model=config.llm.model,
        temperature=config.generation.temperature,
        top_p=config.generation.top_p,
        max_tokens=config.generation.max_tokens,
    )
    prompt_manager = PromptManager(root / "prompts")
    memory = ConversationMemory(
        storage_dir=store.conversations_dir,
        session_id=session_id,
        llm_client=llm,
        prompt_manager=prompt_manager,
        max_turns=20,
        max_tokens=3000,
    )
    preferences = StudentPreferenceMemory(store.memories_dir)
    service = BookingService(store, now)
    controller = WriteController(service)
    logger = TraceLogger(
        trace_path if trace_path else store.logs_dir / f"{session_id}.jsonl",
        echo=echo,
    )
    return TutorAgent(
        llm=llm,
        tool_llm=tool_llm,
        prompt_manager=prompt_manager,
        memory=memory,
        preferences=preferences,
        service=service,
        controller=controller,
        now=now,
        trace_logger=logger,
    )
