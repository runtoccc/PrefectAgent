from __future__ import annotations

from typing import Annotated, Any, Literal, NotRequired, Sequence, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class MainGraphState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    round_count: int
    user_round: int
    summary: NotRequired[str]
    mode: NotRequired[Literal["general", "graph"]]
    classify_result: NotRequired[dict[str, Any]]


class KGSubgraphState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    user_round: int
    tools_name: NotRequired[list[str]]
    evidence: NotRequired[list[dict[str, Any]]]
    react_summary: NotRequired[str]
    tool_errors: NotRequired[list[dict[str, Any]]]
    react_turn_count: NotRequired[int]
    consecutive_tool_error_count: NotRequired[int]


ConversationState = MainGraphState
