#!/usr/bin/env bash
# Install backend deps (wheel-only; no build-from-source). Should work with plain pip.
# Optional: pip install --no-build-isolation FlagEmbedding>=1.3.5  (dense+sparse)
# Optional: pip install --no-build-isolation pykt  (DKT; else BKT fallback)
set -e
cd "$(dirname "$0")/.."
pip install -r requirements.txt
