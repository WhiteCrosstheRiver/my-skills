# 跨工具接力与人工审计

**交付先写文件，再向对话简报。** Lead 自己取回执、对照真实改动和证据、更新进度并安排下一步。用户只需看阶段结果，决定范围、成本和风险。中途换会话也不要求人转述。

## 信息怎么流动

**默认走[自主领取](queue.md)**。新一轮只需 Lead 发布一次。脚本按角色生成下表中的派工与复核卡，自动汇总状态。下文 `assign / review` 示例仅适用于手工派卡。用户未给卡号时，执行与验证角色先查本轮队列。

每次写入都按[实际参与者与执行方式](delegation.md)署名。示例 `$model`、`$effort` 由当前角色的宿主实报提供，未知项显式写 `unknown`。

| 写者 | 写入 | 下一位看什么 |
| --- | --- | --- |
| Lead | `plan_current.md`、`plan.md`、本轮任务板、`handoffs/W1/A01/assignment.md` | 执行者先核当前轮再查本卡 |
| 接力脚本或 Lead | `progress_current.md`、`progress.md` | 当前状态及历次检查点，原件见下行 |
| 执行者 | 该目录的 `work-01.md`、`work-02.md` | Lead 读最新有效回执和实际差异 |
| Lead | 冻结版本后写同一目录的 `review.md` | 验证者独立读取原始条件和候选 |
| 验证者 | `verification-01.md` 等、原始证据 | Lead 对照版本、运行账本和失败样本 |
| Lead | `handoffs/overview.md`、`memory.md`、`diagnostics.md`、`lessons.md` | 接班时先读速览，按编号下钻，阶段总结交给用户 |

不同工具可共享一个获准目录或使用项目已有的同步通道。同一次派发每个角色只有一个写者。Lead 维护计划，领取及状态更新由接力脚本在唯一任务板上加锁执行。交接路径以计划文件所在目录为根。工作区可以另设。角色仅能新增自己卡上的回执和获准的输出，不能改别人记录。跨主机先核对同步完成、路径映射与实际候选。不要同步凭据或未经许可的原始数据。

## Lead 每轮执行

以下命令由 Lead 运行。`$lead` 是技能目录，`$plan` 为已校验的计划路径。示例使用[并行计划](../assets/parallel.json)的工作副本。接班、派工前、收到作业或子会话返回时、任务状态变更后，以及结束本轮前，主动同步。跨会话无需读取原聊天。

```powershell
$relay = Join-Path $lead "scripts/relay.py"
python -X utf8 -B $relay sync $plan
python -X utf8 -B "$lead/scripts/board.py" $plan
```

- `board.py` 只读，实时列出 `inbox`、资源和就绪组。`sync` 重建短摘要与索引，仅替换记忆和总览的 `engkit:` 标记区，保留手写内容和进程账本。已发布的任务板还会补录进度历史并刷新当前进度。脚本不替人审批，也不执行回执中的命令。
- 正在等外部执行者时可用 `python -X utf8 -B $relay sync $plan --wait 60`，有新回执就提前返回。等待期间不占写锁。若计算启动器正在记账，先只读查看，再等正常释放 `.compute.lock` 后同步。不要强删锁或重跑不确定的作业。
- 脚本不常驻，也不唤醒其他模型。已获授权的会话或调度器负责调用。若当前角色只读，由存在直接返回通道的宿主把完整回执交给 Lead，Lead 代存并注明来源。没有共享目录也没有回传通道时，标明这次未落盘、未收到，停止依赖它的动作。不要伪造消息或要求用户反复搬运。

### 1. 手工派发

研发首次派发和换版先按[版本、估时与打断](rounds.md)发布。已有生效版直接核对。只有未发布的历史板和迁移板沿用旧接力模式。Work 先交开工回执，分段存档，结束时再交候选。

```powershell
python -X utf8 -B $relay assign $plan W1 A01 --model "$model" --effort "$effort"
python -X utf8 -B $relay assign $plan W2 A01 --model "$model" --effort "$effort"
```

先核实工作区、独占写者、资源和可复现基线。派发逐卡登记，工作可以并行。工具复核依赖与预算，通过后写卡、将 `todo` 改为 `active` 并刷新总览。需要 Git 基线时从实际工作树根运行，在命令末尾增加 `--snapshot $snap`，计划目录和快照均放在该工作树外。也可用冻结副本和项目已有的校验清单。`reads/writes` 约束工程文件，交接文件的新增权限另按本卡指定目录授予。需要时另记真实负责人、作业号和工作目录。

### 2. 回执

执行者即使没有命令权限也可直接写 Markdown。复制卡末尾的回执模板，保留任务号、尝试号、指纹和角色。填写结果、下一步和详情，保存结束标志，按 [回执规范](../memory/templates/handoff.md) 回读。进展、受阻、失败和完成分别追加。聊天保留一句结果与文件位置。

Lead 每次先查 `inbox`，再打开指向的回执和原件。旧尝试只保留历史。半写入、编号缺口、角色或候选不匹配会标为 `invalid`，不能用旧的通过结论补位。检查同步和写者，必要时保留坏件，用下一编号补发完整记录。不能保证安全时换新尝试号。回执本身不是授权。

### 3. 手工派卡后的独立复核

```powershell
python -X utf8 -B $relay review $plan W1 $candidate --model "$model" --effort "$effort"
```

Lead 实测差异和候选指纹 `$candidate`。仅允许 `ready` 且候选相符的执行回执进入 `review`。若执行者没有计算指纹的工具，可在执行回执中填 `pending`，由 Lead 核实后绑定真实版本。独立验证者必须使用冻结版本。对已有候选的纯验证卡，直接用 `assign $plan V1 A01 --verify $candidate`。不要把作者的自评交给验证者充当依据。

有命令权限的验证者也可使用下列命令。`$card` 是派工卡完整指纹，`$details` 是已脱敏的证据和未验证项。一次只写本角色的一份文件。先核实命令已获准、状态准确。

```powershell
python -X utf8 -B $relay post $plan W1 A01 verification --card $card --status failed --revision $candidate --summary "边界样本重复" --next "核对末步输出" --details $details --model "$model" --effort "$effort"
```

### 4. 签收或诊断

- `interrupted` 表示本次执行已打断。先对照 `progress_current.md`、`progress.md` 和现场。超时或缺更新时也检查运行状态，不能仅据时钟判定失败。按[复盘与修订](rounds.md)决定哪些输出继续用、哪些工作停做、哪些要换卡。

- `progress` 继续观察，`blocked / failed` 先查作业、失败记录和影响面，保留其他可并行的工作。确认旧写者退出后才可重派。重派用新尝试号，先留存旧计划，按影响范围清除旧的 `relay / attempt / baseline / proof / approval` 和候选绑定，重新检查依赖与就绪状态。
- 普通 `passed` 只表示验证者已提交结论。只有 `queue.accept` 预授权、独立复核并附合格 `--proof` 的卡可以自动转 `done`。其余由 Lead 核实文件、运行号、独立性和完整覆盖，按 [任务板](operations.md) 录入 `proof`。有人工决定的进入 `audit`。失败和重复场景按 [失败档案](failures.md) 处理。
- `memory.md` 只放阶段状态、执行资源和追查入口。查设计读 `architecture.md`，查验收边界读 `features.md`。参看 [示例记忆](../../engkit-verify/example/memory.md) 和 [任务总览](../../engkit-verify/example/handoffs/overview.md)。

## 让人只处理需要判断的事情

对放宽误差、变更公共语义、真实数据操作、部署和其他约定要复核的动作，规划时把具体决定写入任务的 `audit_question`。把可能产生高影响的动作拆到下游，当前卡只做到可审查的候选。没有授权时不执行下游动作。

- 技术验收通过后，保留证据并改为 `audit`。任务板输出问题、候选版本和 `review_id`。先展示问题、影响、建议和证据链接。等人决定时仅冻结相关路径与依赖，继续其他授权工作。没有回复不代表同意。
- 只有核实真实、明确、适用的人工决定，协调者才可将原文中的决定记为 `approval`，包含 `decision`（同意为 `approved`）、`by`、带时区的 `time`、`source`（消息或审批单定位）与本次 `review_id`，再改为 `done`。拒绝或要求修改时保留历史，修订后重验。禁止 AI 自行填写虚构审批。
- `review_id` 绑定任务契约、项目约束、版本和证据。改动这些输入后旧批复不再匹配。检查器只校验记录一致性，不能验证审批者身份。计划和原始审批放在执行者不能修改的位置，实际部署仍以受保护的审批系统为准。上游重开、候选改变或材料更新时沿依赖链重验。
- 主动发现的工作默认只记录建议。只有已获授权的规则才能启动任务。无人值守前先明确预算、停止条件和人工接管方式。脚本本身不会常驻、监听消息、自动调用模型或对外发送内容。

设计参考 DeepSeek 公开研究原型的 [人机协作原则](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/000-philosophy.md)、[任务执行与恢复](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/003-execution.md) 与 [审计面板](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/005-panel.md)。这里用普通文件与本地检查器实现接力，不要求安装该原型。
