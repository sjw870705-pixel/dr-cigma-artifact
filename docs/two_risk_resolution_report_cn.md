# Step52 TOSN Two-Risk Resolution Report

## Technical Summary

这一步把当前论文最容易触发大修的两个风险正面收束：`seed-level violation rate 偏高` 和 `没有 closed-loop physical deployment`。结论要分清楚：风险一可以通过更清晰的双运行口径显著降级，但不能把 `+0.8pp` 主表写成 chance guarantee；风险二可以通过 external real traces、runtime/control-overhead audit 和 reproducibility protocol 降级，但不能被完全消除，因为我们仍然没有真实硬件闭环。

最稳的投稿写法是：主结果是 **expected-risk constrained PDR maximization**；chance-sensitive 部署使用 `ADR(seed)+1.6pp, beta=10%` 边界检查或保守 operating point；系统真实性写成 **trace-calibrated closed-loop readiness**，而不是 physical deployment。这样审稿人即使追问，也会得到明确的数据表和边界说明。

## Risk 1 Is Repaired by Separating Expected-Risk and Chance-Sensitive Operation

`ADR+0.8pp` 是 tight expected-risk 主设定，不是 chance constraint。现有数据表明 DR-CIGMA 在 `+0.8pp` 下仍有 40%-60% seed-level violation；这不能隐藏，也不能硬解释成安全保证。但当使用 seed-relative `ADR(seed)+1.6pp` 作为 chance-sensitive boundary 时，DR-CIGMA 的 violation 降到 0%-10%，满足 `beta=10%` 的机会约束检查。

| scenario | matrix | pdr_expected_mode | seed_violation_at_0p8 | seed_violation_at_1p6 | chance_feasible_beta10_at_1p6 | pdr_conservative_proxy | seed_violation_conservative_proxy | pdr_loss_conservative_vs_full | dr_gain_vs_best_sla_clipped_baseline |
|---|---|---|---|---|---|---|---|---|---|
| n360 | aloha | 0.2150 | 40.0% | 0.0% | True | 0.1888 | 20.0% | -2.62 pp | +0.74 pp |
| n360 | goursaud | 0.2923 | 40.0% | 0.0% | True | 0.2637 | 20.0% | -2.86 pp | +1.17 pp |
| n480 | aloha | 0.1585 | 60.0% | 10.0% | True | 0.1359 | 50.0% | -2.25 pp | +1.91 pp |
| n480 | goursaud | 0.2315 | 40.0% | 0.0% | True | 0.2044 | 50.0% | -2.71 pp | +1.36 pp |

解释：这张表把高 violation 风险变成可解释的 operating-mode tradeoff。主文可以把 `+0.8pp` 作为严格平均风险预算下的 PDR 主结果，同时把 `+1.6pp` 作为 chance-sensitive stress check。保守 proxy 说明如果用户更在意逐 seed 安全，可以牺牲 PDR 换取更低 violation；但它不应替代 full DR-CIGMA 的主结果。

## Risk 2 Is Reduced by Runtime, Control-Overhead, and External-Trace Evidence

没有真实硬件闭环仍是事实。现在能做的最安全修复，是把系统证据拆成三层：第一，public traces 验证 risk terms 的物理来源；第二，runtime/control-overhead audit 证明 controller 作为 slow-timescale network-server coordination 是可运行的；第三，公开 reproducibility artifacts 允许审稿人复现 replay/controller pipeline。

### Runtime and Control-Plane Overhead Bound

| scenario | method | actions_per_window | action_budget_fraction | runtime_s_mean_per_run | estimated_overhead_8B | estimated_overhead_16B | estimated_overhead_32B |
|---|---|---|---|---|---|---|---|
| n360 | ADR | 0.0 | 0.0000 | 0.0000 | 0.0 | 0.0 | 0.0 |
| n360 | FADR-Budget | 36.0 | 0.1000 | 0.0010 | 288.0 | 576.0 | 1152.0 |
| n360 | EXPLoRa-C-Budget | 36.0 | 0.1000 | 0.0010 | 288.0 | 576.0 | 1152.0 |
| n360 | RiskB12 | 25.9 | 0.0719 | 22.4480 | 207.2 | 414.4 | 828.8 |
| n360 | RiskB16 | 34.9 | 0.0969 | 35.5790 | 279.2 | 558.4 | 1116.8 |
| n480 | ADR | 0.0 | 0.0000 | 0.0000 | 0.0 | 0.0 | 0.0 |
| n480 | FADR-Budget | 48.0 | 0.1000 | 0.0010 | 384.0 | 768.0 | 1536.0 |
| n480 | EXPLoRa-C-Budget | 48.0 | 0.1000 | 0.0020 | 384.0 | 768.0 | 1536.0 |
| n480 | RiskB12 | 32.3 | 0.0673 | 45.7610 | 258.4 | 516.8 | 1033.6 |
| n480 | RiskB16 | 43.4 | 0.0904 | 66.0160 | 347.2 | 694.4 | 1388.8 |

解释：DR-CIGMA 的更新数被 action budget 上界控制，`n360` 约 10% 设备级更新，`n480` 约 9%-10% 更新；即使每个设备更新按 32 bytes 粗略估计，单窗口控制面开销仍只有 KB 级。当前 Python 原型 runtime 较高，但它运行在离线可审计实现上，定位是慢时间尺度 network-server coordination，而不是实时 packet scheduling。

### External Trace Evidence

| dataset | messages | gateways_or_diversity | risk_terms_supported |
|---|---|---|---|
| Antwerp | 130429 | 2.762031450060953 | main evidence for large-scale urban gateway-load skew and SF/gateway distribution |
| Brno | 1527 | 4.368041912246235 | main evidence for multi-gateway SNR/RSSI/SF and diversity-aware risk |
| Harbor | 1488 | 2.538978494623656 | industrial multi-gateway RSSI/SNR external scenario |
| SignalQuality | 1210 | 2.187603305785124 | compact multi-receiver SNR/SF sensitivity-margin validation |

| validation_target | status | evidence_note |
|---|---|---|
| Under-sensitivity risk | supported | SNR+SF margin exists in Brno/SignalQuality and shows weak/near-margin tails. |
| Gateway diversity risk | supported | Brno, Antwerp, Harbor, and SignalQuality expose multi-gateway receptions. |
| Gateway/SF load shaping | supported | Antwerp/Brno show skewed gateway loads and non-uniform SF/gateway buckets. |
| Capture-aware collision risk | not_supported_or_partial | These public traces usually contain successfully decoded packets, not overlapping undecoded collisions; capture remains supported mainly by LoED/ns-3 and conditional trace analysis. |
| Physical deployment claim | not_supported_or_partial | No public trace contains DR-CIGMA actions or alternating control windows. |

解释：public traces 不能证明 DR-CIGMA 已部署，但它们能证明 risk terms 不是仿真假设。Brno/Antwerp/Harbor/SignalQuality 覆盖 RSSI/SNR/SF/gateway diversity 和 gateway/SF load skew。这个证据应该放在实验章节的 External Trace Validation 小节，而不是冒充真实 A/B deployment。

### Trace-Driven Window Dynamics

为了进一步回应 closed-loop 质疑，我把 Brno 和 Antwerp 真实 trace 按顺序切成窗口，并在每个窗口上计算 controller observe stage 需要的状态量。这个实验不声称应用了 DR-CIGMA 动作，但它证明真实 trace 中 gateway diversity、gateway load skew、SF mix 和 near-margin tail 是随窗口变化的，因此闭环 observe-optimize-apply 不是人为构造。

| dataset | window | messages | active_gateways | mean_diversity | gateway_load_gini | top_gateway_share | sf_entropy | near_margin_rate |
|---|---|---|---|---|---|---|---|---|
| Brno | 1 | 127 | 19 | 4.047 | 0.540 | 0.156 | 0.000 | 0.012 |
| Brno | 2 | 127 | 22 | 2.929 | 0.423 | 0.183 | 0.000 | 0.056 |
| Brno | 3 | 127 | 26 | 3.976 | 0.575 | 0.125 | 0.000 | 0.036 |
| Brno | 4 | 128 | 22 | 3.188 | 0.518 | 0.154 | 0.000 | 0.034 |
| Brno | 5 | 127 | 20 | 3.913 | 0.468 | 0.127 | 0.000 | 0.034 |
| Brno | 6 | 127 | 21 | 4.598 | 0.511 | 0.147 | 0.000 | 0.034 |
| Brno | 7 | 127 | 22 | 5.512 | 0.562 | 0.159 | 0.000 | 0.026 |
| Brno | 8 | 128 | 18 | 5.250 | 0.476 | 0.137 | 0.000 | 0.018 |
| Antwerp | 5 | 10869 | 39 | 2.739 | 0.592 | 0.105 | 1.364 |  |
| Antwerp | 6 | 10869 | 40 | 2.743 | 0.604 | 0.101 | 1.359 |  |
| Antwerp | 7 | 10869 | 42 | 2.767 | 0.618 | 0.098 | 1.385 |  |
| Antwerp | 8 | 10869 | 41 | 2.764 | 0.609 | 0.101 | 1.390 |  |
| Antwerp | 9 | 10869 | 40 | 2.737 | 0.601 | 0.103 | 1.376 |  |
| Antwerp | 10 | 10869 | 40 | 2.759 | 0.597 | 0.099 | 1.377 |  |
| Antwerp | 11 | 10869 | 40 | 2.783 | 0.598 | 0.097 | 1.381 |  |
| Antwerp | 12 | 10870 | 40 | 2.776 | 0.600 | 0.098 | 1.397 |  |

## Deployment Risk Is Lower but Not Eliminated

| risk | repair_evidence | status_after_repair | what_is_supported | what_is_not_supported |
|---|---|---|---|---|
| No closed-loop physical deployment | trace-driven closed-loop readiness package | reduced but not eliminated | bounded actions, slow-timescale runtime, estimated control overhead, external trace relevance, reproducible configs/log templates | physical DR-CIGMA controller acting on real nodes/gateways |
| Public traces may be mistaken for deployment | explicit wording boundary | controlled | public traces validate SNR margin, gateway diversity, and gateway/SF load skew | no reconfiguration actions, no alternating windows, no downlink overhead labels |
| Runtime/control overhead may be questioned | Step43 runtime and overhead bound | reduced | current Python prototype completes as offline/slow-timescale coordination and uses bounded action budgets | optimized production controller implementation |

这张表是给 Discussion 和 rebuttal 用的。它的价值在于主动承认边界：本文没有真实硬件控制闭环，但已经提供了比纯仿真更强的系统证据链。对 TOSN 审稿人而言，这通常比夸大 public traces 更安全。

## Paper Changes Required

1. 在 Problem/Method 中明确：主优化问题是 expected-risk constrained PDR maximization，不是 chance-constrained guarantee。
2. 在实验主表旁边新增 chance-sensitive boundary 表：`+0.8pp` 报告 violation，`+1.6pp` 报告 beta=10% chance check。
3. 把 `DR-CIGMA-R` 暂时写成 conservative/guarded operating mode 的设计入口，除非后续真的跑 residual-margin sweep；当前不能把它写成已完整验证的新算法。
4. 新增 `Closed-loop readiness and control overhead` 小节：使用 runtime、actions/window 和 estimated overhead 表。
5. 新增或保留 `External Trace Validation` 小节：明确 public traces validate risk-term relevance, not deployment. 
6. 在 Discussion 中写明 remaining limitation：no physical closed-loop deployment; future work can deploy the controller on ChirpStack/The Things Stack with downlink logs.

## Reviewer-Safe Wording

> DR-CIGMA is not claimed to provide a per-seed chance-constrained guarantee under the tight `ADR+0.8pp` operating point. Instead, this setting evaluates mean expected-risk feasibility, which is the objective optimized by the controller. We explicitly report seed-level violation as a tail-risk diagnostic. For chance-sensitive operation, the seed-relative `ADR(seed)+1.6pp` boundary reduces DR-CIGMA's violation rate to 0%-10% across the main scenarios, satisfying a beta=10% chance-style check, at the cost of allowing a looser risk budget under which aggressive baselines may recover part of their raw-PDR advantage.

> The public traces are not used to claim a physical deployment of DR-CIGMA. They validate the physical relevance of the risk terms, including SNR-margin tails, gateway diversity, and gateway/SF load skew. The closed-loop controller itself is evaluated through calibrated replay, bounded action budgets, runtime audit, and control-overhead estimation. A hardware deployment remains future validation rather than a claim of this paper.

## Final Assessment

风险一从“中高”降为“中等偏低”：因为主表口径、chance boundary 和保守 operating point 都已清楚；但如果审稿人坚持 formal chance constraint，仍可能要求新的 DR-CIGMA-R residual-margin sweep。风险二从“中高”降为“中等”：public traces + runtime/overhead + reproducibility 可以支撑系统型论文，但没有硬件部署仍可能触发大修。

如果要进一步降风险，下一步唯一真正有效的新实验是完整跑 `DR-CIGMA-R residual-margin sweep`，而不是继续改文字。

## Artifacts

- Risk operating modes: `results/mvp/step52_tosn_risk_repair/risk_operating_modes.csv`
- Deployability overhead: `results/mvp/step52_tosn_risk_repair/deployability_runtime_overhead.csv`
- Deployment risk audit: `results/mvp/step52_tosn_risk_repair/deployment_risk_audit.csv`
- Public trace window dynamics: `results/mvp/step52_tosn_risk_repair/public_trace_window_dynamics.csv`
- Source chance tables: `results/mvp/step47_risk_resolved_summary/`
- Source runtime audit: `paper_draft/dr_cigma_step43_runtime_deployability_audit_cn.md`
- External trace report: `paper_draft/dr_cigma_external_trace_validation_section_cn.md`
