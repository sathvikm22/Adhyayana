"""
backend/app/api/routes/graph.py
────────────────────────────────
Topic mind-map / knowledge graph endpoints backed by Neo4j.

GET /api/mind-map?topic=Ray%20optics&exam=JEE
  → returns nodes + edges for the concept map around the topic.
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from app.rag.graph_rag import get_concept_map

router = APIRouter(prefix="/api", tags=["Graph"])


@router.get("/mind-map")
async def mind_map(topic: str = Query(..., min_length=1), exam: str = Query("JEE")):
  """
  Return a concept map (nodes + edges) for the given topic and exam.

  Response format:
  {
    "nodes": [{ "id": "Ray optics", "type": "entry" | "concept" }],
    "edges": [{ "from": "Ray optics", "to": "Snell's law", "relation": "PRECEDES" }]
  }
  """
  try:
    data = get_concept_map(topic.strip(), exam.strip())
    if not data.get("nodes"):
      raise HTTPException(404, "No concept map found for this topic.")
    return data
  except HTTPException:
    raise
  except Exception as e:
    raise HTTPException(500, str(e))

