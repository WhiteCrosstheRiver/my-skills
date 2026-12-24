# 项目接班说明

项目目录、分支、当前版本、核对时间与时区待填。

<!-- engkit:host -->
## 当前计算主机与最近一次运行

- 类型 local / remote，主机名、实际 IP、核对时间、运行状态、作业号待确认
- 工作目录、数据与结果的绝对路径、原始记录和验证材料位置待确认
- 物理核、逻辑处理器、办公预留、可用配额和 GPU 编号待确认。本地至少留出 4 个完整物理核。远端可使用全部已分配资源。
- 跨会话占用表位置、查询时间、已有作业全名、CPU/GPU 编号、独占项、外部队列与可用余量。每次提交前复查。
<!-- /engkit:host -->

## 上次做到哪

- 这阶段要解决什么问题，结果适合谁用
- 已验证的范围、还没验证的部分、要人决定的事
- 哪个任务在运行、谁负责、作业号、能否安全重跑
- 按角色列当前实际参与模型和推理档位，未披露项写 unknown。按任务类别链接最近的 Work 反馈、独立复验和 Lead 派工依据

## 下一步做什么

- 先查仍在运行的进程和原有改动，再列一项可安全继续的操作
- 受阻任务、原因、哪些工作可以继续

## 去哪里找依据

| 想查什么 | 对应位置 |
| --- | --- |
| 模块依赖和算法入口 | architecture.md 中的模块与符号 |
| 用户场景与支持范围 | features.md 中的功能编号 |
| 本轮计划和进度 | 研发目录绝对路径、plan_current.md、progress_current.md |
| 历史计划与检查点 | plan.md、progress.md、plans/ 中的冻结快照 |
| 当前任务和回执 | 当前板文件名、handoffs/overview.md 与当前尝试号 |
| 计算证据 | verification/ 中指定版本的 index.html 和 acceptance.md |
| 故障与经验 | diagnostics.md 和 lessons.md 中的编号 |

## 每个计算进程都要登记

每段求解、预处理、验证、基准测试和重试分别给出 job_group、name、ncore、ngpus。name 用稳定的英文短名，每次使用新的 run_id。提交全名为 engkit-work-大任务-c核数g卡数-小任务-运行号。ncore 按逻辑处理器计。CPU 单独计算明确写 ngpus=0。没有分配记录不能开跑。失败和中断也要保留原始记录。

## Compute runs

| run_id | task | name | ncore | ngpus | CPU IDs | GPU IDs | state | wall_s | CPU_s | exit | record |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
