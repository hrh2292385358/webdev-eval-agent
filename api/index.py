"""Vercel serverless entrypoint.

Vercel's @vercel/python runtime detects the module-level ASGI `app` and serves
it. All routes (frontend + /api/*) are handled by the FastAPI app; vercel.json
rewrites every path here.
"""
import sys
from pathlib import Path

# Make the repo root importable so `backend` resolves as a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.main import app  # noqa: E402

# Exposed for the Vercel Python runtime.
__all__ = ["app"]
