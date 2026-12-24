"""Compare a local Git candidate to a pre-work snapshot. No staging or code execution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys


def file_path(name):
    if (not isinstance(name, str) or any(ord(c) < 32 or c in '\\:*?"<>|' for c in name)
            or any(not part or part.casefold() == ".git" or part.endswith((".", " "))
                   for part in name.split("/"))):
        raise ValueError(f"expected literal repository-relative path: {name!r}")
    return name


def git(*args, stdin=b"", accepted=(0,)):
    run = subprocess.run(["git", "--no-optional-locks", *args], input=stdin,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if run.returncode not in accepted:
        raise RuntimeError(run.stderr.decode("utf8", "replace").strip() or f"git {args[0]} failed")
    return run.stdout


def inspect_path(name):
    path = Path(file_path(name))
    for node in [*reversed(path.parents), path]:
        try:
            info = node.lstat()
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"link or reparse point, review manually: {node}")
        if node != path and (node / ".git").exists() and node != Path("."):
            raise ValueError(f"nested repository: {node}")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"not a regular file, review manually: {name}")
    return info.st_mode


def fingerprint(name):
    mode = inspect_path(name)
    if mode is None:
        return None
    digest = hashlib.sha256()
    with open(name, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return [mode, digest.hexdigest()]


def capture():
    root = Path.cwd().resolve()
    if not os.path.samefile(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n")), root):
        raise ValueError("run from the worktree root")
    head = git("rev-parse", "--verify", "HEAD").strip().decode("ascii")
    branch = git("rev-parse", "--abbrev-ref", "HEAD").strip().decode("utf8")
    raw = git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
              "--ignore-submodules=none")
    dirty = {}
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        xy = entry[:2].decode("ascii")
        name = entry[3:].decode("utf8")
        if "U" in xy or xy in ("DD", "AA"):
            raise ValueError(f"unmerged: {name}")
        dirty[name] = [xy, fingerprint(name)]
    index = git("diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames",
                "--no-ext-diff", "--no-textconv", head, "--")
    return {"root": str(root), "head": head, "branch": branch, "dirty": dirty,
            "index": hashlib.sha256(index).hexdigest()}


def begin(snapshot, writes, task=None):
    if snapshot.resolve().is_relative_to(Path.cwd().resolve()):
        raise ValueError("snapshot must be outside the worktree")
    state = capture()
    occupied = {path.casefold() for path in state["dirty"]}
    for name in writes:
        inspect_path(name)
        if name.casefold() in occupied:
            raise ValueError(f"pre-existing change in target: {name}")
    if writes:
        ignored = git("check-ignore", "--stdin", "-z", stdin=b"".join(
            n.encode("utf8") + b"\0" for n in writes), accepted=(0, 1))
        if ignored:
            raise ValueError(f"ignored target: {ignored.decode('utf8')!r}")
    with snapshot.open("x", encoding="utf8") as out:
        json.dump({"task": task, "writes": writes, "before": state}, out, ensure_ascii=False)
    return {k: state[k] for k in ("root", "branch", "head")}


def audit(snapshot, expected=None):
    saved = json.loads(snapshot.read_text(encoding="utf-8-sig"))
    before = saved["before"]
    current = capture()
    if not os.path.samefile(before["root"], current["root"]):
        raise ValueError("wrong worktree")
    for name in saved["writes"]:
        inspect_path(name)
    old, new = before["dirty"], current["dirty"]
    paths = {p for p in old.keys() | new.keys() if old.get(p) != new.get(p)}
    digest = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
    issues = {}
    for field in ("branch", "head", "index"):
        if before[field] != current[field]:
            issues[field] = "changed"
    if paths - set(saved["writes"]):
        issues["outside"] = sorted(paths - set(saved["writes"]))
    if paths.intersection(old):
        issues["preexisting"] = sorted(paths.intersection(old))
    if expected is not None and expected != digest:
        issues["candidate"] = "changed since verification started"
    return {"task": saved["task"], "ok": not issues, "changed": sorted(paths),
            "fingerprint": digest, "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--begin", nargs="*", metavar="FILE", help="save baseline with allowed files")
    modes.add_argument("--expect", metavar="DIGEST", help="also compare the candidate fingerprint")
    args = parser.parse_args()
    result = (begin(args.snapshot, args.begin) if args.begin is not None
              else audit(args.snapshot, args.expect))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, OSError, RuntimeError, KeyError) as exc:
        sys.exit(f"scope: {exc}")
