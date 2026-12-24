"""End-to-end autonomous dispatch on disposable published boards."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LEAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LEAD / "scripts"))
import plans
from journal import dump, read, writer


class Claims(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plan = self.root / "plan.json"
        self.data = read(LEAD / "assets/plan.json")
        for task in self.data["tasks"]:
            task.update(kind="inspection", writes=[], ncore=1)
        self.data["tasks"][0]["writes"] = ["notes.txt"]
        self.data["queue"]["accept"] = ["T1"]
        self.data["queue"]["work"] = ["T1", "T2"]

    def call(self, *args, script="relay", ok=True, background=False, session="alice"):
        env = dict(os.environ, ENGKIT_SESSION=session, ENGKIT_RESOURCE_DIR=str(self.root / "registry"))
        proc = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(LEAD / f"scripts/{script}.py"), *args],
                                cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                encoding="utf8", env=env)
        if background:
            return proc
        return self.finish(proc, ok)

    def finish(self, proc, ok=True):
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode == 0, ok, out + err)
        return out if ok else err

    def publish(self, ok=True):
        self.plan.write_text(dump(self.data), encoding="utf8")
        result = self.call("publish", self.plan, "--reason", "test", "--model", "planner", "--effort", "high", ok=ok)
        return json.loads(result) if ok else result

    def claim(self, role="work", session="alice"):
        return json.loads(self.call("claim", self.plan, role, "--model", "small", "--effort", "low", session=session))

    def post(self, card, status, *args, ok=True, session=None):
        return self.call("post", self.plan, card["task"], card["attempt"], card["role"],
                         "--card", card["card"], "--status", status, "--revision", card["revision"] or "auto",
                         "--summary", "check", "--next", "next", "--details", "file / log",
                         "--model", "small", "--effort", "low", *args, session=session or card["session"], ok=ok)

    def deliver(self):
        c = self.claim()
        self.post(c, "progress")
        (self.root / "notes.txt").write_text("sample", encoding="utf8")
        self.post(c, "ready")
        return c

    def proof(self, card, results, **extra):
        path = (self.root / card["path"]).with_name("proof.json")
        path.write_text(dump(dict(results=results, **extra)), encoding="utf8")

    def test_twenty_card_board_is_dispatchable_without_a_manual_first_wave(self):
        # Synthetic board, no jobs. Eight tasks are initially ready. Seven fit 24 slots.
        self.data["pool"]["ncore"] = 24
        template = self.data["tasks"][2]
        sizes = [4, 4, 4, 3, 3, 3, 3, 1] + [1] * 12
        tasks = [dict(template, id=f"J{i}", name=f"audit-{i}", ncore=n,
                      needs=[] if i <= 8 else ["J1"]) for i, n in enumerate(sizes, 1)]
        self.data["tasks"] = tasks
        self.data["queue"] = dict(workspace=".", work=[t["id"] for t in tasks])
        report = self.publish()
        self.assertEqual((len(report["queue"]["work"]), len(report["wave"]), len(report["inbox"])), (8, 7, 0))
        replies = [self.claim(session=f"worker-{i}") for i in range(8)]
        self.assertEqual([r["status"] for r in replies], ["claimed"] * 7 + ["waiting"])
        self.assertEqual(len({r["task"] for r in replies[:7]}), 7)
        self.assertEqual(len(replies[7]["busy"]), 7)
        self.assertEqual(json.loads(self.call(self.plan, script="board"))["available"]["ncore"], 0)

    def test_independent_review_unlocks_next_wave(self):
        self.assertEqual(self.publish()["queue"]["work"], ["T1"])
        self.assertFalse(any("attempt" in t for t in read(self.plan)["tasks"]))
        self.deliver()
        self.assertEqual(read(self.plan)["tasks"][0]["state"], "submitted")
        self.assertEqual(self.claim()["status"], "waiting")
        self.assertIn("another session", self.claim("verification")["skipped"]["T1"])
        v = self.claim("verification", "bob")
        self.assertEqual(v["task"], "T1")
        self.assertEqual(self.claim("verification", "bob")["status"], "resume")
        self.post(v, "passed", "--proof", ok=False)
        self.proof(v, [])
        self.post(v, "passed", "--proof", ok=False)
        self.proof(v, [dict(kind="inspection", status="pass", evidence="notes.txt line 1")])
        self.post(v, "passed", "--proof")
        self.assertEqual(read(self.plan)["tasks"][0]["state"], "done")
        overview = (self.root / "handoffs/overview.md").read_text(encoding="utf8")
        self.assertIn("T1/A01/verification-01.md", overview)
        self.assertIn("T1/A01/proof.json", overview)
        view = (self.root / "progress_current.md").read_text(encoding="utf8")
        self.assertIn("**已验收** (`done`)", view)
        self.assertIn("Work 最后回执 · [ready]", view)
        (self.root / "notes.txt").write_text("drift", encoding="utf8")
        self.assertIn("recheck T1", self.claim()["skipped"]["T2"])
        (self.root / "notes.txt").write_text("sample", encoding="utf8")
        self.assertEqual(self.claim()["task"], "T2")
        self.assertEqual((self.root / "progress.md").read_text(encoding="utf8").count("<!-- logged "), 2)

    def test_parallel_claims_have_one_owner(self):
        self.publish()
        procs = [self.call("claim", self.plan, "work", session=s, background=True) for s in ("a", "b", "c")]
        replies = [json.loads(self.finish(p)) for p in procs]
        self.assertEqual(sorted(r["status"] for r in replies), ["claimed", "waiting", "waiting"])
        c = next(r for r in replies if r["status"] == "claimed")
        self.assertEqual(self.claim(session=c["session"])["status"], "resume")
        self.assertEqual(len(list(self.root.glob("handoffs/*/*/assignment.md"))), 1)
        check = self.call("check", self.plan, "T1", c["attempt"], "--card", c["card"], session=c["session"])
        self.assertEqual(json.loads(check)["next_action"], "open_checkpoint")
        self.post(c, "progress", session="not-owner", ok=False)
        self.call("check", self.plan, "T1", c["attempt"], "--card", c["card"], session="not-owner", ok=False)
        self.call("pause", self.plan, "T1", c["attempt"], "--reason", "stop")
        self.post(c, "interrupted")
        self.assertEqual(self.claim(session=c["session"])["status"], "hold")

    def test_receipt_survives_busy_writer_and_releases_independent_work(self):
        self.data["queue"]["work"].append("T3")
        self.publish()
        with writer(self.root):
            self.assertEqual(self.claim()["status"], "waiting")
        c = self.claim()
        self.assertEqual(c["task"], "T1")
        self.post(c, "ready", ok=False)
        self.post(c, "progress")
        self.post(c, "ready", ok=False)
        (self.root / "notes.txt").write_text("new", encoding="utf8")
        with writer(self.root):
            self.post(c, "ready")
        self.assertEqual(self.claim()["task"], "T3")
        self.assertEqual(read(self.plan)["tasks"][0]["state"], "submitted")
        (self.root / "notes.txt").write_text("changed", encoding="utf8")
        self.assertIn("changed", self.claim("verification", "bob")["skipped"]["T1"])

    def test_legacy_board_cannot_gain_authorization_by_edit(self):
        q = self.data.pop("queue")
        self.plan.write_text(dump(self.data), encoding="utf8")
        self.assertIn("missing queue", self.call("publish", self.plan, "--require-queue", "--reason", "test", ok=False))
        self.assertFalse((self.root / "plan_current.md").exists())
        self.publish()
        self.assertEqual(self.claim()["status"], "manual")
        self.data["queue"] = q
        self.plan.write_text(dump(self.data), encoding="utf8")
        self.assertIn("plan changed", self.call("claim", self.plan, "work", ok=False))

    def test_no_reuse_across_revisions(self):
        self.publish()
        new = plans.draft(next(self.root.glob("plans/*.json")), self.root / "revision.json")
        self.assertNotIn("queue", read(new))
        self.call("publish", new, "--reason", "new")
        self.assertIn("stale", self.call("claim", self.plan, "work", ok=False))

    def test_audit_and_plain_pass_cannot_unlock(self):
        self.data["tasks"][0]["audit_question"] = "adopt?"
        self.assertIn("original gates", self.publish(ok=False))
        self.data["queue"]["accept"] = []
        self.publish()
        self.deliver()
        v = self.claim("verification", "bob")
        self.post(v, "passed", "--proof", ok=False)
        self.post(v, "passed")
        self.assertEqual(read(self.plan)["tasks"][0]["state"], "review")
        state = self.claim()
        self.assertEqual(state["status"], "waiting")
        self.assertEqual(state["reported"], ["T1"])
        self.assertEqual(state["busy"], [])
        self.assertEqual(state["waiting"]["T2"]["needs"], ["T1"])

    def test_direct_verification(self):
        self.data["queue"] = dict(workspace=".", verification={"T3": "frozen-123"})
        self.publish()
        self.assertEqual(self.claim()["status"], "waiting")
        v = self.claim("verification", "bob")
        self.assertEqual((v["role"], v["task"], v["revision"]), ("verification", "T3", "frozen-123"))
        self.post(v, "failed")
        self.assertEqual(self.claim("verification", "bob")["status"], "hold")

    def test_single_task_filter_and_path_conflict(self):
        self.data["queue"]["work"].append("T3")
        self.data["tasks"][2]["reads"] = ["notes.txt"]
        self.publish()
        blocked = json.loads(self.call("claim", self.plan, "work", "--task", "T2"))
        self.assertEqual(blocked["status"], "waiting")
        self.deliver()
        reply = self.claim(session="other")
        self.assertEqual(reply["waiting"]["T3"]["conflicts"], ["T1"])
        self.assertEqual(json.loads(self.call(self.plan, script="board"))["queue"]["verification"], ["T1"])

    def test_freeze_excludes_blueprint_auto_signoff(self):
        self.data["tasks"][0].update(kind="compute", acceptance="a" * 64)
        self.assertIn("original gates", self.publish(ok=False))

    def test_compute_requires_verifiers_record_on_candidate(self):
        self.data["tasks"][0]["kind"] = "compute"
        self.publish()
        c = self.claim()
        if c["status"] == "waiting" and "four physical cores" in c["skipped"].get("T1", ""):
            self.skipTest("no CPU left after office reserve")
        self.post(c, "progress")
        run = (sys.executable, "-B", "-c", "print(42)")
        self.call(self.plan, "T1", "wrong", *run, script="run_job", session="bob", ok=False)
        self.call(self.plan, "T1", "work", *run, script="run_job")
        (self.root / "notes.txt").write_text("42", encoding="utf8")
        self.post(c, "ready")
        v = self.claim("verification", "bob")
        results = [dict(kind="command", status="pass", evidence="stdout=42", exit=0)]
        self.proof(v, results, run_id="work")
        self.post(v, "passed", "--proof", ok=False)
        self.call(self.plan, "T1", "verify", *run, script="run_job", session="bob")
        self.proof(v, results, run_id="verify")
        self.post(v, "passed", "--proof")
        record = read(self.plan)["tasks"][0]["proof"]["run"]
        self.assertEqual((record["session"], record["candidate"]), ("bob", v["revision"]))
        self.assertEqual(self.claim()["task"], "T2")


if __name__ == "__main__":
    unittest.main()
