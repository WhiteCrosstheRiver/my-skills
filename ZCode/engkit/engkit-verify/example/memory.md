# RC 模拟器 · 接班说明

<!-- engkit:host -->
## 当前计算主机与最近一次运行

分发示例 · local 本地办公机。旧运行未采集主机名和 IP，不从当前电脑推断。工作目录为示例项目根目录，运行记录在 `runs/`，计算材料在 `verification/F-001/`。目前没有运行中的示例进程。

新运行按真实主机更新本节。本地至少预留 4 个物理核及其全部线程。示例[版本档案](verification/index.html)中两次演示复算的 IP 与绝对路径已经脱敏，不能用于跨机器性能比较。
<!-- /engkit:host -->

## 上次做到哪

第一阶段核对了理想模型下的十个时刻。两种算法都已运行，十个点的差异都在示例限值内。这里只验证了数值一致性，不能说明哪种算法更快，也不能代表真实元件。

## 下一步做什么

- T1 等人决定是否把使用范围限定为理想电路仿真。T2 等这项决定，T3 可先核对代码入口。
- 读 [阶段报告](verification/F-001/index.html) 就能判断范围。复核时对照 [任务板](plan.json)、[派工卡](handoffs/T1-A01-assignment.md) 与 [验证回执](handoffs/T1-A01-verification-01.md) 的版本。

## 去哪里找依据

| 想查的问题 | 打开 |
| --- | --- |
| 这个功能适合什么场景 | [功能和边界](features.md) |
| 两条计算路线分别在哪个文件 | [模块与依赖](architecture.md) |
| 误差和数据从哪里来 | [逐点核对](verification/F-001/acceptance.md) · [推导与假设](verification/F-001/derivation.md) |

每行代表一次本地前台进程。ncore 按逻辑处理器计，ngpus 为分配的设备数。时间包含进程启动，CPU_s 是进程 CPU 时间，短任务可能因计时分辨率显示为 0。实际 GPU 利用率未采集。

## Compute runs

| run_id | task | name | ncore | ngpus | CPU IDs | GPU IDs | state | wall_s | CPU_s | exit | record |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| solve-01 | T0 | rc-solve | 1 | 0 | [0] | [] | finished | 0.2989408 | 0.203125 | 0 | [JSON](runs/solve-01.json) |
| solve-02 | T0 | rc-solve | 1 | 0 | [0] | [] | finished | 0.5074119 | 0.21875 | 0 | [JSON](runs/solve-02.json) |
| check-01 | T1 | rc-check | 1 | 0 | [0] | [] | finished | 0.7835688 | 0.375 | 0 | [JSON](runs/check-01.json) |

<!-- engkit:relay -->
## 接班速览

[任务与回执](handoffs/overview.md) · 可并行派工 T3

- T1 · 待人决定 · 检查十个采样点，给出可用范围 → 本阶段是否只将求解器用于理想电路仿真，实物测量另行验证？

[失败档案](verification/failures/index.md) · 1 类症状，0 类复发 · [诊断](diagnostics.md)
<!-- /engkit:relay -->
