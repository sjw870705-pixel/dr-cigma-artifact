# Step55 DR-CIGMA-R 真控制器 seed0 实验报告

## 1. 实验状态

本轮已经不是 Step53 的事后 audit，而是在 Step40/DR-CIGMA 的 action acceptance 路径中加入 residual-margin guard 后重新运行控制器。控制器内部使用 Step48 验证过的结构风险 proxy：interference 使用 weighted pressure，under-sensitivity 使用 margin_fail_3db。随后对生成的新配置重新运行 ns-3 replay。

当前完成范围：n360/n480，seed0，rho={0,0.002,0.004,0.006,0.008}，Goursaud/ALOHA 两种 matrix 的 ns-3 replay。注意：这是 true-controller seed0 smoke，不是 10-seed 主表。

评价口径已经修正为主文一致口径：SLA 阈值使用 10-seed ADR mean +0.8pp，而不是 seed0 自己的 ADR +0.8pp。

## 2. ns-3 rho sweep

| Scenario | Matrix | rho | PDR | I | U | Violation | Actions | U-guard rejects | PDR loss vs DR | U delta vs DR |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| n360 | aloha | 0.000 | 0.2088 | 0.1224 | 0.0750 | 100.0% | 13.0 | 26.0 | +1.47 pp | -0.38 pp |
| n360 | aloha | 0.002 | 0.2098 | 0.1258 | 0.0783 | 100.0% | 10.0 | 28.0 | +1.38 pp | -0.05 pp |
| n360 | aloha | 0.004 | 0.2069 | 0.1253 | 0.0759 | 100.0% | 7.0 | 29.0 | +1.66 pp | -0.28 pp |
| n360 | aloha | 0.006 | 0.2027 | 0.1272 | 0.0764 | 100.0% | 3.0 | 37.0 | +2.09 pp | -0.24 pp |
| n360 | aloha | 0.008 | 0.1979 | 0.1272 | 0.0759 | 100.0% | 0.0 | 39.0 | +2.56 pp | -0.28 pp |
| n360 | goursaud | 0.000 | 0.2848 | 0.0997 | 0.0750 | 100.0% | 13.0 | 26.0 | +2.18 pp | -0.38 pp |
| n360 | goursaud | 0.002 | 0.2881 | 0.1030 | 0.0783 | 100.0% | 10.0 | 28.0 | +1.85 pp | -0.05 pp |
| n360 | goursaud | 0.004 | 0.2824 | 0.1030 | 0.0759 | 100.0% | 7.0 | 29.0 | +2.42 pp | -0.28 pp |
| n360 | goursaud | 0.006 | 0.2753 | 0.1054 | 0.0764 | 100.0% | 3.0 | 37.0 | +3.13 pp | -0.24 pp |
| n360 | goursaud | 0.008 | 0.2715 | 0.1049 | 0.0759 | 100.0% | 0.0 | 39.0 | +3.51 pp | -0.28 pp |
| n480 | aloha | 0.000 | 0.1776 | 0.1258 | 0.0643 | 100.0% | 15.0 | 34.0 | +0.75 pp | -0.32 pp |
| n480 | aloha | 0.002 | 0.1754 | 0.1262 | 0.0636 | 100.0% | 11.0 | 38.0 | +0.97 pp | -0.40 pp |
| n480 | aloha | 0.004 | 0.1686 | 0.1233 | 0.0622 | 100.0% | 8.0 | 38.0 | +1.65 pp | -0.54 pp |
| n480 | aloha | 0.006 | 0.1664 | 0.1226 | 0.0604 | 100.0% | 4.0 | 43.0 | +1.87 pp | -0.72 pp |
| n480 | aloha | 0.008 | 0.1618 | 0.1215 | 0.0597 | 100.0% | 0.0 | 42.0 | +2.34 pp | -0.79 pp |
| n480 | goursaud | 0.000 | 0.2491 | 0.1035 | 0.0643 | 100.0% | 15.0 | 34.0 | +1.44 pp | -0.32 pp |
| n480 | goursaud | 0.002 | 0.2448 | 0.1039 | 0.0636 | 100.0% | 11.0 | 38.0 | +1.87 pp | -0.40 pp |
| n480 | goursaud | 0.004 | 0.2347 | 0.1039 | 0.0622 | 100.0% | 8.0 | 38.0 | +2.88 pp | -0.54 pp |
| n480 | goursaud | 0.006 | 0.2318 | 0.1017 | 0.0604 | 100.0% | 4.0 | 43.0 | +3.16 pp | -0.72 pp |
| n480 | goursaud | 0.008 | 0.2261 | 0.1024 | 0.0597 | 100.0% | 0.0 | 42.0 | +3.74 pp | -0.79 pp |

## 3. Seed0 operating-point audit

| Scenario | Matrix | rho | Status | PDR | Violation | PDR loss vs DR | U delta vs DR | Actions |
|---|---|---:|---|---:|---:|---:|---:|---:|
| n360 | aloha | 0.002 | no_seed0_point_meets_mean_sla | 0.2098 | 100.0% | +1.38 pp | -0.05 pp | 10.0 |
| n360 | goursaud | 0.002 | no_seed0_point_meets_mean_sla | 0.2881 | 100.0% | +1.85 pp | -0.05 pp | 10.0 |
| n480 | aloha | 0.000 | no_seed0_point_meets_mean_sla | 0.1776 | 100.0% | +0.75 pp | -0.32 pp | 15.0 |
| n480 | goursaud | 0.000 | no_seed0_point_meets_mean_sla | 0.2491 | 100.0% | +1.44 pp | -0.32 pp | 15.0 |

## 4. 关键发现

1. DR-CIGMA-R 已经是真控制器重跑：rho 改变的是动作接受阶段的可行动作集合，不是对既有配置事后收紧阈值。

2. rho 对动作集合有明显影响。seed0 中 n360 接受动作数从 rho=0 的 13 个降到 rho=0.008 的 0 个；n480 从 15 个降到 0 个。U proxy guard 是主要约束来源。

3. 外部 ns-3 replay 显示 n480 下 under-sensitivity 随 rho 增大下降：ALOHA 从 0.0643 降到 0.0597，Goursaud 同样降到 0.0597。这说明 residual-margin guard 能压低真实 replay 中的弱链路风险。

4. 但按主文 mean ADR+0.8pp SLA cap，seed0 在所有 rho 下仍然 violation。原因很关键：rho=0.008 时动作数已为 0，也就是退回 ADR 配置，但该 seed 的 ADR under-sensitivity 本身仍高于 mean SLA cap。因此，仅靠保守动作接受无法修复 ADR 本身已经高于 mean cap 的 seed。

5. 这一步修正了论文风险判断：DR-CIGMA-R 可以降低 DR-CIGMA 引入的额外 weak-link risk，但不能被写成解决 per-seed chance violation 的最终方案，除非重新定义为 excess-risk constraint 或加入 SF expansion / power rescue 类的 base-link repair 控制变量。

## 5. 下一步建议

不建议立刻扩大完整 10-seed rho sweep，因为 seed0 已经证明：如果 chance-style cap 用 10-seed mean ADR cap，部分 ADR seed 天然不可行，DR-CIGMA-R 无法通过少动作解决。更合理的下一步是二选一：

1. 将 chance-style 约束改为 excess-risk 口径，即约束 U(method)-U(ADR_seed) 和 I(method)-I(ADR_seed)，再跑 rho=0/0.004/0.008 的 10-seed confirmation；或

2. 如果坚持 absolute mean SLA cap，就需要新增 base-link repair 动作，例如 SF expansion 或 power rescue。这已经不是单纯 residual-margin guard，而是新的可靠性修复控制层。

当前可写结论：DR-CIGMA-R 真控制器实现并通过 ns-3 验证了可控的 PDR-risk tradeoff；但它不能单独解决以 mean ADR cap 定义的 per-seed chance violation。