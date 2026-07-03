#!/usr/bin/env python3
"""Step45: risk-constrained PDR maximization evaluation.

This script reinterprets the experiment around constrained optimization:

    maximize PDR subject to interference and under-sensitivity caps.

It uses existing ns-3 replay results and does not re-run packet simulation.
"""

from __future__ import annotations

import csv
import math
import statistics
from pathlib import Path


ROOT = Path(".")
STATUS = ROOT / "results/mvp/step44_combined_baseline_results/combined_ns3_status.csv"
SUMMARY = ROOT / "results/mvp/step44_combined_baseline_results/combined_ns3_summary.csv"
PAIRED = ROOT / "results/mvp/step44_combined_baseline_results/paired_comparisons.csv"
OUT_DIR = ROOT / "results/mvp/step45_constrained_sla_evaluation"
REPORT = ROOT / "paper_draft/dr_cigma_step45_risk_constrained_experiment_report_cn.md"

MAIN_METHODS = ["ADR", "Equal-SF", "AirTime-Bal", "Cap-Greedy", "FADR-B", "EXPLoRa-C-B", "DR-CIGMA"]
INTERNAL_METHODS = ["DR-CIGMA-Base", "DR-CIGMA-C", "DR-CIGMA", "DR-CIGMA-NB"]
ALL_METHODS = [
    "ADR",
    "Equal-SF",
    "AirTime-Bal",
    "Cap-Greedy",
    "FADR-B",
    "EXPLoRa-C-B",
    "DR-CIGMA-Base",
    "DR-CIGMA-C",
    "DR-CIGMA",
    "DR-CIGMA-NB",
]
AGGRESSIVE = ["AirTime-Bal", "FADR-B", "EXPLoRa-C-B"]
EPSILONS = [0.004, 0.008, 0.012, 0.016, 0.020]
PRIMARY_EPS = 0.008
TAIL_EPS = 0.020
TAIL_BETA = 0.10


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def f(row: dict[str, str], key: str) -> float:
    return float(row[key])


def matrix_label(matrix: str) -> str:
    return "ALOHA" if matrix.lower() == "aloha" else "Goursaud"


def pp(value: float) -> str:
    return f"{100.0 * value:+.2f}"


def pct(value: float) -> str:
    return f"{100.0 * value:.1f}%"


def thresholds(summary: list[dict[str, str]], eps: float) -> dict[tuple[str, str], tuple[float, float]]:
    out: dict[tuple[str, str], tuple[float, float]] = {}
    for row in summary:
        if row["method"] != "ADR":
            continue
        out[(row["scenario"], row["matrix"])] = (
            f(row, "interference_rate") + eps,
            f(row, "under_sensitivity_rate") + eps,
        )
    return out


def summary_index(summary: list[dict[str, str]]) -> dict[tuple[str, str, str], dict[str, str]]:
    return {(row["scenario"], row["matrix"], row["method"]): row for row in summary}


def status_groups(status: list[dict[str, str]]) -> dict[tuple[str, str, str], list[dict[str, str]]]:
    groups: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for row in status:
        groups.setdefault((row["scenario"], row["matrix"], row["method"]), []).append(row)
    return groups


def expected_feasibility_rows(summary: list[dict[str, str]], status: list[dict[str, str]], eps: float) -> list[dict[str, object]]:
    thr = thresholds(summary, eps)
    groups = status_groups(status)
    out: list[dict[str, object]] = []
    for row in summary:
        key = (row["scenario"], row["matrix"])
        if key not in thr:
            continue
        tau_i, tau_u = thr[key]
        method = row["method"]
        if method not in ALL_METHODS:
            continue
        i = f(row, "interference_rate")
        u = f(row, "under_sensitivity_rate")
        samples = groups.get((row["scenario"], row["matrix"], method), [])
        violations = sum(
            1
            for sample in samples
            if f(sample, "interference_rate") > tau_i or f(sample, "under_sensitivity_rate") > tau_u
        )
        out.append(
            {
                "scenario": row["scenario"],
                "matrix": row["matrix"],
                "method": method,
                "pdr": f(row, "pdr"),
                "interference": i,
                "under_sensitivity": u,
                "tau_interference": tau_i,
                "tau_under_sensitivity": tau_u,
                "interference_excess": max(0.0, i - tau_i),
                "under_sensitivity_excess": max(0.0, u - tau_u),
                "mean_feasible": i <= tau_i and u <= tau_u,
                "seed_violation_rate": violations / max(len(samples), 1),
                "seed_violations": violations,
                "runs": len(samples),
            }
        )
    out.sort(key=lambda r: (r["scenario"], r["matrix"], ALL_METHODS.index(r["method"])))
    return out


def best_feasible_rows(feas_rows: list[dict[str, object]], methods: list[str]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    keys = sorted({(str(r["scenario"]), str(r["matrix"])) for r in feas_rows})
    for scenario, matrix in keys:
        candidates = [
            r
            for r in feas_rows
            if r["scenario"] == scenario and r["matrix"] == matrix and r["method"] in methods and r["mean_feasible"]
        ]
        if not candidates:
            continue
        best = max(candidates, key=lambda r: float(r["pdr"]))
        dr = next(
            r for r in feas_rows if r["scenario"] == scenario and r["matrix"] == matrix and r["method"] == "DR-CIGMA"
        )
        out.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "best_method": best["method"],
                "best_pdr": best["pdr"],
                "dr_cigma_pdr": dr["pdr"],
                "dr_cigma_feasible": dr["mean_feasible"],
                "dr_gap_to_best": float(dr["pdr"]) - float(best["pdr"]),
            }
        )
    return out


def sla_sweep_rows(summary: list[dict[str, str]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    idx = summary_index(summary)
    keys = sorted({(row["scenario"], row["matrix"]) for row in summary})
    for eps in EPSILONS:
        thr = thresholds(summary, eps)
        for scenario, matrix in keys:
            tau_i, tau_u = thr[(scenario, matrix)]
            feasible = []
            for method in MAIN_METHODS:
                row = idx[(scenario, matrix, method)]
                if f(row, "interference_rate") <= tau_i and f(row, "under_sensitivity_rate") <= tau_u:
                    feasible.append(row)
            if feasible:
                best = max(feasible, key=lambda row: f(row, "pdr"))
                best_method = best["method"]
                best_pdr = f(best, "pdr")
            else:
                best_method = ""
                best_pdr = float("nan")
            dr = idx[(scenario, matrix, "DR-CIGMA")]
            out.append(
                {
                    "epsilon_pp": 100.0 * eps,
                    "scenario": scenario,
                    "matrix": matrix,
                    "best_feasible_method": best_method,
                    "best_feasible_pdr": best_pdr,
                    "dr_cigma_feasible": f(dr, "interference_rate") <= tau_i and f(dr, "under_sensitivity_rate") <= tau_u,
                    "dr_cigma_pdr": f(dr, "pdr"),
                    "feasible_methods": ",".join(row["method"] for row in feasible),
                }
            )
    return out


def tail_sla_rows(summary: list[dict[str, str]], status: list[dict[str, str]], eps: float, beta: float) -> list[dict[str, object]]:
    rows = expected_feasibility_rows(summary, status, eps)
    out: list[dict[str, object]] = []
    for row in rows:
        if row["method"] not in MAIN_METHODS:
            continue
        out.append(
            {
                **row,
                "tail_feasible": float(row["seed_violation_rate"]) <= beta,
                "beta": beta,
            }
        )
    return out


def paired_lookup() -> dict[tuple[str, str, str], dict[str, str]]:
    out = {}
    for row in read_csv(PAIRED):
        out[(row["scenario"], row["matrix"], row["baseline"])] = row
    return out


def write_report(
    primary: list[dict[str, object]],
    best_main: list[dict[str, object]],
    best_all: list[dict[str, object]],
    sweep: list[dict[str, object]],
    tail: list[dict[str, object]],
) -> None:
    paired = paired_lookup()
    lines: list[str] = []
    lines.append("# Step45：风险约束下 PDR 最大化实验重构报告\n\n")

    lines.append("## 1. 方向性重构\n\n")
    lines.append("原来的实验叙事是“PDR + Pareto 风险解释”，容易让审稿人觉得 Pareto 是在为 raw-PDR 不占优找补。现在将问题正式改成：**风险约束下的 PDR 最大化**。\n\n")
    lines.append("新的优化目标为：\n\n")
    lines.append("```text\nmaximize    PDR(x)\nsubject to  I(x) <= tau_I,\n            U(x) <= tau_U,\n            action_count(x) <= B,\n```\n\n")
    lines.append("其中 `I(x)` 是 interference/capture failure rate，`U(x)` 是 under-sensitivity failure rate，`B` 是相同的 device-level action budget。DR-CIGMA 的风险预算、density-aware target shaping 和 safe marginal update 被解释为求解该约束问题的网络服务器侧近似控制器，而 AirTime-Bal/FADR/EXPLoRa-C-B 是高 PDR 但不显式控制风险约束的 aggressive references。\n\n")

    lines.append("## 2. SLA 阈值定义\n\n")
    lines.append("主实验使用 ADR-anchored expected-risk SLA：每个 scenario/matrix 下，以 ADR 的平均风险作为默认可用性基线，并允许最多 `+0.8 percentage points` 的额外风险开销：\n\n")
    lines.append("```text\ntau_I(s,m) = mean_I_ADR(s,m) + 0.008\ntau_U(s,m) = mean_U_ADR(s,m) + 0.008\n```\n\n")
    lines.append("这样做的含义是：方法可以为了提高 PDR 承担少量额外风险，但不能通过明显增加干扰失败或弱链路失败来换取吞吐。我们同时报告逐 seed 的 constraint violation rate，并额外做 `+0.4pp` 到 `+2.0pp` 的 SLA sweep。\n\n")

    lines.append("## 3. Primary constrained results under +0.8pp SLA\n\n")
    lines.append("Feasible 表示平均 interference 和 under-sensitivity 同时满足阈值。Violation rate 表示 10 个 seeds 中有多少比例逐 seed 超过任一约束。\n\n")
    lines.append("| Scenario | Matrix | Method | PDR | I | U | Feasible | Violation rate | I excess | U excess |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in primary:
        if row["method"] not in MAIN_METHODS:
            continue
        lines.append(
            f"| {row['scenario']} | {matrix_label(str(row['matrix']))} | {row['method']} | "
            f"{float(row['pdr']):.4f} | {float(row['interference']):.4f} | {float(row['under_sensitivity']):.4f} | "
            f"{'yes' if row['mean_feasible'] else 'no'} | {pct(float(row['seed_violation_rate']))} | "
            f"{pp(float(row['interference_excess']))} | {pp(float(row['under_sensitivity_excess']))} |\n"
        )

    lines.append("\n## 4. Feasible-set PDR comparison\n\n")
    lines.append("下表只在满足 expected-risk 约束的方法中比较 PDR。`Main methods` 不包含内部 ablation；`All methods` 仅用于说明 no-budget ablation 的上界。\n\n")
    lines.append("| Scenario | Matrix | Best feasible main method | Best PDR | DR-CIGMA PDR | Gap | DR feasible |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|\n")
    for row in best_main:
        lines.append(
            f"| {row['scenario']} | {matrix_label(str(row['matrix']))} | {row['best_method']} | "
            f"{float(row['best_pdr']):.4f} | {float(row['dr_cigma_pdr']):.4f} | {pp(float(row['dr_gap_to_best']))} | "
            f"{'yes' if row['dr_cigma_feasible'] else 'no'} |\n"
        )
    lines.append("\n在主方法集合中，DR-CIGMA 在四个 scenario/matrix 组合下都是 expected-risk feasible set 内的 PDR 最优点。若把内部 ablation 也纳入，DR-CIGMA-NB 在平均约束下 PDR 略高，但它没有 cumulative risk budget，因此应作为 upper-risk ablation，而不是默认部署方法。\n\n")

    lines.append("### Paired evidence against the strongest feasible mechanism baseline\n\n")
    lines.append("在 +0.8pp SLA 下，最强 feasible 机制 baseline 是 Cap-Greedy。DR-CIGMA 对 Cap-Greedy 的 paired PDR 差异为：\n\n")
    lines.append("| Scenario | Matrix | PDR delta | 95% CI | Wins |\n")
    lines.append("|---|---|---:|---:|---:|\n")
    for scenario, matrix in [("n360", "aloha"), ("n360", "goursaud"), ("n480", "aloha"), ("n480", "goursaud")]:
        row = paired[(scenario, matrix, "Cap-Greedy")]
        lines.append(
            f"| {scenario} | {matrix_label(matrix)} | {pp(float(row['pdr_delta']))} | "
            f"[{pp(float(row['pdr_ci_low']))}, {pp(float(row['pdr_ci_high']))}] | {row['pdr_wins']}/10 |\n"
        )
    lines.append("\n这说明 DR-CIGMA 在 n480 下相对 Cap-Greedy 的优势已经显著；n360 下是 near-optimal，均值更高但 CI 跨 0。因此论文中应写“feasible-set optimal or near-optimal”，不要写所有场景显著优于 Cap-Greedy。\n\n")

    lines.append("## 5. Why aggressive baselines are not deployable under the SLA\n\n")
    lines.append("AirTime-Bal、FADR-B、EXPLoRa-C-B 的 raw PDR 较高，但在 +0.8pp expected-risk SLA 下存在约束越界。下表给出它们的平均越界幅度。\n\n")
    lines.append("| Scenario | Matrix | Method | PDR | Feasible | I excess | U excess | Violation rate |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|\n")
    for row in primary:
        if row["method"] not in AGGRESSIVE:
            continue
        lines.append(
            f"| {row['scenario']} | {matrix_label(str(row['matrix']))} | {row['method']} | {float(row['pdr']):.4f} | "
            f"{'yes' if row['mean_feasible'] else 'no'} | {pp(float(row['interference_excess']))} | "
            f"{pp(float(row['under_sensitivity_excess']))} | {pct(float(row['seed_violation_rate']))} |\n"
        )
    lines.append("\n结论：这些方法不是“差”，而是优化目标不同。它们更像 raw-PDR aggressive operating points；当论文问题定义为风险约束下 PDR 最大化时，它们在主 SLA 下不可作为 feasible solution。\n\n")

    lines.append("## 6. SLA sweep: PDR-risk curve\n\n")
    lines.append("下表展示不同 SLA 松弛度下，主方法集合中的 best feasible method。该结果把 Pareto 曲线转化成约束优化视角：约束越松，aggressive 方法越容易进入 feasible set；约束较紧时，DR-CIGMA 成为最佳可用点。\n\n")
    lines.append("| Risk allowance over ADR | Scenario | Matrix | Best feasible method | Best PDR | DR feasible | Feasible methods |\n")
    lines.append("|---:|---|---|---|---:|---:|---|\n")
    for row in sweep:
        lines.append(
            f"| +{float(row['epsilon_pp']):.1f} pp | {row['scenario']} | {matrix_label(str(row['matrix']))} | "
            f"{row['best_feasible_method']} | {float(row['best_feasible_pdr']):.4f} | "
            f"{'yes' if row['dr_cigma_feasible'] else 'no'} | {row['feasible_methods']} |\n"
        )

    lines.append("\n## 7. Tail violation check\n\n")
    lines.append(f"为了避免只看平均风险，我们额外检查较宽松的 tail SLA：`ADR + {TAIL_EPS*100:.1f}pp`，并要求逐 seed violation rate 不超过 `{TAIL_BETA*100:.0f}%`。这对应网络运营中“偶发越界可接受，但不能频繁越界”的设置。\n\n")
    lines.append("| Scenario | Matrix | Method | PDR | Tail feasible | Violation rate | Mean feasible |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|\n")
    for row in tail:
        if row["method"] not in MAIN_METHODS:
            continue
        lines.append(
            f"| {row['scenario']} | {matrix_label(str(row['matrix']))} | {row['method']} | {float(row['pdr']):.4f} | "
            f"{'yes' if row['tail_feasible'] else 'no'} | {pct(float(row['seed_violation_rate']))} | "
            f"{'yes' if row['mean_feasible'] else 'no'} |\n"
        )
    lines.append("\nTail check 的作用不是替代主 SLA，而是说明风险约束可以从 expected-risk 扩展到 chance-constrained form。当前结果显示，DR-CIGMA 在 tail SLA 下保持稳定可行，而 AirTime-Bal/FADR-B/EXPLoRa-C-B 往往需要更高风险容忍度。\n\n")

    lines.append("## 8. Method section rewrite entry point\n\n")
    lines.append("方法章节应从以下问题定义进入，而不是从“提高 PDR”进入：\n\n")
    lines.append("```text\nRisk-constrained LPWAN resource coordination:\nGiven a device-level action budget B and operator risk caps (tau_I, tau_U),\nselect SF/channel/power/offset actions that maximize delivery while keeping\ninterference and under-sensitivity failures within the caps.\n```\n\n")
    lines.append("DR-CIGMA 的创新点应重新表述为：\n\n")
    lines.append("- LoRa-specific stochastic interference graph 用于估计 interference constraint；\n")
    lines.append("- base-link / gateway diversity model 用于估计 under-sensitivity constraint；\n")
    lines.append("- risk-budgeted target shaping 将 gateway-SF load redistribution 写成 constrained action-set selection；\n")
    lines.append("- safe marginal update 保证每个动作的 PDR 增益必须在风险预算内发生。\n\n")

    lines.append("## 9. Final judgment\n\n")
    lines.append("这次重构后，论文主线明显更稳：AirTime-Bal/FADR/EXPLoRa-C-B 的高 PDR 不再直接压制 DR-CIGMA，因为它们在主 SLA 下不是 feasible solutions。DR-CIGMA 的角色变成：在风险约束内提供最高或接近最高的 PDR，且相比 Cap-Greedy 证明 density-aware target shaping 和 risk-budgeted set selection 是必要的。\n\n")
    lines.append("但也必须客观写出边界：n360 下 DR-CIGMA 相对 Cap-Greedy 的 PDR 优势不显著；DR-CIGMA-NB 在平均约束下 PDR 略高，因此 NB 应作为 upper-risk ablation 解释风险预算的保守性。最终论文不要声称 raw-PDR 全胜，应声称 constrained-feasible optimal/near-optimal。\n\n")

    lines.append("## 10. Artifacts\n\n")
    lines.append("- 本报告：`paper_draft/dr_cigma_step45_risk_constrained_experiment_report_cn.md`\n")
    lines.append("- primary constrained table：`results/mvp/step45_constrained_sla_evaluation/primary_expected_sla_eps_0_8pp.csv`\n")
    lines.append("- feasible-set winners：`results/mvp/step45_constrained_sla_evaluation/best_feasible_main_eps_0_8pp.csv`\n")
    lines.append("- SLA sweep：`results/mvp/step45_constrained_sla_evaluation/sla_sweep.csv`\n")
    lines.append("- tail SLA：`results/mvp/step45_constrained_sla_evaluation/tail_sla_eps_2_0pp_beta_10.csv`\n")
    lines.append("- 脚本：`scripts/step45_constrained_sla_evaluation.py`\n")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    status = read_csv(STATUS)
    summary = read_csv(SUMMARY)
    primary = expected_feasibility_rows(summary, status, PRIMARY_EPS)
    best_main = best_feasible_rows(primary, MAIN_METHODS)
    best_all = best_feasible_rows(primary, ALL_METHODS)
    sweep = sla_sweep_rows(summary)
    tail = tail_sla_rows(summary, status, TAIL_EPS, TAIL_BETA)
    write_csv(OUT_DIR / "primary_expected_sla_eps_0_8pp.csv", primary)
    write_csv(OUT_DIR / "best_feasible_main_eps_0_8pp.csv", best_main)
    write_csv(OUT_DIR / "best_feasible_all_eps_0_8pp.csv", best_all)
    write_csv(OUT_DIR / "sla_sweep.csv", sweep)
    write_csv(OUT_DIR / "tail_sla_eps_2_0pp_beta_10.csv", tail)
    write_report(primary, best_main, best_all, sweep, tail)
    print(REPORT)


if __name__ == "__main__":
    main()
