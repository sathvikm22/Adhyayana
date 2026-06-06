# ExamAI — Testing guide

Use this doc to test each part of the website. When something fails, note the **page**, **step**, and **error** (browser console, network tab, or screenshot) and share it so we can fix it.

---

## Before you start

1. **Backend** running: from project root run `./run_backend.sh`, or `cd backend && uvicorn app.main:app --reload --port 8000`
2. **Frontend** running: `cd frontend && npm run dev` (e.g. http://localhost:8080)
3. **Database**: PostgreSQL with `examai` DB. If you see “column student_id does not exist”, run the migration (see [SETUP.md](SETUP.md) step 3) or the backend will still work in legacy mode.
4. **Logged in**: Sign up or log in so the app shows your dashboard.

---

## 1. Login & Signup

| Step | Action | Expected |
|------|--------|----------|
| 1.1 | Open `/login` | Login form with Email, Password, “Sign in”, link to Sign up |
| 1.2 | Enter wrong email/password → Sign in | Error message (e.g. “Invalid email or password”) |
| 1.3 | Click “Sign up” | Navigate to `/signup` |
| 1.4 | Fill name, email, password → Sign up | Success: redirect to dashboard (or login), no “Internal Server Error” or JSON parse error |
| 1.5 | Log out (sidebar) then log in with same email/password | Dashboard loads |

**If it fails:** Note the exact error in the UI, and in DevTools → Console and Network (status + response for `/api/auth/signup` or `/api/auth/login`).

---

## 2. Dashboard (My Documents) — Upload & list

This is the **first page** after login. It has exam cards, upload area, and document library.

| Step | Action | Expected |
|------|--------|----------|
| 2.1 | Open dashboard (/) | “My Documents” title, exam pills (NEET, JEE, UPSC), “Upload New Document” section, “Document Library” |
| 2.2 | Select **JEE** from exam pills | Exam filter switches to JEE (used for upload and list) |
| 2.3 | Optionally set Subject (e.g. `physics`), Doc type (Textbook/PYQ), Year, Chapter | Values are used when you upload |
| 2.4 | **Upload**: Click the dashed “Drag PDF here or click to browse” area and choose a PDF (e.g. NCERT Class 11 Physics, or a JEE Mains paper) | File is sent; “Uploading...” appears then the new document appears in the list below |
| 2.5 | Check Document Library | New row: filename, exam, subject, status (e.g. “pending” then “processing”/“done”), chunk count |
| 2.6 | Upload another PDF (e.g. NCERT Class 12 Physics or another JEE paper) | Second document appears in the list |
| 2.7 | Switch exam pill to NEET then back to JEE | List filters by selected exam; your JEE docs still show when JEE is selected |
| 2.8 | Click delete (trash) on one document | Document disappears from list (and is removed on the server) |

**Suggested test files**

- NCERT Physics Class 11 Part 1/2, Class 12 Part 1/2 (textbooks)
- JEE Mains papers (PDFs with Math, Chemistry, Physics)

**If upload or list fails:**  
Open DevTools → Network. Find the request to `POST /api/upload` or `GET /api/documents?exam=...`. Note status code and response body. Backend terminal may show a Python traceback — copy that too.

---

## 3. Tutor (chat)

| Step | Action | Expected |
|------|--------|----------|
| 3.1 | Go to **Tutor** (sidebar) | Chat UI with input, exam/subject context |
| 3.2 | Select exam (e.g. JEE) and optionally subject | Context is set for the next query |
| 3.3 | Type a question (e.g. “What is JEE Mains?” or a concept from your uploaded PDF) and send | Reply appears (or a clear error like “AI service limit reached” if API quota is exceeded) |
| 3.4 | Ask a follow-up | Conversation continues |

**If it fails:** Note whether you see “AI service limit” or “500”. If 500, check backend logs and Network → `POST /api/chat` response.

---

## 4. Quiz

| Step | Action | Expected |
|------|--------|----------|
| 4.1 | Go to **Quiz** (sidebar) | Quiz interface (exam/subject selection, start quiz, or question view) |
| 4.2 | Select exam (e.g. JEE) and subject if required | Options applied |
| 4.3 | Start a quiz (if the page has “Start” or “Generate”) | Questions appear; you can answer and submit |
| 4.4 | Submit / finish | Score or result summary |

**If it fails:** Note the step and any error in UI or console; check Network for the relevant API (e.g. quiz start or submit).

---

## 5. Study Plan

| Step | Action | Expected |
|------|--------|----------|
| 5.1 | Go to **Plan** (sidebar) | Study plan view for the selected exam |
| 5.2 | Select exam (e.g. JEE) | Plan loads (or “No plan” / generate button) |
| 5.3 | If there is “Generate plan”, click it | Plan is generated and shown |

**If it fails:** Note the message and Network for `/api/study-plan/...` or similar.

---

## 6. Analytics

| Step | Action | Expected |
|------|--------|----------|
| 6.1 | Go to **Analytics** (sidebar) | Analytics dashboard (accuracy, mastery, review queue, etc.) |
| 6.2 | Select exam (e.g. JEE) | Charts/numbers load without “500” or “__round__” error |
| 6.3 | If you have quiz attempts, check numbers | Values look consistent |

**If it fails:** Backend may log “Analytics error: …”. Note that message and the API path (e.g. `GET /api/analytics/...`).

---

## 7. Agents

| Step | Action | Expected |
|------|--------|----------|
| 7.1 | Go to **Agents** (sidebar) | Page showing agent/graph status or cards |
| 7.2 | Load graph or status | No crash; optional graph viz or status text |

**If it fails:** Note console error and any API call that returns non-200.

---

## 8. Logout & 404

| Step | Action | Expected |
|------|--------|----------|
| 8.1 | Click **Logout** in sidebar | Redirect to login; token cleared |
| 8.2 | Open a random path (e.g. `/foo`) | 404 page with link back to app or login |

---

## Quick checklist (copy and tick)

- [ ] Login / Signup work; no JSON parse error on signup
- [ ] Dashboard loads; exam pills switch (e.g. JEE)
- [ ] Upload PDF (e.g. NCERT or JEE paper) succeeds and appears in Document Library
- [ ] Document list filters by exam; delete removes a document
- [ ] Tutor: send a question and get a reply (or clear quota message)
- [ ] Quiz: start and submit without crash
- [ ] Plan: loads or generates
- [ ] Analytics: loads without 500 / __round__ error
- [ ] Agents: loads
- [ ] Logout works; 404 shows

When you report an error, please include:

1. **Page** (e.g. Dashboard, Tutor)
2. **Step** (e.g. “2.4 Upload”)
3. **What you see** (message, blank, spinner forever)
4. **Browser console** (F12 → Console): copy the red error line(s)
5. **Network** (F12 → Network): for the failing request, status code and response body (or “Internal Server Error”)
6. **Backend terminal**: copy the last 20–30 lines of the traceback if present

This will make it possible to fix issues quickly.
