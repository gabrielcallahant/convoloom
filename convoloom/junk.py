
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

from . import config as C
from .features import outcome_score
from .graph import connected_components
from .hashutil import normalize_text
from .models import Edge, Session

TEST_RES = [re.compile(p, re.I) for p in C.JUNK_TEST_PATTERNS]
ERR_RE = re.compile(r"\b(error|exception|traceback|failed|报错|失败)\b", re.I)


def _parse_dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        # handle Z
        s2 = s.replace("Z", "+00:00")
        return datetime.fromisoformat(s2)
    except Exception:
        return None


def classify_junk(
    sessions: List[Session],
    edges: List[Edge],
    reuse_evidence_ids: Set[str],
) -> List[dict]:
    by_id = {s.session_id: s for s in sessions}
    # children that continue from a parent
    has_continuation_child: Set[str] = set()
    for e in edges:
        if e.type == "continuation":
            has_continuation_child.add(e.src)

    # near-duplicate groups — keep richest
    dup_groups = connected_components(edges, {"near_duplicate"})
    dup_drop: Set[str] = set()
    for g in dup_groups:
        best = max(g, key=lambda sid: (by_id[sid].char_count, by_id[sid].message_count))
        for sid in g:
            if sid != best:
                dup_drop.add(sid)

    now = datetime.now(timezone.utc)
    protect_after = now - timedelta(days=C.RECENT_PROTECT_DAYS)

    results = []
    for s in sessions:
        cats: List[str] = []
        reasons: List[str] = []
        protected = False
        protect_reasons: List[str] = []

        if s.parse_status != "ok":
            protected = True
            protect_reasons.append(f"parse_status={s.parse_status}")

        if s.session_id in reuse_evidence_ids:
            protected = True
            protect_reasons.append("referenced_by_reuse_candidate")

        if s.session_id in has_continuation_child:
            protected = True
            protect_reasons.append("has_continuation_child")

        ended = _parse_dt(s.ended_at) or _parse_dt(s.started_at)
        if ended is not None:
            if ended.tzinfo is None:
                ended = ended.replace(tzinfo=timezone.utc)
            if ended >= protect_after:
                protected = True
                protect_reasons.append(f"recent_within_{C.RECENT_PROTECT_DAYS}_days")

        # classifications (still computed when protected, but flagged)
        if s.user_turn_count == 0 or s.char_count < C.EMPTY_CHAR_THRESHOLD:
            cats.append("empty")
            reasons.append(
                f"user_turn_count={s.user_turn_count}, char_count={s.char_count} < {C.EMPTY_CHAR_THRESHOLD}"
            )

        if s.session_id in dup_drop:
            cats.append("duplicate")
            reasons.append("near_duplicate of a richer session")

        if (
            s.user_turn_count <= C.ABANDONED_MAX_USER_TURNS
            and outcome_score(s) < 0.3
            and s.session_id not in has_continuation_child
        ):
            cats.append("abandoned")
            reasons.append(
                f"user_turns<={C.ABANDONED_MAX_USER_TURNS} and weak outcome signal"
            )

        # test: all user messages match short test patterns
        user_msgs = [m.text.strip() for m in s.messages if m.role == "user"]
        if user_msgs and all(
            any(r.match(normalize_text(u)) for r in TEST_RES) or len(u) <= 4
            for u in user_msgs
        ):
            cats.append("test")
            reasons.append("user messages look like short test probes")

        # error_loop: many assistant messages with errors and low diversity
        asst = [m.text for m in s.messages if m.role == "assistant"]
        err_msgs = [t for t in asst if ERR_RE.search(t or "")]
        if len(err_msgs) >= C.ERROR_LOOP_MIN_REPEATS and outcome_score(s) < 0.3:
            cats.append("error_loop")
            reasons.append(f">={C.ERROR_LOOP_MIN_REPEATS} error-like assistant messages")

        if not cats:
            continue

        # score: simple fraction of categories hit
        junk_score = min(1.0, 0.25 * len(set(cats)) + (0.3 if "empty" in cats else 0) + (0.3 if "duplicate" in cats else 0))
        results.append(
            {
                "session_id": s.session_id,
                "junk_score": round(junk_score, 4),
                "categories": sorted(set(cats)),
                "reasons": reasons,
                "size_bytes": s.size_bytes,
                "protected": protected,
                "protect_reasons": protect_reasons,
                "dry_run": True,
                "action": "none — dry-run only; sources not moved or deleted",
            }
        )

    return results


def write_junk_report(candidates: List[dict], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "junk_dry_run.json"
    payload = {
        "mode": "dry-run",
        "thresholds_unconfirmed": {
            "EMPTY_CHAR_THRESHOLD": C.EMPTY_CHAR_THRESHOLD,
            "ABANDONED_MAX_USER_TURNS": C.ABANDONED_MAX_USER_TURNS,
            "RECENT_PROTECT_DAYS": C.RECENT_PROTECT_DAYS,
            "ERROR_LOOP_MIN_REPEATS": C.ERROR_LOOP_MIN_REPEATS,
        },
        "note": "v0 never moves/deletes sources; SQLite source DBs are never modified; no purge implemented",
        "candidates": candidates,
        "cleanup_eligible_count": sum(1 for c in candidates if not c["protected"]),
        "protected_count": sum(1 for c in candidates if c["protected"]),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return path
