"""Local CPU-only tests. GPU assignments use synthetic masks only."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board
import run_job
import hosts
from resources import verify_ledger


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((SCRIPTS.parent / "assets" / "plan.json").read_text(encoding="utf8"))
        self.a, self.b, self.c = self.plan["tasks"]
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "plan.json"

    def test_missing_allocation_and_wrong_types(self):
        for key in ("name", "ncore", "ngpus"):
            value = self.a.pop(key)
            with self.assertRaises(ValueError):
                board.schedule(self.plan)
            self.a[key] = value
        for field, value in [("ncore", 0), ("ncore", True), ("ngpus", -1), ("ncore", 5),
                             ("name", "../invalid"), ("ngpus", 1)]:
            old = self.a[field]
            self.a[field] = value
            with self.assertRaises(ValueError):
                board.schedule(self.plan)
            self.a[field] = old

    @patch.object(hosts, "physical_groups", return_value=[[i, i+6] for i in range(6)])
    @patch.object(hosts, "addresses", return_value=["192.0.2.10"])
    @patch.object(hosts.socket, "gethostname", return_value="srv")
    def test_host_budget_and_remote_opt_in(self, *_):
        cpus = list(range(12))
        local, allowed = hosts.resolve(hosts.LOCAL, cpus, self.root)
        self.assertEqual(allowed, [4, 5, 10, 11])
        self.assertEqual(local["reserve_cores"], 4)
        remote = dict(kind="remote", hostname="srv", ip="192.0.2.10")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                hosts.resolve(remote, cpus, self.root)
            os.environ["ENGKIT_REMOTE_HOST"] = "srv"
            self.assertEqual(hosts.resolve(remote, cpus, self.root)[1], cpus)
            for invalid in (dict(kind="remote"), dict(remote, ip="192.0.2.9"),
                            dict(remote, hostname="other"), dict(kind="test")):
                with self.assertRaises(ValueError):
                    hosts.resolve(invalid, cpus, self.root)
        self.plan["host"] = remote
        self.assertIn(remote["ip"], board.handoff(dict(board.contract(self.plan, self.a), attempt="A01")))

    def test_small_local_host_refuses_oversubscription(self):
        with patch.object(hosts, "physical_groups", return_value=[[0], [1], [2], [3]]):
            with self.assertRaisesRegex(ValueError, "four physical"):
                hosts.resolve(hosts.LOCAL, list(range(4)), self.root)

    def test_cpus_across_wave_and_active(self):
        self.plan["pool"]["ncore"] = 2
        self.assertEqual(board.schedule(self.plan)[0]["wave"], ["T1"])
        self.a["state"] = "active"
        result = board.schedule(self.plan)[0]
        self.assertEqual(result["available"]["ncore"], 0)
        self.assertIn("resources", result["waiting"]["T3"])
        self.c["state"] = "review"
        with self.assertRaises(ValueError):
            board.schedule(self.plan)

    def test_gpu_ordinal_conflict(self):
        self.plan["pool"].update(ngpus=2, gpu_ids=[2, 3])
        for task in (self.a, self.c):
            task.update(kind="compute", ngpus=1, gpu_ids=[2])
        self.assertEqual(board.schedule(self.plan)[0]["wave"], ["T1"])
        self.c["gpu_ids"] = [3]
        self.assertEqual(board.schedule(self.plan)[0]["wave"], ["T1", "T3"])
        self.c["gpu_ids"] = [4]
        with self.assertRaises(ValueError):
            board.schedule(self.plan)

    def test_mask_is_not_widened(self):
        with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "2"}, clear=True):
            self.a.update(ngpus=1, gpu_ids=[1])
            with self.assertRaises(ValueError):
                run_job.environment(self.a, "test", [1, 2])
            self.a.update(gpu_ids=[2])
            self.assertEqual(run_job.environment(self.a, "test", [1, 2])["CUDA_VISIBLE_DEVICES"], "2")

    def launch(self, run_id, text):
        self.a.update(ncore=1, state="active")
        self.file.write_text(json.dumps(self.plan), encoding="utf8")
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "run_job.py"), str(self.file),
                               "T1", run_id, "--", sys.executable, "-B", "-c", text],
                              cwd=self.root, capture_output=True, encoding="utf8")

    def test_real_affinity_and_immutable_history(self):
        code = ("import sys, os, json;sys.path.insert(0," + repr(str(SCRIPTS)) + ");"
                "from run_job import affinity;print(json.dumps([affinity(),os.environ['OMP_NUM_THREADS'],"
                "os.environ['CUDA_VISIBLE_DEVICES']]))")
        proc = self.launch("cpu01", code)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = self.root / "runs" / "cpu01.json"
        run = json.loads(record.read_text(encoding="utf8"))
        self.assertEqual(json.loads(proc.stdout), [run["cpu_ids"], "1", ""])
        self.assertEqual(len(run["cpu_ids"]), 1)
        h = run["host"]
        self.assertEqual((h["kind"], h["reserve_cores"]), ("local", 4))
        self.assertFalse(set(h["reserved_cpu_ids"]) & set(run["cpu_ids"]))
        memory = (self.root / "memory.md").read_text(encoding="utf8")
        for expected in (h["ip"], h["hostname"], str(self.root)):
            self.assertIn(expected, memory)
        self.assertEqual(memory.count(hosts.START), 1)
        self.assertIn("solver-baseline | 1 | 0", (self.root / "memory.md").read_text(encoding="utf8"))
        self.assertNotEqual(self.launch("cpu01", "pass").returncode, 0)
        self.assertEqual(run, json.loads(record.read_text(encoding="utf8")))
        self.a.update(state="done", proof={"run": run})
        verify_ledger(self.plan, self.root)
        run["wall_s"] = 10
        with self.assertRaises(ValueError):
            verify_ledger(self.plan, self.root)

    def test_memory_must_agree_with_job_record(self):
        self.assertEqual(self.launch("cpu02", "pass").returncode, 0)
        file = self.root / "memory.md"
        original = file.read_text(encoding="utf8")
        run = json.loads((self.root / "runs" / "cpu02.json").read_text(encoding="utf8"))
        self.a.update(state="done", proof={"run": run})
        for broken in ["# Missing", original + original, original.replace("| 1 | 0 |", "| 8 | 0 |")]:
            file.write_text(broken, encoding="utf8")
            with self.assertRaisesRegex(ValueError, "memory.md"):
                verify_ledger(self.plan, self.root)

    def test_lock_and_failed_job(self):
        lock = self.root / ".compute.lock"
        lock.write_text("another process", encoding="utf8")
        self.assertNotEqual(self.launch("locked", "pass").returncode, 0)
        self.assertFalse((self.root / "runs" / "locked.json").exists())
        self.assertEqual(lock.read_text(encoding="utf8"), "another process")
        lock.unlink()
        self.assertEqual(self.launch("failed", "raise SystemExit(7)").returncode, 7)
        self.assertFalse(lock.exists())
        failed = json.loads((self.root / "runs" / "failed.json").read_text(encoding="utf8"))
        self.assertEqual((failed["state"], failed["exit"]), ("failed", 7))
