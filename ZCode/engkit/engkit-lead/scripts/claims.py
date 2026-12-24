"""Operate only on the frozen claim list. Call mutations under both board locks."""
import hashlib
import os
from pathlib import Path
import re

import board
import hosts
from board import require
from journal import dump, local, read, write
from resources import fits, valid_name, verify_ledger


def session_id(value=None):
    value = value or os.getenv("ENGKIT_SESSION")
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", value),
            "provide a stable non-secret --session or ENGKIT_SESSION")
    return value


def owner(task):
    link = task.get("relay", {})
    return link.get("verifier" if "revision" in link else "worker")


def check_owner(task, session=None):
    if owner(task):
        require(session_id(session) == owner(task), "claimed by a different session")


def workspace(root, plan):
    target = plan["queue"]["workspace"]
    path = root if target == "." else Path(target)
    require(path.is_dir() and path.resolve() == path, "check queue workspace on the execution host")
    return path


def candidate(root, plan, task, summary, details):
    """Bind this attempt's deliverables and the inspector's actual report."""
    base = workspace(root, plan)
    outputs = {}
    for name in task["writes"]:
        path = local(base, name)
        require(path.is_file(), f"missing declared output {name}, use blocked or a manual review")
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        outputs[name] = h.hexdigest()
    return board.digest([task["relay"]["card"], outputs, summary, details.strip().replace("\r\n", "\n")])


def verify_submission(root, plan, task):
    import relay
    shadow = dict(task, relay={k: v for k, v in task["relay"].items() if k != "revision"})
    work = relay.latest(root, plan, shadow)
    require(work["status"] == "ready" and "pause" not in work and work["seq"] >= 2
            and not work["clock"]["overdue"], "no timely, unpaused candidate with opening checkpoint")
    first = local(root, relay.folder(task) + "/work-01.md").read_text(encoding="utf-8-sig")
    require(relay.parse(first, relay.identity(plan, shadow), shadow)["status"] == "progress",
            "missing opening checkpoint")
    body = local(root, work["path"]).read_text(encoding="utf-8-sig")
    details = body.partition("```json\n")[2].partition("\n```")[2].strip()[:-len(relay.END)]
    revision = candidate(root, plan, task, work["summary"], details)
    require(work["revision"] == revision and task["relay"].get("revision", revision) == revision,
            "candidate changed since submission")
    return revision


def prepare_proof(root, plan, task):
    import relay
    require(task["id"] in plan["queue"].get("accept", []) and task["relay"].get("verifier"),
            "this task requires the original acceptance gate")
    data = read(local(root, relay.folder(task) + "/proof.json"))
    require(isinstance(data, dict) and set(data) <= {"results", "run_id"}, "invalid proof fields")
    proof = dict(revision=task["relay"]["revision"], results=data["results"])
    if task["kind"] == "compute":
        run_id = data.get("run_id")
        require(valid_name(run_id), "expected an independent verification run_id")
        run = read(local(root, f"runs/{run_id}.json"))
        require(run.get("run_id") == run_id and run.get("session") == owner(task)
                and run.get("attempt") == task["attempt"] and run.get("role") == "verification"
                and run.get("candidate") == proof["revision"], "wrong verification run")
        proof["run"] = run
    results = proof["results"]
    require(isinstance(results, list) and all(isinstance(r, dict) and not r.get("skipped")
            and (task["kind"] != "compute" or r.get("kind") in ("test", "command")) for r in results),
            "automatic acceptance needs executed, unskipped checks")
    if task["relay"].get("worker"):
        verify_submission(root, plan, task)
    finished = dict(task, state="done", proof=proof)
    trial = dict(plan, tasks=[finished if t["id"] == task["id"] else t for t in plan["tasks"]])
    board.schedule(trial)
    verify_ledger(trial, root)
    return proof


def advance(path, plan):
    """Reconcile after a crash or a receipt posted while a job was writing its ledger."""
    import relay
    changed, issues = [], {}
    for task in plan["tasks"]:
        if not owner(task) or task["state"] not in ("active", "review"):
            continue
        try:
            msg = relay.latest(path.parent, plan, task)
            if task["state"] == "active" and msg["status"] == "ready":
                verify_submission(path.parent, plan, task)
                task["state"] = "submitted"
            elif task["state"] == "review" and msg["status"] == "passed" and "proof" in msg:
                proof = prepare_proof(path.parent, plan, task)
                require(proof == msg["proof"], "proof differs from verification receipt")
                task.update(state="done", proof=proof)
                task["relay"]["verification"] = msg["path"]
            elif task["state"] == "review" and msg["status"] == "passed" and not task["relay"].get("report"):
                # Await the original gate without tying up a finished review's CPU/GPU budget.
                if task["relay"].get("worker"):
                    verify_submission(path.parent, plan, task)
                task["relay"]["report"] = msg["path"]
            else:
                continue
            changed.append(task["id"])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            issues[task["id"]] = str(exc)
    if changed:
        board.schedule(plan)
        verify_ledger(plan, path.parent)
        write(path, dump(plan))
    return dict(advanced=changed, issues=issues)


def options(plan, schedule, role):
    q = plan.get("queue", {})
    # Prefer the forecast wave but allow another eligible card if a different role owns it.
    ready = list(dict.fromkeys(schedule["wave"] + schedule["ready"]))
    if role == "work":
        return [k for k in ready if k in q.get("work", [])]
    return ([k for k in schedule["submitted"] if k in q.get("work", [])] +
            [k for k in ready if k in q.get("verification", {})])


def next_attempt(root, task):
    parent = local(root, "handoffs/" + task["id"])
    used = [int(p.name[1:]) for p in parent.iterdir() if re.fullmatch(r"[Aa]\d{1,12}", p.name)] if parent.exists() else []
    return f"A{max(used, default=0)+1:02d}"


def machine(root, plan):
    import run_job
    from resource_pool import Pool
    host, usable = hosts.resolve(plan.get("host", hosts.LOCAL), run_job.affinity(), root)
    return Pool(host, usable).status(plan["pool"])


def claim(path, plan, role, session, participants, *, only=None):
    import relay
    import rounds
    session = session_id(session)
    root = path.parent
    q = plan.get("queue")
    if not q:
        return dict(status="manual", reason="no queue authorization in this revision")
    base = workspace(root, plan)
    progress = advance(path, plan)
    schedule, tasks = board.schedule(plan)
    require(only is None or only in tasks, "unknown task in this revision")

    def response(task, status):
        binding = relay.identity(plan, task)
        name = "assignment.md" if role == "work" else "review.md"
        return dict(**binding, status=status, workspace=str(base), version=rounds.stamp(plan),
                    proof_allowed=role == "verification" and task["id"] in q.get("accept", []),
                    path=relay.folder(task) + "/" + name, revision=task["relay"].get("revision"), **progress)

    for k in schedule["busy"]:
        t = tasks[k]
        if owner(t) != session:
            continue
        msg = relay.latest(root, plan, t)
        if only and k != only:
            return dict(status="hold", task=k, reason="finish the existing claim first", **progress)
        if msg["role"] != role or msg["status"] not in ("progress", "waiting") or "pause" in msg:
            return dict(status="hold", task=k, reason=msg["status"], **progress)
        if msg.get("clock", {}).get("overdue"):
            return dict(status="hold", task=k, reason="overdue", **progress)
        relay.check(root, plan, t, t["attempt"], t["relay"]["card"], session=session)
        return response(t, "resume")

    skipped = {}
    running = [tasks[k] for k in schedule["busy"]]
    live = None
    eligible = options(plan, schedule, role)
    if only and only not in eligible:
        skipped[only] = "not ready or not authorized for this role"
    for key in eligible:
        if only and key != only:
            continue
        task = tasks[key]
        submitted = task["state"] == "submitted"
        if not submitted and ("attempt" in task or "relay" in task or "proof" in task):
            skipped[key] = "old attempt or proof, needs Lead"
            continue
        if submitted and task["relay"]["worker"] == session:
            skipped[key] = "requires another session"
            continue
        if not fits(plan["pool"], running + [task]):
            skipped[key] = "board budget"
            continue
        try:
            for dep in task["needs"]:
                upstream = tasks[dep]
                if upstream.get("relay", {}).get("worker") and upstream["relay"].get("verification"):
                    verify_submission(root, plan, upstream)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            skipped[key] = f"recheck {dep}: {exc}"
            continue
        if task["kind"] == "compute":
            try:
                live = live or machine(root, plan)
                require(not live["held"] and (not task.get("exclusive") or live["pool_idle"])
                        and task["ncore"] <= live["available_ncore"]
                        and set(task.get("gpu_ids", [])) <= set(live["free_planned_gpu_ids"]), "host busy")
                run_job_mask(task)
            except (OSError, ValueError) as exc:
                skipped[key] = str(exc)
                continue
        if submitted:
            try:
                revision = verify_submission(root, plan, task)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                skipped[key] = str(exc)
                continue
            relay.review(path, plan, task, revision, participants, session=session)
        else:
            revision = q.get("verification", {}).get(key)
            relay.assign(path, plan, task, next_attempt(root, task), revision=revision,
                         participants=participants, session=session)
        return response(task, "claimed")
    return dict(status="complete" if len(schedule["done"]) == len(tasks) else "waiting",
                skipped=skipped, waiting=schedule["waiting"], busy=schedule["busy"],
                submitted=schedule["submitted"], reported=schedule["reported"],
                blocked=schedule["blocked"], audit=list(schedule["audit"]),
                **progress)


def run_job_mask(task):
    if task["ngpus"]:
        import run_job
        run_job.environment(task, "preflight", [])
