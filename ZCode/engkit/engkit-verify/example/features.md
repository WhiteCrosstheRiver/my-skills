# 模拟器项目 · 功能

| ID | 场景 | 输入与期望 | 反例 | 模块与任务 |
| --- | --- | --- | --- | --- |
| F-001 | 用户核查放电模拟的数值精度 | 输入规定时刻，数值电压应与参考一致到约定限度 | 非网格时刻、单位错误、样本漏失、单点超限 | [M1 至 M3](architecture.md) · [T1](handoffs/T1-A01-assignment.md) |

- [验收契约](verification/F-001/contract.json) 给出允许误差和输入域。[推导](verification/F-001/derivation.md) 解释参考解与盲点。
- [计算路线与人工问题](verification/F-001/index.html) 和 [逐点证据](verification/F-001/acceptance.md) 来源相同。
- 示范范围内的数值检查已经执行。正式采用阈值仍待人工决定，详见 [计划](plan.json)。
