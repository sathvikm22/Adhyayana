"""app/rag/graph_rag.py — RAG #6: Graph RAG via Neo4j"""
from __future__ import annotations
import json
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import (
    RetrievedChunk, RAGResult, _format_context, get_llm, get_hyde_llm, expand_to_parent,
)
from app.rag.adaptive_retrieval import hybrid_retrieve
from app.rag.crag import rerank_with_cross_encoder
from app.ingestion.indexer import get_qdrant_client

_driver = None
def get_neo4j_driver():
    global _driver
    if _driver is None:
        from neo4j import GraphDatabase
        _driver = GraphDatabase.driver(
            settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    return _driver

def find_entry_concepts(query: str, exam: str, top_k: int = 4) -> list[str]:
    """Extract key concepts from query using LLM (HyDE/small LLM)."""
    try:
        llm  = get_hyde_llm()
        prompt = ChatPromptTemplate.from_messages([
            ("system", "Extract 2-4 key technical concepts from this query as JSON list. Output ONLY the JSON list."),
            ("human", "Query: {query}"),
        ])
        raw = (prompt | llm | StrOutputParser()).invoke({"query": query})
        return json.loads(raw.strip())[:top_k]
    except Exception:
        return [query[:50]]

def traverse_graph(concept_names: list[str], exam: str, hops: int = 2) -> list[dict]:
    """Multi-hop graph traversal from entry concepts."""
    try:
        driver = get_neo4j_driver()
        all_nodes, seen = [], set()
        with driver.session() as session:
            for name in concept_names:
                result = session.run(f"""
                    MATCH path = (start {{exam: $exam}})-[r*1..{hops}]-(related)
                    WHERE start.name CONTAINS $name
                    RETURN related.name AS name, related.description AS desc,
                           related.chapter AS chapter,
                           [rel IN relationships(path) | type(rel)] AS rels
                    LIMIT 20
                """, exam=exam, name=name)
                for row in result:
                    n = row["name"]
                    if n and n not in seen:
                        seen.add(n)
                        all_nodes.append({"name": n, "description": row["desc"] or "",
                                          "chapter": row["chapter"] or "",
                                          "relationship": " → ".join(row["rels"] or [])})
        return all_nodes
    except Exception as e:
        logger.warning(f"Neo4j traversal failed: {e}")
        return []

def get_concept_map(concept_name: str, exam: str) -> dict:
    """
    Return nodes + edges for visualization.

    Note: We intentionally do NOT filter on an `exam` property because many
    graphs (including the current demo graph) only use `name` + labels.
    """
    try:
        driver = get_neo4j_driver()
        with driver.session() as session:
            result = session.run(
                """
                MATCH (start)
                WHERE toLower(start.name) CONTAINS toLower($name)
                MATCH path = (start)-[r*1..2]-(related)
                RETURN start.name AS from,
                       type(r[0])   AS relation,
                       related.name AS to,
                       labels(related)[0] AS node_type
                LIMIT 50
                """,
                name=concept_name,
            )
            nodes, edges = {concept_name: {"id": concept_name, "type": "entry"}}, []
            for row in result:
                to = row["to"]
                if to and to not in nodes:
                    nodes[to] = {"id": to, "type": row["node_type"] or "concept"}
                if row["relation"] and to:
                    edges.append({"from": concept_name, "to": to, "relation": row["relation"]})
        return {"nodes": list(nodes.values()), "edges": edges}
    except Exception as e:
        logger.warning(f"Concept map failed: {e}")
        return {"nodes": [], "edges": []}

GRAPH_RAG_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are ExamAI, an expert {exam} tutor.
Context is retrieved from connected knowledge graph nodes — multiple related topics.
Explain the CONNECTIONS between concepts. Cite sources.
Context:\n{context}"""),
    ("human", "Question: {question}"),
])

def graph_rag(question: str, exam: str = "NEET",
              subject: Optional[str] = None, hops: int = 2, top_k: int = 8) -> RAGResult:
    client = get_qdrant_client()
    # Stage 1: Standard vector retrieval
    vector_chunks = hybrid_retrieve(
        question, exam=exam, subject=subject,
        top_k_per_collection=top_k, rerank_top_n=min(top_k, 6), client=client,
    )
    # Stage 2: Graph traversal
    concepts = find_entry_concepts(question, exam)
    graph_nodes = traverse_graph(concepts, exam, hops=hops)
    # Stage 3: Fetch chunks for graph-discovered concepts
    extra_chunks: list[RetrievedChunk] = []
    for node in graph_nodes[:6]:
        node_q = f"{node['name']}: {node['description']}"
        nc = hybrid_retrieve(
            node_q, exam=exam, subject=subject,
            top_k_per_collection=2, rerank_top_n=2, client=client,
        )
        extra_chunks.extend(nc)
    # Stage 4: Merge, deduplicate, rerank
    all_chunks = vector_chunks + extra_chunks
    seen, unique = set(), []
    for c in all_chunks:
        if c.chunk_id not in seen:
            seen.add(c.chunk_id); unique.append(c)
    reranked = rerank_with_cross_encoder(question, unique, top_k=6)
    if not reranked:
        return RAGResult(question=question, answer="No relevant content found.",
                         sources=[], rag_strategy="graph_rag")
    context = _format_context(reranked[:6])
    llm = get_llm()
    chain = ({"context": lambda _: context, "question": lambda _: question, "exam": lambda _: exam}
             | GRAPH_RAG_PROMPT | llm | StrOutputParser())
    answer = chain.invoke(question)
    return RAGResult(question=question, answer=answer, sources=reranked[:6],
                     rag_strategy="graph_rag",
                     extra={"entry_concepts": concepts, "graph_nodes": len(graph_nodes)})
