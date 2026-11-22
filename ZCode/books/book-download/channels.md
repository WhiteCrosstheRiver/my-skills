# 电子书渠道档案

24 个渠道,分三类。**实测状态**列 = 2026-11-22 19:31 用 `check_channels.py` 实测(走系统代理 127.0.0.1:7897,urllib 自动读取 Windows 代理;无代理环境结果会不同,建议每次以脚本实测为准)。

判定口径:收到任意 HTTP 状态码(含 403 反爬、503 维护)= 网络层可达;只有超时 / 重置 / DNS / TLS 失败 = 不可达。

## 自动下载渠道(脚本 `download_book.py` 直连)

| 渠道 | 实测状态 | 说明 | 搜索直达 |
|---|---|---|---|
| gutenberg.org | ⚠️ 503(当日整站维护) | Project Gutenberg · 7 万+公版书,英文为主;维护期脚本自动落镜像 | [搜索](https://www.gutenberg.org/ebooks/search/?query={q}) |
| gutendex.com | ✅ 200(但偏慢 28–42s,偶发读超时) | Gutenberg 检索 API,失败重试一次即可 | — |
| openlibrary.org | ✅ 200 | Open Library;`ebook_access` 标注可公开下载/可借阅/无电子版 | [搜索](https://openlibrary.org/search?q={q}) |
| archive.org | ✅ 200 | Internet Archive;扫描件经 metadata API 下载 | [搜索](https://archive.org/search?query={q}) |

**Gutenberg 镜像兜底**(主站维护/不可达时脚本自动尝试,层级路径 `/{首}/{次}/{三}/{id}/`):

- `gutenberg.pglaf.org` — PG 官方镜像,实测可用(2701-0.txt ✅);书籍文件以 txt 为主,epub 不一定有
- `mirror.csclub.uwaterloo.ca/gutenberg/` — 滑铁卢大学镜像,同布局

**Open Library 经验**:editions.json 返回 `entries`(新版)/`editions`(旧版);受控借阅条目 `access-restricted-item=true`,下载会 401,脚本会自动跳过换下一版。

## 手动浏览渠道(合法免费,浏览器操作)

| 渠道 | 实测状态 | 说明 | 搜索直达 |
|---|---|---|---|
| standardebooks.org | ✅ 200 | Standard Ebooks · 精校公版 EPUB,排版极佳,强推 | [搜索](https://standardebooks.org/ebooks?query={q}) |
| manybooks.net | ⚠️ 403 反爬 | ManyBooks · 5 万+免费书;浏览器手动访问正常 | [首页](https://manybooks.net/) |
| getfreeebooks.com | ✅ 200 | GetFreeEbooks · 免费书聚合博客 | [搜索](https://www.getfreeebooks.com/?s={q}) |
| free-ebooks.net | ✅ 200 | Free-Ebooks.net · 小说/教辅,下载需注册 | [搜索](https://www.free-ebooks.net/search/{q}) |
| bookboon.com | ✅ 200 | Bookboon · 教育/教材类免费书 | [首页](https://bookboon.com/) |
| sacred-texts.com | ✅ 200 | Sacred Texts · 宗教/哲学/神秘学原典,浏览为主 | [首页](https://www.sacred-texts.com/) |
| planetebook.com | ✅ 200 | Planet eBook · 经典文学公版书 | [首页](https://planetebook.com/) |
| digilibraries.com | ✅ 200 | Digi Libraries · 公版书多格式 | [首页](https://www.digilibraries.com/) |
| worldmags.net | ⚠️ 403 反爬 | WorldMags · 杂志下载;浏览器手动访问 | [首页](https://worldmags.net/) |
| shuge.org | ✅ 200 | 书格 · 高清古籍扫描(公有领域),图片包大 | [搜索](https://www.shuge.org/?s={q}) |
| guoxuedashi.com | ✅ 200(**必须带 www**,apex TLS 失败) | 国学大师 · 古籍/经典文献 | [首页](https://www.guoxuedashi.com/) |
| banshujiang.cn | ❌ 连接超时 | 编程技术书 EPUB;当日实测不通,可能已下线 | [首页](https://www.banshujiang.cn/) |
| bookfere.com | ✅ 200 | 书伴 · Kindle 电子书资讯与资源 | [搜索](https://bookfere.com/?s={q}) |
| jiumodiary.com | ✅ 200 | 鸠摩搜书 · 中文电子书聚合搜索,中文书首选手动渠道 | [首页](https://www.jiumodiary.com/)(JS 应用,需手动输入) |
| xmsoushu.com | ✅ 206 | 熊猫搜书 · 中文资源聚合导航页 | [首页](https://www.xmsoushu.com/) |

## 仅检测连通性(影子图书馆,不做自动下载)

| 渠道 | 实测状态 | 说明 |
|---|---|---|
| pdfdrive.com | ❌ TLS 握手失败 | PDF Drive |
| annas-archive.org | ❌ TLS 握手失败 | Anna's Archive |
| libgen.is | ❌ TLS 握手失败 | Library Genesis |
| libgen.li | ❌ TLS 握手失败 | Library Genesis 镜像 |
| z-library.ec | ❌ TLS 握手失败 | Z-Library |

> 这 5 个站点在本机网络(直连或当前代理规则)下全部 TLS 失败,疑似未走代理被墙。本 skill 对它们只做连通性检测;找书的正当替代:公版书走 Gutenberg/Standard Ebooks,在版书走 Open Library/书格/鸠摩搜书,或用户自行处理网络后再手动访问。

## 网络环境备注

- urllib 会自动使用 Windows 系统代理(注册表),`check_channels.py` 输出里会打印当前代理;若输出"直连"而用户平时挂代理,结论要重新测。
- 403 ≠ 被墙:Cloudflare 反爬站点(manybooks/worldmags)浏览器可正常访问。
- 503 + "Temporarily Down for Maintenance" 是源站维护,不是被封,过段时间重试或走镜像。
