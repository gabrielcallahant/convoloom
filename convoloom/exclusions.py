"""Sensitive path / table exclusion. Learned practice: never touch credentials."""
from __future__ import annotations

import re
from pathlib import Path

from .config import OPENCODE_FORBIDDEN_TABLES, SENSITIVE_NAME_PATTERNS

_SENS_RE = re.compile("|".join(re.escape(x) for x in SENSITIVE_NAME_PATTERNS), re.I)


def is_sensitive_path(path: Path | str) -> bool:
    name = Path(path).name.lower()
    full = str(path).lower()
    if _SENS_RE.search(name) or _SENS_RE.search(full):
        # allow *.env.example style? still skip .env*
        return True
    return False


def assert_safe_opencode_table(table: str) -> None:
    if table.lower() in OPENCODE_FORBIDDEN_TABLES:
        raise RuntimeError(f"refusing to query forbidden OpenCode table: {table}")


def filter_safe_paths(paths: list[Path]) -> list[Path]:
    return [p for p in paths if not is_sensitive_path(p)]
