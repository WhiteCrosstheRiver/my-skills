"""Build an offline evidence map. Use the read-only loopback viewer for large indexed maps."""
import argparse
import hashlib
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from urllib.parse import urlsplit, parse_qs

import blueprint
import evidence
from evidence import need
from resources import valid_name

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "atlas.html"
SIGN = "<!-- generated: engkit-atlas -->"
PAGE = 24
SCHEMA = """
CREATE TABLE nodes(id TEXT PRIMARY KEY, grp TEXT, title TEXT, state TEXT, summary TEXT, file TEXT) WITHOUT ROWID;
CREATE TABLE edges(src TEXT, dst TEXT, kind TEXT, PRIMARY KEY(src,dst,kind)) WITHOUT ROWID;
CREATE TABLE labels(id TEXT, lang TEXT, title TEXT, summary TEXT, PRIMARY KEY(id,lang)) WITHOUT ROWID;
CREATE TABLE sources(name TEXT PRIMARY KEY, body TEXT) WITHOUT ROWID;
"""


def insert(db, key, group, title, state, summary, source=""):
    need(isinstance(key, str) and re.fullmatch("[A-Za-z0-9_.-]{1,200}", key), "bad map ID")
    need(all(isinstance(s, str) for s in (group, title, state, summary, source)) and group and title,
         f"missing map fields for {key}")
    db.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?)", (key, group, title, state, summary, source))


def excerpt(db, root, name):
    if not name or db.execute("SELECT 1 FROM sources WHERE name=?", (name,)).fetchone():
        return
    path = root / blueprint.file_path(name)
    if path.suffix.lower() not in {".md", ".py", ".txt", ".json", ".cpp", ".h", ".f90", ".lean"}:
        return
    need(path.resolve() == path and path.is_file(), "unsafe source")
    with path.open("rb") as f:
        data = f.read(16385)
    body = data[:16384].decode("utf8", errors="replace")
    if len(data) > 16384:
        body += "\n… [16 KiB preview]"
    db.execute("INSERT INTO sources VALUES(?,?)", (name, body))


def lines(path):
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line, object_pairs_hook=evidence.unique)


def baseline(db, folder):
    for n in lines(folder / "claims.jsonl"):
        # Source locators from an import are labels only. Never read arbitrary files.
        state = "adopted" if n.get("basis") == "adopted" else "historical"
        if n.get("basis") not in ("adopted", "historical") or n.get("applicability", "in_scope") != "in_scope":
            state = "unverified"
        if n.get("check") == "failed":
            state = "failed"
        insert(db, n["id"], n["group"], n["title"], state, n["claim"], n.get("source", ""))
        labels(db, n["id"], n)
    for e in lines(folder / "edges.jsonl"):
        kind = e["kind"]
        need(kind in ("uses", "implements", "input", "calls", "checks", "environment"), "bad relationship")
        if e.get("confidence") != "confirmed":
            kind = "candidate"
        db.execute("INSERT INTO edges VALUES(?,?,?)", (e["from"], e["to"], kind))


def project(db, root, receipt, sources):
    v = root / "verification"
    for net in sorted(v.glob("*/network.json")):
        folder = net.parent
        if folder.name in ("history", "baselines", "blueprint", "map"):
            continue
        # Never publish a green feature if local observations or generated views are stale.
        report = evidence.run(folder)
        for node in report["network"]:
            key = node["id"]
            name = node.get("file", "")
            file = (folder / name).relative_to(root).as_posix() if name else ""
            state = "blocked" if node["blocked"] and node["state"] != "failed" else node["state"]
            prev = db.execute("SELECT grp,title,state,summary FROM nodes WHERE id=?", (key,)).fetchone()
            if prev:
                need(prev == (node["group"], node["title"], state, node["summary"]),
                     f"conflicting project ID {key}")
            else:
                insert(db, key, node["group"], node["title"], state, node["summary"], file)
            if sources:
                excerpt(db, root, file)
            db.executemany("INSERT OR IGNORE INTO edges VALUES(?,?,'needs')", [(d,key) for d in node["needs"]])
    if (v / "blueprint" / "blueprint.json").exists():
        plan, claims = blueprint.compile_spec(root)
        _, accepted = blueprint.compile_plan(root, receipt)
        remaining = {}
        for k in blueprint.TopologicalSorter({k: n["needs"] for k,n in claims.items()}).static_order():
            n = claims[k]
            remaining[k] = (any(remaining[p] for p in n["needs"])
                            or not all(j in accepted for j in n["checks"]))
            state = "pending" if remaining[k] else ("adopted" if n["basis"] == "adopted" else "reused")
            name = f"verification/blueprint/claims/{k}.json"
            insert(db, "BP."+k, "验收蓝图", n["title"], state,
                   n["statement"] + " " + n["scope"] + " " + n["source"], name)
            if sources:
                excerpt(db, root, name)
            for parent in n["needs"]:
                db.execute("INSERT INTO edges VALUES(?,?,'needs')", ("BP."+parent, "BP."+k))
            if db.execute("SELECT 1 FROM nodes WHERE id=?", (k,)).fetchone():
                db.execute("INSERT INTO edges VALUES(?,?,'uses')", (k, "BP."+k))
        for t in plan["tasks"]:
            name = "verification/blueprint/blueprint.json"
            key = "JOB."+t["id"]
            insert(db, key, "验收任务", t["goal"], "reused" if t["id"] in accepted else "pending",
                   f"{t['name']} · {t['ncore']} CPU · {t['ngpus']} GPU · " + ", ".join(t["cases"]), name)
            if sources:
                excerpt(db, root, name)
            db.executemany("INSERT INTO edges VALUES(?,?,'checks')",
                           [(key,"BP."+k) for k in plan["coverage"]["checks"][t["id"]]])



FAN = 12
WINDOW = 12


def labels(db, key, values):
    for lang in ("zh", "en"):
        if lang in values:
            row = values[lang]
            need(isinstance(row, list) and len(row) == 2 and all(isinstance(x, str) and x for x in row),
                 f"invalid translation for {key}")
            db.execute("INSERT INTO labels VALUES(?,?,?,?)", (key, lang, *row))


def hierarchy(db):
    """Each edge contributes once, at the lowest level separating its two modules."""
    db.executescript("""
    CREATE TABLE modules AS SELECT grp, row_number() OVER (ORDER BY grp)-1 AS i, count(*) AS n,
      sum(state IN ('failed','blocked','pending','unverified')) AS bad
      FROM nodes GROUP BY grp;
    CREATE UNIQUE INDEX module_name ON modules(grp);
    CREATE UNIQUE INDEX module_index ON modules(i);
    CREATE TABLE flows(step INTEGER, base INTEGER, a INTEGER, b INTEGER, n INTEGER, strong INTEGER,
      PRIMARY KEY(step,base,a,b)) WITHOUT ROWID;
    """)
    amount = db.execute("SELECT count(*) FROM modules").fetchone()[0]
    need(amount, "empty map")
    step = 1
    if amount > 1:
        db.execute("""CREATE TEMP TABLE links AS
           SELECT x.i AS a,y.i AS b,count(*) AS n,sum(e.kind IN ('needs','checks')) AS strong
           FROM edges e JOIN nodes u ON u.id=e.src JOIN nodes v ON v.id=e.dst
           JOIN modules x ON x.grp=u.grp JOIN modules y ON y.grp=v.grp
           WHERE u.grp!=v.grp GROUP BY x.i,y.i""")
        while True:
            db.execute("""INSERT INTO flows SELECT ?, (a/?)*?, (a/?)*?, (b/?)*?, sum(n), sum(strong)
              FROM links WHERE a/?=b/? AND a/?!=b/? GROUP BY a/?,b/?""",
              (step, step*FAN, step*FAN, step, step, step, step, step*FAN, step*FAN, step, step, step, step))
            if step * FAN >= amount:
                break
            step *= FAN
    return amount, step


def tile(db, step, base):
    need(1 <= step <= 10**12 and 0 <= base <= 10**12 and base % (step*FAN) == 0, "bad tile")
    groups = db.execute("""SELECT min(grp),sum(n),sum(bad),min(i),count(*)
                       FROM modules WHERE i>=? AND i<? GROUP BY i/? ORDER BY min(i)""",
                        (base, base + step*FAN, step)).fetchall()
    pairs = db.execute("SELECT a,b,n,strong FROM flows WHERE step=? AND base=?", (step,base)).fetchall()
    return dict(groups=groups, pairs=pairs, step=step, base=base)


def translated(db, rows, lang):
    if not lang or not rows:
        return rows
    marks = ",".join("?" for _ in rows)
    names = {k:(t,s) for k,t,s in db.execute(
        f"SELECT id,title,summary FROM labels WHERE lang=? AND id IN ({marks})", [lang]+[r[0] for r in rows])}
    return [(k,g,names[k][0],state,names[k][1],*rest) if k in names else (k,g,t,state,s,*rest)
            for k,g,t,state,s,*rest in rows]


def build(root, output, imported=None, receipt=None, sources=False, indexed=False, translations=None, focus=None):
    root = root.resolve(strict=True)
    output = output.absolute()
    need(output.resolve() == output, "linked map output")
    output.mkdir(exist_ok=True, parents=True)
    target = output / "index.html"
    need(not target.is_symlink() and (not target.exists() or
         target.read_text(encoding="utf8").startswith(SIGN)), "refusing to overwrite personal page")
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        store = Path(tmp) / "atlas.sqlite"
        db = sqlite3.connect(store)
        try:
            db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-65536;" + SCHEMA)
            if imported:
                baseline(db, imported)
            else:
                project(db, root, receipt, sources)
            db.executescript("CREATE INDEX by_group ON nodes(grp,id); CREATE INDEX reverse ON edges(dst,src,kind);")
            missing = db.execute("""SELECT e.src,e.dst FROM edges e LEFT JOIN nodes a ON e.src=a.id
                                  LEFT JOIN nodes b ON e.dst=b.id WHERE a.id IS NULL OR b.id IS NULL LIMIT 1""").fetchone()
            need(not missing, f"unknown edge endpoints {missing}")
            langs = blueprint.read(translations) if translations else {}
            for code, values in langs.get("nodes", {}).items():
                need(db.execute("SELECT 1 FROM nodes WHERE id=?", (code,)).fetchone(), f"unknown translation ID {code}")
                labels(db, code, values)
            group_count, step = hierarchy(db)
            for g, tr in langs.get("groups", {}).items():
                need(db.execute("SELECT 1 FROM modules WHERE grp=?", (g,)).fetchone() and isinstance(tr, dict)
                     and all(k in ("zh","en") and isinstance(s,str) for k,s in tr.items()), f"bad group label {g}")
            total, issues = db.execute("SELECT sum(n),sum(bad) FROM modules").fetchone()
            count = db.execute("SELECT count(*) FROM edges").fetchone()[0]
            primary = db.execute("SELECT id FROM nodes WHERE id=?", (focus or "F-001",)).fetchone()
            need(not focus or primary, "unknown focus ID")
            key = primary[0] if primary else db.execute("SELECT id FROM nodes ORDER BY id LIMIT 1").fetchone()[0]
            home = db.execute("SELECT i FROM modules JOIN nodes USING(grp) WHERE id=?", (key,)).fetchone()[0]
            db.commit()
            large = indexed or total > 12000 or count > 60000 or store.stat().st_size > 8000000
            info = dict(total=total, count=count, groupCount=group_count, issues=issues,
                        key=key, home=home, indexed=large, top=tile(db,step,0), fan=FAN, window=WINDOW,
                        page=PAGE, imported=bool(imported), receipt=receipt, hasSources=bool(sources and not imported),
                        archive=(output.parent/"index.html").is_file(), groupNames=langs.get("groups", {}),
                        title=langs.get("title", {}))
            if not large:
                tiles = {}
                while step > 1:
                    step //= FAN
                    for base in range(0, group_count, FAN*step):
                        tiles[f"{step}/{base}"] = tile(db,step,base)
                info.update(layout=langs.get("layout", {}), legend=langs.get("legend", []),
                            kinds=langs.get("kinds", {}), tiles=tiles, labels=db.execute("SELECT * FROM labels").fetchall(),
                            nodes=db.execute("SELECT * FROM nodes ORDER BY id").fetchall(),
                            edges=db.execute("SELECT * FROM edges ORDER BY src,dst").fetchall(),
                            sources=dict(db.execute("SELECT * FROM sources")))
        finally:
            db.close()
        if large:
            with store.open("rb") as f:
                h = hashlib.sha256()
                for block in iter(lambda: f.read(1048576), b""):
                    h.update(block)
            name = "atlas-" + h.hexdigest()[:20] + ".sqlite"
            info["database"] = name
            store.replace(output / name)
        payload = json.dumps(info, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        page = Path(tmp) / "index.html"
        html = TEMPLATE.read_text(encoding="utf8")
        for tag, ext in (("STYLE","css"),("APP","js")):
            html = html.replace("%%" + tag + "%%", TEMPLATE.with_suffix("." + ext).read_text(encoding="utf8"))
        page.write_text(html.replace("%%MAP%%", payload), encoding="utf8")
        page.replace(target)
    return {k: info[k] for k in ("total", "count", "indexed")}


def query(db, args):
    mode, key = args.get("op"), args.get("key", "")
    offset = max(0, min(int(args.get("offset", 0)), 100000000))
    lang = args.get("lang")
    if mode == "tile":
        return tile(db, int(key), offset)
    if mode == "position":
        return db.execute("SELECT count(*) FROM nodes WHERE grp=? AND id<?", (key,args.get("group",""))).fetchone()[0]
    if mode == "locate":
        return db.execute("SELECT i FROM modules WHERE grp=?", (key,)).fetchone()
    if mode == "window":
        rows = db.execute("SELECT * FROM nodes WHERE grp=? ORDER BY id LIMIT ? OFFSET ?",
                          (key, WINDOW+1, offset)).fetchall()
        ids = [r[0] for r in rows[:WINDOW]]
        links = []
        if ids:
            marks = ",".join("?" for _ in ids)
            links = db.execute(f"SELECT * FROM edges WHERE src IN ({marks}) AND dst IN ({marks})", ids+ids).fetchall()
        return dict(rows=translated(db,rows,lang), edges=links)
    if mode == "get":
        rows = db.execute("SELECT * FROM nodes WHERE id=?", (key,)).fetchall()
        return translated(db,rows,lang)[0] if rows else None
    if mode == "route":
        # Walk backward to avoid enumerating unrelated consumers of a shared input.
        goal = args.get("group", "")
        need(goal and key, "missing route endpoint")
        queue = deque([goal])
        link = {goal: None}
        while queue and key not in link:
            cur = queue.popleft()
            for (parent,) in db.execute("SELECT src FROM edges WHERE dst=? ORDER BY src", (cur,)):
                if parent not in link:
                    link[parent] = cur
                    queue.append(parent)
                    if parent == key:
                        break
        if key not in link:
            return []
        chain = []
        while key is not None:
            chain.append(key)
            key = link[key]
        return dict(ids=chain[:20], length=len(chain)) if args.get("compact") else chain
    if mode == "source":
        row = db.execute("SELECT body FROM sources WHERE name=?", (key,)).fetchone()
        return row[0] if row else None
    if mode in ("up","down","parents","children"):
        a,b = ("src","dst") if mode in ("up","parents") else ("dst","src")
        if mode in ("up","down"):
            sql = f"""WITH RECURSIVE reach(id) AS (SELECT ? UNION SELECT e.{a} FROM edges e JOIN reach r
            ON e.{b}=r.id) SELECT n.*, '' FROM reach r JOIN nodes n ON r.id=n.id WHERE n.id!=?"""
            params = [key,key]
        else:
            sql = f"SELECT n.*,e.kind FROM edges e JOIN nodes n ON n.id=e.{a} WHERE e.{b}=?"
            params = [key]
    elif mode == "search":
        where, params = [], []
        if args.get("group"):
            where.append("n.grp=?")
            params.append(args["group"])
        if args.get("issues") == "1":
            where.append("n.state IN ('failed','blocked','unverified','pending')")
        if key:
            # Exact identifiers use the primary key. Keyword results are paginated.
            if db.execute("SELECT 1 FROM nodes WHERE id=?", (key,)).fetchone():
                where.append("n.id=?")
                params.append(key)
            else:
                where.append("""(instr(lower(n.id||' '||n.title||' '||n.file||' '||n.summary||' '||n.grp),lower(?))>0
                     OR n.id IN (SELECT id FROM labels WHERE instr(lower(title||' '||summary),lower(?))>0))""")
                params.extend([key,key])
        sql = "SELECT n.*, '' FROM nodes n" + (" WHERE " + " AND ".join(where) if where else "")
    else:
        raise ValueError("invalid request")
    rows = db.execute(sql+" ORDER BY n.id LIMIT ? OFFSET ?", params+[PAGE+1,offset]).fetchall()
    return translated(db, rows, lang)


def serve(output, port):
    page = (output / "index.html").read_text(encoding="utf8")
    need(page.startswith(SIGN), "not an EngKit map")
    info = json.loads(page.split('<script type="application/json" id="payload">',1)[1].split("</script>",1)[0])
    dbfile = info.get("database")
    need(dbfile and re.fullmatch(r"atlas-[a-f0-9]{20}\.sqlite",dbfile), "small maps open directly in a browser")
    path = output.resolve() / dbfile
    need(path.resolve() == path and path.is_file(), "missing local index")
    address = f"127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            req = urlsplit(self.path)
            if (self.headers.get("Host") != address or self.headers.get("Sec-Fetch-Site", "none")
                    not in ("same-origin","none")):
                return self.send_error(403)
            if req.path in ("/", "/index.html"):
                content, mime = page, "text/html"
            elif req.path == "/query":
                try:
                    params = {k:v[0] for k,v in parse_qs(req.query).items()}
                    db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
                    try:
                        content = json.dumps(query(db,params), ensure_ascii=False)
                    finally:
                        db.close()
                    mime = "application/json"
                except (ValueError, sqlite3.Error):
                    return self.send_error(400)
            else:
                return self.send_error(404)
            data = content.encode("utf8")
            self.send_response(200)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1",port), Handler) as server:
        print("http://"+address+"/",flush=True)
        server.serve_forever()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    make = sub.add_parser("build")
    make.add_argument("root", type=Path)
    make.add_argument("--output", type=Path)
    group = make.add_mutually_exclusive_group()
    group.add_argument("--baseline", type=Path, help="directory containing claims.jsonl and edges.jsonl")
    group.add_argument("--receipt")
    make.add_argument("--sources", action="store_true", help="include local text excerpts in private map")
    make.add_argument("--indexed", action="store_true")
    make.add_argument("--translations", type=Path, help="reviewed bilingual map labels")
    make.add_argument("--focus", help="entry ID for the home control")
    viewer = sub.add_parser("serve")
    viewer.add_argument("output", type=Path)
    viewer.add_argument("--port", type=int, default=8462)
    args = cli.parse_args()
    if args.action == "serve":
        serve(args.output,args.port)
    else:
        print(build(args.root, args.output or (args.root/"verification"/"map"),
                    args.baseline, args.receipt, args.sources, args.indexed, args.translations, args.focus))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        sys.exit(f"atlas: {exc}")
