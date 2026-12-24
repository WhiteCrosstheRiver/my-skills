# EngKit · 数学与工程计算优化技能组

在技能列表搜索 `engkit-` 可找到全部 **4 个入口**。成熟工程首次接入从 `engkit-adopt` 开始，日常维护从 `engkit-lead` 开始。

[黎曼蓝图示例](engkit-verify/example/verification/riemann-map/index.html)　·　[RC 项目脑图](engkit-verify/example/verification/map/index.html)　·　[接管计划](engkit-adopt/references/migration.md)　·　[验收蓝图](engkit-verify/references/blueprint.md)　·　[并行计划](engkit-lead/assets/parallel.json)　·　[诊断记录](engkit-lead/memory/templates/diagnostics.md)

| 技能 | 什么时候用 | 包含的工作 |
| --- | --- | --- |
| [engkit-adopt](engkit-adopt/SKILL.md) | 老项目接入、渐进重构 | 建立可信基线，沿用有出处的既有结果，定位需重验的范围 |
| [engkit-lead](engkit-lead/SKILL.md) | 开始项目、接班、卡住了 | 强模型规划、分配资源、[维护记忆](engkit-lead/memory/guide.md)、[诊断异常](engkit-lead/diagnosis/guide.md)、汇报与人工审计 |
| [engkit-work](engkit-work/SKILL.md) | 执行本轮计划 | 领取就绪任务、整理算例、改进实现、按配额运行、交件后继续领卡 |
| [engkit-verify](engkit-verify/SKILL.md) | 独立验收或查历史 | 复算、反例、效率对照、[证据与报告](engkit-verify/references/evidence.md)、[归档与回滚](engkit-verify/references/archive.md) |

原来的 6 个日常入口合并为 3 个，另设 1 个专门负责接管存量工程。旧的规划、记忆和诊断请求统一交给 `engkit-lead`，执行交给 `engkit-work`，核验和证据交给 `engkit-verify`。旧命令和项目自定义代理需改用新名称。整组放在同一技能根目录，不另装旧副本。

从 [阶段报告](engkit-verify/example/verification/F-001/index.html) 看结论，从 [memory.md](engkit-verify/example/memory.md) 接手工作。适用于数学建模、仿真、求解器、科学计算库和 CPU/GPU 性能优化。规划者可以是任意工具中的强模型。轻量模型按任务卡实现与复算。

## 旧项目接入

单独调用 `engkit-adopt` 即可[一键接入](engkit-adopt/references/migration.md)。Lead 自动定位目标、复用旧预览，建立或续接本地记录并检查地图。打开 `adoption/current.md` 接班。已有记忆、经验、计划和验收门槛保留原位。没有有效结论登记时生成资产关系图。旧工程问题留在原流程处理，不要求逐项确认。只有明确要求预览时才停在只读评估。

两份脑图都支持中英文切换、滚轮或加减按钮分层查看，以及复制条目详情地址。大图自动生成配套索引，详见 [脑图使用与规模边界](engkit-verify/references/atlas.md)。

## 换会话也能接着做

| 会话 | 可以直接说 | 文件里会留下什么 |
| --- | --- | --- |
| Lead | `$engkit-lead 审视进度，制定下一轮计划` | 发布估时、依赖、工作范围和本轮领取队列。此时不启动作业 |
| Work | `$engkit-work 开始工作` | 加锁领一张，分段存档，交付后继续领独立项 |
| 独立 Verify | `$engkit-verify 核验待审候选` | 复算并提交证据。仅预授权技术项可自动签收、解锁下游 |

详见[自主领取与连续接力](engkit-lead/references/queue.md)。每个会话可用同一身份找回自己的卡。旧版没有队列时保留原权限，由 Lead 在下次修订时写入。各角色需由用户或获准宿主调用，脚本本身不唤醒模型。

**每次计划与工作记录均标注实际参与模型及推理档位。** Lead 结合 Work 的实现、问题反馈和独立复核结果，按任务选择分步指导、常规执行或直接给目标。计划中的预计人选与实际回执分开记录。见[参与者记录与调整派工](engkit-lead/references/delegation.md)。

**想打断时直接说“暂停，保存现场交给 Lead”。** Lead 发布 `大.中.小-r修订`、并行预计耗时和分卡复查时间。Work 先报开工再分段存档。看 `plan_current.md` 知道本轮目标，看 `progress_current.md` 知道做到哪里。历史只追加到 `plan.md` 和 `progress.md`。直接点停止可能来不及补记，Lead 接班会先核对已有检查点和真实作业。详见[计划、进度和打断](engkit-lead/references/rounds.md)。

执行者先写 `work-01.md`，验证者独立写 `verification-01.md`，然后各自给对话一句简报。Lead 在接班、派工前和收到结果时主动同步。打开 [任务总览](engkit-verify/example/handoffs/overview.md) 就能分清已完成、待审核和下一步。文件接力依赖共享目录或宿主直接回传，模型不必共享聊天。见 [接力协议](engkit-lead/references/relay.md)。

失败样本保存在 `verification/failures/`，已归档的反例直接链接原快照。比如 [S01 超限记录](engkit-verify/example/verification/failures/index.md) 能追到错误数值和 [Lead 的建议](engkit-verify/example/diagnostics.md)。同一症状在两次不同运行中出现时，`lessons.md` 自动列出复发提醒。正式经验须通过原样本复验和相邻回归。见 [失败档案](engkit-lead/references/failures.md)。

## 人要看什么

阶段总结说明**本轮成果、可用范围、实现方法、局限和需要人决定的事**。例如“在理想电路的十个时刻，数值法与参考结果都在允许误差内。还没验证实物或哪种方法更快。建议先仅用于仿真。”

要核查某个结论，在报告中按 `Ctrl K` 搜功能编号、算法、文件或关键词。选中后看直接前提和影响，必要时追溯全部依赖、筛选待处理项。原始推导和计算明细由验证者复核。这个示例没有真实产品批准或形式化证明。

在 [版本档案](engkit-verify/example/verification/index.html) 搜 `S01`，能看到 v2.0.0 故意引入的反例。选择“仅回滚”可查看恢复 v1.0.0 的原因。回滚只更新查阅的验证版本，不改变代码或审批。面向使用者的 [功能检查](engkit-verify/example/tests/test_voltage.py) 可直接运行，`selftests/` 仅供技能维护者自检。

## 每段计算都要记资源

多会话在同一执行主机、同一账户下默认共用一张占用表。每次申请先查已有作业，再按空闲的 CPU 和已指定的 GPU 原子分配。例如 `engkit-work-fasp-c16g1-scf-crs-007` 表示 FASP 的 SCF 任务，16 个逻辑处理器、1 张 GPU，运行号 crs-007。用 `run_job.py --status PLAN` 查当前作业。多账户、集群和外部进程按[跨会话资源规则](engkit-lead/references/resources.md)协调。

`memory.md` 记录实际主机类型、主机名、IP、工作目录、存储根路径与最近一次运行。历史位置按运行号查原始回执。新计划默认本地办公机，至少留出 4 个完整物理核及其全部线程。指定远程服务器并核对身份后，可以用满获准的资源。

1. 先确认获准使用的资源池，再声明每段 `name`、`ncore`、`ngpus` 和非零 GPU 的编号。`ncore` 统一按逻辑处理器计。纯 CPU 进程明确写 `ngpus=0`。
2. [任务板](engkit-lead/references/operations.md) 检查依赖、文件、CPU 总量和 GPU 冲突。[本地启动器](engkit-lead/references/resources.md) 跨项目核对占用，分配互不重叠的 CPU 和 GPU。每个运行目录保留单一记账者，设置 CPU 亲和性与常用线程、设备掩码。实际资源隔离依赖运行平台。
3. 每次尝试单独写入 [memory.md](engkit-verify/example/memory.md) 和 [原始运行记录](engkit-verify/example/runs/solve-02.json)。核对分配、墙钟时间和 CPU 时间。缺少实际利用率就明确标记。
4. 先保证结果同样正确，再用相同输入、精度、硬件、并发和计时边界多次比较。申请更多核后提前完成，只能说明该配置下耗时更短。详见 [如何判断效率](engkit-lead/references/resources.md)。

## 接班时只读需要的文件

```text
project/
├── memory.md            上次做到哪、下一步、每段用了哪些资源
├── architecture.md      模块入口、算法依赖和共享假设
├── features.md          用户场景、适用边界和反例
├── diagnostics.md       未解的问题和已失败的尝试
├── lessons.md           已复验的解决办法与另列的复发提醒
├── plan.json            资源池、依赖、任务与人工决定
├── handoffs/            overview.md、派工卡、执行与验证回执
├── runs/                每次运行一个 JSON
├── tests/               使用者可直接运行的功能检查
└── verification/
    ├── blueprint/       目标、前提、检查、样本、回执
    ├── map/             项目全景与按需查询
    ├── index.html       跨版本事件档案
    ├── failures/        拒收样本、诊断建议与事件索引
    ├── history/         按事件保存快照、清单、判定与回滚原因
    └── F-001/
        ├── index.html
        ├── network.json
        ├── contract.json
        ├── observations.json
        ├── derivation.md
        ├── acceptance.md
        └── run.py
```

所有项目目录和文件名使用英文 ASCII，阶段说明使用读者熟悉的语言。现有项目先核对原记录位置，迁移前检查引用。迁移后只维护一套记录。

跨工具按 [接力与审计](engkit-lead/references/relay.md) 交回 Markdown。使用 ZCode 时先核实可用模型与代理，见 [可选配置](engkit-lead/references/routing.md)。技能加载不会自行更换模型或购买额度。

## 如何让验证少等、少算

[版本与排程](engkit-lead/references/planning.md) 把大版本能力、中版本方法和小版本修复写在一起。计划修订号独立管理。互不干扰的实现与检查同时列入计划。先核对完整覆盖，再合并共享检查、复用相同条件下的可信结果、并行计算。独占基准保持串行。诊断给出首选方案、依据、备选以及切换条件。

[项目脑图生成规则](engkit-verify/references/atlas.md) 支持现有功能报告、验收蓝图和接管索引。RC 例子的旧版数值通过与新蓝图待执行可以同时存在。图上标明来源和状态，保留原始结果。

## 示例请求

```text
/skill engkit-lead 评估现有求解器的精度和性能。你负责规划、诊断，轻量执行者和验证者分开。
本轮最多 4 个逻辑处理器，0 张 GPU。先做对照实验，每个进程写 name、ncore、ngpus。
告诉我适用范围、是否值得采用和仍有的风险。保留我的改动，不提交或上线。
```

## 本地自检

在本目录执行。使用 Python 3.9+、Git、pytest、Windows 或 Linux。测试只在临时目录运行 CPU 示例，不调用模型。当前机器已登记本目录为 ZCode 技能根。

```powershell
$root = (Get-Location).Path
(zcode skills list --json | ConvertFrom-Json).skills |
    Where-Object { $_.rootPath -eq $root } | Select-Object name, path
python -X utf8 -B -m pytest -q engkit-verify/example/tests
python -X utf8 -B engkit-verify/scripts/archive.py check engkit-verify/example/verification
python -X utf8 -B -m unittest discover -s engkit-adopt/selftests -v
python -X utf8 -B -m unittest discover -s engkit-lead/selftests -v
python -X utf8 -B -m unittest discover -s engkit-verify/selftests -v
python -X utf8 -B engkit-verify/scripts/evidence.py engkit-verify/example/verification/F-001
python -X utf8 -B engkit-lead/scripts/board.py engkit-verify/example/plan.json
python -X utf8 -B engkit-lead/scripts/board.py engkit-lead/assets/parallel.json
```

示例中 T0 完成，T1 的数值通过、应用范围待确认，T2 等待该决定，T3 可以独立继续。人工决定要核对原始授权。任务板检查记录一致性，无法替代真实身份认证。
