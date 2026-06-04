from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from io import TextIOWrapper
from pathlib import Path
from time import perf_counter
from typing import Any

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from infra.neo4j import close_neo4j_driver, get_neo4j_session

OUTPUT_FILE_PATH = current_dir / "inspect_neo4j_schema_output.txt"
_output_handle: TextIOWrapper | None = None


def truncate_value(value: Any, max_length: int = 160) -> Any:
    if isinstance(value, str) and len(value) > max_length:
        return value[: max_length - 3] + "..."
    if isinstance(value, list):
        return [truncate_value(item, max_length=max_length) for item in value[:5]]
    if isinstance(value, dict):
        return {
            key: truncate_value(val, max_length=max_length)
            for key, val in value.items()
        }
    return value


def write_line(message: str = "") -> None:
    print(message, flush=True)
    if _output_handle is not None:
        _output_handle.write(message + "\n")
        _output_handle.flush()


def write_file_only(message: str = "") -> None:
    if _output_handle is not None:
        _output_handle.write(message + "\n")
        _output_handle.flush()


def write_query_result_dump(
    query_name: str,
    *,
    params: dict[str, Any] | None,
    rows: list[dict[str, Any]],
) -> None:
    write_file_only()
    write_file_only(f"=== 原始查询结果: {query_name} ===")
    write_file_only(
        f"params: {json.dumps(params or {}, ensure_ascii=False, sort_keys=True)}"
    )
    write_file_only("rows:")
    write_file_only(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True))


def log_progress(message: str) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    write_line(f"[inspect-neo4j-schema {now}] {message}")


async def run_query(
    query_name: str,
    cypher: str,
    params: dict[str, Any] | None = None,
    timeout_seconds: float = 60.0,
) -> list[dict[str, Any]]:
    started_at = perf_counter()
    log_progress(f"开始查询: {query_name}")

    async with get_neo4j_session() as session:
        async def _fetch_rows() -> list[dict[str, Any]]:
            result = await session.run(cypher, params or {})
            return [dict(record) async for record in result]

        try:
            rows = await asyncio.wait_for(_fetch_rows(), timeout=timeout_seconds)
        except asyncio.TimeoutError as exc:
            elapsed = perf_counter() - started_at
            log_progress(
                f"查询超时: {query_name}，已等待 {elapsed:.2f}s，"
                "请重点检查这条 Cypher。"
            )
            raise TimeoutError(
                f"Neo4j 查询超时: {query_name}，超过 {timeout_seconds:.1f}s"
            ) from exc
        except Exception as exc:
            elapsed = perf_counter() - started_at
            log_progress(f"查询失败: {query_name}，耗时 {elapsed:.2f}s，错误: {exc}")
            raise

    elapsed = perf_counter() - started_at
    log_progress(f"完成查询: {query_name}，耗时 {elapsed:.2f}s，返回 {len(rows)} 行")
    write_query_result_dump(query_name, params=params, rows=rows)
    return rows


async def inspect_node_types(sample_limit: int, timeout_seconds: float) -> None:
    overview_cypher = """
    MATCH (n)
    UNWIND labels(n) AS label
    WITH DISTINCT label
    CALL (label) {
      MATCH (m)
      WHERE label IN labels(m)
      RETURN count(m) AS node_count
    }
    CALL (label) {
      MATCH (m)
      WHERE label IN labels(m)
      UNWIND keys(m) AS property_key
      RETURN collect(DISTINCT property_key) AS property_keys
    }
    RETURN label AS entity_type, node_count, property_keys
    ORDER BY node_count DESC, entity_type ASC
    """
    sample_cypher = """
    MATCH (n)
    UNWIND labels(n) AS label
    WITH DISTINCT label, $sample_limit AS sample_limit
    CALL (label, sample_limit) {
      MATCH (m)
      WHERE label IN labels(m)
      RETURN collect({
        element_id: elementId(m),
        labels: labels(m),
        properties: properties(m)
      })[0..sample_limit] AS sample_nodes
    }
    RETURN label AS entity_type, sample_nodes
    ORDER BY entity_type ASC
    """
    log_progress("进入阶段: 节点类型与属性统计")
    overview_rows = await run_query(
        "node_overview",
        overview_cypher,
        timeout_seconds=timeout_seconds,
    )
    sample_rows = await run_query(
        "node_samples",
        sample_cypher,
        {"sample_limit": sample_limit},
        timeout_seconds=timeout_seconds,
    )
    sample_map = {row["entity_type"]: row.get("sample_nodes") or [] for row in sample_rows}

    write_line()
    write_line("=== 节点类型与属性 ===")
    for row in overview_rows:
        write_line(f"- {row['entity_type']}: {row['node_count']}")
        write_line(f"  properties: {', '.join(row['property_keys']) or '(none)'}")
        samples = sample_map.get(row["entity_type"], [])
        for index, node in enumerate(samples, start=1):
            write_line(
                f"  sample_{index}: "
                f"{json.dumps(truncate_value(node), ensure_ascii=False, sort_keys=True)}"
            )
    log_progress("完成阶段: 节点类型与属性统计")


async def inspect_relationship_types(sample_limit: int, timeout_seconds: float) -> None:
    overview_cypher = """
    MATCH ()-[r]->()
    WITH DISTINCT type(r) AS relation_type
    CALL (relation_type) {
      MATCH ()-[rel]->()
      WHERE type(rel) = relation_type
      WITH collect(rel) AS rels
      CALL (rels) {
        WITH rels
        UNWIND rels AS rel
        UNWIND keys(rel) AS property_key
        RETURN collect(DISTINCT property_key) AS property_keys
      }
      RETURN size(rels) AS relation_count, property_keys
    }
    RETURN relation_type, relation_count, property_keys
    ORDER BY relation_count DESC, relation_type ASC
    """
    schema_cypher = """
    MATCH (a)-[r]->(b)
    WITH
      type(r) AS relation_type,
      labels(a) AS start_labels,
      labels(b) AS end_labels,
      count(*) AS relation_count
    RETURN relation_type, start_labels, end_labels, relation_count
    ORDER BY relation_type ASC, relation_count DESC
    """
    sample_cypher = """
    MATCH ()-[r]->()
    WITH DISTINCT type(r) AS relation_type, $sample_limit AS sample_limit
    CALL (relation_type, sample_limit) {
      MATCH (a)-[rel]->(b)
      WHERE type(rel) = relation_type
      RETURN collect({
        element_id: elementId(rel),
        start_element_id: elementId(a),
        end_element_id: elementId(b),
        start_labels: labels(a),
        end_labels: labels(b),
        properties: properties(rel)
      })[0..sample_limit] AS sample_relationships
    }
    RETURN relation_type, sample_relationships
    ORDER BY relation_type ASC
    """
    log_progress("进入阶段: 关系类型、属性与连接模式统计")
    overview_rows = await run_query(
        "relationship_overview",
        overview_cypher,
        timeout_seconds=timeout_seconds,
    )
    schema_rows = await run_query(
        "relationship_schema",
        schema_cypher,
        timeout_seconds=timeout_seconds,
    )
    sample_rows = await run_query(
        "relationship_samples",
        sample_cypher,
        {"sample_limit": sample_limit},
        timeout_seconds=timeout_seconds,
    )

    schema_map: dict[str, list[dict[str, Any]]] = {}
    for row in schema_rows:
        schema_map.setdefault(row["relation_type"], []).append(row)
    sample_map = {
        row["relation_type"]: row.get("sample_relationships") or []
        for row in sample_rows
    }

    write_line()
    write_line("=== 关系类型、属性与连接模式 ===")
    for row in overview_rows:
        relation_type = row["relation_type"]
        write_line(f"- {relation_type}: {row['relation_count']}")
        write_line(f"  properties: {', '.join(row['property_keys']) or '(none)'}")
        for schema in schema_map.get(relation_type, []):
            write_line(
                f"  pattern: {schema['start_labels']} -[{relation_type}]-> "
                f"{schema['end_labels']} ({schema['relation_count']})"
            )
        for index, relationship in enumerate(sample_map.get(relation_type, []), start=1):
            write_line(
                f"  sample_{index}: "
                f"{json.dumps(truncate_value(relationship), ensure_ascii=False, sort_keys=True)}"
            )
    log_progress("完成阶段: 关系类型、属性与连接模式统计")


async def main() -> None:
    global _output_handle

    parser = argparse.ArgumentParser(
        description="检查 Neo4j 知识图谱中的节点类型、关系类型、属性与连接模式。"
    )
    parser.add_argument(
        "--sample-limit",
        type=int,
        default=3,
        help="每种节点类型/关系类型打印的样本数量上限。",
    )
    parser.add_argument(
        "--query-timeout-seconds",
        type=float,
        default=60.0,
        help="单条 Neo4j 查询的超时时间，单位秒。",
    )
    parser.add_argument(
        "--output-file",
        default=str(OUTPUT_FILE_PATH),
        help="输出结果保存文件路径。",
    )
    args = parser.parse_args()
    output_path = Path(args.output_file).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _output_handle = output_path.open("w", encoding="utf-8")

    try:
        log_progress(f"输出文件: {output_path}")
        log_progress("脚本启动")
        await inspect_node_types(
            sample_limit=args.sample_limit,
            timeout_seconds=args.query_timeout_seconds,
        )
        await inspect_relationship_types(
            sample_limit=args.sample_limit,
            timeout_seconds=args.query_timeout_seconds,
        )
        log_progress("脚本执行完成")
    finally:
        log_progress("关闭 Neo4j driver")
        await close_neo4j_driver()
        if _output_handle is not None:
            _output_handle.close()
            _output_handle = None


if __name__ == "__main__":
    asyncio.run(main())
