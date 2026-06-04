from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from chat.schemas import (
    ChatRequest,
    ChatRequestType,
    GraphConfig,
    RetryConfigResult,
    RetryMessagesResult,
    RetryResolution,
)
from chat.service import build_graph_config_for_run_or_restart, build_retry_messages_or_graph_config

RESERVED_GRAPH_NODE_NAMES = {"__start__", "__end__"}
MAIN_GRAPH_NODE_NAMES = {
    "classify_request",
    "general_qa",
    "run_kg_subgraph",
    "compress_context",
}
KG_SUBGRAPH_NODE_NAMES = {
    "kg_react_thinker",
    "kg_tool_executor",
    "kg_tool_error_handler",
    "kg_context_compressor",
    "kg_evidence_assembler",
    "kg_finalize",
    "kg_react_memory_summarizer",
}
KNOWN_GRAPH_NODE_NAMES = MAIN_GRAPH_NODE_NAMES | KG_SUBGRAPH_NODE_NAMES


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_loggable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {key: _to_loggable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_loggable(item) for item in value]
    if hasattr(value, "model_dump"):
        return _to_loggable(value.model_dump())
    return repr(value)


def _build_sse_frame(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _summarize_node_output(output):
    if not isinstance(output, dict):
        return _to_loggable(output)

    summarized = {}
    for key, value in output.items():
        if key == "messages":
            if isinstance(value, list):
                summarized["message_count"] = len(value)
            continue
        if key.endswith("_rows") and isinstance(value, list):
            summarized[f"{key}_count"] = len(value)
            continue
        if key == "evidence_packets" and isinstance(value, list):
            summarized["evidence_packet_count"] = len(value)
            continue
        summarized[key] = _to_loggable(value)
    return summarized


def _summarize_chat_model_io(value):
    if value is None:
        return None
    if isinstance(value, list):
        return {
            "message_count": len(value),
            "messages": _to_loggable(value),
        }
    if hasattr(value, "content") or hasattr(value, "tool_calls"):
        return _to_loggable(value)
    return _to_loggable(value)


def _tool_call_chunk_key(chunk: dict, fallback_index: int) -> str:
    index = chunk.get("index")
    if index is not None:
        return f"index:{index}"

    tool_call_id = chunk.get("id")
    if tool_call_id:
        return f"id:{tool_call_id}"

    return f"fallback:{fallback_index}"


def _merge_tool_call_chunks(tool_call_chunks: list[dict]) -> list[dict]:
    merged_by_key: dict[str, dict] = {}
    ordered_keys: list[str] = []
    next_fallback_index = 0

    for chunk in tool_call_chunks:
        key = _tool_call_chunk_key(chunk, next_fallback_index)
        if key.startswith("fallback:"):
            next_fallback_index += 1

        if key not in merged_by_key:
            merged_by_key[key] = {
                "id": chunk.get("id"),
                "index": chunk.get("index"),
                "type": "function",
                "function": {
                    "name": chunk.get("name") or "",
                    "arguments": chunk.get("args") or "",
                },
            }
            ordered_keys.append(key)
            continue

        merged_tool_call = merged_by_key[key]
        merged_function = merged_tool_call["function"]

        if chunk.get("name"):
            merged_function["name"] = chunk["name"]

        if chunk.get("args"):
            merged_function["arguments"] += chunk["args"]

        if chunk.get("id") and not merged_tool_call.get("id"):
            merged_tool_call["id"] = chunk["id"]

        if chunk.get("index") is not None and merged_tool_call.get("index") is None:
            merged_tool_call["index"] = chunk["index"]

    return [merged_by_key[key] for key in ordered_keys]


def _enqueue_pending_tool_call_ids(
    *,
    streamed_tool_call_chunks: list[dict],
    pending_tool_call_ids_by_name: dict[str, list[str | None]],
    queued_tool_call_ids: set[str],
) -> None:
    # `tool_call_chunks` only helps correlate `tool_call_id` internally.
    # They are never emitted to the frontend as standalone SSE payloads.
    merged_tool_calls = _merge_tool_call_chunks(streamed_tool_call_chunks)
    for merged_tool_call in merged_tool_calls:
        tool_call_id = merged_tool_call.get("id")
        function_payload = merged_tool_call.get("function", {})
        tool_name = function_payload.get("name") if isinstance(function_payload, dict) else None
        if not tool_call_id or not tool_name or tool_call_id in queued_tool_call_ids:
            continue
        pending_tool_call_ids_by_name.setdefault(tool_name, []).append(tool_call_id)
        queued_tool_call_ids.add(tool_call_id)


def _get_graph_node_names(graph) -> set[str]:
    nodes = getattr(graph, "nodes", None)
    known_node_names = set(KNOWN_GRAPH_NODE_NAMES)
    if isinstance(nodes, dict):
        return known_node_names | {
            str(name)
            for name in nodes.keys()
            if isinstance(name, str) and name not in RESERVED_GRAPH_NODE_NAMES
        }
    return known_node_names


def _resolve_node_context(
    *,
    run_id: str | None,
    parent_ids: list[str],
    node_run_id_to_name: dict[str, str],
) -> tuple[str | None, str | None]:
    if run_id and run_id in node_run_id_to_name:
        return node_run_id_to_name[run_id], run_id

    for parent_run_id in reversed(parent_ids):
        if parent_run_id in node_run_id_to_name:
            return node_run_id_to_name[parent_run_id], parent_run_id

    return None, None


async def _get_latest_user_round(graph, conversation_id: str) -> int:
    config = {"configurable": {"thread_id": conversation_id}}
    async for snapshot in graph.aget_state_history(config, limit=1):
        return int(snapshot.values.get("user_round", 0) or 0)
    return 0


def _build_request_base(payload: ChatRequest, user_round: int) -> dict[str, str | int]:
    return {
        "conversation_id": str(payload.conversation_id),
        "user_id": str(payload.user_id),
        "user_round": user_round,
        "request_type": payload.type.value,
    }


async def _stream_graph_execution_sse(
    graph,
    payload: ChatRequest,
    *,
    user_round: int,
    config: GraphConfig,
) -> AsyncIterator[str]:
    graph_node_names = _get_graph_node_names(graph)
    request_base = _build_request_base(payload, user_round)
    streamed_tool_call_chunks: list[dict] = []
    pending_tool_call_ids_by_name: dict[str, list[str | None]] = {}
    queued_tool_call_ids: set[str] = set()
    active_tool_call_id_by_run_id: dict[str, str | None] = {}
    node_run_id_to_name: dict[str, str] = {}

    async for event in graph.astream_events(
        {
            "messages": [
                HumanMessage(
                    content=payload.message,
                    additional_kwargs={"user_round": user_round},
                )
            ],
            "user_round": user_round,
        },
        config=config,
        version="v2",
    ):
        event_name = event.get("event", "")
        event_data = event.get("data", {})
        runnable_name = event.get("name", "")
        run_id = event.get("run_id")
        parent_ids = event.get("parent_ids", [])
        parent_ids = parent_ids if isinstance(parent_ids, list) else []
        timestamp = _utc_timestamp()

        if event_name == "on_chain_start" and runnable_name in graph_node_names:
            if isinstance(run_id, str):
                node_run_id_to_name[run_id] = runnable_name
            yield _build_sse_frame(
                "node_start",
                {
                    **request_base,
                    "event": "node_start",
                    "name": runnable_name,
                    "node_name": runnable_name,
                    "node_run_id": run_id,
                    "timestamp": timestamp,
                },
            )
            continue

        if event_name == "on_chat_model_start":
            node_name, node_run_id = _resolve_node_context(
                run_id=run_id if isinstance(run_id, str) else None,
                parent_ids=[str(parent_id) for parent_id in parent_ids],
                node_run_id_to_name=node_run_id_to_name,
            )
            yield _build_sse_frame(
                "on_chat_model_start",
                {
                    **request_base,
                    "event": "on_chat_model_start",
                    "name": runnable_name,
                    "model_name": runnable_name,
                    "node_name": node_name,
                    "node_run_id": node_run_id,
                    "model_input": _summarize_chat_model_io(event_data.get("input")),
                    "timestamp": timestamp,
                },
            )
            continue

        if event_name == "on_chat_model_stream":
            chunk = event_data.get("chunk")
            if chunk is None:
                continue
            node_name, node_run_id = _resolve_node_context(
                run_id=run_id if isinstance(run_id, str) else None,
                parent_ids=[str(parent_id) for parent_id in parent_ids],
                node_run_id_to_name=node_run_id_to_name,
            )

            tool_call_chunks = getattr(chunk, "tool_call_chunks", [])
            if tool_call_chunks:
                streamed_tool_call_chunks.extend(_to_loggable(tool_call_chunks))
                _enqueue_pending_tool_call_ids(
                    streamed_tool_call_chunks=streamed_tool_call_chunks,
                    pending_tool_call_ids_by_name=pending_tool_call_ids_by_name,
                    queued_tool_call_ids=queued_tool_call_ids,
                )

            reasoning = getattr(chunk, "additional_kwargs", {}).get(
                "reasoning_content",
                "",
            )
            if reasoning:
                yield _build_sse_frame(
                    "on_chat_model_stream",
                    {
                        **request_base,
                        "event": "on_chat_model_stream",
                        "name": runnable_name,
                        "model_name": runnable_name,
                        "node_name": node_name,
                        "node_run_id": node_run_id,
                        "kind": "reasoning",
                        "content": reasoning,
                        "timestamp": timestamp,
                    },
                )

            content = getattr(chunk, "content", "")
            if content:
                yield _build_sse_frame(
                    "on_chat_model_stream",
                    {
                        **request_base,
                        "event": "on_chat_model_stream",
                        "name": runnable_name,
                        "model_name": runnable_name,
                        "node_name": node_name,
                        "node_run_id": node_run_id,
                        "kind": "content",
                        "content": content,
                        "timestamp": timestamp,
                    },
                )

            continue

        if event_name == "on_chat_model_end":
            node_name, node_run_id = _resolve_node_context(
                run_id=run_id if isinstance(run_id, str) else None,
                parent_ids=[str(parent_id) for parent_id in parent_ids],
                node_run_id_to_name=node_run_id_to_name,
            )
            yield _build_sse_frame(
                "on_chat_model_end",
                {
                    **request_base,
                    "event": "on_chat_model_end",
                    "name": runnable_name,
                    "model_name": runnable_name,
                    "node_name": node_name,
                    "node_run_id": node_run_id,
                    "model_output": _summarize_chat_model_io(event_data.get("output")),
                    "timestamp": timestamp,
                },
            )
            continue

        if event_name == "on_tool_start":
            node_name, node_run_id = _resolve_node_context(
                run_id=run_id if isinstance(run_id, str) else None,
                parent_ids=[str(parent_id) for parent_id in parent_ids],
                node_run_id_to_name=node_run_id_to_name,
            )
            tool_call_id = None
            pending_tool_call_ids = pending_tool_call_ids_by_name.get(runnable_name, [])
            if pending_tool_call_ids:
                tool_call_id = pending_tool_call_ids.pop(0)

            if isinstance(run_id, str):
                active_tool_call_id_by_run_id[run_id] = tool_call_id

            yield _build_sse_frame(
                "on_tool_start",
                {
                    **request_base,
                    "event": "on_tool_start",
                    "name": runnable_name,
                    "node_name": node_name,
                    "node_run_id": node_run_id,
                    "tool_call_id": tool_call_id,
                    "tool_input": _to_loggable(event_data.get("input")),
                    "timestamp": timestamp,
                },
            )
            continue

        if event_name == "on_tool_end":
            node_name, node_run_id = _resolve_node_context(
                run_id=run_id if isinstance(run_id, str) else None,
                parent_ids=[str(parent_id) for parent_id in parent_ids],
                node_run_id_to_name=node_run_id_to_name,
            )
            tool_call_id = active_tool_call_id_by_run_id.pop(run_id, None) if isinstance(run_id, str) else None
            yield _build_sse_frame(
                "on_tool_end",
                {
                    **request_base,
                    "event": "on_tool_end",
                    "name": runnable_name,
                    "node_name": node_name,
                    "node_run_id": node_run_id,
                    "tool_call_id": tool_call_id,
                    "tool_output": _to_loggable(event_data.get("output")),
                    "timestamp": timestamp,
                },
            )
            continue

        if event_name == "on_chain_end" and runnable_name in graph_node_names:
            if isinstance(run_id, str):
                node_run_id_to_name.setdefault(run_id, runnable_name)
            yield _build_sse_frame(
                "node_end",
                {
                    **request_base,
                    "event": "node_end",
                    "name": runnable_name,
                    "node_name": runnable_name,
                    "node_run_id": run_id,
                    "node_output": _summarize_node_output(event_data.get("output")),
                    "timestamp": timestamp,
                },
            )
            if isinstance(run_id, str):
                node_run_id_to_name.pop(run_id, None)


def _iter_messages_after_first_human(messages: list[BaseMessage]) -> list[BaseMessage]:
    for index, message in enumerate(messages):
        if isinstance(message, HumanMessage):
            return messages[index + 1 :]
    return messages


async def _replay_retry_messages_sse(
    payload: ChatRequest,
    messages: list[BaseMessage],
) -> AsyncIterator[str]:
    if payload.user_round is None:
        raise ValueError("type=retry 时必须传 user_round。")

    request_base = _build_request_base(payload, payload.user_round)
    replay_messages = _iter_messages_after_first_human(messages)
    synthetic_node_name = "retry_replay"
    synthetic_node_run_id = f"retry-replay-{payload.user_round}"

    yield _build_sse_frame(
        "node_start",
        {
            **request_base,
            "event": "node_start",
            "name": synthetic_node_name,
            "node_name": synthetic_node_name,
            "node_run_id": synthetic_node_run_id,
            "timestamp": _utc_timestamp(),
        },
    )

    for message in replay_messages:
        timestamp = _utc_timestamp()

        if isinstance(message, AIMessage):
            reasoning = (message.additional_kwargs or {}).get("reasoning_content", "")
            if reasoning:
                yield _build_sse_frame(
                    "on_chat_model_stream",
                    {
                        **request_base,
                        "event": "on_chat_model_stream",
                        "node_name": synthetic_node_name,
                        "node_run_id": synthetic_node_run_id,
                        "kind": "reasoning",
                        "content": reasoning,
                        "timestamp": timestamp,
                    },
                )

            content = message.content
            if content:
                yield _build_sse_frame(
                    "on_chat_model_stream",
                    {
                        **request_base,
                        "event": "on_chat_model_stream",
                        "node_name": synthetic_node_name,
                        "node_run_id": synthetic_node_run_id,
                        "kind": "content",
                        "content": _to_loggable(content),
                        "timestamp": _utc_timestamp(),
                    },
                )

            if message.tool_calls:
                for tool_call in message.tool_calls:
                    yield _build_sse_frame(
                        "on_tool_start",
                        {
                            **request_base,
                            "event": "on_tool_start",
                            "name": tool_call.get("name"),
                            "node_name": synthetic_node_name,
                            "node_run_id": synthetic_node_run_id,
                            "tool_call_id": tool_call.get("id"),
                            "tool_input": _to_loggable(tool_call.get("args", {})),
                            "timestamp": _utc_timestamp(),
                        },
                    )
            continue

        if isinstance(message, ToolMessage):
            yield _build_sse_frame(
                "on_tool_end",
                {
                    **request_base,
                    "event": "on_tool_end",
                    "name": message.name,
                    "node_name": synthetic_node_name,
                    "node_run_id": synthetic_node_run_id,
                    "tool_call_id": getattr(message, "tool_call_id", None),
                    "tool_output": _to_loggable(message.content),
                    "timestamp": timestamp,
                },
            )

    yield _build_sse_frame(
        "node_end",
        {
            **request_base,
            "event": "node_end",
            "name": synthetic_node_name,
            "node_name": synthetic_node_name,
            "node_run_id": synthetic_node_run_id,
            "node_output": {
                "message_count": len(replay_messages),
            },
            "timestamp": _utc_timestamp(),
        },
    )



async def stream_graph_run_or_restart_sse(
    graph,
    payload: ChatRequest,
) -> AsyncIterator[str]:
    if payload.type not in {ChatRequestType.RUN, ChatRequestType.RESTART}:
        raise ValueError("当前生成器只处理 type=run 或 type=restart。")

    if payload.type == ChatRequestType.RUN:
        user_round = await _get_latest_user_round(graph, str(payload.conversation_id)) + 1
    else:
        if payload.user_round is None:
            raise ValueError("type=restart 时必须传 user_round。")
        user_round = payload.user_round

    config = await build_graph_config_for_run_or_restart(graph, payload)

    try:
        async for frame in _stream_graph_execution_sse(
            graph,
            payload,
            user_round=user_round,
            config=config,
        ):
            yield frame

        yield _build_sse_frame(
            "done",
            {
                **_build_request_base(payload, user_round),
                "event": "done",
                "timestamp": _utc_timestamp(),
            },
        )
    except Exception as exc:
        yield _build_sse_frame(
            "error",
            {
                **_build_request_base(payload, user_round),
                "event": "error",
                "message": str(exc),
                "error_type": type(exc).__name__,
                "timestamp": _utc_timestamp(),
            },
        )


async def stream_graph_retry_sse(
    graph,
    payload: ChatRequest,
) -> AsyncIterator[str]:
    if payload.type != ChatRequestType.RETRY:
        raise ValueError("当前生成器只处理 type=retry。")
    if payload.user_round is None:
        raise ValueError("type=retry 时必须传 user_round。")

    request_base = _build_request_base(payload, payload.user_round)

    try:
        resolution = await build_retry_messages_or_graph_config(graph, payload)
        if resolution["mode"] == "messages":
            async for frame in _replay_retry_messages_sse(
                payload,
                resolution["messages"],
            ):
                yield frame
        else:
            async for frame in _stream_graph_execution_sse(
                graph,
                payload,
                user_round=payload.user_round,
                config=resolution["config"],
            ):
                yield frame

        yield _build_sse_frame(
            "done",
            {
                **request_base,
                "event": "done",
                "timestamp": _utc_timestamp(),
            },
        )
    except Exception as exc:
        yield _build_sse_frame(
            "error",
            {
                **request_base,
                "event": "error",
                "message": str(exc),
                "error_type": type(exc).__name__,
                "timestamp": _utc_timestamp(),
            },
        )

__all__ = [
    "GraphConfig",
    "RetryMessagesResult",
    "RetryConfigResult",
    "RetryResolution",
    "build_graph_config_for_run_or_restart",
    "build_retry_messages_or_graph_config",
    "stream_graph_run_or_restart_sse",
    "stream_graph_retry_sse",
]
