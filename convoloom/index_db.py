
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional

from .models import Message, Session


SCHEMA = """
CREATE TABLE IF NOT EXISTS source_files (
  source_key TEXT PRIMARY KEY,
  tool TEXT NOT NULL,
  path TEXT NOT NULL,
  size INTEGER,
  mtime REAL,
  sha256 TEXT NOT NULL,
  native_id TEXT,
  last_parsed_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY,
  tool TEXT NOT NULL,
  source_key TEXT,
  source_path TEXT,
  source_sha256 TEXT,
  project_root TEXT,
  title TEXT,
  started_at TEXT,
  ended_at TEXT,
  message_count INTEGER,
  user_turn_count INTEGER,
  char_count INTEGER,
  parent_session_id TEXT,
  content_sha256 TEXT,
  simhash TEXT,
  parse_status TEXT,
  files_json TEXT,
  size_bytes INTEGER,
  parse_error TEXT,
  user_text TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  message_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  seq INTEGER,
  role TEXT,
  ts TEXT,
  text_sha256 TEXT,
  char_count INTEGER,
  text TEXT,
  tool_calls_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);
"""


class IndexDB:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path))
        self.con.executescript(SCHEMA)
        self.con.commit()

    def close(self) -> None:
        self.con.close()

    def get_source_sha(self, source_key: str) -> Optional[str]:
        row = self.con.execute(
            "SELECT sha256 FROM source_files WHERE source_key = ?", (source_key,)
        ).fetchone()
        return row[0] if row else None

    def upsert_source(
        self,
        source_key: str,
        tool: str,
        path: str,
        size: int,
        mtime: Optional[float],
        sha256: str,
        native_id: Optional[str],
        last_parsed_at: Optional[str],
    ) -> None:
        self.con.execute(
            """
            INSERT INTO source_files(source_key, tool, path, size, mtime, sha256, native_id, last_parsed_at)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(source_key) DO UPDATE SET
              size=excluded.size, mtime=excluded.mtime, sha256=excluded.sha256,
              last_parsed_at=excluded.last_parsed_at
            """,
            (source_key, tool, path, size, mtime, sha256, native_id, last_parsed_at),
        )

    def upsert_session(self, s: Session) -> None:
        self.con.execute("DELETE FROM messages WHERE session_id = ?", (s.session_id,))
        self.con.execute(
            """
            INSERT INTO sessions(
              session_id, tool, source_key, source_path, source_sha256, project_root, title,
              started_at, ended_at, message_count, user_turn_count, char_count,
              parent_session_id, content_sha256, simhash, parse_status, files_json,
              size_bytes, parse_error, user_text
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET
              tool=excluded.tool, source_path=excluded.source_path, source_sha256=excluded.source_sha256,
              project_root=excluded.project_root, title=excluded.title, started_at=excluded.started_at,
              ended_at=excluded.ended_at, message_count=excluded.message_count,
              user_turn_count=excluded.user_turn_count, char_count=excluded.char_count,
              parent_session_id=excluded.parent_session_id, content_sha256=excluded.content_sha256,
              simhash=excluded.simhash, parse_status=excluded.parse_status, files_json=excluded.files_json,
              size_bytes=excluded.size_bytes, parse_error=excluded.parse_error, user_text=excluded.user_text
            """,
            (
                s.session_id, s.tool, s.source_path, s.source_path, s.source_sha256,
                s.project_root, s.title, s.started_at, s.ended_at, s.message_count,
                s.user_turn_count, s.char_count, s.parent_session_id, s.content_sha256,
                str(int(s.simhash)), s.parse_status, json.dumps(s.files), s.size_bytes, s.parse_error,
                s.user_text,
            ),
        )
        for m in s.messages:
            self.con.execute(
                """
                INSERT OR REPLACE INTO messages(
                  message_id, session_id, seq, role, ts, text_sha256, char_count, text, tool_calls_json
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    f"{s.session_id}:{m.seq}:{m.message_id}",
                    s.session_id, m.seq, m.role, m.ts, m.text_sha256, m.char_count,
                    m.text, json.dumps(m.tool_calls),
                ),
            )

    def commit(self) -> None:
        self.con.commit()

    def load_sessions(self) -> List[Session]:
        rows = self.con.execute("SELECT * FROM sessions").fetchall()
        cols = [d[0] for d in self.con.execute("SELECT * FROM sessions LIMIT 0").description]
        # safer:
        cur = self.con.execute(
            """SELECT session_id, tool, source_path, source_sha256, project_root, title,
                      started_at, ended_at, message_count, user_turn_count, char_count,
                      parent_session_id, content_sha256, simhash, parse_status, files_json,
                      size_bytes, parse_error, user_text FROM sessions"""
        )
        sessions: List[Session] = []
        for row in cur.fetchall():
            (
                session_id, tool, source_path, source_sha256, project_root, title,
                started_at, ended_at, message_count, user_turn_count, char_count,
                parent_session_id, content_sha256, simhash, parse_status, files_json,
                size_bytes, parse_error, user_text,
            ) = row
            msgs = []
            for m in self.con.execute(
                "SELECT message_id, session_id, seq, role, ts, text_sha256, char_count, text, tool_calls_json "
                "FROM messages WHERE session_id = ? ORDER BY seq",
                (session_id,),
            ):
                msgs.append(
                    Message(
                        message_id=m[0],
                        session_id=m[1],
                        seq=m[2],
                        role=m[3],
                        ts=m[4],
                        text=m[7] or "",
                        text_sha256=m[5],
                        char_count=m[6],
                        tool_calls=json.loads(m[8] or "[]"),
                    )
                )
            sessions.append(
                Session(
                    session_id=session_id,
                    tool=tool,
                    source_path=source_path,
                    source_sha256=source_sha256,
                    project_root=project_root,
                    title=title,
                    started_at=started_at,
                    ended_at=ended_at,
                    message_count=message_count or 0,
                    user_turn_count=user_turn_count or 0,
                    char_count=char_count or 0,
                    parent_session_id=parent_session_id,
                    content_sha256=content_sha256 or "",
                    simhash=int(simhash or 0),  # stored as text
                    parse_status=parse_status or "ok",
                    files=json.loads(files_json or "[]"),
                    user_text=user_text or "",
                    messages=msgs,
                    size_bytes=size_bytes or 0,
                    parse_error=parse_error,
                )
            )
        return sessions
