
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from .config import RunConfig
from .discovery import collect_manifest, discoveries_public
from .graph import build_edges, export_graph_json, export_graphml
from .hashutil import sha256_file
from .index_db import IndexDB
from .junk import classify_junk, write_junk_report
from .models import Message, Session
from .titles import choose_title, title_contains_injection
from .reuse import generate_reuse_candidates
from .workers import merge_shards, run_workers


def _sessions_from_merged(merged: List[dict], index: IndexDB) -> List[Session]:
    """Combine freshly parsed shard sessions with unchanged sessions already in index."""
    fresh_ids = set()
    sessions: List[Session] = []
    for item in merged:
        meta = item["meta"]
        fresh_ids.add(meta["session_id"])
        msgs = [
            Message(
                message_id=m["message_id"],
                session_id=meta["session_id"],
                seq=m["seq"],
                role=m["role"],
                ts=m.get("ts"),
                text=m.get("text") or "",
                text_sha256=m["text_sha256"],
                char_count=m["char_count"],
                tool_calls=m.get("tool_calls") or [],
            )
            for m in item.get("messages") or []
        ]
        s = Session(
            session_id=meta["session_id"],
            tool=meta["tool"],
            source_path=meta["source_path"],
            source_sha256=meta["source_sha256"],
            project_root=meta.get("project_root"),
            title=meta.get("title"),
            started_at=meta.get("started_at"),
            ended_at=meta.get("ended_at"),
            message_count=meta.get("message_count") or len(msgs),
            user_turn_count=meta.get("user_turn_count") or 0,
            char_count=meta.get("char_count") or 0,
            parent_session_id=meta.get("parent_session_id"),
            content_sha256=meta.get("content_sha256") or "",
            simhash=int(meta.get("simhash") or 0),
            parse_status=meta.get("parse_status") or "ok",
            files=meta.get("files") or [],
            user_text=item.get("user_text") or "",
            messages=msgs,
            size_bytes=meta.get("size_bytes") or 0,
            parse_error=meta.get("parse_error"),
        )
        sessions.append(s)
        index.upsert_session(s)
        index.upsert_source(
            source_key=meta.get("source_key") or s.source_path,
            tool=s.tool,
            path=s.source_path,
            size=s.size_bytes,
            mtime=None,
            sha256=meta.get("fingerprint_sha256") or s.source_sha256,
            native_id=None,
            last_parsed_at=datetime.now(timezone.utc).isoformat(),
        )
    # load previous sessions not in fresh set
    for s in index.load_sessions():
        if s.session_id not in fresh_ids:
            sessions.append(s)
    index.commit()
    # dedupe by session_id preferring fresh
    by = {}
    for s in sessions:
        by[s.session_id] = s
    result = list(by.values())
    # Titles are derived from messages, so sessions reloaded from an older index
    # (incremental skip) get the same title rule as freshly parsed ones.
    for s in result:
        if s.messages or title_contains_injection(s.title):
            s.title = choose_title(
                s.messages,
                s.project_root,
                stored_title=s.title,
                prefer_stored=(s.tool != "codex"),
            )
    return result


def source_checksums(paths: List[str]) -> Dict[str, str]:
    out = {}
    for p in paths:
        # strip sqlite fragment
        real = p.split("#", 1)[0]
        path = Path(real)
        if path.is_file():
            out[str(path)] = sha256_file(path)
    return out


def run_scan(cfg: RunConfig) -> dict:
    assert cfg.llm_enabled is False, "v0 forbids LLM"
    out = Path(cfg.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shard_dir = out / "shards"
    index = IndexDB(out / "index.sqlite")

    discoveries, refs, adapters = collect_manifest(cfg)
    (out / "discovery.json").write_text(
        json.dumps(discoveries_public(discoveries), ensure_ascii=False, indent=2)
    )
    (out / "manifest.json").write_text(
        json.dumps(
            [
                {
                    "tool": r.tool,
                    "path": r.path,
                    "kind": r.kind,
                    "size": r.size,
                    "mtime": r.mtime,
                    "native_id": r.native_id,
                }
                for r in refs
            ],
            ensure_ascii=False,
            indent=2,
        )
    )

    # pre checksums of underlying files for dry-run integrity
    unique_files = sorted({r.path for r in refs})
    before = source_checksums(unique_files)

    known_sha: Dict[str, str] = {}
    for row in index.con.execute("SELECT source_key, sha256 FROM source_files"):
        known_sha[row[0]] = row[1]

    worker_stats = run_workers(
        refs, adapters, shard_dir, known_sha, max_workers=cfg.workers
    )
    merged, parse_errors = merge_shards(shard_dir)
    sessions = _sessions_from_merged(merged, index)

    edges = build_edges(sessions)
    export_graph_json(sessions, edges, out / "graph.json")
    if cfg.export_graphml:
        export_graphml(sessions, edges, out / "graph.graphml")

    reuse = generate_reuse_candidates(sessions, edges, out)
    evidence_ids = set()
    for c in reuse:
        evidence_ids.update(c.get("cluster_sessions") or [])

    junk = classify_junk(sessions, edges, evidence_ids)
    write_junk_report(junk, out)

    after = source_checksums(unique_files)
    unchanged = before == after

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "timezone_note": "box clock America/Halifax (UTC-4); ISO timestamps above are UTC",
        "project_name": "ConvoLoom（对话织机）— name UNCONFIRMED",
        "conversation_neural_net_meaning": "conversation relationship graph — UNCONFIRMED",
        "llm_calls": 0,
        "discovery": discoveries_public(discoveries),
        "source_ref_count": len(refs),
        "session_count": len(sessions),
        "edge_count": len(edges),
        "edges_by_type": {},
        "reuse_candidate_count": len(reuse),
        "junk_candidate_count": len(junk),
        "junk_unprotected_count": sum(1 for j in junk if not j["protected"]),
        "parse_error_count": len(parse_errors),
        "parse_errors": parse_errors[:50],
        "worker_stats": worker_stats,
        "source_files_unchanged_sha256": unchanged,
        "thresholds_unconfirmed": True,
        "outputs": {
            "graph_json": str(out / "graph.json"),
            "graph_graphml": str(out / "graph.graphml"),
            "reuse": str(out / "reuse_candidates.json"),
            "junk": str(out / "junk_dry_run.json"),
            "index": str(out / "index.sqlite"),
        },
    }
    from collections import Counter
    summary["edges_by_type"] = dict(Counter(e.type for e in edges))
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    # public report without conversation bodies
    report_lines = [
        "# ConvoLoom v0 scan report",
        "",
        f"- sessions: {summary['session_count']}",
        f"- edges: {summary['edge_count']} ({summary['edges_by_type']})",
        f"- reuse candidates: {summary['reuse_candidate_count']}",
        f"- junk candidates: {summary['junk_candidate_count']} (unprotected {summary['junk_unprotected_count']})",
        f"- parse errors: {summary['parse_error_count']}",
        f"- LLM calls: 0",
        f"- source sha256 unchanged: {unchanged}",
        "",
        "## Discovery",
    ]
    for d in summary["discovery"]:
        report_lines.append(
            f"- {d['tool']}: {d['status']} paths={len(d.get('paths') or [])} sources={d.get('source_count', 0)} {d.get('note') or ''}"
        )
    (out / "REPORT.md").write_text("\n".join(report_lines) + "\n")
    for s in sessions:
        index.upsert_session(s)
    index.commit()
    index.close()
    return summary
