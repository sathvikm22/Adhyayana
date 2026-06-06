#!/usr/bin/env bash
# Run backend with the venv Python (has langchain-groq, langchain-google-genai). Use this if you get "No module named 'langchain_groq'".
set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
if [ -x ".venv/bin/uvicorn" ]; then
  exec .venv/bin/uvicorn app.main:app --reload --port 8000
else
  echo "Run from backend: python -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exec uvicorn app.main:app --reload --port 8000
fi
