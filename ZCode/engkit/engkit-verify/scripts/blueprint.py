"""Compile proof obligations to a board. Only explicitly selected sealed evidence can save work."""
import argparse
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engkit-lead" / "scripts"))
import board
import incidents
from board import require, digest, filled, file_path
from resources import valid_name, verify_ledger


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=board.unique_keys)


def checksum(root, name):
    path = root / file_path(name)
    require(path.is_file() and path.resolve() == path and not path.is_symlink(), f"unsafe or missing {name}")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def names(items, label):
    require(isinstance(items, list) and all(valid_name(k) for k in items)
            and len(set(items)) == len(items), f"invalid IDs in {label}")
    return items


def closure(seeds, graph):
    seen = set()
    queue = list(seeds)
    while queue:
        k = queue.pop()
        require(k in graph, f"unknown prerequisite {k}")
        if k not in seen:
            seen.add(k)
            queue.extend(graph[k])
    return seen


def compile_spec(root):
    base = root / "verification" / "blueprint"
    spec = read(base / "blueprint.json")
    targets = names(spec["targets"], "targets")
    require(targets and filled(spec["scope"]) and filled(spec["environment"]), "scope and environment required")
    claims, checks = {}, {}
    for path in sorted((base / "claims").glob("*.json")):
        node = read(path)
        k = node["id"]
        require(valid_name(k) and k == path.stem and k not in claims, f"invalid claim {k}")
        require(node["basis"] in ("adopted", "checked") and all(filled(node[x]) for x in
                ("title", "group", "statement", "scope", "source")), f"{k}: incomplete claim")
        names(node["needs"], k)
        names(node["checks"], k)
        require(bool(node["checks"]) == (node["basis"] == "checked"), f"{k}: missing or ambiguous coverage")
        require(isinstance(node["materials"], list) and node["materials"], f"{k}: bind local materials")
        claims[k] = node
    graph = {k: n["needs"] for k, n in claims.items()}
    chosen = closure(targets, graph)
    require(all(claims[k]["basis"] == "checked" for k in targets), "a premise alone cannot pass acceptance")
    require(not (set(claims) - chosen), "unreachable claim: declare target or split independent blueprints")
    files = {}
    def hashes(paths):
        for name in paths:
            if name not in files:
                files[name] = checksum(root, name)
        return {name: files[name] for name in paths}
    bindings = {}
    owners = {}
    for k in TopologicalSorter(graph).static_order():
        node = claims[k]
        bindings[k] = digest([node, hashes(node["materials"]), [bindings[j] for j in node["needs"]]])
        for check in node["checks"]:
            owners.setdefault(check, []).append(k)
    for job in spec["tasks"]:
        k = job["id"]
        require(valid_name(k) and k not in checks and job["kind"] == "compute"
                and job["state"] == "todo" and job["reads"] and job["writes"]
                and not {"proof", "approval", "acceptance"} & job.keys(), f"invalid check {k}")
        require(names(job["cases"], k) and type(job.get("reuse", False)) is bool, f"{k}: missing cases")
        checks[k] = job
    require(owners.keys() == checks.keys(), f"coverage mismatch: {owners.keys() ^ checks.keys()}")
    plan = {k: spec[k] for k in ("goal", "constraints", "pool", "host", "roadmap")}
    if "job_group" in spec:
        plan["job_group"] = spec["job_group"]
    plan["tasks"] = list(checks.values())
    board.schedule(plan)
    job_graph = {k: j["needs"] for k, j in checks.items()}
    # Proof composition and execution order are separate graphs. A shared obligation runs once.
    for key in TopologicalSorter(job_graph).static_order():
        task = checks[key]
        task["acceptance"] = digest([spec["scope"], spec["environment"], spec["host"], task,
                                     hashes(task["reads"]), {k: bindings[k] for k in sorted(owners[key])},
                                     [checks[d]["acceptance"] for d in task["needs"]]])
    plan["coverage"] = dict(targets=targets, checks=owners, adopted=sorted(
        k for k in chosen if claims[k]["basis"] == "adopted"), specification=digest([spec, bindings]))
    return plan, claims


def load_receipt(root, receipt):
    if receipt is None:
        return {}
    require(isinstance(receipt, str) and re.fullmatch("[0-9a-f]{64}", receipt), "expected receipt digest")
    directory = root / "verification" / "blueprint" / "receipts"
    record = read(directory / (receipt + ".json"))
    require(digest(record) == receipt, "receipt integrity failure")
    return record["verified"]


def compile_plan(root, receipt=None):
    plan, _ = compile_spec(root)
    old = load_receipt(root, receipt)
    reuse = {}
    pending = {}
    for job in plan["tasks"]:
        k = job["id"]
        prior = old.get(k)
        if (prior and not job.get("exclusive") and not job.get("audit_question")
                and job.get("reuse") is True and job["acceptance"] == prior["fingerprint"]):
            try:
                materials = prior["evidence"]
                if materials and all(checksum(root, name) == value for name, value in materials.items()):
                    reuse[k] = prior
                    continue
            except (OSError, ValueError):
                pass
        pending[k] = job
    # A newly run producer invalidates any planned consumer of its outputs.
    all_jobs = {j["id"]: j for j in plan["tasks"]}
    order = TopologicalSorter({k: t["needs"] for k, t in all_jobs.items()}).static_order()
    for k in order:
        job = all_jobs[k]
        if k in reuse and any(p in pending for p in job["needs"]):
            del reuse[k]
            pending[k] = job
    for job in pending.values():
        job["needs"] = [k for k in job["needs"] if k in pending]
    plan["tasks"] = list(pending.values())
    plan["coverage"].update(receipt=receipt, reused=sorted(reuse))
    if pending:
        board.schedule(plan)
    return plan, reuse


def seal(root, plan):
    expected, verified = compile_plan(root, plan["coverage"]["receipt"])
    require({k: v for k, v in plan.items() if k != "tasks"} ==
            {k: v for k, v in expected.items() if k != "tasks"}, "stale specification or reuse set")
    wanted = {j["id"]: j for j in expected["tasks"]}
    require(isinstance(plan["tasks"], list) and len(plan["tasks"]) == len(wanted)
            and {j["id"] for j in plan["tasks"]} == wanted.keys(), "missing or extra obligation")
    if wanted:
        board.schedule(plan)
        verify_ledger(plan, root)
    for t in plan["tasks"]:
        k = t["id"]
        require(t["state"] == "done" and board.contract(plan, t) == board.contract(expected, wanted[k]),
                f"{k}: not fully accepted or modified")
        run = t["proof"]["run"]
        require(run["contract"] == digest(board.contract(plan, t)), "run does not match task")
        artifacts = [r["evidence"] for r in t["proof"]["results"]]
        skipped = any(r["kind"] not in ("command", "test") or r.get("skipped") for r in t["proof"]["results"])
        issues = incidents.collect(root, plan, t, run, artifacts, skipped)
        require(not issues, f"{k}: rejected {issues[:4]}, see verification/failures/")
        artifacts.extend(t["writes"])
        artifacts.append("runs/" + run["run_id"] + ".json")
        verified[k] = dict(fingerprint=t["acceptance"], run=run["run_id"],
                           evidence={p: checksum(root, p) for p in set(artifacts)})
    require(verified.keys() == expected["coverage"]["checks"].keys(), "uncovered checks")
    data = dict(coverage=plan["coverage"], roadmap=plan["roadmap"], verified=verified, plan=digest(plan))
    key = digest(data)
    directory = root / "verification" / "blueprint" / "receipts"
    directory.mkdir(exist_ok=True)
    require(directory.resolve() == directory, "linked receipts directory")
    path = directory / (key + ".json")
    if path.exists():
        require(read(path) == data, "receipt differs")
    else:
        exclusive_write(path, data)
    return key


def exclusive_write(path, data):
    with path.open("x", encoding="utf8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    make = sub.add_parser("plan")
    make.add_argument("output", type=Path, help="new plan in project root")
    make.add_argument("--reuse", metavar="TRUSTED_RECEIPT_ID")
    check = sub.add_parser("seal")
    check.add_argument("plan", type=Path)
    args = parser.parse_args()
    if args.action == "seal":
        print(seal(args.plan.resolve().parent, read(args.plan)))
    else:
        plan, _ = compile_plan(args.output.resolve().parent, args.reuse)
        exclusive_write(args.output, plan)
        preview = board.schedule(plan)[0] if plan["tasks"] else {"wave": []}
        print(json.dumps(dict(coverage=plan["coverage"], schedule=preview), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        sys.exit(f"blueprint: {exc}")
