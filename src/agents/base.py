"""
Base LLM Agent implementation.

All agents inherit from this base class which provides:
- LLM client initialization
- Tool binding
- Version-tolerant tool-calling execution loop
- Structured output parsing
"""

from __future__ import annotations

import json
from typing import Any, Optional, Type

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic
from pydantic import BaseModel

from src.utils.config import get_settings


def get_llm(
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
) -> BaseChatModel:
    """
    Get the configured LLM client.

    Supports OpenAI and Anthropic models.
    """
    settings = get_settings()

    model = model_name or settings.model_name
    temp = temperature if temperature is not None else settings.temperature

    # Determine provider from model name
    if model.startswith("claude"):
        if not settings.anthropic_api_key:
            raise ValueError(
                "ANTHROPIC_API_KEY is required for Claude models. "
                "Set it in your .env file."
            )
        return ChatAnthropic(
            model=model,
            temperature=temp,
            api_key=settings.anthropic_api_key,
            max_tokens=4096,
        )

    # Default to OpenAI
    if not settings.openai_api_key:
        raise ValueError(
            "OPENAI_API_KEY is required for OpenAI models. "
            "Set it in your .env file."
        )
    return ChatOpenAI(
        model=model,
        temperature=temp,
        api_key=settings.openai_api_key,
    )


class BaseAgent:
    """
    Base class for LLM-powered agents.

    Each agent has:
    - A system prompt defining its role
    - A set of tools it can use
    - Methods to invoke the LLM (with or without tool execution)
    - Methods to parse responses into structured outputs
    """

    name: str = "base_agent"
    system_prompt: str = "You are a helpful assistant."

    def __init__(
        self,
        tools: Optional[list[BaseTool]] = None,
        model_name: Optional[str] = None,
        temperature: Optional[float] = None,
    ):
        self.llm = get_llm(model_name, temperature)
        self.tools: list[BaseTool] = tools or []

        # Bind tools if present (model will emit tool calls)
        self.llm_with_tools = self.llm.bind_tools(self.tools) if self.tools else self.llm

        # Fast lookup by tool name
        self._tool_map: dict[str, BaseTool] = {t.name: t for t in self.tools}

    def get_messages(self, user_message: str) -> list:
        """Build message list with system prompt."""
        return [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=user_message),
        ]

    async def invoke(self, user_message: str) -> Any:
        """
        Invoke the LLM with a user message.

        Returns the LLM response (may include tool calls).
        """
        messages = self.get_messages(user_message)
        return await self.llm_with_tools.ainvoke(messages)

    async def invoke_tool_loop(self, user_message: str, max_iterations: int = 10) -> str:
        """
        Execute a simple, version-tolerant tool-calling loop.

        This avoids LangChain agent/executor APIs that frequently change.
        It relies only on langchain-core message/tool semantics:
        - model emits tool calls (AIMessage.tool_calls)
        - we execute tools and append ToolMessage results
        - repeat until model returns a final answer with no tool calls
        """
        messages = self.get_messages(user_message)

        for _ in range(max_iterations):
            ai_msg = await self.llm_with_tools.ainvoke(messages)
            messages.append(ai_msg)

            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                return (getattr(ai_msg, "content", "") or "").strip()

            for tc in tool_calls:
                # Support both ToolCall objects and dicts
                if isinstance(tc, dict):
                    tool_name = tc.get("name")
                    tool_args = tc.get("args") or {}
                    tool_call_id = tc.get("id") or tc.get("tool_call_id")
                else:
                    tool_name = getattr(tc, "name", None)
                    tool_args = getattr(tc, "args", None) or {}
                    tool_call_id = getattr(tc, "id", None) or getattr(tc, "tool_call_id", None)

                tool = self._tool_map.get(tool_name or "")
                if not tool:
                    tool_result: Any = {"error": f"Tool not found: {tool_name}"}
                else:
                    try:
                        if hasattr(tool, "ainvoke"):
                            tool_result = await tool.ainvoke(tool_args)
                        else:
                            tool_result = tool.invoke(tool_args)
                    except Exception as e:
                        tool_result = {"error": f"Tool '{tool_name}' failed: {type(e).__name__}: {e}"}

                # ToolMessage content must be a string
                if isinstance(tool_result, str):
                    content = tool_result
                else:
                    content = json.dumps(tool_result, ensure_ascii=False, default=str)

                messages.append(ToolMessage(content=content, tool_call_id=str(tool_call_id)))

        raise RuntimeError(f"Tool loop exceeded max_iterations={max_iterations}")

    async def invoke_with_structured_output(
        self,
        user_message: str,
        output_schema: Type[BaseModel],
    ) -> BaseModel:
        """
        Invoke the LLM and parse response into a structured output.
        """
        llm_structured = self.llm.with_structured_output(output_schema)
        messages = self.get_messages(user_message)
        return await llm_structured.ainvoke(messages)
