"""Local journal files. Project paths only, append-only messages, replaceable projections."""
from contextlib import contextmanager
import html
import json
from pathlib import Path
import os
import tempfile
from board import file_path, require, unique_keys


def local(root, name):
    path = root / file_path(name)
    require(not path.is_symlink() and path.resolve() == path, f"linked path: {name}")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write(path, text, *, new=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not new and path.exists() and path.read_text(encoding="utf8") == text:
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8", newline="\n") as f:
            f.write(text)
        if new:
            # A complete message appears at once and cannot replace a previous one.
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def section(root, name, title, key, lines):
    path = local(root, name)
    doc = path.read_text(encoding="utf8") if path.exists() else f"# {title}\n"
    start, end = f"<!-- engkit:{key} -->", f"<!-- /engkit:{key} -->"
    require(doc.count(start) == doc.count(end) <= 1 and doc.find(start) <= doc.find(end),
            f"broken generated section in {name}")
    block = "\n".join([start, *lines, end])
    if start in doc:
        doc = doc[:doc.index(start)] + block + doc[doc.index(end) + len(end):]
    else:
        doc = doc.rstrip() + "\n\n" + block + "\n"
    write(path, doc)


def plain(value):
    text = html.escape(" ".join(str(value).split()))
    for c in "\\|[]*_`":
        text = text.replace(c, "\\" + c)
    return text


@contextmanager
def writer(root, *, optional=False):
    lock = local(root, ".compute.lock")
    try:
        handle = lock.open("x", encoding="utf8")
    except FileExistsError:
        if not optional:
            raise
        yield False
        return
    try:
        with handle:
            handle.write(f"lead={os.getpid()}\n")
        yield True
    finally:
        lock.unlink()
