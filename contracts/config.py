"""Environment-backed configuration shared by tasks, runtime and agent tools."""

from __future__ import annotations

import os
from pathlib import Path


ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_TEST_TIMEOUT_SECONDS = 60


def load_env(path=ENV_PATH):
    """Minimal ``.env`` reader: KEY=VALUE lines, no expansion, no override."""
    path = Path(path)
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def test_timeout_seconds():
    """Visible-test timeout in seconds, from ``TEST_TIMEOUT_SECONDS``."""
    load_env()
    raw = os.environ.get("TEST_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return DEFAULT_TEST_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("TEST_TIMEOUT_SECONDS must be a positive number") from exc
    if value <= 0:
        raise ValueError("TEST_TIMEOUT_SECONDS must be a positive number")
    return int(value) if value.is_integer() else value
