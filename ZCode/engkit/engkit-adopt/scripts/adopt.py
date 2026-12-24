"""Connect existing project records to EngKit. Preview only when requested."""
import argparse
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path
import re
import stat
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engkit-lead/scripts"))
import board
import team
from board import require
from journal import dump, local, plain, read, write, section, writer

# Key names are destinations in the proposed layout, never automatic rename instructions.
ALIASES = {
    "memory": ("memory", "memories", "记忆", "项目记忆", "handover", "context"),
    "lessons": ("lessons", "experience", "lessons-learned", "经验", "经验总结"),
    "diagnostics": ("diagnostics", "diagnosis", "issues", "诊断"),
    "architecture": ("architecture", "design", "架构", "设计"),
    "features": ("features", "requirements", "功能", "需求"),
    "plan": ("plan", "roadmap", "计划"),
    "policy": ("agents", "claude", "readme", "contributing"),
}
ROOTS = {"verification": "evidence", "runs": "runs", "handoffs": "handoffs", "plans": "plan",
         "tests": "tests", "验证": "evidence", "交接": "handoffs"}
DOCS = {"docs", "doc", "docs-legacy", "notes", "memory", "文档", "知识库"}
HINTS = {
    "memory": "保留接班顺序、现行约束、活动作业、主机与所有资源账目",
    "lessons": "保留 L 编号、反例、适用范围和原始复验证据，区分经验与猜测",
    "diagnostics": "保留未结事项、失败样本、建议与已解决历史",
    "architecture": "保留模块边界、接口、单位、版本与设计理由",
    "features": "保留功能编号、支持范围、阈值及用户决定",
    "plan": "保留原计划、依赖、审计和运行状态，避免重新派发",
    "evidence": "沿用可信前提并追溯出处，保留旧版图、反例与验证快照",
    "policy": "沿用现行项目约定，登记冲突与有效范围",
    "tests": "保留原测试入口、使用者行为与预期输出",
    "runs": "保留运行号、资源配置及证据位置",
    "handoffs": "保留派工指纹、候选版本、回执与未完成工作",
    "other": "由 Lead 识别用途，保留原位置和引用",
}


def fingerprint(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def linked(path):
    return path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400


def inventory(root, extra):
    files, skipped = {}, []
    def add(path, kind=None):
        name = path.relative_to(root).as_posix()
        if linked(path):
            skipped.append(name)
            return
        if path.is_dir():
            if path.name.casefold() in (".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"):
                return
            for child in path.iterdir():
                add(child, kind)
            return
        if not stat.S_ISREG(path.stat().st_mode):
            skipped.append(name)
            return
        if not kind:
            if path.suffix.casefold() not in (".md", ".json", ".rst", ".txt", ".mdx"):
                return
            stem = path.stem.casefold().replace("_", "-")
            kind = next((key for key, names in ALIASES.items() if stem in names), None)
            if not kind and (path.parent == root or path.suffix.casefold() == ".json"):
                return
        files[name] = dict(path=name, kind=kind or "other", sha256=fingerprint(path))

    for path in root.iterdir():
        key = path.name.casefold()
        if key == "adoption":
            continue
        if linked(path):
            skipped.append(path.name)
        elif path.is_dir():
            if key in ROOTS or key in DOCS:
                add(path, ROOTS.get(key))
        else:
            add(path)
    for item in extra:
        kind, sep, name = item.partition("=")
        require(sep and kind in HINTS and name.split("/")[0].casefold() != "adoption",
                "use --asset kind=relative/path outside adoption/")
        p = local(root, name)
        require(p.exists() and not linked(p), f"missing or linked asset {name}")
        add(p, kind)
    return dict(files=[files[k] for k in sorted(files)], skipped=sorted(set(skipped)))


def prepare(root, scope, extra=(), participants=None):
    require(scope.strip(), "set one pilot scope")
    extra = sorted(set(extra))
    data = dict(scope=scope, extra=extra, **inventory(root, extra))
    key = "A-" + board.digest(data)[:16]
    groups = {}
    for row in data["files"]:
        groups.setdefault(row["kind"], []).append(row)
    plan = dict(goal=f"Adopt Plan · {scope}", constraints="只生成对照与候选稿。禁止改动原项目、替换旧记录或重放作业。",
                pool=dict(ncore=2, ngpus=0), host=dict(kind="local"), tasks=[])
    lines = ["# Adopt Plan · " + plain(scope), "", f"批次 `{key}` · [原件清单](inventory.json) · [迁移任务板](plan.json)", "",
             f"已定位 {len(data['files'])} 份原件。扫描只覆盖约定目录和指定材料，未知项不代表不存在。",
             "先核实旧入口与未完成作业。原项目继续运行，所有候选稿只有本批次可见。", "",
             "## 资产对照", "", "| 类型 | 数量 | 本轮处置 |", "|---|---:|---|"]
    lines.insert(2, "接管计划参与者 · " + plain(team.label(participants or team.unknown("lead"))))
    pages = {}
    project_prefix = f"adoption/{key}/"

    def task(name, goal, needs, reads, output, checks):
        return dict(id="AD-" + name.upper(), kind="inspection", name="adopt-" + name,
                    state="todo", ncore=1, ngpus=0, needs=needs, reads=reads,
                    writes=[project_prefix + output], goal=goal, checks=checks,
                    context=[f"项目根为本板上两级。试点 {scope}。以 inventory.json 的相对路径与摘要核实原件。"])

    for kind, rows in sorted(groups.items()):
        action = "引用原件"
        if kind in ALIASES and len(rows) > 1:
            action = "并列保留，由 Lead 判定是否重叠"
        lines.append(f"| [{kind}](catalog/{kind}.md) | {len(rows)} | {action} |")
        body = ["# " + kind, "", HINTS[kind], "", "候选索引，原文件仍为依据。", ""]
        for row in rows:
            link = quote(row["path"], safe="/")
            body.append(f"- [{plain(row['path'])}](../../../{link}) · `{row['sha256'][:12]}`")
        pages[f"catalog/{kind}.md"] = "\n".join(body) + "\n"
        # Keep cards short even when evidence directories contain millions of files.
        plan["tasks"].append(task(kind, HINTS[kind], [], [project_prefix + f"catalog/{kind}.md"],
                                  f"drafts/{kind}.md",
                                  ["清单与原件一致，保留原定位、编号与状态，逐项标出沿用、补齐或冲突"]))
    missing = [k for k in ("memory", "lessons", "architecture", "features", "diagnostics", "plan", "evidence")
               if k not in groups]
    lines.extend(["", "尚未定位的类别 " + (", ".join(missing) or "无") + "。先补查自定义位置，只补需要的缺口。", ""])
    if data["skipped"]:
        lines.extend(["跳过链接或特殊文件，需单独核对。", *["- " + plain(x) for x in data["skipped"]], ""])
    jobs = plan["tasks"]
    jobs.append(task("pilot", f"由 Lead 汇总 {scope} 的入口、差异与最小迁移方案",
                     [t["id"] for t in jobs], [t["writes"][0] for t in jobs] + [project_prefix+"inventory.json"],
                     "drafts/pilot.md", ["复核旧记录没有丢失，确定试点的来源、冲突、缺口、拟写路径与回退方法"]))
    jobs.append(task("review", "独立对照试点与原始材料，检查是否具备切换条件",
                     ["AD-PILOT"], [project_prefix+"drafts/pilot.md", project_prefix+"inventory.json"],
                     "drafts/review.md", ["核对全部原件摘要、引用和状态，逐项解释差异，旧命令与证据仍可定位"]))
    board.schedule(plan)
    lines.extend(["## 由 Lead 更新的迁移计划", "",
                  "1. 分组核对原件。相同事实只保留一个维护入口，重复来源同时留痕。先处理仍在运行的作业。",
                  "2. 只整理试点。把拟保留路径、格式差异、补缺内容和冲突处理写进 drafts/pilot.md。",
                  "3. 独立审查并运行 adopt.py check。优先追加索引或缺失小节。变更现行行为需明确授权。",
                  "4. 切换前记录旧入口和可恢复副本。发现遗漏时停用候选入口，保留旧文件与本批次。", "",
                  "### 当前进展", "", "等待 Lead 核实清单。此计划不代表迁移已完成。", ""])
    pages.update({"inventory.json": dump(data), "plan.json": dump(plan), "adopt-plan.md": "\n".join(lines)})
    return key, pages


def stage(root, key, pages):
    folder = local(root, "adoption/" + key)
    if folder.exists():
        for name in pages:
            path = local(root, f"adoption/{key}/{name}")
            require(path.is_file(), f"incomplete batch, preserve and inspect {path}")
            if name not in ("plan.json", "adopt-plan.md"):
                require(path.read_text(encoding="utf8") == pages[name], f"changed catalog {path}")
        return folder
    folder.mkdir(parents=True)
    (folder/"drafts").mkdir()
    for name, content in pages.items():
        write(local(root, f"adoption/{key}/{name}"), content, new=True)
    return folder


def check(root, key):
    old = load_inventory(root, key)
    current = inventory(root, available(root, old["extra"]))
    return compare(old, current)


def compare(old, current):
    a, b = ({f["path"]: f for f in rows["files"]} for rows in (old, current))
    return dict(removed=sorted(a.keys()-b.keys()), added=sorted(b.keys()-a.keys()),
                changed=sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
                skipped_changed=current["skipped"] != old["skipped"])



BATCH = r"A-[0-9a-f]{16}"
DEFAULT_SCOPE = "项目现有计划、知识与验证资产"
# Common project entry points only. Do not recursively walk build directories or scratch spaces.
ENTRY_POINTS = {
    "plan": ("plan_current.md", "task_plan.md", "roadmap.yaml"),
    "runs": ("progress_current.md", "progress.md"),
    "diagnostics": ("findings.md", "relay/issues/open", "relay/issues/closed"),
    "architecture": ("架构图.html", "研发演进史.html", "architecture.html"),
    "handoffs": ("relay/backlog.yaml", "relay/rounds.jsonl"),
    "features": ("acceptance.yaml", "blueprint.yaml", "tools/blueprint/acceptance.yaml",
                 "tools/blueprint/blueprint.yaml"),
    "evidence": ("证明流图.html", "tools/blueprint/ledger.jsonl"),
}
GRAPH = ("claims.jsonl", "edges.jsonl")


def load_inventory(root, key, prefix="adoption"):
    require(re.fullmatch(BATCH, key), "bad batch ID")
    old = read(local(root, f"{prefix}/{key}/inventory.json"))
    require(key == "A-" + board.digest(old)[:16], "inventory does not match batch")
    return old


def available(root, items):
    """Never use imported inventory paths as commands or follow links."""
    result = []
    for item in items:
        kind, sep, name = item.partition("=")
        require(sep and kind in HINTS, "expected kind=relative/path")
        path = local(root, name)
        if path.exists():
            require(not linked(path), f"linked asset {name}")
            result.append(item)
    return result


def read_preview(root, name):
    # Import the data only. Never run a preview helper, load HTML, or replay its --asset directives.
    directory = local(root, name)
    require(directory.is_dir() and not linked(directory), "expected a local preview directory")
    base = name + "/baseline" if (directory/"baseline").is_dir() else name
    files = {}
    for item in (*GRAPH, "baseline.json", "impact.json", "claims.md"):
        path = local(root, f"{base}/{item}")
        if path.is_file():
            files[item] = path.read_text(encoding="utf-8-sig")
        else:
            require(item not in GRAPH, f"missing {item} in preview")
    old = None
    choices = [p.name for p in directory.iterdir() if re.fullmatch(BATCH,p.name)]
    if len(choices) == 1:
        old = load_inventory(root, choices[0], name)
        files["preview-inventory.json"] = dump(old)
    return files, old


def discover_preview(root):
    """Find a unique prior preview with a matching top-level project anchor, without a repo walk."""
    anchors = {p.name: p for p in root.iterdir() if p.name.casefold() in
               {"memory.md", "记忆.md", "plan.md", "plan.json", "agents.md", "readme.md"}
               and not linked(p) and p.is_file()}
    if not anchors:
        return None
    paths = ["adopt_preview", "scratch/adopt_preview"]
    for prefix in ("scratch","tests/scratch","engine/tests/scratch"):
        p = root/prefix
        if not p.is_dir() or linked(p) or p.resolve()!=p:
            continue
        paths.append(prefix+"/adopt_preview")
        paths.extend(f"{prefix}/{f.name}/adopt_preview" for f in p.iterdir()
                     if not linked(f) and f.is_dir())
    matches = []
    for name in sorted(set(paths)):
        p = root/name
        if not p.is_dir() or linked(p) or p.resolve()!=p:
            continue
        if not all((p/"baseline"/file).is_file() for file in GRAPH):
            continue
        choices = [f.name for f in p.iterdir() if re.fullmatch(BATCH,f.name)]
        if len(choices)!=1:
            continue
        try:
            old = load_inventory(root,choices[0],name)
            if any(r["path"] in anchors and fingerprint(anchors[r["path"]])==r["sha256"] for r in old["files"]):
                matches.append(name)
        except (OSError,ValueError,KeyError,TypeError):
            continue
    return matches[0] if len(matches)==1 else None


def catalog_map(data):
    """Record only membership, never infer theorem dependencies or a passing test."""
    claims, edges = [], []
    for kind in sorted({r["kind"] for r in data["files"]}):
        claims.append(dict(id="group-"+kind, group="目录", title=kind, claim=HINTS[kind],
                           basis="historical", check="not_run"))
    for row in data["files"]:
        k = "file-" + board.digest(row["path"])[:24]
        claims.append(dict(id=k, group=row["kind"], title=row["path"].split("/")[-1],
                           claim="已登记原件，未重新验收。SHA-256 " + row["sha256"],
                           source=row["path"], basis="historical", check="not_run"))
        edges.append({"from":k, "to":"group-"+row["kind"], "kind":"input","confidence":"confirmed"})
    if not claims:
        claims.append(dict(id="scope",group="范围",title=data["scope"],claim="未定位到已登记材料。",
                           basis="missing",check="not_run"))
    return {name:"".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows)
            for name, rows in zip(GRAPH,(claims,edges))}


def batch_for(root, scope, batch):
    if batch:
        return batch, load_inventory(root,batch)
    current = local(root, "adoption/current.md")
    if current.is_file():
        match = re.search(r"^<!-- engkit-batch:("+BATCH+r") -->$",current.read_text(encoding="utf8"),re.M)
        if match:
            key = match[1]
            old = load_inventory(root,key)
            if not scope or scope == old["scope"]:
                return key,old
    matches = []
    for folder in local(root,"adoption").glob("A-*"):
        if re.fullmatch(BATCH,folder.name) and (folder/"inventory.json").is_file():
            old = load_inventory(root,folder.name)
            if scope is None or scope == old["scope"]:
                matches.append((folder.name,old))
    require(len(matches)<=1, "multiple batches: match the active scope or supply --batch")
    return matches[0] if matches else (None,None)


def assemble(root, directory, data, pages, baseline, origin, old, prefix, participants):
    """Build a self-contained, versioned view before publishing a pointer to it."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"engkit-verify/scripts"))
    import atlas
    graph = baseline or catalog_map(data)
    for name,body in graph.items():
        write(local(directory, "baseline/"+name), body, new=True)
    stats = atlas.build(root, directory/"map", directory/"baseline")
    kind = "历史结论与依赖" if baseline else "资产目录关系"
    changed = compare(old,data) if old else None
    receipt = dict(scope=data["scope"], assets=len(data["files"]), origin=origin, participants=participants,
                   graph=stats, graph_kind=kind, changes=changed, skipped=data["skipped"],
                   mode="local-index", acceptance="not_run", original_board="unchanged")
    write(directory/"receipt.json",dump(receipt),new=True)
    for name,body in pages.items():
        if name.startswith("catalog/"):
            write(local(directory,name),body.replace("](../../../","]("+prefix),new=True)
    write(directory/"inventory.json",dump(data),new=True)
    lines = ["# 接入记录 · "+plain(data["scope"]), "",
             "本版索引参与者 · "+plain(team.label(participants)), "",
             f"已登记 {receipt['assets']} 份原件。原计划、任务状态、验收标准与审批沿用。未重跑计算。", "",
             f"[{kind}](map/index.html) · {stats['total']} 个条目，{stats['count']} 条关系 · [接入检查](receipt.json)", "",
             "[材料清单](inventory.json) · [图中条目](baseline/claims.jsonl) · [关系](baseline/edges.jsonl)", ""]
    if stats["indexed"]:
        lines.append("大型索引需使用 atlas.py serve 打开本目录的 map 文件夹。")
    if baseline:
        lines.append("导入的是已有记录，原有通过、失败、未执行与适用范围按原文保留。没有新增技术验收。")
    for name in sorted(pages):
        if name.startswith("catalog/"):
            lines.append(f"- [{Path(name).stem}]({name})")
    if changed:
        lines.extend(["","## 与此前清单的差异",""])
        for k,label in (("added","新增"),("removed","原位置未找到"),("changed","内容变化")):
            lines.append(f"- {label} {len(changed[k])}")
            lines.extend("  - "+plain(x) for x in changed[k])
        if any(changed.values()):
            lines.append("涉及变更的旧结论沿用历史标识，使用前按影响范围核对。")
    if data["skipped"]:
        lines.append("已跳过特殊文件或链接，详见清单。")
    write(directory/"report.md","\n".join(lines)+"\n",new=True)
    return receipt


def attach(root, scope, assets, preview, batch, participants):
    key, old = batch_for(root,scope,batch)
    if key:
        require(not local(root,f"adoption/{key}/.compute.lock").exists(),"adoption batch is active")
    if old and scope:
        require(scope==old["scope"],"batch scope mismatch")
    baseline, previous = {}, None
    origin = "catalog"
    if not preview and not old:
        preview = discover_preview(root)
    if preview:
        baseline, previous = read_preview(root,preview)
        origin = preview
    elif old:
        meta = local(root,f"adoption/{key}/connection.json")
        if meta.is_file():
            state = read(meta)
            require(state.get("generator")=="engkit-adopt","unmanaged connection file")
            if state["origin"]!="catalog":
                version=state["version"]
                require(re.fullmatch("[a-f0-9]{24}",version),"invalid snapshot")
                baseline,_ = read_preview(root,f"adoption/{key}/views/{version}/baseline")
                archived=local(root,f"adoption/{key}/views/{version}/baseline/preview-inventory.json")
                if archived.is_file():
                    baseline["preview-inventory.json"]=archived.read_text(encoding="utf8")
                origin = state["origin"]
    if not baseline:
        parent = local(root,"verification/baselines")
        choices = [p for p in parent.glob("*") if not linked(p) and all((p/n).is_file() for n in GRAPH)]
        if len(choices)==1:
            origin = choices[0].relative_to(root).as_posix()
            baseline,_ = read_preview(root,origin)
    scope = scope or (old or previous or {}).get("scope") or DEFAULT_SCOPE
    extra = [k+"="+name for k,paths in ENTRY_POINTS.items() for name in paths
             if (root/name).exists() and not linked(root/name)]
    if old:
        extra.extend(available(root,old["extra"]))
        recorded=local(root,f"adoption/{key}/connection.json")
        if recorded.is_file():
            config=read(recorded)
            require(config.get("generator")=="engkit-adopt","unmanaged connection file")
            extra.extend(available(root,config.get("assets",[])))
    if previous:
        # Use literal paths only. No globs, commands or directory expansion from an old manifest.
        for row in previous["files"]:
            name = row["path"]
            parts = name.casefold().split("/")
            if any(x in ("adoption",".git","reference",".ssh",".aws",".gnupg","credentials.json") or
                   x.startswith(".env") or x.endswith((".key",".pem",".pfx")) for x in parts):
                continue
            path = local(root,name)
            if path.is_file() and not linked(path):
                require(row["kind"] in HINTS,"unknown preview asset type")
                extra.append(row["kind"]+"="+name)
    extra.extend(assets)
    digest,pages=prepare(root,scope,extra,participants)
    data=json.loads(pages["inventory.json"])
    folder=local(root,"adoption/"+(key or digest))
    version=board.digest([data,baseline,origin])[:24]
    dest=local(root,f"adoption/{folder.name}/views/{version}")
    initial=not old
    with tempfile.TemporaryDirectory(dir=root/"adoption",prefix=".prepare-") as tmp:
        pending=Path(tmp).resolve()
        view=pending/"views"/version
        if not dest.exists():
            view.mkdir(parents=True)
            receipt=assemble(root,view,data,pages,baseline,origin,previous or old,"../../../../../",participants)
            require(not any(compare(data,inventory(root,data["extra"])).values()),"inputs changed during adoption, retry")
        else:
            expected=read(local(dest,"inventory.json"))
            require(expected==data,"changed view inventory")
            receipt=read(local(dest,"receipt.json"))
            for name in ("report.md","map/index.html","baseline/claims.jsonl","baseline/edges.jsonl"):
                require(local(dest,name).is_file(),"missing view artifact "+name)
        if initial:
            require(not folder.exists(),"existing batch directory cannot be replaced")
            # Only the mechanical indexing task is complete. No source project result is marked accepted.
            plan=json.loads(pages["plan.json"])
            plan["constraints"]="仅限接入记录。原工程的计划、作业与验收状态沿用。"
            plan["tasks"]=[dict(id="AD-INDEX", kind="inspection", name="adopt-index",ncore=1,ngpus=0,
                     state="done",needs=[],reads=[],writes=[],goal="登记项目原件和依赖入口",
                     checks=["清单与当前原件摘要一致，图中关系端点有效"],
                     proof=dict(revision=version,results=[dict(kind="inspection",status="pass",
                                evidence=f"views/{version}/receipt.json")]))]
            board.schedule(plan)
            write(pending/"plan.json",dump(plan),new=True)
            write(pending/"inventory.json",pages["inventory.json"],new=True)
            for name,body in pages.items():
                if name.startswith("catalog/"):
                    write(pending/name,body,new=True)
            write(pending/"adopt-plan.md","# Adopt Plan · "+plain(scope)+"\n\n"
                  "接管计划参与者 · "+plain(team.label(participants))+"\n\n"
                  "本地接入已完成。旧计划继续生效，既有问题仍按原流程处理。\n\n"
                  f"[首次接入记录](views/{version}/report.md) · [当前入口](../current.md) · [任务板](plan.json)\n",
                  new=True)
            import relay
            relay.sync(pending,plan)
            pending.rename(folder)
        elif not dest.exists():
            local(folder,"views").mkdir(exist_ok=True)
            view.rename(dest)
    path=local(folder,"connection.json")
    if path.exists():
        require(read(path).get("generator")=="engkit-adopt","unmanaged connection file")
    write(path,dump(dict(generator="engkit-adopt",origin=origin,version=version,assets=data["extra"],
                         participants=participants)))
    base=f"{folder.name}/views/{version}"
    links=[f"<!-- engkit-batch:{folder.name} -->","## "+plain(scope),"",
           "本次接入参与者 · "+plain(team.label(participants)), "",
           f"[接班说明]({folder.name}/memory.md) · [接管计划]({folder.name}/adopt-plan.md) · "
           f"[当前资产]({base}/report.md) · [脑图]({base}/map/index.html)", "",
           "原工程记录继续生效。优先读原记忆和进行中的计划，按原有门禁处理未结问题。",""]
    indexes=[name for name in sorted(pages) if name.startswith("catalog/")]
    links.extend(f"- [{Path(n).stem}]({base}/{n})" for n in indexes)
    if (folder/"handoffs/overview.md").is_file():
        links.extend(["",f"[接管任务记录]({folder.name}/handoffs/overview.md)"])
    section(folder,"memory.md","接班说明","adopt",[
        "## 当前接入范围",plain(scope),"",
        f"[原件与差异](views/{version}/report.md) · [依赖图](views/{version}/map/index.html)","",
        *[f"- [{Path(n).stem}](views/{version}/{n})" for n in indexes]])
    for name in indexes:
        kind=Path(name).stem
        if kind in ("architecture","diagnostics","features","lessons"):
            section(folder,kind+".md",kind,"adopt",[HINTS[kind],"",
                    f"[按原始路径查看](views/{version}/{name})"])
    section(root,"adoption/current.md","EngKit","adopt",links)
    return dict(batch=folder.name, entry="adoption/current.md", report="adoption/"+base+"/report.md",
                current_participants=participants,
                map="adoption/"+base+"/map/index.html", **receipt)


def connect(root,scope=None,assets=(),preview=None,batch=None,participants=None):
    base=local(root,"adoption")
    base.mkdir(exist_ok=True)
    with writer(base):
        return attach(root,scope,assets,preview,batch,participants or team.unknown("lead"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(required=True, dest="op")
    apply = sub.add_parser("apply", help="connect records, import the graph, check and hand off locally")
    apply.add_argument("project", nargs="?", type=Path, default=Path("."))
    apply.add_argument("--scope")
    apply.add_argument("--asset", action="append", default=[])
    apply.add_argument("--preview", help="reviewed project-relative preview or baseline directory")
    apply.add_argument("--batch", help="continue an existing batch")
    make = sub.add_parser("plan")
    make.add_argument("project", type=Path)
    make.add_argument("--scope", required=True)
    make.add_argument("--asset", action="append", default=[])
    make.add_argument("--save", action="store_true")
    team.options(apply)
    team.options(make)
    compare = sub.add_parser("check")
    compare.add_argument("project", type=Path)
    compare.add_argument("batch")
    args = cli.parse_args()
    root = args.project.resolve(strict=True)
    if args.op == "apply":
        print(dump(connect(root, args.scope, args.asset, args.preview, args.batch, team.actual(args, "lead"))))
        return 0
    if args.op == "check":
        result = check(root, args.batch)
        print(dump(result))
        return int(any(result.values()))
    key, pages = prepare(root, args.scope, args.asset, team.actual(args, "lead"))
    print(stage(root, key, pages) / "adopt-plan.md" if args.save else pages["adopt-plan.md"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, sqlite3.Error) as exc:
        sys.exit(f"adopt: {exc}")
