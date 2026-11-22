#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电子书渠道连通性体检。

并发探测 channels.md 中的全部渠道(HTTPS GET,最多读 8KB),输出可达性 markdown 表。
判定标准:
  收到任意 HTTP 状态码(含 403/429 反爬、5xx)= 网络层可达;
  连接超时 / 被重置 / DNS 解析失败 / TLS 握手失败 = 不可达。
TLS 证书异常的站点会自动用宽松模式重试一次并标注;重定向到其它域名时记录最终域名。

用法:
  python check_channels.py                      # 全量体检
  python check_channels.py --tier auto          # 只测可自动下载渠道
  python check_channels.py --timeout 10 --json status.json
"""
import argparse
import concurrent.futures
import json
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    "Range": "bytes=0-",
}
TIMEOUT = 15

# (域名, 分类, 说明)  分类: auto=可自动下载 | manual=手动浏览 | status=仅检测连通性
CHANNELS = [
    # ── 自动下载(官方开放 API,公版 / 开放许可)──
    ("gutendex.com",       "auto",   "Gutenberg 检索 API(脚本用)"),
    ("gutenberg.org",      "auto",   "Project Gutenberg · 7万+公版书,英文为主"),
    ("openlibrary.org",    "auto",   "Open Library · 「每本书一页」,公版可下载"),
    ("archive.org",        "auto",   "Internet Archive · 数字图书馆(API+扫描件)"),
    # ── 手动浏览(合法免费资源站)──
    ("standardebooks.org", "manual", "Standard Ebooks · 精校公版 EPUB,强烈推荐"),
    ("manybooks.net",      "manual", "ManyBooks · 5万+免费书,多格式"),
    ("getfreeebooks.com",  "manual", "GetFreeEbooks · 免费电子书聚合"),
    ("free-ebooks.net",    "manual", "Free-Ebooks.net · 小说/教辅,需注册"),
    ("bookboon.com",       "manual", "Bookboon · 教育/教材类免费书"),
    ("sacred-texts.com",   "manual", "Sacred Texts · 宗教/哲学/神秘学原典"),
    ("planetebook.com",    "manual", "Planet eBook · 经典文学公版书"),
    ("digilibraries.com",  "manual", "Digi Libraries · 公版书多格式"),
    ("worldmags.net",      "manual", "WorldMags · 杂志下载"),
    ("shuge.org",          "manual", "书格 · 高清古籍扫描(公有领域)"),
    ("guoxuedashi.com",    "manual", "国学大师 · 古籍/经典文献"),
    ("banshujiang.cn",     "manual", "编程技术类电子书,多为 EPUB"),
    ("bookfere.com",       "manual", "书伴 · Kindle 电子书资讯与资源"),
    ("jiumodiary.com",     "manual", "鸠摩搜书 · 中文电子书聚合搜索"),
    ("xmsoushu.com",       "manual", "熊猫搜书 · 中文资源聚合导航"),
    # ── 仅检测连通性(影子图书馆,本 skill 不做自动下载)──
    ("pdfdrive.com",       "status", "PDF Drive · PDF 搜索引擎"),
    ("annas-archive.org",  "status", "Anna's Archive · 影子图书馆聚合"),
    ("libgen.is",          "status", "Library Genesis · 影子图书馆"),
    ("libgen.li",          "status", "Library Genesis 镜像"),
    ("z-library.ec",       "status", "Z-Library · 影子图书馆"),
]

TIER_ZH = {"auto": "自动", "manual": "手动", "status": "仅检测"}


def _classify(reason):
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(reason).lower():
        return "连接超时"
    s = str(reason).lower()
    if "reset" in s or "forcibly" in s or "aborted" in s:
        return "连接被重置"
    if "getaddrinfo" in s or "name or service not known" in s or "name resolution" in s or "nodename" in s:
        return "DNS 解析失败"
    if "refused" in s:
        return "连接被拒绝"
    if "unreachable" in s:
        return "网络不可达"
    return "错误:%s" % reason


def probe(host):
    """探测单个渠道,返回结果 dict。"""
    url = "https://%s/" % host
    t0 = time.time()
    lax_ctx = None  # 仅在严格模式遇 SSL 错误时创建
    for ctx in (None, "LAX"):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=TIMEOUT,
                                        context=lax_ctx if ctx == "LAX" else None) as r:
                r.read(8192)
                final = r.geturl()
                note = "证书异常(宽松放行)" if ctx == "LAX" else ""
                fh = urllib.parse.urlparse(final).netloc.lower()
                if fh not in (host, "www." + host):
                    note = (note + " " if note else "") + "重定向→ %s" % fh
                return {"host": host, "ok": True, "code": r.status, "final": final,
                        "ms": int((time.time() - t0) * 1000), "note": note}
        except urllib.error.HTTPError as e:
            # 有 HTTP 响应就说明网络层是通的(403/429=反爬,5xx=站点异常)
            note = "证书异常(宽松放行)" if ctx == "LAX" else ""
            return {"host": host, "ok": True, "code": e.code, "final": url,
                    "ms": int((time.time() - t0) * 1000), "note": note}
        except urllib.error.URLError as e:
            reason = e.reason
            s = str(reason).lower()
            if isinstance(reason, ssl.SSLError) or "ssl" in s or "certificate" in s:
                if ctx is None:
                    lax_ctx = ssl.create_default_context()
                    lax_ctx.check_hostname = False
                    lax_ctx.verify_mode = ssl.CERT_NONE
                    continue
                return {"host": host, "ok": False, "code": "-", "final": "",
                        "ms": int((time.time() - t0) * 1000), "note": "TLS 握手失败"}
            return {"host": host, "ok": False, "code": "-", "final": "",
                    "ms": int((time.time() - t0) * 1000), "note": _classify(reason)}
        except (ConnectionResetError, ConnectionAbortedError):
            return {"host": host, "ok": False, "code": "-", "final": "",
                    "ms": int((time.time() - t0) * 1000), "note": "连接被重置"}
        except (socket.timeout, TimeoutError):
            return {"host": host, "ok": False, "code": "-", "final": "",
                    "ms": int((time.time() - t0) * 1000), "note": "连接超时"}
        except OSError as e:
            return {"host": host, "ok": False, "code": "-", "final": "",
                    "ms": int((time.time() - t0) * 1000), "note": _classify(e)}


def verdict(r):
    if r["ok"]:
        c = r["code"]
        if 200 <= c < 400:
            v = "✅ 可达"
        elif c in (401, 403, 429):
            v = "⚠️ 可达·反爬/需登录"
        else:
            v = "⚠️ 可达·HTTP %s" % c
        if r.get("note"):
            v += " · " + r["note"]
        return v
    return "❌ " + r["note"]


def main():
    global TIMEOUT
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="电子书渠道连通性体检")
    ap.add_argument("--tier", choices=["auto", "manual", "status"], help="只测某一类渠道")
    ap.add_argument("--timeout", type=int, default=15, help="单请求超时秒数(默认 15)")
    ap.add_argument("--json", metavar="PATH", help="把结果写入 JSON 文件")
    args = ap.parse_args()
    TIMEOUT = args.timeout

    proxies = urllib.request.getproxies()
    targets = [c for c in CHANNELS if not args.tier or c[1] == args.tier]
    print("探测 %d 个渠道(超时 %ds;代理:%s)" % (
        len(targets), TIMEOUT,
        " ".join("%s=%s" % kv for kv in proxies.items()) if proxies else "无系统代理,直连"))

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(probe, h): h for h, _, _ in targets}
        for f in concurrent.futures.as_completed(futs):
            r = f.result()
            results[r["host"]] = r

    print()
    print("| 渠道 | 分类 | 状态 | HTTP | 耗时 | 说明 |")
    print("|---|---|---|---|---|---|")
    for host, tier, desc in targets:
        r = results[host]
        note = r["note"] if not r["ok"] else desc
        print("| %s | %s | %s | %s | %dms | %s |" % (
            host, TIER_ZH[tier], verdict(r),
            r["code"] if r["ok"] else "-", r["ms"], note))
    ok = sum(1 for r in results.values() if r["ok"])
    print()
    print("小结:✅/⚠️ 可达 %d · ❌ 不可达 %d(检测时间 %s)" % (
        ok, len(results) - ok, datetime.now().strftime("%Y-%m-%d %H:%M")))

    if args.json:
        payload = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "proxies": proxies, "timeout": TIMEOUT,
            "results": [{**dict(zip(("host", "tier", "desc"), c)), **results[c[0]]} for c in targets],
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print("JSON 已写入 %s" % args.json)


if __name__ == "__main__":
    main()
