# 任务板与变更检查

这里只用于需要依赖管理、独立验收或跨会话恢复的批次。脚本使用 Python 3.9+ 标准库。Lead 维护计划，接力脚本加锁登记获准的状态变化。`board.py` 只计算状态或保存基线，不自动改计划、调模型、运行测试、提交或回滚。

## 1. 准备一批

在项目认可的位置保存 UTF-8 JSON。建议把任务板、基线与脱敏日志放在工作树外的本次任务专属目录。用稳定的绝对路径交接。计划参考 [plan.json](../assets/plan.json)，示例路径和命令需按项目重写。小任务可直接跳到第 3 节。

| 字段 | 含义 |
| --- | --- |
| `goal`、`constraints` | 项目目标、非目标、授权、停止条件 |
| `host` | 执行主机。`local` 默认留 4 个物理核，`remote` 需匹配服务器名称和 IP，按获准配额分配 |
| `roadmap` | 版本、修订号与三层目标，见 [版本计划](planning.md) |
| `queue` | [本轮领取授权](queue.md)，含工作区、Work 任务、纯验证版本和独立技术签收子集 |
| `estimate_s / exclusive` | 预计持续秒数，正整数。独占计时设 `exclusive=true` |
| `delegation` | [按同类任务表现派工](delegation.md)，含方式、预定模型和档位、证据依据和具体指令。旧卡缺失时按常规执行 |
| `pool` | 本计划的单节点 CPU 和 GPU 上限。详见 [资源规则](resources.md) |
| `job_group` | 新计算计划的项目或大任务英文短名，如 `fasp`。用于作业名和派工指纹，同机不同组共用占用表 |
| `kind / name / ncore / ngpus / gpu_ids` | 每个任务声明 compute 或 inspection、英文进程名、逻辑处理器数和 GPU 数。GPU 非零时列设备编号 |
| `tasks[].id / goal` | 本批唯一 ID 与可观察的任务结果 |
| `needs` | 依赖的任务 ID，不能成环，未验收就不能开工 |
| `reads / writes` | 相对仓库根的路径数组，使用 `/`。读取可列目录，写入只列确切文件。空写集表示只读 |
| `checks` | 非空数组。每项给出可复现操作与预期，脚本不执行这些文本 |
| `state` | `todo` 待领、`active` 已领、`submitted` 候选待领且路径保留、`review` 复核中、`audit` 等人判断、`blocked` 暂停、`done` 已验收 |
| `context / audit_question` | 可选的上下文指针字符串数组、需要人工决定的具体问题。见 [接力及人工审计](relay.md) |
| `reason / proof` | 阻塞时填原因。完成时填候选版本和与检查顺序一致的证据列表 |

在**目标 Git 工作树根目录**运行。`$lead` 指向 `engkit-lead` 技能的绝对目录，`$run` 指向已创建的任务专属目录。每次派发用新快照名，留存旧快照。

```powershell
$board = Join-Path $lead "scripts/board.py"
$scope = Join-Path $lead "scripts/scope.py"
$plan = Join-Path $run "plan.json"
$snap = Join-Path $run "T1-attempt1.json"
python -X utf8 -B $board $plan
```

`ready` 是可单独领取的任务，`wave` 给出路径和资源都不冲突的一组候选。全体有估时时按最长剩余路径优先，否则按卡片顺序。`forecast` 只预估有条件执行的任务，不能作为开工或验收授权。`available` 表示已扣除在跑任务的逻辑 CPU 和 GPU 编号。`busy` 包含已领和验收中。`audit` 单列已通过技术检查、仍需人工决定的任务，其路径保留且下游等待。`waiting` 标明未完成的依赖或被占用路径。`blocked` 和 `done` 分列。退出码 0 只代表结构与状态检查通过。没有就绪任务时检查阻塞与在跑作业，不能据此宣告完成。

## 2. 领卡与交付

默认按[当前轮协议](rounds.md)用 `relay.py publish PLAN --require-queue` 发布，再用[自主领取](queue.md)的 `claim / check / post / sync` 完成接力。`board.py` 的 `inbox` 直接读取最新回执和 Work 计时。`queue` 展示各角色的候选，实际授权以锁内领取结果为准。只有手工任务卡时，以下步骤仍可用于兼容，不重复派发。

1. 核对真实仓库、目标分支和约束。确定已无旧写者。运行 `python -X utf8 -B $board $plan --card T1 --snapshot $snap`。得到带工作目录与基线的单张卡。只读拆卡可以省去 `--snapshot`。
2. 同一主会话马上把这张卡改为 `active`，补充负责人、工作区、尝试号和快照位置。再把目标、边界、实际状态与必须的输入交给执行者。保存作业 ID。工具不加锁，多协调者要沿用项目的互斥领单机制。
3. 候选返回后改为 `review`，按下节检查。发现越界、未知残留、版本不符就先隔离并诊断。`blocked` 不保留路径占用，确认旧写者停止且残留已隔离后才能转入该状态。局部修复可保留原基线重验，范围或起点改变需重新规划。
4. 求解和验证计算通过 [本地启动器](resources.md) 或获准的原生调度器各自登记。检查本地 `compute` 卡的 `proof.run` 与同目录 `runs/<run_id>.json` 完全一致。完整示例见 [计划及运行回执](../../engkit-verify/example/plan.json)。
5. 实际检查都通过后主会话填写证据。有 `audit_question` 的卡先改为 `audit`，核对真实批复后再改为 `done`。下方仅展示纯文本审读卡的验收片段。工具会核对证据结构、声明的状态和计数，不读取日志判断真实性。**每次更新后重新计算就绪项**。若上游重开，同时让依赖它的卡回到待核实状态，保留旧证据并另做复验。全部完成后仍需检查集成版本。

```json
{
  "state": "done",
  "proof": {
    "revision": "实际提交或候选指纹",
    "results": [
      {
        "kind": "inspection",
        "status": "pass",
        "evidence": "核对输入定义与模型说明，采样时间统一为秒，电压统一为伏特。"
      }
    ]
  }
}
```

每项 `status` 必须为 `pass`，`evidence` 写实际操作、观察和来源。`kind=test` 要求退出码为零，`ran` 只计真正执行的测试且必须大于零。`skipped` 大于零时用 `skip_reason` 解释覆盖情况，关键用例没跑不能判通过。构建等 `kind=command` 只需额外提供 `exit`。人工核对 `kind=inspection` 记录核对依据，无需退出码。按实际检查类型记录，不能把零用例伪装成人工检查。

## 3. 单独使用范围检查

若领卡时已经保存快照，跳过第一行。以下三步分别发生在改动前、候选交付时和独立验证后。任一步非零就停下相关派工，查看错误。

```powershell
python -X utf8 -B $scope $snap --begin src/solver.py tests/test_solver.py
```

```powershell
python -X utf8 -B $scope $snap
```

核对 `changed`、真实 diff 和新增文件内容。预期有改动却为空时查清原因。保存报告中的 `fingerprint` 为 `$candidate`。独立执行并记录项目检查，再用原指纹复核。

```powershell
python -X utf8 -B $scope $snap --expect $candidate
```

- 检查分支、HEAD、暂存差异以及 Git 可见的已改和新增文件内容。保护基线里已有的草稿。预先改过的目标、忽略目标、冲突、链接等不安全情形可能被拒绝。不要为绕过检查清空工作区或强行提交。对同一张卡的修订保留原快照。不同卡要改同一未提交目标时，合并为一张有共同基线的卡，或在授权下隔离后人工核对。
- 工作树无 HEAD、复杂子模块、非 Git 或巨量未跟踪文件时，可改用受控副本和项目自己的版本/校验清单。前后明确记录文件集合、原有差异、内容校验值和测试对象。避免对整个巨型仓库反复生成全量快照。
- 范围检查依赖 Git 可见性。不会检测被忽略的副作用、仓库外写入、临时写后还原或外部服务调用。它也不能防止篡改快照。让主会话保管证据，按风险采用隔离权限。`ok=true` 仅表示未发现上述范围变化，仍需审查语义并跑测试。
