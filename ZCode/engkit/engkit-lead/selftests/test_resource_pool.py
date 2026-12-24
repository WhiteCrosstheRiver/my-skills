"""Cooperating launchers in different projects. No hardware GPU or remote server needed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

LEAD = Path(__file__).resolve().parents[1]
SCRIPTS = LEAD / "scripts"
sys.path.insert(0, str(SCRIPTS))
from resource_pool import Pool
from resources import job_name, verify_run


class CrossSession(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, ENGKIT_RESOURCE_DIR=str(self.root / "registry"))
        env.start()
        self.addCleanup(env.stop)
        self.host = dict(hostname="test-host", kind="local", reserved_cpu_ids=[0, 1, 2, 3])
        self.pool = Pool(self.host, list(range(8)))
        self.task = dict(id="W1", name="scf", ncore=2, ngpus=1, gpu_ids=[0])
        self.budget = dict(ncore=8, ngpus=2, gpu_ids=[0, 1])

    def test_gpu_exclusion_and_atomic_batch(self):
        first, = self.pool.claim("fasp", [(self.task, "crs01")])
        self.assertEqual(first["job_name"], "engkit-work-fasp-c2g1-scf-crs01")
        self.assertEqual(first["cpu_ids"], [4, 5])
        other = Pool(self.host, list(range(4, 12)))
        status = other.status(self.budget)
        self.assertEqual(status["free_planned_gpu_ids"], [1])
        smaller = dict(self.task, id="W2", gpu_ids=[1])
        with self.assertRaisesRegex(ValueError, "busy GPUs.*engkit-work-fasp"):
            other.claim("abacus", [(smaller, "a"), (self.task, "b")])
        self.assertEqual(len(other.status(self.budget)["jobs"]), 1)
        with self.assertRaisesRegex(ValueError, "duplicate active job"):
            other.claim("fasp", [(self.task, "crs01")])
        with self.assertRaisesRegex(ValueError, "duplicate active job"):
            other.claim("fasp", [(dict(smaller, ncore=1), "crs01")])
        with self.assertRaisesRegex(ValueError, "exclusive job"):
            other.claim("other", [(dict(smaller, exclusive=True), "x")])
        with self.assertRaisesRegex(ValueError, "still alive"):
            other.release(first["reservation_id"], stale=True)
        second, = other.claim("abacus", [(smaller, "a")])
        self.assertEqual(second["peer_jobs"], [first["job_name"]])
        self.assertEqual(second["cpu_ids"], [6, 7])
        self.pool.release(first["reservation_id"])
        self.assertEqual(self.pool.status(self.budget)["free_planned_gpu_ids"], [0])
        other.release(second["reservation_id"])
        exclusive, = other.claim("other", [(dict(smaller, exclusive=True), "x")])
        self.assertTrue(self.pool.status(self.budget)["held"])
        with self.assertRaisesRegex(ValueError, "exclusive reservation"):
            self.pool.claim("fasp", [(self.task, "crs02")])
        other.release(exclusive["reservation_id"])

    def test_server_can_use_entire_allocation_but_not_mix_host_modes(self):
        server = Pool(dict(self.host, kind="remote", reserved_cpu_ids=[]), list(range(8)))
        full = dict(self.task, ncore=8)
        first, = self.pool.claim("office", [(self.task, "one")])
        with self.assertRaisesRegex(ValueError, "host policy"):
            server.claim("server", [(full, "all")])
        self.pool.release(first["reservation_id"])
        job, = server.claim("server", [(full, "all")])
        self.assertEqual(job["cpu_ids"], list(range(8)))
        self.assertEqual(server.status(self.budget)["available_ncore"], 0)
        server.release(job["reservation_id"])

    def test_abandoned_reservation_is_not_freed_by_age(self):
        slot, = self.pool.claim("office", [(self.task, "one")])
        self.pool.started(slot["reservation_id"], 555)
        with patch("resource_pool.alive", side_effect=lambda pid: pid == 555):
            with self.assertRaisesRegex(ValueError, "still alive"):
                self.pool.release(slot["reservation_id"], stale=True)
            self.assertEqual(self.pool.status(self.budget)["available_ncore"], 2)
        with patch("resource_pool.alive", return_value=False):
            self.pool.release(slot["reservation_id"], stale=True)
        self.assertFalse(self.pool.status(self.budget)["jobs"])

    def plan(self, group, **changes):
        base = self.root / group
        base.mkdir()
        plan = json.loads((LEAD / "assets/plan.json").read_text(encoding="utf8"))
        plan["job_group"] = group
        plan["tasks"][0].update(ncore=1, state="active", **changes)
        path = base / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf8")
        return path

    def cli(self, *args):
        return [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "run_job.py"), *map(str, args)]

    def status(self, path):
        return json.loads(subprocess.check_output(self.cli("--status", path), encoding="utf8"))

    def test_two_real_runners_read_each_other_and_release(self):
        paths = [self.plan("fasp"), self.plan("abacus")]
        code = """import os,json,time,pathlib
meta=json.loads(os.environ["ENGINEERING_RUN"])
assert os.environ["ENGKIT_JOB_NAME"] == meta["job_name"]
pathlib.Path("ready").write_text(meta["job_name"])
deadline=time.monotonic()+20
while not pathlib.Path("../stop").exists():
    if time.monotonic()>deadline: raise SystemExit(9)
    time.sleep(0.03)
"""
        processes = []
        try:
            for path in paths:
                processes.append(subprocess.Popen(self.cli(path, "T1", "demo", "--", sys.executable,
                                                            "-B", "-c", code), cwd=path.parent))
            deadline = time.monotonic() + 12
            while not all((p.parent/"ready").is_file() for p in paths):
                self.assertTrue(all(p.poll() is None for p in processes) and time.monotonic() < deadline)
                time.sleep(0.03)
            status = self.status(paths[0])
            # A child can execute before its launcher obtains the short lock to publish its PID.
            # Its reservation must already be visible and remain unchanged through that update.
            reserved = {row["reservation_id"]: row["cpu_ids"] for row in status["jobs"]}
            self.assertEqual(len(reserved), 2)
            while any("pid" not in row for row in status["jobs"]):
                self.assertLess(time.monotonic(), deadline, status)
                time.sleep(0.05)
                status = self.status(paths[0])
                self.assertEqual(reserved, {row["reservation_id"]: row["cpu_ids"] for row in status["jobs"]})
            roster = json.loads(subprocess.check_output(self.cli("--status"), encoding="utf8"))
            self.assertFalse(roster["pool_idle"])
            self.assertEqual(roster["jobs"], status["jobs"])
            rows = status["jobs"]
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r["launcher_alive"] and r["child_alive"] for r in rows), rows)
            self.assertEqual(len({r["cpu_ids"][0] for r in rows}), 2)
            for r in rows:
                self.assertNotIn(r["cpu_ids"][0], status["host"]["reserved_cpu_ids"])
            blocked = self.plan("bench", exclusive=True)
            result = subprocess.run(self.cli(blocked, "T1", "blocked", "--", sys.executable, "-B", "-c",
                                             "raise SystemExit(42)"), capture_output=True, encoding="utf8")
            self.assertIn("engkit-work-fasp", result.stderr)
            self.assertIn("engkit-work-abacus", result.stderr)
            self.assertFalse((blocked.parent/"runs/blocked.json").exists())
        finally:
            (self.root/"stop").touch()
            for process in processes:
                process.wait(timeout=25)
        self.assertTrue(self.status(paths[1])["pool_idle"])
        runs = []
        for path, process in zip(paths, processes):
            self.assertEqual(process.returncode, 0)
            name = subprocess.check_output(self.cli("--job-name", path, "T1", "demo"), encoding="utf8").strip()
            run = json.loads((path.parent/"runs/demo.json").read_text(encoding="utf8"))
            runs.append(run)
            self.assertEqual(run["job_name"], name)
            self.assertEqual((path.parent/"ready").read_text(), name)
            self.assertIn(name, (path.parent/"memory.md").read_text(encoding="utf8"))
            task = json.loads(path.read_text(encoding="utf8"))["tasks"][0]
            verify_run(task, run)
            with self.assertRaisesRegex(ValueError, "job name"):
                verify_run(task, dict(run, job_name=name.replace("c1g0", "c2g0")))
        self.assertEqual(sorted(len(r["peer_jobs"]) for r in runs), [0, 1])

    def test_preflight_and_launch_failure_do_not_leak_slots(self):
        path = self.plan("solver")
        failed = subprocess.run(self.cli(path, "T1", "bad", "--", str(self.root/"does-not-exist")))
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse(self.status(path)["jobs"])
        long = job_name("a"*80, dict(self.task, name="b"*80), "r"*80)
        self.assertIn("-c2g1-", long)
        self.assertLessEqual(len(long), 120)
