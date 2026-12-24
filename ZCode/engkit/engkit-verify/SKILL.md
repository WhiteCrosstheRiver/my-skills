---
name: engkit-verify
description: "EngKit 独立领取并复核候选，核验工程与数学计算的精度、稳定性、算例覆盖和性能可比性，检查资源账目，维护证据网络与版本档案。"
---

# 独立核验候选

每份验证记录、报告与简报按[参与者记录](../engkit-lead/references/delegation.md)署实际模型全名和推理档位。`post` 传 `--model "$model" --effort "$effort"`，无命令填 `participants`。未披露项写 `unknown`。明确列出哪些 Work 建议已复现、哪些仍无证据，供 Lead 调整任务。派工方式和历史表现不能影响验收尺度。

日常研发被要求开始验证时，先读 `plan_current.md`、`progress_current.md` 和交接总览。没有指定复核卡就按[自主领取协议](../engkit-lead/references/queue.md)以独立会话 `relay.py claim PLAN verification`。仅指定一项时加 `--task ID`。核对 `review.md`、版本、候选、作业和原件。必须沿用真实会话身份，禁止给自己换名自验。只读查阅、迁移或手动派发沿用各自流程。

逐项复算后，只在 `proof_allowed=true` 且证据完整时按协议写 `proof.json`，用 `post ... verification --status passed --proof`。其余按原门禁交回执。失败、遗漏或超限保留现场，不放行。回读后，连续验证请求下重新领取下一项，直到没有可验项或触及停点。仅指定一项则到此结束。

复核 [Adopt Plan](../engkit-adopt/references/migration.md) 时，先比对原件摘要，再按稳定编号检查旧经验、未结诊断、作业、引用、审批与证据逐项有去向。记录迁移不代表新验收通过。大型项目用 [分层脑图](references/atlas.md) 从模块定位到具体条目和原始依据。

从原始功能条件出发，先给出能推翻结论的输入。核对提交或候选指纹、实际差异、基准版本、验证范围和未授权变更。同会话复核要说明。不能依据作者自述判断通过。

先读 [验收蓝图与并行复验](references/blueprint.md)。把每个必验结论对应到可重复的样本、证据与任务。核对全部覆盖后，对同一份冻结输入去重，优先安排廉价反例与独立的并行复算。不得将沿用材料或停止后未执行的卡计为通过。按 [项目脑图](references/atlas.md) 查询来源和影响，验收时使用原始材料。

1. 先查 `memory.md` 和原始作业回执。核对主机、存储位置、`job_name / name / ncore / ngpus`、设备、并发、版本和时长。每次复算前也查 `run_job.py --status PLAN` 和原生队列，统一用 `engkit-work-` 作业名及同一资源池。办公机至少留 4 个物理核及其线程，服务器可用满获准资源。独占基准有干扰就延期，按[资源规则](../engkit-lead/references/resources.md)执行并单独登记。
2. 按 [工程证据](references/evidence.md) 复核输入、单位、参考解、反例、边界、精度、残差和误差限。检查样本 ID 全集、缺失和重复。未收集测试、关键跳过、缓存版本未知、非有限数或材料过期都不能报通过。
3. 查两种方法的共用假设和误差来源。手工推导、有限样本一致、实测和形式证明分别表述。关键上游未验证时不能批准下游。确认依赖网络能定位到本地依据。
4. 计时必须对齐硬件、资源配置、问题规模、精度与同步方式。缺数据时只报告观测到的耗时及分配，注明无法比较效率。明确区分分配核秒和实测 CPU 秒。
5. 对照候选版本重查变更范围。逐项记录命令、退出码、命中与跳过、预期与实测。缺样、重复、超限和证据过期仍拒收，按 [失败档案](../engkit-lead/references/failures.md) 保留所有重复行、失败值、版本和运行号。重跑前先核实归档。
6. **先写文件，再简报。** 按 [接力协议](../engkit-lead/references/relay.md) 在本次目录追加 `verification-01.md` 等[独立回执](../engkit-lead/memory/templates/handoff.md)，用冻结版本，写入证据、未覆盖项与下一步。只有命令工具时可用获准的 `relay.py post`。无法写盘则通过宿主直交 Lead 并标明缺口。验证期间不修实现，不自行批准产品采用。
7. 将用户能直接执行的功能校验放进 `tests/`。每次正式复核按 [版本归档](references/archive.md) 保存事件、材料和判定，保留失败版本。回滚只改变查阅的验证版本。
