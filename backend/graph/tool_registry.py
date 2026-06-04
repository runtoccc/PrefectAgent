from __future__ import annotations

from typing import Any, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from neo4j import AsyncSession

from graph.tool_utils import (
    build_compare_literature_phenotypes_across_relations_query,
    build_check_genes_direct_literature_evidence_query,
    build_find_genes_by_literature_criteria_query,
    build_find_shared_literature_features_for_genes_query,
    build_gene_literature_evidence_query,
    build_object_literature_evidence_query,
    build_score_genes_by_literature_criteria_query,
    ensure_ascii_query_list,
    ensure_ascii_query_value,
    normalize_gene_list,
    normalize_literature_criteria,
    normalize_keywords,
    normalize_limit,
    resolve_literature_relation_types,
    resolve_object_node_labels_for_query,
    resolve_single_literature_relation_type,
    run_query,
)

REGISTERED_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_gene_literature_evidence",
            "description": (
                "根据基因名查询文献证据，可按 phenotype、anatomy、process、disease "
                "以及具体关系类型过滤，返回逐条 evidence 结果。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "gene": {
                        "type": "string",
                        "description": "要查询的基因符号，例如 tp53、sox10。必须使用英文/ASCII，不要传中文。",
                    },
                    "object_category": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "查询类别列表，可选 all、phenotype、anatomy、process、disease。"
                            "后端也兼容单个字符串或逗号分隔字符串。参数必须使用英文枚举值。"
                        ),
                    },
                    "relation_type": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "可选关系类型列表，可选 mutation_causes、knockout_causes、"
                            "knockdown_causes、overexpression_causes、associated_with、"
                            "regulates、required_for、affects_development_of、expressed_in、"
                            "model_of、rescues、all。后端也兼容单个字符串或逗号分隔字符串。"
                        ),
                    },
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "可选关键词列表，用于过滤命中的对象名、证据原文或文献标题，"
                            "例如 ['retina', 'apoptosis', 'bmp signaling']。"
                            "后端也兼容单个字符串或逗号分隔字符串。关键词必须是英文。"
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": "每种 relation_type 的返回上限，默认 10。",
                    },
                },
                "required": ["gene"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_genes_by_literature_criteria",
            "description": (
                "按多个文献层条件做同一基因交集筛选。适用于查询同时满足多个条件的基因，"
                "例如同时 EXPRESSED_IN 某组织且 REQUIRED_FOR 某过程，"
                "或既有某类致病表型又存在 RESCUES 证据。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "criteria": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "object_category": {"type": "string"},
                                "relation_type": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "keywords": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["object_category"],
                        },
                        "description": (
                            "交集条件列表。每个条件都作用在同一个 LiteratureGene 上。"
                            "object_category 必须是 phenotype、anatomy、process、disease 之一；"
                            "relation_type 和 keywords 可选。keywords 必须是英文。"
                        ),
                    },
                    "per_criterion_limit": {
                        "type": "integer",
                        "description": "每个条件为每个基因保留的命中样本上限，默认 5。",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回的基因上限，默认 10。",
                    },
                },
                "required": ["criteria"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_literature_phenotypes_across_relations",
            "description": (
                "比较同一批基因在两类 phenotype 关系下的表型差异，"
                "适用于比较 knockout 与 knockdown、mutation 与 knockdown 等差异。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "relation_type_a": {
                        "type": "string",
                        "description": (
                            "第一类 phenotype 关系，例如 knockout_causes、knockdown_causes、"
                            "mutation_causes、overexpression_causes、associated_with、rescues。"
                        ),
                    },
                    "relation_type_b": {
                        "type": "string",
                        "description": (
                            "第二类 phenotype 关系，例如 knockout_causes、knockdown_causes、"
                            "mutation_causes、overexpression_causes、associated_with、rescues。"
                        ),
                    },
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "可选 phenotype 关键词过滤，例如 ['curly tail', 'small eyes']。"
                            "后端也兼容单个字符串或逗号分隔字符串。关键词必须是英文。"
                        ),
                    },
                    "phenotype_limit": {
                        "type": "integer",
                        "description": "每个关系侧保留的 phenotype 名称上限，默认 10。",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回的基因上限，默认 10。",
                    },
                },
                "required": ["relation_type_a", "relation_type_b"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_gene_literature_evidence_by_object",
            "description": (
                "根据 phenotype、anatomy、process 或 disease 关键词反查相关基因及文献证据，"
                "返回逐条 evidence 结果。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "对象关键词列表，例如 ['retina', 'motor neuron', 'apoptosis']。"
                            "后端也兼容单个字符串或逗号分隔字符串。关键词必须是英文。"
                        ),
                    },
                    "object_category": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "对象类别列表，可选 all、phenotype、anatomy、process、disease。"
                            "后端也兼容单个字符串或逗号分隔字符串。参数必须使用英文枚举值。"
                        ),
                    },
                    "relation_type": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "可选关系类型列表，可选 mutation_causes、knockout_causes、"
                            "knockdown_causes、overexpression_causes、associated_with、"
                            "regulates、required_for、affects_development_of、expressed_in、"
                            "model_of、rescues、all。后端也兼容单个字符串或逗号分隔字符串。"
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": "每种 relation_type 的返回上限，默认 10。",
                    },
                },
                "required": ["keywords", "object_category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_shared_literature_features_for_genes",
            "description": (
                "输入一组已知种子基因，提取它们在文献层共享的 phenotype、anatomy、process、"
                "disease 特征，用于总结共同机制或生成候选筛选条件。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "genes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "种子基因列表，例如 ['sox10', 'atp8a2', 'pnpla6']。必须是英文/ASCII。",
                    },
                    "object_category": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "对象类别列表，可选 all、phenotype、anatomy、process、disease。"
                            "后端也兼容单个字符串或逗号分隔字符串。"
                        ),
                    },
                    "relation_type": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "可选关系类型列表，例如 mutation_causes、required_for、expressed_in、rescues。"
                        ),
                    },
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选英文关键词过滤，用于限制共享特征的主题范围。",
                    },
                    "min_gene_count": {
                        "type": "integer",
                        "description": "共享特征至少被多少个种子基因命中，默认 2。",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回共享特征上限，默认 20。",
                    },
                },
                "required": ["genes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_genes_direct_literature_evidence",
            "description": (
                "检查一组基因是否已经被文献层直接报道为与目标 phenotype、process、"
                "anatomy 或 disease 相关，适合在候选筛选后排除已有直接报道的基因。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "genes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "待检查的基因列表。必须是英文/ASCII。",
                    },
                    "object_category": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "目标对象类别列表，可选 all、phenotype、anatomy、process、disease。",
                    },
                    "relation_type": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选关系类型过滤列表。",
                    },
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "目标对象的英文关键词，例如 ['neural tube defect', 'small eyes']。",
                    },
                    "per_gene_limit": {
                        "type": "integer",
                        "description": "每个基因最多返回多少条直接命中摘要，默认 5。",
                    },
                },
                "required": ["genes", "keywords", "object_category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "score_genes_by_literature_criteria",
            "description": (
                "按一组文献层 criteria 对候选基因打分排序。每个 criterion 可设置 weight，"
                "适合把共享特征转成候选排序。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "genes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "候选基因列表。必须是英文/ASCII。",
                    },
                    "criteria": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "object_category": {"type": "string"},
                                "relation_type": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "keywords": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "weight": {
                                    "type": "integer",
                                },
                            },
                            "required": ["object_category"],
                        },
                        "description": (
                            "打分条件列表。每个条件作用于同一个 LiteratureGene，weight 可选，默认 1。"
                        ),
                    },
                    "per_criterion_limit": {
                        "type": "integer",
                        "description": "每个 criterion 为每个基因保留的命中样本上限，默认 3。",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回候选基因上限，默认 20。",
                    },
                },
                "required": ["genes", "criteria"],
            },
        },
    },
]


@tool("get_gene_literature_evidence")
async def get_gene_literature_evidence(
    session: AsyncSession,
    *,
    gene: str,
    object_category: Any = None,
    relation_type: Any = None,
    keywords: Any = None,
    keyword: Any = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按基因查询文献证据，支持对象类别、关系类型和关键词过滤。"""
    normalized_gene = ensure_ascii_query_value(str(gene), "gene")
    normalized_limit = normalize_limit(limit)
    normalized_keywords = normalize_keywords(keywords if keywords is not None else keyword)
    normalized_keywords = ensure_ascii_query_list(normalized_keywords, "keywords")
    node_labels = resolve_object_node_labels_for_query(
        object_category,
        relation_type,
    )
    relation_types = resolve_literature_relation_types(object_category, relation_type)
    return await run_query(
        session,
        build_gene_literature_evidence_query(),
        {
            "gene": normalized_gene,
            "node_labels": node_labels,
            "relation_types": relation_types,
            "keywords": normalized_keywords,
            "has_keywords": bool(normalized_keywords),
            "limit": normalized_limit,
        },
    )


@tool("find_genes_by_literature_criteria")
async def find_genes_by_literature_criteria(
    session: AsyncSession,
    *,
    criteria: Any,
    per_criterion_limit: int = 5,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按多个文献层条件求同一基因的交集。"""
    normalized_criteria = normalize_literature_criteria(criteria)
    normalized_limit = normalize_limit(limit)
    normalized_per_criterion_limit = normalize_limit(per_criterion_limit)
    return await run_query(
        session,
        build_find_genes_by_literature_criteria_query(),
        {
            "criteria": normalized_criteria,
            "per_criterion_limit": normalized_per_criterion_limit,
            "limit": normalized_limit,
        },
    )


@tool("compare_literature_phenotypes_across_relations")
async def compare_literature_phenotypes_across_relations(
    session: AsyncSession,
    *,
    relation_type_a: str,
    relation_type_b: str,
    keywords: Any = None,
    keyword: Any = None,
    phenotype_limit: int = 10,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """比较同一基因在两类 phenotype 关系下的表型差异。"""
    normalized_relation_type_a = resolve_single_literature_relation_type(
        relation_type_a,
        object_category="phenotype",
    )
    normalized_relation_type_b = resolve_single_literature_relation_type(
        relation_type_b,
        object_category="phenotype",
    )
    normalized_keywords = normalize_keywords(
        keywords if keywords is not None else keyword
    )
    normalized_keywords = ensure_ascii_query_list(normalized_keywords, "keywords")
    return await run_query(
        session,
        build_compare_literature_phenotypes_across_relations_query(),
        {
            "relation_type_a": normalized_relation_type_a,
            "relation_type_b": normalized_relation_type_b,
            "keywords": normalized_keywords,
            "has_keywords": bool(normalized_keywords),
            "phenotype_limit": normalize_limit(phenotype_limit),
            "limit": normalize_limit(limit),
        },
    )


@tool("get_gene_literature_evidence_by_object")
async def get_gene_literature_evidence_by_object(
    session: AsyncSession,
    *,
    object_category: Any = None,
    relation_type: Any = None,
    keywords: Any = None,
    keyword: Any = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按对象关键词查询相关基因及文献证据。"""
    normalized_keywords = normalize_keywords(keywords if keywords is not None else keyword)
    normalized_keywords = ensure_ascii_query_list(normalized_keywords, "keywords")
    if not normalized_keywords:
        raise ValueError("keywords must not be empty")

    normalized_limit = normalize_limit(limit)
    if object_category is None:
        raise ValueError("object_category must not be empty")

    node_labels = resolve_object_node_labels_for_query(
        object_category,
        relation_type,
    )
    relation_types = resolve_literature_relation_types(object_category, relation_type)
    return await run_query(
        session,
        build_object_literature_evidence_query(),
        {
            "keywords": normalized_keywords,
            "node_labels": node_labels,
            "relation_types": relation_types,
            "limit": normalized_limit,
        },
    )


@tool("find_shared_literature_features_for_genes")
async def find_shared_literature_features_for_genes(
    session: AsyncSession,
    *,
    genes: Any,
    object_category: Any = None,
    relation_type: Any = None,
    keywords: Any = None,
    keyword: Any = None,
    min_gene_count: int = 2,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """提取一组种子基因在文献层共享的特征。"""
    normalized_genes = normalize_gene_list(genes)
    normalized_keywords = normalize_keywords(keywords if keywords is not None else keyword)
    normalized_keywords = ensure_ascii_query_list(normalized_keywords, "keywords")
    node_labels = resolve_object_node_labels_for_query(
        object_category,
        relation_type,
    )
    relation_types = resolve_literature_relation_types(object_category, relation_type)
    return await run_query(
        session,
        build_find_shared_literature_features_for_genes_query(),
        {
            "genes": normalized_genes,
            "node_labels": node_labels,
            "relation_types": relation_types,
            "keywords": normalized_keywords,
            "has_keywords": bool(normalized_keywords),
            "min_gene_count": normalize_limit(min_gene_count),
            "limit": normalize_limit(limit),
        },
    )


@tool("check_genes_direct_literature_evidence")
async def check_genes_direct_literature_evidence(
    session: AsyncSession,
    *,
    genes: Any,
    object_category: Any = None,
    relation_type: Any = None,
    keywords: Any = None,
    keyword: Any = None,
    per_gene_limit: int = 5,
) -> list[dict[str, Any]]:
    """检查候选基因是否已存在目标对象的直接文献证据。"""
    normalized_genes = normalize_gene_list(genes)
    normalized_keywords = normalize_keywords(keywords if keywords is not None else keyword)
    normalized_keywords = ensure_ascii_query_list(normalized_keywords, "keywords")
    if not normalized_keywords:
        raise ValueError("keywords must not be empty")
    if object_category is None:
        raise ValueError("object_category must not be empty")
    node_labels = resolve_object_node_labels_for_query(
        object_category,
        relation_type,
    )
    relation_types = resolve_literature_relation_types(object_category, relation_type)
    return await run_query(
        session,
        build_check_genes_direct_literature_evidence_query(),
        {
            "genes": normalized_genes,
            "node_labels": node_labels,
            "relation_types": relation_types,
            "keywords": normalized_keywords,
            "has_keywords": bool(normalized_keywords),
            "per_gene_limit": normalize_limit(per_gene_limit),
        },
    )


@tool("score_genes_by_literature_criteria")
async def score_genes_by_literature_criteria(
    session: AsyncSession,
    *,
    genes: Any,
    criteria: Any,
    per_criterion_limit: int = 3,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """按多组文献条件对候选基因打分排序。"""
    normalized_genes = normalize_gene_list(genes)
    normalized_criteria = normalize_literature_criteria(criteria)
    total_weight = sum(int(item.get("weight", 1)) for item in normalized_criteria)
    return await run_query(
        session,
        build_score_genes_by_literature_criteria_query(),
        {
            "genes": normalized_genes,
            "criteria": normalized_criteria,
            "total_weight": max(total_weight, 1),
            "per_criterion_limit": normalize_limit(per_criterion_limit),
            "limit": normalize_limit(limit),
        },
    )


def get_registered_tool_schemas() -> list[dict[str, Any]]:
    return REGISTERED_TOOL_SCHEMAS



def get_registered_tools() -> list[BaseTool]:
    return [
        get_gene_literature_evidence,
        find_genes_by_literature_criteria,
        compare_literature_phenotypes_across_relations,
        get_gene_literature_evidence_by_object,
        find_shared_literature_features_for_genes,
        check_genes_direct_literature_evidence,
        score_genes_by_literature_criteria,
    ]



def get_tool_map() -> dict[str, BaseTool]:
    return {tool_item.name: tool_item for tool_item in get_registered_tools()}


async def invoke_registered_tool(
    tool_name: str,
    args: dict[str, Any],
    config: Optional[RunnableConfig] = None,
) -> Any:
    tool_instance = get_tool_map().get(tool_name)
    if tool_instance is None:
        raise KeyError(f"Tool not registered: {tool_name}")
    return await tool_instance.ainvoke(args, config=config)
