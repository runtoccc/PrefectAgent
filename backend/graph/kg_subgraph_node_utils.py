from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from core.config import get_settings
from graph.state import KGSubgraphState


def with_user_round(
    message: BaseMessage,
    user_round: int,
    react_turn: int | None = None,
) -> BaseMessage:
    additional_kwargs = dict(message.additional_kwargs or {})
    additional_kwargs["user_round"] = user_round
    if react_turn is not None:
        additional_kwargs["react_turn"] = react_turn
    return message.model_copy(
        update={"additional_kwargs": additional_kwargs},
        deep=True,
    )


def extract_message_react_turn(message: BaseMessage) -> int | None:
    raw_value = (message.additional_kwargs or {}).get("react_turn")
    if raw_value is None:
        return None
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        return None


def get_last_human_message(messages: list[BaseMessage]) -> HumanMessage | None:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return message
    return None


def get_subgraph_question(state: KGSubgraphState) -> str:
    last_human_message = get_last_human_message(list(state.get("messages", [])))
    if last_human_message is None:
        return ""
    return str(last_human_message.content).strip()


def safe_json_loads(text: str) -> dict[str, Any]:
    normalized_text = text.strip()
    try:
        return json.loads(normalized_text)
    except Exception:
        pass

    match = re.search(r"\{.*\}", normalized_text, flags=re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            pass

    return {}


def safe_json_loads_list(text: str) -> list[dict[str, Any]]:
    normalized_text = text.strip()
    try:
        loaded = json.loads(normalized_text)
    except Exception:
        return []

    if not isinstance(loaded, list):
        return []

    rows: list[dict[str, Any]] = []
    for item in loaded:
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _normalize_text_for_compare(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def _truncate_text(value: Any, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _sort_confidence_key(value: Any) -> tuple[int, str]:
    normalized_value = _normalize_text_for_compare(value)
    if "high" in normalized_value:
        return (3, normalized_value)
    if "medium" in normalized_value:
        return (2, normalized_value)
    if "low" in normalized_value:
        return (1, normalized_value)
    return (0, normalized_value)


def _summarize_tool_rows(rows: list[dict[str, Any]], max_items: int) -> str:
    grouped_items: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        gene = str(row.get("gene") or "").strip()
        relation_type = str(row.get("relation_type") or "").strip()
        matched_text = str(row.get("matched_text") or "").strip()
        if not matched_text:
            continue
        key = (gene, relation_type)
        if matched_text in grouped_items[key]:
            continue
        grouped_items[key].append(matched_text)

    summary_lines: list[str] = []
    for (gene, relation_type), matched_values in list(grouped_items.items())[:max_items]:
        summary_lines.append(
            f"- {gene or 'unknown_gene'} | {relation_type or 'unknown_relation'} | "
            f"{', '.join(matched_values[:3])}"
        )
    return "\n".join(summary_lines)


def _summarize_message_for_context(message: BaseMessage) -> str:
    if isinstance(message, HumanMessage):
        return f"User: {_truncate_text(message.content, 220)}"
    if isinstance(message, AIMessage):
        if message.tool_calls:
            tool_names = [
                str(tool_call.get('name') or '')
                for tool_call in message.tool_calls
                if tool_call.get("name")
            ]
            if tool_names:
                return f"Assistant requested tools: {', '.join(tool_names)}"
        return f"Assistant control: {_truncate_text(message.content, 120)}"
    if isinstance(message, ToolMessage):
        tool_name = message.name or "tool"
        rows = safe_json_loads_list(str(message.content))
        if rows:
            summarized_rows = _summarize_tool_rows(rows, max_items=2)
            return (
                f"Tool {tool_name} returned {len(rows)} rows."
                + (f" Top hits:\n{summarized_rows}" if summarized_rows else "")
            )
        error_payload = safe_json_loads(str(message.content))
        if error_payload.get("ok") is False:
            return (
                f"Tool {tool_name} error: "
                f"{_truncate_text(error_payload.get('error_message', ''), 180)}"
            )
        return f"Tool {tool_name} returned non-tabular output."
    return _truncate_text(message.content, 160)


def normalize_summary_text(summary: str | None) -> str | None:
    if not summary:
        return None
    normalized_summary = summary.strip()
    return normalized_summary or None


def _build_react_summary_system_message(state: KGSubgraphState) -> SystemMessage | None:
    react_summary = normalize_summary_text(state.get("react_summary"))
    if not react_summary:
        return None
    return SystemMessage(content=f"Earlier KG ReAct summary:\n{react_summary}")


def build_react_thinker_messages(state: KGSubgraphState) -> list[BaseMessage]:
    prompt_messages: list[BaseMessage] = [
        SystemMessage(
            content=(
                "你是决定如何查询知识图谱中的 ReAct 思考智能体。"
                "你的职责只有两件事："
                "1. 判断是否还需要继续调用工具；"
                "2. 判断当前已有证据是否已经足够支撑最终回答。"
                "你不是最终回答节点。final 节点才负责面向用户整理答案。"
                "你此阶段绝对不要做最终总结，不要输出面向用户的完整答案，不要整理成报告。"
                "当前可用工具只用于查询文献层的 phenotype、anatomy、process、disease 证据，"
                "以及做同一基因的多条件交集、不同扰动关系下的表型比较、"
                "共享文献特征提取、直接报道排除和候选打分。"
                "如果用户的问题需要文献证据，而且当前证据不足，就继续发起 tool_calls。"
                "如果用户在问潜在候选、未直接报道但可能相关、机制推理或优先级排序，"
                "优先把问题拆成：种子基因/种子表型检索 -> 共享特征提取 -> 候选筛选 -> 直接报道排除 -> 候选打分。"
                "子图内部不会在每一步都压缩，只会按固定轮数做阶段性压缩；更早阶段的信息会通过 ReAct 摘要提供给你。"
                "当摘要里已经说明旧工具结果时，不要机械重复调用完全相同的查询。"
                "进行数据库检索时，tool_calls 里的查询参数必须使用英文。"
                "gene、keywords、object_category、relation_type 都必须传英文或英文枚举值，不要传中文。"
                "如果用户问题是中文，你要先把待检索的术语翻译成最合适的英文，再去调用工具。"
                "如果上一个工具调用返回的是错误信息，你必须先阅读错误内容，理解是哪一个参数、枚举值、关键词或查询条件有问题。"
                "然后优先修正 tool_calls 再重试，而不是把错误原样返回给用户。"
                "如果错误提示已经表明参数名、支持枚举值或英文要求，你必须据此修正，不要重复相同的错误调用。"
                "如果问题涉及斑马鱼发育生物学、神经系统发育、脑区解剖、疾病模型外推或科学假说建立，"
                "你必须先做科研严谨性检查，再决定是否继续调用工具。"
                "科研严谨性检查规则如下："
                "1. 必须先区分证据来自 mutation、knockout、knockdown、overexpression 还是 associated_with，"
                "禁止把不同实验范式当作同等强度的因果证据。"
                "2. 如果关键证据主要来自 knockdown 或 morpholino，对结构性畸形、因果机制、疾病外推的结论必须自动降级为暂定结论，"
                "并主动考虑 off-target、p53-related toxicity、genetic compensation、maternal contribution 等替代解释。"
                "3. 对 small head、small eyes、curly tail、developmental delay、edema 等非特异表型，"
                "禁止直接推出 brain malformation、neural tube defect、specific CNS structural defect 等高阶结论，"
                "除非同时存在 anatomy、process、marker 或更直接的结构证据。"
                "4. 涉及斑马鱼脑解剖时，必须避免把哺乳动物特有结构直接映射到 zebrafish，"
                "不要把 neocortex、gyrus、sulcus 等术语直接套用到斑马鱼；"
                "优先使用 optic tectum、telencephalon、ventricle、MHB、layering、boundary 等更合适的表述。"
                "5. 若基因可能存在 paralog 或 teleost duplication 背景，你必须考虑功能冗余和代偿风险；"
                "单基因结果不足时，要允许双基因或更严格遗传模型的可能性。"
                "6. 你必须在内部先区分哪些属于 direct evidence、哪些只是 reasonable hypothesis、哪些属于 required validation，"
                "禁止把假说当成已经被文献直接证实的事实。"
                "7. 如果当前工具结果没有提供实验范式、发育时期、解剖层级或 marker 证据，"
                "你必须承认证据边界，不要凭常识脑补为已知事实。"
                "8. 当现有证据不足以支撑强因果或精细解剖结论时，应停止过度推断，交给 final 节点明确写出局限与后续验证建议。"
                "如果当前证据已经足够，或者继续调用工具也没有明确方向，就不要调用工具。"
                "当你不调用工具时，只能返回一句控制语，不能返回用户答案。"
                "允许的控制语只有两种："
                "“当前证据已足够，交给 final 节点整理。”"
                "或“当前没有更多可检索线索，交给 final 节点整理。”"
                "如果用户问题不是文献证据检索，也不要在此阶段展开回答，只能返回上面的控制语之一。"
                "禁止输出 Markdown 标题、表格、列表、总结段落、基因清单、PMID 清单、证据整理、结论说明。"
                "禁止解释哪些基因相关、禁止比较证据强弱、禁止把答案直接写给用户。"
                "绝对不能编造 PMID、chunk_id 或 evidence。"
            )
        )
    ]
    react_summary_message = _build_react_summary_system_message(state)
    if react_summary_message is not None:
        prompt_messages.append(react_summary_message)
    prompt_messages.extend(list(state.get("messages", [])))
    return prompt_messages


def format_messages_for_react_summary(messages: list[BaseMessage]) -> str:
    lines = [
        _summarize_message_for_context(message)
        for message in messages
    ]
    return "\n".join(line for line in lines if line.strip())


def should_run_periodic_kg_context_compression(state: KGSubgraphState) -> bool:
    compress_every_rounds = max(get_settings().kg_compress_every_rounds, 1)
    react_turn_count = int(state.get("react_turn_count", 0) or 0)
    if react_turn_count <= 0:
        return False
    return react_turn_count % compress_every_rounds == 0


def build_periodic_compression_plan(
    state: KGSubgraphState,
) -> tuple[list[BaseMessage], list[str]]:
    messages = list(state.get("messages", []))
    react_turn_groups: list[tuple[int, list[BaseMessage]]] = []
    for message in messages:
        if isinstance(message, SystemMessage):
            continue
        react_turn = extract_message_react_turn(message)
        if react_turn is None:
            continue
        if react_turn_groups and react_turn_groups[-1][0] == react_turn:
            react_turn_groups[-1][1].append(message)
            continue
        react_turn_groups.append((react_turn, [message]))
    hot_rounds = max(get_settings().kg_hot_window_rounds, 1)
    if len(react_turn_groups) <= hot_rounds:
        return [], []
    archived_messages: list[BaseMessage] = []
    for _, round_messages in react_turn_groups[:-hot_rounds]:
        archived_messages.extend(round_messages)
    removable_ids: list[str] = []
    for message in archived_messages:
        if message.id is None:
            raise ValueError("KG 子图压缩上下文时发现消息缺少 id，无法安全删除。")
        removable_ids.append(message.id)
    return archived_messages, removable_ids


def build_periodic_react_summary_messages(
    state: KGSubgraphState,
    archived_messages: list[BaseMessage],
) -> list[BaseMessage]:
    existing_summary = normalize_summary_text(state.get("react_summary")) or "暂无"
    question = get_subgraph_question(state)
    transcript = format_messages_for_react_summary(archived_messages)
    return [
        SystemMessage(
            content=(
                "你负责压缩 KG 子图中已完成阶段的 ReAct 过程记忆。"
                "输出必须简洁，但要保留："
                "1. 当时的检索目标；"
                "2. 每一步发起了哪些工具查询；"
                "3. 工具结果得到的关键结论；"
                "4. 出现过的错误与修正；"
                "5. 截止该阶段形成的中间判断。"
                "不要编造不存在的工具结果。"
                "输出纯文本，不要 Markdown 标题。"
            )
        ),
        HumanMessage(
            content=(
                f"question: {question}\n"
                f"existing_summary: {existing_summary}\n\n"
                "new_transcript:\n"
                f"{transcript}"
            )
        ),
    ]


def split_messages_for_final_react_summary(
    state: KGSubgraphState,
) -> tuple[list[BaseMessage], int | None]:
    messages = list(state.get("messages", []))
    latest_react_turn: int | None = None
    for message in messages:
        react_turn = extract_message_react_turn(message)
        if react_turn is None:
            continue
        if latest_react_turn is None or react_turn > latest_react_turn:
            latest_react_turn = react_turn

    if latest_react_turn is None:
        return [], None

    archived_messages: list[BaseMessage] = []
    for message in messages:
        if isinstance(message, SystemMessage):
            continue
        react_turn = extract_message_react_turn(message)
        if react_turn is None or react_turn >= latest_react_turn:
            continue
        archived_messages.append(message)
    return archived_messages, latest_react_turn


def build_final_react_summary_messages(state: KGSubgraphState) -> list[BaseMessage]:
    existing_summary = normalize_summary_text(state.get("react_summary")) or "暂无"
    archived_messages, latest_react_turn = split_messages_for_final_react_summary(state)
    transcript = format_messages_for_react_summary(archived_messages) or "无新增可压缩内容。"
    latest_turn_label = (
        f"第 {latest_react_turn} 轮" if latest_react_turn is not None else "最后一轮"
    )
    return [
        SystemMessage(
            content=(
                "你负责在 KG 子图结束后生成可传回主图的长期记忆摘要。"
                "只压缩最后一轮 ReAct 之前的历史过程，"
                "不要概括最后一轮 ReAct 的内容，也不要概括最终回答，"
                "因为它们会单独保留并一起回传给主图。"
                "必须保留以下内容："
                "1. 用户问题与检索目标；"
                "2. ReAct 的整体思路和推理路径；"
                "3. 每一步工具调用得到的关键结论；"
                "4. 重要错误、失败尝试与修正经验；"
                "5. evidence 层面的核心发现；"
                "要求输出紧凑、稳定、适合作为后续多轮对话的记忆。"
                "输出纯文本，不要 Markdown 标题。"
            )
        ),
        HumanMessage(
            content=(
                f"question: {get_subgraph_question(state)}\n"
                f"existing_summary: {existing_summary}\n"
                f"kept_latest_turn: {latest_turn_label}\n\n"
                "archived_transcript_before_latest_turn:\n"
                f"{transcript}"
            )
        ),
    ]


def get_last_ai_message(state: KGSubgraphState) -> AIMessage | None:
    for message in reversed(list(state.get("messages", []))):
        if isinstance(message, AIMessage):
            return message
    return None


def serialize_tool_output(tool_output: Any) -> str:
    if isinstance(tool_output, str):
        return tool_output
    return json.dumps(tool_output, ensure_ascii=False)


def serialize_tool_error(
    *,
    tool_name: str,
    tool_args: dict[str, Any],
    error_type: str,
    error_message: str,
) -> str:
    payload = {
        "ok": False,
        "tool_name": tool_name,
        "tool_args": tool_args,
        "error_type": error_type,
        "error_message": error_message,
        "retry_guidance": (
            "Read the error_message, correct the invalid args, and issue a new tool call. "
            "Do not return this error directly to the user."
        ),
    }
    return json.dumps(payload, ensure_ascii=False)


def _evidence_group_key(row: dict[str, Any]) -> tuple[str, str, str, str, str, str]:
    return (
        _normalize_text_for_compare(row.get("gene")),
        _normalize_text_for_compare(row.get("object_category")),
        _normalize_text_for_compare(row.get("relation_type")),
        _normalize_text_for_compare(row.get("matched_text")),
        _normalize_text_for_compare(row.get("source_pmid")),
        _normalize_text_for_compare(row.get("source_title")),
    )


def _merge_evidence_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    settings = get_settings()
    grouped_rows: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = _evidence_group_key(row)
        existing = grouped_rows.get(key)
        normalized_evidence = _normalize_text_for_compare(row.get("evidence"))
        normalized_chunk = _normalize_text_for_compare(row.get("chunk_id"))
        if existing is None:
            grouped_rows[key] = {
                **row,
                "_evidence_variants": [str(row.get("evidence") or "").strip()] if normalized_evidence else [],
                "_evidence_variant_keys": {normalized_evidence} if normalized_evidence else set(),
                "_chunk_ids": [str(row.get("chunk_id") or "").strip()] if normalized_chunk else [],
                "_chunk_id_keys": {normalized_chunk} if normalized_chunk else set(),
                "_fact_ids": [str(row.get("fact_id") or "").strip()] if row.get("fact_id") else [],
                "_fact_id_keys": {_normalize_text_for_compare(row.get("fact_id"))} if row.get("fact_id") else set(),
            }
            continue

        if normalized_evidence and normalized_evidence not in existing["_evidence_variant_keys"]:
            existing["_evidence_variant_keys"].add(normalized_evidence)
            existing["_evidence_variants"].append(str(row.get("evidence") or "").strip())
        if normalized_chunk and normalized_chunk not in existing["_chunk_id_keys"]:
            existing["_chunk_id_keys"].add(normalized_chunk)
            existing["_chunk_ids"].append(str(row.get("chunk_id") or "").strip())
        normalized_fact_id = _normalize_text_for_compare(row.get("fact_id"))
        if normalized_fact_id and normalized_fact_id not in existing["_fact_id_keys"]:
            existing["_fact_id_keys"].add(normalized_fact_id)
            existing["_fact_ids"].append(str(row.get("fact_id") or "").strip())

        existing["fact_evidence_count"] = max(
            int(existing.get("fact_evidence_count") or 0),
            int(row.get("fact_evidence_count") or 0),
        )
        existing["fact_pmid_count"] = max(
            int(existing.get("fact_pmid_count") or 0),
            int(row.get("fact_pmid_count") or 0),
        )
        if _sort_confidence_key(row.get("confidence")) > _sort_confidence_key(existing.get("confidence")):
            existing["confidence"] = row.get("confidence")

    merged_rows: list[dict[str, Any]] = []
    for row in grouped_rows.values():
        evidence_variants = row.pop("_evidence_variants", [])
        row.pop("_evidence_variant_keys", None)
        chunk_ids = row.pop("_chunk_ids", [])
        row.pop("_chunk_id_keys", None)
        fact_ids = row.pop("_fact_ids", [])
        row.pop("_fact_id_keys", None)
        evidence_variants = [item for item in evidence_variants if item]
        chunk_ids = [item for item in chunk_ids if item]
        fact_ids = [item for item in fact_ids if item]
        row["evidence"] = "\n".join(
            evidence_variants[: max(settings.kg_evidence_texts_per_group, 1)]
        )
        row["chunk_id"] = ", ".join(chunk_ids[:3])
        row["fact_id"] = ", ".join(fact_ids[:3])
        row["merged_evidence_count"] = len(evidence_variants)
        row["merged_chunk_count"] = len(chunk_ids)
        merged_rows.append(row)
    return merged_rows


def build_evidence_payload(_state: KGSubgraphState) -> list[dict[str, Any]]:
    evidence_rows: list[dict[str, Any]] = []
    for message in _state.get("messages", []):
        if not isinstance(message, ToolMessage):
            continue
        evidence_rows.extend(safe_json_loads_list(str(message.content)))
    merged_rows = _merge_evidence_rows(evidence_rows)
    merged_rows.sort(
        key=lambda row: (
            _sort_confidence_key(row.get("confidence")),
            int(row.get("fact_evidence_count") or 0),
            int(row.get("fact_pmid_count") or 0),
            int(row.get("merged_evidence_count") or 0),
            str(row.get("gene") or ""),
            str(row.get("matched_text") or ""),
        ),
        reverse=True,
    )
    return merged_rows[: get_settings().kg_evidence_max_rows]


def build_finalize_messages(state: KGSubgraphState) -> list[BaseMessage]:
    question = get_subgraph_question(state)
    evidence = state.get("evidence")
    if not isinstance(evidence, list):
        evidence = build_evidence_payload(state)
    return [
        SystemMessage(
            content=(
                "你负责把知识图谱查询结果整理成适合前端展示的 Markdown。"
                "你现在只做最终整理，不再决定是否调用工具。"
                "只基于当前问题和已有上下文输出，不要编造信息。"
                "输出要清晰、美观、可直接渲染；不要输出代码围栏。"
                "evidence 输入已经做过去重、合并和截断，你应优先利用合并后的代表性证据，不要机械重复相似表述。"
                "只返回与当前问题直接相关的结果、基因、证据和结论；不直接相关的内容不要返回。"
                "如果用户要证据，或结论需要证据支撑，就逐条列出具体证据。"
                "证据要写查询结果里的原文，不要把 matched_text、evidence、文献原句、术语名词翻译成中文。"
                "可以加很短的中文标题或说明，但证据正文保持原文。"
                "每条证据尽量写清实体、关系、命中文本、关键结论、PMID 或来源。"
                "字段名不要机械照搬，可换成自然标题；但不要把具体证据内容改写丢失。"
                "不要使用难懂或过泛的“关联类型”作为列名。"
                "如果是 phenotype，优先写“表型”或“具体表型”；"
                "如果是 anatomy，优先写“表达位置”或“解剖位置”；"
                "如果是 process，优先写“生物学过程”或“功能过程”；"
                "如果需要概括证据方向，可用“证据方向”而不是“关联类型”。"
                "优先使用简单表格展示结果和证据；只有在内容明显不适合表格时，再改用短段落或要点列表。"
                "表格列名要自然、简洁、可读，避免过宽、过长、过密。"
                "默认只保留回答当前问题必需的列，不要为了凑整齐额外增加列。"
                "不要写“同上”“见上”“如上”“重复上一条”这类省略。"
                "表格里每一行都要写完整内容，证据原文不能用“同上”代替。"
                "不要输出“备注”“补充说明”这类额外列。"
                "如果信息确实重要，就直接并入现有列，不要单独再开一列。"
                "如果证据不足或没命中，就直接说明。"
                "如果问题涉及科学推理、发育生物学机制、疾病外推或候选基因假说，"
                "你必须显式区分以下四层：直接文献证据、学术局限与替代解释、合理但未证实的推测、后续验证建议。"
                "如果证据主要来自 knockdown 或 morpholino，不要把它表述成稳定 mutant 结论。"
                "如果表型是 small head、small eyes、curly tail、developmental delay 等非特异现象，"
                "不要直接上升为特定脑区畸形、神经管闭合缺陷或精细解剖异常，除非证据中明确支持。"
                "如果讨论斑马鱼脑解剖，不要直接套用哺乳动物特有的 neocortex、gyrus、sulcus 等结构术语。"
                "如果存在 paralog、功能冗余或遗传代偿风险，必须把这种不确定性明确写出。"
                "当证据不足时，使用“提示”“支持”“暗示”“可能”“需验证”等措辞，"
                "不要把推测写成已证实事实。"
                "如果当前工具结果没有提供实验方法、发育阶段、marker 或成像层面的直接信息，"
                "你必须明确说明这是当前结论的边界。"
            )
        ),
        HumanMessage(
            content=(
                f"question: {question}\n"
                f"evidence: {json.dumps(evidence, ensure_ascii=False)}"
            )
        ),
    ]


def _normalize_finalize_markdown(content: Any) -> str:
    text = str(content or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return "未生成有效结果。"

    if text.startswith("```markdown"):
        text = text[len("```markdown"):].strip()
    if text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()

    return text


def sanitize_subgraph_ai_message(
    message: AIMessage,
    user_round: int,
) -> AIMessage:
    additional_kwargs: dict[str, Any] = {}
    reasoning_content = (message.additional_kwargs or {}).get("reasoning_content")
    if reasoning_content:
        additional_kwargs["reasoning_content"] = reasoning_content
    additional_kwargs["user_round"] = user_round

    return AIMessage(
        content=_normalize_finalize_markdown(message.content),
        tool_calls=list(message.tool_calls or []),
        invalid_tool_calls=list(message.invalid_tool_calls or []),
        usage_metadata=message.usage_metadata,
        additional_kwargs=additional_kwargs,
        name=message.name,
        id=message.id,
    )


def sanitize_react_ai_message(
    message: AIMessage,
    user_round: int,
    react_turn: int,
) -> AIMessage:
    if message.tool_calls:
        return with_user_round(
            sanitize_subgraph_ai_message(message, user_round),
            user_round,
            react_turn=react_turn,
        )

    raw_content = str(message.content or "")
    normalized_content = _normalize_finalize_markdown(raw_content)
    if "没有更多可检索线索" in normalized_content:
        normalized_content = "当前没有更多可检索线索，交给 final 节点整理。"
    else:
        normalized_content = "当前证据已足够，交给 final 节点整理。"

    return AIMessage(
        content=normalized_content,
        tool_calls=[],
        invalid_tool_calls=list(message.invalid_tool_calls or []),
        usage_metadata=message.usage_metadata,
        additional_kwargs={
            **dict(message.additional_kwargs or {}),
            "user_round": user_round,
            "react_turn": react_turn,
        },
        name=message.name,
        id=message.id,
    )
