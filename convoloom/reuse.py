
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Dict, List, Set

from . import config as C
from .features import outcome_score, structure_score
from .graph import connected_components
from .models import Edge, Session
from .titles import TITLE_MAX_CHARS, first_user_task_message, project_name, user_task_text


def _dedupe_sessions(sessions: List[Session], edges: List[Edge]) -> List[Session]:
    """Collapse near_duplicate / continuation copies to one representative."""
    dups = connected_components(edges, {"near_duplicate", "continuation"})
    drop: Set[str] = set()
    keep_map: Dict[str, str] = {}
    by_id = {s.session_id: s for s in sessions}
    for group in dups:
        # keep most complete
        best = max(group, key=lambda sid: (by_id[sid].char_count, by_id[sid].message_count))
        for sid in group:
            keep_map[sid] = best
            if sid != best:
                drop.add(sid)
    return [s for s in sessions if s.session_id not in drop]


def score_cluster(members: List[Session]) -> Dict[str, float]:
    n = len(members)
    recurrence = min(1.0, math.log1p(n) / math.log1p(10))
    structure = sum(structure_score(s) for s in members) / n
    outcome = sum(outcome_score(s) for s in members) / n
    tools = len({s.tool for s in members})
    cross_tool = min(1.0, (tools - 1) / 2.0 + (0.5 if tools >= 2 else 0.0))
    # stability: Jaccard of file sets average
    if n >= 2:
        sims = []
        for i in range(n):
            for j in range(i + 1, n):
                a, b = set(members[i].files), set(members[j].files)
                if not a and not b:
                    sims.append(0.5)
                elif not a or not b:
                    sims.append(0.0)
                else:
                    sims.append(len(a & b) / len(a | b))
        stability = sum(sims) / len(sims) if sims else 0.0
    else:
        stability = 0.0
    dims = {
        "recurrence": recurrence,
        "structure": structure,
        "outcome": outcome,
        "cross_tool": cross_tool,
        "stability": stability,
    }
    score = sum(C.REUSE_SCORE_WEIGHTS[k] * dims[k] for k in dims)
    dims["reuse_score"] = score
    return dims


def _cluster_label(members: List[Session], top_kw: List[str]) -> str:
    """Label for a reuse cluster: a real user task text, never a system-injected block.

    Order: a member title that is real task text (not merely the project folder name)
    -> first real user task message in any member -> keyword -> project folder name -> placeholder.
    """
    for s in members:
        t = user_task_text(s.title or "")
        if t and t != project_name(s.project_root):
            return t
    for s in members:
        _, t = first_user_task_message(s.messages)
        if t:
            return t[:TITLE_MAX_CHARS]
    for w in top_kw:
        if user_task_text(w) and "<" not in w:
            return w
    for s in members:
        pn = project_name(s.project_root)
        if pn:
            return f"（无用户任务文本；项目 {pn}）"
    return "（无用户任务文本）"


def generate_reuse_candidates(
    sessions: List[Session], edges: List[Edge], out_dir: Path
) -> List[dict]:
    pruned = _dedupe_sessions(sessions, edges)
    by_id = {s.session_id: s for s in pruned}
    clusters = connected_components(edges, {"repeated_task", "shared_files"})
    # only keep clusters whose members still exist after dedupe
    candidates = []
    wf_dir = out_dir / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    idx = 0
    for group in clusters:
        members = [by_id[sid] for sid in group if sid in by_id]
        if len(members) < C.REUSE_MIN_CLUSTER_SIZE:
            continue
        dims = score_cluster(members)
        idx += 1
        cid = f"wf-{idx:04d}"
        cdir = wf_dir / cid
        cdir.mkdir(parents=True, exist_ok=True)
        # evidence pointers only — short excerpts allowed in draft, not in summary report
        evidence = []
        steps = []
        for s in members:
            # user messages excluding system-injected blocks (e.g. <environment_context>)
            all_user = [m for m in s.messages if m.role == "user"]
            user_msgs = [m for m in all_user if user_task_text(m.text) is not None]
            if not user_msgs:
                # no real user task text: keep an evidence pointer, but no excerpt in the draft
                if all_user:
                    seqs = [m.seq for m in all_user]
                    evidence.append(
                        {
                            "session_id": s.session_id,
                            "seq_range": [min(seqs), max(seqs)],
                            "source_path": s.source_path,
                            "source_sha256": s.source_sha256,
                        }
                    )
                continue
            seqs = [m.seq for m in user_msgs]
            evidence.append(
                {
                    "session_id": s.session_id,
                    "seq_range": [min(seqs), max(seqs)],
                    "source_path": s.source_path,
                    "source_sha256": s.source_sha256,
                }
            )
            # short excerpt for draft only
            excerpt = (user_task_text(user_msgs[0].text) or "")[:120]
            steps.append(f"- from {s.session_id} #{user_msgs[0].seq}: {excerpt}")

        keywords = Counter()
        for s in members:
            task_only = "\n".join(
                t for t in (user_task_text(m.text) for m in s.messages if m.role == "user") if t
            )
            for tok in task_only.lower().split():
                if len(tok) >= 3:
                    keywords[tok] += 1
        top_kw = [w for w, _ in keywords.most_common(8)]
        title_guess = _cluster_label(members, top_kw)

        skill = f"""---
name: {cid}
description: Draft workflow distilled from {len(members)} sessions (UNCONFIRMED thresholds)
status: draft
---

## 适用场景
反复出现的任务簇：{title_guess}
关键词（本地统计）：{", ".join(top_kw) or "（不足）"}

## 输入
（需用户审核后补全；下列为证据指向的用户消息主题）

## 步骤
（每步均可追溯到证据；无证据的步骤不会自动编造）
{chr(10).join(steps) if steps else "（无用户消息证据）"}

## 检查点（如何确认做对了）
- 对照证据会话是否完成同类目标
- 本地 outcome 信号分：{dims['outcome']:.2f}

## 常见错误
- 勿把 near_duplicate 会话当成多次真实执行（已在评分前去重）

## 证据
"""
        for e in evidence:
            skill += (
                f"- {e['session_id']} 消息 #{e['seq_range'][0]}–#{e['seq_range'][1]} "
                f"(sha256 {e['source_sha256'][:12]}…)\n"
            )

        (cdir / "SKILL.md").write_text(skill)
        (cdir / "evidence.json").write_text(
            json.dumps(
                {
                    "candidate_id": cid,
                    "cluster_sessions": [s.session_id for s in members],
                    "score_breakdown": dims,
                    "evidence": evidence,
                    "thresholds_unconfirmed": True,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        (cdir / "plan.md").write_text(
            "# 落地建议\n\n"
            "- 默认输出为 Agent Skill 草稿（SKILL.md），**不自动写入**各工具 skills 目录。\n"
            "- 用户审核后可改写成 Cursor 规则 / 检查清单 / 脚本。\n"
            "- LLM 精修默认关闭（v0 不调用）。\n"
        )
        candidates.append(
            {
                "candidate_id": cid,
                "cluster_sessions": [s.session_id for s in members],
                "reuse_score": round(dims["reuse_score"], 4),
                "score_breakdown": {k: round(v, 4) for k, v in dims.items() if k != "reuse_score"},
                "evidence": [{"session_id": e["session_id"], "seq_range": e["seq_range"]} for e in evidence],
                "draft_path": str(cdir / "SKILL.md"),
                "status": "proposed",
            }
        )
    (out_dir / "reuse_candidates.json").write_text(
        json.dumps(
            {
                "thresholds_unconfirmed": C.REUSE_SCORE_WEIGHTS,
                "min_cluster_size": C.REUSE_MIN_CLUSTER_SIZE,
                "candidates": candidates,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return candidates
