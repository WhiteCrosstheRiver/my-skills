# 自主领取与连续接力

日常研发使用同一份已发布的任务板。Lead 决定本轮权限，Work 与独立 Verify 被调用后各自领取。角色之间读文件，不需要用户搬运。只读检查使用 `board.py PLAN`。脚本不会自己启动模型或后台轮询。

## Lead 一次发布整轮

在新计划顶层加入 `queue`。示例中 W1、W2 可以先做，W3 的 `needs` 包含 W1。V0 已有单独冻结的输入。所有 ID 都要在 `tasks` 中存在。

```json
{
  "queue": {
    "workspace": ".",
    "work": ["W1", "W2", "W3"],
    "verification": {"V0": "baseline-v2.1.0"},
    "accept": ["W1", "W2"]
  }
}
```

- `workspace` 是执行主机上的真实工程根绝对路径。仅在任务板与工程根同目录时写 `.`。所有会话用同一个支持文件锁的本地任务板。不能让两个异步同步的副本各自领取。跨机器由同一个可信宿主代管领取，或使用原生调度器。
- `work` 写全本轮已授权的任务，包括尚未就绪的后续卡。Work 交付后已授权另一个会话独立核验该候选。`verification` 只给已有明确版本的独立验证卡，禁止与 work 重叠。不能预填尚未产生的结果。`ready`、`wave`、历史卡、聊天和预计模型本身都不授予权限。
- `accept` 是允许**按证据完成技术签收**的子集，默认空。优先纳入低风险、边界明确、能完整复核的中间项，以便下游自动解锁。涉及 `audit_question`、`acceptance` 蓝图、特殊门禁、受保护操作、需专家判断或不能复现实验时排除，使用原验收流程。只要需要人工决定就先写 `audit_question`。技术签收从不授权部署、提交、改变科研结论或产品采用。
- 领取前卡必须是全新的 `todo`。逐项列清输入版本、精确文件写集、资源、估时、检查和停止条件。写集只填实际产出的文件，不能用目录、可选输出或共享写集。按关键路径优先，同级用 `tasks` 顺序。独立任务尽量并行。需要隔离 Git 基线或人工派卡时保留在队列之外。
- 正常研发发布执行下行并检查输出的 `queue`。如果预计可开工却没有候选，检查 `waiting`、`blocked`、角色和范围，当轮修正。只发布，不代替 Work 领取。仅草拟或禁止启动的计划不加入队列。`--draft` 清空旧授权，发新修订前按实际情况重建，不继承旧卡或批准。

```powershell
$relay = Join-Path $lead "scripts/relay.py"
python -X utf8 -B $relay publish $plan --require-queue --reason "$reason" --model "$model" --effort "$effort"
```

## 两个角色共用的领取步骤

1. 读两份当前文件，`$plan` 取 `plan_current.md` 指向的实际任务板。`$lead` 是已安装的 engkit-lead 绝对路径，`$relay` 同上。`$model` 和 `$effort` 各会话填实际值，未知填 `unknown`。先查目标主机、占用和原生队列，核实外部写者和工作区。
2. 每个独立会话使用宿主真实、非敏感且稳定的标识。若未提供，可在该会话第一次生成一次 UUID 并记住。每次工具调用都显式恢复同一个 `ENGKIT_SESSION`，包括 `run_job.py`。不能拿模型名作会话名，不能读取他人 ID 来续领。会话名用于协作防重，不能替代身份认证。权限仍由可信宿主管理。
3. 选择实际角色，Work 用 `work`，独立 Verify 用 `verification`。限定单卡时追加 `--task ID`。示例中 `$sessionId` 已在会话中确定。每次领取先检查命令成功、状态和返回的 `issues`。失败不能沿用旧返回值。

```powershell
$env:ENGKIT_SESSION = $sessionId
$raw = python -X utf8 -B $relay claim $plan $role --model "$model" --effort "$effort"
if ($LASTEXITCODE) { throw "领取失败，检查当前版本和现场" }
$c = $raw | ConvertFrom-Json
$c
if ($null -ne $c.issues -and @($c.issues.PSObject.Properties).Count -gt 0) { $c.issues | Format-List }
```

| 返回 | 处理 |
| --- | --- |
| `claimed` 或 `resume` | 读取返回的 `path` 原件，核对 `workspace / version / task / attempt / card`。恢复前查旧作业与最新回执。只做当前一张 |
| `waiting` | 查看 `reason / skipped / waiting / busy / submitted / audit / blocked`。有未决复核就让独立 Verify 读队列。资源或写锁忙时在预算内适度等待重查，禁止删锁或抢占。无可推进项就留下简报，不能报全项完成 |
| `hold` | 本会话有暂停、超时、失败或未结束的另一角色任务。先查现场，按打断协议存档，不绕开 |
| `manual` | 旧版或仅人工派发。继续有效的指定卡。无卡时在接班简报写明需 Lead 发新修订，不自行补授权 |
| `complete` | 当前板全项已验收，保留集成与人工采用边界 |

领取由脚本加锁重读当前计划并登记尝试号。不能手改 `plan.json`。复核同一 Work 成果必须换独立会话。遇到宿主只提供读写文件工具时，由已有命令权限的主会话以该执行者的稳定身份运行领取、检查与交付，直接接收原始回执。无此通道则保留手动派卡，不能冒充已领。

## Work 交付后继续

在 `claimed / resume` 后执行检查。`claim` 的 `waiting` 表示没有领到卡。`check` 返回的是卡上最后一份回执状态，首次成功核对时 `waiting / seq=0 / next_action=open_checkpoint` 表示已经领卡，可以写开工回执。PowerShell 中检查 `issues` 的实际字段，空对象 `{}` 表示没有异常。

`$details` 和 `$summary` 在各步骤写真实内容。开工先写 `progress`，恢复时不重复第一条，按[打断协议](rounds.md)继续存档。每次计算前重查资源，领取不等于锁住物理设备。

```powershell
python -X utf8 -B $relay check $plan $c.task $c.attempt --card $c.card --model "$model" --effort "$effort"
if ($LASTEXITCODE) { throw "核对失败，暂停新操作" }
python -X utf8 -B $relay post $plan $c.task $c.attempt work --card $c.card --status progress --revision pending --summary "开工" --next "$milestone" --details "$details" --model "$model" --effort "$effort"
```

完成实际工作、确认作业退出和输出齐全后再单独执行交付。

```powershell
python -X utf8 -B $relay post $plan $c.task $c.attempt work --card $c.card --status ready --revision auto --summary "$summary" --next "独立复核" --details "$details" --model "$model" --effort "$effort"
```

脚本把卡指纹、声明的输出文件内容与交付摘要、正文绑定为候选。只读卡绑定报告。它不替代范围检查、原始输入核查或 Git 基线。`submitted` 释放本卡计算预算，保留路径隔离，依赖仍等待。回读成功后，若用户没有限定单卡且未触及停点，重新读当前版并领取独立项。版本改变先交接。异常按 `interrupted / failed / blocked` 记录，保留现场。

## Verify 独立复核与签收

按返回卡检查版本。复核前后比对候选与原始基线、范围和每项证据。验证输出另存，不能改 Work 的候选。只有 `proof_allowed=true` 且实际复核完整通过，才在本卡 `review.md` 同目录写 `proof.json`。按 `checks` 原顺序逐项写 `results`，每一项指向实际材料。以下是单条计算检查的结构示例。

```json
{
  "run_id": "verify-w1-01",
  "results": [
    {"kind": "test", "status": "pass", "exit": 0, "ran": 12, "skipped": 0, "evidence": "logs/w1.txt, 12/12 samples within the frozen tolerance"}
  ]
}
```

计算卡须用本次独立 Verify 的 `run_job.py` 成功记录，绑定会话、尝试号、候选、合同、主机和账本。普通命令用 `kind=command` 和 `exit=0`。只读审查使用 `kind=inspection` 并逐条写 `status`、`evidence`，不填运行号。覆盖不足、有跳过、超限或不能独立复现时，不传通过。脚本检查结构与账本，证据本身由 Verify 逐项核实。

```powershell
python -X utf8 -B $relay post $plan $c.task $c.attempt verification --card $c.card --status passed --revision $c.revision --summary "$summary" --next "$next" --details "$details" --proof --model "$model" --effort "$effort"
```

无自动签收权限时，复核通过也只交普通 `passed`，去掉 `--proof`。此卡列入 `reported` 等原流程签收，释放计算预算、保留路径、下游继续等待。失败独立留档。仅证据齐备的授权卡进入 `done`，下游重算就绪。写锁忙时回执先落盘，下一次 `claim / sync` 复核补记。确认实际状态再简报。会话可继续领其他候选，禁止自验、越权处理人审或替用户作决定。
