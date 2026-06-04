from __future__ import annotations

from typing import Optional

from langchain_core.messages import AIMessage, RemoveMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

from graph.kg_subgraph_node_utils import (
    build_evidence_payload,
    build_finalize_messages,
    build_final_react_summary_messages,
    build_periodic_compression_plan,
    build_periodic_react_summary_messages,
    build_react_thinker_messages,
    get_last_ai_message,
    normalize_summary_text,
    serialize_tool_error,
    sanitize_react_ai_message,
    serialize_tool_output,
    sanitize_subgraph_ai_message,
    with_user_round,
)
from graph.state import KGSubgraphState
from graph.tool_registry import get_registered_tool_schemas, invoke_registered_tool
from infra.neo4j import get_neo4j_session
from infra.model_client import get_chat_model


# ReAct 思考智能体，负责基于上下文决定直接回答还是调用工具。
async def kg_react_thinker(
    state: KGSubgraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    user_round = state.get("user_round", 0)
    react_turn = state.get("react_turn_count", 0) + 1
    llm = get_chat_model().bind(
        tools=get_registered_tool_schemas(),
        tool_choice="auto",
    )
    response = await llm.ainvoke(build_react_thinker_messages(state), config=config)
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    return {
        "messages": [sanitize_react_ai_message(response, user_round, react_turn)],
        "react_turn_count": react_turn,
    }


# 执行思考智能体给出的 tool_calls，并把结果写回消息状态。
async def kg_tool_executor(
    state: KGSubgraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    user_round = state.get("user_round", 0)
    react_turn = state.get("react_turn_count", 0)
    last_ai_message = get_last_ai_message(state)
    if last_ai_message is None or not last_ai_message.tool_calls:
        return {}

    executed_tools = list(state.get("tools_name", []))
    tool_messages: list[ToolMessage] = []
    tool_errors: list[dict[str, str]] = []
    async with get_neo4j_session() as session:
        for tool_call in last_ai_message.tool_calls:
            tool_name = str(tool_call.get("name") or "")
            tool_call_id = str(tool_call.get("id") or "")
            if not tool_name or not tool_call_id:
                continue

            tool_args = {
                **dict(tool_call.get("args") or {}),
                "session": session,
            }
            try:
                tool_output = await invoke_registered_tool(
                    tool_name,
                    tool_args,
                    config=config,
                )
            except Exception as exc:
                tool_errors.append(
                    {
                        "tool_name": tool_name,
                        "tool_call_id": tool_call_id,
                        "tool_args": dict(tool_call.get("args") or {}),
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                    }
                )
                continue

            executed_tools.append(tool_name)
            tool_messages.append(
                with_user_round(
                    ToolMessage(
                        content=serialize_tool_output(tool_output),
                        tool_call_id=tool_call_id,
                        name=tool_name,
                    ),
                    user_round,
                    react_turn=react_turn,
                )
            )
    return {
        "messages": tool_messages,
        "tools_name": executed_tools,
        "tool_errors": tool_errors,
        "consecutive_tool_error_count": (
            state.get("consecutive_tool_error_count", 0) + 1 if tool_errors else 0
        ),
    }


async def kg_tool_error_handler(
    state: KGSubgraphState,
    _config: Optional[RunnableConfig] = None,
) -> dict:
    user_round = state.get("user_round", 0)
    react_turn = state.get("react_turn_count", 0)
    error_messages: list[ToolMessage] = []
    for item in state.get("tool_errors", []):
        tool_name = str(item.get("tool_name") or "")
        tool_call_id = str(item.get("tool_call_id") or "")
        if not tool_name or not tool_call_id:
            continue
        error_messages.append(
            with_user_round(
                ToolMessage(
                    content=serialize_tool_error(
                        tool_name=tool_name,
                        tool_args=dict(item.get("tool_args") or {}),
                        error_type=str(item.get("error_type") or "ToolExecutionError"),
                        error_message=str(item.get("error_message") or "Unknown tool error"),
                    ),
                    tool_call_id=tool_call_id,
                    name=tool_name,
                ),
                user_round,
                react_turn=react_turn,
            )
        )
    return {
        "messages": error_messages,
        "tool_errors": [],
    }


async def kg_context_compressor(
    state: KGSubgraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    archived_messages, removable_ids = build_periodic_compression_plan(state)
    if not archived_messages or not removable_ids:
        return {}
    llm = get_chat_model()
    response = await llm.ainvoke(
        build_periodic_react_summary_messages(state, archived_messages),
        config=config,
    )
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    updated_summary = normalize_summary_text(str(response.content))
    if updated_summary is None:
        return {}
    return {
        "react_summary": updated_summary,
        "messages": [RemoveMessage(id=message_id) for message_id in removable_ids],
    }


# 将工具执行阶段的结果整理为统一 evidence 结构。
async def kg_evidence_assembler(
    state: KGSubgraphState,
    _config: Optional[RunnableConfig] = None,
) -> dict:
    return {
        "evidence": build_evidence_payload(state),
    }


# 基于当前用户问题和 evidence 生成子图最终结果与消息。
async def kg_finalize(
    state: KGSubgraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    user_round = state.get("user_round", 0)
    llm = get_chat_model()
    response = await llm.ainvoke(build_finalize_messages(state), config=config)
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    return {
        "messages": [
            sanitize_subgraph_ai_message(response, user_round)
        ],
    }


async def kg_react_memory_summarizer(
    state: KGSubgraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    llm = get_chat_model()
    response = await llm.ainvoke(
        build_final_react_summary_messages(state),
        config=config,
    )
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    updated_summary = normalize_summary_text(str(response.content))
    if updated_summary is None:
        return {}
    return {
        "react_summary": updated_summary,
    }
