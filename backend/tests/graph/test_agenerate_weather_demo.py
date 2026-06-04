from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.callbacks.base import AsyncCallbackHandler
from langchain_core.messages import HumanMessage, ToolMessage

from infra.model_client import get_chat_model


class ConsoleEventHandler(AsyncCallbackHandler):
    async def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        if token:
            print(f"[token] {token}")


def get_weather(city: str) -> str:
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


WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查询指定城市的天气情况。",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {
                    "type": "string",
                    "description": "城市名称，使用英文或拼音小写更稳定。",
                }
            },
            "required": ["city"],
        },
    },
}


def extract_first_message(result: Any) -> Any:
    generations = getattr(result, "generations", [])
    if not generations:
        raise ValueError("模型没有返回任何 generations。")

    first_generation = generations[0]
    if isinstance(first_generation, list):
        first_generation = first_generation[0]

    return first_generation.message


async def run_demo() -> None:
    llm = get_chat_model()
    print("ok")
    callbacks = [ConsoleEventHandler()]

    messages = [
        HumanMessage(content="帮我查询一下 Hangzhou 今天天气，如果需要请调用工具。"),
    ]

    print("=== 第一次 agenerate：让模型决定是否调用天气工具 ===")
    first_result = await llm.agenerate(
        [messages],
        callbacks=callbacks,
        tools=[WEATHER_TOOL],
        tool_choice="auto",
    )
    first_message = extract_first_message(first_result)

    print(f"[assistant.content] {first_message.content}")
    print(
        "[assistant.reasoning] "
        f"{first_message.additional_kwargs.get('reasoning_content', '')}"
    )
    print(f"[assistant.tool_calls] {first_message.tool_calls}")

    if not first_message.tool_calls:
        print("模型这次没有触发工具调用，示例结束。")
        return

    messages.append(first_message)

    for tool_call in first_message.tool_calls:
        if not tool_call.get("id") or not tool_call.get("name"):
            print(f"[skip.invalid_tool_call] {tool_call}")
            continue
        city = tool_call.get("args", {}).get("city", "")
        tool_output = get_weather(city)
        print(f"[tool.get_weather] city={city} -> {tool_output}")
        messages.append(
            ToolMessage(
                content=tool_output,
                tool_call_id=tool_call["id"],
                name=tool_call["name"],
            )
        )

    print("=== 第二次 agenerate：把工具结果回填给模型 ===")
    second_result = await llm.agenerate(
        [messages],
        callbacks=callbacks,
        tools=[WEATHER_TOOL],
        tool_choice="auto",
    )
    second_message = extract_first_message(second_result)

    print(f"[final.content] {second_message.content}")
    print(
        "[final.reasoning] "
        f"{second_message.additional_kwargs.get('reasoning_content', '')}"
    )
    print(f"[final.tool_calls] {json.dumps(second_message.tool_calls, ensure_ascii=False)}")


if __name__ == "__main__":
    asyncio.run(run_demo())
