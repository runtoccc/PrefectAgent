from __future__ import annotations

from typing import Any, Optional

from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from graph.main_graph_node_utils import (
    build_classification_messages,
    build_runtime_messages,
    compress_main_graph_context,
    extract_new_messages,
    parse_and_validate_classification_result,
    sanitize_state_ai_message,
    with_user_round,
)
from graph.state import MainGraphState
from infra.model_client import get_chat_model


async def classify_request(
    state: MainGraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    messages = list(state.get("messages", []))
    llm = get_chat_model()
    response = await llm.ainvoke(
        build_classification_messages(messages, state.get("summary")),
        config=config,
    )
    response_text = response.content if isinstance(response.content, str) else str(response.content)
    classify_result = parse_and_validate_classification_result(response_text)
    return {
        "mode": classify_result["mode"],
        "classify_result": classify_result,
        "round_count": state.get("round_count", 0) + 1,
        "user_round": state.get("user_round", 0),
    }


async def general_qa(
    state: MainGraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    user_round = state.get("user_round", 0)
    messages = build_runtime_messages(state)
    llm = get_chat_model()
    response = await llm.ainvoke(messages, config=config)
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    return {
        "messages": [sanitize_state_ai_message(response, user_round)],
        "round_count": state.get("round_count", 0) + 1,
        "user_round": user_round,
    }


async def run_kg_subgraph(
    state: MainGraphState,
    config: Optional[RunnableConfig] = None,
) -> dict[str, Any]:
    from graph.server import get_compiled_kg_subgraph
    input_messages = build_runtime_messages(state)
    print(input_messages)
    user_round = state.get("user_round", 0)
    compiled_kg_subgraph = await get_compiled_kg_subgraph()
    subgraph_state = await compiled_kg_subgraph.ainvoke(
        {
            "messages": input_messages,
            "user_round": user_round,
        },
        config=config,
    )
    output_messages = list(subgraph_state.get("messages", []))
    new_messages = extract_new_messages(input_messages, output_messages)
    if not new_messages:
        return {}
    last_message = new_messages[-1]
    if not isinstance(last_message, AIMessage):
        raise TypeError(f"Expected last subgraph message to be AIMessage, got {type(last_message)!r}")
    returned_messages = []
    react_summary = str(subgraph_state.get("react_summary") or "").strip()
    if react_summary:
        returned_messages.append(
            with_user_round(
                SystemMessage(
                    content=react_summary,
                    additional_kwargs={"memory_type": "kg_react_summary"},
                ),
                user_round,
            )
        )
    returned_messages.append(with_user_round(last_message, user_round))
    return {
        "round_count": state.get("round_count", 0) + 1,
        "messages": returned_messages,
    }


async def compress_context(
    state: MainGraphState,
    config: Optional[RunnableConfig] = None,
) -> dict:
    return await compress_main_graph_context(state, config=config)
