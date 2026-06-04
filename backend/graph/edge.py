from __future__ import annotations

from langchain_core.messages import AIMessage

from graph.kg_subgraph_node_utils import should_run_periodic_kg_context_compression
from graph.state import ConversationState, KGSubgraphState, MainGraphState

MAX_KG_REACT_TURNS = 4
MAX_CONSECUTIVE_TOOL_ERRORS = 3


def route_after_classification(state: MainGraphState) -> str:
    mode = state.get("mode", "general")
    if mode == "graph":
        return "run_kg_subgraph"
    return "general_qa"


def route_after_resolution(state: ConversationState) -> str:
    query_plan = state.get("query_plan", {})
    entity_resolution = state.get("entity_resolution", {})
    intent = query_plan.get("intent")
    resolved_gene_symbol = entity_resolution.get("resolved_gene_symbol")

    if intent == "protein_coding_go_no_pathway":
        return "retrieve_special"

    if resolved_gene_symbol:
        return "dispatch_retrievals"

    return "finalize_no_gene"


def route_after_kg_react_thinker(state: KGSubgraphState) -> str:
    if state.get("react_turn_count", 0) >= MAX_KG_REACT_TURNS:
        return "kg_evidence_assembler"
    for message in reversed(list(state.get("messages", []))):
        if isinstance(message, AIMessage):
            return "kg_tool_executor" if message.tool_calls else "kg_evidence_assembler"
    return "kg_evidence_assembler"


def route_after_kg_tool_executor(state: KGSubgraphState) -> str:
    if state.get("consecutive_tool_error_count", 0) >= MAX_CONSECUTIVE_TOOL_ERRORS:
        return "kg_evidence_assembler"
    if state.get("tool_errors"):
        return "kg_tool_error_handler"
    if should_run_periodic_kg_context_compression(state):
        return "kg_context_compressor"
    return "kg_react_thinker"


def route_after_kg_tool_error_handler(state: KGSubgraphState) -> str:
    if state.get("consecutive_tool_error_count", 0) >= MAX_CONSECUTIVE_TOOL_ERRORS:
        return "kg_evidence_assembler"
    if should_run_periodic_kg_context_compression(state):
        return "kg_context_compressor"
    return "kg_react_thinker"
