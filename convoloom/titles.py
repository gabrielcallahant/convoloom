"""Session title selection that skips system-injected context blocks.

Codex records its `<environment_context> ... </environment_context>` block as a
user-role message before the real user task.  Using "the first user message" as
the title therefore produced titles like `<environment_context> <cwd>...`.
This module removes known injected blocks (and messages that are nothing but
XML tags) and picks the first real user task text instead.  Deterministic, no LLM.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional, Tuple

TITLE_MAX_CHARS = 80

# Known system-injected blocks that tools write as user-role messages.
INJECTED_BLOCK_TAGS = (
    "environment_context",
    "user_instructions",
    "permissions instructions",
    "permissions_instructions",
    "turn_context",
    "system_reminder",
    "system-reminder",
)

_TAG_ALT = "|".join(re.escape(t) for t in INJECTED_BLOCK_TAGS)
_PAIRED_BLOCK_RE = re.compile(
    r"<\s*(" + _TAG_ALT + r")\s*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL
)
_UNCLOSED_BLOCK_RE = re.compile(
    r"<\s*(" + _TAG_ALT + r")\s*>.*\Z", re.IGNORECASE | re.DOTALL
)
_XML_TAG_RE = re.compile(r"<\s*/?\s*[A-Za-z_][\w:.-]*(?:\s[^<>]*)?/?>")
_INJECTED_ANY_RE = re.compile(r"<\s*/?\s*(?:" + _TAG_ALT + r")\s*>", re.IGNORECASE)


def strip_injected_blocks(text: str) -> str:
    """Remove known injected blocks; return the remaining text (may be empty)."""
    if not text:
        return ""
    out = _PAIRED_BLOCK_RE.sub(" ", text)
    if _UNCLOSED_BLOCK_RE.search(out):
        out = _UNCLOSED_BLOCK_RE.sub(" ", out)
    return out


def is_pure_markup(text: str) -> bool:
    """True if text has XML tags and no readable text outside tags."""
    if not _XML_TAG_RE.search(text):
        return False
    return not _XML_TAG_RE.sub(" ", text).strip()


def user_task_text(text: str) -> Optional[str]:
    """Real user task text of one user message, or None if it is only system injection."""
    if not text:
        return None
    cleaned = strip_injected_blocks(text)
    if is_pure_markup(cleaned):
        return None
    cleaned = " ".join(cleaned.split())
    return cleaned or None


def first_user_task_message(messages: Iterable) -> Tuple[Optional[object], Optional[str]]:
    """First user-role message that contains real user task text (skipping injected blocks)."""
    for m in messages:
        if getattr(m, "role", None) != "user":
            continue
        t = user_task_text(getattr(m, "text", "") or "")
        if t:
            return m, t
    return None, None


def project_name(project_root: Optional[str]) -> Optional[str]:
    if not project_root:
        return None
    name = Path(str(project_root).rstrip("/\\")).name.strip()
    if not name or name in (".", "/", "\\"):
        return None
    return name


def title_contains_injection(title: Optional[str]) -> bool:
    if not title:
        return False
    return bool(_INJECTED_ANY_RE.search(title))


def choose_title(
    messages: Iterable,
    project_root: Optional[str],
    stored_title: Optional[str] = None,
    prefer_stored: bool = False,
) -> Optional[str]:
    """Pick a session title.

    Order: stored title from the tool itself (if prefer_stored and it is not an
    injected block) -> first real user task text -> project folder name -> None.
    """
    if prefer_stored and stored_title:
        cleaned = user_task_text(stored_title)
        if cleaned:
            return cleaned[:TITLE_MAX_CHARS]
    _, task = first_user_task_message(messages)
    if task:
        return task[:TITLE_MAX_CHARS]
    return project_name(project_root)
