"""A scripted LLM for offline SDK tests.

It proves *plumbing* (the session calls our tools with what the model sent, and tool outputs reach
the model); it says nothing about language understanding. Each ``chat()`` call consumes the next
scripted step in order. Adapted from livekit/agents ``tests/fake_llm.py``; it relies on the
internal ``LLMStream._event_ch`` channel, so re-check it when upgrading livekit-agents.
"""

import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

from livekit.agents.llm import (
    LLM,
    ChatChunk,
    ChatContext,
    ChoiceDelta,
    FunctionToolCall,
    LLMStream,
    Tool,
    ToolChoice,
)
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, APIConnectOptions
from livekit.agents.utils import shortuuid

NotGivenOrBool = Any  # NotGivenOr[...] aliases are not exported for typing in a stable place


@dataclass(frozen=True)
class Step:
    text: str = ""
    tool_calls: list[tuple[str, dict[str, Any]]] = field(
        default_factory=list[tuple[str, dict[str, Any]]]
    )


def say(text: str) -> Step:
    return Step(text=text)


def call(tool_name: str, /, **arguments: Any) -> Step:
    return Step(tool_calls=[(tool_name, arguments)])


class ScriptedLLM(LLM[Literal["metrics_collected", "error"]]):
    def __init__(self, steps: list[Step]) -> None:
        super().__init__()
        self._steps: deque[Step] = deque(steps)

    @property
    def remaining(self) -> int:
        return len(self._steps)

    def next_step(self) -> Step | None:
        return self._steps.popleft() if self._steps else None

    def chat(
        self,
        *,
        chat_ctx: ChatContext,
        tools: list[Tool] | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls: NotGivenOrBool = NOT_GIVEN,
        tool_choice: ToolChoice | Any = NOT_GIVEN,
        extra_kwargs: Any = NOT_GIVEN,
    ) -> LLMStream:
        return _ScriptedStream(
            self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options
        )


class _ScriptedStream(LLMStream):
    def __init__(
        self,
        llm: ScriptedLLM,
        *,
        chat_ctx: ChatContext,
        tools: list[Tool],
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(llm, chat_ctx=chat_ctx, tools=tools, conn_options=conn_options)  # pyright: ignore[reportUnknownMemberType]  # SDK types LLMStream.__init__ with an unbound LLM generic
        self._scripted = llm

    async def _run(self) -> None:
        step = self._scripted.next_step()
        if step is None:
            return
        tool_calls = [
            FunctionToolCall(name=name, arguments=json.dumps(args), call_id=shortuuid("call_"))
            for name, args in step.tool_calls
        ]
        self._event_ch.send_nowait(
            ChatChunk(
                id=shortuuid("chunk_"),
                delta=ChoiceDelta(
                    role="assistant", content=step.text or None, tool_calls=tool_calls
                ),
            )
        )
