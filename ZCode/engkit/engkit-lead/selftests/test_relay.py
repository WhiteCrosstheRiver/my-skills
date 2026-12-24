"""Restart, concurrent role handoff, evidence rejection and lesson retention tests."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import board
import incidents
import relay
from journal import dump, local, read, writer


class Relay(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plan = read(SKILL / "assets" / "parallel.json")
        self.path = self.root / "plan.json"
        self.path.write_text(dump(self.plan), encoding="utf8")
        self.a, self.b = self.plan["tasks"][:2]

    def cli(self, name, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(SKILL / "scripts" / name), *args],
                              check=True, cwd=self.root, capture_output=True, encoding="utf8").stdout

    def message(self, task, status="ready", version="c1"):
        return dict(**relay.identity(self.plan, task), status=status, revision=version,
                    summary="candidate | [details](foo)", next="rerun")

    def test_file_only_worker_restart_and_cli_verifier(self):
        self.cli("relay.py", "assign", "plan.json", "W1", "A01")
        self.plan = read(self.path)
        task = self.plan["tasks"][0]
        directory = self.root / "handoffs/W1/A01"
        template = (directory / "assignment.md").read_text(encoding="utf8").split("以下为回执格式。")[1]
        # Write-only agent copies the filled Markdown block. No CLI or conversation needed.
        data = template.replace("填写本轮结果", "candidate").replace("填写下一步", "verify")
        data = data.replace("填写差异、运行记录、失败样本或未验证项", "no commands run")
        data = data.replace('"progress"', '"ready"').replace('"unknown"', '"c1"')
        (directory / "work-01.md").write_text(data, encoding="utf8")
        state = json.loads(self.cli("board.py", "plan.json"))
        self.assertEqual(state["inbox"]["W1"]["status"], "ready")
        self.assertNotIn("V1", state["ready"])
        self.cli("relay.py", "review", "plan.json", "W1", "c1")
        self.cli("relay.py", "post", "plan.json", "W1", "A01", "verification",
                 "--card", task["relay"]["card"], "--revision", "c1", "--status", "passed",
                 "--summary", "checked", "--next", "audit", "--details", "evidence pending lead review")
        result = json.loads(self.cli("relay.py", "sync", "plan.json"))
        self.assertEqual(result["inbox"]["W1"]["status"], "passed")
        self.assertEqual(read(self.path)["tasks"][0]["state"], "review")
        self.assertIn("checked", (self.root / "memory.md").read_text(encoding="utf8"))
        self.assertTrue((directory / "work-01.md").is_file())
        self.assertTrue((directory / "verification-01.md").is_file())

    def test_parallel_preserve_docs_and_retries(self):
        memory = self.root / "memory.md"
        memory.write_text("manual\n## Compute runs\nrun-1\n", encoding="utf8")
        for task in (self.a, self.b):
            relay.assign(self.path, self.plan, task, "A01")
        with writer(self.root):
            with self.assertRaises(FileExistsError), writer(self.root):
                pass
            for task in (self.a, self.b):
                for _ in range(2):
                    relay.post(self.root, self.plan, task, self.message(task, "progress"), "not done")
        relay.post(self.root, self.plan, self.b, self.message(self.b, "blocked"), "blocked")
        state = relay.sync(self.root, self.plan)
        self.assertEqual(state["inbox"]["W1"]["seq"], 1)
        self.assertEqual(state["inbox"]["W2"]["seq"], 2)
        self.assertEqual(state["inbox"]["W2"]["status"], "blocked")
        before = memory.read_bytes()
        relay.sync(self.root, self.plan)
        self.assertEqual(memory.read_bytes(), before)
        self.assertIn("manual\n## Compute runs\nrun-1", memory.read_text(encoding="utf8"))
        self.assertNotIn("[details](foo)", memory.read_text(encoding="utf8"))

    def test_stale_incomplete_and_wrong_candidate(self):
        relay.assign(self.path, self.plan, self.a, "A01")
        msg = self.message(self.a)
        directory = self.root / relay.folder(self.a)
        (directory / "work-01.md").write_text(relay.render(msg, "partial")[:-8], encoding="utf8")
        self.assertEqual(relay.inbox(self.root, self.plan)["W1"]["status"], "invalid")
        with self.assertRaises(ValueError):
            relay.review(self.path, self.plan, self.a, "c1")
        (directory / "work-02.md").write_text(relay.render(msg, "completed"), encoding="utf8")
        with self.assertRaises(ValueError):
            relay.review(self.path, self.plan, self.a, "c2")
        relay.review(self.path, self.plan, self.a, "c1")
        for bad in [msg, self.message(self.a, "passed", "c2"),
                    dict(self.message(self.a, "passed"), card="wrong")]:
            with self.assertRaises(ValueError):
                relay.post(self.root, self.plan, self.a, bad, "invalid")
        self.a.update(state="done", proof={"revision": "c2"})
        with self.assertRaisesRegex(ValueError, "wrong verified candidate"):
            board.schedule(self.plan)

    def test_new_attempt_ignores_late_receipts_and_rejects_traversal(self):
        relay.assign(self.path, self.plan, self.a, "A01")
        msg = self.message(self.a)
        self.a["state"] = "todo"
        with self.assertRaises(ValueError):
            relay.assign(self.path, self.plan, self.a, "A01")
        relay.assign(self.path, self.plan, self.a, "A02")
        with self.assertRaises(ValueError):
            relay.post(self.root, self.plan, self.a, msg, "old")
        self.assertEqual(relay.inbox(self.root, self.plan)["W1"]["status"], "waiting")
        with self.assertRaises(ValueError):
            relay.assign(self.path, self.plan, self.b, "../A03")
        with self.assertRaises(ValueError):
            local(self.root, "verification/../elsewhere")

    def test_repeat_warning_notes_and_proven_lesson_remain_separate(self):
        self.a.update(cases=["S01", "S02"], acceptance="a" * 64, writes=["cases.json"])
        (self.root / "lessons.md").write_text("# Manual\nL-001 proven\n", encoding="utf8")
        for run_id in ("first", "first", "second"):
            run = dict(run_id=run_id, name="step-fix", ncore=2, ngpus=0, exit=1)
            row = dict(id="S01", input=0, reference="5", actual="5.01", error="0.01", limit="0.001", passed=True)
            data = dict(run_id=run_id, fingerprint=self.a["acceptance"], rows=[row, row])
            (self.root / "cases.json").write_text(dump(data), encoding="utf8")
            found = incidents.collect(self.root, self.plan, self.a, run)
            self.assertIn(["over_limit", "S01"], found)
            self.assertIn(["duplicate", "S01"], found)
            self.assertIn(["missing", "S02"], found)
            state = relay.sync(self.root, self.plan)
            if run_id == "first":
                self.assertEqual(state["recurring"], 0)
        events = list((self.root / incidents.BASE).glob("*/event.json"))
        self.assertEqual(len(events), 2)
        self.assertEqual(len(read(events[0])["reports"]["cases.json"]["rows"]), 2)
        key = next(k for k, items in incidents.groups(self.root).items() if items[0][2] == "over_limit")
        note = incidents.advise(self.root, key, "compare t=0", "first mismatch", "check scale", "if still off")
        self.assertTrue(note.exists())
        self.assertIn("compare t=0", note.read_text(encoding="utf8"))
        relay.sync(self.root, self.plan)
        doc = (self.root / "lessons.md").read_text(encoding="utf8")
        self.assertIn("L-001 proven", doc)
        self.assertIn("未经复验", doc)
        self.assertIn(key, doc)
        self.assertIn(note.name, doc)
        self.assertEqual(len(events), 2)
        self.assertFalse((self.root / "verification/blueprint/receipts").exists())

    def test_post_recovers_after_partial_and_lead_freezes_unbound_revision(self):
        relay.assign(self.path, self.plan, self.a, "A01")
        directory = self.root / relay.folder(self.a)
        (directory / "work-01.md").write_text("half", encoding="utf8")
        name = relay.post(self.root, self.plan, self.a, self.message(self.a, version="pending"), "file only")
        self.assertTrue(name.endswith("work-02.md"))
        self.assertEqual((directory / "work-01.md").read_text(encoding="utf8"), "half")
        with self.assertRaises(ValueError):
            relay.review(self.path, self.plan, self.a, "pending")
        relay.review(self.path, self.plan, self.a, "actual-candidate")
        self.assertEqual(relay.latest(self.root, self.plan, self.a)["revision"], "actual-candidate")

    def test_direct_verification_wait_and_archive_replay(self):
        relay.assign(self.path, self.plan, self.a, "A01", revision="baseline")
        msg = self.message(self.a, "failed", "baseline")
        self.assertEqual(msg["role"], "verification")
        proc = subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/relay.py"),
                                "sync", str(self.path), "--wait", "30"], cwd=self.root,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf8")
        try:
            relay.post(self.root, self.plan, self.a, msg, "S01 outside bounds")
            stdout, stderr = proc.communicate(timeout=6)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        self.assertEqual(proc.returncode, 0, stderr)
        self.assertEqual(json.loads(stdout)["inbox"]["W1"]["status"], "failed")
        self.assertIn("S01 outside bounds", (self.root / "handoffs/W1/A01/verification-01.md").read_text(encoding="utf8"))
        self.assertEqual(read(self.path)["tasks"][0]["state"], "review")
        legacy_root = SKILL.parent / "engkit-verify/example"
        groups = incidents.groups(legacy_root)
        items = next(items for items in groups.values() if items[0][3] == "S01")
        self.assertEqual(len(items), 1)  # the rollback is not another experiment
        self.assertIn("history/", items[0][-1])

    def test_raw_number_checks(self):
        for bad in ("NaN", "-1", "Infinity", None):
            self.assertEqual(incidents.verdict(dict(error=bad, limit="1", passed=True)), "invalid")
        self.assertIsNone(incidents.verdict(dict(error="1.0", limit=1, passed=True)))
