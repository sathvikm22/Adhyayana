-- Run this in the examai database if you see "column student_id does not exist" or "column password_hash does not exist".
-- Usage (run from project root, the folder that contains backend/):
--   psql -U examai -d examai -f backend/scripts/migrate_add_student_id.sql

-- Documents: link uploads to the user who uploaded them
ALTER TABLE documents ADD COLUMN IF NOT EXISTS student_id UUID REFERENCES students(id);

-- Students: allow password-based login
ALTER TABLE students ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);
