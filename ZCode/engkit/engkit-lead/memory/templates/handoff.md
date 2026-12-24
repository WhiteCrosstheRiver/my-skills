# 文件回执

以下为手动派卡示例。[自主领取](../../references/queue.md)用 `relay.py post`，保持领取时的 `ENGKIT_SESSION`，Work 交付用 `--revision auto`。无命令工具时由可信宿主代交，保留实际执行者和会话身份。

从卡末尾复制回执，使用 `handoffs/<task>/<attempt>/work-01.md` 或 `verification-01.md`。编号按角色从 01 起连续增加，禁止覆盖。JSON 单独成块，正文有实际事实，末行保留结束标志。

```json
{
  "task": "W1",
  "attempt": "A01",
  "card": "照抄卡片里的完整任务指纹",
  "role": "work",
  "participants": [{"role": "work", "model": "unknown", "effort": "unknown"}],
  "feedback": "覆盖整步终点，反向步长仍需补例，建议先复算反向单例",
  "status": "ready",
  "revision": "pending",
  "summary": "已修复末步重复输出，未运行测试",
  "next": "请 Lead 核对改动并冻结候选"
}
```

- 交付时间及时区、角色、宿主或模型（未知就标未知）、上一份回执
- 工作区、基线、实际改动路径与符号、当前写者与后台作业
- 提交全名 job_name、原生作业号、name、ncore、ngpus、CPU/GPU 编号、耗时和原始记录。列争用作业、等待原因和复查时间。未运行明确说明
- 可复现命令、预期与实测、证据路径、反例、失败样本和未验证项
- 诊断编号、下一项实验、若需人决定则说明影响

<!-- engkit:end -->

以上结束标志之后的说明不用复制。

- 每条 `participants` 第一位角色须与 `role` 一致。照宿主实报写模型和推理档位，未知字段用 `unknown`。多位参与者继续追加对象，核验者角色为 `verification`。切换时另写新回执。`feedback` 是一行有证据的观察和建议，无新增建议时省略。

- 执行者 `work` 可报 `progress / interrupted / ready / blocked / failed`。第一份用 `progress` 记录计划版本、开工时间、预计截止、首个里程碑。没工具实测候选版本时可填 `pending`。`ready` 仅表示候选已交付。
- 中断时用 `interrupted`，写实际耗时与最后有效进展、偏离或停手原因、运行中或不明作业、已保留的输出、未验部分、恢复位置和禁止重放的操作。`revision` 仍指候选版本，计划修订写在正文。
- 验证者 `verification` 可报 `progress / passed / blocked / failed`，`revision` 必须等于复核卡的冻结版本。正文写实际结果。
- 先回读文件，再在主对话简报结果和位置。缺写权时通过宿主直接返回完整内容并注明未落盘。任务状态与审批由 Lead 依据原件核对。
