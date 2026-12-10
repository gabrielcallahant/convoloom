
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from ..config import RunConfig, expand_path
from ..exclusions import is_sensitive_path
from ..hashutil import content_fingerprint, sha256_file, sha256_text, simhash64
from ..models import DiscoveryResult, Message, Session, SourceRef
from ..titles import choose_title
from .base import Adapter, register

FILE_RE = re.compile(
    r"(?:^|[\s\x60'\"(])((?:/[^\s\x60'\")]+|[A-Za-z]:\\[^\s\x60'\")]+|[\w./-]+\.[A-Za-z0-9]{1,8}))"
)


def _extract_text_from_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict):
                parts.append(c.get("text") or c.get("content") or "")
            elif isinstance(c, str):
                parts.append(c)
        return "\n".join(p for p in parts if p)
    if isinstance(content, dict):
        return content.get("text") or content.get("content") or ""
    return str(content)


def _iso_or_none(ts: Any) -> Optional[str]:
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        try:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
        except Exception:
            return None
    s = str(ts).strip()
    return s or None


@register
class CodexAdapter(Adapter):
    name = "codex"

    def detect(self, cfg: RunConfig) -> DiscoveryResult:
        roots = []
        for p in ["~/.codex/sessions", "~/.codex/archived_sessions"]:
            path = expand_path(p, cfg.home)
            if path.exists():
                roots.append(str(path))
        if not roots:
            return DiscoveryResult(
                tool=self.name, status="not_found", paths=[], note="no Codex session dirs"
            )
        return DiscoveryResult(tool=self.name, status="found", paths=roots)

    def list_sources(self, cfg: RunConfig, discovery: DiscoveryResult) -> List[SourceRef]:
        out: List[SourceRef] = []
        for root in discovery.paths:
            rp = Path(root)
            if not rp.exists():
                continue
            for f in sorted(rp.rglob("*.jsonl")):
                if is_sensitive_path(f):
                    continue
                st = f.stat()
                out.append(
                    SourceRef(
                        tool=self.name,
                        path=str(f),
                        kind="file",
                        size=st.st_size,
                        mtime=st.st_mtime,
                    )
                )
            for f in sorted(rp.rglob("*.jsonl.zst")):
                if is_sensitive_path(f):
                    continue
                st = f.stat()
                out.append(
                    SourceRef(
                        tool=self.name,
                        path=str(f),
                        kind="file_zst_unsupported",
                        size=st.st_size,
                        mtime=st.st_mtime,
                        extra={"unsupported": True},
                    )
                )
        return out

    def fingerprint(self, ref: SourceRef) -> tuple[int, Optional[float], str]:
        p = Path(ref.path)
        if not p.exists():
            return 0, None, ""
        st = p.stat()
        return st.st_size, st.st_mtime, sha256_file(p)

    def parse(self, ref: SourceRef) -> Session:
        path = Path(ref.path)
        if ref.kind == "file_zst_unsupported" or str(path).endswith(".zst"):
            return Session(
                session_id=f"codex:unsupported:{path.name}",
                tool=self.name,
                source_path=str(path),
                source_sha256=sha256_file(path) if path.exists() else "",
                project_root=None,
                title=None,
                started_at=None,
                ended_at=None,
                message_count=0,
                user_turn_count=0,
                char_count=0,
                parent_session_id=None,
                content_sha256="",
                simhash=0,
                parse_status="unsupported_version",
                size_bytes=ref.size,
                parse_error="jsonl.zst not implemented in v0",
            )

        source_sha = sha256_file(path)
        session_native = None
        cwd = None
        parent = None
        messages: List[Message] = []
        files: set[str] = set()
        started = None
        ended = None
        seq = 0
        raw_user_parts: List[str] = []
        all_norm_parts: List[str] = []
        parse_errors = 0

        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    parse_errors += 1
                    continue
                et = obj.get("type")
                payload = obj.get("payload") or {}
                ts = _iso_or_none(obj.get("timestamp") or payload.get("timestamp"))
                if et == "session_meta":
                    session_native = payload.get("session_id") or payload.get("id") or session_native
                    cwd = payload.get("cwd") or cwd
                    if started is None:
                        started = ts or _iso_or_none(payload.get("timestamp"))
                    parent = payload.get("parent_session_id") or payload.get("parent_id") or parent
                elif et == "response_item":
                    ptype = payload.get("type")
                    role = payload.get("role") or "other"
                    if ptype == "message" and role in ("user", "assistant", "developer", "system"):
                        text = _extract_text_from_content(payload.get("content"))
                        seq += 1
                        mid = payload.get("id") or f"{session_native or path.stem}:{seq}"
                        mapped = "system" if role == "developer" else role
                        messages.append(
                            Message(
                                message_id=str(mid),
                                session_id="",
                                seq=seq,
                                role=mapped,
                                ts=ts,
                                text=text,
                                text_sha256=sha256_text(text),
                                char_count=len(text),
                            )
                        )
                        all_norm_parts.append(f"{mapped}:{text}")
                        if mapped == "user":
                            raw_user_parts.append(text)
                            for m in FILE_RE.finditer(text):
                                files.add(m.group(1))
                        if ts:
                            ended = ts
                            if started is None:
                                started = ts
                    elif ptype in ("custom_tool_call", "function_call"):
                        seq += 1
                        name = payload.get("name") or payload.get("call_id") or "tool"
                        args = payload.get("input") or payload.get("arguments") or ""
                        text = f"{name} {args}"[:500]
                        messages.append(
                            Message(
                                message_id=f"tool:{seq}",
                                session_id="",
                                seq=seq,
                                role="tool",
                                ts=ts,
                                text=text,
                                text_sha256=sha256_text(text),
                                char_count=len(text),
                                tool_calls=[{"name": name}],
                            )
                        )
                        for m in FILE_RE.finditer(str(args)):
                            files.add(m.group(1))

        if not session_native:
            session_native = path.stem
        sid = f"codex:{session_native}"
        for m in messages:
            m.session_id = sid
        user_turns = sum(1 for m in messages if m.role == "user")
        char_count = sum(m.char_count for m in messages)
        user_text = "\n".join(raw_user_parts)
        # Skip system-injected user-role blocks (e.g. <environment_context>) and use the
        # first real user task text; fall back to the project folder name, else None.
        title = choose_title(messages, cwd)
        status = "ok" if parse_errors == 0 else ("partial" if messages else "error")
        return Session(
            session_id=sid,
            tool=self.name,
            source_path=str(path),
            source_sha256=source_sha,
            project_root=cwd,
            title=title,
            started_at=started,
            ended_at=ended,
            message_count=len(messages),
            user_turn_count=user_turns,
            char_count=char_count,
            parent_session_id=f"codex:{parent}" if parent else None,
            content_sha256=content_fingerprint(all_norm_parts),
            simhash=simhash64(user_text or "\n".join(all_norm_parts)),
            parse_status=status,
            files=sorted(files)[:200],
            user_text=user_text,
            messages=messages,
            size_bytes=path.stat().st_size,
            parse_error=f"{parse_errors} bad json lines" if parse_errors else None,
        )
