from __future__ import annotations

import sys
import unittest
from pathlib import Path

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from graph.node_utils import build_model_messages, with_user_round


class BuildModelMessagesTests(unittest.TestCase):
    def test_keeps_summary_and_all_messages_remaining_in_state(self) -> None:
        round_1_user = with_user_round(HumanMessage(content="第一轮问题"), 1)
        round_1_ai = with_user_round(
            AIMessage(
                content="第一轮回答",
                additional_kwargs={"reasoning_content": "第一轮思考"},
            ),
            1,
        )
        round_2_user = with_user_round(HumanMessage(content="第二轮问题"), 2)
        round_2_ai = with_user_round(
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_2",
                        "name": "get_weather",
                        "args": {"location": "杭州"},
                    }
                ],
                additional_kwargs={"reasoning_content": "第二轮工具思考"},
            ),
            2,
        )
        round_2_tool = with_user_round(
            ToolMessage(
                content="杭州阵雨，25摄氏度，南风 2 级。",
                tool_call_id="call_2",
                name="get_weather",
            ),
            2,
        )
        round_3_user = with_user_round(HumanMessage(content="第三轮问题"), 3)
        round_3_ai = with_user_round(
            AIMessage(
                content="第三轮回答",
                additional_kwargs={"reasoning_content": "第三轮思考"},
            ),
            3,
        )

        state = {
            "messages": [
                round_1_user,
                round_1_ai,
                round_2_user,
                round_2_ai,
                round_2_tool,
                round_3_user,
                round_3_ai,
            ],
            "round_count": 3,
            "user_round": 3,
            "summary": "目标:\n- 已归档第一轮\n\n已知事实:\n- 无\n\n工具结论:\n- 无\n\n当前结论:\n- 无\n\n待继续点:\n- 无",
        }

        model_messages = build_model_messages(state)

        self.assertEqual(model_messages[0].content, state["summary"])
        self.assertEqual(len(model_messages), 7)
        self.assertEqual(model_messages[1].content, "第一轮问题")
        self.assertEqual(model_messages[2].content, "第一轮回答")
        self.assertEqual(model_messages[3].content, "第二轮问题")
        self.assertEqual(model_messages[4].tool_calls[0]["id"], "call_2")
        self.assertEqual(getattr(model_messages[5], "tool_call_id", None), "call_2")
        self.assertEqual(model_messages[6].content, "第三轮回答")

    def test_strips_reasoning_for_non_tool_rounds_but_keeps_tool_round_reasoning(self) -> None:
        no_tool_ai = with_user_round(
            AIMessage(
                content="普通回答",
                additional_kwargs={"reasoning_content": "普通思考"},
            ),
            1,
        )
        tool_ai = with_user_round(
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "name": "get_weather",
                        "args": {"location": "北京"},
                    }
                ],
                additional_kwargs={"reasoning_content": "工具思考"},
            ),
            2,
        )

        state = {
            "messages": [
                with_user_round(HumanMessage(content="普通问题"), 1),
                no_tool_ai,
                with_user_round(HumanMessage(content="工具问题"), 2),
                tool_ai,
            ],
            "round_count": 2,
            "user_round": 2,
        }

        model_messages = build_model_messages(state)
        plain_ai = model_messages[1]
        tool_call_ai = model_messages[3]

        self.assertIsInstance(plain_ai, AIMessage)
        self.assertEqual(
            (plain_ai.additional_kwargs or {}).get("reasoning_content"),
            None,
        )
        self.assertEqual(
            (tool_call_ai.additional_kwargs or {}).get("reasoning_content"),
            "工具思考",
        )


if __name__ == "__main__":
    unittest.main()
