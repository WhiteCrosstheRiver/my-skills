# 验收蓝图

让每个用户承诺都能追到陈述、条件、局部依据、独立检查和实际结果。借鉴 [LeanBlueprint](https://github.com/PatrickMassot/leanblueprint) 对陈述与前提的组织。这里的 Python 检查器只核对工程记录。若项目有 Lean 证明，另附源文件、声明名、工具链、依赖公理、是否含未证占位和内核检查回执。

## 工作目录

项目保留原有的 `tests/` 和构建脚本。[RC 示例](../example/verification/blueprint/blueprint.json) 将验收蓝图放在数值证据旁边。

```text
verification/
  blueprint/
    blueprint.json       目标、范围、环境、版本、全部验收卡
    claims/
      M-01.json          有出处、允许沿用的模型前提
      G-01.json          接口边界
      E-01.json          逐点误差
      F-001.json         对用户承诺的最终结论
    check.py             示例适配器，实际工程调用已有测试
    receipts/            通过验收后按摘要保存的记录
  F-001/                 原始数据、契约、推导、依赖、报告
  history/               历次支持、反例、阻塞与回滚事件
  failures/              拒收样本、诊断建议与复发记录
  map/                   项目导航
```

## 两类依赖分开

- [结论文件](../example/verification/blueprint/claims/F-001.json) 内的 `needs` 表示该结论依赖哪些前提。`basis=adopted` 记录有出处且在范围内的旧前提，`checks` 留空。`basis=checked` 必须列出所有必要检查。既有成果不能自动变成本轮通过，最终目标必须有可运行检查。声明的全部目标和前提取并集，孤立条目或循环都会拒绝。
- 任务卡的 `needs` 仅表示执行必须等待的前置任务。不同检查使用同一个冻结候选时可以并行。核对哪些输出确实要先生成，固定文件列入 `reads`，其他检查新生成的产物通过任务依赖传递。共享的检查 ID 在计划中只出现一次，多条结论都能指向它。没有事先批准的等价性依据就不能任选一条路线代替另一条。
- 强模型先从用户承诺和风险确定目标、边界、反例、必验样本与误差标准。`materials` 和 `reads` 在此编译器中都是项目根目录下的具体文件，列全实现、输入、测试、参考与契约。超大数据可使用由额外工具校验过的清单，不能只信文件名。`environment` 要写经过核对的实际依赖、构建和数值后端。变更不可见的外部依赖、未解决反例、环境不匹配时禁用复用。
- 先列出完整覆盖，再看哪些能省。首选直接使用已核验且匹配的证据，第二步合并重复检查，第三步并行独立项，最后才考虑替代算法。廉价检查已证伪时允许停掉关联的昂贵计算，未执行项留待验证。核心目标以全部必验项齐全为准，程序无法发现一开始就没有写进规格的需求。

## 编译、执行与签收

`$verify`、`$lead` 分别为两个技能目录的绝对路径。从工程根运行 [blueprint.py](../scripts/blueprint.py)。示例用项目副本，避免覆盖已有作业。

```powershell
python -X utf8 -B "$verify/scripts/blueprint.py" plan review.json
python -X utf8 -B "$lead/scripts/board.py" review.json
```

核对实际命令、环境、可写路径和 CPU/GPU 预算。跨模型时由负责人按 [文件接力](../../engkit-lead/references/relay.md) 用 `assign --verify` 把选中的验证卡绑定到冻结候选。单会话也可直接把选中的计算卡改为 `review`，再调用 [并行启动器](../../engkit-lead/references/resources.md)。示例两项都可同时开始。

```powershell
python -X utf8 -B "$lead/scripts/run_job.py" --batch review.json V-GRID grid-01 -- python -B verification/blueprint/check.py ::: V-ERROR error-01 python -B verification/blueprint/check.py
```

每项按 [任务板证据规范](../../engkit-lead/references/operations.md) 登记完整 `proof.run`、候选 `proof.revision` 与每项 `proof.results`。其中 `evidence` 必须是本卡声明写入的 JSON 结果文件的项目相对路径。示例见 [适配器](../example/verification/blueprint/check.py)。结果包含环境变量 `ENGINEERING_RUN` 中的 `run_id`、`ENGKIT_CHECK` 提供的 `fingerprint`，以及 `rows` 数组。每行显式列出 `id`、布尔 `passed` 和判断所需原始数值。每个必验样本恰好覆盖一次。命令非零、跳过、重复、缺失、失败、过时、审批未完成时不得签收。重跑前归档旧版本或使用新的项目副本，旧结果不可覆盖。

出现失败时先查 [失败档案](../../engkit-lead/references/failures.md)。报告行如提供 `error` 或 `limit` 则必须成对提供非负有限数，超限时即使 `passed=true` 也拒收。主会话调用 `relay.py sync review.json` 后，诊断与复发提醒能追到具体样本和运行号。

独立复核完成才将卡片标记为 `done`。封存命令重算覆盖和文件指纹，核对任务板、实际运行回执、记忆表、标准以及逐项结果。命令不执行未知代码，不自动批准。签收仍须核对适配器、命令、时间和版本的真实性。

```powershell
python -X utf8 -B "$verify/scripts/blueprint.py" seal review.json
python -X utf8 -B "$verify/scripts/blueprint.py" plan review-next.json --reuse $receipt
```

`$receipt` 是已审核的上次签收摘要。默认全部重验。只有显式标记 `reuse=true` 且本次指定了可信回执、材料与环境匹配、原始输出和账本仍一致、没有独占或人工门槛的卡才可复用。性能测量标记 `exclusive=true`。指纹覆盖整条前提链和上游任务。依赖的产物需要重新运行时，消费者也重新入队。全部复用时生成空执行清单，直接用 `seal` 重新核对，无需把空清单交给任务板。复用不增加实测次数。

正式验收按 [版本归档](archive.md) 保留原始结果和诊断。蓝图签收只判定所列必验条件，不改变历史和产品审批。
