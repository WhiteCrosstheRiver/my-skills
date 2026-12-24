# 建立可复核的工程证据

先确定一个可检验的功能主张，再收集证据。每个候选在独立运行目录保存 `verification/<feature-id>/`。路径、进程名、任务和字段均使用英文 ASCII。使用者的阶段总结用其熟悉的语言。

## 人先看阶段总结

先写一段话，告诉人做到了什么、可以用在哪、采用了什么方法、还没覆盖什么。涉及精度与效率取舍时附一句同条件的对照结论。只问需要人定的使用范围、代价与风险。不要让人自己判断公式对错。推导、逐样本误差和原始文件放在二级视图，交给独立工具复核。未验证的假设必须明确。

[示例契约](../example/verification/F-001/contract.json) 里的 `summary`、`scope`、`method`、`excluded`、`performance`、`review` 分别对应进展、适用范围、方法、局限、性能口径和人工决定。总结应由协调者根据本轮证据复查。`process` 必填 `name / ncore / ngpus`，与 `observations.json` 中本次分配逐项相符。项目使用本地启动器时设置 `ledger=true`，检查器还会核对 `runs/<run_id>.json`。

## 先冻结要求

- 规划者列出对象、版本、定义域、单位、假设、非目标、正常和异常输入、可接受行为、失败条件、精度及依据。没有产品标准时将建议值标记为待审。验收条件和参考材料不交给候选作者自行修改。
- 参照 [论证模板](../assets/derivation.md) 将总命题拆到可以逐项检查的事实。每个子命题给出前提、依赖、检查办法、可追溯材料、结果和反例。上游缺证、失败或过期时下游不能直接通过。
- 区分形式证明、手工推导、独立复算、有限样本回归、实测与未验证。借鉴 [Lean 的内核检查分工](https://lean-lang.org/doc/reference/latest/Elaboration-and-Compilation/)，让模型提出候选，由独立检查器复核。只有项目确实提供证明源文件、对应定理、工具链版本、构建结果、依赖公理与未证占位检查记录时，才可说明哪条性质被形式化核验。推导、数值吻合和模型一致都不能替代形式证明。
- 一条路线优先用可独立求值的参考解、公开基准或校准实测，另一条走真实实现。写出共享的假设、数据、依赖和共同失效点。没有可靠参考时用守恒、对称、极限、量纲、收敛或变形测试约束，报告仍无法确认的量。多条路线分组逐对核对，不能投票决定真值。

## 按类型出证据

收敛状态、求解失败分支、数组形状、单位等离散属性按明确条件验收。性能比较遵循 [同条件对照规则](../../engkit-lead/references/resources.md)。

标量对比可用 [示例目录](../example/verification/F-001/derivation.md) 和 [检查器](../scripts/evidence.py)。这里的参考 A、候选 B 都是同单位的有限十进制文本。逐样本按 `|B − A| ≤ atol + rtol × |A|` 比较。`atol` 与结果同单位，`rtol` 无量纲。零附近由绝对限兜底。没有允许误差时两项都置零。向量或统计量先定义分量、范数、置信度及多次试验口径，禁止无说明地只对均值套用本规则。

| 本地材料 | 谁维护，如何检查 |
| --- | --- |
| [contract.json](../example/verification/F-001/contract.json) | 规划者预先确定输入、样本清单、两条路线、阈值来源、命题边界与人工问题。真实项目替换全部示例参数 |
| `derivation.md`、两条实现与复算入口 | 各自独立复核。`materials` 列出同目录所有参与计算的 UTF-8 文本，包括论证、运行脚本、脱敏输入。大文件和二进制可放外部，附可复核的清单并独立查验 |
| [observations.json](../example/verification/F-001/observations.json) | 验证者记录环境、统一单位、逐点 ID 与数值串、材料及契约的 SHA-256。摘要对 UTF-8 文本按 LF 计算。检查器不执行材料中的命令 |
| [acceptance.md](../example/verification/F-001/acceptance.md) 与 [index.html](../example/verification/F-001/index.html) | 从同一批材料派生，给 AI 复核和人浏览。前者链接推导及原始材料，后者展示路径、样本、比例与审计问题。修改源材料后重新生成，禁止手工改绿 |

## 可检索的依赖网络

每个报告读取同目录的 [network.json](../example/verification/F-001/network.json)。大项目可把多个功能汇成一张有向无环图，给各功能页提供同一份网络快照。节点的 `id` 全项目唯一，`title`、`summary`、`group` 提供检索词。`needs` 列直接前提 ID，反向影响由页面计算。`file` 指向本地已登记材料，`feature` 可指定同级功能目录的英文 ID。

- `state` 可取 `given`、`assumption`、`derived`、`computed`、`measured`、`failed`、`pending` 或 `unverified`。当前功能节点按实测结果更新。声明的模型假设必须在适用范围中明确。失败、待定或缺证沿下游传播，当前功能依赖它们时返回非零。未知 ID、重复节点和环均报错。
- 搜索支持 `Ctrl K`、编号、关键词、文件、分组与状态。页面只显示当前项和相邻项，按需查询全部祖先和影响范围。对多个功能的历史结果仍须回到各自运行记录核实。
- 技术验收记录同时保存 `observations.json` 与 `network.json` 的摘要，前者绑定输入与观测，后者绑定依赖关系。任何变化先重新检查。

## 复算与交接

按 [归档规则](archive.md) 保存每轮判定、复核依据和回滚事件。功能测试独立放入 `tests/`。

在本技能目录执行以下只读核对。第二条会在临时副本通过启动器重放样本，不改原始记录。

```powershell
python -X utf8 -B scripts/evidence.py example/verification/F-001
python -X utf8 -B -m unittest discover -s selftests -v
```

新候选用新的计划与运行目录，先审查计算脚本并按 [资源规则](../../engkit-lead/references/resources.md) 为求解者和验证者分别分配任务。示例中的 `run.py` 必须通过 `run_job.py` 取得本次分配。在新目录内由协调者使用 `python -X utf8 -B <skill>/scripts/evidence.py verification/F-001 --render` 生成报告，独立验证者在自己的检查任务中去掉 `--render` 复核。

- `--render` 写两个派生文件，超限会写失败报告并返回 1。默认只读，比较两份报告是否与材料、当前检查器模板一致。0 表示声明的样本都合格，1 表示超限或前提未满足，2 表示材料错误、缺失、过期或报告不一致。非零时旧页面不可作通过证据。
- 检查器只核对记录与数值，无法确认脚本确实运行过、参考解可信或材料未经共同伪造。独立验证者从干净材料复跑并核对。记录实际代码版本、检查器版本及返回的 `revision`，它是观测文件的摘要，间接绑定材料。跨平台运行环境改变时另记新版本。
- 把证据摘要、命令、退出码和报告位置送回任务板。工程标准变更或高影响动作按 [人工审计](../../engkit-lead/references/relay.md) 处理。没有正式批复时只陈述示例或本次验证范围。
