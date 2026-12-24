"""Execution host policy for the single-node runner. Never initiates a connection."""
import ctypes
from ipaddress import ip_address
import os
from pathlib import Path
import socket
import sys

START = "<!-- engkit:host -->"
END = "<!-- /engkit:host -->"
LOCAL = {"kind": "local"}
OFFICE_CORES = 4


def validate_host(target):
    if (not isinstance(target, dict) or target.get("kind") not in ("local", "remote")
            or set(target) - {"kind", "hostname", "ip"}):
        raise ValueError("host needs kind local or remote, with optional hostname and ip")
    if "hostname" in target or target["kind"] == "remote":
        if not isinstance(target.get("hostname"), str) or not target["hostname"].strip():
            raise ValueError("host needs a hostname")
    if "ip" in target or target["kind"] == "remote":
        if not isinstance(target.get("ip"), str):
            raise ValueError("host needs an IP address")
        addr = ip_address(target["ip"])
        if addr.is_loopback or addr.is_unspecified or addr.is_multicast:
            raise ValueError("use a specific non-loopback host address")


def addresses(name):
    try:
        infos = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return []
    ips = {ip_address(info[4][0].split("%")[0]) for info in infos}
    return [str(ip) for ip in sorted(ips, key=lambda a: (a.is_link_local, a.version, int(a)))
            if not ip.is_loopback and not ip.is_unspecified and not ip.is_multicast]


def physical_groups(cpus):
    """Return sibling logical IDs, restricted to the process's inherited affinity."""
    if sys.platform == "win32":
        class Entry(ctypes.Structure):
            _fields_ = [("mask", ctypes.c_size_t), ("relation", ctypes.c_int),
                        ("reserved", ctypes.c_ulonglong * 2)]
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        if api.GetActiveProcessorGroupCount() != 1:
            raise ValueError("multiple processor groups require a native scheduler")
        size = ctypes.c_uint32()
        get = api.GetLogicalProcessorInformation
        get(None, ctypes.byref(size))
        if not size.value or size.value % ctypes.sizeof(Entry):
            raise ValueError("cannot determine CPU topology")
        entries = (Entry * (size.value // ctypes.sizeof(Entry)))()
        if not get(entries, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        # Use the full topology order even if two sessions see different sibling masks.
        masks = sorted((e.mask for e in entries if e.relation == 0), key=lambda m: m & -m)
        groups = [[i for i in cpus if mask & (1 << i)] for mask in masks]
    else:
        cores = {}
        for i in cpus:
            base = Path(f"/sys/devices/system/cpu/cpu{i}/topology")
            key = tuple(int((base / part).read_text()) for part in ("physical_package_id", "core_id"))
            if min(key) < 0:
                raise ValueError("unknown CPU topology")
            cores.setdefault(key, []).append(i)
        groups = [cores[k] for k in sorted(cores)]
    if sorted(i for group in groups for i in group) != sorted(cpus):
        raise ValueError("incomplete CPU topology")
    return [group for group in groups if group]


def resolve(target, cpus, root):
    validate_host(target)
    name = socket.gethostname()
    ips = addresses(name)
    ip = str(ip_address(target["ip"])) if "ip" in target else next(iter(ips), "unknown")
    if target.get("hostname", name).casefold() != name.casefold() or ("ip" in target and ip not in ips):
        raise ValueError("execution host does not match planned hostname/IP")
    remote = target["kind"] == "remote"
    if remote and os.getenv("ENGKIT_REMOTE_HOST", "").casefold() != name.casefold():
        raise ValueError("set ENGKIT_REMOTE_HOST on the allocated server before remote jobs")
    groups = physical_groups(cpus)
    reserve = 0 if remote else OFFICE_CORES
    excluded = [i for group in groups[:reserve] for i in group]
    usable = [i for i in cpus if i not in excluded]
    if not usable:
        raise ValueError("no CPUs left after reserving four physical cores for office use")
    info = dict(kind=target["kind"], hostname=name, ip=ip, addresses=ips,
                storage_root=str(root), cwd=str(Path.cwd()), logical_cpus=len(cpus),
                physical_cores=len(groups), reserve_cores=reserve, reserved_cpu_ids=excluded,
                usable_ncore=len(usable))
    return info, usable


def memory_host(doc, record):
    h = record["host"]
    key = record["run_id"]
    where = "本地办公机" if h["kind"] == "local" else "远程服务器"
    block = f"""见 [运行记录](runs/{key}.json)。本段 `{key}` 状态为 `{record['state']}`，记录于 {record.get('ended', record['started'])}。

- {where} · `{h['hostname']}` · IP `{h['ip']}` · 已解析地址 `{h['addresses']}`
- 工作目录 `{h['cwd']}`
- 项目记录目录 `{h['storage_root']}`，作业在 `runs/`，验证材料在 `verification/`
- 当前可见 {h['physical_cores']} 个物理核，{h['logical_cpus']} 个逻辑处理器。为办公预留 {h['reserve_cores']} 个物理核，排除逻辑编号 `{h['reserved_cpu_ids']}`。计划预算另行限制。
- 本次 `name={record['name']} ncore={record['ncore']} ngpus={record['ngpus']}`，CPU `{record['cpu_ids']}`，GPU `{record['gpu_ids']}`。"""
    if "job_name" in record:
        block += f"\n- 提交作业 `{record['job_name']}`，申请时已有作业 `{record['peer_jobs']}`。"
    body = START + "\n## 当前计算主机与最近一次运行\n\n" + block + "\n" + END
    if START not in doc and END not in doc:
        heading, _, rest = doc.partition("\n")
        return heading + "\n\n" + body + "\n" + rest
    if doc.count(START) != 1 or doc.count(END) != 1 or doc.index(START) >= doc.index(END):
        raise ValueError("invalid host markers in memory.md")
    return doc.split(START)[0] + body + doc.split(END)[1]
