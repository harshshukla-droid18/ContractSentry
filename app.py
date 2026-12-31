"""Vercel Python entrypoint. Local launcher imports backend.app.main directly."""
from backend.app.main import app

__all__ = ["app"]
