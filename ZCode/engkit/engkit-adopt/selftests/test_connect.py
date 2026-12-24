"""Exercise the same no-argument adoption path a bare skill invocation uses."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote
import re

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
import adopt


class OneClick(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.orig={"MEMORY.md":"active ledger", "经验.md":"L-05", "诊断.md":"open D-02",
                   "plan.md":"native work", "progress.md":"old", "relay/backlog.yaml":"blocked",
                   "tools/blueprint/acceptance.yaml":"locked", "tools/blueprint/ledger.jsonl":"initial"}
        for path,text in self.orig.items():
            self.put(path,text)

    def put(self,name,body):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(body,encoding="utf8")
        return path

    def cli(self,*args):
        out=subprocess.run([sys.executable,"-B","-X","utf8",str(SCRIPTS/"adopt.py"),*args],
                           cwd=self.root,capture_output=True,text=True,encoding="utf8")
        self.assertEqual(out.returncode,0,out.stderr)
        return out.stdout

    def preview(self):
        path="engine/tests/scratch/task1/adopt_preview/"
        key,pages=adopt.prepare(self.root,"active milestone",["runs=progress.md"])
        self.put(path+key+"/inventory.json",pages["inventory.json"])
        rows=[dict(id=k,group="core",title=k,claim=k,basis="historical",
                   check="passed" if k=="A" else "failed") for k in "AB"]
        self.put(path+"baseline/claims.jsonl","".join(json.dumps(row)+"\n" for row in rows))
        self.put(path+"baseline/edges.jsonl",'{"from":"A","to":"B","kind":"uses","confidence":"confirmed"}\n')
        self.put(path+"baseline/impact.json","{}")
        self.put(path+"baseline/run.py","raise SystemExit('never execute')")
        return self.root/path

    def test_bare_apply_creates_a_checked_handoff_without_git(self):
        info=json.loads(self.cli("apply"))
        folder=self.root/"adoption"/info["batch"]
        self.assertTrue((self.root/info["entry"]).is_file())
        self.assertTrue((self.root/info["map"]).is_file())
        self.assertTrue((folder/"handoffs/overview.md").is_file())
        self.assertEqual(info["assets"],len(self.orig))
        self.assertEqual(info["graph_kind"],"资产目录关系")
        self.assertEqual(info["acceptance"],"not_run")
        self.assertEqual(adopt.board.schedule(adopt.read(folder/"plan.json"))[0]["done"],["AD-INDEX"])
        for p in (self.root/"adoption").rglob("*.md"):
            for url in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf8")):
                self.assertTrue((p.parent/unquote(url)).is_file(),(p,url))
        for name,body in self.orig.items():
            self.assertEqual((self.root/name).read_text(encoding="utf8"),body)
        self.assertEqual(info,json.loads(self.cli("apply",".")))

    def test_repeat_connection_keeps_original_contributors(self):
        first=json.loads(self.cli("apply","--model","Lead One","--effort","ultra"))
        second=json.loads(self.cli("apply","--model","Lead Two","--effort","high"))
        self.assertEqual(first["report"],second["report"])
        self.assertEqual(second["participants"][0]["model"],"Lead One")
        self.assertEqual(second["current_participants"][0]["model"],"Lead Two")
        self.assertIn("Lead One / ultra",(self.root/first["report"]).read_text(encoding="utf8"))
        self.assertIn("Lead Two / high",(self.root/second["entry"]).read_text(encoding="utf8"))

    def test_recover_one_matching_preview_then_resume_without_scratch(self):
        preview=self.preview()
        self.put("progress.md","new")
        result=json.loads(self.cli("apply"))
        self.assertEqual(result["graph"],dict(total=2,count=1,indexed=False))
        self.assertEqual(result["scope"],"active milestone")
        self.assertEqual(result["changes"]["changed"],["progress.md"])
        view=(self.root/result["report"]).parent
        self.assertIn('"failed"',(view/"baseline/claims.jsonl").read_text(encoding="utf8"))
        self.assertFalse((view/"baseline/run.py").exists())
        preview.rename(self.root/"unavailable")
        self.assertEqual(result,json.loads(self.cli("apply")))
        self.put("诊断.md","new note")
        later=json.loads(self.cli("apply"))
        self.assertEqual(result["batch"],later["batch"])
        self.assertNotEqual(result["report"],later["report"])
        self.assertEqual(later["changes"]["changed"],["诊断.md"])
        self.assertTrue((self.root/result["map"]).exists())

    def test_existing_plan_and_manual_sections_survive(self):
        key,pages=adopt.prepare(self.root,"keep")
        folder=adopt.stage(self.root,key,pages)
        (folder/"adopt-plan.md").write_text("do not reset")
        (folder/"memory.md").write_text("live notes")
        first=adopt.connect(self.root)
        self.assertEqual(first["batch"],key)
        self.assertIn("live notes",(folder/"memory.md").read_text(encoding="utf8"))
        self.assertEqual((folder/"adopt-plan.md").read_text(),"do not reset")
        self.assertEqual(adopt.read(folder/"plan.json"),json.loads(pages["plan.json"]))

    def test_preview_mode_has_no_side_effects_and_unrelated_preview_is_ignored(self):
        self.preview()
        self.put("MEMORY.md","different project")
        self.put("plan.md","different project")
        self.cli("plan",".","--scope","test")
        self.assertFalse((self.root/"adoption").exists())
        result=adopt.connect(self.root)
        self.assertEqual(result["origin"],"catalog")

    def test_no_external_paths_and_no_publishing_on_bad_graph(self):
        with self.assertRaises(ValueError):
            adopt.connect(self.root,preview="../private")
        self.put("data/claims.jsonl","{}\n")
        self.put("data/edges.jsonl","")
        with self.assertRaises((ValueError,KeyError)):
            adopt.connect(self.root,preview="data")
        self.assertFalse((self.root/"adoption/current.md").exists())
        self.assertFalse(list((self.root/"adoption").glob("A-*")))
