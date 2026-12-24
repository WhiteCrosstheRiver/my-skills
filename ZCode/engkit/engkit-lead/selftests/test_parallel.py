import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board
import plans
import run_job


class Parallel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "plan.json"
        self.p = plans.load(SCRIPTS.parent / "assets" / "parallel.json")
        self.a, self.b, self.c, *rest = self.p["tasks"]

    def test_schedule_and_versions(self):
        result, tasks = board.schedule(self.p)
        self.assertEqual(result["wave"], ["W1", "R", "W2"])
        f = result["forecast"]
        self.assertEqual(f["slots_s"]["V1"][0], f["slots_s"]["V2"][0])
        self.assertEqual((f["elapsed_s"], f["serial_s"]), (82, 128))
        self.a["state"] = "active"
        self.path.write_text(json.dumps(self.p), encoding="utf8")
        snap = plans.freeze(self.path, "initial")
        with self.assertRaises(FileExistsError):
            plans.freeze(self.path, "duplicate")
        other = plans.load(plans.draft(snap, self.root / "draft.json"))
        self.assertEqual(other["tasks"][0]["state"], "todo")
        self.assertNotEqual(board.contract(self.p, self.a), board.contract(other, self.a))
        self.p["roadmap"]["version"] = "2.x"
        with self.assertRaises(ValueError):
            board.schedule(self.p)

    def test_independent_jobs_released_without_global_barrier(self):
        self.a["estimate_s"] = 2
        self.c["estimate_s"] = 45
        forecast = board.schedule(self.p)[0]["forecast"]
        self.assertEqual(forecast["slots_s"]["V1"][0], 12)
        self.a["exclusive"] = True
        self.a["state"] = self.b["state"] = "active"
        with self.assertRaises(ValueError):
            board.schedule(self.p)

    def test_real_overlap_and_one_failure(self):
        self.a["state"] = self.b["state"] = "active"
        self.path.write_text(json.dumps(self.p), encoding="utf8")
        # Both processes must observe the peer before either one can finish.
        source = """import sys,time,pathlib
a,b,exitcode=sys.argv[1:]
pathlib.Path(a).touch()
stop=time.monotonic()+5
while not pathlib.Path(b).exists():
    if time.monotonic()>stop: sys.exit(9)
    time.sleep(0.01)
sys.exit(int(exitcode))"""
        def cmd(a,b,status):
            return [sys.executable, "-B", "-c", source, str(self.root/a), str(self.root/b), status]
        prior = run_job.affinity()
        result = run_job.execute_batch(self.path, [("W1","first",cmd("a","b","0")),
                                                   ("W2","second",cmd("b","a","7"))])
        self.assertEqual(result, 7)
        self.assertEqual(prior, run_job.affinity())
        a,b = [plans.load(self.root/"runs"/f"{k}.json") for k in ("first","second")]
        self.assertTrue(set(a["cpu_ids"]).isdisjoint(b["cpu_ids"]))
        self.assertEqual([a["exit"], b["exit"]], [0, 7])
        memory = (self.root/"memory.md").read_text(encoding="utf8")
        self.assertEqual(memory.count("[JSON]"), 2)
        self.assertFalse((self.root/".compute.lock").exists())

    def test_preflight_all_before_any_commands(self):
        self.a["state"] = self.b["state"] = "active"
        self.path.write_text(json.dumps(self.p), encoding="utf8")
        with patch.object(run_job.subprocess, "Popen") as launch:
            for second in [("V2","other",["cmd"]), ("W2","SAME",["cmd"])]:
                with self.assertRaises(ValueError):
                    run_job.execute_batch(self.path, [("W1","same",["cmd"]),second])
            launch.assert_not_called()
