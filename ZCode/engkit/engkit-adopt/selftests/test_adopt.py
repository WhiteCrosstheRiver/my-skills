import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import adopt
import relay


class Adoption(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()

    def test_partial_project_and_resume(self):
        originals={"memory.md":"已有账本\n", "经验.md":"L-01 保留", "docs/lessons.md":"L-01 另一版",
                   "plan.json":'{"active": true}', "verification/history/v1/sample.bin":"raw",
                   "notes/old plan.md":"只读", "other/inputs.md":"keep"}
        for path,text in originals.items():
            p=self.root/path
            p.parent.mkdir(exist_ok=True,parents=True)
            p.write_bytes(text.encode())
        args=(self.root,"pilot",["features=other/inputs.md"])
        key, pages=adopt.prepare(*args)
        self.assertFalse((self.root/"adoption").exists())
        self.assertEqual(len(json.loads(pages["inventory.json"])["files"]),len(originals))
        folder=adopt.stage(self.root,key,pages)
        plan=adopt.read(folder/"plan.json")
        result,tasks=adopt.board.schedule(plan)
        self.assertEqual(len(result["wave"]),2)
        self.assertIn("AD-PILOT",result["waiting"])
        self.assertTrue(all(w.startswith("adoption/"+key+"/drafts/") for t in tasks.values() for w in t["writes"]))
        self.assertIn("经验.md",pages["catalog/lessons.md"])
        self.assertIn("docs/lessons.md",pages["catalog/lessons.md"])
        relay.assign(folder/"plan.json",plan,tasks["AD-MEMORY"],"A01")
        relay.sync(folder,plan)
        (folder/"adopt-plan.md").write_text("lead progress",encoding="utf8")
        again=adopt.stage(self.root,*adopt.prepare(*args))
        self.assertEqual(again,folder)
        self.assertEqual((folder/"adopt-plan.md").read_text(encoding="utf8"),"lead progress")
        self.assertEqual(adopt.read(folder/"plan.json"),plan)
        self.assertFalse(any(adopt.check(self.root,key).values()))
        for path,text in originals.items():
            self.assertEqual((self.root/path).read_bytes(),text.encode())

    def test_drift(self):
        p=self.root/"memory.md"
        p.write_text("first")
        key,pages=adopt.prepare(self.root,"pilot")
        folder=adopt.stage(self.root,key,pages)
        p.write_text("second")
        self.assertEqual(adopt.check(self.root,key)["changed"],["memory.md"])
        self.assertNotEqual(adopt.prepare(self.root,"pilot")[0],key)
        p.unlink()
        self.assertEqual(adopt.check(self.root,key)["removed"],["memory.md"])
        self.assertTrue((folder/"inventory.json").is_file())

    def test_empty_project_and_traversal(self):
        key,pages=adopt.prepare(self.root,"empty")
        self.assertEqual(adopt.board.schedule(json.loads(pages["plan.json"]))[0]["ready"],["AD-PILOT"])
        for value in ("lessons=../other", "memory=adoption/file", "unknown=test"):
            with self.assertRaises(ValueError):
                adopt.prepare(self.root,"empty",[value])
        folder=self.root/"adoption"/key
        folder.mkdir(parents=True)
        (folder/"plan.json").write_text("mine")
        with self.assertRaises(ValueError):
            adopt.stage(self.root,key,pages)
        self.assertEqual((folder/"plan.json").read_text(),"mine")
