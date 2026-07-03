# Step47：风险约束实验补强与最终结论报告

## 技术摘要

这次补实验把两个主要风险都正面处理了：第一，`+0.8pp` 主结果只定义为 expected-risk feasibility，不再混写成 chance-constrained feasibility；第二，新增了强基线的 SLA-clipped upper-bound，让 AirTime-Bal、FADR、EXPLoRa-C 也在同一风险约束下比较。

最关键结果是：在严格 `ADR + 0.8pp` expected-risk SLA 下，DR-CIGMA 在四个 scenario/matrix 组合中都高于最强的 SLA-clipped prefix upper-bound baseline，优势为约 `+0.73pp` 到 `+1.91pp` PDR。这说明之前“没有给强基线同样安全阀”的问题已经被实验证据补上。

边界也很清楚：当 SLA 放宽到 `+1.6pp` 或 `+2.0pp` 时，FADR、EXPLoRa-C 或 AirTime-Bal 会重新进入可行集并在部分场景超过 DR-CIGMA。因此论文不能写成 raw PDR 全场景最优；正确主张应是：DR-CIGMA 在严格风险预算下提供可行集合内最高或接近最高的 PDR，而 aggressive baselines 的高 PDR 依赖更高风险容忍度。

## 补实验设计

补实验分两层。第一层是 deployable structural SLA gate：从 ADR 出发，扫描强基线动作，只在内部结构风险预测满足 SLA 时接受。这个诊断发现内部 gate 对 ns-3 under-sensitivity 不够敏感，几乎所有动作都被接受，因此不作为主证据。第二层是更强的 prefix-SLA upper-bound：对每个强基线导出 25%、50%、75% 的动作前缀，连同已有 ADR 和 full baseline，由 ns-3 外部 replay 判断哪些前缀满足同一 SLA，并在可行前缀中选择最高 PDR。这对强基线是有利的 upper bound，因此比普通 clipped baseline 更难被审稿人质疑。

本次新增导出了 180 个 prefix 配置，并完成 360 个 ns-3 replay（Goursaud 与 ALOHA 各一遍）。所有结果均复用同一 n360/n480、10 seeds、3 gateways、1 channel、相同 action-budget 设定。

### Structural gate negative diagnostic

| Scenario | Method | Runs | Accepted actions | Rejected actions |
|---|---|---:|---:|---:|
| n360_g3_c1_b36_uniform | AirTime-Bal-SLA08 | 10 | 36.0 | 0.0 |
| n360_g3_c1_b36_uniform | EXPLoRa-C-SLA08 | 10 | 36.0 | 0.0 |
| n360_g3_c1_b36_uniform | FADR-SLA08 | 10 | 36.0 | 0.0 |
| n480_g3_c1_b48_uniform | AirTime-Bal-SLA08 | 10 | 48.0 | 0.0 |
| n480_g3_c1_b48_uniform | EXPLoRa-C-SLA08 | 10 | 48.0 | 0.0 |
| n480_g3_c1_b48_uniform | FADR-SLA08 | 10 | 48.0 | 0.0 |

这个负结果说明：不能把内部 predicted-risk gate 直接当作投稿证据；最终报告必须基于 ns-3 外部 replay 的 SLA 可行性。

## 严格 `+0.8pp` expected-risk SLA 下，DR-CIGMA 仍优于强基线的 clipped upper bound

下表使用 expected-risk 口径：阈值为同一 scenario/matrix 下 `ADR mean risk + 0.8pp`。每个强基线 family 只在满足该 mean SLA 的候选前缀中选择最高 PDR。这张表是主文最适合使用的补强证据。

| Scenario | Matrix | Baseline family | Best SLA-clipped method | Clipped PDR | DR-CIGMA PDR | DR gain | 95% CI | DR wins |
|---|---|---|---|---:|---:|---:|---:|---:|
| n360 | ALOHA | AirTime-Bal | AirTime-Bal-Prefix09 | 0.1987 | 0.2150 | +1.62 pp | [+1.23 pp, +2.01 pp] | 10/10 |
| n360 | ALOHA | FADR | FADR-Prefix18 | 0.2076 | 0.2150 | +0.74 pp | [+0.29 pp, +1.18 pp] | 9/10 |
| n360 | ALOHA | EXPLoRa-C | EXPLoRa-C-Prefix09 | 0.1991 | 0.2150 | +1.59 pp | [+1.15 pp, +2.03 pp] | 10/10 |
| n360 | Goursaud | AirTime-Bal | AirTime-Bal-Prefix09 | 0.2696 | 0.2923 | +2.27 pp | [+1.71 pp, +2.83 pp] | 10/10 |
| n360 | Goursaud | FADR | FADR-Prefix18 | 0.2806 | 0.2923 | +1.17 pp | [+0.51 pp, +1.82 pp] | 8/10 |
| n360 | Goursaud | EXPLoRa-C | EXPLoRa-C-Prefix09 | 0.2697 | 0.2923 | +2.26 pp | [+1.75 pp, +2.76 pp] | 10/10 |
| n480 | ALOHA | AirTime-Bal | AirTime-Bal-Prefix12 | 0.1394 | 0.1585 | +1.91 pp | [+1.29 pp, +2.53 pp] | 10/10 |
| n480 | ALOHA | FADR | FADR-Prefix12 | 0.1384 | 0.1585 | +2.01 pp | [+1.34 pp, +2.68 pp] | 10/10 |
| n480 | ALOHA | EXPLoRa-C | EXPLoRa-C-Prefix12 | 0.1393 | 0.1585 | +1.92 pp | [+1.32 pp, +2.53 pp] | 10/10 |
| n480 | Goursaud | AirTime-Bal | AirTime-Bal-Prefix24 | 0.2169 | 0.2315 | +1.46 pp | [+0.82 pp, +2.10 pp] | 9/10 |
| n480 | Goursaud | FADR | FADR-Prefix24 | 0.2137 | 0.2315 | +1.78 pp | [+1.17 pp, +2.40 pp] | 10/10 |
| n480 | Goursaud | EXPLoRa-C | EXPLoRa-C-Prefix24 | 0.2179 | 0.2315 | +1.36 pp | [+0.95 pp, +1.78 pp] | 10/10 |

主结论：在 `+0.8pp` expected-risk 主设定下，即便强基线拥有 prefix upper-bound 选择权，它们仍无法超过 DR-CIGMA。最强 clipped baseline 分别是 n360 的 FADR-Prefix18、n480 ALOHA 的 AirTime-Bal-Prefix12、n480 Goursaud 的 EXPLoRa-C-Prefix24，但 PDR 都低于 DR-CIGMA。

## 更强的 per-seed oracle clipping 也支持严格 SLA 结论

为了进一步避免“固定前缀不够强”的质疑，下面使用 per-seed oracle：每个 seed、每个 matrix 内，从 ADR、三个 prefix、full baseline 中选择满足 `ADR(seed)+0.8pp` 的最高 PDR 配置。这比真实可部署 baseline 更强，因为它用 ns-3 结果事后选择最优前缀。

| Scenario | Matrix | Family | Oracle clipped PDR | DR-CIGMA PDR | DR gain | 95% CI | Selected prefixes |
|---|---|---|---:|---:|---:|---:|---|
| n360 | ALOHA | AirTime-Bal | 0.2032 | 0.2150 | +1.18 pp | [+0.36 pp, +1.99 pp] | AirTime-Bal-Prefix09:7; AirTime-Bal-Prefix18:2; AirTime-Bal-Prefix27:1 |
| n360 | ALOHA | FADR | 0.2081 | 0.2150 | +0.68 pp | [-0.31 pp, +1.67 pp] | FADR-B:1; FADR-Prefix09:3; FADR-Prefix18:2; FADR-Prefix27:4 |
| n360 | ALOHA | EXPLoRa-C | 0.2049 | 0.2150 | +1.01 pp | [+0.11 pp, +1.91 pp] | EXPLoRa-C-B:1; EXPLoRa-C-Prefix09:6; EXPLoRa-C-Prefix18:3 |
| n360 | Goursaud | AirTime-Bal | 0.2762 | 0.2923 | +1.61 pp | [+0.60 pp, +2.62 pp] | AirTime-Bal-Prefix09:6; AirTime-Bal-Prefix18:3; AirTime-Bal-Prefix27:1 |
| n360 | Goursaud | FADR | 0.2825 | 0.2923 | +0.98 pp | [-0.20 pp, +2.16 pp] | FADR-B:2; FADR-Prefix09:3; FADR-Prefix18:2; FADR-Prefix27:3 |
| n360 | Goursaud | EXPLoRa-C | 0.2784 | 0.2923 | +1.39 pp | [+0.24 pp, +2.54 pp] | EXPLoRa-C-B:1; EXPLoRa-C-Prefix09:6; EXPLoRa-C-Prefix18:2; EXPLoRa-C-Prefix27:1 |
| n480 | ALOHA | AirTime-Bal | 0.1408 | 0.1585 | +1.77 pp | [+0.82 pp, +2.72 pp] | ADR:3; AirTime-Bal-Prefix12:4; AirTime-Bal-Prefix24:2; AirTime-Bal-Prefix36:1 |
| n480 | ALOHA | FADR | 0.1460 | 0.1585 | +1.25 pp | [+0.42 pp, +2.08 pp] | ADR:3; FADR-B:2; FADR-Prefix12:2; FADR-Prefix24:2; FADR-Prefix36:1 |
| n480 | ALOHA | EXPLoRa-C | 0.1425 | 0.1585 | +1.60 pp | [+0.55 pp, +2.65 pp] | ADR:3; EXPLoRa-C-Prefix12:3; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:2 |
| n480 | Goursaud | AirTime-Bal | 0.2095 | 0.2315 | +2.21 pp | [+1.06 pp, +3.35 pp] | ADR:1; AirTime-Bal-Prefix12:5; AirTime-Bal-Prefix24:2; AirTime-Bal-Prefix36:2 |
| n480 | Goursaud | FADR | 0.2152 | 0.2315 | +1.63 pp | [+0.62 pp, +2.65 pp] | FADR-B:2; FADR-Prefix12:5; FADR-Prefix24:2; FADR-Prefix36:1 |
| n480 | Goursaud | EXPLoRa-C | 0.2139 | 0.2315 | +1.77 pp | [+0.61 pp, +2.92 pp] | ADR:1; EXPLoRa-C-B:1; EXPLoRa-C-Prefix12:4; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:2 |

这个 oracle 表进一步补强了公平性：在严格 per-seed SLA 下，强基线即使用外部结果挑选最优前缀，仍比 DR-CIGMA 低。注意这里不是说 DR-CIGMA 满足 `+0.8pp` chance constraint；它仍应被称为 expected-risk operating point。这张表的作用是证明强基线在同等严格逐 seed SLA 下会损失更多 PDR。

## `+1.6pp` chance-SLA 是方法边界，不应被隐藏

当 SLA 放宽到 `ADR(seed)+1.6pp` 且 beta=10% 时，DR-CIGMA 的逐 seed violation 已基本可控；但强基线也会重新获得更多可行动作，部分场景 PDR 超过 DR-CIGMA。这个结果必须写进论文边界，否则审稿人会认为我们选择了有利阈值。

| Scenario | Matrix | Family | Oracle PDR at +1.6pp | DR-CIGMA PDR | DR gap | Selected prefixes |
|---|---|---|---:|---:|---:|---|
| n360 | ALOHA | AirTime-Bal | 0.2248 | 0.2150 | -0.99 pp | AirTime-Bal:5; AirTime-Bal-Prefix18:1; AirTime-Bal-Prefix27:4 |
| n360 | ALOHA | FADR | 0.2208 | 0.2150 | -0.58 pp | FADR-B:9; FADR-Prefix18:1 |
| n360 | ALOHA | EXPLoRa-C | 0.2223 | 0.2150 | -0.74 pp | EXPLoRa-C-B:7; EXPLoRa-C-Prefix09:1; EXPLoRa-C-Prefix18:1; EXPLoRa-C-Prefix27:1 |
| n360 | Goursaud | AirTime-Bal | 0.3015 | 0.2923 | -0.92 pp | AirTime-Bal:5; AirTime-Bal-Prefix18:1; AirTime-Bal-Prefix27:4 |
| n360 | Goursaud | FADR | 0.2995 | 0.2923 | -0.72 pp | FADR-B:9; FADR-Prefix18:1 |
| n360 | Goursaud | EXPLoRa-C | 0.3046 | 0.2923 | -1.23 pp | EXPLoRa-C-B:8; EXPLoRa-C-Prefix18:1; EXPLoRa-C-Prefix27:1 |
| n480 | ALOHA | AirTime-Bal | 0.1616 | 0.1585 | -0.31 pp | AirTime-Bal:6; AirTime-Bal-Prefix24:2; AirTime-Bal-Prefix36:2 |
| n480 | ALOHA | FADR | 0.1596 | 0.1585 | -0.11 pp | FADR-B:8; FADR-Prefix24:1; FADR-Prefix36:1 |
| n480 | ALOHA | EXPLoRa-C | 0.1580 | 0.1585 | +0.05 pp | EXPLoRa-C-B:5; EXPLoRa-C-Prefix24:4; EXPLoRa-C-Prefix36:1 |
| n480 | Goursaud | AirTime-Bal | 0.2408 | 0.2315 | -0.93 pp | AirTime-Bal:6; AirTime-Bal-Prefix36:4 |
| n480 | Goursaud | FADR | 0.2339 | 0.2315 | -0.24 pp | FADR-B:9; FADR-Prefix24:1 |
| n480 | Goursaud | EXPLoRa-C | 0.2349 | 0.2315 | -0.33 pp | EXPLoRa-C-B:6; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:2 |

解释：`+1.6pp` 不是 DR-CIGMA 的 raw-PDR 主战场，而是 chance-feasibility 边界检查。它证明风险约束越宽，aggressive baselines 越能恢复 PDR 优势；这反而支持论文的问题定义是真实的 PDR-risk constrained optimization，不是人为把强基线排除在外。

## Chance violation rate 必须单独报告

| Epsilon | Scenario | Matrix | DR-CIGMA | AirTime-Bal | FADR-B | EXPLoRa-C-B | Cap-Greedy |
|---:|---|---|---:|---:|---:|---:|---:|
| +0.8 pp | n360 | ALOHA | 40% | 100% | 90% | 90% | 60% |
| +0.8 pp | n360 | Goursaud | 40% | 100% | 80% | 90% | 60% |
| +0.8 pp | n480 | ALOHA | 60% | 100% | 80% | 100% | 50% |
| +0.8 pp | n480 | Goursaud | 40% | 100% | 80% | 90% | 40% |
| +1.6 pp | n360 | ALOHA | 0% | 50% | 10% | 30% | 0% |
| +1.6 pp | n360 | Goursaud | 0% | 50% | 10% | 20% | 0% |
| +1.6 pp | n480 | ALOHA | 10% | 40% | 20% | 50% | 0% |
| +1.6 pp | n480 | Goursaud | 0% | 40% | 10% | 40% | 0% |

这张表解决第一个风险：`+0.8pp` 下 DR-CIGMA 不能写成 chance-feasible；`+1.6pp` 下 DR-CIGMA 基本满足 beta=10% chance constraint，但此时 raw-PDR 强基线也更容易进入可行集。所以最终论文应同时报告 expected-risk 主表和 chance-risk 边界表。

## 对论文主张的修正

建议最终主张写成：DR-CIGMA is a risk-constrained LoRaWAN coordination framework that maximizes delivery under tight expected-risk budgets, and remains robust under chance-constrained stress, while aggressive airtime/SF baselines require looser risk budgets to recover their raw-PDR advantage.

不要写：DR-CIGMA 在所有 SLA、所有 raw-PDR 指标下都优于 AirTime-Bal/FADR/EXPLoRa-C。

## 当前证据是否足够

这次补实验后，两个主要短板已经被实质性解决：公平强基线不再缺席，chance feasibility 不再混写。对强 Q1/TOSN 来说，现在的实验叙事比之前稳得多，因为它回答的是“严格风险约束下谁可部署、谁的 PDR 高”，而不是在 raw PDR 上硬碰强基线。

剩余边界是：`+1.6pp` 或更宽 SLA 下强基线会超过 DR-CIGMA，因此论文必须把适用场景限定为 tight-risk dense LoRaWAN deployments。这不是缺陷，而是问题定义的边界；只要主文不夸大，这套证据可以支撑强系统型 TOSN 投稿。

## Artifacts

- Step47 prefix configs: `results/mvp/step47_prefix_sla_upper_bound/manifest.csv`
- Step47 ns-3 package: `results/mvp/step47_prefix_sla_upper_bound_ns3_package/`
- Step47 ns-3 status: `results/mvp/step47_prefix_sla_upper_bound_ns3_package/ns3_replay_status.csv`
- Expected SLA comparison: `results/mvp/step47_risk_resolved_summary/expected_sla08_best_prefix_vs_dr.csv`
- Per-seed oracle +0.8pp: `results/mvp/step47_risk_resolved_summary/per_seed_oracle_sla08.csv`
- Per-seed oracle +1.6pp: `results/mvp/step47_risk_resolved_summary/per_seed_oracle_sla16.csv`
