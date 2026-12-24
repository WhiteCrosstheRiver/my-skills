# 模拟器项目 · 架构

[功能索引](features.md)　·　[可视化路线](verification/F-001/index.html)　·　[记忆](memory.md)

```mermaid
flowchart LR
  C[冻结采样和阈值] --> A[M1 指数解析解]
  C --> B[M2 数值积分]
  A --> D[M3 逐点验收]
  B --> D
  D --> E[给人看 HTML]
  D --> F[给模型看 Markdown]
  E --> G[人审计标准]
```

| ID | 入口 | 职责 | 不能破坏的约定 |
| --- | --- | --- | --- |
| M1 | [reference.py](verification/F-001/reference.py) · `reference` | 用指数函数独立求值 | 不调用候选实现 |
| M2 | [candidate.py](verification/F-001/candidate.py) · `voltage` | 分步计算电压 | 相同的初值、单位和采样网格 |
| M3 | [run.py](verification/F-001/run.py) · `main` 和 [evidence.py](../scripts/evidence.py) · `evaluate` | 收集两个输出，用契约独立重算误差 | 逐点核对，缺样本或单位不符时拒绝 |

两条计算路线共同依赖理想电路模型。模型假设需要另行验证。[验收记录](verification/F-001/acceptance.md) 给出当前证据版本。
