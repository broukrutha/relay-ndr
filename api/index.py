"""Vercel entry point.

Vercel's Python runtime serves the ASGI callable `app` from this file, and
vercel.json rewrites every path here, so one function serves the evaluator
API, the customer chat and the operations desk. The application code lives in
backend/relay; see docs/deploy-vercel.md.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from relay.api.serverless import app  # noqa: E402

__all__ = ["app"]
