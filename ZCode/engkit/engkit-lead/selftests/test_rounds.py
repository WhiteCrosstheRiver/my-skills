"""Exercise the public CLI in disposable projects without launching project commands."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

LEAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LEAD / "scripts"))
import plans
import relay
import rounds
import team
from journal import dump, read, writer


class Rounds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plan = self.root / "plan.json"
        plan = read(LEAD / "assets/parallel.json")
        self.plan.write_text(dump(plan), encoding="utf8")

    def call(self, *args, script="relay", ok=True, background=False):
        proc = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(LEAD / f"scripts/{script}.py"), *args],
                                cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf8")
        if background:
            return proc
        out, err = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode == 0, ok, out + err)
        return out if ok else err

    def text(self, path):
        return (self.root / path).read_text(encoding="utf8")

    def begin(self):
        self.call("publish", self.plan, "--reason", "首批 · 参考上次同机耗时")
        self.call("assign", self.plan, "W1", "A01")
        self.card = read(self.plan)["tasks"][0]["relay"]["card"]

    def post(self, status="progress", ix=0, **kw):
        t = read(self.plan)["tasks"][ix]
        return self.call("post", self.plan, t["id"], t["attempt"], "work", "--card", t["relay"]["card"],
                         "--status", status, "--revision", "pending", "--summary", "checkpoint-" + t["id"],
                         "--next", "核对 job 42", "--details", "out/log · PID 42 未确认退出", **kw)

    def test_overrun_interrupt_replan_and_stale_worker(self):
        self.begin()
        self.assertIn("1m 22s", self.text("plan_current.md"))
        self.assertIn("30s", self.text("handoffs/W1/A01/assignment.md"))
        check = ("check", self.plan, "W1", "A01", "--card", self.card)
        self.assertEqual(json.loads(self.call(*check))["status"], "waiting")
        run = (self.plan, "W1", "first", sys.executable, "-c", "raise SystemExit(88)")
        self.assertIn("opening checkpoint", self.call(*run, script="run_job", ok=False))
        self.post()
        receipt = self.root / "handoffs/W1/A01/work-01.md"
        old = time.time() - 50
        os.utime(receipt, (old, old))
        msg = json.loads(self.call("sync", self.plan))["inbox"]["W1"]
        self.assertTrue(msg["clock"]["overdue"] and msg["clock"]["silent"])
        self.assertIn("estimate exceeded", self.call(*check, ok=False))
        self.assertIn("estimate exceeded", self.call(*run, script="run_job", ok=False))
        self.post("interrupted")
        self.post("interrupted")
        self.assertIn("interrupted", self.text("progress_current.md"))
        self.assertIn("interrupted attempt", self.post("ready", ok=False))
        self.assertIn("work stopped", self.call(*run, script="run_job", ok=False))
        self.assertFalse((self.root / "runs/first.json").exists())
        self.call("review", self.plan, "W1", "c1", ok=False)
        previous = {n: self.text(n) for n in ("plan.md", "progress.md")}
        draft = plans.draft(self.root / "plans/v2.1.3-r1.json", self.root / "r2.json")
        for _ in range(2):
            self.call("publish", draft, "--reason", "D-1 · 仅复现一个边界")
        for n in previous:
            self.assertTrue(self.text(n).startswith(previous[n]))
        self.assertEqual(self.text("plan.md").count("D-1"), 1)
        self.assertNotIn("checkpoint-W1", self.text("progress_current.md"))
        self.assertIn("r2.json", self.text("plan_current.md"))
        self.assertIn("stale", self.call(*check, ok=False))
        self.assertIn("stale", self.call(self.plan, script="board", ok=False))
        (self.root / "copy.json").write_bytes(draft.read_bytes())
        self.assertIn("wrong board file", self.call("assign", "copy.json", "W1", "A02", ok=False))
        self.call("publish", self.plan, "--reason", "首批 · 参考上次同机耗时", ok=False)
        self.call("sync", self.plan, ok=False)
        self.call("assign", draft, "W1", "A02")
        self.call("check", draft, "W1", "A02", "--card", self.card, ok=False)
        self.assertEqual(self.text("progress.md").count("interrupted"), 1)

    def test_parallel_and_file_only_recovery(self):
        self.begin()
        self.call("assign", self.plan, "W2", "A01")
        with writer(self.root):
            children = [self.post(ix=i, background=True) for i in (0, 1)]
            for p in children:
                out, err = p.communicate(timeout=20)
                self.assertEqual(p.returncode, 0, out + err)
        for key in ("W1", "W2"):
            self.assertIn("checkpoint-" + key, self.text("progress_current.md"))
        task = read(self.plan)["tasks"][0]
        msg = dict(**relay.identity(read(self.plan), task), status="interrupted", revision="pending",
                   summary="暂停于 case 3", next="检查已有结果")
        p = self.root / "handoffs/W1/A01/work-02.md"
        p.write_text(relay.render(msg, "job-42 still live"), encoding="utf8")
        (self.root / "progress_current.md").unlink()
        for _ in range(2):
            self.call("sync", self.plan)
        self.assertEqual(self.text("progress.md").count("暂停于 case 3"), 1)
        self.assertIn("暂停于 case 3", self.text("progress_current.md"))
        self.assertIn("work stopped", self.call("check", self.plan, "W1", "A01", "--card", self.card, ok=False))
        self.post("ready", ix=1)
        self.call("review", self.plan, "W2", "c2")
        self.assertIn("checkpoint-W2", self.text("progress_current.md"))

    def test_pause_is_scoped_and_does_not_claim_job_exit(self):
        self.begin()
        self.assertIn("已派发，未报开工", self.text("handoffs/overview.md"))
        self.call("assign", self.plan, "W2", "A01")
        self.post()
        with writer(self.root):
            self.call("pause", self.plan, "W1", "old", "--reason", "stop", ok=False)
            self.call("pause", self.plan, "W1", "A01", "--reason", "check cache")
            self.assertIn("已请求暂停，待回执", self.text("progress_current.md"))
            self.assertIn("pause requested", self.call("check", self.plan, "W1", "A01",
                                                       "--card", self.card, ok=False))
            self.assertIn("pause requested", self.post("ready", ok=False))
            self.post(ix=1)
            self.post("interrupted")
        self.call("sync", self.plan)
        self.assertIn("已打断，待核实", self.text("handoffs/overview.md"))
        self.assertIn("checkpoint-W2", self.text("progress_current.md"))
        self.assertEqual(read(self.plan)["tasks"][0]["state"], "active")

    def test_delegation_and_actual_participants_across_effort_change(self):
        plan = read(self.plan)
        t = plan["tasks"][0]
        t["delegation"] = dict(mode="autonomous", model="GLM 5.4", effort="high",
                               basis="W1/A00/verification-02 verified boundary cases",
                               instructions="choose endpoint strategy within original tolerances")
        self.plan.write_text(dump(plan), encoding="utf8")
        lead = ("--model", "Astra 6.3", "--effort", "ultra", "--participant", "advisor", "Other", "low")
        self.call("publish", self.plan, "--reason", "feedback", *lead)
        self.call("assign", self.plan, "W1", "A01", *lead)
        for name in ("plan.md", "plan_current.md", "handoffs/W1/A01/assignment.md"):
            self.assertIn("Astra 6.3 / ultra", self.text(name))
            self.assertIn("advisor Other / low", self.text(name))
            self.assertIn("W1/A00/verification-02", self.text(name))
        card = read(self.plan)["tasks"][0]["relay"]["card"]
        self.assertNotEqual(card, relay.board.digest(dict(relay.board.contract(
            plan, dict(t, delegation=dict(t["delegation"], mode="guided"))), attempt="A01")))
        check = ("check", self.plan, "W1", "A01", "--card", card)
        post = ("post", self.plan, "W1", "A01", "work", "--card", card, "--revision", "pending",
                "--summary", "endpoint results", "--next", "verify", "--details", "endpoint log")
        worker = ("--model", "GLM 5.4", "--effort", "high")
        self.assertEqual(json.loads(self.call(*check, *worker))["execution_mode"], "autonomous")
        self.assertEqual(json.loads(self.call(*check))["execution_mode"], "standard")
        self.call(*post, "--status", "progress", *worker, "--feedback", "negative step needs a case")
        self.assertIn("negative step needs a case", self.text("progress_current.md"))
        switched = ("--model", "GLM 5.4", "--effort", "medium")
        state = json.loads(self.call(*check, *switched))
        self.assertEqual((state["mode"], state["execution_mode"]), ("autonomous", "standard"))
        self.call(*post, "--status", "progress", *switched)
        self.call("sync", self.plan)
        view = self.text("progress_current.md")
        self.assertIn("实际参与者 · work GLM 5.4 / medium", view)
        self.assertIn("work-01.md) · work GLM 5.4 / high · negative step needs a case", view)
        self.call(*post, "--status", "ready", *switched, "--feedback", "new counterexample verified")
        self.assertIn("GLM 5.4 / high", self.text("progress.md"))
        self.assertNotIn("GLM 5.4 / high", self.text("progress_current.md"))
        for name in ("progress.md", "progress_current.md"):
            self.assertIn("GLM 5.4 / medium", self.text(name))
            self.assertIn("new counterexample verified", self.text(name))
        self.call("review", self.plan, "W1", "c3", *lead)
        self.call("post", self.plan, "W1", "A01", "verification", "--card", card, "--revision", "c3",
                  "--status", "passed", "--summary", "reproduced", "--next", "lead", "--details", "log",
                  "--model", "Verifier", "--effort", "high")
        info = json.loads(self.call("sync", self.plan))
        self.assertEqual(info["inbox"]["W1"]["participants"][0]["role"], "verification")
        self.assertIn("Verifier / high", self.text("handoffs/overview.md"))
        draft = plans.draft(self.root / "plans/v2.1.3-r1.json", self.root / "draft.json")
        self.assertNotIn("delegation", read(draft)["tasks"][0])
        self.call("publish", self.plan, "--reason", "feedback", "--model", "Other", ok=False)

    def test_legacy_plan_and_receipts_do_not_gain_false_attribution(self):
        snap = plans.freeze(self.plan, "legacy")
        record = read(snap)
        del record["participants"]
        snap.write_text(dump(record), encoding="utf8")
        self.call("publish", self.plan, "--reason", "legacy")
        self.assertEqual(self.text("plan_current.md"), rounds.HEADER + rounds.render(record))
        self.call("assign", self.plan, "W1", "A01")
        plan = read(self.plan)
        t = plan["tasks"][0]
        msg = dict(**relay.identity(plan, t), status="progress", revision="pending",
                   summary="legacy", next="continue")
        row = relay.parse(relay.render(msg, "old file"), relay.identity(plan, t), t)
        self.assertEqual(row["participants"], team.unknown("work"))
        for people in ([], team.unknown("lead"), [dict(role="work", model="x", effort="high\n")]):
            with self.assertRaises(ValueError):
                relay.post(self.root, plan, t, dict(msg, participants=people), "bad identity")
        for mode in ("standard", "guided"):
            d = dict(mode=mode, model="unknown", effort="unknown", basis="pilot", instructions="check units")
            team.validate_delegation(d)
            self.assertEqual(team.effective(dict(delegation=d), row["participants"][0]), mode)
        with self.assertRaises(ValueError):
            team.validate_delegation(dict(d, mode="autonomous"))

    def test_protect_project_and_reject_drift(self):
        original = self.root / "plan.md"
        original.write_bytes(b"native\r\n")
        self.assertIn("preserve", self.call("publish", self.plan, "--reason", "initial", ok=False))
        self.assertEqual(original.read_bytes(), b"native\r\n")
        original.rename(self.root / "original.md")
        p = read(self.plan)
        del p["tasks"][1]["estimate_s"]
        self.plan.write_text(dump(p), encoding="utf8")
        self.assertIn("estimate_s", self.call("publish", self.plan, "--reason", "initial", ok=False))
        p["tasks"][1]["estimate_s"] = 50
        self.plan.write_text(dump(p), encoding="utf8")
        self.begin()
        p = read(self.plan)
        p["tasks"][1]["estimate_s"] += 1
        self.plan.write_text(dump(p), encoding="utf8")
        self.assertIn("plan changed", self.call("assign", self.plan, "W2", "A01", ok=False))


if __name__ == "__main__":
    unittest.main()
