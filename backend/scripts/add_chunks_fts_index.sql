-- Full-text search index on chunks.content for BM25-first retrieval.
-- Run from backend directory (you are already in backend when you see "backend %"):
--   psql "postgresql://examai:examai_pass@localhost:5432/examai" -f scripts/add_chunks_fts_index.sql
-- Or if DATABASE_URL is set:  psql "$DATABASE_URL" -f scripts/add_chunks_fts_index.sql

CREATE INDEX IF NOT EXISTS idx_chunks_content_fts
ON chunks USING GIN(to_tsvector('english', content));

-- Optional: composite for exam/subject + FTS
-- CREATE INDEX IF NOT EXISTS idx_chunks_exam_subject_fts
-- ON chunks USING GIN(to_tsvector('english', content)) WHERE exam IS NOT NULL;
