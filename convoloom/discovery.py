
from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Tuple

from .adapters.base import Adapter, get_adapters
from .config import RunConfig
from .models import DiscoveryResult, SourceRef


def discover_all(cfg: RunConfig) -> List[DiscoveryResult]:
    results = []
    for adapter in get_adapters():
        try:
            results.append(adapter.detect(cfg))
        except Exception as e:
            results.append(
                DiscoveryResult(
                    tool=adapter.name,
                    status="error",
                    paths=[],
                    note=str(e),
                )
            )
    return results


def collect_manifest(
    cfg: RunConfig, discoveries: List[DiscoveryResult] | None = None
) -> Tuple[List[DiscoveryResult], List[SourceRef], Dict[str, Adapter]]:
    adapters = {a.name: a for a in get_adapters()}
    discoveries = discoveries or discover_all(cfg)
    refs: List[SourceRef] = []
    for d in discoveries:
        if d.status != "found":
            continue
        adapter = adapters.get(d.tool)
        if not adapter:
            continue
        try:
            sources = adapter.list_sources(cfg, d)
            d.source_count = len(sources)
            refs.extend(sources)
        except Exception as e:
            d.note = (d.note + "; " if d.note else "") + f"list_sources error: {e}"
    return discoveries, refs, adapters


def discoveries_public(discoveries: List[DiscoveryResult]) -> list[dict]:
    return [asdict(d) for d in discoveries]
