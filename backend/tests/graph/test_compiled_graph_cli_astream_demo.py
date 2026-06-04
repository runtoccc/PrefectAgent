from __future__ import annotations
import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.messages import HumanMessage

from graph.node_utils import find_context_checkpoint_id_by_user_round
from graph.server import close_graph_resources, get_compiled_graph


def to_loggable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {key: to_loggable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_loggable(item) for item in value]
    if hasattr(value, "model_dump"):
        return to_loggable(value.model_dump())
    return repr(value)


def sanitize_message_for_log(message):
    if not isinstance(message, dict):
        return message

    message_type = message.get("type")
    if message_type == "remove":
        return {
            key: value
            for key, value in {
                "type": "remove",
                "id": message.get("id"),
            }.items()
            if value is not None
        }

    sanitized = {
        key: value
        for key, value in {
            "type": message_type,
            "content": message.get("content"),
            "name": message.get("name"),
            "id": message.get("id"),
            "tool_call_id": message.get("tool_call_id"),
            "status": message.get("status"),
            "tool_calls": message.get("tool_calls"),
            "invalid_tool_calls": message.get("invalid_tool_calls"),
            "usage_metadata": message.get("usage_metadata"),
        }.items()
        if value not in (None, "", [], {})
    }

    additional_kwargs = message.get("additional_kwargs")
    if isinstance(additional_kwargs, dict):
        sanitized_additional_kwargs = {}
        reasoning_content = additional_kwargs.get("reasoning_content")
        if reasoning_content:
            sanitized_additional_kwargs["reasoning_content"] = reasoning_content
        user_round = additional_kwargs.get("user_round")
        if user_round is not None:
            sanitized_additional_kwargs["user_round"] = user_round
        if sanitized_additional_kwargs:
            sanitized["additional_kwargs"] = sanitized_additional_kwargs

    return sanitized


def sanitize_node_output_for_log(runnable_name: str, output):
    if not isinstance(output, dict):
        return output

    messages = output.get("messages")
    if runnable_name == "compress_context" and isinstance(messages, list):
        removed_message_ids = []
        summary = None
        for message in messages:
            if not isinstance(message, dict):
                continue
            if message.get("type") == "remove" and message.get("id"):
                removed_message_ids.append(message["id"])
            elif message.get("type") == "system" and message.get("content"):
                summary = message["content"]

        return {
            key: value
            for key, value in {
                "removed_message_ids": removed_message_ids or None,
                "summary": summary,
                "round_count": output.get("round_count"),
                "user_round": output.get("user_round"),
            }.items()
            if value is not None
        }

    sanitized_output = {
        key: value for key, value in output.items() if key != "messages"
    }
    if isinstance(messages, list):
        sanitized_output["messages"] = [
            sanitize_message_for_log(message) for message in messages
        ]
    return sanitized_output


GRAPH_NODE_NAMES = {
    "parse_question",
    "resolve_entities",
    "dispatch_retrievals",
    "retrieve_network",
    "retrieve_literature",
    "join_retrievals",
    "retrieve_special",
    "normalize_evidence",
    "preview_evidence",
    "summarize_answer",
    "finalize_no_gene",
    "compress_context",
}


def emit_stream_chunk(current_label: str | None, label: str, text: str) -> str:
    if not text:
        return current_label
    if current_label != label:
        if current_label is not None:
            print()
        print(f"[{label}] ", end="", flush=True)
    print(text, end="", flush=True)
    return label


def emit_tool_calls_snapshot(current_label: str | None, text: str) -> str:
    if not text:
        return current_label
    if current_label != "tool_calls":
        if current_label is not None:
            print()
        print("[tool_calls] ", end="", flush=True)
    else:
        print()
    print(text, end="", flush=True)
    return "tool_calls"


def tool_call_chunk_key(chunk: dict, fallback_index: int) -> str:
    index = chunk.get("index")
    if index is not None:
        return f"index:{index}"

    tool_call_id = chunk.get("id")
    if tool_call_id:
        return f"id:{tool_call_id}"

    return f"fallback:{fallback_index}"


def merge_tool_call_chunks(tool_call_chunks: list[dict]) -> list[dict]:
    merged_by_key = {}
    ordered_keys = []
    next_fallback_index = 0

    for chunk in tool_call_chunks:
        key = tool_call_chunk_key(chunk, next_fallback_index)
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


def extract_round_count(payload) -> str:
    if not isinstance(payload, dict):
        return "None"
    return str(payload.get("round_count"))


def resolve_node_context(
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


async def get_latest_user_round(graph, conversation_id: str) -> int:
    config = {"configurable": {"thread_id": conversation_id}}
    async for snapshot in graph.aget_state_history(config, limit=1):
        return int(snapshot.values.get("user_round", 0) or 0)
    return 0


async def run_demo() -> None:
    graph = await get_compiled_graph()
    conversation_input = input(
        "conversation_id（输入 n 自动生成新会话）> "
    ).strip()
    if not conversation_input or conversation_input.lower() == "n":
        conversation_id = str(uuid4())
        user_round = 1
        checkpoint_id = None
    else:
        conversation_id = conversation_input
        user_round_input = input(
            "user_round（输入 n 加载最新记忆；输入整数表示本轮是第几轮，程序会用上一轮记录恢复上下文）> "
        ).strip()
        if not user_round_input or user_round_input.lower() == "n":
            latest_user_round = await get_latest_user_round(graph, conversation_id)
            user_round = latest_user_round + 1
            checkpoint_id = None
        else:
            user_round = int(user_round_input)
            checkpoint_id = await find_context_checkpoint_id_by_user_round(
                graph,
                conversation_id,
                user_round,
            )

    print("=== LangGraph 编译图 CLI 多轮对话 Demo ===")
    print(f"conversation_id={conversation_id}")
    print(f"user_round={user_round}")
    print(f"checkpoint_id={checkpoint_id}")
    print("输入 exit() 退出。\n")

    try:
        while True:
            user_input = input("User> ").strip()
            if user_input == "exit()":
                print("退出对话。")
                break
            if not user_input:
                continue

            response_chunks = []
            streamed_tool_call_chunks = []
            current_stream_label = None
            node_run_id_to_name = {}
            config = {"configurable": {"thread_id": conversation_id}}
            if checkpoint_id:
                config["configurable"]["checkpoint_id"] = checkpoint_id

            async for event in graph.astream_events(
                {
                    "messages": [
                        HumanMessage(
                            content=user_input,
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

                if event_name == "on_chain_start" and runnable_name in GRAPH_NODE_NAMES:
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    if isinstance(run_id, str):
                        node_run_id_to_name[run_id] = runnable_name
                    state_input = to_loggable(event_data.get("input"))
                    print(
                        "\n[node_start] "
                        f"name={runnable_name} "
                        f"node_run_id={run_id} "
                        f"round_count={extract_round_count(state_input)}"
                    )

                elif event_name == "on_chat_model_stream":
                    chunk = event_data.get("chunk")
                    if chunk is None:
                        continue
                    node_name, node_run_id = resolve_node_context(
                        run_id=run_id if isinstance(run_id, str) else None,
                        parent_ids=[str(parent_id) for parent_id in parent_ids],
                        node_run_id_to_name=node_run_id_to_name,
                    )

                    content = getattr(chunk, "content", "")
                    reasoning = getattr(chunk, "additional_kwargs", {}).get(
                        "reasoning_content", ""
                    )
                    tool_call_chunks = getattr(chunk, "tool_call_chunks", [])

                    if reasoning:
                        current_stream_label = emit_stream_chunk(
                            current_stream_label,
                            f"reasoning:{node_name or 'unknown'}",
                            reasoning,
                        )

                    if content:
                        current_stream_label = emit_stream_chunk(
                            current_stream_label,
                            f"content:{node_name or 'unknown'}",
                            content,
                        )
                        if node_name == "summarize_answer":
                            response_chunks.append(content)

                    if tool_call_chunks:
                        streamed_tool_call_chunks.extend(
                            to_loggable(tool_call_chunks)
                        )
                        merged_tool_calls = merge_tool_call_chunks(
                            streamed_tool_call_chunks
                        )
                        current_stream_label = emit_tool_calls_snapshot(
                            current_stream_label,
                            json.dumps(merged_tool_calls, ensure_ascii=False),
                        )

                elif event_name == "on_tool_start":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    node_name, node_run_id = resolve_node_context(
                        run_id=run_id if isinstance(run_id, str) else None,
                        parent_ids=[str(parent_id) for parent_id in parent_ids],
                        node_run_id_to_name=node_run_id_to_name,
                    )
                    print(
                        "[tool_start] "
                        f"node={node_name} "
                        f"node_run_id={node_run_id} "
                        f"name={runnable_name} "
                        f"input={json.dumps(to_loggable(event_data.get('input')), ensure_ascii=False)}"
                    )

                elif event_name == "on_tool_end":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    node_name, node_run_id = resolve_node_context(
                        run_id=run_id if isinstance(run_id, str) else None,
                        parent_ids=[str(parent_id) for parent_id in parent_ids],
                        node_run_id_to_name=node_run_id_to_name,
                    )
                    print(
                        "[tool_end] "
                        f"node={node_name} "
                        f"node_run_id={node_run_id} "
                        f"name={runnable_name} "
                        f"output={json.dumps(to_loggable(event_data.get('output')), ensure_ascii=False)}"
                    )

                elif event_name == "on_chain_end" and runnable_name in GRAPH_NODE_NAMES:
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    state_output = sanitize_node_output_for_log(
                        runnable_name,
                        to_loggable(event_data.get("output")),
                    )
                    print(
                        "[node_end] "
                        f"name={runnable_name} "
                        f"node_run_id={run_id} "
                        f"round_count={extract_round_count(state_output)} "
                        f"output={json.dumps(state_output, ensure_ascii=False)}"
                    )
                    if isinstance(run_id, str):
                        node_run_id_to_name.pop(run_id, None)

            full_response = "".join(response_chunks).strip()
            if current_stream_label is not None:
                print()
            print(f"[assistant_full] {full_response}\n")
            user_round += 1
            checkpoint_id = None
    finally:
        await close_graph_resources()


if __name__ == "__main__":
    asyncio.run(run_demo())
