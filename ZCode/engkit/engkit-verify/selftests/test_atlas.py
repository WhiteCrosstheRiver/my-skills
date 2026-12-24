import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL / "scripts"))
import atlas


class Maps(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.out = self.root / "map"

    def test_indexed_project_and_lazy_source(self):
        summary = atlas.build(SKILL / "example", self.out, indexed=True, sources=True)
        self.assertTrue(summary["indexed"])
        db = sqlite3.connect(next(self.out.glob("atlas-*.sqlite")))
        self.addCleanup(db.close)
        node = atlas.query(db, dict(op="get",key="B-02"))
        self.assertIn("def voltage",atlas.query(db, dict(op="source",key=node[-1])))
        self.assertIsNone(atlas.query(db, dict(op="source",key="../plan.json")))
        upstream = {r[0] for r in atlas.query(db,dict(op="up",key="F-001"))}
        self.assertTrue({"P-01","P-02","B-02","A-02"} <= upstream)
        self.assertEqual(atlas.query(db,dict(op="route",key="A-01",group="F-001")),
                         ["A-01","A-02","F-001"])
        self.assertEqual(atlas.query(db,dict(op="get",key="BP.F-001"))[3],"pending")
        self.assertEqual(atlas.query(db,dict(op="get",key="BP.M-01"))[3],"adopted")

    def test_baseline_cycles_are_readable_not_proof(self):
        records = [dict(id=i, group="A", title="</script>", claim="import",
                        source="../source.py", basis="historical") for i in "ab"]
        edges = [{"from":i, "to":j, "kind":"calls"} for i,j in ("ab","ba")]
        for name,rows in [("claims",records),("edges",edges)]:
            (self.root/(name+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")
        atlas.build(self.root,self.out,self.root,sources=True)
        page = self.out / "index.html"
        before = page.read_text(encoding="utf8")
        self.assertNotIn('"</script>"',before)
        atlas.build(self.root,self.out,self.root,indexed=True)
        db=sqlite3.connect(next(self.out.glob("atlas-*.sqlite")))
        self.addCleanup(db.close)
        self.assertEqual([r[0] for r in atlas.query(db,dict(op="up",key="a"))],["b"])
        self.assertEqual(atlas.query(db,dict(op="parents",key="a"))[0][-1],"candidate")
        self.assertFalse(atlas.query(db,dict(op="source",key="../source.py")))
        with (self.root/"edges.jsonl").open("a", encoding="utf8") as f:
            f.write('{"from":"a","to":"unknown","kind":"uses"}')
        with self.assertRaisesRegex(ValueError,"unknown edge"):
            atlas.build(self.root,self.out,self.root)

    def test_aggregated_flows_keep_every_cross_group_edge(self):
        records=[dict(id=f"n{i:03}",group=f"g{i:03}",title="条目",claim="原文",basis="historical",
                      en=[f"Postulate {i}","Sample"]) for i in range(151)]
        # More than 1,024 group pairs, including links across both partition boundaries.
        edges=[{"from":f"n{i:03}","to":f"n{j:03}","kind":"uses","confidence":"confirmed"}
               for i in range(151) for j in range(i+1,min(i+12,151))]
        for name,rows in [("claims",records),("edges",edges)]:
            (self.root/(name+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")
        atlas.build(self.root,self.out,self.root,indexed=True,focus="n150")
        db=sqlite3.connect(next(self.out.glob("atlas-*.sqlite")))
        self.addCleanup(db.close)
        def walk(step,base):
            block=atlas.query(db,dict(op="tile",key=str(step),offset=base))
            self.assertLessEqual(len(block["groups"]),12)
            value=sum(row[2] for row in block["pairs"])
            if step>1:
                value+=sum(walk(step//12,g[3]) for g in block["groups"])
            return value
        self.assertEqual(walk(144,0),len(edges))
        self.assertEqual(atlas.query(db,dict(op="get",key="n150",lang="en"))[2],"Postulate 150")
        self.assertEqual(atlas.query(db,dict(op="search",key="Postulate 150"))[0][0],"n150")
        page=atlas.query(db,dict(op="window",key="g150",lang="zh"))
        self.assertEqual(page["rows"][0][2],"条目")
        self.assertNotIn("Postulate 150",(self.out/"index.html").read_text(encoding="utf8"))

    def test_module_page_includes_only_rendered_edges(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(atlas.SCHEMA)
        for i in range(30):
            atlas.insert(db,f"N{i:02}","one","entry","historical","summary")
            if i:
                db.execute("INSERT INTO edges VALUES(?,?,'needs')",(f"N{i-1:02}",f"N{i:02}"))
        self.assertEqual(atlas.query(db,dict(op="position",key="one",group="N28")),28)
        page=atlas.query(db,dict(op="window",key="one",offset=12))
        self.assertEqual(len(page["rows"]),13)
        self.assertEqual(len(page["edges"]),11)
        route=atlas.query(db,dict(op="route",key="N00",group="N29",compact="1"))
        self.assertEqual((route["length"],len(route["ids"])),(30,20))

    def test_protect_existing_site(self):
        self.out.mkdir()
        page=self.out/"index.html"
        page.write_text("personal",encoding="utf8")
        with self.assertRaises(ValueError):
            atlas.build(SKILL/"example",self.out)
        self.assertEqual(page.read_text(encoding="utf8"),"personal")
