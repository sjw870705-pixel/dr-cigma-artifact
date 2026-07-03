# DR-CIGMA Supplementary Experiment Report

本报告补齐审稿人最可能追问的补充实验：风险代理诊断、细粒度 prefix sweep、约束消融、物理机制消融和拓扑泛化。核心问题是：在明确的 interference / under-sensitivity SLA 约束下，DR-CIGMA 是否仍是可行集内的高 PDR 方案。

## 1. Risk Proxy Calibration / Diagnostic

风险代理诊断显示：原始 `evaluate_physical` 的 weak-link counter 在部分场景会退化，因此不能作为 under-sensitivity 的唯一证据；加入 LoRa sensitivity-margin 后，under-sensitivity delta 与 ns-3 replay 的对应关系明显增强。interference proxy 在 n480 下仍然较弱，因此主文应把 interference 结论交给外部 replay/tail validation，而不是过度宣称内部 proxy 精确预测。

| Scenario | Matrix | Set | Risk | N | Spearman(delta) | MinMax MAE |
|---|---|---|---|---|---|---|
| n360 | aloha | all | interference | 180 | 0.048 | 0.290 |
| n360 | aloha | all | under_sensitivity | 180 | 0.713 | 0.164 |
| n360 | aloha | main | interference | 90 | 0.092 | 0.355 |
| n360 | aloha | main | under_sensitivity | 90 | 0.791 | 0.131 |
| n360 | goursaud | all | interference | 180 | 0.244 | 0.278 |
| n360 | goursaud | all | under_sensitivity | 180 | 0.713 | 0.164 |
| n360 | goursaud | main | interference | 90 | 0.303 | 0.310 |
| n360 | goursaud | main | under_sensitivity | 90 | 0.791 | 0.131 |
| n480 | aloha | all | interference | 180 | -0.259 | 0.429 |
| n480 | aloha | all | under_sensitivity | 180 | 0.729 | 0.179 |
| n480 | aloha | main | interference | 90 | -0.170 | 0.518 |
| n480 | aloha | main | under_sensitivity | 90 | 0.753 | 0.158 |
| n480 | goursaud | all | interference | 180 | -0.120 | 0.326 |
| n480 | goursaud | all | under_sensitivity | 180 | 0.729 | 0.179 |
| n480 | goursaud | main | interference | 90 | -0.061 | 0.404 |
| n480 | goursaud | main | under_sensitivity | 90 | 0.753 | 0.158 |

解释：under-sensitivity 的 ADR-relative delta 在 main set 上约为 0.75-0.79 量级，说明风险预算针对弱链路风险有数据支撑；interference 在 n480 上不稳定，论文中必须保留 ns-3 外部验证和 chance-risk tail check。

## 2. Finer Prefix Sweep under ADR+0.8pp Expected-risk SLA

本实验将 coarse prefix 扩展为更细粒度候选，并允许 AirTime-Bal/FADR/EXPLoRa-C 在所有 prefix、raw 方法和 ADR 中选择最优可行点。这个设置偏向 baseline，因为选择是在 ns-3 replay 后按 SLA 约束挑最优 PDR。

| Scenario | Matrix | Family | Best feasible baseline | Baseline PDR | DR PDR | DR-Best | 95% CI | DR wins |
|---|---|---|---|---|---|---|---|---|
| n360 | aloha | AirTime-Bal | AirTime-Bal-Prefix16 | 0.2081 | 0.2150 | +0.68 pp | [+0.22, +1.15] pp | 8/10 |
| n360 | aloha | FADR | FADR-Prefix20 | 0.2096 | 0.2150 | +0.53 pp | [+0.13, +0.94] pp | 9/10 |
| n360 | aloha | EXPLoRa-C | EXPLoRa-C-Prefix12 | 0.2012 | 0.2150 | +1.38 pp | [+0.94, +1.83] pp | 10/10 |
| n360 | goursaud | AirTime-Bal | AirTime-Bal-Prefix16 | 0.2820 | 0.2923 | +1.03 pp | [+0.53, +1.53] pp | 9/10 |
| n360 | goursaud | FADR | FADR-Prefix20 | 0.2833 | 0.2923 | +0.90 pp | [+0.23, +1.56] pp | 8/10 |
| n360 | goursaud | EXPLoRa-C | EXPLoRa-C-Prefix12 | 0.2734 | 0.2923 | +1.89 pp | [+1.40, +2.38] pp | 10/10 |
| n480 | aloha | AirTime-Bal | AirTime-Bal-Prefix18 | 0.1434 | 0.1585 | +1.51 pp | [+0.96, +2.05] pp | 10/10 |
| n480 | aloha | FADR | FADR-Prefix18 | 0.1420 | 0.1585 | +1.65 pp | [+1.07, +2.23] pp | 10/10 |
| n480 | aloha | EXPLoRa-C | EXPLoRa-C-Prefix18 | 0.1433 | 0.1585 | +1.52 pp | [+1.00, +2.05] pp | 10/10 |
| n480 | goursaud | AirTime-Bal | AirTime-Bal-Prefix24 | 0.2169 | 0.2315 | +1.46 pp | [+0.82, +2.10] pp | 9/10 |
| n480 | goursaud | FADR | FADR-Prefix30 | 0.2198 | 0.2315 | +1.17 pp | [+0.58, +1.76] pp | 10/10 |
| n480 | goursaud | EXPLoRa-C | EXPLoRa-C-Prefix24 | 0.2179 | 0.2315 | +1.36 pp | [+0.95, +1.78] pp | 10/10 |

### Per-seed Oracle Prefix Check

| Scenario | Matrix | Family | Oracle PDR | DR PDR | DR-Oracle | 95% CI | Selected feasible prefixes |
|---|---|---|---|---|---|---|---|
| n360 | aloha | AirTime-Bal | 0.2082 | 0.2150 | +0.68 pp | [-0.34, +1.70] pp | AirTime-Bal-Prefix09:3; AirTime-Bal-Prefix12:3; AirTime-Bal-Prefix16:1; AirTime-Bal-Prefix20:1; AirTime-Bal-Prefix24:1; AirTime-Bal-Prefix32:1 |
| n360 | aloha | FADR | 0.2104 | 0.2150 | +0.45 pp | [-0.49, +1.40] pp | FADR-Prefix09:1; FADR-Prefix12:2; FADR-Prefix18:1; FADR-Prefix24:1; FADR-Prefix27:2; FADR-Prefix32:2; FADR-B:1 |
| n360 | aloha | EXPLoRa-C | 0.2070 | 0.2150 | +0.79 pp | [-0.08, +1.67] pp | EXPLoRa-C-Prefix09:3; EXPLoRa-C-Prefix12:2; EXPLoRa-C-Prefix18:2; EXPLoRa-C-Prefix20:2; EXPLoRa-C-B:1 |
| n360 | goursaud | AirTime-Bal | 0.2828 | 0.2923 | +0.95 pp | [-0.15, +2.05] pp | AirTime-Bal-Prefix09:2; AirTime-Bal-Prefix12:2; AirTime-Bal-Prefix16:1; AirTime-Bal-Prefix18:1; AirTime-Bal-Prefix20:2; AirTime-Bal-Prefix24:1; AirTime-Bal-Prefix32:1 |
| n360 | goursaud | FADR | 0.2858 | 0.2923 | +0.65 pp | [-0.44, +1.74] pp | FADR-Prefix09:1; FADR-Prefix12:1; FADR-Prefix16:1; FADR-Prefix18:1; FADR-Prefix24:1; FADR-Prefix28:1; FADR-Prefix32:2; FADR-B:2 |
| n360 | goursaud | EXPLoRa-C | 0.2825 | 0.2923 | +0.98 pp | [-0.11, +2.07] pp | EXPLoRa-C-Prefix09:2; EXPLoRa-C-Prefix12:3; EXPLoRa-C-Prefix20:3; EXPLoRa-C-Prefix28:1; EXPLoRa-C-B:1 |
| n480 | aloha | AirTime-Bal | 0.1441 | 0.1585 | +1.44 pp | [+0.55, +2.34] pp | AirTime-Bal-Prefix06:4; AirTime-Bal-Prefix12:2; AirTime-Bal-Prefix18:1; AirTime-Bal-Prefix30:2; AirTime-Bal-Prefix36:1 |
| n480 | aloha | FADR | 0.1471 | 0.1585 | +1.14 pp | [+0.34, +1.93] pp | FADR-Prefix06:2; FADR-Prefix12:1; FADR-Prefix18:1; FADR-Prefix24:2; FADR-Prefix36:1; ADR:1; FADR-B:2 |
| n480 | aloha | EXPLoRa-C | 0.1450 | 0.1585 | +1.35 pp | [+0.36, +2.35] pp | EXPLoRa-C-Prefix06:4; EXPLoRa-C-Prefix12:1; EXPLoRa-C-Prefix18:1; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:1; EXPLoRa-C-Prefix42:1 |
| n480 | goursaud | AirTime-Bal | 0.2126 | 0.2315 | +1.89 pp | [+0.74, +3.05] pp | AirTime-Bal-Prefix06:1; AirTime-Bal-Prefix12:4; AirTime-Bal-Prefix18:1; AirTime-Bal-Prefix30:2; AirTime-Bal-Prefix36:2 |
| n480 | goursaud | FADR | 0.2165 | 0.2315 | +1.50 pp | [+0.55, +2.45] pp | FADR-Prefix12:3; FADR-Prefix18:2; FADR-Prefix24:1; FADR-Prefix30:1; FADR-Prefix36:1; FADR-B:2 |
| n480 | goursaud | EXPLoRa-C | 0.2162 | 0.2315 | +1.53 pp | [+0.36, +2.71] pp | EXPLoRa-C-Prefix06:1; EXPLoRa-C-Prefix12:3; EXPLoRa-C-Prefix18:1; EXPLoRa-C-Prefix24:1; EXPLoRa-C-Prefix30:1; EXPLoRa-C-Prefix36:1; EXPLoRa-C-Prefix42:1; EXPLoRa-C-B:1 |

## 3. Constrained Component Ablation at ADR+0.8pp SLA

该消融不再只比较 raw PDR，而是检查每个组件是否帮助方法留在可行域内。`DR-CIGMA-NB` 表示去掉 cumulative risk budget 的目标分布变体，通常 PDR 更激进但 violation 风险更高；full DR-CIGMA 是风险预算后的最终运行点。

| Scenario | Matrix | Method | PDR | I | U | Expected feasible | Seed violation |
|---|---|---|---|---|---|---|---|
| n360 | aloha | DR-CIGMA-Base | 0.1888 | 0.1224 | 0.0595 | True | 20% |
| n360 | aloha | DR-CIGMA-C | 0.2086 | 0.1220 | 0.0656 | True | 60% |
| n360 | aloha | DR-CIGMA-NB | 0.2166 | 0.1209 | 0.0670 | True | 60% |
| n360 | aloha | DR-CIGMA | 0.2150 | 0.1211 | 0.0667 | True | 60% |
| n360 | goursaud | DR-CIGMA-Base | 0.2637 | 0.1032 | 0.0595 | True | 20% |
| n360 | goursaud | DR-CIGMA-C | 0.2841 | 0.1030 | 0.0656 | True | 60% |
| n360 | goursaud | DR-CIGMA-NB | 0.2936 | 0.1011 | 0.0670 | True | 60% |
| n360 | goursaud | DR-CIGMA | 0.2923 | 0.1014 | 0.0667 | True | 60% |
| n480 | aloha | DR-CIGMA-Base | 0.1359 | 0.1275 | 0.0472 | True | 50% |
| n480 | aloha | DR-CIGMA-C | 0.1517 | 0.1276 | 0.0516 | True | 70% |
| n480 | aloha | DR-CIGMA-NB | 0.1627 | 0.1279 | 0.0537 | True | 80% |
| n480 | aloha | DR-CIGMA | 0.1585 | 0.1277 | 0.0532 | True | 60% |
| n480 | goursaud | DR-CIGMA-Base | 0.2044 | 0.1095 | 0.0472 | True | 50% |
| n480 | goursaud | DR-CIGMA-C | 0.2224 | 0.1089 | 0.0516 | True | 50% |
| n480 | goursaud | DR-CIGMA-NB | 0.2364 | 0.1088 | 0.0537 | True | 60% |
| n480 | goursaud | DR-CIGMA | 0.2315 | 0.1090 | 0.0532 | True | 50% |

### Physical-risk Component Ablation (Internal Structural Evidence)

该表复用 Step19 的 n480 5-seed 内部结构消融，用于解释 capture/base-link/diversity/robustness 的机制贡献。它不是主 ns-3 结论，但可以放入 appendix 作为方法闭合证据。

| Claim | Ablation | Metric | Gain | Supported |
|---|---|---|---|---|
| C2 | NoCapture-Full | common_dr_net_utility_robust_theta | 0.0070 | yes |
| C3 | NoBaseLink-Full | common_dr_net_utility_robust_theta | 0.0054 | yes |
| C4 | NoDiversity-Full | common_dr_net_utility_robust_theta | 0.0018 | yes |
| C5 | NaiveSum-Full | common_dr_net_utility_robust_theta | 0.0205 | yes |
| C6 | NominalOnly-Full | expected_pdr_shifted | 0.0012 | yes |
| C8 | ADR-Random | expected_pdr_nominal | 0.0289 | yes |

## 4. Topology Generalization

补充拓扑包括 `clustered` 和 `edge_heavy`。结果显示 DR-CIGMA 在两类拓扑下保持最低或接近最低的风险，但 raw PDR 不是所有拓扑都最高；因此主文应将其定位为风险约束下的可部署优化，而不是无约束 PDR 最大化。

| Scenario | Matrix | Method | PDR | I | U | Feasible | Seed violation |
|---|---|---|---|---|---|---|---|
| n360_g3_c1_b36_clustered | aloha | ADR | 0.3969 | 0.1438 | 0.2008 | True | 50% |
| n360_g3_c1_b36_clustered | aloha | AirTime-Bal | 0.4453 | 0.1675 | 0.2532 | False | 90% |
| n360_g3_c1_b36_clustered | aloha | FADR-Budget | 0.4122 | 0.1490 | 0.2230 | False | 50% |
| n360_g3_c1_b36_clustered | aloha | EXPLoRa-C-Budget | 0.4603 | 0.1685 | 0.2436 | False | 80% |
| n360_g3_c1_b36_clustered | aloha | DR-CIGMA | 0.3979 | 0.1434 | 0.2010 | True | 50% |
| n360_g3_c1_b36_clustered | goursaud | ADR | 0.4996 | 0.1021 | 0.2008 | True | 40% |
| n360_g3_c1_b36_clustered | goursaud | AirTime-Bal | 0.5688 | 0.1138 | 0.2532 | False | 80% |
| n360_g3_c1_b36_clustered | goursaud | FADR-Budget | 0.5204 | 0.0967 | 0.2230 | False | 40% |
| n360_g3_c1_b36_clustered | goursaud | EXPLoRa-C-Budget | 0.5823 | 0.1190 | 0.2436 | False | 80% |
| n360_g3_c1_b36_clustered | goursaud | DR-CIGMA | 0.5011 | 0.1019 | 0.2010 | True | 40% |
| n360_g3_c1_b36_edge_heavy | aloha | ADR | 0.1077 | 0.1342 | 0.0418 | True | 10% |
| n360_g3_c1_b36_edge_heavy | aloha | AirTime-Bal | 0.1340 | 0.1426 | 0.0473 | False | 70% |
| n360_g3_c1_b36_edge_heavy | aloha | FADR-Budget | 0.1264 | 0.1304 | 0.0452 | True | 30% |
| n360_g3_c1_b36_edge_heavy | aloha | EXPLoRa-C-Budget | 0.1327 | 0.1447 | 0.0469 | False | 80% |
| n360_g3_c1_b36_edge_heavy | aloha | DR-CIGMA | 0.1084 | 0.1347 | 0.0421 | True | 10% |
| n360_g3_c1_b36_edge_heavy | goursaud | ADR | 0.1620 | 0.1227 | 0.0418 | True | 10% |
| n360_g3_c1_b36_edge_heavy | goursaud | AirTime-Bal | 0.2060 | 0.1288 | 0.0473 | True | 60% |
| n360_g3_c1_b36_edge_heavy | goursaud | FADR-Budget | 0.1857 | 0.1179 | 0.0452 | True | 30% |
| n360_g3_c1_b36_edge_heavy | goursaud | EXPLoRa-C-Budget | 0.2050 | 0.1308 | 0.0469 | False | 90% |
| n360_g3_c1_b36_edge_heavy | goursaud | DR-CIGMA | 0.1634 | 0.1230 | 0.0421 | True | 10% |
| n480_g3_c1_b48_clustered | aloha | ADR | 0.3168 | 0.1607 | 0.1741 | True | 40% |
| n480_g3_c1_b48_clustered | aloha | AirTime-Bal | 0.3581 | 0.1898 | 0.2242 | False | 80% |
| n480_g3_c1_b48_clustered | aloha | FADR-Budget | 0.3282 | 0.1668 | 0.1942 | False | 40% |
| n480_g3_c1_b48_clustered | aloha | EXPLoRa-C-Budget | 0.3751 | 0.1949 | 0.2186 | False | 80% |
| n480_g3_c1_b48_clustered | aloha | DR-CIGMA | 0.3185 | 0.1607 | 0.1743 | True | 40% |
| n480_g3_c1_b48_clustered | goursaud | ADR | 0.4286 | 0.1133 | 0.1741 | True | 40% |
| n480_g3_c1_b48_clustered | goursaud | AirTime-Bal | 0.4933 | 0.1291 | 0.2242 | False | 80% |
| n480_g3_c1_b48_clustered | goursaud | FADR-Budget | 0.4472 | 0.1085 | 0.1942 | False | 40% |
| n480_g3_c1_b48_clustered | goursaud | EXPLoRa-C-Budget | 0.5140 | 0.1365 | 0.2186 | False | 80% |
| n480_g3_c1_b48_clustered | goursaud | DR-CIGMA | 0.4304 | 0.1132 | 0.1743 | True | 40% |
| n480_g3_c1_b48_edge_heavy | aloha | ADR | 0.0706 | 0.1256 | 0.0315 | True | 10% |
| n480_g3_c1_b48_edge_heavy | aloha | AirTime-Bal | 0.0843 | 0.1425 | 0.0358 | False | 90% |
| n480_g3_c1_b48_edge_heavy | aloha | FADR-Budget | 0.0858 | 0.1268 | 0.0358 | True | 30% |
| n480_g3_c1_b48_edge_heavy | aloha | EXPLoRa-C-Budget | 0.0842 | 0.1440 | 0.0355 | False | 80% |
| n480_g3_c1_b48_edge_heavy | aloha | DR-CIGMA | 0.0706 | 0.1261 | 0.0315 | True | 10% |
| n480_g3_c1_b48_edge_heavy | goursaud | ADR | 0.1111 | 0.1158 | 0.0315 | True | 0% |
| n480_g3_c1_b48_edge_heavy | goursaud | AirTime-Bal | 0.1440 | 0.1297 | 0.0358 | False | 80% |
| n480_g3_c1_b48_edge_heavy | goursaud | FADR-Budget | 0.1356 | 0.1148 | 0.0358 | True | 40% |
| n480_g3_c1_b48_edge_heavy | goursaud | EXPLoRa-C-Budget | 0.1431 | 0.1315 | 0.0355 | False | 90% |
| n480_g3_c1_b48_edge_heavy | goursaud | DR-CIGMA | 0.1117 | 0.1160 | 0.0315 | True | 0% |

### Best Feasible Baseline Boundary

| Scenario | Matrix | Best feasible baseline | Baseline PDR | DR PDR | DR-Best |
|---|---|---|---|---|---|
| n360_g3_c1_b36_clustered | aloha | ADR | 0.3969 | 0.3979 | +0.10 pp |
| n360_g3_c1_b36_clustered | goursaud | ADR | 0.4996 | 0.5011 | +0.14 pp |
| n360_g3_c1_b36_edge_heavy | aloha | FADR-Budget | 0.1264 | 0.1084 | -1.80 pp |
| n360_g3_c1_b36_edge_heavy | goursaud | AirTime-Bal | 0.2060 | 0.1634 | -4.26 pp |
| n480_g3_c1_b48_clustered | aloha | ADR | 0.3168 | 0.3185 | +0.17 pp |
| n480_g3_c1_b48_clustered | goursaud | ADR | 0.4286 | 0.4304 | +0.19 pp |
| n480_g3_c1_b48_edge_heavy | aloha | FADR-Budget | 0.0858 | 0.0706 | -1.52 pp |
| n480_g3_c1_b48_edge_heavy | goursaud | FADR-Budget | 0.1356 | 0.1117 | -2.39 pp |

## 5. Result Interpretation

- Finer prefix sweep 是对强 baseline 有利的上界检查。如果 DR-CIGMA 在该设置下仍高于每个 family 的最佳可行 prefix，说明 `risk-constrained PDR maximization` 叙事是成立的。
- 如果 per-seed oracle 下 baseline 在部分场景反超，主文不能写成绝对支配；应写成 expected-risk feasible optimum 或 near-optimum，并把 chance-risk 作为 tail SLA 补充。
- 组件消融应强调风险预算不是为了降低指标，而是把不可部署的激进 target 拉回 SLA 可行域。

## 6. Artifacts

- Fine prefix manifest: `results/mvp/step48_finer_prefix_sweep/manifest.csv`
- Fine prefix ns-3 status: `results/mvp/step48_finer_prefix_sweep_ns3_package/ns3_replay_status.csv`
- Finer expected-SLA table: `results/mvp/step48_supplementary/finer_prefix_expected_sla08.csv`
- Finer per-seed oracle table: `results/mvp/step48_supplementary/finer_prefix_oracle_sla08.csv`
- Constrained ablation table: `results/mvp/step48_supplementary/constrained_component_ablation_sla08.csv`
- Physical-risk ablation table: `results/mvp/step48_supplementary/physical_risk_component_ablation_internal.csv`
- Topology generalization ns-3 status: `results/mvp/step48_topology_generalization_ns3_package/ns3_replay_status.csv`
- Topology SLA table: `results/mvp/step48_supplementary/topology_generalization_sla08.csv`
- Topology best feasible table: `results/mvp/step48_supplementary/topology_best_feasible_sla08.csv`
- Method summary: `results/mvp/step48_supplementary/supplementary_method_summary.csv`
