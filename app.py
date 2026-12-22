"""Vercel FastAPI entry point. Relay initializes its database on first use."""

import sys
from pathlib import Path

from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from relay.api.serverless import app as relay_app  # noqa: E402

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.mount("/", relay_app)
