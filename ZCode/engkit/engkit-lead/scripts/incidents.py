"""Collect rejected evidence independently of success receipts and maintain recurrence links."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import re
import team

from board import digest, filled, require
from journal import dump, local, plain, read, section, write
from resources import valid_name

BASE = "verification/failures"
KINDS = {"missing": "缺样", "duplicate": "重复", "failed": "判定失败", "unexpected": "额外样本",
         "stale": "运行或验收指纹过期", "invalid": "报告格式错误", "absent": "未生成报告",
         "over_limit": "误差超限", "process": "进程失败", "launch": "启动失败", "skipped": "跳过检查"}


def verdict(row):
    if "limit" in row or "error" in row:
        try:
            error, limit = (Decimal(str(row[k])) for k in ("error", "limit"))
            if not all(x.is_finite() and x >= 0 for x in (error, limit)):
                return "invalid"
            if error > limit:
                return "over_limit"
        except (KeyError, InvalidOperation, ValueError):
            return "invalid"
    if row.get("passed") is not True:
        return "failed"


def collect(root, plan, task, run, artifacts=None, skipped=False):
    """Return all violations. Only read declared local case reports, never arbitrary logs."""
    issues, reports = [], {}
    by_id = defaultdict(list)
    expected = set(task.get("cases", []))
    if run.get("state") == "launch_failed":
        issues.append(["launch", "-"])
    elif run.get("exit") != 0:
        issues.append(["process", "-"])
    if skipped:
        issues.append(["skipped", "-"])
    if expected and "acceptance" in task:
        names = artifacts if artifacts is not None else [p for p in task["writes"] if p.endswith(".json")]
        require(set(names) <= set(task["writes"]), "evidence outside declared outputs")
        for name in dict.fromkeys(names):
            path = local(root, name)
            if not path.is_file():
                issues.append(["absent", "-"])
                continue
            try:
                report = read(path)
                if not isinstance(report, dict) or not isinstance(report.get("rows"), list):
                    raise ValueError("invalid report")
                digest(report)
            except (UnicodeError, ValueError):
                issues.append(["invalid", "-"])
                continue
            reports[name] = report
            if report.get("run_id") != run["run_id"] or report.get("fingerprint") != task["acceptance"]:
                issues.append(["stale", "-"])
                continue
            for row in report["rows"]:
                if not isinstance(row, dict) or not valid_name(row.get("id")):
                    issues.append(["invalid", "-"])
                    continue
                by_id[row["id"]].append(row)
        # A stale or unreadable file tells us nothing about individual samples.
        required = set() if any(k in ("stale", "invalid", "absent", "launch") for k, _ in issues) else expected
        for case in sorted(required | by_id.keys()):
            rows = by_id.get(case, [])
            if not rows:
                issues.append(["missing", case])
            if case not in expected:
                issues.append(["unexpected", case])
            if len(rows) > 1:
                issues.append(["duplicate", case])
            for kind in set(map(verdict, rows)) - {None}:
                issues.append([kind, case])
    if not issues:
        return []
    if len(issues) > 1 and ["process", "-"] in issues:
        issues.remove(["process", "-"])
    save(root, plan, task, run, sorted(issues), reports)
    return issues


def save(root, plan, task, run, issues, reports):
    require(valid_name(run["run_id"]), "invalid run ID")
    payload = dict(task=task["id"], attempt=task.get("attempt"), roadmap=plan.get("roadmap"),
                   run={k: run[k] for k in ("run_id", "name", "ncore", "ngpus", "exit", "ended",
                       "state", "contract", "cpu_ids", "gpu_ids", "wall_s") if k in run},
                   acceptance=task.get("acceptance"), expected=task.get("cases", []),
                   issues=issues, reports=reports)
    key = digest(payload)
    path = f"{BASE}/{key}"
    meta = local(root, path + "/meta.json")
    if meta.exists():
        require(read(local(root, path + "/event.json")) == payload, "failure archive changed")
        return
    groups = []
    source = f"../../../runs/{run['run_id']}.json"
    lines = [f"# {plain(task['id'])} · {plain(run['run_id'])}", "",
             f"[原始样本与验收条件](event.json) · [运行记录]({source})", "",
             "本次未通过。保留所有行与重复值，不参与成功复用。", ""]
    for kind, case in issues:
        group = "D-" + digest([task["id"], kind, case])[:16]
        groups.append([group, kind, case])
        lines.append(f"- {group} · {KINDS[kind]} · {plain(case)}")
    for name, report in reports.items():
        lines.extend(["", "## " + plain(name), ""])
        bad = {case for _, case in issues}
        for row in report["rows"]:
            if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] in bad:
                lines.append("    " + json.dumps(row, ensure_ascii=False))
    # Publish the tiny metadata file last. Index regeneration never parses large arrays.
    for name, content in (("event.json", dump(payload)), ("report.md", "\n".join(lines) + "\n")):
        out = local(root, path + "/" + name)
        if out.exists():
            require(out.read_text(encoding="utf8") == content, "failure archive changed")
        else:
            write(out, content, new=True)
    write(meta, dump(dict(id=key, task=task["id"], run=run["run_id"], groups=groups,
                          recorded=datetime.now(timezone.utc).isoformat())), new=True)


def groups(root):
    buckets = defaultdict(list)
    base = local(root, BASE)
    for path in base.glob("*/meta.json"):
        key = path.parent.name
        require(re.fullmatch("[0-9a-f]{64}", key), "bad failure ID")
        meta = read(local(root, f"{BASE}/{key}/meta.json"))
        require(meta["id"] == key and valid_name(meta["run"]), "invalid failure metadata")
        for group, kind, case in meta["groups"]:
            require(kind in KINDS and group == "D-" + digest([meta["task"], kind, case])[:16],
                    "invalid failure group")
            buckets[group].append((meta["recorded"], meta["task"], kind, case, meta["run"], key + "/report.md"))
    # A release snapshot already contains the complete evidence. Link it without copying or
    # treating rollback as another run. Only scan small event headers here.
    history = local(root, "verification/history")
    for path in history.glob("*/event.json"):
        key = path.parent.name
        if not re.fullmatch(r"[0-9]{9}-[a-f0-9]{12}", key):
            continue
        item = read(local(root, f"verification/history/{key}/event.json"))
        if item.get("action") != "record" or item.get("status") != "refuted":
            continue
        feature = item["feature"]
        require(item["id"] == key and valid_name(feature) and valid_name(item["run"]), "bad history metadata")
        relative = f"history/{key}/snapshot/verification/{feature}/acceptance.md"
        require(local(root, "verification/" + relative).is_file(), "missing archived report")
        for case in item["failed"]:
            group = "D-" + digest([feature, "over_limit", case])[:16]
            buckets[group].append((item["time"], feature, "over_limit", case, item["run"], "../" + relative))
    return {g: sorted(rows, reverse=True) for g, rows in buckets.items()}


def advise(root, group, prefer, why, fallback, switch, participants=None):
    buckets = groups(root)
    require(group in buckets and all(map(filled, [prefer, why])), "unknown diagnosis or empty advice")
    require((not fallback and not switch) or (filled(fallback) and filled(switch)), "incomplete alternative")
    latest = buckets[group][0][-1]
    lines = [f"# {group} · 诊断建议（待复验）", "", f"[本次依据](../{latest})", "",
             "- 诊断参与者 " + plain(team.label(participants or team.unknown("lead"))),
             "- 首选 " + plain(prefer), "- 依据 " + plain(why)]
    if fallback:
        lines.extend(["- 备选 " + plain(fallback), "- 切换条件 " + plain(switch)])
    path = local(root, f"{BASE}/notes/{group}-{digest(lines)[:16]}.md")
    if not path.exists():
        write(path, "\n".join(lines) + "\n", new=True)
    return path


def refresh(root):
    buckets = groups(root)
    if not buckets:
        return 0, 0
    index = ["同一运行只计一次。不同验收版本按事件分别保存，复发只表示症状相同。", ""]
    diagnostics = ["## 历史失败与建议", "", f"[全部事件]({BASE}/index.md) · 以下记录不代表仍未解决。", ""]
    warnings = ["## 复发提醒（未经复验的线索）", "", "同一检查、样本与症状至少出现在两次运行。诊断建议须独立复验后才能作为有效经验。", ""]
    repeats = 0
    notes = defaultdict(list)
    for path in local(root, BASE + "/notes").glob("*.md"):
        if re.fullmatch(r"D-[0-9a-f]{16}-[0-9a-f]{16}\.md", path.name):
            notes[path.name[:18]].append(path.name)
    for group in sorted(buckets, key=lambda g: buckets[g][0], reverse=True):
        items = buckets[group]
        _, task, kind, case, _, key = items[0]
        count = len({x[4] for x in items})
        desc = f"{group} · {plain(task)} · {plain(case)} · {KINDS[kind]} · {count} 次运行"
        index.extend(["## " + desc, ""])
        for when, _, _, _, run, eid in items:
            index.append(f"- {plain(when)} [{plain(run)}]({eid})")
        source = "verification/" + key[3:] if key.startswith("../history/") else BASE + "/" + key
        line = f"- {desc} · [最近样本]({source})"
        for i, name in enumerate(sorted(notes[group]), 1):
            index.append(f"- [建议 {i}](notes/{name})")
            line += f" · [建议 {i}]({BASE}/notes/{name})"
        index.append("")
        diagnostics.append(line)
        if count >= 2:
            warnings.append(line)
            repeats += 1
    section(root, BASE + "/index.md", "未通过的验证记录", "catalog", index)
    section(root, "diagnostics.md", "诊断", "failures", diagnostics)
    if repeats or (root / "lessons.md").exists():
        section(root, "lessons.md", "经验", "recurrence", warnings)
    return len(buckets), repeats
