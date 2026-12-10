from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import RunConfig
from .discovery import collect_manifest, discoveries_public
from .pipeline import run_scan


def _add_common(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--out", default="convoloom-out", help="output directory")
    sp.add_argument("--home", default=str(Path.home()), help="home directory for path discovery")
    sp.add_argument("--workers", type=int, default=2)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="convoloom",
        description="ConvoLoom（对话织机）— local AI conversation relationship graph (name UNCONFIRMED)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover", help="detect local AI session paths (read-only)")
    _add_common(d)
    s = sub.add_parser("scan", help="full read-only scan: index, graph, reuse drafts, junk dry-run")
    _add_common(s)

    args = p.parse_args(argv)
    cfg = RunConfig(
        home=Path(args.home),
        out_dir=Path(args.out),
        workers=args.workers,
        llm_enabled=False,
    )

    if args.cmd == "discover":
        discoveries, refs, _ = collect_manifest(cfg)
        print(
            json.dumps(
                {
                    "discovery": discoveries_public(discoveries),
                    "source_ref_count": len(refs),
                    "llm_calls": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.cmd == "scan":
        summary = run_scan(cfg)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
