from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import List, Optional, TypedDict

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph

from infra.model_client import get_chat_model


class GraphState(TypedDict):
    messages: List[BaseMessage]
    final_message: str


@tool
def get_weather(city: str) -> str:
    """查询指定城市的天气情况。"""
    weather_by_city = {
        "beijing": "北京多云，27摄氏度，东北风 2 级。",
        "shanghai": "上海晴，31摄氏度，东南风 3 级。",
        "hangzhou": "杭州阵雨，25摄氏度，南风 2 级。",
        "shenzhen": "深圳晴，30摄氏度，西南风 2 级。",
    }
    return weather_by_city.get(
        city.lower(),
        f"{city}天气暂不可用，请稍后重试。",
    )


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


async def agent_node(
    state: GraphState,
    config: Optional[RunnableConfig] = None,
) -> GraphState:
    llm = get_chat_model().bind_tools([get_weather], tool_choice="auto")
    messages = list(state["messages"])

    first_message = await llm.ainvoke(
        messages,
        config=config,
    )
    if not isinstance(first_message, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(first_message)!r}")
    messages.append(first_message)

    return {
        "messages": messages,
        "final_message": first_message.content,
    }


def should_call_tool(state: GraphState) -> str:
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        return "tool_node"
    return END


async def tool_node(
    state: GraphState,
    config: Optional[RunnableConfig] = None,
) -> GraphState:
    messages = list(state["messages"])
    last_message = messages[-1]
    if not isinstance(last_message, AIMessage):
        raise TypeError(f"Expected last message to be AIMessage, got {type(last_message)!r}")

    tool_outputs = []
    for tool_call in last_message.tool_calls:
        if not tool_call.get("id") or not tool_call.get("name"):
            continue

        tool_output = await get_weather.ainvoke(
            tool_call.get("args", {}),
            config=config,
        )
        tool_outputs.append(tool_output)
        messages.append(
            ToolMessage(
                content=tool_output,
                tool_call_id=tool_call["id"],
                name=tool_call["name"],
            )
        )

    return {
        "messages": messages,
        "final_message": "\n".join(tool_outputs) if tool_outputs else state["final_message"],
    }


async def run_demo() -> None:
    workflow = StateGraph(GraphState)
    workflow.add_node("agent_node", agent_node)
    workflow.add_node("tool_node", tool_node)
    workflow.add_edge(START, "agent_node")
    workflow.add_conditional_edges("agent_node", should_call_tool)
    workflow.add_edge("tool_node", "agent_node")
    app = workflow.compile()

    print("=== LangGraph 两节点 ReAct astream_events: 开始监听 ===")
    async for event in app.astream_events(
        {
            "messages": [
                HumanMessage(content="请帮我查询 Hangzhou 今天天气，并给出简短结论。"),
            ],
            "final_message": "",
        },
        version="v2",
    ):
        event_name = event.get("event", "")
        event_data = event.get("data", {})
        runnable_name = event.get("name", "")

        if event_name == "on_chat_model_stream":
            chunk = event_data.get("chunk")
            if chunk is None:
                continue

            reasoning = getattr(chunk, "additional_kwargs", {}).get(
                "reasoning_content", ""
            )
            tool_call_chunks = getattr(chunk, "tool_call_chunks", [])
            content = getattr(chunk, "content", "")

            if content:
                print(f"[chat_model_stream.content] {content}")
            if reasoning:
                print(f"[chat_model_stream.reasoning] {reasoning}")
            if tool_call_chunks:
                print(
                    "[chat_model_stream.tool_call_chunks] "
                    f"{json.dumps(tool_call_chunks, ensure_ascii=False)}"
                )

        elif event_name == "on_chat_model_end":
            output = event_data.get("output")
            print(f"[chat_model_end] {output}")

        elif event_name == "on_tool_start":
            print(
                "[tool_start] "
                f"name={runnable_name} "
                f"input={json.dumps(to_loggable(event_data.get('input')), ensure_ascii=False)}"
            )

        elif event_name == "on_tool_end":
            print(
                "[tool_end] "
                f"name={runnable_name} "
                f"output={json.dumps(to_loggable(event_data.get('output')), ensure_ascii=False)}"
            )

        elif event_name == "on_chain_end" and runnable_name in {"agent_node", "tool_node"}:
            print(
                "[node_end] "
                f"name={runnable_name} "
                f"output={json.dumps(to_loggable(event_data.get('output')), ensure_ascii=False)}"
            )


if __name__ == "__main__":
    asyncio.run(run_demo())
