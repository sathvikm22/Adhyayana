"""Pytest fixtures. Run tests from backend/ so `app` is importable: cd backend && pytest"""
import os
import sys

# Ensure backend is on path when running from project root
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)
