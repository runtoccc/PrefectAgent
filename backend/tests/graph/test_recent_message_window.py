from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from graph.kg_subgraph_node_utils import build_finalize_messages
from graph.main_graph_node_utils import build_classification_messages, summarize_archived_rounds, with_user_round
from graph.message_window_utils import limit_messages_to_recent_user_rounds


class _FakeLLM:
    def __init__(self) -> None:
        self.calls: list[list[object]] = []

    async def ainvoke(self, messages: list[object], _config: object = None) -> AIMessage:
        self.calls.append(messages)
        return AIMessage(
            content=(
                "历史问题:\n- 无\n\n"
                "目标:\n- 无\n\n"
                "已知事实:\n- 无\n\n"
                "工具结论:\n- 无\n\n"
                "当前结论:\n- 无\n\n"
                "待继续点:\n- 无"
            )
        )


class RecentMessageWindowTests(unittest.IsolatedAsyncioTestCase):
    def test_limit_messages_to_recent_user_rounds_keeps_only_last_two_rounds(self) -> None:
        messages = [
            SystemMessage(content="历史摘要"),
            with_user_round(HumanMessage(content="第1轮用户"), 1),
            with_user_round(AIMessage(content="第1轮助手"), 1),
            with_user_round(HumanMessage(content="第2轮用户"), 2),
            with_user_round(AIMessage(content="第2轮助手"), 2),
            with_user_round(HumanMessage(content="第3轮用户"), 3),
            with_user_round(
                ToolMessage(content="第3轮工具", tool_call_id="call_3", name="search"),
                3,
            ),
            with_user_round(HumanMessage(content="第4轮用户"), 4),
            with_user_round(AIMessage(content="第4轮助手"), 4),
        ]

        trimmed_messages = limit_messages_to_recent_user_rounds(messages)

        self.assertEqual(trimmed_messages[0].content, "历史摘要")
        self.assertEqual(
            [message.content for message in trimmed_messages[1:]],
            ["第3轮用户", "第3轮工具", "第4轮用户", "第4轮助手"],
        )

    def test_build_classification_messages_only_uses_recent_two_rounds(self) -> None:
        messages = [
            with_user_round(HumanMessage(content="第1轮用户"), 1),
            with_user_round(AIMessage(content="第1轮助手"), 1),
            with_user_round(HumanMessage(content="第2轮用户"), 2),
            with_user_round(AIMessage(content="第2轮助手"), 2),
            with_user_round(HumanMessage(content="第3轮用户"), 3),
        ]

        built_messages = build_classification_messages(messages, summary="压缩摘要")

        self.assertEqual(built_messages[1].content, "历史摘要:\n压缩摘要")
        self.assertEqual(
            [message.content for message in built_messages[2:-1]],
            ["第2轮用户", "第2轮助手", "第3轮用户"],
        )

    def test_build_finalize_messages_only_serializes_recent_two_rounds(self) -> None:
        state = {
            "messages": [
                with_user_round(HumanMessage(content="第1轮用户"), 1),
                with_user_round(AIMessage(content="第1轮助手"), 1),
                with_user_round(HumanMessage(content="第2轮用户"), 2),
                with_user_round(AIMessage(content="第2轮助手"), 2),
                with_user_round(HumanMessage(content="第3轮用户"), 3),
                with_user_round(
                    ToolMessage(content="第3轮工具", tool_call_id="call_3", name="search"),
                    3,
                ),
            ],
            "user_round": 3,
        }

        built_messages = build_finalize_messages(state)
        payload = json.loads(str(built_messages[1].content).split("messages: ", 1)[1])

        self.assertEqual(
            [message["content"] for message in payload],
            ["第2轮用户", "第2轮助手", "第3轮用户", "第3轮工具"],
        )

    async def test_summarize_archived_rounds_batches_two_rounds_per_llm_call(self) -> None:
        archived_rounds = [
            (1, [with_user_round(HumanMessage(content="第1轮用户"), 1)]),
            (2, [with_user_round(HumanMessage(content="第2轮用户"), 2)]),
            (3, [with_user_round(HumanMessage(content="第3轮用户"), 3)]),
        ]
        fake_llm = _FakeLLM()

        with patch("graph.main_graph_node_utils.get_chat_model", return_value=fake_llm):
            await summarize_archived_rounds(existing_summary=None, archived_rounds=archived_rounds)

        self.assertEqual(len(fake_llm.calls), 2)
        self.assertIn("第1轮用户", str(fake_llm.calls[0][1].content))
        self.assertIn("第2轮用户", str(fake_llm.calls[0][1].content))
        self.assertNotIn("第3轮用户", str(fake_llm.calls[0][1].content))
        self.assertIn("第3轮用户", str(fake_llm.calls[1][1].content))


if __name__ == "__main__":
    unittest.main()
