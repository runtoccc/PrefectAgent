from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from infra.model_client import get_chat_model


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


async def run_demo() -> None:
    llm = get_chat_model()
    app = create_react_agent(
        model=llm,
        tools=[get_weather],
    )

    print("=== LangGraph ReAct astream_events: 开始监听 ===")
    async for event in app.astream_events(
        {
            "messages": [
                HumanMessage(content="请帮我查询 Hangzhou 今天天气，并给出简短结论。"),
            ]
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

        elif event_name == "on_chat_model_end":
            output = event_data.get("output")
            print(f"[chat_model_end] {output}")


if __name__ == "__main__":
    asyncio.run(run_demo())
