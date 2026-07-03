# DR-CIGMA Step53-54 补强实验报告

## 1. 本轮补实验目标

本轮实验针对当前论文的两个中高风险点：

1. **seed-level violation rate 仍不低**：主文目前采用 expected-risk constrained PDR maximization，但 DR-CIGMA 在逐 seed 视角下仍有较高 violation rate。审稿人可能追问实际系统是否足够安全。
2. **缺少 closed-loop physical deployment**：已有 public trace 和 ns-3 replay 能证明风险项相关，但没有真实 network server 上的 observe-optimize-apply-evaluate 闭环。

因此本轮不再改算法，而是补两类证据：

- **Step53 residual-margin sweep audit**：在现有 ns-3 replay 结果上施加额外残余安全裕度 `rho`，检查现有 operating points 是否已经具备 seed-level 安全余量。
- **Step54 sequential closed-loop replay/emulation**：把事件流切成 10 个控制窗口，逐窗口计算 DR-CIGMA 所需的可观测风险量，并报告动作数、运行时和下行配置开销。

输出位置：

- `results/mvp/step53_residual_margin_sweep_audit/`
- `results/mvp/step54_sequential_closed_loop_emulation/`
- `paper_draft/dr_cigma_step53_residual_margin_sweep_audit_cn.md`
- `paper_draft/dr_cigma_step54_sequential_closed_loop_emulation_cn.md`

## 2. Step53：Residual-Margin Sweep Audit

### 2.1 实验设计

Step53 使用 `results/mvp/step48_supplementary/risk_proxy_joined_rows.csv` 中的逐 seed ns-3 replay 结果。

主 SLA 为：

```text
tau_I = mean_I(ADR) + 0.008
tau_U = mean_U(ADR) + 0.008
```

然后施加残余安全裕度：

```text
tau_I(rho) = mean_I(ADR) + 0.008 - rho
tau_U(rho) = mean_U(ADR) + 0.008 - rho
```

rho 取值：

```text
0, 0.002, 0.004, 0.006, 0.008
```

需要强调：这一步是 **audit over evaluated configurations**，不是重新求解后的 DR-CIGMA-R 控制器。因此它回答的是：

> 当前已经验证过的配置是否天然具有 residual safety margin？

而不是：

> 加入 residual-margin guard 后的新算法最终性能如何？

### 2.2 rho=0 主结果

| Scenario | Matrix | Method | PDR | Seed violation | Mean min slack |
|---|---|---|---:|---:|---:|
| n360 | ALOHA | DR-CIGMA | 0.2150 | 60% | -0.0012 |
| n360 | ALOHA | AirTime-Bal | 0.2335 | 80% | -0.0100 |
| n360 | ALOHA | FADR-B | 0.2232 | 80% | -0.0060 |
| n360 | ALOHA | EXPLoRa-C-B | 0.2271 | 100% | -0.0092 |
| n360 | Goursaud | DR-CIGMA | 0.2923 | 60% | -0.0012 |
| n360 | Goursaud | AirTime-Bal | 0.3112 | 90% | -0.0107 |
| n360 | Goursaud | FADR-B | 0.3031 | 90% | -0.0053 |
| n360 | Goursaud | EXPLoRa-C-B | 0.3082 | 100% | -0.0086 |
| n480 | ALOHA | DR-CIGMA | 0.1585 | 60% | -0.0038 |
| n480 | ALOHA | AirTime-Bal | 0.1699 | 100% | -0.0096 |
| n480 | ALOHA | FADR-B | 0.1617 | 70% | -0.0072 |
| n480 | ALOHA | EXPLoRa-C-B | 0.1669 | 90% | -0.0101 |
| n480 | Goursaud | DR-CIGMA | 0.2315 | 50% | -0.0021 |
| n480 | Goursaud | AirTime-Bal | 0.2462 | 100% | -0.0087 |
| n480 | Goursaud | FADR-B | 0.2358 | 60% | -0.0061 |
| n480 | Goursaud | EXPLoRa-C-B | 0.2431 | 80% | -0.0087 |

### 2.3 关键发现

1. **强 PDR baseline 的 violation 更严重**  
   AirTime-Bal/FADR/EXPLoRa-C 的平均 seed violation rate 约为 86.7%。这支持论文的核心重构：高 PDR 方法并不一定在风险约束下可用。

2. **DR-CIGMA 比强基线更安全，但还不是 chance-constrained guarantee**  
   Full DR-CIGMA 在四个主场景下 violation 约为 50%–60%。它适合写成 expected-risk feasible，不适合写成 seed-level chance feasible。

3. **保守点 DR-CIGMA-Base 只能部分解决问题**  
   n360 下 DR-CIGMA-Base 可以把 violation 降到 20%，但 n480 下仍为 50%；同时 PDR 明显下降。

4. **rho>0 会快速暴露安全余量不足**  
   当 rho 增加到 0.004 或 0.008，现有 DR-CIGMA-family operating points 基本无法维持 ≤20% seed violation。

### 2.4 对论文的直接影响

Step53 不能让我们宣称“DR-CIGMA 已经具备 chance-constrained safety”。它真正补强的是：

- 可以诚实地区分 **expected-risk feasibility** 与 **seed-level chance feasibility**；
- 可以证明强基线的高 PDR 主要来自更高风险；
- 可以把 seed-level violation 作为 limitation 或 discussion，而不是隐藏问题。

如果后续必须进一步降低审稿风险，需要真正实现一个 residual-margin-aware controller，也就是在 action acceptance 阶段保留 rho slack，而不是只做事后审计。

## 3. Step54：Sequential Closed-Loop Replay/Emulation

### 3.1 实验设计

Step54 复用已导出的事件 trace 和 manifest，把每个 trace 切成 10 个控制窗口。每个窗口计算：

- gateway-SF airtime pressure；
- RSSI margin / low-margin rate；
- gateway diversity / single-gateway rate；
- same-SF overlap pressure；
- controller action count；
- solver runtime；
- downlink reconfiguration overhead。

纳入数据：

- 120 个 method-seed 配置；
- 1200 个控制窗口；
- n360/n480；
- ADR、DR-CIGMA、AirTime-Bal-SLA08、FADR-SLA08、EXPLoRa-C-SLA08。

这一步必须写成：

> sequential closed-loop replay/emulation 或 closed-loop readiness audit

不能写成：

> physical deployment 或 real network-server closed-loop experiment

### 3.2 方法级窗口风险摘要

| Scenario | Method | Seeds | P95 bucket load | Low margin <3dB | Single-gateway rate | P95 same-SF overlap | Actions | Runtime(s) | Downlink bytes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| n360 | ADR | 10 | 0.4759 | 0.2% | 40.2% | 3.50 | 0.0 | 0.0 | 0 |
| n360 | DR-CIGMA | 10 | 0.3333 | 1.9% | 41.8% | 2.10 | 34.9 | 355.8 | 1117 |
| n360 | AirTime-Bal-SLA08 | 10 | 0.2967 | 5.0% | 45.5% | 2.70 | 36.0 | 0.0 | 1152 |
| n360 | FADR-SLA08 | 10 | 0.2923 | 2.4% | 43.9% | 2.80 | 36.0 | 0.0 | 1152 |
| n360 | EXPLoRa-C-SLA08 | 10 | 0.2717 | 3.5% | 44.3% | 2.80 | 36.0 | 0.0 | 1152 |
| n480 | ADR | 10 | 0.5964 | 0.2% | 40.2% | 4.20 | 0.0 | 0.0 | 0 |
| n480 | DR-CIGMA | 10 | 0.3895 | 2.0% | 41.5% | 3.00 | 43.4 | 660.2 | 1389 |
| n480 | AirTime-Bal-SLA08 | 10 | 0.3755 | 5.9% | 45.7% | 3.10 | 48.0 | 0.0 | 1536 |
| n480 | FADR-SLA08 | 10 | 0.3757 | 2.5% | 44.0% | 3.10 | 48.0 | 0.0 | 1536 |
| n480 | EXPLoRa-C-SLA08 | 10 | 0.3298 | 4.1% | 44.5% | 3.10 | 48.0 | 0.0 | 1536 |

### 3.3 DR-CIGMA 相对 ADR 的窗口级变化

| Scenario | Seeds | Δmean bucket | ΔP95 bucket | Δlow-margin<3dB | Δsingle-gateway | ΔP95 overlap | ΔLoRaSim nominal PDR | Runtime/epoch |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| n360 | 10 | -0.1146 | -0.1426 | +1.73 pp | +1.60 pp | -1.40 | +2.25 pp | 0.988 |
| n480 | 10 | -0.1927 | -0.2069 | +1.75 pp | +1.29 pp | -1.20 | +2.92 pp | 1.832 |

### 3.4 关键发现

1. **风险项是窗口级可观测的**  
   gateway-SF airtime pressure、RSSI margin、gateway diversity 和 same-SF overlap 都可以从 packet metadata 中逐窗口计算。这对 TOSN 审稿很重要，因为它证明方法不是依赖不可部署的离线全知信息。

2. **DR-CIGMA 显著降低 bottleneck bucket 和 same-SF overlap**  
   相对 ADR，DR-CIGMA 在 n360/n480 下分别降低 P95 bucket load 0.1426/0.2069，并降低 P95 same-SF overlap 1.40/1.20。这支持“空口协调”的机制叙事。

3. **DR-CIGMA 的风险代价可观测但必须公开**  
   DR-CIGMA 增加 low-margin<3dB 比例约 1.7 pp，single-gateway rate 增加约 1.3–1.6 pp。这与 Step53 的 seed-level violation 风险一致，不能隐藏。

4. **下行配置开销较低**  
   DR-CIGMA 的平均动作数为 n360: 34.9、n480: 43.4；按每动作 32 bytes 估算，下行配置开销约为 1117/1389 bytes。这个量级可以用于 deployability discussion。

5. **Python 原型 runtime 是当前系统真实性短板**  
   n360 平均 runtime 约 356s，n480 约 660s。若以短控制周期运行，n480 runtime/epoch 已超过 1。论文必须说明当前实现是未优化 Python 原型，适合低频 ADR-like 管理周期；若要写成在线系统，还需要 C++/增量化工程优化。

## 4. 两个最大风险是否解决？

### 风险一：seed-level violation rate 不低

**结论：没有完全解决，但已经被更严谨地界定。**

现在可以写：

- 本文主问题是 expected-risk constrained PDR maximization；
- DR-CIGMA 在 mean expected-risk SLA 下可行；
- seed-level chance violation 是额外报告指标；
- 强基线虽然 PDR 更高，但 violation 更严重；
- DR-CIGMA 在风险-收益曲线上更接近可部署 operating point。

不能写：

- DR-CIGMA 提供 seed-level chance-constrained guarantee；
- DR-CIGMA 在所有 seed 上都满足安全约束；
- DR-CIGMA 无代价提升 PDR。

若要进一步补强，需要新增真正的 DR-CIGMA-R：

```text
accept action set A only if
R_I(A) <= B_I - rho
and
R_U(A) <= B_U - rho
```

并重新跑 ns-3。否则 rho 只能作为事后审计，不能作为算法贡献。

### 风险二：没有 closed-loop physical deployment

**结论：系统真实性有所增强，但仍不能等同于真实部署。**

Step54 可以支撑：

- risk terms are observable from packet metadata；
- controller output size is compatible with low-rate LoRaWAN management；
- trace-driven sequential windows reproduce the risk-pressure mechanism；
- implementation runtime and overhead are explicitly reported。

Step54 不能支撑：

- controller has been deployed on a real LoRaWAN network server；
- downlink commands were actually delivered to hardware nodes；
- hardware timing, duty-cycle contention, and actuation latency have been fully validated。

论文中最稳妥的写法是：

> We complement packet-level ns-3 replay with a trace-driven sequential closed-loop emulation that audits whether the controller inputs, action scale, and risk dynamics are observable at control-window granularity. This is not a physical deployment, and we report runtime and actuation overhead as deployability boundaries.

## 5. 对强 Q1/TOSN 叙事的建议

当前最稳主线应为：

> DR-CIGMA is not a raw-PDR maximizer. It is a risk-constrained LoRaWAN resource coordination framework that maximizes PDR within an expected-risk feasible set and exposes the cost of aggressive airtime compression.

实验叙事建议：

1. 主表：expected-risk constrained PDR，比较 ADR、AirTime-Bal、FADR、EXPLoRa-C、SLA-clipped baselines、DR-CIGMA。
2. 风险表：seed-level violation rate，明确 expected-risk 与 chance-style violation 的区别。
3. Pareto/SLA 曲线：展示强 baseline 高 PDR 但高 violation，DR-CIGMA 是更稳 operating point。
4. Step53 附表：rho residual-margin audit，作为 safety boundary。
5. Step54 小节：closed-loop readiness audit，作为 system deployability evidence。
6. Discussion：承认没有 physical deployment，承认 Python runtime 边界，给出 network-server 集成路径。

## 6. 下一步是否还要继续补实验？

如果目标是“尽快形成可投 TOSN 初稿”，现在可以停止补实验，开始重写实验章节和 Discussion，把边界写清楚。

如果目标是“进一步降低大修风险”，下一步最值得做的是二选一：

1. **实现真正 DR-CIGMA-R residual-margin controller**  
   这是解决 seed-level violation 的唯一实质路线。但需要重新生成配置并跑 ns-3，成本较高。

2. **做 runtime optimization / incremental implementation audit**  
   这是解决系统真实性的路线。即使不改算法，也要把 n480 runtime 从 660s 降下来，否则在线控制叙事会被审稿人抓住。

不建议继续做：

- 继续调 PDR；
- 继续加 surrogate；
- 继续扩大非关键 seed；
- 把 Step54 包装成真实部署。

