"""Run locally using the Python standard library and throwaway copies."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
EXAMPLE = SKILL / "example" / "verification" / "F-001"
sys.path.insert(0, str(SKILL / "scripts"))
import evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve() / "project"
        self.root = self.project / "verification" / "F-001"
        shutil.copytree(EXAMPLE, self.root)
        shutil.copytree(SKILL / "example" / "runs", self.project / "runs")
        self.file = self.root / "observations.json"
        self.data = json.loads(self.file.read_text(encoding="utf8"))

    def save(self):
        self.file.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf8")

    def test_replay_original_implementations(self):
        before = self.data["rows"]
        plan = json.loads((SKILL / "example" / "plan.json").read_text(encoding="utf8"))
        task = plan["tasks"][0]
        task.update(state="active")
        task.pop("proof", None)
        plan["tasks"] = [task]
        (self.project / "plan.json").write_text(json.dumps(plan), encoding="utf8")
        launcher = SKILL.parent / "engkit-lead" / "scripts" / "run_job.py"
        subprocess.run([sys.executable, "-B", str(launcher), "plan.json", "T0", "replay", "--",
                        sys.executable, "-B", "verification/F-001/run.py"], cwd=self.project, check=True)
        result = evidence.run(self.root, render=True)
        self.assertTrue(result["passed"])
        self.assertEqual(json.loads(self.file.read_text(encoding="utf8"))["rows"], before)
        self.assertEqual(result["rows"][result["worst"]]["label"], "5 s")
        self.assertEqual(evidence.run(self.root), result)

    def test_boundary_zero_relative_and_negative_input(self):
        for a, b, absolute, relative, ok in [
            ("0", "0", "0", "0", True), ("0", "1e-9", "0", "1", False),
            ("0", "1e-6", "1e-6", "0", True), ("-2", "-2.3", "0.1", "0.1", True),
            ("-2", "-2.300000000000000000000000000000001", "0.1", "0.1", False)]:
            self.assertIs(evidence.compare(a, b, absolute, relative)[-1], ok)

    def test_invalid_numbers(self):
        for bad in ("NaN", "Infinity", "1e999", "0x09", 1, True, None, ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evidence.compare("1", bad, "0", "1")
        with self.assertRaises(ValueError):
            evidence.compare("1", "1", "-0.001", "0")

    def test_deleted_or_duplicate_sample(self):
        last = self.data["rows"].pop()
        self.save()
        with self.assertRaises(ValueError):
            evidence.run(self.root, render=True)
        last["id"] = self.data["rows"][0]["id"]
        self.data["rows"].append(last)
        self.save()
        with self.assertRaises(ValueError):
            evidence.run(self.root, render=True)

    def test_changed_source_and_unit(self):
        (self.root / "candidate.py").write_text("changed", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "materials"):
            evidence.evaluate(self.root)
        self.data["unit"] = "mV"
        self.save()
        with self.assertRaisesRegex(ValueError, "unit"):
            evidence.evaluate(self.root)

    def test_outlier_fails_and_old_reports_are_rejected(self):
        self.data["rows"][0]["candidate"] = "5.01"
        self.save()
        with self.assertRaisesRegex(ValueError, "stale"):
            evidence.run(self.root)
        self.assertFalse(evidence.run(self.root, render=True)["passed"])
        self.assertFalse(evidence.run(self.root)["passed"])
        proc = subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "evidence.py"), "."],
                              cwd=self.root, capture_output=True)
        self.assertEqual(proc.returncode, 1)

    def test_non_script_report_and_no_overwrite(self):
        self.data["environment"] = "</script><script>alert(0)</script>"
        self.save()
        evidence.run(self.root, render=True)
        page = self.root / "index.html"
        self.assertNotIn(self.data["environment"], page.read_text(encoding="utf8"))
        page.write_text("manual notes", encoding="utf8")
        with self.assertRaises(ValueError):
            evidence.run(self.root, render=True)
        self.assertEqual(page.read_text(encoding="utf8"), "manual notes")

    def test_missing_or_mismatched_resources(self):
        self.data["process"]["ncore"] = 4
        self.save()
        with self.assertRaisesRegex(ValueError, "process"):
            evidence.evaluate(self.root)
        self.data["process"].update(ncore=1, cpu_ids=[17])
        self.save()
        with self.assertRaisesRegex(ValueError, "ledger"):
            evidence.evaluate(self.root)

    def test_network_rejects_cycle_missing_node_and_duplicate(self):
        nodes = json.loads((self.root / "network.json").read_text(encoding="utf8"))["nodes"]
        for deps in [["unknown"], ["F-001"]]:
            nodes[0]["needs"] = deps
            (self.root / "network.json").write_text(json.dumps({"nodes": nodes}), encoding="utf8")
            with self.assertRaises(ValueError):
                evidence.evaluate(self.root)
        nodes[0]["needs"] = []
        (self.root / "network.json").write_text(json.dumps({"nodes": nodes + [nodes[0]]}), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evidence.evaluate(self.root)

    def test_dependency_failure_reaches_current_feature(self):
        path = self.root / "network.json"
        data = json.loads(path.read_text(encoding="utf8"))
        data["nodes"][0]["state"] = "failed"
        path.write_text(json.dumps(data), encoding="utf8")
        report = evidence.evaluate(self.root)
        self.assertTrue(next(n for n in report["network"] if n["id"] == "F-001")["blocked"])

    def test_no_traversal_or_duplicate_keys(self):
        with self.assertRaises(ValueError):
            evidence.contents(self.root, "../outside")
        self.file.write_text('{"id":"F-001","id":"F-999"}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evidence.evaluate(self.root)


if __name__ == "__main__":
    unittest.main()
