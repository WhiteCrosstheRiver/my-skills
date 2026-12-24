# 失败也有档案

验收未通过时，先保留原件，再处理原因。人看简短结论，Lead 与验证者按诊断号追到具体输入、运行和版本。历史失败不会因为后来通过或回滚而删除。

## 留什么

1. 启动器会在进程启动失败或退出非零时登记事件。蓝图只有一个输出时，退出码为零也检查样本。多输出在 `blueprint.py seal` 按实际证据合并核对。输入为声明过的本地 JSON 结果，包含 `run_id`、`fingerprint` 与 `rows`。每行至少含 `id` 和布尔 `passed`。数值结果附输入、单位、参考值、实测值和成对的非负有限十进制 `error / limit`。检查器也比较这两个数。误差等于上限允许通过，超限即拒绝。参考值、误差算法和阈值仍需独立复算。
2. `verification/failures/<digest>/event.json` 保存本次版本、任务、运行资源、预期 ID、异常和所有可解析的报告行，重复行原样保留。`report.md` 列出问题与运行链接。`meta.json` 是小索引，日常汇总不需重读大样本。报告过期、缺失或格式损坏时只登记能确认的事实，保存原文件到受控目录并在回执指出位置。无法解析的字节、命令输出和未声明文件不会自动收集。先脱敏再交给工具。
3. [版本档案](../../engkit-verify/references/archive.md) 中已证伪的数值事件直接链接到原快照，回滚不另算一次。旧项目没有运行号或结构化样本时按原始记录建立人工诊断，不编造复发次数。正式签收或引用快照前仍执行归档完整性检查。
4. 重新计算使用新的 `run_id`，保留旧证据。拒收的样本与失败记录不能用于成功复用，不能为消除失败删点或调整门槛。人工诊断、原始事件和自动汇总分开保存。

## Lead 怎样处理复发

运行 [接力工具](../scripts/relay.py) 的 `sync`。`verification/failures/index.md` 按任务、样本、症状给出稳定 D 编号及历次事件。`diagnostics.md` 链接最近证据和历次建议。同一运行反复汇总只计一次。两个不同运行号出现同一症状就在 `lessons.md` 出现**复发提醒**。这是历史线索，不能断言根因相同，仍需核对各版本、单位、主机和适用条件。

Lead 把每次判断独立追加到 `verification/failures/notes/`。`$group` 从索引读取。无可信备选时一起省略 `--fallback` 与 `--switch`。内容相同且依据不变时不重复写。

```powershell
python -X utf8 -B $relay diagnose $plan $group --prefer "先核对初值" --why "首点未积分就已超限" --fallback "检查读出单位" --switch "内部初值正确但输出仍偏移" --model "$model" --effort "$effort"
```

按 [诊断规范](../diagnosis/guide.md) 在手写区登记状态、影响范围、执行过的方案和反证。只有原失败样本与相邻回归都独立通过，才在 `lessons.md` 的手写区追加 L 编号，引用 D 编号、失败和成功两份证据、适用范围及已知例外。旧建议及失败样本始终可追溯。

可直接查看演示的 [S01 失败索引](../../engkit-verify/example/verification/failures/index.md)、[诊断建议](../../engkit-verify/example/diagnostics.md) 与[原始验收表](../../engkit-verify/example/verification/history/000000002-8b66ced9b61d/snapshot/verification/F-001/acceptance.md)。
