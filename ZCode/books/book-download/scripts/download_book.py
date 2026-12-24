#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电子书搜索与下载 —— 仅公版 / 官方开放渠道(Gutenberg / Open Library / Archive.org)。

用法:
  python download_book.py search "moby dick"                 # 三渠道聚合搜索
  python download_book.py auto "moby dick" --dir 下载目录     # 搜索并下载最佳匹配
  python download_book.py get gutenberg 2701 --dir 下载目录 [--format epub|txt|html]
  python download_book.py get archive <identifier> --dir 下载目录 [--format epub|pdf|txt] [--file 文件名]
  python download_book.py get openlibrary OL123W --dir 下载目录   # 也可直接给 ocaid

说明:
  - 只下载公版书 / 开放许可 / Archive.org 开放条目;Open Library 只取有公开扫描件(ocaid)的版本。
  - 某渠道报不可达时,先跑 check_channels.py 看网络。
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
CAP = 300 * 1024 * 1024  # 单文件 300MB 上限


class Skip(Exception):
    """该格式 404/410,换下一个候选。"""


class Restricted(Exception):
    """Archive.org 受控借阅条目,无账号无法直接下载。"""


def _utf8():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def sanitize(name):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(name))
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    return name[:100] or "book"


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "%.1f TB" % n


def fetch_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def download(url, outdir, base, ext, timeout=300):
    """流式下载 url → outdir/<base><ext>,返回 (路径, 字节数)。404/403/410 抛 Skip。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404, 410):
            raise Skip("%s %s" % (e.code, url))
        raise
    os.makedirs(outdir, exist_ok=True)
    dest = os.path.join(outdir, sanitize(base) + ext)
    got = 0
    try:
        with open(dest, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if got > CAP:
                    raise RuntimeError("文件超过 300MB 上限,已中止:%s" % url)
    finally:
        r.close()
    return dest, got


# ── 搜索 ────────────────────────────────────────────────────────────────

def search_gutenberg(q, n=5):
    d = fetch_json("https://gutendex.com/books?search=" + urllib.parse.quote(q))
    return [{"id": b["id"],
             "title": b.get("title", "?"),
             "author": ", ".join(a["name"] for a in b.get("authors", [])) or "佚名"}
            for b in d.get("results", [])[:n]]


def search_openlibrary(q, n=5):
    url = ("https://openlibrary.org/search.json?q=" + urllib.parse.quote(q) +
           "&limit=%d&fields=key,title,author_name,first_publish_year,ebook_access,ia" % n)
    d = fetch_json(url)
    out = []
    for b in d.get("docs", []):
        out.append({"id": b["key"].rsplit("/", 1)[-1],
                    "title": b.get("title", "?"),
                    "author": ", ".join(b.get("author_name", [])) or "佚名",
                    "access": b.get("ebook_access", "?"),
                    "ia": (b.get("ia") or [None])[0]})
    return out


def search_archive(q, n=5):
    params = urllib.parse.urlencode({
        "q": "(%s) AND mediatype:texts" % q,
        "rows": n, "page": 1, "output": "json",
        "fl[]": ["identifier", "title", "creator"]}, doseq=True)
    d = fetch_json("https://archive.org/advancedsearch.php?" + params)
    out = []
    for b in d.get("response", {}).get("docs", []):
        creators = b.get("creator")
        creators = ", ".join(creators) if isinstance(creators, list) else (creators or "佚名")
        out.append({"id": b["identifier"], "title": b.get("title", "?"), "author": creators})
    return out


# ── 下载 ────────────────────────────────────────────────────────────────

GB_FORMATS = {
    "epub": [("https://www.gutenberg.org/ebooks/%s.epub3.images", ".epub"),
             ("https://www.gutenberg.org/ebooks/%s.epub.noimages", ".epub")],
    "txt":  [("https://www.gutenberg.org/ebooks/%s.txt.utf-8", ".txt"),
             ("https://www.gutenberg.org/cache/epub/%s/pg%s.txt", ".txt")],
    "html": [("https://www.gutenberg.org/ebooks/%s.html.images", ".html"),
             ("https://www.gutenberg.org/cache/epub/%s/pg%s-images.html", ".html")],
}
ARCHIVE_EXTS = {"epub": [".epub"], "pdf": [".pdf"], "txt": [".txt"],
                None: [".epub", ".pdf", ".txt"]}
# 公版镜像:主站维护/被墙时按层级路径兜底(https://.../{首}/{次}/{三}/{id}/)
PG_MIRRORS = ["https://gutenberg.pglaf.org/",
              "https://mirror.csclub.uwaterloo.ca/gutenberg/"]
MIRROR_NAMES = {"epub": ("%s.epub3.images", "%s.epub", "%s.epub.images"),
                "txt":  ("%s-0.txt", "%s.txt", "%s-8.txt"),
                "html": ("%s-h.htm", "%s-h.html")}
MIRROR_EXTS = {"epub": ".epub", "txt": ".txt", "html": ".html"}


def mirror_files(gid, fmt):
    s = str(gid)
    head = "/".join(s[:-1])
    prefix = (head + "/" if head else "") + s + "/"
    for m in PG_MIRRORS:
        for tpl in MIRROR_NAMES[fmt]:
            yield m + prefix + (tpl % s), MIRROR_EXTS[fmt]


def gb_title(gid):
    try:
        m = fetch_json("https://gutendex.com/books/%s" % gid)
        return "%s - %s" % (m.get("title") or "Gutenberg %s" % gid,
                            ", ".join(a["name"] for a in m.get("authors", [])) or "佚名")
    except Exception:
        return "Gutenberg %s" % gid


def get_gutenberg(gid, outdir, fmt=None):
    title = gb_title(gid)
    formats = [fmt] if fmt in GB_FORMATS else ["epub", "txt", "html"]
    errors = []
    for f in formats:
        cands = []
        for tpl, ext in GB_FORMATS[f]:
            url = tpl % (gid, gid) if tpl.count("%s") == 2 else tpl % gid
            cands.append((url, ext))
        cands.extend(mirror_files(gid, f))
        for url, ext in cands:
            try:
                return download(url, outdir, title, ext)
            except Skip as e:
                errors.append(str(e))
            except urllib.error.HTTPError as e:
                errors.append("HTTP %s %s" % (e.code, url))
            except urllib.error.URLError as e:
                errors.append("%s %s" % (e.reason, url))
    raise RuntimeError("Gutenberg #%s 全部候选失败:%s" % (gid, "; ".join(errors[-4:])))


def get_archive(ident, outdir, fmt=None, fname=None):
    meta = fetch_json("https://archive.org/metadata/" + ident)
    files = [f for f in meta.get("files", []) if f.get("name")]
    if not files:
        raise RuntimeError("条目 %s 无文件或不存在" % ident)
    m = meta.get("metadata") or {}
    if str(m.get("access-restricted-item", "")).lower() == "true":
        raise Restricted("%s 为受控借阅条目(需 Archive.org 账号在线借阅),无法直接下载" % ident)
    title = "%s - %s" % (m.get("title") or ident,
                         m.get("creator") if not isinstance(m.get("creator"), list) else ", ".join(m["creator"]))
    if fname:
        pick = next((f for f in files if f["name"] == fname), None)
        if not pick:
            raise RuntimeError("条目 %s 中没有文件 %s;可用:%s" %
                               (ident, fname, ", ".join(f["name"] for f in files[:20])))
    else:
        pick = None
        for ext in ARCHIVE_EXTS.get(fmt, ARCHIVE_EXTS[None]):
            cands = [f for f in files if f["name"].lower().endswith(ext)]
            if cands:
                # 优先与条目标识符同名的规范文件,其次取名字最短的
                cands.sort(key=lambda f: (f["name"].lower() != (ident + ext).lower(), len(f["name"])))
                pick = cands[0]
                break
        if not pick:
            raise RuntimeError("条目 %s 中没有 epub/pdf/txt 文件;用 --file 指定,可用:%s" %
                               (ident, ", ".join(f["name"] for f in files[:20])))
    name = pick["name"]
    ext = os.path.splitext(name)[1] or ".bin"
    url = "https://archive.org/download/%s/%s" % (ident, urllib.parse.quote(name))
    return download(url, outdir, title, ext)


def get_openlibrary(key, outdir):
    k = key.upper()
    if k.startswith("OL"):
        if k.endswith("M"):
            d = fetch_json("https://openlibrary.org/books/%s.json" % k)
            if not d.get("ocaid"):
                raise RuntimeError("%s 无公开扫描件(ocaid 为空)" % k)
            ocaids = [d["ocaid"]]
        else:
            # API 返回 entries(新版)/editions(旧版);最多翻 3 页收集有扫描件的版本
            url = "https://openlibrary.org/works/%s/editions.json" % k
            ocaids = []
            for _ in range(3):
                d = fetch_json(url)
                entries = d.get("entries") or d.get("editions") or []
                for e in entries:  # 依序收集,下载时逐版尝试并跳过受控借阅的
                    if e.get("ocaid") and e["ocaid"] not in ocaids:
                        ocaids.append(e["ocaid"])
                if ocaids:
                    break
                nxt = (d.get("links") or {}).get("next")
                if not nxt:
                    break
                url = "https://openlibrary.org" + nxt
            if not ocaids:
                raise RuntimeError("%s 的各版本均无可公开下载的扫描件" % k)
    else:
        ocaids = [key]  # 直接给了 ocaid
    last = None
    for oc in ocaids[:5]:
        try:
            return get_archive(oc, outdir)
        except Restricted as e:
            last = e
    raise RuntimeError("%s 可试的版本均为受控借阅:%s" % (k, last))


# ── 命令 ────────────────────────────────────────────────────────────────

ACCESS_ZH = {"public": "可公开下载", "borrowable": "可在线借阅",
             "printdisabled": "仅残障服务借阅", "no_ebook": "无电子版"}


def cmd_search(q):
    print('搜索"%s":' % q)
    blocks = [("Gutenberg(gutendex)", search_gutenberg, "get gutenberg <ID>"),
              ("Open Library", search_openlibrary, "get openlibrary <ID>"),
              ("Archive.org", search_archive, "get archive <ID>")]
    for name, fn, hint in blocks:
        print("\n[%s]" % name)
        try:
            res = fn(q)
            if not res:
                print("  (无结果)")
                continue
            for r in res:
                line = "  %-14s %s — %s" % (r["id"], str(r["title"])[:60], str(r["author"])[:40])
                if r.get("access"):
                    line += "  [%s]" % ACCESS_ZH.get(r["access"], r["access"])
                if r.get("ia"):
                    line += "  ia:%s" % r["ia"]
                print(line)
            print("  → 下载:python download_book.py %s --dir 下载目录" % hint)
        except Exception as e:
            print("  (不可达或出错:%s —— 先跑 check_channels.py)" % e)


def cmd_auto(q, outdir, fmt=None):
    print('自动获取"%s":先试 Gutenberg…' % q)
    res = []
    try:
        res = search_gutenberg(q)
    except Exception as e:
        print("  Gutenberg 不可达(%s)" % e)
    if res:
        top = res[0]
        print("  最佳:%s %s — %s" % (top["id"], top["title"], top["author"]))
        if len(res) > 1:
            print("  其余候选:" + "; ".join("%s %s" % (r["id"], str(r["title"])[:40]) for r in res[1:]))
        dest, size = get_gutenberg(top["id"], outdir, fmt)
        print("✅ 已下载:%s(%s)" % (os.path.abspath(dest), human(size)))
        return
    print("Gutenberg 无结果,改试 Archive.org…")
    res = search_archive(q)
    if not res:
        raise RuntimeError("两个自动渠道均无结果;请查 channels.md 走手动渠道")
    top = res[0]
    print("  最佳:%s %s — %s" % (top["id"], str(top["title"])[:50], top["author"]))
    dest, size = get_archive(top["id"], outdir, fmt if fmt in ARCHIVE_EXTS else None)
    print("✅ 已下载:%s(%s)" % (os.path.abspath(dest), human(size)))


def main():
    _utf8()
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("search", help="三渠道聚合搜索")
    sp.add_argument("query")
    ap_ = sub.add_parser("auto", help="搜索并下载最佳匹配(先 Gutenberg 后 Archive.org)")
    ap_.add_argument("query")
    ap_.add_argument("--dir", default=".", help="输出目录(默认当前目录)")
    ap_.add_argument("--format", choices=["epub", "txt", "html", "pdf"])
    gp = sub.add_parser("get", help="按渠道+标识符下载")
    gp.add_argument("source", choices=["gutenberg", "archive", "openlibrary"])
    gp.add_argument("ident", help="Gutenberg 数字 ID / Archive.org identifier / OL 编号或 ocaid")
    gp.add_argument("--dir", default=".")
    gp.add_argument("--format", choices=["epub", "txt", "html", "pdf"])
    gp.add_argument("--file", help="Archive.org 条目内的具体文件名")
    a = p.parse_args()

    try:
        if a.cmd == "search":
            cmd_search(a.query)
        elif a.cmd == "auto":
            cmd_auto(a.query, a.dir, a.format)
        elif a.source == "gutenberg":
            dest, size = get_gutenberg(a.ident, a.dir, a.format)
            print("✅ 已下载:%s(%s)" % (os.path.abspath(dest), human(size)))
        elif a.source == "archive":
            dest, size = get_archive(a.ident, a.dir, a.format, a.file)
            print("✅ 已下载:%s(%s)" % (os.path.abspath(dest), human(size)))
        else:
            dest, size = get_openlibrary(a.ident, a.dir)
            print("✅ 已下载:%s(%s)" % (os.path.abspath(dest), human(size)))
    except Skip as e:
        print("❌ 该来源拒绝下载(%s);换个格式或渠道试试" % e)
        sys.exit(1)
    except Exception as e:
        print("❌ %s" % e)
        sys.exit(1)


if __name__ == "__main__":
    main()
