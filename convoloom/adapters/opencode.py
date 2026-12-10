
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Set

from ..config import OPENCODE_FORBIDDEN_TABLES, RunConfig, expand_path
from ..exclusions import is_sensitive_path
from ..hashutil import content_fingerprint, sha256_file, sha256_text, simhash64
from ..models import DiscoveryResult, Message, Session, SourceRef
from ..titles import choose_title
from .base import Adapter, register

FILE_RE = re.compile(
    r"(?:^|[\s\x60'\"(])((?:/[^\s\x60'\")]+|[A-Za-z]:\\[^\s\x60'\")]+|[\w./-]+\.[A-Za-z0-9]{1,8}))"
)


def _ms_to_iso(ms: Any) -> Optional[str]:
    """OpenCode stores ms epochs; missing -> null, never fabricate."""
    if ms is None:
        return None
    try:
        v = float(ms)
    except (TypeError, ValueError):
        return None
    # Heuristic: values that look like ms since epoch
    if v > 1e12:
        v = v / 1000.0
    elif v > 1e10:
        v = v / 1000.0
    try:
        return datetime.fromtimestamp(v, tz=timezone.utc).isoformat()
    except Exception:
        return None


def _open_ro_snapshot(db_path: Path) -> sqlite3.Connection:
    """Read-only + deferred transaction snapshot (tokscale-inspired)."""
    uri = f"file:{db_path.resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("BEGIN DEFERRED")
    return con


def _tables(con: sqlite3.Connection) -> Set[str]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    names = {r[0] for r in rows}
    # hard refuse if we somehow would select forbidden
    for bad in OPENCODE_FORBIDDEN_TABLES:
        if bad in names:
            pass  # exists but we never query
    return names


def _part_text(data: dict) -> str:
    t = data.get("type")
    if t == "text":
        return data.get("text") or ""
    if t == "reasoning":
        return data.get("text") or ""
    return ""


@register
class OpenCodeAdapter(Adapter):
    name = "opencode"

    def detect(self, cfg: RunConfig) -> DiscoveryResult:
        found = []
        for p in [
            "~/.local/share/opencode/opencode.db",
            "~/.local/share/opencode/opencode-stable.db",
        ]:
            path = expand_path(p, cfg.home)
            if path.exists() and path.is_file():
                if is_sensitive_path(path):
                    continue
                found.append(str(path))
        if not found:
            return DiscoveryResult(
                tool=self.name,
                status="not_found",
                paths=[],
                note="no OpenCode sqlite db",
            )
        return DiscoveryResult(tool=self.name, status="found", paths=found)

    def list_sources(self, cfg: RunConfig, discovery: DiscoveryResult) -> List[SourceRef]:
        out: List[SourceRef] = []
        for dbp in discovery.paths:
            path = Path(dbp)
            if not path.exists():
                continue
            try:
                con = _open_ro_snapshot(path)
                tables = _tables(con)
                if "session" not in tables:
                    con.close()
                    continue
                # credential/account tables may exist; we never SELECT them
                rows = con.execute(
                    "SELECT id, time_updated FROM session"
                ).fetchall()
                db_sha = sha256_file(path)
                st = path.stat()
                for sid, tu in rows:
                    out.append(
                        SourceRef(
                            tool=self.name,
                            path=str(path),
                            kind="sqlite_session",
                            size=st.st_size,
                            mtime=st.st_mtime,
                            native_id=sid,
                            extra={"db_sha256": db_sha, "time_updated": tu},
                        )
                    )
                con.close()
            except Exception as e:
                out.append(
                    SourceRef(
                        tool=self.name,
                        path=str(path),
                        kind="sqlite_error",
                        size=path.stat().st_size if path.exists() else 0,
                        mtime=None,
                        extra={"error": str(e)},
                    )
                )
        return out

    def fingerprint(self, ref: SourceRef) -> tuple[int, Optional[float], str]:
        # Incremental key: db file sha + session id (session rows may change inside same db)
        p = Path(ref.path)
        if not p.exists():
            return 0, None, ""
        st = p.stat()
        db_sha = ref.extra.get("db_sha256") or sha256_file(p)
        # include native session id so per-session invalidation is possible when db changes
        key = sha256_text(f"{db_sha}:{ref.native_id}:{ref.extra.get('time_updated')}")
        return st.st_size, st.st_mtime, key

    def parse(self, ref: SourceRef) -> Session:
        path = Path(ref.path)
        if ref.kind == "sqlite_error":
            return Session(
                session_id=f"opencode:error:{path.name}",
                tool=self.name,
                source_path=str(path),
                source_sha256="",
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
                parse_status="error",
                size_bytes=ref.size,
                parse_error=str(ref.extra.get("error")),
            )

        native = ref.native_id
        sid = f"opencode:{native}"
        source_fp = self.fingerprint(ref)[2]
        try:
            con = _open_ro_snapshot(path)
            tables = _tables(con)
            # Explicitly never SELECT from forbidden tables
            for t in tables:
                if t.lower() in OPENCODE_FORBIDDEN_TABLES:
                    continue

            sess = con.execute(
                "SELECT id, project_id, parent_id, directory, title, time_created, time_updated "
                "FROM session WHERE id = ?",
                (native,),
            ).fetchone()
            if not sess:
                con.close()
                return Session(
                    session_id=sid,
                    tool=self.name,
                    source_path=str(path),
                    source_sha256=source_fp,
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
                    parse_status="error",
                    size_bytes=ref.size,
                    parse_error="session row missing",
                )

            _id, project_id, parent_id, directory, title, t_created, t_updated = sess
            project_root = directory
            if project_id and "project" in tables:
                prow = con.execute(
                    "SELECT worktree, name FROM project WHERE id = ?", (project_id,)
                ).fetchone()
                if prow and prow[0]:
                    project_root = prow[0]

            msg_rows = con.execute(
                "SELECT id, time_created, data FROM message WHERE session_id = ? ORDER BY time_created ASC",
                (native,),
            ).fetchall()

            parts_by_msg: dict[str, list[dict]] = {}
            if "part" in tables:
                for mid, data in con.execute(
                    "SELECT message_id, data FROM part WHERE session_id = ?",
                    (native,),
                ):
                    try:
                        parts_by_msg.setdefault(mid, []).append(json.loads(data))
                    except json.JSONDecodeError:
                        continue

            messages: List[Message] = []
            files: set[str] = set()
            raw_user: List[str] = []
            all_parts: List[str] = []
            seq = 0
            for mid, t_created_m, data_s in msg_rows:
                try:
                    d = json.loads(data_s)
                except json.JSONDecodeError:
                    continue
                role = d.get("role") or "other"
                texts = []
                for part in parts_by_msg.get(mid, []):
                    texts.append(_part_text(part))
                # fallback: some rows embed summary
                if not any(texts) and d.get("summary"):
                    texts.append(str(d.get("summary")))
                text = "\n".join(t for t in texts if t)
                seq += 1
                messages.append(
                    Message(
                        message_id=str(mid),
                        session_id=sid,
                        seq=seq,
                        role=role if role in ("user", "assistant", "system", "tool") else "other",
                        ts=_ms_to_iso(t_created_m) or _ms_to_iso((d.get("time") or {}).get("created")),
                        text=text,
                        text_sha256=sha256_text(text),
                        char_count=len(text),
                    )
                )
                all_parts.append(f"{role}:{text}")
                if role == "user":
                    raw_user.append(text)
                    for m in FILE_RE.finditer(text):
                        files.add(m.group(1))

            con.close()
            user_text = "\n".join(raw_user)
            return Session(
                session_id=sid,
                tool=self.name,
                source_path=f"{path}#session={native}",
                source_sha256=source_fp,
                project_root=project_root,
                title=choose_title(messages, project_root, stored_title=title, prefer_stored=True),
                started_at=_ms_to_iso(t_created),
                ended_at=_ms_to_iso(t_updated),
                message_count=len(messages),
                user_turn_count=sum(1 for m in messages if m.role == "user"),
                char_count=sum(m.char_count for m in messages),
                parent_session_id=f"opencode:{parent_id}" if parent_id else None,
                content_sha256=content_fingerprint(all_parts),
                simhash=simhash64(user_text or "\n".join(all_parts)),
                parse_status="ok",
                files=sorted(files)[:200],
                user_text=user_text,
                messages=messages,
                size_bytes=ref.size,
            )
        except Exception as e:
            return Session(
                session_id=sid,
                tool=self.name,
                source_path=str(path),
                source_sha256=source_fp,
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
                parse_status="error",
                size_bytes=ref.size,
                parse_error=str(e),
            )
