"""One cooperating EngKit pool per execution host, independent of plan directories."""
import ctypes
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import socket
import uuid

from board import require
from journal import dump, local, read, write
from resources import allocation, job_name, validate_resources
from rounds import locked


def alive(pid):
    """Do not infer death from access denial or a timeout. Never signal a Windows process."""
    if os.name == "nt":
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.restype = ctypes.c_void_p
        handle = api.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER for an absent PID
        try:
            return api.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0
        finally:
            api.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Pool:
    def __init__(self, host=None, usable=()):
        if host is None:  # roster only, no authority to claim resources
            host = dict(hostname=socket.gethostname(), kind=None, reserved_cpu_ids=[])
        base = Path(os.environ.get("ENGKIT_RESOURCE_DIR", Path.home() / ".engkit" / "resources"))
        require(base.is_absolute(), "ENGKIT_RESOURCE_DIR must be absolute")
        # A group is a label, never a way to split one host's capacity into multiple pools.
        key = hashlib.sha256(host["hostname"].casefold().encode()).hexdigest()[:16]
        self.root = base.resolve() / key
        self.path = local(self.root, "active.json")
        self.kind = host["kind"]
        self.usable = sorted(set(usable) - set(host["reserved_cpu_ids"]))

    def _read(self):
        active = read(self.path) if self.path.exists() else {}
        require(isinstance(active, dict), "damaged host registry")
        for token, row in active.items():
            validate_resources(row)
            require(row["reservation_id"] == token and row["kind"] in ("local", "remote")
                    and row["job_name"] == job_name(row["job_group"], row, row["run_id"])
                    and len(set(row["cpu_ids"])) == row["ncore"]
                    and all(type(i) is int and i >= 0 for i in row["cpu_ids"])
                    and type(row["exclusive"]) is bool, "invalid reservation, inspect host registry")
        return active

    def _available(self, active):
        occupied = {i for r in active.values() for i in r["cpu_ids"]}
        gpus = {i for r in active.values() for i in r["gpu_ids"]}
        blocked = any(r["exclusive"] or r["kind"] != self.kind for r in active.values())
        return [i for i in self.usable if i not in occupied], gpus, blocked

    def status(self, budget=None):
        if self.root.exists():
            with locked(self.root, "pool.lock"):
                active = self._read()
        else:
            active = {}
        jobs = [dict(row, launcher_alive=alive(row["launcher_pid"]),
                     child_alive=alive(row["pid"]) if row.get("pid") else None)
                for row in active.values()]
        report = dict(registry=str(self.path), jobs=jobs, pool_idle=not jobs)
        if budget is not None:
            free, busy_gpu, held = self._available(active)
            report.update(held=held, available_ncore=0 if held else min(len(free), budget["ncore"]),
                          free_cpu_ids=[] if held else free,
                          free_planned_gpu_ids=[] if held else sorted(set(budget.get("gpu_ids", [])) - busy_gpu))
        return report

    def claim(self, group, requests):
        """Scan and reserve the entire batch in one short critical section."""
        require(self.kind in ("local", "remote") and requests, "missing host policy or resource requests")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with locked(self.root, "pool.lock"):
            active = self._read()
            free, busy_gpu, held = self._available(active)
            peers = [r["job_name"] for r in active.values()]
            names = {name.casefold() for name in peers}
            runs = {(r["job_group"].casefold(), r["name"].casefold(), r["run_id"].casefold())
                    for r in active.values()}
            context = " · existing jobs: " + (", ".join(peers) or "none")
            require(not held, "exclusive reservation or different host policy" + context)
            if any(task.get("exclusive") for task, _ in requests):
                require(not active and len(requests) == 1, "exclusive job needs an idle pool" + context)
            reservations = []
            for task, run_id in requests:
                validate_resources(task)
                name = job_name(group, task, run_id)
                identity = (group.casefold(), task["name"].casefold(), run_id.casefold())
                require(name.casefold() not in names and identity not in runs, f"duplicate active job {name}" + context)
                names.add(name.casefold())
                runs.add(identity)
                need = task["ncore"]
                require(need <= len(free), f"{name} needs {need} CPUs, {len(free)} free" + context)
                conflict = busy_gpu.intersection(task.get("gpu_ids", []))
                require(not conflict, f"{name} busy GPUs {sorted(conflict)}" + context)
                busy_gpu.update(task.get("gpu_ids", []))
                token = uuid.uuid4().hex
                row = dict(allocation(task), job_group=group, job_name=name, task=task["id"],
                           run_id=run_id, kind=self.kind, exclusive=task.get("exclusive", False),
                           reservation_id=token, launcher_pid=os.getpid(), cpu_ids=free[:need],
                           reserved_at=datetime.now(timezone.utc).isoformat())
                free = free[need:]
                active[token] = row
                reservations.append(dict(row, peer_jobs=peers))
            write(self.path, dump(active))
            return reservations

    def started(self, token, pid):
        with locked(self.root, "pool.lock"):
            active = self._read()
            row = active[token]
            require(row["launcher_pid"] == os.getpid() and "pid" not in row, "reservation owner mismatch")
            row["pid"] = pid
            write(self.path, dump(active))

    def release(self, token, *, stale=False):
        with locked(self.root, "pool.lock"):
            active = self._read()
            row = active[token]
            if stale:
                require(not alive(row["launcher_pid"]) and not (row.get("pid") and alive(row["pid"])),
                        "launcher or child still alive or inaccessible, keep reservation")
            else:
                require(row["launcher_pid"] == os.getpid(), "reservation owner mismatch")
            del active[token]
            write(self.path, dump(active))
            return row["job_name"]
