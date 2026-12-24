"""End-to-end obligation, receipt and cache checks. All real runs use an isolated copy."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import blueprint as bp
import relay


class Blueprint(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.v = self.root / "verification"
        for part in ("blueprint", "F-001"):
            shutil.copytree(SKILL / "example" / "verification" / part, self.v / part)
        self.base = self.v / "blueprint"
        self.plan, _ = bp.compile_plan(self.root)
        self.a, self.b = self.plan["tasks"]

    def run_checks(self):
        for task in self.plan["tasks"]:
            task["state"] = "review"
        bp.exclusive_write(self.root / "plan.json", self.plan)
        script = SKILL.parent / "engkit-lead" / "scripts" / "run_job.py"
        cmd = [sys.executable, "-B", "verification/blueprint/check.py"]
        subprocess.run([sys.executable, "-B", str(script), "--batch", "plan.json",
                        "V-GRID", "run1", "--", *cmd, ":::", "V-ERROR", "run2", *cmd],
                       cwd=self.root, check=True)
        for i, task in enumerate(self.plan["tasks"], 1):
            task.update(state="done", proof=dict(
                revision=task["acceptance"], run=bp.read(self.root / "runs" / f"run{i}.json"),
                results=[dict(kind="command", status="pass", exit=0, evidence=task["writes"][0])]))

    def test_coverage_and_incremental(self):
        self.assertEqual(len(self.plan["tasks"]), 2)
        self.assertEqual(len(self.plan["coverage"]["checks"]["V-ERROR"]), 2)
        self.run_checks()
        receipt = bp.seal(self.root, self.plan)
        again, _ = bp.compile_plan(self.root, receipt)
        self.assertEqual(again["tasks"], [])
        bp.seal(self.root, again)
        with (self.v / "F-001" / "reference.py").open("a", encoding="utf8") as f:
            f.write("\n# changed\n")
        changed, _ = bp.compile_plan(self.root, receipt)
        self.assertEqual([t["id"] for t in changed["tasks"]], ["V-ERROR"])
        self.assertEqual(changed["coverage"]["reused"], ["V-GRID"])
        with self.assertRaises(ValueError):
            bp.seal(self.root, again)
        with (self.v / "F-001" / "candidate.py").open("a", encoding="utf8") as f:
            f.write("\n# touches both routes\n")
        self.assertEqual(len(bp.compile_plan(self.root, receipt)[0]["tasks"]), 2)

    def test_missing_failed_duplicate_and_stale_output(self):
        self.run_checks()
        source = self.base / "accuracy.json"
        for kind in ("skip", "duplicate", "fail", "old"):
            data = bp.read(source) if kind == "skip" else json.loads(original)
            original = json.dumps(data)
            if kind == "skip":
                data["rows"].pop()
            elif kind == "duplicate":
                data["rows"].append(data["rows"][0])
            elif kind == "fail":
                data["rows"][0]["passed"] = False
            else:
                data["run_id"] = "stale"
            source.write_text(json.dumps(data), encoding="utf8")
            with self.assertRaises(ValueError):
                bp.seal(self.root, self.plan)

        events = [bp.read(p) for p in (self.v / "failures").glob("*/event.json")]
        self.assertEqual(len(events), 4)
        kinds = {kind for event in events for kind, _ in event["issues"]}
        self.assertTrue({"missing", "duplicate", "failed", "stale"} <= kinds)
        self.assertFalse((self.base / "receipts").exists())

    def test_actual_nonzero_exit_keeps_raw_values_before_seal(self):
        source = self.v / "F-001/candidate.py"
        text = source.read_text(encoding="utf8")
        source.write_text(text.replace("return repr(u)", 'return "5.01" if t == "0" else repr(u)'), encoding="utf8")
        self.plan, _ = bp.compile_plan(self.root)
        self.plan["tasks"][1]["state"] = "review"
        bp.exclusive_write(self.root / "plan.json", self.plan)
        script = SKILL.parent / "engkit-lead" / "scripts" / "run_job.py"
        rc = subprocess.run([sys.executable, "-B", str(script), "plan.json", "V-ERROR", "bad-01",
                             "--", sys.executable, "-B", "verification/blueprint/check.py"], cwd=self.root)
        self.assertNotEqual(rc.returncode, 0)
        event = bp.read(next((self.v / "failures").glob("*/event.json")))
        self.assertIn(["over_limit", "S01"], event["issues"])
        row = next(iter(event["reports"].values()))["rows"][0]
        self.assertEqual((row["actual"], row["unit"]), ("5.01", "V"))
        self.assertEqual(event["run"]["exit"], 1)
        self.assertFalse((self.base / "receipts").exists())
        self.assertEqual(relay.sync(self.root, self.plan)["recurring"], 0)
        # A second actual failure, then a clean rerun. Keep both original files.
        output = self.base / "accuracy.json"
        output.rename(self.base / "bad-01.json")
        again = subprocess.run([sys.executable, "-B", str(script), "plan.json", "V-ERROR", "bad-02",
                                "--", sys.executable, "-B", "verification/blueprint/check.py"], cwd=self.root)
        self.assertEqual(again.returncode, 1)
        self.assertEqual(relay.sync(self.root, self.plan)["recurring"], 1)
        output.rename(self.base / "bad-02.json")
        source.write_text(text, encoding="utf8")
        (self.root / "plan.json").rename(self.root / "failed-plan.json")
        self.plan, _ = bp.compile_plan(self.root)
        self.run_checks()
        bp.seal(self.root, self.plan)
        self.assertEqual(relay.sync(self.root, self.plan)["recurring"], 1)
        self.assertIn("S01", (self.root / "lessons.md").read_text(encoding="utf8"))
        self.assertEqual(len(list((self.v / "failures").glob("*/event.json"))), 2)

    def test_cannot_prune_mandatory_tasks(self):
        self.plan["tasks"].pop()
        with self.assertRaises(ValueError):
            bp.seal(self.root, self.plan)
        path = self.base / "claims" / "M-01.json"
        premise = bp.read(path)
        premise["needs"] = ["F-001"]
        path.write_text(json.dumps(premise), encoding="utf8")
        with self.assertRaises(ValueError):
            bp.compile_plan(self.root)
