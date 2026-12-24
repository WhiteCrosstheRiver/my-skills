"""Published planning rounds and recoverable Markdown views over Work receipts."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
import re
import time

import board
import plans
import team
from board import require
from journal import local, plain, read, write

HEADER = "<!-- engkit:rounds-v1 -->\n"


@contextmanager
def locked(root, name=".rounds.lock"):
    # Work must be able to checkpoint even while run_job holds .compute.lock.
    # The OS releases this short lock if a writer is interrupted.
    with local(root, name).open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def owned(path):
    if not path.exists():
        return False
    with path.open("rb") as f:
        return f.readline(128) == HEADER.encode()


def enabled(root):
    return any(owned(local(root, n)) for n in ("plan_current.md", "plan.md", "progress_current.md"))


def stamp(plan):
    m = plan["roadmap"]
    return f"v{m['version']}-r{m['revision']}"


def duration(seconds):
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return " ".join(f"{n}{u}" for n, u in ((h, "h"), (m, "m"), (s, "s")) if n) or "0s"


def interval(task):
    return max(1, min(900, task["estimate_s"] // 3))


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def render(record):
    plan = record["plan"]
    key, m = stamp(plan), plan["roadmap"]
    f = board.schedule(plan)[0]["forecast"]
    lines = [f"# {key} · {plain(plan['goal'])}", "", f"发布依据 · {plain(record['reason'])}",
             f"任务板 {plain(record.get('board', 'plan.json'))} · 冻结于 {record['frozen_at']} · [任务快照](plans/{key}.json)", "",
             "大版本 · " + plain(m["major"]), "中版本 · " + plain(m["minor"]),
             "小版本 · " + plain(m["patch"]), "", "约束 · " + plain(plan["constraints"]), "",
             f"预计并行墙钟 **{duration(f['elapsed_s'])}**，串行 {duration(f['serial_s'])}。"
             "仅计可排任务，另计排队和审计。超时先存档复盘。历史未完项不自动续做。",
             "未计入 · " + (", ".join(map(plain, f["deferred"])) or "无"), "",
             "| 卡 | 本轮目标 | 依赖 | 预计 | 最长存档间隔 | CPU / GPU |",
             "|---|---|---|---|---|---|"]
    # Frozen legacy plans must still render byte-for-byte for current() validation.
    if "participants" in record:
        lines.insert(2, "计划参与者 · " + plain(team.label(team.validate(record["participants"], "lead"))))
    if "job_group" in plan:
        lines.insert(2, f"作业组 `{plan['job_group']}` · 每次提交前查看主机占用，资源冲突时等待。")
    if "queue" in plan:
        q = plan["queue"]
        def listed(keys):
            return ", ".join(map(plain, keys)) or "无"
        lines[2:2] = ["## 自主领取（发布不启动作业）", "",
                      "工作区 · " + plain(q["workspace"]),
                      "Work 可领 · " + listed(q.get("work", [])),
                      "Verify 可领 · 上述 Work 的已交候选。另有独立验证卡 · " + listed(q.get("verification", {})),
                      "允许独立复核后按证据签收 · " + listed(q.get("accept", [])),
                      "其余保留 Lead 或原生审计。调用角色后使用 relay.py claim，每次只领一张。", ""]
    for t in plan["tasks"]:
        lines.append(f"| {plain(t['id'])} | {plain(t['goal'])} | {plain(', '.join(t['needs']) or '—')} "
                     f"| {duration(t['estimate_s'])} | {duration(interval(t))} "
                     f"| {t['ncore']} / {t['ngpus']} |")
    for t in plan["tasks"]:
        if "delegation" in t:
            lines.extend(["", f"**{plain(t['id'])}** · " + plain(team.brief(t["delegation"]))])
    return "\n".join(lines) + f"\n\n<!-- published {key} {record['fingerprint']} -->\n"


def tail(path, size):
    with path.open("rb") as f:
        f.seek(max(0, os.fstat(f.fileno()).st_size - size))
        return f.read()


def current(root, plan, filename=None):
    require("roadmap" in plan, "read plan_current.md and use the published board")
    key = stamp(plan)
    snap = local(root, f"plans/{key}.json")
    require(snap.exists(), "unpublished revision, read plan_current.md")
    record = read(snap)
    if filename is not None:
        require(record.get("board", filename) == filename, "wrong board file, read plan_current.md")
    frozen = record["plan"]
    require(record["fingerprint"] == board.digest(frozen) and stamp(frozen) == key,
            "changed planning snapshot")
    # Runtime state, attempts and evidence may evolve. Planning inputs may not.
    def contracts(p):
        return [board.contract(p, t) for t in p["tasks"]]
    require(board.digest(contracts(plan)) == board.digest(contracts(frozen)), "plan changed, publish a revision")
    body = render(record).encode()
    require(local(root, "plan_current.md").read_bytes() == HEADER.encode() + body
            and tail(local(root, "plan.md"), len(body)) == body,
            "stale plan or damaged current view, check the last published revision")
    return key


def append(path, body):
    with path.open("ab") as f:
        if f.tell() == 0:
            f.write(HEADER.encode())
        f.write(("\n" + body).encode())


def publish(path, plan, reason, participants=None):
    root = path.parent
    require("roadmap" in plan and all("estimate_s" in t for t in plan["tasks"]),
            "publish requires roadmap and estimate_s on every task")
    require(board.filled(reason), "provide the planning rationale")
    key = stamp(plan)
    history, view = local(root, "plan.md"), local(root, "plan_current.md")
    for p in (history, view, local(root, "progress.md"), local(root, "progress_current.md")):
        require(not p.exists() or owned(p), f"preserve existing {p.name}, use a dedicated board directory")
    if history.exists():
        match = re.search(rb"<!-- published (v[\d.]+-r\d+) [0-9a-f]{64} -->\n\Z", tail(history, 200))
        require(match, "incomplete plan history, reconcile the last entry first")
        old = match[1].decode()
        require(tuple(map(int, re.findall(r"\d+", key))) >= tuple(map(int, re.findall(r"\d+", old))),
                "publish a newer version or revision")
    else:
        require(not view.exists(), "missing plan history")
        old = None
    snap = local(root, f"plans/{key}.json")
    if key != old and "queue" in plan:
        import claims
        claims.workspace(root, plan)
        q = plan["queue"]
        allowed = set(q.get("work", [])) | set(q.get("verification", {}))
        for task in plan["tasks"]:
            if task["id"] in allowed:
                require(task["state"] == "todo" and not {"attempt", "relay", "proof"}.intersection(task),
                        "only fresh todo tasks may enter the new queue")
    if not snap.exists():
        require(key != old, "missing frozen snapshot")
        plans.freeze(path, reason, participants)
    record = read(snap)
    if participants is not None and participants != team.unknown("lead"):
        require(record.get("participants") == participants, "different plan participants, publish a revision")
    require(record.get("board", path.name) == path.name, "wrong board file for snapshot")
    require(record["fingerprint"] == board.digest(record["plan"]) and record["reason"] == reason,
            "snapshot or rationale differs, publish a revision")
    body = render(record)
    if key != old:
        require(record["fingerprint"] == board.digest(plan), "snapshot differs from the proposed plan")
        append(history, body)
    else:
        require(tail(history, len(body.encode())) == body.encode(), "changed plan history")
        require([board.contract(plan, t) for t in plan["tasks"]] ==
                [board.contract(record["plan"], t) for t in record["plan"]["tasks"]], "changed plan")
    write(view, HEADER + body)
    return key


def clock(root, task, msg):
    if not msg["seq"] or msg["role"] != "work" or "estimate_s" not in task:
        return {}
    last = local(root, msg["path"]).stat().st_mtime
    first = local(root, f"handoffs/{task['id']}/{task['attempt']}/work-01.md").stat().st_mtime
    running = msg["status"] == "progress"
    now = time.time() if running else last
    due = first + task["estimate_s"]
    return dict(start=utc(first), updated=utc(last), due=utc(due), elapsed_s=max(0, int(now-first)),
                estimate_s=task["estimate_s"], overdue=now >= due,
                silent=running and now - last > interval(task))


def refresh(root, plan, work, parse_receipt):
    """Reconcile all unseen receipts, including file-only posts and interrupted writes."""
    key = current(root, plan)
    history = local(root, "progress.md")
    view = local(root, "progress_current.md")
    for p in (history, view):
        require(not p.exists() or owned(p), f"unmanaged {p.name}")
    heading = f"## {key}\n"
    # Read only this round, even if previous rounds span years.
    size, data = 8192, b""
    if history.exists():
        while True:
            data = tail(history, size)
            if heading.encode() in data or len(data) < size:
                break
            size *= 2
    if heading.encode() not in data:
        append(history, heading)
        data = b""
    entries = data.rsplit(heading.encode(), 1)[-1]
    known = set(re.findall(rb"<!-- logged ([^ ]+) -->", entries))
    feedback_paths = set(re.findall(rb"<!-- feedback ([^ ]+) -->", entries))
    lines = [f"# {key} · Work 进展", "", "[当前计划](plan_current.md) · [全部进展](progress.md)",
             "以首份回执的文件时间起算，UTC。静态快照，接班重新检查作业。", ""]
    if "queue" in plan:
        lines.extend(["[交接总览与独立复核证据](handoffs/overview.md) · 下方分列任务状态和 Work 最后回执。", ""])
    for task, msg in work:
        label = f"{task['id']} / {task['attempt']}"
        lines.append("## " + plain(label))
        if "queue" in plan:
            state = task["state"]
            current_state = {"active": "已领取", "submitted": "待独立复核", "review": "复核中",
                             "audit": "待人工决定", "blocked": "已暂停", "done": "已验收"}.get(state, state)
            if board.awaiting_gate(task):
                current_state = "复核报告已交，待原流程签收"
            if state == "active" and msg.get("status") in ("failed", "interrupted", "blocked", "invalid"):
                current_state = "异常或中断，待核实作业"
            lines.append(f"- 任务板 · **{current_state}** (`{state}`)")
        if "pause" in msg:
            state = "已收到中断回执，待核实作业" if msg.get("status") == "interrupted" else "已请求暂停，待回执"
            lines.append(f"- [{state}]({msg['pause']})")
        if not msg.get("seq"):
            lines.append(plain(msg.get("summary", "尚无开工记录，先核实现场")) + "\n")
            continue
        last_feedback = None
        for seq in range(1, msg["seq"] + 1):
            name = f"handoffs/{task['id']}/{task['attempt']}/work-{seq:02d}.md"
            if name.encode() in known:
                if name.encode() in feedback_paths:
                    last_feedback = name
                continue
            p = local(root, name)
            try:
                item = parse_receipt(task, p.read_text(encoding="utf-8-sig"))
            except (ValueError, KeyError, TypeError):
                continue  # keep partial receipts for inspection, never endorse them
            feedback = ""
            if item.get("feedback"):
                last_feedback = name
                feedback = f" · 反馈 {plain(item['feedback'])} <!-- feedback {name} -->"
            append(history, f"- {utc(p.stat().st_mtime)} [{plain(label)} · {item['status']}]({name}) "
                   f"{plain(team.label(item['participants']))} · {team.MODES[item['mode']]} · "
                   f"{plain(item['summary'])} → {plain(item['next'])}{feedback} <!-- logged {name} -->\n")
        timer = msg["clock"]
        flags = (" · 超时" if timer["overdue"] else "") + (" · 缺进展更新" if timer["silent"] else "")
        lines.extend([f"- 实际参与者 · {plain(team.label(msg['participants']))} · {team.MODES[msg['mode']]}",
                      f"- Work 最后回执 · [{msg['status']}]({msg['path']}){flags} · "
                      f"{duration(timer['elapsed_s'])} / {duration(timer['estimate_s'])}",
                      f"- 开始 {timer['start']} · 更新 {timer['updated']} · 预计截止 {timer['due']}",
                      f"- {plain(msg['summary'])} → {plain(msg['next'])}"])
        if msg.get("feedback"):
            lines.append("- 反馈 · " + plain(msg["feedback"]))
        elif last_feedback:
            try:
                earlier = parse_receipt(task, local(root, last_feedback).read_text(encoding="utf-8-sig"))
                author = plain(team.label(earlier["participants"]))
                lines.append(f"- [此前最近反馈]({last_feedback}) · {author} · {plain(earlier['feedback'])}"
                             "（处理情况见后续回执）")
            except (OSError, ValueError, KeyError, TypeError):
                lines.append(f"- 此前反馈原件无法核对，检查 `{last_feedback}`")
        lines.append("")
    write(view, HEADER + "\n".join(lines) + ("\n尚无执行卡。\n" if not work else "\n"))
