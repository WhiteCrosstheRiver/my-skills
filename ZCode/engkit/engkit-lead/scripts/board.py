"""Validate the coordinator's JSON plan. Never schedule a process or change the plan."""
import argparse
import hashlib
from graphlib import CycleError, TopologicalSorter
import json
from pathlib import Path
import re
import sys

import hosts
import team
from scope import begin, file_path
from resources import fits, job_group, validate_resources, verify_ledger, verify_run


def require(ok, message):
    if not ok:
        raise ValueError(message)


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def check_evidence(key, result):
    require(isinstance(result, dict) and result.get("status") == "pass"
            and filled(result.get("evidence")), f"{key}: no passing evidence")
    kind = result.get("kind")
    require(kind in ("test", "command", "inspection"), f"{key}: invalid evidence kind")
    if kind != "inspection" or "exit" in result:
        code = result.get("exit")
        require(type(code) is int and code == 0, f"{key}: command did not pass")
    if kind == "test":
        ran, skipped = result.get("ran"), result.get("skipped")
        require(type(ran) is int and ran > 0 and type(skipped) is int and skipped >= 0,
                f"{key}: no executed tests or missing test counts")
        require(not skipped or filled(result.get("skip_reason")),
                f"{key}: explain skipped tests and coverage")


def digest(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def contract(plan, task):
    fields = ("id", "kind", "name", "ncore", "ngpus", "gpu_ids", "goal", "needs", "reads", "writes", "checks", "audit_question", "context", "exclusive", "estimate_s", "acceptance", "cases", "reuse", "delegation")
    return {**{k: plan[k] for k in ("host", "roadmap", "job_group") if k in plan},
            **({"queue_digest": digest(plan["queue"])} if "queue" in plan else {}),
            "pool": plan["pool"], "project": plan["goal"], "constraints": plan["constraints"],
            "task": {key: task[key] for key in fields if key in task}}


def review_id(plan, task):
    return digest([contract(plan, task), task["proof"]])


def handoff(packet):
    task = packet["task"]
    lines = [f"# {task['id']} · {task['goal']}", "", "尝试 " + packet["attempt"], "任务指纹 " + digest(packet),
             "", "## 项目与约束", packet["project"], packet["constraints"]]
    lines.extend(["", "## 本段计算预算", f"name={task['name']}  ncore={task['ncore']}  "
                  f"ngpus={task['ngpus']}  gpu_ids={task.get('gpu_ids', [])}",
                  "每次申请前查 run_job.py --status 和宿主队列，核对已有作业名、CPU 与 GPU。资源不够时等待。"])
    if task["kind"] == "compute":
        group = job_group(dict(packet, goal=packet["project"]))
        lines.append(f"提交名 engkit-work-{group}-c{task['ncore']}g{task['ngpus']}-{task['name']}-<run_id>，"
                     "以 run_job.py --job-name 输出为准。")
    if "roadmap" in packet:
        m = packet["roadmap"]
        lines.extend(["", f"## 计划 v{m['version']} · r{m['revision']}",
                      "大版本 " + m["major"], "中版本 " + m["minor"], "小版本 " + m["patch"]])
    if "estimate_s" in task:
        from rounds import duration, interval
        lines.append(f"预计墙钟 {duration(task['estimate_s'])}，最长存档间隔 {duration(interval(task))}。"
                     "超时先存档，暂停新增工作并交 Lead 复盘。")
    if "delegation" in task:
        lines.extend(["", "## 执行方式", team.brief(task["delegation"]),
                      "仅调整解题方式。目标委托遇实际模型或档位不符时回到常规执行，先报方案和首例，保留原边界与停点。"])
    if "acceptance" in task:
        lines.append("验收指纹 " + task["acceptance"])
        lines.append("必验样本 " + ", ".join(task.get("cases", [])))
    if "host" in packet:
        lines.append("执行主机 " + json.dumps(packet["host"], ensure_ascii=False))
    if "baseline" in packet:
        lines.extend(["", "## 基线", json.dumps(packet["baseline"], ensure_ascii=False)])
    elif "queue_digest" in packet:
        lines.extend(["", "核对计划工作区、输入版本、已有差异与当前写者。存在冲突先存档，禁止覆盖。"])
    else:
        lines.extend(["", "未绑定工作区。写入前向协调者核实工作区、基线和当前写者。"])
    for key, label, empty in (("needs", "已验收依赖", "无"), ("context", "按需查阅", "无"),
                              ("reads", "相关输入", "无"), ("writes", "可写文件", "只读"),
                              ("checks", "验收与预期", "未定义")):
        lines.extend(["", "## " + label] + ["- " + s for s in task.get(key) or [empty]])
    if "audit_question" in task:
        lines.extend(["", "## 留给人的决定", task["audit_question"]])
    lines.extend(["", "## 回执", "复述任务 ID、指纹与本次尝试号，附实际版本、差异、证据、未验证项和下一步。",
                  "不改任务板，不自行批准。基线或范围变化时停止交回。"])
    return "\n".join(lines)


def validate(plan):
    require(isinstance(plan, dict) and filled(plan.get("goal")) and filled(plan.get("constraints")),
            "plan needs goal and constraints")
    require(isinstance(plan.get("pool"), dict), "missing single-node pool")
    validate_resources(plan["pool"], pool=True)
    job_group(plan)
    hosts.validate_host(plan.get("host", hosts.LOCAL))
    if "roadmap" in plan:
        m = plan["roadmap"]
        require(isinstance(m, dict) and filled(m.get("version"))
                and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", m["version"])
                and type(m.get("revision")) is int and m["revision"] > 0
                and all(filled(m.get(k)) for k in ("major", "minor", "patch")), "invalid roadmap")
    rows = plan.get("tasks")
    require(isinstance(rows, list) and rows, "tasks must be a nonempty list")
    tasks = {}
    for task in rows:
        require(isinstance(task, dict), "task must be an object")
        key = task.get("id")
        require(filled(key) and re.fullmatch(r"[A-Za-z0-9][\w.-]*", key)
                and key not in tasks, f"bad or duplicate task ID: {key}")
        validate_resources(task)
        if "delegation" in task:
            team.validate_delegation(task["delegation"])
        require(type(task.get("exclusive", False)) is bool, f"{key}: invalid exclusive")
        if "estimate_s" in task:
            require(type(task["estimate_s"]) is int and task["estimate_s"] > 0, f"{key}: invalid estimate")
        if "acceptance" in task:
            require(isinstance(task["acceptance"], str) and re.fullmatch("[0-9a-f]{64}", task["acceptance"])
                    and task.get("kind") == "compute", f"{key}: invalid acceptance fingerprint")
        require(task.get("kind") in ("compute", "inspection"), f"{key}: use compute or inspection")
        require(fits(plan["pool"], [task]), f"{key}: request exceeds pool")
        status = task.get("state")
        require(status in ("todo", "active", "submitted", "review", "audit", "blocked", "done"), f"{key}: invalid state")
        if status == "submitted":
            require(isinstance(task.get("relay"), dict) and filled(task["relay"].get("worker"))
                    and "revision" not in task["relay"],
                    f"{key}: submitted needs a claimed work card")
        require(filled(task.get("goal")), f"{key}: missing goal")
        for field in ("needs", "reads", "writes", "checks"):
            items = task.get(field)
            require(isinstance(items, list) and all(map(filled, items))
                    and len(set(items)) == len(items), f"{key}: invalid {field}")
        for path in task["reads"] + task["writes"]:
            file_path(path)
        require(task["checks"], f"{key}: no acceptance checks")
        if status == "blocked":
            require(filled(task.get("reason")), f"{key}: missing blocker")
        if "context" in task:
            require(isinstance(task["context"], list) and all(map(filled, task["context"])),
                    f"{key}: invalid context")
        if "audit_question" in task or status == "audit" or "approval" in task:
            require(filled(task.get("audit_question")), f"{key}: missing audit question")
        if "relay" in task:
            relay = task["relay"]
            require(isinstance(relay, dict) and filled(task.get("attempt")), f"{key}: missing relay binding")
            packet = dict(contract(plan, task), attempt=task["attempt"])
            if "baseline" in task:
                packet["baseline"] = task["baseline"]
            require(relay.get("card") == digest(packet), f"{key}: stale assignment")
            if status in ("review", "audit", "done"):
                require(filled(relay.get("revision")), f"{key}: freeze a candidate first")
        if status in ("audit", "done"):
            proof = task.get("proof")
            require(isinstance(proof, dict) and filled(proof.get("revision")),
                    f"{key}: missing verified revision")
            if "relay" in task:
                require(proof["revision"] == task["relay"]["revision"], f"{key}: wrong verified candidate")
            if task["kind"] == "compute":
                require(isinstance(proof.get("run"), dict), f"{key}: missing run record")
                verify_run(task, proof["run"])
                if "job_group" in plan or "job_group" in proof["run"]:
                    require(proof["run"].get("job_group") == job_group(plan), f"{key}: wrong job group")
                if "acceptance" in task or "roadmap" in plan:
                    require(proof["run"].get("contract") == digest(contract(plan, task)),
                            f"{key}: run bound to another contract")
                if "host" in plan or "host" in proof["run"]:
                    h = proof["run"].get("host", {})
                    require(isinstance(h, dict) and all(h.get(k) == v for k, v in
                            plan.get("host", hosts.LOCAL).items()), f"{key}: wrong execution host")
                    reserve = h.get("reserve_cores")
                    require(type(reserve) is int and reserve >= (hosts.OFFICE_CORES if h["kind"] == "local" else 0)
                            and len(h.get("reserved_cpu_ids", [])) >= reserve
                            and not set(h["reserved_cpu_ids"]).intersection(proof["run"]["cpu_ids"]),
                            f"{key}: invalid office CPU reservation")
            results = proof.get("results")
            require(isinstance(results, list) and len(results) == len(task["checks"]),
                    f"{key}: need one evidence entry per check")
            for result in results:
                check_evidence(key, result)
                if task["kind"] == "inspection":
                    require(result["kind"] == "inspection", f"{key}: commands require compute tasks")
        if status == "done" and "audit_question" in task:
            approval = task.get("approval")
            require(isinstance(approval, dict) and approval.get("decision") == "approved"
                    and all(filled(approval.get(f)) for f in ("by", "source", "time"))
                    and approval.get("review_id") == review_id(plan, task),
                    f"{key}: missing or stale human approval")
        tasks[key] = task

    if "queue" in plan:
        validate_queue(plan["queue"], tasks)
    graph = {key: t["needs"] for key, t in tasks.items()}
    for key, deps in graph.items():
        missing = set(deps).difference(tasks)
        require(not missing, f"{key}: unknown dependencies {missing}")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        raise ValueError(f"dependency cycle: {' -> '.join(exc.args[1])}") from exc
    return tasks


def validate_queue(q, tasks):
    require(isinstance(q, dict) and set(q) <= {"workspace", "work", "verification", "accept"}
            and filled(q.get("workspace")) and (q["workspace"] == "." or Path(q["workspace"]).is_absolute()),
            "queue needs workspace (absolute path or .)")
    work, verify, accept = q.get("work", []), q.get("verification", {}), q.get("accept", [])
    for ids in (work, accept):
        require(isinstance(ids, list) and all(map(filled, ids)) and len(set(ids)) == len(ids),
                "queue IDs must be unique lists")
    require(isinstance(verify, dict) and all(filled(v) and v not in ("auto", "unknown", "pending")
            for v in verify.values()), "verification needs frozen candidate revisions")
    allowed = set(work) | set(verify)
    require(allowed and allowed <= tasks.keys() and not set(work).intersection(verify)
            and set(accept) <= allowed, "unknown, ambiguous or missing queue authorization")
    require(len({k.casefold() for k in tasks}) == len(tasks) and
            all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", k) for k in allowed),
            "queue needs unambiguous ASCII task IDs")
    for k in accept:
        require("audit_question" not in tasks[k] and "acceptance" not in tasks[k],
                f"{k}: audit and blueprint acceptance require their original gates")
    for k, t in tasks.items():
        link = t.get("relay", {})
        if "worker" in link:
            require(k in work and filled(link["worker"]), f"{k}: invalid Work claim")
        if "verifier" in link:
            require(filled(link["verifier"]) and link.get("worker") != link["verifier"]
                    and ("worker" in link or (k in verify and verify[k] == link.get("revision"))),
                    f"{k}: invalid independent review")


def conflicts(left, right):
    # Paths are project-relative. A read may cover an entire subtree.
    for a, b in ((left, right), (right, left)):
        for write in a["writes"]:
            x = write.casefold() + "/"
            for path in b["reads"] + b["writes"]:
                y = path.casefold() + "/"
                if x.startswith(y) or y.startswith(x):
                    return True
    return False


def awaiting_gate(task):
    return task["state"] == "review" and bool(task.get("relay", {}).get("report"))


def forecast(tasks, pool, audit):
    """List scheduling with bottom levels. No auto-approval or state changes."""
    order = list(TopologicalSorter({k: t["needs"] for k, t in tasks.items()}).static_order())
    children = {k: [] for k in tasks}
    for k in order:
        for d in tasks[k]["needs"]:
            children[d].append(k)
    duration = {k: tasks[k]["estimate_s"] for k in tasks}
    rank = {}
    for k in reversed(order):
        rank[k] = duration[k] + max((rank[n] for n in children[k]), default=0)
    todo = sorted([k for k in tasks if tasks[k]["state"] == "todo"], key=lambda k: -rank[k])
    live = {k: duration[k] for k in tasks if tasks[k]["state"] in ("active", "review")
            and not awaiting_gate(tasks[k])}
    done = {k for k in tasks if tasks[k]["state"] == "done"}
    held = set(audit) | {k for k, t in tasks.items() if t["state"] == "submitted" or awaiting_gate(t)}
    slots = {k: [0, t] for k, t in live.items()}
    now = 0
    while todo or live:
        waiting = []
        for k in todo:
            task = tasks[k]
            if (not done.issuperset(task["needs"])
                    or any(conflicts(task, tasks[x]) for x in (*live, *held))
                    or not fits(pool, [tasks[x] for x in live] + [task])):
                waiting.append(k)
                continue
            live[k] = now + duration[k]
            slots[k] = [now, live[k]]
        todo = waiting
        if not live:
            break
        now = min(live.values())
        for k in [x for x, end in live.items() if end == now]:
            del live[k]
            if "audit_question" in tasks[k]:
                held.add(k)
            else:
                done.add(k)
    return rank, dict(slots_s=slots, elapsed_s=now, serial_s=sum(duration[k] for k in slots),
                      allocated_core_s=sum(duration[k] * tasks[k]["ncore"] for k in slots),
                      allocated_gpu_s=sum(duration[k] * tasks[k]["ngpus"] for k in slots),
                      deferred=sorted(set(tasks) - set(slots) - done),
                      awaiting_audit=sorted(k for k in held if tasks[k]["state"] != "submitted"
                                            and not awaiting_gate(tasks[k])))


def schedule(plan):
    tasks = validate(plan)
    reported = [k for k, t in tasks.items() if awaiting_gate(t)]
    busy = [k for k, t in tasks.items() if t["state"] in ("active", "review") and k not in reported]
    audit = {k: {"question": t["audit_question"], "revision": t["proof"]["revision"],
                 "review_id": review_id(plan, t)}
             for k, t in tasks.items() if t["state"] == "audit"}
    submitted = [k for k, t in tasks.items() if t["state"] == "submitted"]
    reserved = busy + list(audit) + submitted + reported
    pool = plan["pool"]
    running = [tasks[key] for key in busy]
    require(fits(pool, running), "active tasks exceed CPU budget or share a GPU")
    wave_jobs = running.copy()
    ready, wave, waiting, blocked, finished = [], [], {}, {}, []
    for key, task in tasks.items():
        state = task["state"]
        deps = [k for k in task["needs"] if tasks[k]["state"] != "done"]
        if state == "blocked":
            blocked[key] = task["reason"]
            continue
        if deps:
            require(state == "todo", f"{key}: incomplete dependencies {deps}")
            waiting[key] = {"needs": deps}
            continue
        if state == "done":
            finished.append(key)
            continue
        owners = [k for k in reserved if k != key and conflicts(task, tasks[k])]
        if owners:
            require(state == "todo", f"{key}: active conflict with {owners}")
            waiting[key] = {"conflicts": owners}
        elif state == "todo":
            if not fits(pool, running + [task]):
                waiting[key] = {"resources": task["name"]}
                continue
            ready.append(key)
            if fits(pool, wave_jobs + [task]) and not any(conflicts(task, tasks[k]) for k in wave):
                wave.append(key)
                wave_jobs.append(task)
    available = {"ncore": pool["ncore"] - sum(t["ncore"] for t in running),
                 "gpu_ids": sorted(set(pool.get("gpu_ids", [])) -
                                   {i for t in running for i in t.get("gpu_ids", [])})}
    preview = {}
    if all("estimate_s" in t for t in tasks.values()):
        weights, preview = forecast(tasks, pool, audit)
        wave = []
        chosen = running.copy()
        for key in sorted(ready, key=lambda x: -weights[x]):
            job = tasks[key]
            if fits(pool, chosen + [job]) and not any(conflicts(job, x) for x in chosen):
                wave.append(key)
                chosen.append(job)
    return {**({"forecast": preview} if preview else {}),
            **({"roadmap": plan["roadmap"]} if "roadmap" in plan else {}),
            "audit": audit, "available": available, "ready": ready, "wave": wave,
            "busy": busy, "submitted": submitted, "reported": reported, "waiting": waiting,
            "blocked": blocked, "done": finished}, tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--card", metavar="ID")
    parser.add_argument("--snapshot", type=Path, help="record a Git baseline outside the repository")
    parser.add_argument("--markdown", action="store_true", help="export a portable Markdown card")
    parser.add_argument("--attempt", help="unique assignment ID, required for Markdown")
    args = parser.parse_args()
    if (args.snapshot or args.markdown or args.attempt) and not args.card:
        parser.error("card options need --card")
    if args.markdown and not filled(args.attempt):
        parser.error("--markdown needs --attempt")
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    result, tasks = schedule(plan)
    import rounds
    path = args.plan.resolve()
    if rounds.enabled(path.parent):
        rounds.current(path.parent, plan, path.name)
    verify_ledger(plan, args.plan.parent)
    if not args.card:
        from relay import inbox
        result["inbox"] = inbox(args.plan.resolve().parent, plan)
        if rounds.enabled(path.parent) and "queue" in plan:
            import claims
            result["queue"] = {role: claims.options(plan, result, role) for role in ("work", "verification")}
    if args.card:
        require(args.card in result["ready"], f"{args.card} is not ready")
        task = tasks[args.card]
        result = contract(plan, task)
        if args.attempt:
            result["attempt"] = args.attempt
        if args.snapshot:
            result["baseline"] = begin(args.snapshot, task["writes"], args.card)
    print(handoff(result) if args.markdown else json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(f"board: {exc}")
