"""Minimal stdlib `.env` loader (never overrides existing environment variables)."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv_file(path: Path) -> int:
    """Load `KEY=VALUE` entries from a local `.env` file into `os.environ` if unset.

    Returns the number of variables added. Missing files are safely ignored.
    """
    if not path.is_file():
        return 0
    loaded = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum():
            continue
        if key in os.environ:
            continue
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
            cleaned = cleaned[1:-1]
        os.environ[key] = cleaned
        loaded += 1
    return loaded
