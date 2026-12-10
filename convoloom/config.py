"""Proposed thresholds and paths. All numeric thresholds are UNCONFIRMED."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

# --- UNCONFIRMED proposed thresholds (design §8–§10) ---
SHARED_FILES_JACCARD = 0.30          # unconfirmed
REPEATED_TASK_COSINE = 0.55          # unconfirmed
NEAR_DUP_SIMHASH_HAMMING = 3         # unconfirmed
EMPTY_CHAR_THRESHOLD = 50            # unconfirmed
ABANDONED_MAX_USER_TURNS = 2         # unconfirmed
RECENT_PROTECT_DAYS = 7              # unconfirmed
REUSE_MIN_CLUSTER_SIZE = 2           # unconfirmed
REUSE_SCORE_WEIGHTS = {              # unconfirmed
    "recurrence": 0.30,
    "structure": 0.20,
    "outcome": 0.20,
    "cross_tool": 0.15,
    "stability": 0.15,
}
JUNK_TEST_PATTERNS = (               # unconfirmed wordlist
    r"^test$", r"^测试$", r"^你好$", r"^在吗$", r"^hi$", r"^hello$",
    r"^asdf+$", r"^\.+$", r"^123+$",
)
ERROR_LOOP_MIN_REPEATS = 3           # unconfirmed

SENSITIVE_NAME_PATTERNS = (
    "auth.json", "credential", "account", "secrets", "cookie", ".env",
)

# OpenCode tables that must never be queried
OPENCODE_FORBIDDEN_TABLES = frozenset({
    "credential", "account", "account_state", "control_account",
})

@dataclass
class ToolPathSpec:
    tool: str
    kind: str  # jsonl_dir | sqlite_file | stub
    paths: List[str]
    status: str = "proposed"  # observed | documented | pending


DEFAULT_TOOL_PATHS: List[ToolPathSpec] = [
    ToolPathSpec("codex", "jsonl_dir", ["~/.codex/sessions", "~/.codex/archived_sessions"], "observed"),
    ToolPathSpec("opencode", "sqlite_file", ["~/.local/share/opencode/opencode.db", "~/.local/share/opencode/opencode-stable.db"], "observed"),
    ToolPathSpec("claude_code", "jsonl_dir", ["~/.claude/projects", "~/.claude/transcripts"], "documented"),
    ToolPathSpec("gemini_cli", "json_glob", ["~/.gemini/tmp"], "documented"),
    ToolPathSpec("cursor_ide", "sqlite_dir", ["~/.config/Cursor/User/workspaceStorage"], "documented"),
    ToolPathSpec("grok_build", "jsonl_dir", ["~/.grok/sessions"], "documented"),
]


@dataclass
class RunConfig:
    home: Path = field(default_factory=lambda: Path.home())
    out_dir: Path = field(default_factory=lambda: Path("convoloom-out"))
    workers: int = 2
    llm_enabled: bool = False  # always false in v0
    export_graphml: bool = True
    thresholds_note: str = "UNCONFIRMED proposed thresholds from DESIGN.md"


def expand_path(p: str, home: Path | None = None) -> Path:
    home = home or Path.home()
    if p.startswith("~/"):
        return home / p[2:]
    return Path(p).expanduser()
