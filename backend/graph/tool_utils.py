from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from neo4j import AsyncSession

OBJECT_CATEGORY_TO_NODE_LABELS = {
    "phenotype": ["LiteraturePhenotype"],
    "anatomy": ["LiteratureAnatomy"],
    "process": ["LiteratureProcess"],
    "disease": ["LiteratureDisease"],
    "all": [
        "LiteraturePhenotype",
        "LiteratureAnatomy",
        "LiteratureProcess",
        "LiteratureDisease",
    ],
}

OBJECT_CATEGORY_TO_RELATION_TYPES = {
    "phenotype": [
        "MUTATION_CAUSES",
        "KNOCKOUT_CAUSES",
        "KNOCKDOWN_CAUSES",
        "OVEREXPRESSION_CAUSES",
        "ASSOCIATED_WITH",
        "RESCUES",
    ],
    "anatomy": ["EXPRESSED_IN"],
    "process": ["REGULATES", "REQUIRED_FOR", "AFFECTS_DEVELOPMENT_OF"],
    "disease": ["MODEL_OF", "RESCUES"],
    "all": [
        "MUTATION_CAUSES",
        "KNOCKOUT_CAUSES",
        "KNOCKDOWN_CAUSES",
        "OVEREXPRESSION_CAUSES",
        "ASSOCIATED_WITH",
        "REGULATES",
        "REQUIRED_FOR",
        "AFFECTS_DEVELOPMENT_OF",
        "EXPRESSED_IN",
        "MODEL_OF",
        "RESCUES",
    ],
}

RELATION_TYPE_TO_NODE_LABELS = {
    "MUTATION_CAUSES": ["LiteraturePhenotype"],
    "KNOCKOUT_CAUSES": ["LiteraturePhenotype"],
    "KNOCKDOWN_CAUSES": ["LiteraturePhenotype"],
    "OVEREXPRESSION_CAUSES": ["LiteraturePhenotype"],
    "ASSOCIATED_WITH": ["LiteraturePhenotype"],
    "REGULATES": ["LiteratureProcess"],
    "REQUIRED_FOR": ["LiteratureProcess"],
    "AFFECTS_DEVELOPMENT_OF": ["LiteratureProcess"],
    "EXPRESSED_IN": ["LiteratureAnatomy"],
    "MODEL_OF": ["LiteratureDisease"],
    "RESCUES": ["LiteraturePhenotype", "LiteratureDisease"],
}

def normalize_limit(limit: int) -> int:
    return max(1, min(int(limit), 50))


def normalize_weight(weight: Any) -> int:
    return max(1, min(int(weight), 10))


def normalize_str_list(value: Any, *, default: list[str] | None = None) -> list[str]:
    if value is None:
        return list(default or [])
    if isinstance(value, str):
        parts = (
            value.replace("\n", ",")
            .replace("，", ",")
            .replace("、", ",")
            .split(",")
        )
        return [part.strip() for part in parts if part.strip()]
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray)):
        normalized: list[str] = []
        for item in value:
            normalized.extend(normalize_str_list(item))
        deduped: list[str] = []
        seen: set[str] = set()
        for item in normalized:
            lowered = item.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            deduped.append(item)
        return deduped
    text = str(value).strip()
    return [text] if text else list(default or [])


def normalize_keywords(value: Any) -> list[str]:
    return [item.lower() for item in normalize_str_list(value)]


def ensure_ascii_query_value(value: str, field_name: str) -> str:
    normalized_value = value.strip()
    if not normalized_value:
        return normalized_value
    if not normalized_value.isascii():
        raise ValueError(f"{field_name} must be English/ASCII, got {value!r}")
    return normalized_value


def ensure_ascii_query_list(values: list[str], field_name: str) -> list[str]:
    return [ensure_ascii_query_value(value, field_name) for value in values]


def normalize_gene_list(value: Any, field_name: str = "genes") -> list[str]:
    normalized_genes = normalize_str_list(value)
    normalized_genes = ensure_ascii_query_list(normalized_genes, field_name)
    if not normalized_genes:
        raise ValueError(f"{field_name} must not be empty")
    return normalized_genes


def normalize_object_categories(
    value: Any,
    *,
    default: list[str] | None = None,
) -> list[str]:
    categories = normalize_str_list(value, default=default or ["all"])
    if not categories:
        categories = list(default or ["all"])
    normalized: list[str] = []
    for category in categories:
        lowered = category.strip().lower()
        if lowered not in OBJECT_CATEGORY_TO_NODE_LABELS:
            supported = ", ".join(sorted(OBJECT_CATEGORY_TO_NODE_LABELS))
            raise ValueError(
                f"Unsupported object_category: {category!r}. "
                f"Supported values: {supported}"
            )
        normalized.append(lowered)
    return normalized


def resolve_object_node_labels(object_category: Any) -> list[str]:
    resolved_labels: list[str] = []
    seen_labels: set[str] = set()
    for category in normalize_object_categories(object_category):
        for label in OBJECT_CATEGORY_TO_NODE_LABELS[category]:
            if label in seen_labels:
                continue
            seen_labels.add(label)
            resolved_labels.append(label)
    return resolved_labels


def resolve_object_node_labels_for_query(
    object_category: Any,
    relation_type: Any = None,
) -> list[str]:
    resolved_labels = resolve_object_node_labels(object_category)
    requested_relation_types = normalize_str_list(relation_type)
    if not requested_relation_types:
        return resolved_labels

    seen_labels = set(resolved_labels)
    for item in requested_relation_types:
        normalized_item = item.strip().upper()
        if normalized_item == "ALL":
            return resolve_object_node_labels("all")
        if normalized_item not in RELATION_TYPE_TO_NODE_LABELS:
            continue
        for label in RELATION_TYPE_TO_NODE_LABELS[normalized_item]:
            if label in seen_labels:
                continue
            seen_labels.add(label)
            resolved_labels.append(label)
    return resolved_labels


def resolve_literature_relation_types(
    object_category: Any,
    relation_type: Any = None,
) -> list[str]:
    categories = normalize_object_categories(object_category)
    default_relation_types: list[str] = []
    seen_defaults: set[str] = set()
    for category in categories:
        for item in OBJECT_CATEGORY_TO_RELATION_TYPES[category]:
            if item in seen_defaults:
                continue
            seen_defaults.add(item)
            default_relation_types.append(item)

    requested = normalize_str_list(relation_type, default=default_relation_types)
    if not requested:
        requested = list(default_relation_types)

    resolved: list[str] = []
    seen_resolved: set[str] = set()
    for item in requested:
        normalized_item = item.strip().upper()
        if normalized_item == "ALL":
            for relation_name in OBJECT_CATEGORY_TO_RELATION_TYPES["all"]:
                if relation_name in seen_resolved:
                    continue
                seen_resolved.add(relation_name)
                resolved.append(relation_name)
            continue
        if normalized_item not in OBJECT_CATEGORY_TO_RELATION_TYPES["all"]:
            supported = ", ".join(
                sorted(name.lower() for name in OBJECT_CATEGORY_TO_RELATION_TYPES["all"])
            )
            raise ValueError(
                f"Unsupported relation_type: {item!r}. Supported values: {supported}"
            )
        if normalized_item in seen_resolved:
            continue
        seen_resolved.add(normalized_item)
        resolved.append(normalized_item)
    return resolved


def resolve_single_literature_relation_type(
    relation_type: Any,
    *,
    object_category: str | None = None,
) -> str:
    if relation_type is None:
        raise ValueError("relation_type must not be empty")
    resolved = resolve_literature_relation_types(
        object_category or "all",
        relation_type,
    )
    if len(resolved) != 1:
        raise ValueError("relation_type must contain exactly one value")
    return resolved[0]


def normalize_literature_criteria(criteria: Any) -> list[dict[str, Any]]:
    raw_items = criteria if isinstance(criteria, list) else [criteria]
    normalized_items: list[dict[str, Any]] = []

    for index, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            raise ValueError("each criteria item must be an object")

        object_category = item.get("object_category")
        if object_category is None:
            raise ValueError("criteria.object_category must not be empty")
        normalized_categories = normalize_object_categories(object_category)
        if len(normalized_categories) != 1 or normalized_categories[0] == "all":
            raise ValueError(
                "each criteria.object_category must be one specific value: "
                "phenotype, anatomy, process, or disease"
            )

        normalized_object_category = normalized_categories[0]
        normalized_keywords = normalize_keywords(item.get("keywords"))
        normalized_keywords = ensure_ascii_query_list(
            normalized_keywords,
            f"criteria[{index}].keywords",
        )
        normalized_relation_types = resolve_literature_relation_types(
            normalized_object_category,
            item.get("relation_type"),
        )
        normalized_items.append(
            {
                "criterion_index": index - 1,
                "label": str(item.get("label") or f"criterion_{index}").strip(),
                "object_category": normalized_object_category,
                "node_labels": resolve_object_node_labels_for_query(
                    normalized_object_category,
                    normalized_relation_types,
                ),
                "relation_types": normalized_relation_types,
                "keywords": normalized_keywords,
                "has_keywords": bool(normalized_keywords),
                "weight": normalize_weight(item.get("weight", 1)),
            }
        )

    if not normalized_items:
        raise ValueError("criteria must not be empty")
    return normalized_items


async def run_query(
    session: AsyncSession,
    cypher: str,
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    result = await session.run(cypher, params)
    rows: list[dict[str, Any]] = []
    async for record in result:
        rows.append(dict(record))
    return rows


def build_gene_literature_evidence_query() -> str:
    return """
UNWIND $relation_types AS target_relation_type
CALL {
  WITH target_relation_type
  MATCH (lg:LiteratureGene)-[r]->(obj)
  WHERE type(r) = target_relation_type
    AND any(label IN labels(obj) WHERE label IN $node_labels)
    AND (
      toLower(coalesce(lg.symbol, '')) = toLower($gene)
      OR toLower(coalesce(lg.name, '')) = toLower($gene)
      OR toLower(coalesce(lg.original_text, '')) = toLower($gene)
    )
    AND (
      $has_keywords = false
      OR any(keyword IN $keywords WHERE
        toLower(coalesce(obj.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH lg, obj, r, target_relation_type
  UNWIND CASE
    WHEN size(coalesce(r.evidence_texts, [])) = 0 THEN [null]
    ELSE range(0, size(coalesce(r.evidence_texts, [])) - 1)
  END AS evidence_index
  RETURN
    coalesce(lg.symbol, lg.name, lg.original_text, $gene) AS gene,
    CASE
      WHEN 'LiteraturePhenotype' IN labels(obj) THEN 'phenotype'
      WHEN 'LiteratureAnatomy' IN labels(obj) THEN 'anatomy'
      WHEN 'LiteratureProcess' IN labels(obj) THEN 'process'
      WHEN 'LiteratureDisease' IN labels(obj) THEN 'disease'
      ELSE 'other'
    END AS object_category,
    target_relation_type AS relation_type,
    coalesce(obj.name, obj.node_id) AS matched_text,
    coalesce(r.confidence_tier, '') AS confidence,
    coalesce(r.fact_id, '') AS fact_id,
    coalesce(r.evidence_count, 0) AS fact_evidence_count,
    coalesce(r.pmid_count, 0) AS fact_pmid_count,
    coalesce(r.evidence_chunk_ids[evidence_index], '') AS chunk_id,
    coalesce(r.evidence_pmids[evidence_index], '') AS source_pmid,
    coalesce(r.evidence_titles[evidence_index], '') AS source_title,
    coalesce(r.evidence_texts[evidence_index], '') AS evidence
  ORDER BY
    fact_evidence_count DESC,
    fact_pmid_count DESC,
    source_pmid DESC,
    chunk_id ASC
  LIMIT $limit
}
RETURN
  gene,
  object_category,
  relation_type,
  matched_text,
  confidence,
  fact_id,
  fact_evidence_count,
  fact_pmid_count,
  chunk_id,
  source_pmid,
  source_title,
  evidence
ORDER BY
  object_category ASC,
  relation_type ASC,
  fact_evidence_count DESC,
  source_pmid DESC,
  chunk_id ASC
"""


def build_object_literature_evidence_query() -> str:
    return """
UNWIND $relation_types AS target_relation_type
CALL {
  WITH target_relation_type
  MATCH (lg:LiteratureGene)-[r]->(obj)
  WHERE type(r) = target_relation_type
    AND any(label IN labels(obj) WHERE label IN $node_labels)
    AND any(keyword IN $keywords WHERE
      toLower(coalesce(obj.name, '')) CONTAINS keyword
      OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
      OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
    )
  WITH lg, obj, r, target_relation_type
  UNWIND CASE
    WHEN size(coalesce(r.evidence_texts, [])) = 0 THEN [null]
    ELSE range(0, size(coalesce(r.evidence_texts, [])) - 1)
  END AS evidence_index
  RETURN
    coalesce(lg.symbol, lg.name, lg.original_text, '') AS gene,
    CASE
      WHEN 'LiteraturePhenotype' IN labels(obj) THEN 'phenotype'
      WHEN 'LiteratureAnatomy' IN labels(obj) THEN 'anatomy'
      WHEN 'LiteratureProcess' IN labels(obj) THEN 'process'
      WHEN 'LiteratureDisease' IN labels(obj) THEN 'disease'
      ELSE 'other'
    END AS object_category,
    target_relation_type AS relation_type,
    coalesce(obj.name, obj.node_id) AS matched_text,
    coalesce(r.confidence_tier, '') AS confidence,
    coalesce(r.fact_id, '') AS fact_id,
    coalesce(r.evidence_count, 0) AS fact_evidence_count,
    coalesce(r.pmid_count, 0) AS fact_pmid_count,
    coalesce(r.evidence_chunk_ids[evidence_index], '') AS chunk_id,
    coalesce(r.evidence_pmids[evidence_index], '') AS source_pmid,
    coalesce(r.evidence_titles[evidence_index], '') AS source_title,
    coalesce(r.evidence_texts[evidence_index], '') AS evidence
  ORDER BY
    fact_evidence_count DESC,
    fact_pmid_count DESC,
    source_pmid DESC,
    chunk_id ASC
  LIMIT $limit
}
RETURN
  gene,
  object_category,
  relation_type,
  matched_text,
  confidence,
  fact_id,
  fact_evidence_count,
  fact_pmid_count,
  chunk_id,
  source_pmid,
  source_title,
  evidence
ORDER BY
  object_category ASC,
  relation_type ASC,
  fact_evidence_count DESC,
  source_pmid DESC,
  chunk_id ASC
"""


def build_find_genes_by_literature_criteria_query() -> str:
    return """
MATCH (lg:LiteratureGene)
CALL {
  WITH lg
  WITH lg, $criteria AS criteria
  UNWIND range(0, size(criteria) - 1) AS criterion_index
  WITH lg, criterion_index, criteria[criterion_index] AS criterion
  MATCH (lg)-[r]->(obj)
  WHERE type(r) IN criterion.relation_types
    AND any(label IN labels(obj) WHERE label IN criterion.node_labels)
    AND (
      criterion.has_keywords = false
      OR any(keyword IN criterion.keywords WHERE
        toLower(coalesce(obj.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH criterion_index, criterion, obj, r
  ORDER BY
    coalesce(r.evidence_count, 0) DESC,
    coalesce(r.pmid_count, 0) DESC,
    coalesce(obj.name, obj.node_id) ASC
  WITH
    criterion_index,
    criterion,
    collect({
      matched_text: coalesce(obj.name, obj.node_id),
      relation_type: type(r),
      confidence: coalesce(r.confidence_tier, ''),
      fact_id: coalesce(r.fact_id, ''),
      fact_evidence_count: coalesce(r.evidence_count, 0),
      fact_pmid_count: coalesce(r.pmid_count, 0),
      source_pmids: coalesce(r.evidence_pmids, [])[0..3]
    })[0..$per_criterion_limit] AS matches
  WHERE size(matches) > 0
  RETURN
    collect({
      criterion_index: criterion_index,
      label: coalesce(criterion.label, ''),
      object_category: criterion.object_category,
      relation_types: criterion.relation_types,
      keywords: criterion.keywords,
      matches: matches
    }) AS matched_criteria,
    collect(criterion_index) AS hit_indexes
}
WITH lg, matched_criteria, hit_indexes
WHERE size(hit_indexes) = size($criteria)
RETURN
  coalesce(lg.symbol, lg.name, lg.original_text, '') AS gene,
  matched_criteria
ORDER BY gene ASC
LIMIT $limit
"""


def build_compare_literature_phenotypes_across_relations_query() -> str:
    return """
MATCH (lg:LiteratureGene)
CALL {
  WITH lg
  MATCH (lg)-[r:KNOCKDOWN_CAUSES|KNOCKOUT_CAUSES|MUTATION_CAUSES|OVEREXPRESSION_CAUSES|ASSOCIATED_WITH|RESCUES]->(p:LiteraturePhenotype)
  WHERE type(r) = $relation_type_a
    AND (
      $has_keywords = false
      OR any(keyword IN $keywords WHERE
        toLower(coalesce(p.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH p, r
  ORDER BY coalesce(r.evidence_count, 0) DESC, coalesce(p.name, p.node_id) ASC
  RETURN collect(DISTINCT coalesce(p.name, p.node_id))[0..$phenotype_limit] AS phenotypes_a
}
CALL {
  WITH lg
  MATCH (lg)-[r:KNOCKDOWN_CAUSES|KNOCKOUT_CAUSES|MUTATION_CAUSES|OVEREXPRESSION_CAUSES|ASSOCIATED_WITH|RESCUES]->(p:LiteraturePhenotype)
  WHERE type(r) = $relation_type_b
    AND (
      $has_keywords = false
      OR any(keyword IN $keywords WHERE
        toLower(coalesce(p.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH p, r
  ORDER BY coalesce(r.evidence_count, 0) DESC, coalesce(p.name, p.node_id) ASC
  RETURN collect(DISTINCT coalesce(p.name, p.node_id))[0..$phenotype_limit] AS phenotypes_b
}
WITH
  lg,
  phenotypes_a,
  phenotypes_b,
  [name IN phenotypes_a WHERE NOT name IN phenotypes_b] AS only_in_a,
  [name IN phenotypes_b WHERE NOT name IN phenotypes_a] AS only_in_b
WHERE size(phenotypes_a) > 0
  AND size(phenotypes_b) > 0
  AND (size(only_in_a) > 0 OR size(only_in_b) > 0)
RETURN
  coalesce(lg.symbol, lg.name, lg.original_text, '') AS gene,
  $relation_type_a AS relation_type_a,
  $relation_type_b AS relation_type_b,
  phenotypes_a,
  phenotypes_b,
  only_in_a,
  only_in_b
ORDER BY
  (size(only_in_a) + size(only_in_b)) DESC,
  gene ASC
LIMIT $limit
"""


def build_find_shared_literature_features_for_genes_query() -> str:
    return """
UNWIND $genes AS target_gene
MATCH (lg:LiteratureGene)-[r]->(obj)
WHERE any(label IN labels(obj) WHERE label IN $node_labels)
  AND type(r) IN $relation_types
  AND (
    toLower(coalesce(lg.symbol, '')) = toLower(target_gene)
    OR toLower(coalesce(lg.name, '')) = toLower(target_gene)
    OR toLower(coalesce(lg.original_text, '')) = toLower(target_gene)
  )
  AND (
    $has_keywords = false
    OR any(keyword IN $keywords WHERE
      toLower(coalesce(obj.name, '')) CONTAINS keyword
      OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
      OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
    )
  )
WITH
  CASE
    WHEN 'LiteraturePhenotype' IN labels(obj) THEN 'phenotype'
    WHEN 'LiteratureAnatomy' IN labels(obj) THEN 'anatomy'
    WHEN 'LiteratureProcess' IN labels(obj) THEN 'process'
    WHEN 'LiteratureDisease' IN labels(obj) THEN 'disease'
    ELSE 'other'
  END AS object_category,
  type(r) AS relation_type,
  coalesce(obj.name, obj.node_id) AS shared_object,
  coalesce(lg.symbol, lg.name, lg.original_text, target_gene) AS matched_gene,
  coalesce(r.confidence_tier, '') AS confidence,
  coalesce(r.evidence_count, 0) AS fact_evidence_count,
  coalesce(r.pmid_count, 0) AS fact_pmid_count
WITH
  object_category,
  relation_type,
  shared_object,
  collect(DISTINCT matched_gene) AS supporting_genes,
  collect(DISTINCT confidence) AS confidence_tiers,
  sum(fact_evidence_count) AS total_fact_evidence_count,
  sum(fact_pmid_count) AS total_fact_pmid_count
WHERE size(supporting_genes) >= $min_gene_count
RETURN
  object_category,
  relation_type,
  shared_object,
  size(supporting_genes) AS supporting_gene_count,
  supporting_genes,
  [tier IN confidence_tiers WHERE tier <> ''] AS confidence_tiers,
  total_fact_evidence_count,
  total_fact_pmid_count
ORDER BY
  supporting_gene_count DESC,
  total_fact_evidence_count DESC,
  total_fact_pmid_count DESC,
  shared_object ASC
LIMIT $limit
"""


def build_check_genes_direct_literature_evidence_query() -> str:
    return """
UNWIND $genes AS target_gene
CALL {
  WITH target_gene
  MATCH (lg:LiteratureGene)-[r]->(obj)
  WHERE any(label IN labels(obj) WHERE label IN $node_labels)
    AND type(r) IN $relation_types
    AND (
      toLower(coalesce(lg.symbol, '')) = toLower(target_gene)
      OR toLower(coalesce(lg.name, '')) = toLower(target_gene)
      OR toLower(coalesce(lg.original_text, '')) = toLower(target_gene)
    )
    AND (
      $has_keywords = false
      OR any(keyword IN $keywords WHERE
        toLower(coalesce(obj.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH obj, r
  ORDER BY
    coalesce(r.evidence_count, 0) DESC,
    coalesce(r.pmid_count, 0) DESC,
    coalesce(obj.name, obj.node_id) ASC
  WITH collect({
    object_category: CASE
      WHEN 'LiteraturePhenotype' IN labels(obj) THEN 'phenotype'
      WHEN 'LiteratureAnatomy' IN labels(obj) THEN 'anatomy'
      WHEN 'LiteratureProcess' IN labels(obj) THEN 'process'
      WHEN 'LiteratureDisease' IN labels(obj) THEN 'disease'
      ELSE 'other'
    END,
    relation_type: type(r),
    matched_text: coalesce(obj.name, obj.node_id),
    confidence: coalesce(r.confidence_tier, ''),
    fact_id: coalesce(r.fact_id, ''),
    fact_evidence_count: coalesce(r.evidence_count, 0),
    fact_pmid_count: coalesce(r.pmid_count, 0),
    source_pmids: coalesce(r.evidence_pmids, [])[0..3]
  })[0..$per_gene_limit] AS direct_matches
  RETURN direct_matches
}
RETURN
  target_gene AS gene,
  size(direct_matches) > 0 AS has_direct_evidence,
  size(direct_matches) AS direct_match_count,
  direct_matches
ORDER BY
  has_direct_evidence DESC,
  direct_match_count DESC,
  gene ASC
"""


def build_score_genes_by_literature_criteria_query() -> str:
    return """
UNWIND $genes AS target_gene
MATCH (lg:LiteratureGene)
WHERE
  toLower(coalesce(lg.symbol, '')) = toLower(target_gene)
  OR toLower(coalesce(lg.name, '')) = toLower(target_gene)
  OR toLower(coalesce(lg.original_text, '')) = toLower(target_gene)
CALL {
  WITH lg
  WITH lg, $criteria AS criteria
  UNWIND range(0, size(criteria) - 1) AS criterion_index
  WITH lg, criterion_index, criteria[criterion_index] AS criterion
  MATCH (lg)-[r]->(obj)
  WHERE type(r) IN criterion.relation_types
    AND any(label IN labels(obj) WHERE label IN criterion.node_labels)
    AND (
      criterion.has_keywords = false
      OR any(keyword IN criterion.keywords WHERE
        toLower(coalesce(obj.name, '')) CONTAINS keyword
        OR any(text IN coalesce(r.evidence_texts, []) WHERE toLower(text) CONTAINS keyword)
        OR any(title IN coalesce(r.evidence_titles, []) WHERE toLower(title) CONTAINS keyword)
      )
    )
  WITH criterion_index, criterion, obj, r
  ORDER BY
    coalesce(r.evidence_count, 0) DESC,
    coalesce(r.pmid_count, 0) DESC,
    coalesce(obj.name, obj.node_id) ASC
  WITH
    criterion_index,
    criterion,
    max(coalesce(r.evidence_count, 0)) AS best_fact_evidence_count,
    max(coalesce(r.pmid_count, 0)) AS best_fact_pmid_count,
    collect({
      matched_text: coalesce(obj.name, obj.node_id),
      relation_type: type(r),
      confidence: coalesce(r.confidence_tier, ''),
      fact_id: coalesce(r.fact_id, ''),
      fact_evidence_count: coalesce(r.evidence_count, 0),
      fact_pmid_count: coalesce(r.pmid_count, 0),
      source_pmids: coalesce(r.evidence_pmids, [])[0..3]
    })[0..$per_criterion_limit] AS matches
  WHERE size(matches) > 0
  RETURN collect({
    criterion_index: criterion_index,
    label: coalesce(criterion.label, ''),
    object_category: criterion.object_category,
    relation_types: criterion.relation_types,
    keywords: criterion.keywords,
    weight: coalesce(criterion.weight, 1),
    best_fact_evidence_count: best_fact_evidence_count,
    best_fact_pmid_count: best_fact_pmid_count,
    matches: matches
  }) AS matched_criteria
}
WITH
  target_gene,
  lg,
  matched_criteria,
  reduce(weight_score = 0, item IN matched_criteria | weight_score + coalesce(item.weight, 1)) AS weighted_score,
  reduce(evidence_score = 0, item IN matched_criteria | evidence_score + coalesce(item.best_fact_evidence_count, 0)) AS evidence_score,
  reduce(pmid_score = 0, item IN matched_criteria | pmid_score + coalesce(item.best_fact_pmid_count, 0)) AS pmid_score
RETURN
  coalesce(lg.symbol, lg.name, lg.original_text, target_gene) AS gene,
  size($criteria) AS total_criterion_count,
  size(matched_criteria) AS matched_criterion_count,
  weighted_score,
  toFloat(weighted_score) / toFloat($total_weight) AS coverage_ratio,
  evidence_score,
  pmid_score,
  matched_criteria
ORDER BY
  weighted_score DESC,
  coverage_ratio DESC,
  evidence_score DESC,
  pmid_score DESC,
  gene ASC
LIMIT $limit
"""
