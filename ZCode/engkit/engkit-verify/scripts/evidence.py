"""Recompute a scalar comparison from local data. Never execute the supplied materials."""
import argparse
from decimal import Decimal, localcontext
from graphlib import TopologicalSorter
import hashlib
import html
import json
from pathlib import Path
import re
import sys


def need(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def field(obj, key):
    value = obj[key]
    need(isinstance(value, str) and value.strip(), f"missing text: {key}")
    return value


def number(value):
    need(isinstance(value, str) and len(value) <= 80 and re.fullmatch(
        r"-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?", value),
        "expected a finite decimal string")
    n = Decimal(value)
    need(abs(n.adjusted()) <= 100, "number outside comparison range")
    return n


def compare(a, b, atol, rtol):
    # At most 80 digits per operand and absolute adjusted exponents <= 100.
    # Multiplication and addition are exact within this envelope. Only display ratios round.
    with localcontext() as ctx:
        ctx.prec = 800
        ref, got, absolute, relative = map(number, (a, b, atol, rtol))
        need(min(absolute, relative) >= 0, "negative tolerance")
        error = abs(got - ref)
        limit = absolute + relative * abs(ref)
        fraction = error / limit if limit else (Decimal("Infinity") if error else Decimal(0))
        return error, limit, fraction, error <= limit


def contents(root, name):
    need(re.fullmatch(r"[\w.-]+", name) and name not in (".", ".."), "use local file names")
    path = root / name
    need(path.resolve().parent == root and path.is_file() and not path.is_symlink(),
         f"missing or linked material: {name}")
    return path.read_text(encoding="utf8")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def indexed(items):
    need(isinstance(items, list) and items, "empty cases or observations")
    rows = {field(row, "id"): row for row in items}
    need(len(rows) == len(items), "duplicate sample ID")
    return rows


def brief(n):
    return format(n, ".5E") if n else "0"


def dependency_network(source, feature, passed, files):
    data = json.loads(source, object_pairs_hook=unique)
    nodes = indexed(data["nodes"])
    need(feature in nodes, "current feature absent from network")
    for key, node in nodes.items():
        need(re.fullmatch(r"[A-Za-z0-9_-]+", key), "use stable ASCII node IDs")
        for label in ("title", "summary", "group"):
            field(node, label)
        need(node["state"] in ("given", "assumption", "derived", "computed", "measured",
                               "pending", "failed", "unverified"), f"{key}: unknown state")
        deps = node["needs"]
        need(isinstance(deps, list) and len(set(deps)) == len(deps)
             and all(item in nodes for item in deps), f"{key}: invalid prerequisites")
        if "file" in node:
            need(node["file"] in files, f"{key}: unlisted material")
        if "feature" in node:
            need(re.fullmatch(r"[A-Za-z0-9_-]+", node["feature"]), "invalid sibling feature")
    graph = TopologicalSorter({k: n["needs"] for k, n in nodes.items()})
    nodes[feature]["state"] = "measured" if passed else "failed"
    for k in graph.static_order():
        node = nodes[k]
        node["blocked"] = any(nodes[d]["state"] in ("failed", "pending", "unverified")
                              or nodes[d]["blocked"] for d in node["needs"])
    return list(nodes.values())


def validate_process(spec, obs):
    p = obs["process"]
    for k in ("name", "ncore", "ngpus"):
        need(type(p[k]) is type(spec["process"][k]) and p[k] == spec["process"][k],
             f"process contract mismatch: {k}")
    for k in ("name", "run_id"):
        need(re.fullmatch(r"[a-zA-Z0-9_-]+", field(p, k)), "bad process identifier")
    for k, ids, minimum in (("ncore", "cpu_ids", 1), ("ngpus", "gpu_ids", 0)):
        need(type(p[k]) is int and p[k] >= minimum and isinstance(p[ids], list)
             and all(type(i) is int and i >= 0 for i in p[ids])
             and len(set(p[ids])) == len(p[ids]) == p[k], f"invalid process allocation: {k}")
    return p


def evaluate(root):
    def read(name):
        return json.loads(contents(root, name), object_pairs_hook=unique)

    spec, obs = read("contract.json"), read("observations.json")
    for key in ("id", "title", "quantity", "unit", "claim", "domain", "input", "reference",
                "candidate", "reference_method", "candidate_method", "rationale", "review", "reproduce", "scope", "excluded", "method", "summary", "performance"):
        field(spec, key)
    need(spec["id"] == obs["id"] and spec["unit"] == obs["unit"], "wrong claim ID or unit")
    process = validate_process(spec, obs)
    names = spec["materials"]
    need(isinstance(names, list) and "derivation.md" in names and len(names) == len(set(names))
         and not set(names) & {"contract.json", "observations.json", "index.html", "acceptance.md"},
         "invalid material list")
    hashes = {name: sha(contents(root, name)) for name in ["contract.json"] + names}
    need(hashes == obs["materials"], "materials changed since run")
    cases, actual = indexed(spec["cases"]), indexed(obs["rows"])
    need(cases.keys() == actual.keys(), "missing or extra samples")
    rows, ratios = [], []
    for key, case in cases.items():
        a, b = actual[key]["reference"], actual[key]["candidate"]
        error, limit, fraction, passed = compare(a, b, spec["atol"], spec["rtol"])
        ratios.append(fraction)
        rows.append({"id": key, "label": field(case, "label"), "reference": a, "candidate": b,
                     "error": brief(error), "limit": brief(limit), "passed": passed,
                     "percent": (format(fraction * 100, ".6g") if fraction else "0")
                     if fraction.is_finite() else "∞"})
    hashes["observations.json"] = sha(contents(root, "observations.json"))
    network = contents(root, "network.json")
    hashes["network.json"] = sha(network)
    nodes = dependency_network(network, spec["id"], all(row["passed"] for row in rows),
                               set(hashes) | {"acceptance.md"})
    if spec.get("ledger") is True:
        run = json.loads(contents((root.parent.parent / "runs").resolve(), process["run_id"] + ".json"),
                         object_pairs_hook=unique)
        need(run.get("state") == "finished" and run.get("exit") == 0 and
             all(process[k] == run[k] for k in ("name", "ncore", "ngpus", "cpu_ids", "gpu_ids", "run_id")),
             "run ledger mismatch")
    blocked = next(node["blocked"] for node in nodes if node["id"] == spec["id"])
    return {"spec": spec, "network": nodes, "process": process, "blocked": blocked,
            "rows": rows, "worst": ratios.index(max(ratios)),
            "passed": all(row["passed"] for row in rows), "materials": hashes,
            "environment": field(obs, "environment"), "revision": hashes["observations.json"]}


def markdown(report):
    s, rows = report["spec"], report["rows"]
    def cell(text):
        return html.escape(text, quote=False).replace("|", "&#124;").replace("\n", " ")
    def result(row):
        return "通过" if row["passed"] else "失败"
    p = report["process"]
    notes = [
        f"# {s['id']} · {s['title']} · 数值验收{result(report)}", "",
        f"证据版本 `{report['revision']}`，环境 {report['environment']}。本页由检查器生成。",
        "上游存在未满足的前提，本阶段暂缓采用。" if report["blocked"] else "样本结果仅适用于本次约定的范围。",
        "", "## 本段计算资源", "",
        f"`name={p['name']}`　`ncore={p['ncore']}`　`ngpus={p['ngpus']}`　`run_id={p['run_id']}`",
        f"CPU 编号 {p['cpu_ids']}，GPU 编号 {p['gpu_ids']}。分配量不能代表实际使用率。",
        "", "## 待检命题与边界", "", s["claim"], "", s["domain"], "",
        f"- A · {s['reference']}　{s['reference_method']}",
        f"- B · {s['candidate']}　{s['candidate_method']}",
        f"- 判定　`|B − A| ≤ {s['atol']} {s['unit']} + {s['rtol']} × |A|`，逐点检查，等号通过。",
        f"- 依据　{s['rationale']}", "",
        "## 样本核对", "",
        f"参考、候选、绝对误差和上限均以 {s['unit']} 计。显示值已舍入，判断使用原始十进制串。",
        "", "| ID | 输入 | 参考 A | 候选 B | 绝对误差 | 上限 | 已用比例 | 判定 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for row in rows:
        values = [row["id"], row["label"], brief(number(row["reference"])),
                  brief(number(row["candidate"])), row["error"], row["limit"],
                  row["percent"] + "%", result(row)]
        notes.append("| " + " | ".join(map(cell, values)) + " |")
    notes += ["", "## 复现与本地材料", "", f"先审查材料，再在此目录运行 `{s['reproduce']}`。",
              "使用 engkit-verify 的 `scripts/evidence.py .` 核对结果。文本摘要采用 UTF-8 和 LF。",
              "", *[f"- [{name}]({name})　`{value}`" for name, value in report["materials"].items()],
              "", "## 人工审计", "", s["review"], "",
              "用户只需确认范围与风险。数值核对不能代替批准。依赖网络变化后需重新核对关联结论。", ""]
    return "\n".join(notes)


def views(report):
    template = (Path(__file__).resolve().parents[1] / "assets" / "report.html").read_text(encoding="utf8")
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return {"acceptance.md": markdown(report), "index.html": template.replace("%%REPORT%%", payload)}


def run(folder, render=False):
    root = folder.resolve(strict=True)
    report = evaluate(root)
    outputs = views(report)
    for name, text in outputs.items():
        path = root / name
        if render:
            need(not path.is_symlink() and path.resolve().parent == root, "unsafe output")
            if path.exists():
                old = path.read_text(encoding="utf8")
                need("generated: engkit-verify" in old or "generated: project-evidence" in old or "本页由检查器生成。" in old,
                     f"refusing to overwrite {name}")
        else:
            need(contents(root, name) == text, f"missing or stale {name}, review and regenerate")
    if render:
        for name, text in outputs.items():
            (root / name).write_text(text, encoding="utf8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--render", action="store_true", help="regenerate both report files")
    args = parser.parse_args()
    report = run(args.folder, args.render)
    print(json.dumps({"revision": report["revision"], "passed": report["passed"], "blocked": report["blocked"],
                      "samples": len(report["rows"]), "worst": report["rows"][report["worst"]]},
                     ensure_ascii=False, indent=2))
    return 0 if report["passed"] and not report["blocked"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, AttributeError) as exc:
        print(f"evidence: {exc}", file=sys.stderr)
        sys.exit(2)
