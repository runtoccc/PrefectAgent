from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from core.config import get_settings
from infra.neo4j import close_neo4j_driver, get_neo4j_driver


class Neo4jLiteratureObjectTypeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        await close_neo4j_driver()

    async def _run_query(self, cypher: str, params: dict | None = None) -> list[dict]:
        settings = get_settings()
        driver = await get_neo4j_driver(settings=settings)
        async with driver.session(database=settings.neo4j.database) as session:
            result = await session.run(cypher, params or {})
            return [dict(record) async for record in result]

    async def test_print_literature_object_type_counts(self) -> None:
        cypher = """
        MATCH (o:LiteratureObject)
        WITH coalesce(o.object_type, '(null)') AS object_type, count(*) AS object_count
        RETURN object_type, object_count
        ORDER BY object_count DESC, object_type ASC
        """
        rows = await self._run_query(cypher)

        self.assertTrue(rows, "Neo4j 数据库中未发现 LiteratureObject 节点。")

        print("\nLiteratureObject.object_type 类别统计:")
        for row in rows:
            print(f"- {row['object_type']}: {row['object_count']}")

    async def test_print_literature_object_type_samples(self) -> None:
        cypher = """
        MATCH (o:LiteratureObject)
        WITH coalesce(o.object_type, '(null)') AS object_type, o
        ORDER BY toLower(coalesce(o.name, '')) ASC
        WITH object_type, collect({
          name: o.name,
          object_id: o.object_id,
          source_type: o.source_type
        })[0..5] AS sample_objects
        RETURN object_type, sample_objects
        ORDER BY object_type ASC
        """
        rows = await self._run_query(cypher)

        self.assertTrue(rows, "Neo4j 数据库中未发现 LiteratureObject 样本。")

        print("\nLiteratureObject.object_type 样本:")
        for row in rows:
            print(f"\n=== {row['object_type']} ===")
            sample_objects = row.get("sample_objects") or []
            self.assertTrue(sample_objects, f"{row['object_type']} 未返回样本对象。")
            for index, sample_object in enumerate(sample_objects, start=1):
                print(
                    f"sample_{index}: "
                    f"{json.dumps(sample_object, ensure_ascii=False, sort_keys=True)}"
                )


if __name__ == "__main__":
    unittest.main()
