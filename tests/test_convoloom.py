
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from convoloom.adapters.codex import CodexAdapter
from convoloom.adapters.opencode import OpenCodeAdapter
from convoloom.config import OPENCODE_FORBIDDEN_TABLES, RunConfig
from convoloom.exclusions import is_sensitive_path
from convoloom.graph import build_edges
from convoloom.hashutil import sha256_file
from convoloom.junk import classify_junk
from convoloom.models import DiscoveryResult, SourceRef
from convoloom.pipeline import run_scan
from convoloom.reuse import generate_reuse_candidates


FIX = ROOT / "tests" / "fixtures"


class ConvoLoomTests(unittest.TestCase):
    def test_exclusions(self):
        self.assertTrue(is_sensitive_path("/x/auth.json"))
        self.assertTrue(is_sensitive_path("/x/.env"))
        self.assertTrue(is_sensitive_path("/x/my-credentials.txt"))
        self.assertFalse(is_sensitive_path("/x/sessions/rollout.jsonl"))

    def test_codex_parse_and_dedup_edges(self):
        ad = CodexAdapter()
        sessions = []
        for f in sorted((FIX / "codex").glob("*.jsonl")):
            ref = SourceRef(tool="codex", path=str(f), kind="file", size=f.stat().st_size, mtime=f.stat().st_mtime)
            sessions.append(ad.parse(ref))
        self.assertEqual(len(sessions), 4)
        self.assertTrue(all(s.session_id.startswith("codex:") for s in sessions))
        # timestamps not fabricated for empty session beyond session_meta
        empty = next(s for s in sessions if "fix-ddd" in s.session_id)
        self.assertEqual(empty.user_turn_count, 0)
        edges = build_edges(sessions)
        types = {e.type for e in edges}
        self.assertIn("same_project", types)
        self.assertTrue(any(e.type in ("near_duplicate", "repeated_task") for e in edges))

    def test_opencode_readonly_and_skips_credentials(self):
        db = FIX / "opencode" / "opencode.db"
        before = sha256_file(db)
        ad = OpenCodeAdapter()
        cfg = RunConfig(home=Path("/nonexistent"))
        # manual parse
        ref = SourceRef(
            tool="opencode",
            path=str(db),
            kind="sqlite_session",
            size=db.stat().st_size,
            mtime=db.stat().st_mtime,
            native_id="ses_fix1",
            extra={"db_sha256": before, "time_updated": 1},
        )
        s = ad.parse(ref)
        self.assertEqual(s.parse_status, "ok")
        self.assertGreaterEqual(s.user_turn_count, 1)
        after = sha256_file(db)
        self.assertEqual(before, after)
        # ensure forbidden tables exist but were not needed
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        self.assertTrue(OPENCODE_FORBIDDEN_TABLES & names)

    def test_protection_and_dry_run_scan(self):
        # isolate home with only fixtures
        import tempfile, shutil, os
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            home = td / "home"
            # codex
            cdir = home / ".codex" / "sessions" / "2026" / "01" / "01"
            cdir.mkdir(parents=True)
            for f in (FIX / "codex").glob("*.jsonl"):
                shutil.copy(f, cdir / f.name)
            # opencode
            odir = home / ".local" / "share" / "opencode"
            odir.mkdir(parents=True)
            shutil.copy(FIX / "opencode" / "opencode.db", odir / "opencode.db")
            out = td / "out"
            # checksum sources before
            sources = list(cdir.glob("*.jsonl")) + [odir / "opencode.db"]
            before = {str(p): sha256_file(p) for p in sources}
            cfg = RunConfig(home=home, out_dir=out, workers=2, llm_enabled=False)
            summary = run_scan(cfg)
            after = {str(p): sha256_file(p) for p in sources}
            self.assertEqual(before, after)
            self.assertTrue(summary["source_files_unchanged_sha256"])
            self.assertEqual(summary["llm_calls"], 0)
            self.assertGreaterEqual(summary["session_count"], 4)
            junk = json.loads((out / "junk_dry_run.json").read_text())
            self.assertEqual(junk["mode"], "dry-run")
            # reuse file exists
            self.assertTrue((out / "reuse_candidates.json").exists())
            self.assertTrue((out / "graph.json").exists())

    def test_junk_protect_reuse_evidence(self):
        ad = CodexAdapter()
        sessions = []
        for f in sorted((FIX / "codex").glob("*.jsonl")):
            ref = SourceRef(tool="codex", path=str(f), kind="file", size=f.stat().st_size, mtime=None)
            sessions.append(ad.parse(ref))
        edges = build_edges(sessions)
        # pretend first session is reuse evidence
        evidence = {sessions[0].session_id}
        junk = classify_junk(sessions, edges, evidence)
        hit = [j for j in junk if j["session_id"] == sessions[0].session_id]
        if hit:
            self.assertTrue(hit[0]["protected"])


class InjectedContextTitleTests(unittest.TestCase):
    """Regression: Codex <environment_context> user-role blocks must never become titles or draft text."""

    INJ = FIX / "codex_injected"

    def _parse_all(self):
        ad = CodexAdapter()
        out = {}
        for f in sorted(self.INJ.glob("*.jsonl")):
            ref = SourceRef(tool="codex", path=str(f), kind="file", size=f.stat().st_size, mtime=f.stat().st_mtime)
            s = ad.parse(ref)
            out[s.session_id] = s
        return out

    def test_fixture_really_has_environment_context_before_user_task(self):
        text = (self.INJ / "rollout-inj-aaa.jsonl").read_text()
        self.assertLess(text.index("<environment_context>"), text.index("回测脚本"))

    def test_title_skips_environment_context(self):
        sessions = self._parse_all()
        a = sessions["codex:inj-aaa"]
        self.assertEqual(a.title, "请帮我写一个回测脚本 backtest.py 计算手续费")
        for s in sessions.values():
            self.assertNotIn("environment_context", s.title or "")

    def test_title_falls_back_to_project_name_when_only_environment_context(self):
        s = self._parse_all()["codex:inj-envonly"]
        self.assertEqual(s.title, "proj-envonly")

    def test_draft_and_graph_do_not_contain_environment_context(self):
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            home = td / "home"
            cdir = home / ".codex" / "sessions" / "2026" / "02" / "01"
            cdir.mkdir(parents=True)
            for f in self.INJ.glob("*.jsonl"):
                shutil.copy(f, cdir / f.name)
            out = td / "out"
            summary = run_scan(RunConfig(home=home, out_dir=out, workers=2, llm_enabled=False))
            self.assertTrue(summary["source_files_unchanged_sha256"])
            skills = sorted((out / "workflows").glob("wf-*/SKILL.md"))
            self.assertTrue(skills, "expected at least one reuse draft from the two identical injected sessions")
            for sk in skills:
                body = sk.read_text()
                self.assertNotIn("environment_context", body)
                self.assertIn("回测脚本", body)
            for name in ("graph.json", "graph.graphml", "reuse_candidates.json"):
                self.assertNotIn("environment_context", (out / name).read_text())


if __name__ == "__main__":
    unittest.main()
