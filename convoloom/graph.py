
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

from . import config as C
from .features import build_tfidf, cosine, jaccard
from .hashutil import hamming64
from .models import Edge, Session


def build_edges(sessions: List[Session]) -> List[Edge]:
    edges: List[Edge] = []
    by_id = {s.session_id: s for s in sessions}
    ids = [s.session_id for s in sessions]

    # continuation
    for s in sessions:
        if s.parent_session_id and s.parent_session_id in by_id:
            edges.append(
                Edge(
                    src=s.parent_session_id,
                    dst=s.session_id,
                    type="continuation",
                    weight=1.0,
                    evidence={"parent": s.parent_session_id},
                )
            )

    # same_project
    by_proj: Dict[str, List[str]] = defaultdict(list)
    for s in sessions:
        if s.project_root:
            by_proj[s.project_root].append(s.session_id)
    for proj, members in by_proj.items():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                edges.append(
                    Edge(
                        src=members[i],
                        dst=members[j],
                        type="same_project",
                        weight=1.0,
                        evidence={"project_root": proj},
                    )
                )

    # shared_files
    for i in range(len(sessions)):
        for j in range(i + 1, len(sessions)):
            a, b = sessions[i], sessions[j]
            jac = jaccard(a.files, b.files)
            if jac >= C.SHARED_FILES_JACCARD and a.files and b.files:
                shared = sorted(set(a.files) & set(b.files))[:20]
                edges.append(
                    Edge(
                        src=a.session_id,
                        dst=b.session_id,
                        type="shared_files",
                        weight=round(jac, 4),
                        evidence={"shared_files": shared, "jaccard": jac},
                    )
                )

    # near_duplicate
    for i in range(len(sessions)):
        for j in range(i + 1, len(sessions)):
            a, b = sessions[i], sessions[j]
            if a.content_sha256 and a.content_sha256 == b.content_sha256:
                edges.append(
                    Edge(
                        src=a.session_id,
                        dst=b.session_id,
                        type="near_duplicate",
                        weight=1.0,
                        evidence={"exact_content_sha256": True},
                    )
                )
            else:
                dist = hamming64(a.simhash, b.simhash)
                if dist <= C.NEAR_DUP_SIMHASH_HAMMING and (a.simhash or b.simhash):
                    edges.append(
                        Edge(
                            src=a.session_id,
                            dst=b.session_id,
                            type="near_duplicate",
                            weight=round(1.0 - dist / 64.0, 4),
                            evidence={"simhash_hamming": dist},
                        )
                    )

    # repeated_task via TF-IDF cosine on user text
    tfidf = build_tfidf(sessions)
    for i in range(len(sessions)):
        for j in range(i + 1, len(sessions)):
            a, b = sessions[i], sessions[j]
            sim = cosine(tfidf.get(a.session_id, {}), tfidf.get(b.session_id, {}))
            if sim >= C.REPEATED_TASK_COSINE:
                edges.append(
                    Edge(
                        src=a.session_id,
                        dst=b.session_id,
                        type="repeated_task",
                        weight=round(sim, 4),
                        evidence={"cosine": round(sim, 4)},
                    )
                )

    return edges


def connected_components(edges: List[Edge], types: Set[str]) -> List[List[str]]:
    parent: Dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    nodes: Set[str] = set()
    for e in edges:
        if e.type in types:
            union(e.src, e.dst)
            nodes.add(e.src)
            nodes.add(e.dst)
    groups: Dict[str, List[str]] = defaultdict(list)
    for n in nodes:
        groups[find(n)].append(n)
    return [sorted(v) for v in groups.values()]


def export_graph_json(sessions: List[Session], edges: List[Edge], path: Path) -> None:
    payload = {
        "thresholds_unconfirmed": {
            "SHARED_FILES_JACCARD": C.SHARED_FILES_JACCARD,
            "REPEATED_TASK_COSINE": C.REPEATED_TASK_COSINE,
            "NEAR_DUP_SIMHASH_HAMMING": C.NEAR_DUP_SIMHASH_HAMMING,
        },
        "note": "对话神经网络 interpreted as conversation relationship graph — UNCONFIRMED",
        "nodes": [
            {
                "id": s.session_id,
                "tool": s.tool,
                "title": s.title,
                "project_root": s.project_root,
                "message_count": s.message_count,
                "user_turn_count": s.user_turn_count,
                "char_count": s.char_count,
                "started_at": s.started_at,
                "ended_at": s.ended_at,
                "parse_status": s.parse_status,
            }
            for s in sessions
        ],
        "edges": [e.to_dict() for e in edges],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))


def export_graphml(sessions: List[Session], edges: List[Edge], path: Path) -> None:
    def esc(s: str) -> str:
        return (
            (s or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '<key id="tool" for="node" attr.name="tool" attr.type="string"/>',
        '<key id="title" for="node" attr.name="title" attr.type="string"/>',
        '<key id="etype" for="edge" attr.name="type" attr.type="string"/>',
        '<key id="weight" for="edge" attr.name="weight" attr.type="double"/>',
        '<graph id="G" edgedefault="undirected">',
    ]
    for s in sessions:
        lines.append(
            f'<node id="{esc(s.session_id)}">'
            f'<data key="tool">{esc(s.tool)}</data>'
            f'<data key="title">{esc(s.title or "")}</data>'
            f"</node>"
        )
    for i, e in enumerate(edges):
        lines.append(
            f'<edge id="e{i}" source="{esc(e.src)}" target="{esc(e.dst)}">'
            f'<data key="etype">{esc(e.type)}</data>'
            f'<data key="weight">{e.weight}</data>'
            f"</edge>"
        )
    lines.append("</graph>")
    lines.append("</graphml>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
