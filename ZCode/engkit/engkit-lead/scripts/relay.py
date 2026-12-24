"""File-first receipts, manual dispatch and session-bound claims on a published queue."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import re
import sys
import time

import board
import claims
import incidents
import rounds
import team
from board import filled, require
from journal import dump, local, plain, read, section, write, writer
from resources import valid_name, verify_ledger

ALLOWED = {"work": ("progress", "ready", "blocked", "failed", "interrupted"),
           "verification": ("progress", "passed", "blocked", "failed")}
END = "<!-- engkit:end -->"


def folder(task):
    key, attempt = task["id"], task["attempt"]
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", key) and valid_name(attempt),
            "use ASCII task and attempt IDs")
    return f"handoffs/{key}/{attempt}"


def packet(plan, task):
    card = dict(board.contract(plan, task), attempt=task["attempt"])
    if "baseline" in task:
        card["baseline"] = task["baseline"]
    return card


def identity(plan, task):
    card = board.digest(packet(plan, task))
    require(task["relay"]["card"] == card, "assignment changed, issue a fresh attempt")
    role = "verification" if "revision" in task["relay"] else "work"
    result = dict(task=task["id"], attempt=task["attempt"], card=card, role=role)
    if claims.owner(task):
        result["session"] = claims.owner(task)
    return result


def render(message, details):
    return f"# {message['task']} · {message['role']}\n\n```json\n{dump(message)}```\n\n{details.strip()}\n\n{END}\n"


def instructions(plan, task, participants=None):
    binding = identity(plan, task)
    role = binding["role"]
    example = dict(**binding, status="progress", revision=task["relay"].get("revision", "unknown"),
                   participants=team.unknown(role), summary="填写本轮结果", next="填写下一步")
    checkpoint = ("\n\n开工、恢复、转阶段前读 plan_current.md 和 progress_current.md，核对本卡版本、尝试号和指纹。"
                  "开工先交 progress，再动手。每次检查本卡目录的 pause.md。打断、超时或改版时停在安全点，交 interrupted，"
                  "写明已做、未做、证据、活跃作业和恢复点。"
                  if role == "work" and "roadmap" in plan and "estimate_s" in task else "")
    author = plain(team.label(participants or team.unknown("lead")))
    heading = f"派工参与者 · {author}"
    delivery = "执行者没工具计算指纹时填 pending，交由负责人实测。验证者必须用卡上的版本。"
    if "session" in binding:
        heading = f"领取者 · {author} · 会话 {binding['session']} · 工作区 {plan['queue']['workspace']}"
        delivery = ("先用 --status progress 开工。交付用 --status ready --revision auto，交付后再次 claim work。"
                    if role == "work" else "按冻结版本独立复核。仅预授权的技术签收可在证据齐备时传 --proof。")
    return (f"\n\n{heading}" + checkpoint + f"\n\n## 文件交付\n先写 `{folder(task)}/{role}-01.md`。已存在就递增序号，禁止覆盖。"
            "每条 participants 用当前实际模型及推理档位，多人逐项列，未披露项填 unknown。切换时立即补记。"
            "遇到问题时加 feedback 字段写观测、证据和建议。"
            f"状态任选 {' / '.join(ALLOWED[role])}。按实际情况填写版本、结果和下一步，保留结束标志。"
            + delivery +
            "先回读文件，再给主对话一句简报。以下为回执格式。\n\n" +
            render(example, "填写差异、运行记录、失败样本或未验证项"))


def parse(text, binding, task):
    _, marker, rest = text.partition("```json\n")
    data, close, body = rest.partition("\n```")
    require(marker and close and body.strip().endswith(END), "incomplete receipt")
    details = body.strip()[:-len(END)].strip()
    require(details and details != "填写差异、运行记录、失败样本或未验证项", "missing details")
    msg = json.loads(data, object_pairs_hook=board.unique_keys)
    require(isinstance(msg, dict) and all(msg.get(k) == v for k, v in binding.items()),
            "stale task, role, attempt or card")
    require(msg.get("status") in ALLOWED[binding["role"]], "invalid status")
    require(all(filled(msg.get(k)) and len(msg[k]) <= 500 and "\n" not in msg[k]
                for k in ("revision", "summary", "next"))
            and msg["summary"] != "填写本轮结果" and msg["next"] != "填写下一步", "incomplete fields")
    if binding["role"] == "verification":
        require(task["relay"]["revision"] == msg["revision"], "wrong candidate")
    if msg["status"] in ("ready", "passed"):
        require(msg["revision"] != "unknown", "missing candidate")
    result = {k: msg[k] for k in ("status", "revision", "summary", "next")}
    role = binding["role"]
    if "session" in binding:
        result["session"] = binding["session"]
        if role == "verification" and msg["status"] == "passed" and "proof" in msg:
            result["proof"] = msg["proof"]
    result["participants"] = team.validate(msg.get("participants", team.unknown(role)), role)
    if role == "work":
        result["mode"] = team.effective(task, result["participants"][0])
    if "feedback" in msg:
        require(team.field(msg["feedback"], 1000), "feedback must be a short nonempty line")
        result["feedback"] = msg["feedback"]
    return result


def latest(root, plan, task, *, read_body=True):
    binding = identity(plan, task)
    role = binding["role"]
    base = folder(task)
    directory = local(root, base)
    card = "assignment.md" if role == "work" else "review.md"
    require(local(root, base + "/" + card).is_file(), "missing dispatch")
    result = dict(attempt=task["attempt"], role=role, path=f"{base}/{card}", status="waiting", seq=0)
    if role == "verification":
        result["revision"] = task["relay"]["revision"]
        result["next"] = "等待独立复核"
    else:
        result["next"] = "等待执行回执"
        if local(root, base + "/pause.md").is_file():
            result["pause"] = base + "/pause.md"
    receipts = []
    for path in directory.glob(role + "-*.md"):
        match = re.fullmatch(role + r"-([0-9]{2,8})\.md", path.name)
        require(match is not None, f"invalid receipt name {path.name}")
        receipts.append((int(match[1]), path.name))
    if receipts:
        seq, name = max(receipts)
        require(len(receipts) == seq == len({n for n, _ in receipts}), "receipt sequence gap or duplicate")
        path = f"{base}/{name}"
        result.update(path=path, seq=seq)
        if read_body:
            data = local(root, path).read_text(encoding="utf-8-sig")
            result.update(parse(data, binding, task))
            if role == "work" and "estimate_s" in task:
                result["clock"] = rounds.clock(root, task, result)
    return result


def pause(root, plan, task, attempt, reason, participants=None):
    require(filled(reason) and task["state"] == "active" and task.get("attempt") == attempt,
            "pause needs the active attempt and reason")
    msg = latest(root, plan, task)
    require(msg["role"] == "work" and msg["status"] in ("waiting", "progress"),
            "work already stopped or handed over")
    name = folder(task) + "/pause.md"
    path = local(root, name)
    if not path.exists():
        write(path, f"# {rounds.stamp(plan)} · {task['id']} / {attempt}\n\n"
              f"{plain(team.label(participants or team.unknown('lead')))}\n\n"
              f"{rounds.utc(time.time())} · {plain(reason)}\n\n停止新增工作，安全存档后交 interrupted。\n", new=True)
    return name


def check(root, plan, task, attempt, card, *, launching=False, session=None):
    claims.check_owner(task, session)
    if task["state"] == "review" and claims.owner(task):
        require(task.get("attempt") == attempt and task["relay"]["card"] == card, "stale review")
        msg = latest(root, plan, task)
        require(msg["status"] in ("waiting", "progress"), "review stopped")
        if task["relay"].get("worker"):
            claims.verify_submission(root, plan, task)
        return msg
    require(task["state"] == "active" and task.get("attempt") == attempt
            and task.get("relay", {}).get("card") == card, "stale or inactive assignment")
    msg = latest(root, plan, task)
    require(msg["role"] == "work" and msg["status"] in ("waiting", "progress"),
            "work stopped, return to Lead")
    require("pause" not in msg, "pause requested, post interrupted at a safe point")
    require(not launching or msg["seq"], "post an opening checkpoint before starting a job")
    require(not msg.get("clock", {}).get("overdue"), "estimate exceeded, checkpoint and return to Lead")
    return msg


def refresh_work(root, plan):
    work = []
    for task in plan["tasks"]:
        if "relay" not in task:
            continue
        if "revision" in task["relay"]:
            if "work" not in task["relay"]:
                continue  # direct verification
            task = dict(task, relay={k: v for k, v in task["relay"].items() if k != "revision"})
        try:
            msg = latest(root, plan, task)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            msg = dict(status="invalid", summary=f"回执无效，暂停核查 · {exc}")
        work.append((task, msg))
    rounds.refresh(root, plan, work, lambda t, data: parse(data, identity(plan, t), t))


def inbox(root, plan):
    results = {}
    for task in plan["tasks"]:
        if "relay" not in task or task["state"] not in ("active", "submitted", "review", "blocked"):
            continue
        try:
            results[task["id"]] = latest(root, plan, task)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            results[task["id"]] = dict(status="invalid", summary=str(exc), next="核对回执，禁止推进")
    return results


def post(root, plan, task, msg, details):
    require(task["state"] in ("active", "review"), "closed assignment")
    binding = identity(plan, task)
    msg = dict(msg)
    msg.setdefault("participants", team.unknown(binding["role"]))
    if "session" in binding and binding["role"] == "work" and msg["status"] == "ready":
        require(msg["revision"] == "auto", "submit claimed Work with --revision auto")
        msg["revision"] = claims.candidate(root, plan, task, msg["summary"], details)
    data = render(msg, details)
    parse(data, binding, task)
    current = latest(root, plan, task, read_body=False)
    if current["seq"] and local(root, current["path"]).read_bytes() == data.encode("utf8"):
        return current["path"]
    if "session" in binding:
        previous = latest(root, plan, task)
        require(previous["status"] in ("waiting", "progress"), "claimed attempt already stopped")
        if binding["role"] == "work" and msg["status"] == "ready":
            require(previous["seq"] and not previous["clock"]["overdue"],
                    "post an opening checkpoint first, interrupt if overdue")
    if binding["role"] == "work" and rounds.enabled(root):
        require("pause" not in current or msg["status"] == "interrupted",
                "pause requested, post interrupted at a safe point")
        if current["seq"]:
            require(latest(root, plan, task)["status"] != "interrupted", "interrupted attempt, request a new card")
    seq = current["seq"] + 1
    name = f"{folder(task)}/{binding['role']}-{seq:02d}.md"
    write(local(root, name), data, new=True)
    return name


def assign(path, plan, task, attempt, revision=None, snapshot=None, participants=None, *, session=None):
    root = path.parent
    require(task["id"] in board.schedule(plan)[0]["ready"], "not ready")
    require(revision is None or (filled(revision) and revision not in ("unknown", "pending")), "missing candidate")
    task["attempt"] = attempt
    base = folder(task)
    require(not local(root, base).exists(), "attempt already issued")
    task.pop("baseline", None)
    if snapshot:
        require(not root.is_relative_to(Path.cwd().resolve()), "keep the board outside the audited worktree")
        task["baseline"] = board.begin(snapshot, task["writes"], task["id"])
    card = packet(plan, task)
    task.update(state="active", relay={"card": board.digest(card)})
    if session:
        task["relay"]["verifier" if revision else "worker"] = session
    if revision:
        task["state"] = "review"
        task["relay"]["revision"] = revision
    board.schedule(plan)
    name = base + ("/review.md" if revision else "/assignment.md")
    text = board.handoff(card) + instructions(plan, task, participants)
    if revision:
        text += f"\n\n冻结候选 {revision}，独立验证。\n"
    write(local(root, name), text, new=True)
    write(path, dump(plan))
    return name


def review(path, plan, task, revision, participants=None, *, session=None):
    current = latest(path.parent, plan, task)
    if task["relay"].get("worker"):
        require(session and session != task["relay"]["worker"], "independent claim required")
    require(task["state"] in ("active", "submitted") and current["status"] == "ready" and "pause" not in current
            and filled(revision) and revision not in ("pending", "unknown")
            and current["revision"] in (revision, "pending"), "need a ready receipt for this candidate")
    task["state"] = "review"
    task["relay"]["revision"] = revision
    task["relay"]["work"] = current["path"]
    if session:
        task["relay"]["verifier"] = session
    board.schedule(plan)
    name = folder(task) + "/review.md"
    text = board.handoff(packet(plan, task)) + f"\n\n冻结候选 {revision}，独立验证。"
    write(local(path.parent, name), text + instructions(plan, task, participants), new=True)
    write(path, dump(plan))
    return name


def sync(root, plan):
    schedule, tasks = board.schedule(plan)
    verify_ledger(plan, root)
    boxes = inbox(root, plan)
    managed = rounds.enabled(root)
    if managed:
        refresh_work(root, plan)
    count, repeated = incidents.refresh(root)
    overview = ["执行者和验证者分别交回执。只有预授权技术项可在独立证据通过后自动签收，其余沿用原门禁。", "",
                "| 任务 | 当前进度 | 最新记录 | 下一步 |", "|---|---|---|---|"]
    brief = ["## 接班速览", "", "[任务与回执](handoffs/overview.md) · 可并行派工 " +
             (", ".join(plain(x) for x in schedule["wave"]) or "暂无"), ""]
    if managed:
        brief.extend(["[当前计划](plan_current.md) · [当前进度](progress_current.md)", ""])
    queue = {}
    if managed and "queue" in plan:
        queue = {role: claims.options(plan, schedule, role) for role in ALLOWED}
        brief.extend(["自主领取候选（领取时复查资源与版本）", "",
                      "- Work · " + (", ".join(queue["work"]) or "暂无"),
                      "- Verify · " + (", ".join(queue["verification"]) or "暂无"), ""])
    states = {"active": "执行中", "todo": "待派工", "submitted": "候选已交，待 Verify 领取", "review": "独立复核中",
              "audit": "待人决定", "blocked": "已暂停", "done": "已验收"}
    labels = {"progress": "进展", "interrupted": "已打断，核实作业后复盘",
              "ready": "候选已交付", "passed": "复核报告通过，待签收",
              "failed": "报告失败", "blocked": "遇到阻塞", "invalid": "回执无效", "waiting": "等回执"}
    for key, task in tasks.items():
        msg = boxes.get(key, {})
        state = task["state"]
        status = labels.get(msg.get("status"), "")
        if msg.get("status") == "progress":
            clock = msg.get("clock", {})
            status += (" · 超时" if clock.get("overdue") else "") + (" · 缺进展更新" if clock.get("silent") else "")
        display_state = states[state]
        if board.awaiting_gate(task):
            display_state = "复核报告已交，待原流程签收"
        if state == "todo" and any(key in ids for ids in queue.values()):
            display_state = "可自主领取"
        if msg.get("status") == "interrupted":
            display_state = "已打断，待核实"
        elif "pause" in msg:
            display_state = status = "已请求暂停，待回执"
        elif state == "active" and msg.get("status") == "waiting":
            display_state = "已派发，未报开工"
        elif state == "active" and msg.get("status") in ("blocked", "failed", "invalid", "ready"):
            display_state = status
        short_status = status or states[state]
        summary = msg.get("summary", task.get("reason", ""))
        if "participants" in msg:
            summary = team.label(msg["participants"]) + " · " + summary
        if msg.get("feedback"):
            summary += " · 反馈 " + msg["feedback"]
        action = msg.get("next") or (task.get("audit_question") if state == "audit" else None)
        if "pause" in msg and msg["status"] != "interrupted":
            action = "等安全存档并核实后台作业"
        if not action and key in schedule["waiting"]:
            pending = schedule["waiting"][key]
            action = ("等 " + ", ".join(pending["needs"]) if "needs" in pending else
                      "避开 " + ", ".join(pending["conflicts"]) if "conflicts" in pending else "等待计算资源")
        action = action or ("可派工" if key in schedule["ready"] else "—")
        if "path" in msg:
            status = f"[{msg['attempt']} · {status}]({msg['path'][len('handoffs/'):]})"
        if state in ("audit", "done"):
            proof = task["proof"]
            status = "版本 " + plain(proof["revision"][:12])
            if task.get("relay", {}).get("verifier") and task["relay"].get("verification"):
                base = folder(task)
                receipt = task["relay"]["verification"]
                require(re.fullmatch(re.escape(base) + r"/verification-\d{2,8}\.md", receipt),
                        "invalid verification receipt path")
                status += (f" · [复核回执]({receipt.removeprefix('handoffs/')})"
                           f" · [证据]({base.removeprefix('handoffs/')}/proof.json)")
            if task["kind"] == "compute":
                run = proof["run"]["run_id"]
                status += f" · [{plain(run)}](../runs/{run}.json)"
        record = " · ".join(filter(None, (status, plain(summary)))) or "—"
        overview.append(f"| {plain(key)} · {plain(task['goal'])} | {display_state} | {record} | {plain(action)} |")
        if msg or state in ("audit", "blocked", "review", "active"):
            brief.append(f"- {plain(key)} · {short_status} · {plain(summary or task['goal'])} → {plain(action)}")
    if count:
        history = f"[失败档案]({incidents.BASE}/index.md) · {count} 类症状，{repeated} 类复发 · [诊断](diagnostics.md)"
        if repeated:
            history += " · [复发提醒](lessons.md)"
        brief.extend(["", history])
        overview.extend(["", f"[历史失败与建议](../diagnostics.md) · {count} 类症状，{repeated} 类复发"])
    section(root, "handoffs/overview.md", "任务交接", "overview", overview)
    section(root, "memory.md", "项目记忆", "relay", brief)
    return dict(inbox=boxes, wave=schedule["wave"], queue=queue, symptoms=count, recurring=repeated)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    for action in ("publish", "claim", "check", "pause", "sync", "assign", "review", "post", "diagnose"):
        arg = sub.add_parser(action)
        arg.add_argument("plan", type=Path)
        if action != "sync":
            team.options(arg)
        if action in ("claim", "check", "post"):
            arg.add_argument("--session", help="stable host session ID, defaults to ENGKIT_SESSION")
        if action in ("assign", "review", "post", "check", "pause"):
            arg.add_argument("task")
        if action in ("publish", "pause"):
            if action == "pause":
                arg.add_argument("attempt")
            else:
                arg.add_argument("--require-queue", action="store_true",
                                 help="refuse to publish a dispatchable round without a claim list")
            arg.add_argument("--reason", required=True)
        elif action == "claim":
            arg.add_argument("role", choices=ALLOWED)
            arg.add_argument("--task", help="only claim this task, never substitute another")
        elif action == "check":
            arg.add_argument("attempt")
            arg.add_argument("--card", required=True)
        elif action == "assign":
            arg.add_argument("attempt")
            arg.add_argument("--verify", metavar="REVISION")
            arg.add_argument("--snapshot", type=Path)
        elif action == "review":
            arg.add_argument("revision")
        elif action == "post":
            arg.add_argument("attempt")
            arg.add_argument("role", choices=ALLOWED)
            arg.add_argument("--feedback")
            arg.add_argument("--proof", action="store_true", help="attach the independent proof.json")
            for field in ("card", "status", "revision", "summary", "next", "details"):
                arg.add_argument("--" + field, required=True)
        elif action == "diagnose":
            arg.add_argument("group")
            for field in ("prefer", "why", "fallback", "switch"):
                arg.add_argument("--" + field, required=field in ("prefer", "why"))
        else:
            arg.add_argument("--wait", type=int, default=0, help="seconds to watch for a receipt change")
    args = parser.parse_args()
    if args.action != "sync":
        role = args.role if args.action in ("claim", "post") else "work" if args.action == "check" else "lead"
        participants = team.actual(args, role)
    path = args.plan.resolve(strict=True)
    root = path.parent
    managed = rounds.enabled(root)
    if args.action == "claim":
        require(managed, "claim requires a published development board")
        with rounds.locked(root), writer(root, optional=True) as acquired:
            if not acquired:
                print(dump(dict(status="waiting", reason="board writer busy, inspect jobs and retry")))
                return
            plan = read(path)
            board.schedule(plan)
            rounds.current(root, plan, path.name)
            verify_ledger(plan, root)
            result = claims.claim(path, plan, args.role, args.session, participants, only=args.task)
            if "queue" in plan:
                sync(root, plan)
            print(dump(result))
        return
    if args.action in ("check", "post", "pause"):
        with rounds.locked(root) if managed and args.action != "check" else nullcontext():
            plan = read(path)
            task = board.schedule(plan)[1][args.task]
            if managed or args.action in ("check", "pause"):
                rounds.current(root, plan, path.name)
            if args.action == "check":
                result = check(root, plan, task, args.attempt, args.card, session=args.session)
                if claims.owner(task):
                    result["next_action"] = ("open_checkpoint" if result["role"] == "work" and not result["seq"]
                                             else "verify_candidate" if result["role"] == "verification"
                                             else "resume_from_checkpoint")
                if result["role"] == "work":
                    result["execution_mode"] = team.effective(task, participants[0])
                print(dump(result))
                return
            if args.action == "pause":
                print(pause(root, plan, task, args.attempt, args.reason, participants))
                refresh_work(root, plan)
                return
            msg = {k: vars(args)[k] for k in ("task", "attempt", "role", "card", "status", "revision", "summary", "next")}
            msg["participants"] = participants
            if claims.owner(task):
                require(managed, "unpublished board")
                claims.check_owner(task, args.session)
                msg["session"] = claims.owner(task)
                if (args.role == "verification" and args.status == "passed" and not args.proof
                        and task["relay"].get("worker")):
                    claims.verify_submission(root, plan, task)
            if args.proof:
                require(managed and args.role == "verification" and args.status == "passed"
                        and task["state"] == "review" and claims.owner(task), "need claimed independent review")
                msg["proof"] = claims.prepare_proof(root, plan, task)
            if args.feedback is not None:
                msg["feedback"] = args.feedback
            print(post(root, plan, task, msg, args.details))
            if managed and claims.owner(task) and args.status != "progress":
                with writer(root, optional=True) as acquired:
                    if acquired:
                        progress = claims.advance(path, plan)
                        sync(root, plan)
                        if args.task in progress["issues"]:
                            sys.exit("receipt saved, transition held: " + progress["issues"][args.task])
                        return
            if managed and args.role == "work":
                refresh_work(root, plan)
        return
    if args.action == "sync" and args.wait:
        until = time.monotonic() + args.wait
        def signals():
            return {k: {field: value for field, value in v.items() if field != "clock"}
                    for k, v in inbox(root, read(path)).items()}
        before = signals()
        while time.monotonic() < until and any(x["status"] in ("waiting", "progress") for x in before.values()):
            time.sleep(min(1, max(0, until - time.monotonic())))
            if signals() != before:
                break
    with writer(root), rounds.locked(root) if managed or args.action == "publish" else nullcontext():
        plan = read(path)
        _, tasks = board.schedule(plan)
        verify_ledger(plan, root)
        if args.action == "publish":
            require(not args.require_queue or "queue" in plan, "missing queue, list all authorized tasks first")
            rounds.publish(path, plan, args.reason, participants)
        elif managed:
            rounds.current(root, plan, path.name)
            if args.action == "sync" and "queue" in plan:
                issues = claims.advance(path, plan)["issues"]
                if issues:
                    print(dump(issues), file=sys.stderr)
        if args.action == "assign":
            print(assign(path, plan, tasks[args.task], args.attempt, args.verify, args.snapshot, participants))
        elif args.action == "review":
            if managed:
                refresh_work(root, plan)
            print(review(path, plan, tasks[args.task], args.revision, participants))
        elif args.action == "diagnose":
            print(incidents.advise(root, args.group, args.prefer, args.why, args.fallback, args.switch, participants))
        print(dump(sync(root, plan)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        sys.exit(f"relay: {exc}")
