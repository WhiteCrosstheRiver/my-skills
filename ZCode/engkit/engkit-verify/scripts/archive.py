"""Append verification snapshots and restore a feature's selected evidence, never its source."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import uuid

import evidence
from evidence import need

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "archive.html"
SIGN = "<!-- generated: engkit-archive -->"


def dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def safe(path):
    need(not path.is_symlink() and path.resolve() == path, f"linked archive path: {path.name}")
    return path


def files(root):
    for path in sorted(safe(root).iterdir()):
        safe(path)
        if path.is_dir():
            yield from files(path)
        else:
            need(path.is_file(), "regular files only")
            yield path


def manifest(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in files(root)}


def events(history):
    chain = []
    for path in sorted(safe(history).iterdir()):
        if path.name.startswith(".pending-"):
            continue
        need(re.fullmatch(r"[0-9]{9}-[a-f0-9]{12}", path.name), "unknown archive entry")
        item = json.loads(safe(path / "event.json").read_text(encoding="utf8"),
                          object_pairs_hook=evidence.unique)
        need(item["id"] == path.name and int(path.name[:9]) == len(chain) + 1 and
             item["previous"] == (chain[-1]["id"] if chain else None), "broken event chain")
        payload = {k: v for k, v in item.items() if k != "id"}
        need(path.name.endswith(evidence.sha(dump(payload))[:12]), "event differs from ID")
        chain.append(item)
    return chain


def snapshot(source, destination):
    # Evaluate the frozen bytes. Never execute project code to build a snapshot.
    target = destination / "verification" / source.name
    target.mkdir(parents=True)
    for path in files(source):
        out = target / path.relative_to(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)
    spec = json.loads((target / "contract.json").read_text(encoding="utf8"))
    need(spec["id"] == source.name, "contract ID differs from feature directory")
    if spec.get("ledger") is True:
        p = json.loads((target / "observations.json").read_text(encoding="utf8"))["process"]
        key = evidence.field(p, "run_id")
        need(re.fullmatch(r"[a-zA-Z0-9_-]+", key), "bad run ID")
        run = safe(source.parent.parent / "runs" / (key + ".json"))
        (destination / "runs").mkdir()
        shutil.copyfile(run, destination / "runs" / run.name)
        (destination / "memory.md").write_text(
            f"# Archived run\n\n[{key}](runs/{key}.json) · name={p['name']} · "
            f"ncore={p['ncore']} · ngpus={p['ngpus']}\n", encoding="utf8")
    report = evidence.run(target)
    (target.parent / "index.html").write_text(
        '<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=../../../../index.html">'
        '<a href="../../../../index.html">打开版本档案</a>', encoding="utf8")
    return report


def result(report):
    spec = report["spec"]
    failed = [r["id"] for r in report["rows"] if not r["passed"]]
    nodes = {n["id"]: n for n in report["network"]}
    pending, seen, blockers = list(nodes[spec["id"]]["needs"]), set(), []
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            node = nodes[key]
            if node["state"] in ("failed", "pending", "unverified"):
                blockers.append(key)
            pending.extend(node["needs"])
    return dict(title=spec["title"], scope=spec["scope"], claim=spec["claim"],
                status="refuted" if failed else "blocked" if blockers else "supported",
                samples=len(report["rows"]), failed=failed, blockers=sorted(blockers),
                revision=report["revision"], network=report["materials"]["network.json"],
                run=report["process"]["run_id"])


def check(history, item):
    path = history / item["id"]
    listing = safe(path / "manifest.json")
    need(digest(listing) == item["manifest"], "manifest changed")
    need(json.loads(listing.read_text(encoding="utf8")) == manifest(path / "snapshot"),
         "snapshot contents changed")


def render(root, chain):
    path = safe(root / "index.html")
    if path.exists():
        need(path.read_text(encoding="utf8").startswith(SIGN), "refusing to overwrite index.html")
    payload = dump(chain).replace("<", "\\u003c")
    tmp = root / (".index-" + uuid.uuid4().hex + ".tmp")
    with tmp.open("x", encoding="utf8") as f:
        link = '<a href="map/index.html">项目脑图 ↗</a>' if (root / "map" / "index.html").is_file() else ""
        f.write(TEMPLATE.read_text(encoding="utf8").replace("%%ATLAS%%", link).replace("%%EVENTS%%", payload))
    tmp.replace(path)


def update(folder, action, *, actor="", reason="", version="", target=""):
    folder = folder.absolute()
    need(action in ("record", "rollback", "rebuild", "check"), "unknown operation")
    writing = action in ("record", "rollback")
    root = folder.parent if writing else folder
    root = root.resolve(strict=True)
    need(root.name == "verification", "expected project/verification")
    if writing:
        need(re.fullmatch(r"[a-zA-Z0-9_-]+", folder.name) and folder.name.lower() != "history",
             "expected a feature ID")
        need(actor.strip() and reason.strip(), "supply actor and reason")
    history = safe(root / "history")
    history.mkdir(exist_ok=True)
    lock = root / ".archive.lock"
    with lock.open("x", encoding="utf8") as f:
        f.write(datetime.now(timezone.utc).isoformat())
    try:
        chain = events(history)
        if not writing:
            for item in chain:
                if item["action"] == "record":
                    check(history, item)
            if action == "rebuild":
                render(root, chain)
            return {"events": len(chain), "integrity": "ok"}
        page = safe(root / "index.html")
        if page.exists():
            need(page.read_text(encoding="utf8").startswith(SIGN), "refusing to overwrite index.html")
        feature = folder.name
        previous = next((x for x in reversed(chain) if x["feature"] == feature), None)
        stage = history / (".pending-" + uuid.uuid4().hex)
        stage.mkdir()
        if action == "record":
            need(re.fullmatch(r"v?[0-9]+(?:\.[0-9]+){0,3}(?:-[a-zA-Z0-9_.-]+)?", version),
                 "supply a release version such as v1.0.0")
            report = snapshot(safe(root / feature), stage / "snapshot")
            listing = stage / "manifest.json"
            listing.write_text(dump(manifest(stage / "snapshot")), encoding="utf8")
            info = dict(result(report), version=version, manifest=digest(listing))
        else:
            ref = next((x for x in chain if x["id"] == target and x["feature"] == feature
                        and x["action"] == "record"), None)
            need(ref, "unknown snapshot for this feature")
            check(history, ref)
            info = {k: ref[k] for k in ("title", "scope", "claim", "status", "samples", "failed",
                    "blockers", "revision", "network", "run", "version", "manifest")}
        item = dict(info, action=action, feature=feature, actor=actor, reason=reason,
                    time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    previous=chain[-1]["id"] if chain else None,
                    prior=previous["id"] if previous else None,
                    target=target if action == "rollback" else None)
        item["id"] = f"{len(chain)+1:09d}-" + evidence.sha(dump(item))[:12]
        (stage / "event.json").write_text(dump(item), encoding="utf8")
        stage.rename(history / item["id"])
        render(root, chain + [item])
        return item
    finally:
        lock.unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("record", "rollback", "check", "rebuild"):
        sub = commands.add_parser(name)
        sub.add_argument("folder", type=Path)
        if name == "record":
            sub.add_argument("--version", required=True)
        if name == "rollback":
            sub.add_argument("--target", required=True)
        if name in ("record", "rollback"):
            sub.add_argument("--actor", required=True)
            sub.add_argument("--reason", required=True)
    item = update(**vars(cli.parse_args()))
    print(dump(item))
    if item.get("status", "supported") != "supported":
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        sys.exit(f"archive: {exc}")
