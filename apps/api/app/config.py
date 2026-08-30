from __future__ import annotations

import os


def database_url() -> str:
    """Return the configured database URL, with a local-safe development default."""
    return os.getenv("DATABASE_URL", "sqlite:///./blossom.db")
