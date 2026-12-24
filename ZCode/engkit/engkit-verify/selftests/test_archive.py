"""Archive replay, adverse evidence, integrity and non-destructive rollback."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import archive
import evidence


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.root = self.project / "verification"
        self.folder = self.root / "F-001"
        self.history = self.root / "history"
        shutil.copytree(SKILL / "example" / "verification" / "F-001", self.folder)
        shutil.copytree(SKILL / "example" / "runs", self.project / "runs")
        self.args = dict(reason="fixture </script>", actor="selftest")

    def save(self, version):
        return archive.update(self.folder, "record", version=version, **self.args)

    def test_history_and_non_destructive_rollback(self):
        first = self.save("v1.0")
        self.assertEqual(first["status"], "supported")
        data = self.folder / "observations.json"
        obs = json.loads(data.read_text(encoding="utf8"))
        obs["rows"][0]["candidate"] = "6"
        data.write_text(json.dumps(obs), encoding="utf8")
        evidence.run(self.folder, True)
        second = self.save("v2.0")
        self.assertEqual((second["status"], second["failed"]), ("refuted", ["S01"]))
        event = archive.update(self.folder, "rollback", target=first["id"], **self.args)
        self.assertEqual((event["version"], event["prior"]), ("v1.0", second["id"]))
        self.assertFalse(evidence.run(self.folder)["passed"])
        self.assertEqual(archive.update(self.root, "rebuild")["events"], 3)
        self.assertNotIn("fixture </script>", (self.root / "index.html").read_text(encoding="utf8"))

    def test_integrity_check_before_rollback(self):
        item = self.save("v1")
        with self.assertRaises(ValueError):
            archive.update(self.folder, "rollback", target="../invalid", **self.args)
        (self.history / item["id"] / "snapshot" / "extra").write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "changed"):
            archive.update(self.folder, "rollback", target=item["id"], **self.args)
        self.assertEqual(len(archive.events(self.history)), 1)

    def test_event_tampering(self):
        item = self.save("v1")
        record = self.history / item["id"] / "event.json"
        record.write_text(record.read_text(encoding="utf8").replace("selftest", "amended"), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "differs"):
            archive.update(self.root, "check")

    def test_upstream_unknown_is_not_a_refutation(self):
        path = self.folder / "network.json"
        network = json.loads(path.read_text(encoding="utf8"))
        network["nodes"][0]["state"] = "pending"
        path.write_text(json.dumps(network), encoding="utf8")
        evidence.run(self.folder, True)
        item = self.save("v2.1")
        self.assertEqual((item["status"], item["blockers"]), ("blocked", ["P-01"]))

    def test_do_not_overwrite_a_personal_index_or_accept_stale_files(self):
        page = self.root / "index.html"
        page.write_text("mine", encoding="utf8")
        with self.assertRaises(ValueError):
            self.save("v1")
        self.assertEqual(page.read_text(), "mine")
        page.unlink()
        (self.folder / "index.html").write_text("stale", encoding="utf8")
        with self.assertRaises(ValueError):
            self.save("v1")
        self.assertEqual(archive.events(self.history), [])
