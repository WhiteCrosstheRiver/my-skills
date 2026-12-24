---
name: book-download
description: 下载电子书与检测书站渠道可用性。Gutenberg/Open Library/Internet Archive 官方 API 自动下载公版书,20+ 手动渠道档案与连通性体检。当用户要求"下载电子书 / 找书的免费来源 / 测哪些书站可用、是否被墙"时使用。
---

# Book Download — 电子书下载与渠道体检

两个脚本(纯标准库,零依赖),[channels.md](channels.md) 是 24 渠道完整档案(含实测状态)。与 book-distiller 配套:下载完的书可直接蒸馏。

## 工作流

1. **先体检**:`python scripts/check_channels.py [--json status.json]`,看哪些渠道现在可达。判定口径:收到任意 HTTP 状态码(含 403 反爬、503 维护)都算网络可达;只有超时/重置/DNS/TLS 失败才是不可达。urllib 自动走 Windows 系统代理,输出里会打印代理。
2. **自动下载**(仅公版/开放许可,三渠道聚合,均支持 `--dir 输出目录` / `--format`):
   - `search "书名"` — Gutenberg / Open Library / Archive.org 聚合搜索(OL 标注可公开下载/可借阅/无电子版)
   - `auto "书名" --dir D` — 搜索后直接下载最佳匹配(先 Gutenberg 后 Archive.org)
   - `get gutenberg 2701` — 主站维护/被墙时自动落 pglaf、uwaterloo 官方镜像(epub→txt→html 顺序)
   - `get openlibrary OLxxxW` — 自动跳过受控借阅版,取可公开下载的扫描件(epub/pdf)
   - `get archive <identifier> [--file 文件名]`
3. 自动渠道无结果(尤其中文书)→ 查 [channels.md](channels.md) 手动渠道:给出搜索直达链接让用户浏览器操作;中文书优先试鸠摩搜书/书格/国学大师(带 www)。
4. **汇报**:下载路径、格式、大小 + 渠道体检小结。诚实失败:渠道不可达、只有受控借阅版、镜像只有 txt 没有 epub,都要如实说明,不糊弄。

## 实测要点(2026-11-22,系统代理 127.0.0.1:7897)

- 24 渠道:17 可达 / 7 不可达,明细见 channels.md。
- gutenberg.org 会整站维护(503 "Temporarily Down for Maintenance"),此时脚本自动走镜像,但镜像以 txt 为主、epub 不一定有;gutendex 经代理偏慢(28–42s),读超时重试即可。
- Open Library editions.json 返回 `entries`(新版)/`editions`(旧版),两键都要读;`access-restricted-item=true` 的条目下载会 401,脚本已自动跳过。
- manybooks.net / worldmags.net 的 403 是 Cloudflare 反爬,浏览器手动访问正常,不算被墙。
- guoxuedashi.com **必须带 www**(apex TLS 握手失败);banshujiang.cn 当日超时(可能已下线)。
- annas-archive / libgen(.is/.li)/ z-library / pdfdrive 在该网络下 TLS 全失败;它们是影子图书馆,本 skill 只测连通性不做自动下载。

## 边界

- 影子图书馆不做自动下载;公版替代:Gutenberg / Standard Ebooks(精校 EPUB,可手动下)/ Archive.org。
- Open Library 受控借阅条目需用户自己登录 Archive.org 在线借阅,脚本不代替。
- 下载写到 `--dir`(默认当前目录);书格等古籍站的大图包/整站爬取不要做,按用户指定书目手动下载。
