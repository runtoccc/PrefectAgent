from __future__ import annotations

import json
from typing import Any, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig

from core.config import get_settings
from graph.message_window_utils import (
    extract_message_user_round,
    limit_messages_to_recent_user_rounds,
)
from graph.state import MainGraphState
from infra.model_client import get_chat_model


def get_last_human_message(messages: list[BaseMessage]) -> HumanMessage | None:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return message
    return None


def get_latest_question(state: MainGraphState) -> str:
    last_human_message = get_last_human_message(list(state.get("messages", [])))
    if last_human_message is None:
        return ""
    return str(last_human_message.content).strip()


def with_user_round(message: BaseMessage, user_round: int) -> BaseMessage:
    additional_kwargs = dict(message.additional_kwargs or {})
    additional_kwargs["user_round"] = user_round
    return message.model_copy(
        update={"additional_kwargs": additional_kwargs},
        deep=True,
    )


def extract_new_messages(
    input_messages: list[BaseMessage],
    output_messages: list[BaseMessage],
) -> list[BaseMessage]:
    if len(output_messages) <= len(input_messages):
        return []
    return output_messages[len(input_messages) :]


def normalize_summary_text(summary: str | None) -> str | None:
    if not summary:
        return None
    normalized_summary = summary.strip()
    return normalized_summary or None


def split_messages_by_user_round(
    messages: list[BaseMessage],
) -> tuple[list[BaseMessage], list[tuple[int, list[BaseMessage]]]]:
    prefix_messages: list[BaseMessage] = []
    grouped_messages: list[tuple[int, list[BaseMessage]]] = []

    for message in messages:
        message_user_round = extract_message_user_round(message)
        if message_user_round is None:
            prefix_messages.append(message)
            continue
        if grouped_messages and grouped_messages[-1][0] == message_user_round:
            grouped_messages[-1][1].append(message)
            continue
        grouped_messages.append((message_user_round, [message]))

    return prefix_messages, grouped_messages


def build_runtime_messages(state: MainGraphState) -> list[BaseMessage]:
    recent_message_rounds = max(get_settings().hot_window_rounds, 1)
    messages = limit_messages_to_recent_user_rounds(
        list(state.get("messages", [])),
        max_rounds=recent_message_rounds,
    )
    summary = normalize_summary_text(state.get("summary"))
    if not summary:
        return messages
    return [SystemMessage(content=summary), *messages]


def format_message_for_summary(message: BaseMessage) -> list[str]:
    if isinstance(message, HumanMessage):
        return [f"用户: {message.content}"]
    if isinstance(message, AIMessage):
        lines: list[str] = []
        if message.content:
            lines.append(f"助手: {message.content}")
        if message.tool_calls:
            tool_names = [
                tool_name
                for tool_call in message.tool_calls
                if (tool_name := tool_call.get("name"))
            ]
            if tool_names:
                lines.append(f"工具调用: {', '.join(tool_names)}")
        return lines or ["助手: "]
    if isinstance(message, ToolMessage):
        tool_name = message.name or "tool"
        try:
            payload = json.loads(str(message.content))
        except Exception:
            payload = None
        if isinstance(payload, dict) and payload.get("ok") is False:
            error_message = str(payload.get("error_message") or "").strip()
            retry_guidance = str(payload.get("retry_guidance") or "").strip()
            lines = [
                f"工具报错({tool_name}): {error_message or '未知错误'}",
            ]
            if retry_guidance:
                lines.append(f"修正提示({tool_name}): {retry_guidance}")
            return lines
        return [f"工具结果({tool_name}): {message.content}"]
    if isinstance(message, SystemMessage):
        return [f"系统: {message.content}"]
    return [f"消息: {message.content}"]


def format_archived_rounds_for_summary(
    archived_rounds: list[tuple[int, list[BaseMessage]]],
) -> str:
    summary_lines: list[str] = []
    for archived_user_round, round_messages in archived_rounds:
        summary_lines.append(f"[第 {archived_user_round} 轮]")
        for message in round_messages:
            summary_lines.extend(format_message_for_summary(message))
    return "\n".join(summary_lines)


def summary_length_limit(archived_round_count: int) -> int:
    if archived_round_count >= 9:
        return 700
    if archived_round_count >= 4:
        return 500
    return 300


async def summarize_archived_rounds(
    existing_summary: str | None,
    archived_rounds: list[tuple[int, list[BaseMessage]]],
    config: Optional[RunnableConfig] = None,
) -> str:
    llm = get_chat_model()
    current_summary = existing_summary or "暂无"
    summary_system_prompt = (
        "你负责将历史对话压缩为稳定的长期上下文。"
        "输出必须严格使用以下模板，不要添加额外标题或说明。\n\n"
        "历史问题:\n- 用一段连续的话按时间顺序总结用户问过哪些问题、需求或任务，使用“第一…，第二…，第三…”这种顺序表达，不能遗漏，不要逐条抄写完整问题原文。\n\n"
        "目标:\n- 当前用户想完成什么。\n\n"
        "已知事实:\n- 对后续回答有用的稳定事实、约束、偏好。\n\n"
        "错误与教训:\n- 历史过程中出现过哪些关键报错、失败原因、修正方法，以及后续应避免重复踩坑的教训。\n\n"
        "工具结论:\n- 每次工具调用得到的关键结论；写清是为了解决哪个问题。\n\n"
        "当前结论:\n- 截止目前已经回答了什么、完成了什么。\n\n"
        "待继续点:\n- 还未完成、后续可能继续追问的点。\n\n"
        "要求：\n"
        "1. 必须优先保留用户问过哪些问题，尤其是代码、工具调用相关问题，不能只保留最终答案。\n"
        "2. 历史问题必须合并总结成一段话，并使用“第一…，第二…，第三…”这种顺序表达，不要一个问题一行地列出。\n"
        "3. 只保留后续回答真正需要的稳定信息，但不要省略仍可能被追问的问题。\n"
        "4. 如果历史中出现报错、失败查询、错误参数、重试修正，这些信息优先写进“错误与教训”，不要丢失。\n"
        "5. 不要保留思维链原文、tool_call_id、随机 id、时间戳或调试信息。\n"
        "6. 若某项暂无内容，写 `- 无`。\n"
        f"7. 保持简洁，尽量控制在 {summary_length_limit(len(archived_rounds))} 字以内。"
    )
    archived_rounds_text = format_archived_rounds_for_summary(archived_rounds)
    if not archived_rounds_text.strip():
        return current_summary
    summary_prompt = [
        SystemMessage(content=summary_system_prompt),
        HumanMessage(
            content=(
                "现有摘要：\n"
                f"{current_summary}\n\n"
                "请将下面这些已完成的旧轮次合并进摘要：\n"
                f"{archived_rounds_text}"
            )
        ),
    ]
    response = await llm.ainvoke(summary_prompt, config=config)
    if not isinstance(response, AIMessage):
        raise TypeError(f"Expected AIMessage from ainvoke, got {type(response)!r}")
    normalized_summary = normalize_summary_text(str(response.content))
    if normalized_summary is None:
        raise ValueError("生成的对话摘要为空。")
    current_summary = normalized_summary
    return current_summary


async def compress_main_graph_context(
    state: MainGraphState,
    config: Optional[RunnableConfig] = None,
) -> dict[str, Any]:
    settings = get_settings()
    compress_every_rounds = settings.compress_every_rounds
    hot_window_rounds = max(settings.hot_window_rounds, 1)
    current_round_count = state.get("round_count", 0)
    messages = list(state.get("messages", []))
    if not messages or compress_every_rounds <= 0:
        return {}
    if current_round_count < compress_every_rounds:
        return {}
    if current_round_count % compress_every_rounds != 0:
        return {}

    _, grouped_messages = split_messages_by_user_round(messages)
    if len(grouped_messages) <= hot_window_rounds:
        return {}

    archived_rounds = grouped_messages[:-hot_window_rounds]
    if not archived_rounds:
        return {}
    updated_summary = await summarize_archived_rounds(
        normalize_summary_text(state.get("summary")),
        archived_rounds,
        config=config,
    )

    removable_message_ids: list[str] = []
    for _, round_messages in archived_rounds:
        for message in round_messages:
            if message.id is None:
                raise ValueError("压缩上下文时发现历史消息缺少 id，无法安全删除。")
            removable_message_ids.append(message.id)

    if not removable_message_ids:
        return {}

    return {
        "summary": updated_summary,
        "round_count": current_round_count,
        "messages": [RemoveMessage(id=message_id) for message_id in removable_message_ids],
    }


def parse_and_validate_classification_result(text: str) -> dict[str, Any]:
    normalized_text = text.strip()
    try:
        loaded = json.loads(normalized_text)
    except json.JSONDecodeError as exc:
        raise ValueError("主图分类模型返回的内容不是合法 JSON。") from exc

    if not isinstance(loaded, dict):
        raise ValueError("主图分类模型返回的 JSON 顶层必须是对象。")

    mode = loaded.get("mode")
    if mode not in {"general", "graph"}:
        raise ValueError("主图分类模型返回的 mode 非法。")

    confidence = loaded.get("confidence")
    if confidence not in {"low", "medium", "high"}:
        raise ValueError("主图分类模型返回的 confidence 非法。")

    reason = loaded.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("主图分类模型返回的 reason 非法。")

    matched_keywords = loaded.get("matched_keywords")
    if not isinstance(matched_keywords, list) or any(
        not isinstance(item, str) for item in matched_keywords
    ):
        raise ValueError("主图分类模型返回的 matched_keywords 非法。")

    gene_mentions = loaded.get("gene_mentions")
    if not isinstance(gene_mentions, list) or any(
        not isinstance(item, str) for item in gene_mentions
    ):
        raise ValueError("主图分类模型返回的 gene_mentions 非法。")

    return {
        "mode": mode,
        "confidence": confidence,
        "reason": reason.strip(),
        "matched_keywords": matched_keywords,
        "gene_mentions": gene_mentions,
    }


def build_classification_messages(
    messages: list[BaseMessage],
    summary: str | None = None,
) -> list[BaseMessage]:
    recent_message_rounds = max(get_settings().hot_window_rounds, 1)
    recent_messages = limit_messages_to_recent_user_rounds(
        messages,
        max_rounds=recent_message_rounds,
    )
    classification_prompt = (
        "你负责主图入口请求分类。"
        "请结合完整对话上下文，判断当前用户最新请求应该进入哪种 mode。"
        "如果提供了历史摘要，你必须把历史摘要也作为上下文的一部分参与判断。"
        "你的职责只是路由分类，不是回答用户问题，不是执行翻译，不是生成总结，不是继续对话。"
        "即使用户最新一句是“请用英文回答”“请总结”“请翻译”“请继续回答”，"
        "你也绝对不能直接完成该任务，只能判断它应该走 general 还是 graph。"
        "你只能返回 JSON。"
        '字段要求: {"mode":"general|graph","confidence":"low|medium|high",'
        '"reason":"string","matched_keywords":["string"],'
        '"gene_mentions":["string"]}。'
        "如果当前请求与基因、蛋白、通路、文献证据、图谱检索相关，优先判定为 graph。"
        "如果只是常规聊天、通用问答、解释说明，则判定为 general。"
        "不要执行用户请求，不要补充解释，不要输出 Markdown，不要输出自然语言答案。"
        "不要输出 JSON 之外的任何内容。"
    )
    classification_messages: list[BaseMessage] = [
        SystemMessage(content=classification_prompt)
    ]
    normalized_summary = normalize_summary_text(summary)
    if normalized_summary:
        classification_messages.append(
            SystemMessage(content=f"历史摘要:\n{normalized_summary}")
        )
    classification_messages.extend(recent_messages)
    classification_messages.append(SystemMessage(content=classification_prompt))
    return classification_messages

def sanitize_state_ai_message(message: AIMessage, user_round: int) -> AIMessage:
    additional_kwargs: dict[str, Any] = {}
    reasoning_content = (message.additional_kwargs or {}).get("reasoning_content")
    if reasoning_content:
        additional_kwargs["reasoning_content"] = reasoning_content
    additional_kwargs["user_round"] = user_round

    return AIMessage(
        content=message.content,
        tool_calls=list(message.tool_calls or []),
        invalid_tool_calls=list(message.invalid_tool_calls or []),
        usage_metadata=message.usage_metadata,
        additional_kwargs=additional_kwargs,
        name=message.name,
        id=message.id,
    )
