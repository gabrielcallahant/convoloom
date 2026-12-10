from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class Message:
    message_id: str
    session_id: str
    seq: int
    role: str  # user | assistant | tool | system | developer | other
    ts: Optional[str]  # ISO or null — never fabricated
    text: str
    text_sha256: str
    char_count: int
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)

    def to_public(self) -> Dict[str, Any]:
        """Evidence-safe view: no full text."""
        return {
            "message_id": self.message_id,
            "session_id": self.session_id,
            "seq": self.seq,
            "role": self.role,
            "ts": self.ts,
            "text_sha256": self.text_sha256,
            "char_count": self.char_count,
            "tool_calls": self.tool_calls,
        }


@dataclass
class Session:
    session_id: str
    tool: str
    source_path: str
    source_sha256: str
    project_root: Optional[str]
    title: Optional[str]
    started_at: Optional[str]
    ended_at: Optional[str]
    message_count: int
    user_turn_count: int
    char_count: int
    parent_session_id: Optional[str]
    content_sha256: str
    simhash: int
    parse_status: str  # ok | partial | unsupported_version | error
    files: List[str] = field(default_factory=list)
    user_text: str = ""  # for TF-IDF only; not written to user reports
    messages: List[Message] = field(default_factory=list)
    size_bytes: int = 0
    parse_error: Optional[str] = None

    def meta_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "tool": self.tool,
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "project_root": self.project_root,
            "title": self.title,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "message_count": self.message_count,
            "user_turn_count": self.user_turn_count,
            "char_count": self.char_count,
            "parent_session_id": self.parent_session_id,
            "content_sha256": self.content_sha256,
            "simhash": self.simhash,
            "parse_status": self.parse_status,
            "files": self.files,
            "size_bytes": self.size_bytes,
            "parse_error": self.parse_error,
        }


@dataclass
class SourceRef:
    tool: str
    path: str
    kind: str  # file | sqlite_session
    size: int
    mtime: Optional[float]
    native_id: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    src: str
    dst: str
    type: str
    weight: float
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DiscoveryResult:
    tool: str
    status: str  # found | not_found | error
    paths: List[str]
    source_count: int = 0
    note: str = ""
