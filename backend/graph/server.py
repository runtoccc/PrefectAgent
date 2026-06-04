from __future__ import annotations

import asyncio

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from core.config import Settings, get_settings
from graph.edge import (
    route_after_classification,
    route_after_kg_react_thinker,
    route_after_kg_tool_error_handler,
    route_after_kg_tool_executor,
)
from graph.kg_subgraph_nodes import (
    kg_context_compressor,
    kg_evidence_assembler,
    kg_finalize,
    kg_react_memory_summarizer,
    kg_react_thinker,
    kg_tool_error_handler,
    kg_tool_executor,
)
from graph.main_graph_nodes import classify_request, compress_context, general_qa, run_kg_subgraph
from graph.state import KGSubgraphState, MainGraphState

_graph_pool: AsyncConnectionPool | None = None
_compiled_main_graph = None
_compiled_kg_subgraph = None
_graph_init_lock = asyncio.Lock()


class KGSubgraphServer:
    """KG 子图服务：负责构建并编译知识图谱子图。"""

    def build_graph(self):
        builder = StateGraph(KGSubgraphState)
        builder.add_node("kg_react_thinker", kg_react_thinker)
        builder.add_node("kg_tool_executor", kg_tool_executor)
        builder.add_node("kg_tool_error_handler", kg_tool_error_handler)
        builder.add_node("kg_context_compressor", kg_context_compressor)
        builder.add_node("kg_evidence_assembler", kg_evidence_assembler)
        builder.add_node("kg_finalize", kg_finalize)
        builder.add_node("kg_react_memory_summarizer", kg_react_memory_summarizer)
        builder.add_edge(START, "kg_react_thinker")
        builder.add_conditional_edges(
            "kg_react_thinker",
            route_after_kg_react_thinker,
            {
                "kg_tool_executor": "kg_tool_executor",
                "kg_evidence_assembler": "kg_evidence_assembler",
            },
        )
        builder.add_conditional_edges(
            "kg_tool_executor",
            route_after_kg_tool_executor,
            {
                "kg_tool_error_handler": "kg_tool_error_handler",
                "kg_context_compressor": "kg_context_compressor",
                "kg_react_thinker": "kg_react_thinker",
            },
        )
        builder.add_conditional_edges(
            "kg_tool_error_handler",
            route_after_kg_tool_error_handler,
            {
                "kg_context_compressor": "kg_context_compressor",
                "kg_react_thinker": "kg_react_thinker",
                "kg_evidence_assembler": "kg_evidence_assembler",
            },
        )
        builder.add_edge("kg_context_compressor", "kg_react_thinker")
        builder.add_edge("kg_evidence_assembler", "kg_finalize")
        builder.add_edge("kg_finalize", "kg_react_memory_summarizer")
        builder.add_edge("kg_react_memory_summarizer", END)
        return builder.compile()


class MainGraphServer:
    """主图服务：负责构建、编译并暴露主编排图。"""

    def __init__(self, pool: AsyncConnectionPool) -> None:
        self.pool = pool
        self.checkpointer = AsyncPostgresSaver(pool)

    async def setup(self) -> None:
        await self.checkpointer.setup()

    def build_graph(self):
        builder = StateGraph(MainGraphState)
        builder.add_node("classify_request", classify_request)
        builder.add_node("general_qa", general_qa)
        builder.add_node("run_kg_subgraph", run_kg_subgraph)
        builder.add_node("compress_context", compress_context)
        builder.add_edge(START, "classify_request")
        builder.add_conditional_edges(
            "classify_request",
            route_after_classification,
            {
                "general_qa": "general_qa",
                "run_kg_subgraph": "run_kg_subgraph",
            },
        )
        builder.add_edge("general_qa", "compress_context")
        builder.add_edge("run_kg_subgraph", "compress_context")
        builder.add_edge("compress_context", END)
        return builder.compile(checkpointer=self.checkpointer)


GraphService = MainGraphServer


async def _get_graph_pool(settings: Settings | None = None) -> AsyncConnectionPool:
    global _graph_pool

    if _graph_pool is not None:
        print("graph pool already initialized")
        return _graph_pool

    resolved_settings = settings or get_settings()
    print(f"initializing graph postgres pool: host={resolved_settings.postgres.sync_url}")
    _graph_pool = AsyncConnectionPool(
        conninfo=resolved_settings.postgres.sync_url,
        open=False,
        min_size=10,
        max_size=20,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        },
    )
    print("opening graph postgres pool")
    await _graph_pool.open()
    print("graph postgres pool opened")
    return _graph_pool


def _build_compiled_kg_subgraph():
    service = KGSubgraphServer()
    return service.build_graph()


async def get_compiled_kg_subgraph(settings: Settings | None = None):
    global _compiled_kg_subgraph

    if _compiled_kg_subgraph is not None:
        print("compiled kg subgraph cache hit")
        return _compiled_kg_subgraph

    async with _graph_init_lock:
        if _compiled_kg_subgraph is not None:
            print("compiled kg subgraph cache hit after lock")
            return _compiled_kg_subgraph

        print("initializing compiled kg subgraph")
        await _get_graph_pool(settings)
        print("building kg subgraph")
        _compiled_kg_subgraph = _build_compiled_kg_subgraph()
        print("kg subgraph compiled successfully")
        return _compiled_kg_subgraph


async def get_compiled_graph(settings: Settings | None = None):
    global _compiled_main_graph, _compiled_kg_subgraph

    print("enter get_compiled_graph")
    if _compiled_main_graph is not None:
        print("compiled main graph cache hit")
        return _compiled_main_graph

    print("waiting graph init lock")
    async with _graph_init_lock:
        print("acquired graph init lock")
        if _compiled_main_graph is not None:
            print("compiled main graph cache hit after lock")
            return _compiled_main_graph

        print("initializing compiled main graph")
        print("before _get_graph_pool")
        pool = await _get_graph_pool(settings)
        print("after _get_graph_pool")
        if _compiled_kg_subgraph is None:
            print("kg subgraph not ready, compiling before main graph")
            _compiled_kg_subgraph = _build_compiled_kg_subgraph()
            print("kg subgraph compiled during main graph init")
        service = MainGraphServer(pool=pool)
        print("before checkpointer setup")
        await service.setup()
        print("after checkpointer setup")
        print("before build main graph")
        _compiled_main_graph = service.build_graph()
        print("after build main graph")
        print("main graph compiled successfully")
        return _compiled_main_graph


async def close_graph_resources() -> None:
    global _graph_pool, _compiled_main_graph, _compiled_kg_subgraph

    if _graph_pool is not None:
        print("closing graph postgres pool")
        await _graph_pool.close()
        print("graph postgres pool closed")

    _graph_pool = None
    _compiled_main_graph = None
    _compiled_kg_subgraph = None
