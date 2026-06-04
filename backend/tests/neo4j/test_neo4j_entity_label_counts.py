from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from core.config import get_settings
from infra.neo4j import close_neo4j_driver, get_neo4j_driver


class Neo4jEntityLabelCountTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _truncate_value(value, max_length: int = 160):
        if isinstance(value, str) and len(value) > max_length:
            return value[: max_length - 3] + "..."
        if isinstance(value, list):
            return [
                Neo4jEntityLabelCountTests._truncate_value(item, max_length=max_length)
                for item in value[:5]
            ]
        if isinstance(value, dict):
            return {
                key: Neo4jEntityLabelCountTests._truncate_value(val, max_length=max_length)
                for key, val in value.items()
            }
        return value

    async def asyncTearDown(self) -> None:
        await close_neo4j_driver()

    async def _run_query(self, cypher: str) -> list[dict]:
        settings = get_settings()
        driver = await get_neo4j_driver(settings=settings)
        async with driver.session(database=settings.neo4j.database) as session:
            result = await session.run(cypher)
            return [dict(record) async for record in result]

    async def test_print_node_counts_and_properties_grouped_by_entity_label(self) -> None:
        cypher = """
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
        rows = await self._run_query(cypher)

        self.assertTrue(rows, "Neo4j 数据库中未发现任何带标签的节点。")

        for row in rows:
            self.assertGreater(row["node_count"], 0)
            self.assertIsInstance(row["property_keys"], list)

        print("\nNeo4j 实体类型与属性统计:")
        for row in rows:
            print(f"- {row['entity_type']}: {row['node_count']}")
            print(f"  properties: {', '.join(row['property_keys']) or '(none)'}")

    async def test_print_sample_nodes_grouped_by_entity_label(self) -> None:
        cypher = """
        MATCH (n)
        UNWIND labels(n) AS label
        WITH DISTINCT label
        CALL (label) {
          MATCH (m)
          WHERE label IN labels(m)
          RETURN collect({
            element_id: elementId(m),
            labels: labels(m),
            properties: properties(m)
          })[0..3] AS sample_nodes
        }
        RETURN label AS entity_type, sample_nodes
        ORDER BY entity_type ASC
        """
        rows = await self._run_query(cypher)

        self.assertTrue(rows, "Neo4j 数据库中未发现任何带标签的节点。")

        print("\nNeo4j 各实体类型样本节点:")
        for row in rows:
            print(f"\n=== {row['entity_type']} ===")
            sample_nodes = row.get("sample_nodes") or []
            self.assertTrue(sample_nodes, f"{row['entity_type']} 未返回样本节点。")
            for index, node in enumerate(sample_nodes, start=1):
                truncated_node = self._truncate_value(node)
                print(
                    f"sample_{index}: "
                    f"{json.dumps(truncated_node, ensure_ascii=False, sort_keys=True)}"
                )

    async def test_print_relationship_types_and_properties(self) -> None:
        cypher = """
        MATCH ()-[r]->()
        WITH DISTINCT type(r) AS relation_type
        CALL (relation_type) {
          MATCH (a)-[rel]->(b)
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
        rows = await self._run_query(cypher)

        self.assertTrue(rows, "Neo4j 数据库中未发现任何关系。")

        print("\nNeo4j 关系类型与属性统计:")
        for row in rows:
            self.assertGreater(row["relation_count"], 0)
            print(f"- {row['relation_type']}: {row['relation_count']}")
            print(f"  properties: {', '.join(row['property_keys']) or '(none)'}")

    async def test_print_relationship_schema_and_samples(self) -> None:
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
        schema_rows = await self._run_query(schema_cypher)
        sample_rows = await self._run_query(sample_cypher)

        self.assertTrue(schema_rows, "Neo4j 数据库中未发现关系模式。")
        self.assertTrue(sample_rows, "Neo4j 数据库中未发现关系样本。")

        print("\nNeo4j 关系模式统计:")
        for row in schema_rows:
            print(
                f"- {row['relation_type']}: "
                f"{row['start_labels']} -> {row['end_labels']} "
                f"({row['relation_count']})"
            )

        print("\nNeo4j 各关系类型样本:")
        for row in sample_rows:
            print(f"\n=== {row['relation_type']} ===")
            sample_relationships = row.get("sample_relationships") or []
            self.assertTrue(
                sample_relationships,
                f"{row['relation_type']} 未返回样本关系。",
            )
            for index, relationship in enumerate(sample_relationships, start=1):
                truncated_relationship = self._truncate_value(relationship)
                print(
                    f"sample_{index}: "
                    f"{json.dumps(truncated_relationship, ensure_ascii=False, sort_keys=True)}"
                )


if __name__ == "__main__":
    unittest.main()
