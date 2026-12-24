# 按功能保存每轮验证

[示例档案柜](../example/verification/index.html) 支持按大版本、功能、样本编号、事件、原因和状态查阅。浏览不会写入任何文件。用户先看结论和可用范围，复核人再看误差、具体材料和指纹。示例中 v2.0.0 故意把初始读数改为 5.01 V，保留了实际运行得到的反例 S01。演示不代表产品版本或人工决定。

## 三类文件分别服务谁

- 项目 `tests/` 供使用者直接检查安装后的功能。覆盖典型操作、输入边界与错误提示。查看 [示例测试](../example/tests/test_voltage.py)，在示例根执行 `python -m pytest -q tests`。明确测试数、跳过和能说明的范围。
- 项目 `verification/<feature>/` 留给协作者与 AI。包含 [验收协议](evidence.md)、观测、推导、依赖和复现程序，可以包含大型材料子目录。每次正式复核都要留档，包括反例和未决前提。
- 技能目录内 `selftests/` 是维护技能脚本的自检。它们不能判定产品可用。

## 操作

在项目根执行，`$verify` 指向 `engkit-verify`。先用 [检查器](../scripts/evidence.py) 核对冻结的材料，再用 [归档脚本](../scripts/archive.py) 归档。可执行命令按任务预算登记。归档前停止该目录写入，不要打包私钥、令牌或无关数据。每次事件注明真实执行者和原因，说明触发变化的需求、算法、输入或假设。将源码提交号、外部数据清单和复核回执放在该功能目录内随材料保存。

```powershell
python -X utf8 -B "$verify/scripts/evidence.py" verification/F-001 --render
python -X utf8 -B "$verify/scripts/archive.py" record verification/F-001 --version v1.0.0 --actor verifier --reason "首次复核十个约定采样点"
python -X utf8 -B "$verify/scripts/archive.py" check verification
```

从事件原文取目标 `record` 的 `id` 作为 `$target`。明确需要恢复查阅版本时才调用回滚。

```powershell
python -X utf8 -B "$verify/scripts/archive.py" rollback verification/F-001 --target $target --actor lead --reason "新版本在零时刻超限，恢复上一版验收依据"
python -X utf8 -B "$verify/scripts/archive.py" rebuild verification
```

- 记录判定自动读取数值结果和上游状态。支持仅指约定样本全部通过且前提就绪。存在超限时列出反例，只有上游缺证时标前提未齐。后两者写入事件后仍返回非零。材料过期、缺失或不合法时拒绝生成判定，保留工作目录、运行失败记录和诊断，修复后重验。
- `verification/history/<event-id>/event.json` 保存时间、执行者、原因、前后版本关联、运行号、样本、阻塞前提、材料与网络指纹。`snapshot/` 冻结整个功能目录及对应运行回执，`manifest.json` 逐文件记录 SHA-256。跨功能引用需将依赖版本与事件编号另列在材料中。本工具按单个功能恢复。
- 回滚校验选定快照后追加事件，不改工作区、其他功能、已记录的失败或审批。档案当前选用版本由该功能最后一条事件决定。另行核对任务板和当前代码，不能把旧版通过当成新版通过。
- 原始材料按文件复制和分块计算指纹。网页只载入事件摘要，分批显示列表，点击再打开历史报告。需给快照预留完整磁盘空间。用 Git 保存时在项目根 `.gitattributes` 中设置 `verification/history/** -text`，避免文本换行转换破坏原始字节。原始主机信息可能含内网 IP 和个人路径，档案留在受控存储。分发需制作脱敏副本。
- `check` 对照事件链、清单和文件，`rebuild` 校验后重建网页。校验可发现内容变动，不能证明操作者身份或阻止有写权限的人删除尾部记录。重要审计需使用有版本保护的独立存储。异常中断后核实没有其他写者，再处理 `.archive.lock` 和未发布的 `.pending-*` 目录。已有完整事件只需重建页面，勿重复登记。
