"""
支持 Function Calling 的 LLM 客户端。

继承 inherit.llm.client.LLMClient，新增 chat_with_tools() 方法，
将 tools 参数透传给 OpenAI SDK，返回 content 和 tool_calls 元组。

用法：
    from llm.tool_llm_client import ToolLLMClient
    llm = ToolLLMClient(...)
    content, tool_calls = llm.chat_with_tools(messages, tools)
"""

from __future__ import annotations

from collections.abc import Iterable

from openai.types.chat import (
	ChatCompletionMessageParam,
	ChatCompletionToolChoiceOptionParam,
	ChatCompletionToolParam,
	ChatCompletionMessageFunctionToolCall,
)

from inherit.llm.client import LLMClient
from inherit.utils.retry import retry


class ToolLLMClient(LLMClient):
	"""支持 Function Calling 的 LLM 客户端，继承 LLMClient。

	新增 chat_with_tools() 方法，将 tools 参数透传给 OpenAI SDK，
	同时返回文本回复和 tool_calls。
	"""


	@retry(max_retries=3, delay_s=2.0)
	def chat_with_tools(
			self,
			messages: Iterable[ChatCompletionMessageParam],
			tools: Iterable[ChatCompletionToolParam],
			tool_choice: ChatCompletionToolChoiceOptionParam = "auto",
			temperature: float | None = None,
			top_p: float | None = None,
			max_tokens: int | None = None,
	) -> tuple[str | None, list[ChatCompletionMessageFunctionToolCall]]:
		"""
		发送消息并获取模型回复（可能包含 tool_calls）。

		与 chat() 的区别：附加 tools 参数，支持 Function Calling。
		当模型决定调用工具时，content 通常为 None，tool_calls 非空；
		当模型直接回复时，tool_calls 为 None，content 非空。
		网络层瞬时故障由 @retry 自动处理。

		Args:
			messages: OpenAI messages 格式列表。
			tools: OpenAI Function Calling tools 格式列表。
			tool_choice: 工具选择策略（"auto" / "none" / "required"）。
			temperature: 温度（None 则使用实例默认值）。
			top_p: 核采样阈值（None 则使用实例默认值）。
			max_tokens: 最大输出 token 数（None 则使用实例默认值）。

		Returns:
			(content, tool_calls) 元组：
			  - content: 模型文本回复（可能为 None）
			  - tool_calls: 工具调用列表，每项含 id/function.name/function.arguments
		"""
		completion = self._client.chat.completions.create(
			model=self.model,
			messages=messages,
			tools=tools,
			tool_choice=tool_choice,
			temperature=temperature if temperature is not None else self._temperature,
			top_p=top_p if top_p is not None else self._top_p,
			max_tokens=max_tokens if max_tokens is not None else self._max_tokens,
		)

		choice = completion.choices[0]
		message = choice.message

		content: str | None = message.content
		tool_calls: list[ChatCompletionMessageFunctionToolCall] = []

		# 最终答复是自然语言，不能做 JSON 修复；只有 tool_calls.function.arguments 才是 JSON。
		if message.tool_calls:
			for tc in message.tool_calls:
				if isinstance(tc, ChatCompletionMessageFunctionToolCall):
					tool_calls.append(tc)

		return content, tool_calls


