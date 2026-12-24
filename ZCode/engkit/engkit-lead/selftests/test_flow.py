"""Offline checks. All write operations use disposable projects."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
SAMPLE = SKILL / "assets" / "plan.json"
sys.path.insert(0, str(SCRIPTS))
import board
import profiles


def sample():
    return json.loads(SAMPLE.read_text(encoding="utf8"))


def fixture_run(plan):
    task = dict(plan["tasks"][0], kind="compute")
    return dict(task="T1", name="solver-baseline", run_id="fixture", state="finished",
                job_group="solver", job_name="engkit-work-solver-c2g0-solver-baseline-fixture",
                contract=board.digest(board.contract(plan, task)),
                host=dict(kind="local", reserve_cores=4, reserved_cpu_ids=[2, 3, 4, 5],
                          ip="192.0.2.10", hostname="fixture", cwd="/demo", storage_root="/demo"),
                ncore=2, ngpus=0, cpu_ids=[0, 1], gpu_ids=[], wall_s=1, exit=0)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = sample()
        self.a, self.b, self.c = self.plan["tasks"]
        self.a["kind"] = "inspection"

    def result(self):
        return board.schedule(self.plan)[0]

    def test_wave_and_dependency(self):
        self.assertEqual(self.result()["wave"], ["T1", "T3"])
        self.assertEqual(self.result()["waiting"]["T2"]["needs"], ["T1"])
        self.a.update(state="blocked", reason="D-001")
        self.assertEqual(self.result()["ready"], ["T3"])
        self.assertEqual(self.result()["blocked"], {"T1": "D-001"})

    def test_proof_for_each_check(self):
        self.a.update(state="done", proof={"revision": "abc", "results": []})
        with self.assertRaises(ValueError):
            self.result()
        self.a["kind"] = "compute"
        self.a["proof"]["run"] = fixture_run(self.plan)
        self.a["proof"]["results"].append({"kind": "test", "status": "pass", "exit": 0,
                                          "ran": 3, "skipped": 0, "evidence": "3 passed"})
        self.assertEqual(self.result()["ready"], ["T2", "T3"])

    def test_false_green_or_unverified_evidence(self):
        result = {"kind": "test", "status": "pass", "exit": 0, "ran": 3,
                  "skipped": 0, "evidence": "run log"}
        self.a.update(state="done", kind="compute")
        for change in [{"exit": 1}, {"ran": 0}, {"ran": True}, {"skipped": 1},
                       {"status": "unknown"}, {"evidence": ""}, {"kind": "unknown"}]:
            self.a["proof"] = {"revision": "abc", "run": fixture_run(self.plan), "results": [{**result, **change}]}
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.result()
        self.a["proof"]["results"] = [dict(result, skipped=1, skip_reason="unrelated GPU case")]
        self.assertIn("T2", self.result()["ready"])

    def test_inspections_and_command_evidence(self):
        self.a["checks"] = ["review inventory", "build project"]
        self.a.update(state="done", kind="compute", proof={"revision": "abc", "run": fixture_run(self.plan), "results": [
            {"kind": "inspection", "status": "pass", "evidence": "all three consumers checked"},
            {"kind": "command", "status": "pass", "exit": 0, "evidence": "build log"},
        ]})
        self.assertIn("T2", self.result()["ready"])

    def test_active_and_review_reserve_paths(self):
        self.c["reads"].append("SRC")
        self.assertEqual(self.result()["wave"], ["T1"])
        for state in ["active", "review"]:
            self.a["state"] = state
            self.assertEqual(self.result()["waiting"]["T3"]["conflicts"], ["T1"])
        self.c["state"] = "active"
        with self.assertRaises(ValueError):
            self.result()

    def test_write_conflict_and_unmet_dependencies(self):
        self.c["writes"].append("src/solver.py")
        self.assertEqual(self.result()["wave"], ["T1"])
        self.b["state"] = "active"
        with self.assertRaises(ValueError):
            self.result()

    def test_audit_holds_dependency_but_not_unrelated_work(self):
        self.a.update(state="audit", audit_question="Accept the new baseline?",
                      proof={"revision": "r1", "results": [
                          {"kind": "inspection", "status": "pass", "evidence": "before/after"}]})
        pending = self.result()
        self.assertEqual(pending["ready"], ["T3"])
        self.assertEqual(pending["waiting"]["T2"]["needs"], ["T1"])
        self.c["reads"].append("src/solver.py")
        self.assertEqual(self.result()["waiting"]["T3"]["conflicts"], ["T1"])
        self.a["state"] = "done"
        with self.assertRaises(ValueError):
            self.result()
        self.a["approval"] = {"by": "fixture", "source": "test-only", "time": "2026-12-20T01:00:00Z",
                              "decision": "approved", "review_id": pending["audit"]["T1"]["review_id"]}
        self.assertIn("T2", self.result()["ready"])
        self.a["proof"]["revision"] = "r2"
        with self.assertRaises(ValueError):
            self.result()
        self.a["proof"]["revision"] = "r1"
        self.a["checks"] = ["new threshold"]
        with self.assertRaises(ValueError):
            self.result()

    def test_handoff_contains_only_current_contract(self):
        self.a["internal"] = "private evaluation"
        packet = board.contract(self.plan, self.a)
        packet["attempt"] = "A01"
        card = board.handoff(packet)
        self.assertNotIn("private evaluation", card)
        self.assertIn(self.a["checks"][0], card)
        self.assertNotIn(self.b["goal"], card)
        self.assertIn(board.digest(packet), card)
        packet["attempt"] = "A02"
        self.assertNotIn(board.digest(packet), card)

    def test_invalid_graph(self):
        for dependencies in [["T2"], ["T1"], ["missing"]]:
            self.a["needs"] = dependencies
            with self.assertRaises(ValueError):
                self.result()
        self.a["needs"] = []
        self.b["id"] = "T1"
        with self.assertRaises(ValueError):
            self.result()

    def test_unsafe_paths(self):
        for name in ["../a", "x//a", ".", "C:/other", "x/.git/HEAD", "*.py", "/a", "a\\b"]:
            self.a["writes"] = [name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.result()


class LocalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "临时项目 with spaces"
        self.repo.mkdir()
        self.snap = self.base / "before.json"

    def cli(self, name, *args, success=True):
        run = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / (name + ".py")), *args],
                             cwd=self.repo, capture_output=True, encoding="utf8")
        self.assertEqual(run.returncode == 0, success, run.stdout + run.stderr)
        return run.stdout

    def test_profiles_preview_install_refuse_overwrite(self):
        model = "example:plan/small"
        args = ["--model", model, "--project", self.repo]
        self.cli("profiles", *args)
        root = self.repo / ".zcode" / "agents"
        self.assertFalse(root.exists())
        self.cli("profiles", *args, "--write")
        self.assertEqual({p.name for p in root.iterdir()}, set(profiles.render(model)))
        worker = root / "engkit-worker.md"
        worker.write_text("user version", encoding="utf8")
        self.cli("profiles", *args, "--write", success=False)
        self.assertEqual(worker.read_text(encoding="utf8"), "user version")
        for invalid in ["inherit", "foo/", "custom:wrong/form", "m/x\ntools: Bash"]:
            with self.assertRaises(ValueError):
                profiles.render(invalid)

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                        "user.email=fixture@example.invalid", "-c",
                                        "core.hooksPath=.disabled-hooks", "-c", "commit.gpgsign=false",
                                        *args], cwd=self.repo, stderr=subprocess.PIPE)

    def write(self, name, value):
        target = self.repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding="utf8")

    def project(self):
        self.git("init", "-q")
        self.write("src/solver.py", "version = 1\n")
        self.write("原有.txt", "v1\n")
        self.write(".gitignore", "cache/\n")
        self.git("add", "--", "src/solver.py", "原有.txt", ".gitignore")
        self.git("commit", "-qm", "fixture")

    def audit(self, *args, success=True):
        return json.loads(self.cli("scope", self.snap, *args, success=success))

    def test_candidate_and_changed_after_check(self):
        self.project()
        self.write("原有.txt", "staged\n")
        self.git("add", "--", "原有.txt")
        self.write("原有.txt", "unstaged\n")
        self.write("用户草稿", "draft")
        initial = self.git("diff", "--cached")
        card = json.loads(self.cli("board", SAMPLE, "--card", "T1", "--snapshot", self.snap))
        self.assertEqual(card["baseline"]["head"], self.git("rev-parse", "HEAD").decode().strip())
        self.write("src/solver.py", "version = 2\n")
        self.write("tests/test_solver.py", "pass\n")
        report = self.audit()
        self.assertEqual(report["changed"], card["task"]["writes"])
        self.assertTrue(self.audit("--expect", report["fingerprint"])["ok"])
        self.write("src/solver.py", "version = 3\n")
        self.assertIn("candidate", self.audit("--expect", report["fingerprint"], success=False)["issues"])
        self.assertEqual(self.git("diff", "--cached"), initial)

    def test_extra_files_and_preexisting_changes(self):
        self.project()
        self.write("原有.txt", "local\n")
        self.write("草稿", "v1")
        self.cli("scope", self.snap, "--begin", "src/solver.py")
        self.write("原有.txt", "other\n")
        self.write("草稿", "v2")
        self.write("extra", "wrong\n")
        issues = self.audit(success=False)["issues"]
        self.assertEqual(set(issues["preexisting"]), {"原有.txt", "草稿"})
        self.assertIn("extra", issues["outside"])

    def test_staging_and_commits_detected(self):
        self.project()
        self.cli("scope", self.snap, "--begin", "src/solver.py")
        self.write("src/solver.py", "changed\n")
        self.git("add", "--", "src/solver.py")
        self.assertIn("index", self.audit(success=False)["issues"])
        self.git("commit", "-qm", "candidate")
        self.assertIn("head", self.audit(success=False)["issues"])

    def test_reject_dirty_ignored_occupied_and_in_tree_snapshot(self):
        self.project()
        self.write("原有.txt", "dirty\n")
        for name in ["原有.txt", "cache/secret", ".git/config"]:
            self.cli("scope", self.snap, "--begin", name, success=False)
            self.assertFalse(self.snap.exists())
        self.cli("scope", self.repo / "state.json", "--begin", success=False)
        self.cli("board", SAMPLE, "--card", "T2", "--snapshot", self.snap, success=False)
        self.assertFalse(self.snap.exists())
        self.cli("scope", self.snap, "--begin")
        self.cli("scope", self.snap, "--begin", "src/solver.py", success=False)
        self.assertEqual(json.loads(self.snap.read_text(encoding="utf8"))["writes"], [])


if __name__ == "__main__":
    unittest.main()
