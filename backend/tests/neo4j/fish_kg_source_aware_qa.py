#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Source-aware Fish-KG QA demo

功能：
1. 同时查询网络资源层和文献证据层；
2. 明确区分 source_type = network / literature；
3. 文献结果返回 evidence 原句、PMID、title、confidence；
4. 避免让 LLM 随意生成危险 Cypher；
5. 支持几个典型演示问题：
   - tp53 在斑马鱼中有哪些网络注释和文献证据？
   - tp53 和 melanoma 有什么文献证据？
   - 找出所有蛋白编码基因，列出其中有 GO 注释但没有通路注释的基因。
"""

import re
import json
import sys
import time
import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase
from langchain_openai import ChatOpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import get_settings


DEFAULT_CONFIDENCE_TIERS = [
    "high_replicated",
    "high_single",
    "medium",
    "medium_weak_relation_replicated",
]


def debug_log(message: str) -> None:
    print(f"[fish-kg-debug] {message}", file=sys.stderr, flush=True)


def safe_json_loads(text: str) -> Dict[str, Any]:
    """
    Try to parse JSON from LLM output.
    """
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass

    m = re.search(r"\{.*\}", text, flags=re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass

    return {}


class FishKGQA:
    def __init__(
        self,
        neo4j_uri: str,
        neo4j_user: str,
        neo4j_password: str,
        neo4j_database: Optional[str] = None,
        deepseek_api_key: Optional[str] = None,
        deepseek_base_url: str = "https://api.deepseek.com",
        deepseek_model: str = "deepseek-v4-flash",
    ):
        self.neo4j_database = neo4j_database
        debug_log(
            f"Initializing Neo4j driver: uri={neo4j_uri}, user={neo4j_user}, database={neo4j_database or 'default'}"
        )

        self.driver = GraphDatabase.driver(
            neo4j_uri,
            auth=(neo4j_user, neo4j_password),
        )
        self.driver.verify_connectivity()
        debug_log("Neo4j connectivity verified")

        if not deepseek_api_key:
            raise RuntimeError(
                "MODEL__API_KEY is missing. Please set environment variable MODEL__API_KEY."
            )

        debug_log(
            f"Initializing LLM client: model={deepseek_model}, base_url={deepseek_base_url}"
        )
        self.llm = ChatOpenAI(
            model=deepseek_model,
            api_key=deepseek_api_key,
            base_url=deepseek_base_url,
            temperature=0,
        )
        debug_log("LLM client initialized")

    def close(self):
        debug_log("Closing Neo4j driver")
        self.driver.close()

    def run_cypher(self, cypher: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        params = params or {}
        started_at = time.perf_counter()
        query_head = " ".join(line.strip() for line in cypher.strip().splitlines()[:3])
        debug_log(
            f"Running Cypher on database={self.neo4j_database or 'default'} params={params} query={query_head[:180]}"
        )
        if self.neo4j_database:
            session = self.driver.session(database=self.neo4j_database)
        else:
            session = self.driver.session()

        with session:
            result = session.run(cypher, params)
            rows = [dict(record) for record in result]
            elapsed = time.perf_counter() - started_at
            debug_log(f"Cypher finished: rows={len(rows)}, elapsed={elapsed:.3f}s")
            return rows

    # ----------------------------
    # 1. Question parsing
    # ----------------------------
    def parse_question(self, question: str) -> Dict[str, Any]:
        """
        让 LLM 只做轻量意图识别，不直接生成 Cypher。
        """
        debug_log(f"Parsing question: {question}")
        prompt = f"""
你是一个斑马鱼知识图谱问答系统的意图解析器。
请从用户问题中提取结构化意图，输出严格 JSON，不要输出解释。

图谱包含两类来源：
1. network：网络整合资源，例如 GO、Pathway、Protein、Transcript、Interaction。
2. literature：文献抽取证据，包含 evidence 原句、PMID、title、confidence。

支持的 intent:
- gene_profile: 查询某个基因的网络注释和文献证据
- literature_evidence: 重点查询某个基因的文献证据
- network_annotation: 重点查询某个基因的网络资源注释
- protein_coding_go_no_pathway: 找蛋白编码基因中有 GO 注释但没有通路注释的基因
- unknown: 无法判断

字段：
- intent
- gene_symbol: 如果有明确基因名则填，例如 tp53、sox10、kdrl；没有则 null
- object_keyword: 如果问题中指定了表型/对象关键词，例如 melanoma、apoptosis，则填；否则 null
- need_network: true/false
- need_literature: true/false
- include_low_confidence: true/false

用户问题：
{question}

只输出 JSON：
"""

        try:
            msg = self.llm.invoke(prompt)
            plan = safe_json_loads(msg.content)
            debug_log(f"LLM parse_question raw output: {msg.content[:300]}")
        except Exception as exc:
            debug_log(f"LLM parse_question failed, fallback to rules: {exc}")
            plan = {}

        if not plan:
            plan = self.rule_based_parse(question)
            debug_log(f"Rule-based plan used: {plan}")

        plan.setdefault("intent", "unknown")
        plan.setdefault("gene_symbol", None)
        plan.setdefault("object_keyword", None)
        plan.setdefault("need_network", True)
        plan.setdefault("need_literature", True)
        plan.setdefault("include_low_confidence", False)
        debug_log(f"Parsed plan: {plan}")
        return plan

    def rule_based_parse(self, question: str) -> Dict[str, Any]:
        q = question.strip()

        if "蛋白编码" in q and "GO" in q and ("没有通路" in q or "无通路" in q):
            return {
                "intent": "protein_coding_go_no_pathway",
                "gene_symbol": None,
                "object_keyword": None,
                "need_network": True,
                "need_literature": False,
                "include_low_confidence": False,
            }

        # 简单提取类似 tp53 / sox10 / kdrl / pax2a 的基因符号
        candidates = re.findall(r"\b[a-zA-Z][a-zA-Z0-9_.-]{1,20}\b", q)
        stop = {
            "go", "pmid", "title", "gene", "protein", "pathway",
            "network", "literature", "evidence", "fish", "zebrafish",
        }
        gene = None
        for c in candidates:
            if c.lower() not in stop:
                gene = c
                break

        return {
            "intent": "gene_profile" if gene else "unknown",
            "gene_symbol": gene,
            "object_keyword": None,
            "need_network": True,
            "need_literature": True,
            "include_low_confidence": False,
        }

    # ----------------------------
    # 2. Network layer queries
    # ----------------------------
    def query_network_annotations(self, gene_symbol: str, limit: int = 80) -> List[Dict[str, Any]]:
        cypher = """
        MATCH (g:Gene)
        WHERE toLower(g.gene_symbol) = toLower($gene_symbol)
           OR toLower(g.symbol) = toLower($gene_symbol)
        MATCH (g)-[r]->(x)
        WHERE coalesce(r.source_type, 'network') = 'network'
        RETURN DISTINCT
          g.gene_symbol AS gene,
          g.gene_id AS ensembl_gene_id,
          g.biotype AS biotype,
          type(r) AS relation,
          labels(x) AS target_labels,
          coalesce(
            x.name,
            x.gene_symbol,
            x.symbol,
            x.pathway_name,
            x.go_name,
            x.uniprot_accession,
            x.transcript_id,
            x.protein_id
          ) AS target_name,
          properties(x) AS target_properties,
          r.source_type AS source_type,
          coalesce(r.source_resource, 'network') AS source_resource
        LIMIT $limit
        """
        rows = self.run_cypher(cypher, {"gene_symbol": gene_symbol, "limit": limit})

        # 尽量补全 target_name，避免 Transcript / Protein 名称为空
        for r in rows:
            if not r.get("target_name"):
                props = r.get("target_properties") or {}
                for key in [
                    "transcript_id",
                    "protein_id",
                    "uniprot_accession",
                    "go_id",
                    "pathway_id",
                    "id",
                    "name",
                    "symbol",
                ]:
                    if props.get(key):
                        r["target_name"] = props[key]
                        break
        return rows

    def query_protein_coding_go_no_pathway(self, limit: int = 100) -> List[Dict[str, Any]]:
        cypher = """
        MATCH (g:Gene)
        WHERE g.biotype = 'protein_coding'
          AND EXISTS {
            MATCH (g)-[:HAS_FUNCTION]->(:GO_Term)
          }
          AND NOT EXISTS {
            MATCH (g)-[:PARTICIPATES_IN]->(:Pathway)
          }
        OPTIONAL MATCH (g)-[:HAS_FUNCTION]->(go:GO_Term)
        WITH g,
             collect(DISTINCT coalesce(go.name, go.go_name, go.go_id, go.id))[0..5] AS go_terms
        RETURN DISTINCT
          g.gene_symbol AS gene_symbol,
          g.gene_id AS ensembl_gene_id,
          g.biotype AS biotype,
          go_terms AS example_go_terms
        ORDER BY gene_symbol
        LIMIT $limit
        """
        return self.run_cypher(cypher, {"limit": limit})

    # ----------------------------
    # 3. Literature layer queries
    # ----------------------------
    def query_literature_evidence(
        self,
        gene_symbol: str,
        object_keyword: Optional[str] = None,
        include_low_confidence: bool = False,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        tiers = DEFAULT_CONFIDENCE_TIERS
        cypher = """
        MATCH (g:Gene)<-[:MATCHED_TO]-(lg:LiteratureGene)
              -[:HAS_LITERATURE_FACT]->(f:LiteratureFact)
              -[:ASSERTS]->(o:LiteratureObject)
        WHERE toLower(g.gene_symbol) = toLower($gene_symbol)
          AND (
            $include_low_confidence = true
            OR f.confidence_tier IN $tiers
          )
          AND (
            $object_keyword IS NULL
            OR $object_keyword = ''
            OR toLower(o.name) CONTAINS toLower($object_keyword)
            OR toLower(f.relation) CONTAINS toLower($object_keyword)
          )
        OPTIONAL MATCH (f)-[:SUPPORTED_BY]->(e:LiteratureEvidence)
        WITH g, lg, f, o,
             [x IN collect(DISTINCT {
                evidence: e.evidence,
                pmid: e.source_pmid,
                title: e.source_title,
                doi: e.source_doi
             })
             WHERE x.evidence IS NOT NULL AND x.evidence <> ''][0..3] AS evidence_examples
        RETURN
          g.gene_symbol AS gene,
          g.gene_id AS ensembl_gene_id,
          lg.zfin_id AS zfin_id,
          f.relation AS relation,
          o.name AS object,
          o.object_type AS object_type,
          f.confidence_tier AS confidence,
          f.evidence_count AS evidence_count,
          f.source_pmid_count AS source_pmid_count,
          evidence_examples AS evidence_examples
        ORDER BY
          f.evidence_count DESC,
          f.confidence_tier ASC
        LIMIT $limit
        """
        return self.run_cypher(
            cypher,
            {
                "gene_symbol": gene_symbol,
                "object_keyword": object_keyword or "",
                "include_low_confidence": include_low_confidence,
                "tiers": tiers,
                "limit": limit,
            },
        )

    def query_literature_by_literature_gene_only(
        self,
        gene_symbol: str,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        如果某些 LiteratureGene 没有 MATCHED_TO Gene，可用这个兜底查。
        """
        cypher = """
        MATCH (lg:LiteratureGene)
              -[:HAS_LITERATURE_FACT]->(f:LiteratureFact)
              -[:ASSERTS]->(o:LiteratureObject)
        WHERE toLower(lg.symbol) = toLower($gene_symbol)
        OPTIONAL MATCH (f)-[:SUPPORTED_BY]->(e:LiteratureEvidence)
        WITH lg, f, o,
             [x IN collect(DISTINCT {
                evidence: e.evidence,
                pmid: e.source_pmid,
                title: e.source_title,
                doi: e.source_doi
             })
             WHERE x.evidence IS NOT NULL AND x.evidence <> ''][0..3] AS evidence_examples
        RETURN
          lg.symbol AS gene,
          lg.zfin_id AS zfin_id,
          f.relation AS relation,
          o.name AS object,
          o.object_type AS object_type,
          f.confidence_tier AS confidence,
          f.evidence_count AS evidence_count,
          evidence_examples AS evidence_examples
        ORDER BY f.evidence_count DESC
        LIMIT $limit
        """
        return self.run_cypher(cypher, {"gene_symbol": gene_symbol, "limit": limit})

    # ----------------------------
    # 4. Summarization
    # ----------------------------
    def summarize_answer(
        self,
        question: str,
        plan: Dict[str, Any],
        network_rows: List[Dict[str, Any]],
        literature_rows: List[Dict[str, Any]],
        special_rows: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        debug_log(
            "Summarizing answer with "
            f"network_rows={len(network_rows)}, literature_rows={len(literature_rows)}, "
            f"special_rows={len(special_rows) if special_rows else 0}"
        )
        data = {
            "question": question,
            "parsed_intent": plan,
            "network_results": network_rows[:80],
            "literature_results": literature_rows[:50],
            "special_results": special_rows[:100] if special_rows else None,
        }

        prompt = f"""
你是一个斑马鱼知识图谱问答助手。请基于给定 JSON 数据回答用户问题。

要求：
1. 用中文回答。
2. 必须区分【网络资源】和【文献证据】。
3. 网络资源来自 source_type=network，可说明 GO、Pathway、Transcript、Protein、Interaction 等。
4. 文献证据来自 source_type=literature。每条文献证据尽量输出：
   - 关系 relation
   - 对象 object
   - 置信度 confidence
   - evidence_count
   - 证据原句
   - PMID
   - title
5. 不要编造 JSON 中没有的信息。
6. 对 REGULATES 和 ASSOCIATED_WITH 这类弱关系，要写成“文献候选关系”或“关联/调控候选”。
7. 如果 evidence 中显示是复合遗传背景或模型背景，要谨慎表述，不要说成单基因绝对因果。
8. 回答要适合问答系统演示，结构清晰。

JSON 数据如下：
{json.dumps(data, ensure_ascii=False, indent=2)[:30000]}
"""
        debug_log("Invoking LLM for final answer")
        msg = self.llm.invoke(prompt)
        debug_log(f"Final answer generated, length={len(msg.content)}")
        return msg.content

    # ----------------------------
    # 5. Main QA function
    # ----------------------------
    def answer(self, question: str) -> str:
        debug_log("Starting answer flow")
        plan = self.parse_question(question)
        intent = plan.get("intent")
        gene_symbol = plan.get("gene_symbol")
        object_keyword = plan.get("object_keyword")
        include_low = bool(plan.get("include_low_confidence", False))
        debug_log(
            f"Answer plan resolved: intent={intent}, gene_symbol={gene_symbol}, "
            f"object_keyword={object_keyword}, include_low={include_low}"
        )

        # Special query: protein-coding genes with GO but no pathway
        if intent == "protein_coding_go_no_pathway":
            rows = self.query_protein_coding_go_no_pathway(limit=100)
            debug_log(f"Special query returned rows={len(rows)}")
            return self.summarize_answer(
                question=question,
                plan=plan,
                network_rows=[],
                literature_rows=[],
                special_rows=rows,
            )

        if not gene_symbol:
            return (
                "我没有从问题中识别到明确的基因符号。"
                "请提供类似 tp53、sox10、kdrl、runx1 这样的基因名。"
            )

        network_rows: List[Dict[str, Any]] = []
        literature_rows: List[Dict[str, Any]] = []

        if plan.get("need_network", True):
            network_rows = self.query_network_annotations(gene_symbol, limit=80)
            debug_log(f"Network query returned rows={len(network_rows)}")

        if plan.get("need_literature", True):
            literature_rows = self.query_literature_evidence(
                gene_symbol=gene_symbol,
                object_keyword=object_keyword,
                include_low_confidence=include_low,
                limit=50,
            )
            debug_log(f"Literature query returned rows={len(literature_rows)}")

            # 如果没有匹配到已有 Gene，尝试从 LiteratureGene 直接查
            if not literature_rows:
                debug_log("Literature query empty, trying LiteratureGene fallback")
                literature_rows = self.query_literature_by_literature_gene_only(
                    gene_symbol=gene_symbol,
                    limit=30,
                )
                debug_log(f"Literature fallback returned rows={len(literature_rows)}")

        return self.summarize_answer(
            question=question,
            plan=plan,
            network_rows=network_rows,
            literature_rows=literature_rows,
            special_rows=None,
        )


def main():
    settings = get_settings()
    debug_log(
        f"Loaded settings: neo4j_uri={settings.neo4j.uri}, neo4j_user={settings.neo4j.username}, "
        f"neo4j_database={settings.neo4j.database}, model={settings.model.model}, base_url={settings.model.base_url}"
    )
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--question",
        "-q",
        default=None,
        help="Question to ask. If omitted, run demo questions and enter interactive mode.",
    )
    parser.add_argument("--neo4j-uri", default=settings.neo4j.uri)
    parser.add_argument("--neo4j-user", default=settings.neo4j.username)
    parser.add_argument("--neo4j-password", default=settings.neo4j.password)
    parser.add_argument("--neo4j-database", default=settings.neo4j.database)
    parser.add_argument("--deepseek-api-key", default=settings.model.api_key)
    parser.add_argument("--deepseek-model", default=settings.model.model)
    parser.add_argument("--deepseek-base-url", default=settings.model.base_url)
    args = parser.parse_args()
    debug_log(
        f"CLI args resolved: neo4j_uri={args.neo4j_uri}, neo4j_user={args.neo4j_user}, "
        f"neo4j_database={args.neo4j_database}, model={args.deepseek_model}"
    )

    qa = FishKGQA(
        neo4j_uri=args.neo4j_uri,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
        neo4j_database=args.neo4j_database,
        deepseek_api_key=args.deepseek_api_key,
        deepseek_base_url=args.deepseek_base_url,
        deepseek_model=args.deepseek_model,
    )

    try:
        if args.question:
            debug_log("Running in single-question mode")
            print(qa.answer(args.question))
            return

        demo_questions = [
            # "tp53 在斑马鱼中有哪些网络注释和文献证据？",
            # "tp53 和 melanoma 有什么文献证据？",
            # "sox10 表达在哪里？请给出文献证据。",
            # "找出所有蛋白编码基因，列出其中有 GO 注释但没有通路注释的基因。",
        ]

        for q in demo_questions:
            print("\n" + "=" * 120)
            print("问题：", q)
            print("=" * 120)
            print(qa.answer(q))

        print("\n进入交互模式。输入 exit 退出。")
        while True:
            q = input("\n请输入问题> ").strip()
            if q.lower() in {"exit", "quit", "q"}:
                break
            if not q:
                continue
            print("\n" + qa.answer(q))

    finally:
        qa.close()


if __name__ == "__main__":
    main()
