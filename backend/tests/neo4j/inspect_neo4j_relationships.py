from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from core.config import get_settings
from infra.neo4j import close_neo4j_driver, get_neo4j_driver


def truncate_value(value, max_length: int = 160):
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


async def run_query(cypher: str) -> list[dict]:
    settings = get_settings()
    driver = await get_neo4j_driver(settings=settings)
    async with driver.session(database=settings.neo4j.database) as session:
        result = await session.run(cypher)
        return [dict(record) async for record in result]


async def inspect_relationship_types() -> None:
    cypher = """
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
    rows = await run_query(cypher)

    print("\nNeo4j 关系类型与属性统计:")
    for row in rows:
        print(f"- {row['relation_type']}: {row['relation_count']}")
        print(f"  properties: {', '.join(row['property_keys']) or '(none)'}")


async def inspect_relationship_schema() -> None:
    cypher = """
    MATCH (a)-[r]->(b)
    WITH
      type(r) AS relation_type,
      labels(a) AS start_labels,
      labels(b) AS end_labels,
      count(*) AS relation_count
    RETURN relation_type, start_labels, end_labels, relation_count
    ORDER BY relation_type ASC, relation_count DESC
    """
    rows = await run_query(cypher)

    print("\nNeo4j 节点连接模式统计:")
    for row in rows:
        print(
            f"- {row['start_labels']} -[{row['relation_type']}]-> "
            f"{row['end_labels']} : {row['relation_count']}"
        )


async def inspect_relationship_samples() -> None:
    cypher = """
    MATCH ()-[r]->()
    WITH DISTINCT type(r) AS relation_type
    CALL (relation_type) {
      MATCH (a)-[rel]->(b)
      WHERE type(rel) = relation_type
      RETURN collect({
        element_id: elementId(rel),
        start_element_id: elementId(a),
        end_element_id: elementId(b),
        start_labels: labels(a),
        end_labels: labels(b),
        properties: properties(rel)
      })[0..3] AS sample_relationships
    }
    RETURN relation_type, sample_relationships
    ORDER BY relation_type ASC
    """
    rows = await run_query(cypher)

    print("\nNeo4j 各关系类型样本:")
    for row in rows:
        print(f"\n=== {row['relation_type']} ===")
        for index, relationship in enumerate(row.get("sample_relationships") or [], start=1):
            print(
                f"sample_{index}: "
                f"{json.dumps(truncate_value(relationship), ensure_ascii=False, sort_keys=True)}"
            )


async def main() -> None:
    try:
        await inspect_relationship_types()
        await inspect_relationship_schema()
        await inspect_relationship_samples()
    finally:
        await close_neo4j_driver()


if __name__ == "__main__":
    asyncio.run(main())
