"""Run reviewed foreground commands on disjoint CPU/GPU allocations with one ledger writer."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import board
import claims
import hosts
import incidents
import rounds
from resource_pool import Pool
from resources import allocation, job_group, job_name, ledger_row, valid_name, verify_ledger

HEADER = """## Compute runs

| run_id | task | name | ncore | ngpus | CPU IDs | GPU IDs | state | wall_s | CPU_s | exit | record |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | --- |"""


def affinity(cpus=None):
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        process = ctypes.c_void_p(-1)
        if cpus is not None:
            mask = ctypes.c_size_t(sum(1 << i for i in cpus))
            if not kernel.SetProcessAffinityMask(process, mask):
                raise ctypes.WinError(ctypes.get_last_error())
        current, system = ctypes.c_size_t(), ctypes.c_size_t()
        if not kernel.GetProcessAffinityMask(process, ctypes.byref(current), ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        return [i for i in range(current.value.bit_length()) if current.value & (1 << i)]
    if not hasattr(os, "sched_getaffinity"):
        raise ValueError("use a scheduler on this system")
    if cpus is not None:
        os.sched_setaffinity(0, cpus)
    return sorted(os.sched_getaffinity(0))


def environment(task, run_id, cpu_ids, submitted=None):
    env = os.environ.copy()
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                 "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        env[name] = str(task["ncore"])
    env.update(OMP_DYNAMIC="FALSE", MKL_DYNAMIC="FALSE", OMP_MAX_ACTIVE_LEVELS="1")
    ids = [str(i) for i in task.get("gpu_ids", [])]
    mask_names = ("CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES")
    if ids and not any(name in env for name in mask_names):
        raise ValueError("GPU runs require an explicit device allocation from the host")
    for name in mask_names:
        if ids and name in env and not set(ids).issubset(env[name].split(",")):
            raise ValueError(f"cannot widen or reinterpret {name}")
        env[name] = ",".join(ids)
    metadata = dict(allocation(task), run_id=run_id, cpu_ids=cpu_ids)
    if submitted:
        env["ENGKIT_JOB_NAME"] = metadata["job_name"] = submitted
    env["ENGINEERING_RUN"] = json.dumps(metadata)
    if "acceptance" in task:
        env["ENGKIT_CHECK"] = task["acceptance"]
    else:
        env.pop("ENGKIT_CHECK", None)
    return env


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def cpu_time(child=None):
    if sys.platform == "win32":
        if child is None:
            return 0
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not ctypes.windll.kernel32.GetProcessTimes(
                ctypes.c_void_p(int(child._handle)), *map(ctypes.byref, times)):
            return None
        return (times[2].value + times[3].value) / 1e7
    import resource
    data = resource.getrusage(resource.RUSAGE_CHILDREN)
    return data.ru_utime + data.ru_stime


def write_record(root, record):
    key = record["run_id"]
    path = root / "runs" / (key + ".json")
    temp = path.with_suffix(".tmp")
    with temp.open("x", encoding="utf8") as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write("\n")
    temp.replace(path)
    memory = root / "memory.md"
    if memory.is_symlink() or memory.resolve().parent != root:
        raise ValueError("unsafe memory path")
    doc = memory.read_text(encoding="utf8") if memory.exists() else "# Project memory\n"
    doc = hosts.memory_host(doc, record)
    if HEADER not in doc:
        doc = doc.rstrip() + "\n\n" + HEADER + "\n"
    rows = doc.splitlines()
    entry = ledger_row(record)
    start = rows.index(HEADER.splitlines()[-1]) + 1
    while start < len(rows) and rows[start].startswith("| "):
        if rows[start].startswith(f"| {key} | "):
            rows[start] = entry
            break
        start += 1
    else:
        rows.insert(start, entry)
    temp = root / ".memory-run.tmp"
    with temp.open("x", encoding="utf8") as out:
        out.write("\n".join(rows) + "\n")
    temp.replace(memory)


def finish(child, start):
    if sys.platform == "win32":
        rc = child.wait()
        seconds = cpu_time(child)
    else:
        # Per-child usage, not the aggregate of concurrent siblings.
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = rc = os.waitstatus_to_exitcode(status)
        seconds = usage.ru_utime + usage.ru_stime
    return dict(state="finished" if rc == 0 else "failed", exit=rc, ended=now(),
                wall_s=round(time.perf_counter() - start, 8),
                cpu_s=None if seconds is None else round(seconds, 8))


def execute_batch(plan_path, jobs):
    keys = [k for k, _, _ in jobs]
    ids = [i for _, i, _ in jobs]
    if not jobs or any(not valid_name(i) or not cmd for _, i, cmd in jobs):
        raise ValueError("expected ASCII run IDs and explicit foreground commands")
    if len(set(keys)) != len(keys) or len(set(i.casefold() for i in ids)) != len(ids):
        raise ValueError("duplicate task or run ID")
    root = plan_path.resolve(strict=True).parent
    ledger = root / "runs"
    ledger.mkdir(exist_ok=True)
    if ledger.resolve() != ledger or ledger.is_symlink():
        raise ValueError("linked runs directory")
    lock = root / ".compute.lock"
    with lock.open("x", encoding="utf8") as out:
        out.write(f"runs={','.join(ids)} launcher={os.getpid()} started={now()}\n")
    reservations = []
    children = {}
    released = set()
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8-sig"), object_pairs_hook=board.unique_keys)
        _, tasks = board.schedule(plan)
        if rounds.enabled(root):
            import relay
            rounds.current(root, plan, plan_path.resolve().name)
            for key in keys:
                task = tasks.get(key, {})
                if task.get("state") == "active" or claims.owner(task):
                    board.require("relay" in task, "need a current Work assignment")
                    relay.check(root, plan, task, task.get("attempt"), task.get("relay", {}).get("card"),
                                launching=True)
        verify_ledger(plan, root)
        original = affinity()
        host, usable = hosts.resolve(plan.get("host", hosts.LOCAL), original, root)
        for key, run_id, command in jobs:
            task = tasks.get(key)
            if not task or task["kind"] != "compute" or task["state"] not in ("active", "review"):
                raise ValueError("need an active or review compute task")
            if claims.owner(task):
                board.require(rounds.enabled(root), "claimed task requires current plan")
            path = ledger / (run_id + ".json")
            if path.exists() or path.is_symlink():
                raise ValueError("run ID already used")
        pool = Pool(host, usable)
        reservations = pool.claim(job_group(plan), [(tasks[k], r) for k, r, _ in jobs])
        prepared = []
        for slot, (key, run_id, command) in zip(reservations, jobs):
            task = tasks[key]
            env = environment(task, run_id, slot["cpu_ids"], slot["job_name"])
            record = dict(slot, host=host,
                          cpu_unit="logical", cpu_model=platform.processor() or "unknown",
                          system=platform.system(), gpu_utilization=None, batch=ids,
                          contract=board.digest(board.contract(plan, task)),
                          command_digest=hashlib.sha256(json.dumps(command).encode()).hexdigest())
            if claims.owner(task):
                record.update(session=claims.owner(task), attempt=task["attempt"],
                              role="verification" if task["state"] == "review" else "work",
                              candidate=task["relay"].get("revision"))
            prepared.append((record, command, env))

        # Only this thread writes memory.md. The parent restores its full mask after each spawn.
        futures = {}
        result = {}
        completed = []
        with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
            for record, command, env in prepared:
                record.update(started=now(), state="running")
                write_record(root, record)
                start = time.perf_counter()
                try:
                    if affinity(record["cpu_ids"]) != record["cpu_ids"]:
                        raise ValueError("failed to pin logical CPUs")
                    start = time.perf_counter()
                    child = subprocess.Popen(command, env=env, shell=False)
                    children[record["reservation_id"]] = child
                except (OSError, ValueError):
                    record.update(state="launch_failed", ended=now(), wall_s=time.perf_counter() - start)
                    write_record(root, record)
                    completed.append(record)
                    result[record["run_id"]] = 1
                    # The unlaunched tail need not wait for successful siblings to finish.
                    for slot in reservations[len(children):]:
                        pool.release(slot["reservation_id"])
                        released.add(slot["reservation_id"])
                    break
                finally:
                    affinity(original)
                record["pid"] = child.pid
                futures[executor.submit(finish, child, start)] = record
                pool.started(record["reservation_id"], child.pid)
                write_record(root, record)
            for future in as_completed(futures):
                record = futures[future]
                record.update(future.result())
                write_record(root, record)
                pool.release(record["reservation_id"])
                released.add(record["reservation_id"])
                completed.append(record)
                result[record["run_id"]] = record["exit"]
        # Record every sibling's exit before archive I/O. Failed jobs cannot reach seal().
        for record in completed:
            task = tasks[record["task"]]
            if record["state"] == "launch_failed":
                incidents.collect(root, plan, task, record, [])
            elif record["exit"] or ("acceptance" in task and len(task["writes"]) == 1):
                incidents.collect(root, plan, task, record)
        return next((result[i] for i in ids if result.get(i)), 0)
    finally:
        for slot in reservations:
            token = slot["reservation_id"]
            if token not in released and (token not in children or children[token].poll() is not None):
                pool.release(token)
        if all(child.poll() is not None for child in children.values()):
            lock.unlink()


def execute(plan_path, key, run_id, command):
    return execute_batch(plan_path, [(key, run_id, command)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--batch", action="store_true", help="separate TASK RUN_ID COMMAND blocks with :::")
    mode.add_argument("--status", action="store_true", help="list active EngKit jobs on this execution host")
    mode.add_argument("--job-name", action="store_true", help="print the scheduler name for PLAN TASK RUN_ID")
    mode.add_argument("--release-stale", metavar="TOKEN", help="only after confirming the abandoned job has stopped")
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("task", nargs="?")
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.plan is None:
            if not args.status:
                parser.error("expected PLAN")
            print(json.dumps(Pool().status(), indent=2, ensure_ascii=False))
            sys.exit(0)
        if args.status or args.release_stale is not None or args.job_name:
            plan = json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=board.unique_keys)
            _, tasks = board.schedule(plan)
            if args.job_name:
                if not args.task or not args.run_id or args.command:
                    parser.error("expected --job-name PLAN TASK RUN_ID")
                print(job_name(job_group(plan), tasks[args.task], args.run_id))
            else:
                if args.task or args.run_id or args.command:
                    parser.error("expected the plan path only")
                host, usable = hosts.resolve(plan.get("host", hosts.LOCAL), affinity(), args.plan.resolve().parent)
                pool = Pool(host, usable)
                if args.status:
                    print(json.dumps(dict(host=host, **pool.status(plan["pool"])), indent=2, ensure_ascii=False))
                else:
                    print(pool.release(args.release_stale, stale=True))
            sys.exit(0)
        if not args.task or not args.run_id:
            parser.error("expected PLAN TASK RUN_ID COMMAND")
        blocks = [[args.task, args.run_id]]
        for token in args.command:
            if args.batch and token == ":::":
                blocks.append([])
            else:
                blocks[-1].append(token)
        if any(len(b) < 3 for b in blocks):
            parser.error("expected TASK RUN_ID COMMAND in each job")
        sys.exit(execute_batch(args.plan, [(b[0], b[1], b[2:]) for b in blocks]))
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        sys.exit(f"run_job: {exc}")
