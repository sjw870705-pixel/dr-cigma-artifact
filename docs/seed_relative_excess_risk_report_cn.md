# Step56-58：seed-relative excess-risk 诊断与公平 baseline 对比

## 技术摘要

本轮实验把 Risk 1 从一个含混的 absolute seed-level violation 问题，拆成两个可审计问题：第一，absolute cap 是否把部分 seed 的 ADR 本底风险也算成 controller failure；第二，在同一 seed 的 ADR 作为参照时，方法是否控制了自己新增的 interference / under-sensitivity risk。

结论很明确：absolute cap 的确不公平地惩罚部分 seed，因为一些 ADR seed 自身已经超过跨 seed mean cap；seed-relative excess-risk 是更适合 DR-CIGMA-R 这类 ADR-based reconfiguration controller 的 chance-style 补充指标。现有 10-seed 主结果显示，最终 DR-CIGMA 在 excess-risk 下比 aggressive raw baselines 安全得多，但仍不是严格 chance-feasible；DR-CIGMA-R true-controller sweep 已将 rho=0.002/0.004/0.006 扩展到 n360/n480 的 10 seeds，证明 residual guard 可以用可解释的 PDR-risk 代价控制 controller-induced excess risk。

## 指标定义

Absolute cap 使用跨 seed ADR 均值加 0.8 percentage points：`tau_I = mean_seed I(ADR) + 0.008`，`tau_U = mean_seed U(ADR) + 0.008`。Seed-relative excess-risk 使用同一 seed 的 ADR 作基线：`Delta I+ = max(0, I(method)-I(ADR_seed))`，`Delta U+ = max(0, U(method)-U(ADR_seed))`。当 `Delta I+ > 0.008` 或 `Delta U+ > 0.008` 时记为 excess violation。

## Step56：absolute cap 混入了 ADR 本底风险

| Scenario | Matrix | ADR abs violation | Mean base gap | Max base gap | Violating seeds |
|---|---|---:|---:|---:|---|
| n360 | aloha | 20.0% | 0.0011 | 0.0080 | 0;8 |
| n360 | goursaud | 20.0% | 0.0015 | 0.0080 | 0;7 |
| n480 | aloha | 30.0% | 0.0009 | 0.0056 | 0;4;8 |
| n480 | goursaud | 20.0% | 0.0007 | 0.0056 | 0;4 |

解释：如果 ADR 自身已经在某些 seed 上超过 absolute cap，那么任何只做有限重配置的 controller 都不应该被要求无条件把该 seed 拉回跨 seed 平均阈值以下。这个表支持把 chance-style 检查改写为 controller-induced excess-risk。

## Step57：DR-CIGMA-R true-controller seed-relative sweep

| Scenario | Matrix | rho | Runs | PDR | PDR gain vs ADR | Delta I+ | Delta U+ | Excess violation | Absolute violation | Actions |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| n360 | aloha | 0.000 | 1 | 0.2088 | +1.09 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 13.0 |
| n360 | aloha | 0.002 | 10 | 0.1935 | +1.27 pp | 0.0014 | 0.0026 | 0.0% | 50.0% | 10.0 |
| n360 | aloha | 0.004 | 10 | 0.1899 | +0.91 pp | 0.0012 | 0.0022 | 0.0% | 30.0% | 6.2 |
| n360 | aloha | 0.006 | 10 | 0.1858 | +0.50 pp | 0.0006 | 0.0011 | 0.0% | 20.0% | 3.1 |
| n360 | aloha | 0.008 | 1 | 0.1979 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 0.0 |
| n360 | goursaud | 0.000 | 1 | 0.2848 | +1.33 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 13.0 |
| n360 | goursaud | 0.002 | 10 | 0.2666 | +1.71 pp | 0.0015 | 0.0026 | 10.0% | 40.0% | 10.0 |
| n360 | goursaud | 0.004 | 10 | 0.2611 | +1.16 pp | 0.0012 | 0.0022 | 0.0% | 30.0% | 6.2 |
| n360 | goursaud | 0.006 | 10 | 0.2545 | +0.49 pp | 0.0007 | 0.0011 | 0.0% | 20.0% | 3.1 |
| n360 | goursaud | 0.008 | 1 | 0.2715 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 0.0 |
| n480 | aloha | 0.000 | 1 | 0.1776 | +1.58 pp | 0.0043 | 0.0047 | 0.0% | 100.0% | 15.0 |
| n480 | aloha | 0.002 | 10 | 0.1407 | +1.06 pp | 0.0047 | 0.0028 | 10.0% | 40.0% | 11.2 |
| n480 | aloha | 0.004 | 10 | 0.1367 | +0.66 pp | 0.0030 | 0.0014 | 0.0% | 40.0% | 7.5 |
| n480 | aloha | 0.006 | 10 | 0.1342 | +0.41 pp | 0.0016 | 0.0012 | 0.0% | 40.0% | 3.9 |
| n480 | aloha | 0.008 | 1 | 0.1618 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 0.0 |
| n480 | goursaud | 0.000 | 1 | 0.2491 | +2.30 pp | 0.0011 | 0.0047 | 0.0% | 100.0% | 15.0 |
| n480 | goursaud | 0.002 | 10 | 0.2043 | +1.67 pp | 0.0036 | 0.0028 | 0.0% | 30.0% | 11.2 |
| n480 | goursaud | 0.004 | 10 | 0.1982 | +1.05 pp | 0.0024 | 0.0014 | 0.0% | 40.0% | 7.5 |
| n480 | goursaud | 0.006 | 10 | 0.1939 | +0.63 pp | 0.0013 | 0.0012 | 0.0% | 30.0% | 3.9 |
| n480 | goursaud | 0.008 | 1 | 0.2261 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 100.0% | 0.0 |

`rho=0.002/0.004/0.006` 已扩展为 n360/n480 的 10-seed true-controller replay。`rho=0.002` 保留更高 PDR，但在 n360/Goursaud 和 n480/ALOHA 出现 10% excess violation；`rho=0.004` 与 `rho=0.006` 在四个场景均达到 0% excess violation。因此完整曲线显示的是可控的 PDR-risk tradeoff，而不是无代价提升。

## Step58：同一 excess-risk SLA 下的 fair baseline 选择

| Scenario | Matrix | Family | Best feasible PDR | DR-CIGMA minus best | DR-CIGMA-R PDR | R minus best | R excess violation | Baseline selected methods |
|---|---|---|---:|---:|---:|---:|---:|---|
| n360 | aloha | AirTime-Bal | 0.2032 | +1.18 pp | 0.1935 | -0.97 pp | 0.0% | AirTime-Bal-Prefix09:7; AirTime-Bal-Prefix18:2; AirTime-Bal-Prefix27:1 |
| n360 | aloha | Cap-Greedy | 0.1916 | +2.34 pp | 0.1935 | +0.19 pp | 0.0% | ADR:6; Cap-Greedy:4 |
| n360 | aloha | EXPLoRa-C | 0.2049 | +1.01 pp | 0.1935 | -1.14 pp | 0.0% | EXPLoRa-C-B:1; EXPLoRa-C-Prefix09:6; EXPLoRa-C-Prefix18:3 |
| n360 | aloha | FADR | 0.2081 | +0.68 pp | 0.1935 | -1.47 pp | 0.0% | FADR-B:1; FADR-Prefix09:3; FADR-Prefix18:2; FADR-Prefix27:4 |
| n360 | goursaud | AirTime-Bal | 0.2762 | +1.61 pp | 0.2611 | -1.51 pp | 0.0% | AirTime-Bal-Prefix09:6; AirTime-Bal-Prefix18:3; AirTime-Bal-Prefix27:1 |
| n360 | goursaud | Cap-Greedy | 0.2630 | +2.93 pp | 0.2611 | -0.19 pp | 0.0% | ADR:6; Cap-Greedy:4 |
| n360 | goursaud | EXPLoRa-C | 0.2784 | +1.39 pp | 0.2611 | -1.73 pp | 0.0% | EXPLoRa-C-B:1; EXPLoRa-C-Prefix09:6; EXPLoRa-C-Prefix18:2; EXPLoRa-C-Prefix27:1 |
| n360 | goursaud | FADR | 0.2825 | +0.98 pp | 0.2611 | -2.13 pp | 0.0% | FADR-B:2; FADR-Prefix09:3; FADR-Prefix18:2; FADR-Prefix27:3 |
| n480 | aloha | AirTime-Bal | 0.1408 | +1.77 pp | 0.1367 | -0.41 pp | 0.0% | ADR:3; AirTime-Bal-Prefix12:4; AirTime-Bal-Prefix24:2; AirTime-Bal-Prefix36:1 |
| n480 | aloha | Cap-Greedy | 0.1415 | +1.70 pp | 0.1367 | -0.48 pp | 0.0% | ADR:5; Cap-Greedy:5 |
| n480 | aloha | EXPLoRa-C | 0.1425 | +1.60 pp | 0.1367 | -0.58 pp | 0.0% | ADR:3; EXPLoRa-C-Prefix12:3; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:2 |
| n480 | aloha | FADR | 0.1460 | +1.25 pp | 0.1367 | -0.93 pp | 0.0% | ADR:3; FADR-B:2; FADR-Prefix12:2; FADR-Prefix24:2; FADR-Prefix36:1 |
| n480 | goursaud | AirTime-Bal | 0.2095 | +2.21 pp | 0.2043 | -0.52 pp | 0.0% | ADR:1; AirTime-Bal-Prefix12:5; AirTime-Bal-Prefix24:2; AirTime-Bal-Prefix36:2 |
| n480 | goursaud | Cap-Greedy | 0.2084 | +2.31 pp | 0.2043 | -0.41 pp | 0.0% | ADR:4; Cap-Greedy:6 |
| n480 | goursaud | EXPLoRa-C | 0.2139 | +1.77 pp | 0.2043 | -0.96 pp | 0.0% | ADR:1; EXPLoRa-C-B:1; EXPLoRa-C-Prefix12:4; EXPLoRa-C-Prefix24:2; EXPLoRa-C-Prefix36:2 |
| n480 | goursaud | FADR | 0.2152 | +1.63 pp | 0.2043 | -1.09 pp | 0.0% | FADR-B:2; FADR-Prefix12:5; FADR-Prefix24:2; FADR-Prefix36:1 |

这个表对 baseline 是有利的：每个 family 可以在每个 seed 上选择满足同一 excess-risk SLA 的最佳 prefix。结果显示原 DR-CIGMA 通常高于后验可行 prefix，但仍有 excess violation；DR-CIGMA-R 则把 violation 压到 0%，但 PDR 低于 oracle prefix。论文应把二者写成 high-PDR expected-risk mode 与 chance-safe excess-risk mode，而不是宣称单一模式无条件最优。

## 主方法与 aggressive baseline 的 excess-risk 摘要

| Scenario | Matrix | Method | PDR | Gain vs ADR | Delta I+ | Delta U+ | Excess violation | Absolute violation |
|---|---|---|---:|---:|---:|---:|---:|---:|
| n360 | aloha | ADR | 0.1808 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 20.0% |
| n360 | aloha | DR-CIGMA-Base | 0.1888 | +0.80 pp | 0.0021 | 0.0014 | 0.0% | 20.0% |
| n360 | aloha | DR-CIGMA | 0.2150 | +3.42 pp | 0.0022 | 0.0068 | 40.0% | 60.0% |
| n360 | aloha | Cap-Greedy | 0.2109 | +3.01 pp | 0.0015 | 0.0079 | 60.0% | 70.0% |
| n360 | aloha | AirTime-Bal | 0.2335 | +5.27 pp | 0.0055 | 0.0170 | 100.0% | 80.0% |
| n360 | aloha | FADR-B | 0.2232 | +4.24 pp | 0.0085 | 0.0110 | 90.0% | 80.0% |
| n360 | aloha | EXPLoRa-C-B | 0.2271 | +4.64 pp | 0.0118 | 0.0128 | 90.0% | 100.0% |
| n360 | goursaud | ADR | 0.2496 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 20.0% |
| n360 | goursaud | DR-CIGMA-Base | 0.2637 | +1.41 pp | 0.0017 | 0.0014 | 10.0% | 20.0% |
| n360 | goursaud | DR-CIGMA | 0.2923 | +4.27 pp | 0.0014 | 0.0068 | 40.0% | 60.0% |
| n360 | goursaud | Cap-Greedy | 0.2877 | +3.82 pp | 0.0002 | 0.0079 | 60.0% | 70.0% |
| n360 | goursaud | AirTime-Bal | 0.3112 | +6.16 pp | 0.0040 | 0.0170 | 100.0% | 90.0% |
| n360 | goursaud | FADR-B | 0.3031 | +5.35 pp | 0.0059 | 0.0110 | 80.0% | 90.0% |
| n360 | goursaud | EXPLoRa-C-B | 0.3082 | +5.87 pp | 0.0096 | 0.0128 | 90.0% | 100.0% |
| n480 | aloha | ADR | 0.1301 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 30.0% |
| n480 | aloha | DR-CIGMA-Base | 0.1359 | +0.58 pp | 0.0081 | 0.0020 | 60.0% | 50.0% |
| n480 | aloha | DR-CIGMA | 0.1585 | +2.84 pp | 0.0078 | 0.0071 | 60.0% | 60.0% |
| n480 | aloha | Cap-Greedy | 0.1525 | +2.24 pp | 0.0064 | 0.0059 | 50.0% | 70.0% |
| n480 | aloha | AirTime-Bal | 0.1699 | +3.98 pp | 0.0125 | 0.0144 | 100.0% | 100.0% |
| n480 | aloha | FADR-B | 0.1617 | +3.16 pp | 0.0125 | 0.0084 | 80.0% | 70.0% |
| n480 | aloha | EXPLoRa-C-B | 0.1669 | +3.67 pp | 0.0167 | 0.0107 | 100.0% | 90.0% |
| n480 | goursaud | ADR | 0.1876 | +0.00 pp | 0.0000 | 0.0000 | 0.0% | 20.0% |
| n480 | goursaud | DR-CIGMA-Base | 0.2044 | +1.68 pp | 0.0061 | 0.0020 | 30.0% | 50.0% |
| n480 | goursaud | DR-CIGMA | 0.2315 | +4.39 pp | 0.0052 | 0.0071 | 40.0% | 50.0% |
| n480 | goursaud | Cap-Greedy | 0.2233 | +3.57 pp | 0.0043 | 0.0059 | 40.0% | 50.0% |
| n480 | goursaud | AirTime-Bal | 0.2462 | +5.86 pp | 0.0077 | 0.0144 | 100.0% | 100.0% |
| n480 | goursaud | FADR-B | 0.2358 | +4.82 pp | 0.0100 | 0.0084 | 80.0% | 60.0% |
| n480 | goursaud | EXPLoRa-C-B | 0.2431 | +5.55 pp | 0.0137 | 0.0107 | 90.0% | 80.0% |

## 结论与下一步

这组结果已经把 Risk 1 从解释性防守推进到实验性防守：absolute cap 的 violation 部分来自 ADR 本底风险；在 seed-relative excess-risk 口径下，DR-CIGMA-R `rho=0.004/0.006` 在 n360/n480、Goursaud/ALOHA 四个场景均达到 0% excess violation，`rho=0.002` 则提供更高 PDR、但有少量 tail violation 的激进保护点。三点曲线共同说明 residual margin 是有效控制旋钮。代价是 PDR 明显低于原 DR-CIGMA 和后验 oracle prefix，因此主文应采用双 operating-point 叙事：DR-CIGMA 用于 expected-risk constrained PDR maximization，DR-CIGMA-R 用于 seed-relative chance-safe deployment。
