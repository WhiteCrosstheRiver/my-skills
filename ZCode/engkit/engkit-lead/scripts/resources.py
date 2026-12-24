"""Single-node reservations shared by the board and local runner."""
import hashlib
import json
import math
from pathlib import Path
import re

FIELDS = ("name", "ncore", "ngpus", "gpu_ids")


def valid_name(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value)


def job_group(plan):
    if "job_group" in plan:
        group = plan["job_group"]
        if not valid_name(group):
            raise ValueError("job_group needs a short ASCII project or campaign name")
        return group
    # Existing frozen plans have no slug. Keep their contracts and names intact.
    return "project-" + hashlib.sha256(plan["goal"].encode("utf8")).hexdigest()[:10]


def job_name(group, task, run_id):
    if not all(valid_name(s) for s in (group, task["name"], run_id)):
        raise ValueError("invalid job group, task name or run ID")
    size = f"c{task['ncore']}g{task['ngpus']}"
    full = f"engkit-work-{group}-{size}-{task['name']}-{run_id}"
    if len(full) <= 120:
        return full
    suffix = hashlib.sha256(full.encode("ascii")).hexdigest()[:12]
    return f"engkit-work-{group[:24]}-{size}-{task['name'][:28]}-{run_id[:20]}-{suffix}"


def validate_resources(spec, pool=False):
    label = "pool" if pool else spec.get("id", "process")
    if not pool and not valid_name(spec.get("name")):
        raise ValueError(f"{label}: missing or invalid process name")
    for field in ("ncore", "ngpus"):
        value = spec.get(field)
        if type(value) is not int or value < (1 if field == "ncore" else 0):
            raise ValueError(f"{label}: invalid {field}")
    ids = spec.get("gpu_ids", [])
    if (not isinstance(ids, list) or any(type(i) is not int or i < 0 for i in ids)
            or len(set(ids)) != spec["ngpus"] or len(ids) != spec["ngpus"]):
        raise ValueError(f"{label}: gpu_ids must list exactly ngpus distinct devices")


def fits(pool, tasks):
    ids = [gpu for task in tasks for gpu in task.get("gpu_ids", [])]
    if len(tasks) > 1 and any(t.get("exclusive") for t in tasks):
        return False
    return (sum(t["ncore"] for t in tasks) <= pool["ncore"]
            and len(set(ids)) == len(ids) and set(ids) <= set(pool.get("gpu_ids", [])))


def allocation(task):
    return {k: task.get(k, []) for k in FIELDS}


def verify_run(task, record):
    validate_resources(record)
    if "job_name" in record or "job_group" in record:
        if record.get("job_name") != job_name(record.get("job_group"), task, record.get("run_id")):
            raise ValueError("submitted job name does not match resource request")
    cpus = record.get("cpu_ids")
    wall = record.get("wall_s")
    if (record.get("task") != task["id"] or allocation(record) != allocation(task)
            or record.get("state") != "finished" or type(record.get("exit")) is not int
            or record["exit"] != 0 or not valid_name(record.get("run_id"))
            or not isinstance(cpus, list) or len(cpus) != task["ncore"]
            or any(type(i) is not int or i < 0 for i in cpus) or len(set(cpus)) != len(cpus)
            or type(wall) not in (int, float) or not math.isfinite(wall) or wall <= 0):
        raise ValueError(f"{task['id']}: incomplete, failed or mismatched process record")


def ledger_row(record):
    key = record["run_id"]
    columns = ("run_id", "task", "name", "ncore", "ngpus", "cpu_ids", "gpu_ids",
               "state", "wall_s", "cpu_s", "exit")
    values = dict(record)
    if "job_name" in record:
        values["name"] = record["job_name"] + " / " + record["name"]
    return "| " + " | ".join(str(values.get(k, "—")) for k in columns) + f" | [JSON](runs/{key}.json) |"


def verify_ledger(plan, directory):
    rows = None
    for task in plan["tasks"]:
        if task["state"] not in ("audit", "done") or task["kind"] != "compute":
            continue
        run = task["proof"]["run"]
        path = Path(directory) / "runs" / (run["run_id"] + ".json")
        if path.resolve().parent != Path(directory).resolve() / "runs" or path.is_symlink():
            raise ValueError("invalid run path")
        if json.loads(path.read_text(encoding="utf8")) != run:
            raise ValueError(f"{task['id']}: run differs from ledger")
        if rows is None:
            rows = {}
            memory = Path(directory) / "memory.md"
            if memory.is_symlink():
                raise ValueError("linked memory file")
            for line in memory.read_text(encoding="utf-8-sig").splitlines():
                if line.startswith("| ") and " | [JSON](runs/" in line:
                    rows.setdefault(line.split("|", 2)[1].strip(), []).append(line)
        if rows.get(run["run_id"]) != [ledger_row(run)]:
            raise ValueError(f"{task['id']}: missing, duplicate or stale memory.md run entry")
