# ExamAI — Setup steps

## 1. Use the correct database

The app uses the **`examai`** database (see `DATABASE_URL` in `backend/.env`).  
**Do not run schema commands in the `postgres` database** — the tables are created in `examai`.

```bash
# Connect to the examai database (not postgres)
psql -U examai -d examai
```

---

## 2. Create tables (first-time setup)

Tables are created automatically when the **backend** starts. No manual SQL is needed for a fresh install.

1. **Start the backend once** so it can create all tables in `examai`. Run **from the project root** using the script, or **from inside `backend/`** (so the `app` package is found):

   ```bash
   # From project root (recommended)
   ./run_backend.sh

   # Or from backend directory — use the venv so tutor/LLM works (Groq/Gemini packages):
   cd backend
   pip install -r requirements.txt   # if not done
   ./run_uvicorn.sh
   # Or: .venv/bin/uvicorn app.main:app --reload --port 8000
   ```

2. On startup, the app runs `create_all_tables()` and creates in **`examai`**:
   - `students` (login, profile)
   - `documents` (your PDF uploads, linked to `student_id`)
   - `chunks` (text chunks from PDFs)
   - `chat_messages` (your tutor chat history)
   - `quiz_attempts`, `mastery_scores`, `spaced_repetition`, `study_plans`, `questions`, etc.

3. Stop the server (Ctrl+C) and start again whenever you need. Tables persist in `examai`.

---

## 3. If tables already existed (before auth was added)

If you see errors like **"column student_id does not exist"** or **"column password_hash does not exist"**, run the migration **against the `examai` database** (not `postgres`). Run from your **project root** (the folder that contains `backend`):

```bash
cd /path/to/Adhyayana
psql -U examai -d examai -f backend/scripts/migrate_add_student_id.sql
```

Or connect and run manually:

```bash
psql -U examai -d examai
```

```sql
ALTER TABLE documents ADD COLUMN IF NOT EXISTS student_id UUID REFERENCES students(id);
ALTER TABLE students ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);
```

Then exit (`\q`). The backend also works **without** this migration (legacy mode: upload/list still work; documents are not filtered by user until you run the migration).

---

## 4. User-related data (what is stored per user)

Everything below is scoped by the **logged-in user** (`student_id`). The app only shows and writes data for that user.

| Table / area | What is stored |
|--------------|----------------|
| **students** | Account: email, name, password_hash, exam, ability_theta. One row per user. |
| **documents** | PDF uploads: filename, exam, subject, status, chunk_count, `student_id` (owner). Only the owner sees their docs. |
| **chunks** | Text chunks from each document (for RAG). Tied to a document, so effectively per user. |
| **chat_messages** | Tutor chat: each message has `student_id`, `session_id`, `role` (user/assistant), `content`, `exam`. Only that user’s history is returned. |
| **quiz_attempts** | Quiz answers and scores per `student_id`, exam, question. |
| **mastery_scores** | Per-concept mastery per `student_id` and exam. |
| **spaced_repetition** | SM-2 cards per `student_id` and exam. |
| **study_plans** | Generated plan per `student_id` and exam. |

---

## 5. Quick checklist

1. [ ] PostgreSQL is running (`brew services start postgresql@15` or equivalent).
2. [ ] User and database exist: `psql postgres` → `CREATE USER examai ...` and `CREATE DATABASE examai OWNER examai` (if not already done).
3. [ ] `backend/.env` has `DATABASE_URL=postgresql+asyncpg://examai:examai_pass@localhost:5432/examai` (and same user/password you created).
4. [ ] Start backend once: from project root run `./run_backend.sh` (or `cd backend && uvicorn app.main:app --reload --port 8000`) so tables are created in **examai**.
5. [ ] If you had an old DB: connect to **examai** and run the `ALTER TABLE` commands from step 3.
6. [ ] Frontend: `cd frontend && npm install && npm run dev`. Open app, sign up, then use the app; all data is per user.

---

## 6. Verify tables in examai

```bash
psql -U examai -d examai -c "\dt"
```

You should see `students`, `documents`, `chunks`, `chat_messages`, `quiz_attempts`, etc. If not, start the backend once (step 2) and check again.
