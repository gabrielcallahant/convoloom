
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Tuple

from .adapters.base import Adapter
from .models import Session, SourceRef


def shard_by_tool(refs: List[SourceRef]) -> Dict[str, List[SourceRef]]:
    shards: Dict[str, List[SourceRef]] = {}
    for r in refs:
        shards.setdefault(r.tool, []).append(r)
    return shards


def _parse_one(adapter: Adapter, ref: SourceRef) -> Session:
    return adapter.parse(ref)


def process_shard(
    worker_id: str,
    refs: List[SourceRef],
    adapters: Dict[str, Adapter],
    shard_dir: Path,
    known_sha: Dict[str, str],
) -> dict:
    """Each source file/session assigned to exactly one worker. No LLM calls."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    sessions_meta = []
    parse_errors = []
    skipped_unchanged = 0
    parsed = 0
    # Full session payloads for merge (features need user_text); written to shard file
    full = []

    for ref in refs:
        adapter = adapters[ref.tool]
        size, mtime, sha = adapter.fingerprint(ref)
        source_key = f"{ref.tool}:{ref.path}:{ref.native_id or ''}"
        if known_sha.get(source_key) == sha and sha:
            skipped_unchanged += 1
            # still need session from index later; mark skip
            sessions_meta.append({"source_key": source_key, "skipped": True, "sha256": sha})
            continue
        try:
            session = _parse_one(adapter, ref)
            parsed += 1
            meta = session.meta_dict()
            meta["source_key"] = source_key
            meta["fingerprint_sha256"] = sha
            sessions_meta.append(meta)
            full.append(
                {
                    "meta": meta,
                    "user_text": session.user_text,
                    "messages": [
                        {
                            "message_id": m.message_id,
                            "seq": m.seq,
                            "role": m.role,
                            "ts": m.ts,
                            "text": m.text,
                            "text_sha256": m.text_sha256,
                            "char_count": m.char_count,
                            "tool_calls": m.tool_calls,
                        }
                        for m in session.messages
                    ],
                }
            )
            if session.parse_status in ("error", "partial", "unsupported_version"):
                parse_errors.append(
                    {
                        "session_id": session.session_id,
                        "status": session.parse_status,
                        "error": session.parse_error,
                        "source_path": session.source_path,
                    }
                )
        except Exception as e:
            parse_errors.append(
                {"source_path": ref.path, "status": "error", "error": str(e)}
            )

    out_path = shard_dir / f"{worker_id}.json"
    out_path.write_text(
        json.dumps(
            {
                "worker_id": worker_id,
                "parsed": parsed,
                "skipped_unchanged": skipped_unchanged,
                "parse_errors": parse_errors,
                "sessions": full,
                "llm_calls": 0,
            },
            ensure_ascii=False,
        )
    )
    return {
        "worker_id": worker_id,
        "path": str(out_path),
        "parsed": parsed,
        "skipped_unchanged": skipped_unchanged,
        "parse_errors": parse_errors,
    }


def run_workers(
    refs: List[SourceRef],
    adapters: Dict[str, Adapter],
    shard_dir: Path,
    known_sha: Dict[str, str],
    max_workers: int = 2,
) -> List[dict]:
    shards = shard_by_tool(refs)
    results = []
    # Thread pool: adapters are sync/IO bound; still 0 LLM
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {}
        for tool, tool_refs in shards.items():
            # further split large tool shards by directory
            by_dir: Dict[str, List[SourceRef]] = {}
            for r in tool_refs:
                parent = str(Path(r.path).parent)
                by_dir.setdefault(parent, []).append(r)
            for i, (parent, part) in enumerate(sorted(by_dir.items())):
                wid = f"{tool}-{i}"
                futs[ex.submit(process_shard, wid, part, adapters, shard_dir, known_sha)] = wid
        for fut in as_completed(futs):
            results.append(fut.result())
    return results


def merge_shards(shard_dir: Path) -> Tuple[List[dict], List[dict]]:
    sessions = []
    errors = []
    for p in sorted(shard_dir.glob("*.json")):
        data = json.loads(p.read_text())
        sessions.extend(data.get("sessions") or [])
        errors.extend(data.get("parse_errors") or [])
    return sessions, errors
