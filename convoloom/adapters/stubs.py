
"""Stub detectors for tools not present or not yet parsed in v0."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..config import RunConfig, expand_path
from ..models import DiscoveryResult, Session, SourceRef
from .base import Adapter, register


def _stub(name: str, paths: list[str], note: str):
    class _Stub(Adapter):
        def __init__(self):
            self.name = name

        def detect(self, cfg: RunConfig) -> DiscoveryResult:
            found = []
            for p in paths:
                path = expand_path(p, cfg.home)
                if path.exists():
                    found.append(str(path))
            if not found:
                return DiscoveryResult(
                    tool=name, status="not_found", paths=[], note=note
                )
            return DiscoveryResult(
                tool=name,
                status="found",
                paths=found,
                note="directory exists; parser not implemented in v0",
                source_count=0,
            )

        def list_sources(self, cfg: RunConfig, discovery: DiscoveryResult) -> List[SourceRef]:
            return []

        def fingerprint(self, ref: SourceRef) -> tuple[int, Optional[float], str]:
            return 0, None, ""

        def parse(self, ref: SourceRef) -> Session:
            raise NotImplementedError(f"{name} parser not in v0")

    _Stub.__name__ = f"{name.title().replace('_','')}Stub"
    return _Stub


for cls in (
    _stub("claude_code", ["~/.claude/projects", "~/.claude/transcripts"], "Claude Code paths (documented)"),
    _stub("gemini_cli", ["~/.gemini/tmp"], "Gemini CLI paths (documented)"),
    _stub("cursor_ide", ["~/.config/Cursor/User/workspaceStorage"], "Cursor IDE paths (documented)"),
    _stub("grok_build", ["~/.grok/sessions"], "Grok Build paths (documented)"),
):
    register(cls)
