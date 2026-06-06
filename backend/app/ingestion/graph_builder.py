"""app/ingestion/graph_builder.py — Knowledge Graph construction (Step 12)"""
from __future__ import annotations
import json, re
from typing import Optional
from loguru import logger
from app.core.config import settings

_driver = None
def get_neo4j_driver():
    global _driver
    if _driver is None:
        from neo4j import GraphDatabase
        _driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    return _driver

EXTRACT_PROMPT = """Extract entities and relationships from this exam text as JSON:
{"entities":[{"name":"...","type":"concept|formula|law|process","description":"..."}],
 "relationships":[{"from":"...","relation":"REQUIRES|PRODUCES|DERIVES_FROM|PART_OF|OPPOSITE_OF","to":"..."}]}
Output ONLY the JSON. 3-10 entities, 3-15 relationships."""

def extract_entities(text: str, exam: str, subject: str, chapter: str) -> dict:
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import SystemMessage, HumanMessage
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0, max_tokens=1000, openai_api_key=settings.openai_api_key)
    raw = llm.invoke([SystemMessage(content=EXTRACT_PROMPT),
                      HumanMessage(content=f"Exam: {exam} | Subject: {subject} | Chapter: {chapter}\n\n{text[:1500]}")]).content
    try:
        clean = re.sub(r"```(?:json)?|```", "", raw).strip()
        return json.loads(clean)
    except Exception:
        return {"entities": [], "relationships": []}

def upsert_graph(entities: list, relationships: list, exam: str, subject: str, chapter: str):
    driver = get_neo4j_driver()
    label_map = {"concept":"Concept","formula":"Formula","law":"Law","process":"Process"}
    with driver.session() as s:
        # Upsert chapter node
        s.run("MERGE (ch:Chapter {name:$ch, exam:$exam}) SET ch.subject=$sub",
              ch=chapter, exam=exam, sub=subject)
        # Upsert entities
        for e in entities:
            lbl = label_map.get(e.get("type","concept"),"Concept")
            s.run(f"MERGE (n:{lbl} {{name:$name, exam:$exam}}) SET n.description=$desc, n.chapter=$ch, n.subject=$sub",
                  name=e["name"], exam=exam, desc=e.get("description",""), ch=chapter, sub=subject)
            s.run("MATCH (n {name:$name, exam:$exam}) MATCH (ch:Chapter {name:$ch, exam:$exam}) MERGE (n)-[:PART_OF]->(ch)",
                  name=e["name"], exam=exam, ch=chapter)
        # Upsert relationships
        valid = {"REQUIRES","PRODUCES","DERIVES_FROM","PART_OF","OPPOSITE_OF","USES"}
        for r in relationships:
            rel = r.get("relation","RELATES_TO").upper()
            if rel not in valid: rel = "RELATES_TO"
            s.run(f"MATCH (a {{name:$fn, exam:$exam}}) MATCH (b {{name:$tn, exam:$exam}}) MERGE (a)-[:{rel}]->(b)",
                  fn=r["from"], tn=r["to"], exam=exam)

def build_full_graph(exam: str = "NEET", subject: Optional[str] = None, limit: int = 500) -> dict:
    from app.models.database import get_sync_db
    from sqlalchemy import text
    with get_sync_db() as db:
        q = "SELECT content, exam, subject, chapter FROM chunks WHERE 1=1"
        p: dict = {}
        if exam:    q += " AND exam=:exam";    p["exam"] = exam
        if subject: q += " AND subject=:sub";  p["sub"]  = subject
        q += f" LIMIT {limit}"
        rows = db.execute(text(q), p).fetchall()
    total_entities = 0
    for i, row in enumerate(rows):
        result = extract_entities(row.content, row.exam, row.subject or "", row.chapter or "General")
        entities      = result.get("entities", [])
        relationships = result.get("relationships", [])
        if entities or relationships:
            upsert_graph(entities, relationships, row.exam, row.subject or "", row.chapter or "General")
            total_entities += len(entities)
        if (i+1) % 50 == 0:
            logger.info(f"Graph build: {i+1}/{len(rows)} chunks | {total_entities} entities")
    logger.info(f"Graph build complete: {total_entities} entities from {len(rows)} chunks")
    return {"entities": total_entities, "chunks_processed": len(rows), "exam": exam}
