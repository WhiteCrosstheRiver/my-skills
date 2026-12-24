# 项目脑图

打开 [RC 工程](../example/verification/map/index.html) 或 [黎曼猜想阅读蓝图](../example/verification/riemann-map/index.html)。后者复用本次讨论中已有的 416 个条目、9 个章节和 2,004 条引用，来源为 [chrisflav/riemann-blueprint](https://github.com/chrisflav/riemann-blueprint)。这份示例保存当时的 ID 和关系快照，未复核数学推导，未运行 Lean 内核。颜色说明来源分类。标为历史资料的条目不代表本轮技术验收通过。

## 浏览与定位

- 全景只显示分区或模块、数量和有向依赖。箭头从依据指向使用者。选择圆簇会突出相关线条，侧栏写明上下游和对应关系数量。密集图为减少遮挡会淡化或隐藏部分非选中连线。汇总数字保留所有跨组关系。超过 180 项的圆簇用有限的点示意比例，以标注的数值为准。
- 用 `+` / `−`、滚轮或面板按钮在层级间切换。先分区，再到模块、条目和依赖。模块内部每页最多 12 个条目，仅画本页的边。点条目后显示跨组直接关系。一级各显示三项，其余通过“查看全部”分页打开。缩回模块时仍定位到原条目所在页。
- `Ctrl K` 按 ID、标题、算法或文件定位。精确 ID 可跳过层级。选择“全部上游”或“下游影响”后点列表项，查看一条最短关联路径。路径栏展示前 20 个条目及总步数。引用、推测边和调用链只能帮助阅读。
- “打开详情”进入可单独收藏的 HTML 阅读视图。例如 `index.html#view=entry&id=F-001&lang=en`。可在详情中逐条跳转、回到原图、查看已打包的材料。使用同一页面按 ID 加载，避免生成海量重复 HTML。原功能报告在标准离线目录中另有跳转入口。
- 切换 `EN / 中文` 会保留当前条目。按钮、状态和关系类型有双语名称。标题及摘要优先使用项目提供的译文。没有译文的条目回退到原文。标识符、代码、公式、原始证据和阈值始终保留。阅读蓝图中缺少人工标题的声明以原 ID 整理出的英文名称展示，中文摘要说明分类和直接依据数量。

## 生成

从项目根目录运行 [atlas.py](../scripts/atlas.py)。已验收的功能目录必须能通过 [数值检查器](evidence.md) 的材料和页面一致性检查。旧功能的数值记录和新蓝图分别标记，`BP.` 表示蓝图结论，`JOB.` 表示验收任务。未指定有效签收记录时，新检查默认待处理。可选 `--receipt` 使用蓝图的可信复用摘要。

```powershell
python -X utf8 -B "$verify/scripts/atlas.py" build .
python -X utf8 -B "$verify/scripts/atlas.py" build . --sources
python -X utf8 -B "$verify/scripts/archive.py" rebuild verification
```

默认不打包源码。`--sources` 将已声明文本材料开头至多 16 KiB 收录到地图，先检查是否含敏感信息。小项目直接打开 `verification/map/index.html`。大项目按需从本地 SQLite 索引读取节点、邻居、关系和单个材料片段。所有版本均保留材料定位符。页面是生成时的快照，修改证据后重新生成。

## 接管历史工程

已有项目可单独生成只读地图，完全不触发验收或计算。保持输入为经过审查的索引，不执行仓库脚本。

```powershell
python -X utf8 -B "$verify/scripts/atlas.py" build . --baseline verification/baselines/v1 --output verification/baseline-map
```

`claims.jsonl` 每行一个条目。`id` 为全项目稳定标识，`group` 按模块聚合。原始材料位置只作文本显示，不会由导入器任意打开。来源、版本和范围须保存在原索引中。

```json
{"id":"TH-01","group":"理论","title":"理想模型","claim":"沿用原发布版给出的前提","basis":"adopted","source":"docs/model.md","scope":"v1 原参数","check":"not_run","applicability":"in_scope"}
```

`edges.jsonl` 每行一条关系，`from` 为前提，`to` 为使用者。两个端点都必须存在，例如下方边还需要在条目文件中登记 `F-01`。`kind` 可取 `uses / implements / input / calls / checks / environment`，缺少 `confidence=confirmed` 统一归为候选。阅读关系可以有环，查询时去重。这些关系不直接参与技术签收。

```json
{"from":"TH-01","to":"F-01","kind":"uses","source":"docs/model.md","confidence":"confirmed"}
```

## 双语与复现

使用 `--focus ID` 设置主结论。`--translations` 传入可选的展示词表，见 [RC 词表](../example/verification/map/labels.json)。`nodes` 按原始 ID 对照，`en` 或 `zh` 值为标题与摘要组成的二元数组。导入的 `claims.jsonl` 也能直接包含 `en` 和 `zh` 两个可选字段。词表独立于验证契约，翻译不改变原证据。离线小图可额外指定 `layout` 的归一化模块位置及 `kinds / legend` 的来源标识，见 [阅读蓝图词表](../example/verification/riemann-map/input/labels.json)。

从技能组根目录重建两份示例。已收录的 RC 材料是公开教学样本。私有项目默认省略 `--sources`。

```powershell
$atlas = "engkit-verify/scripts/atlas.py"
$root = "engkit-verify/example"
$rh = "$root/verification/riemann-map"
python -X utf8 -B $atlas build $root --sources --translations "$root/verification/map/labels.json"
python -X utf8 -B $atlas build $root --baseline "$rh/input" --translations "$rh/input/labels.json" --focus thm-riemann-hypothesis --output $rh
```

## 大型索引

超过 12,000 个条目、60,000 条关系、8 MB 索引或指定 `--indexed` 时，页面仅内嵌顶层摘要、界面和模块词表。条目、译文、邻接关系和预览正文由同目录的 SQLite 文件提供。保留页面及其对应的数据库。不要双击索引页来查询完整项目。

```powershell
python -X utf8 -B "$verify/scripts/atlas.py" serve verification/map --port 8462
```

使用终端显示的本机地址，按 `Ctrl C` 结束。只绑定 `127.0.0.1`，只提供生成页面和只读查询。服务不公开原始项目目录。不同版本分目录留存。浏览器列表每页 24 项。

按模块名稳定排序，每 12 组向上合并成一个分区。每条跨模块边只在首次分开的层级计一次。各分区单独加载，避免全局边数截断。数字分区是索引位置，不能据此推断数学结构。超大型项目应使用稳定且有意义的章节作为 `group`，避免一个模块容纳所有证明。

精确 ID 利用主键。关键词检索、极长路径与递归全量上下游仍可能扫描大量数据。构建时需要存储原始材料、临时索引和最终索引。存储和性能都受图形结构、字段大小与机器影响。做规模验证时注明合成数据和资源配置，不能把索引速度当作证明验证速度。
