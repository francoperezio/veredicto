"""Entry point for Vercel: the same app `uvicorn api.main:app` serves."""
import os

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")     # the deployed filesystem is read-only outside /tmp

from api.main import create_app  # noqa: E402

app = create_app()
