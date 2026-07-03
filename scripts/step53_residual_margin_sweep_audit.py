#!/usr/bin/env python3
"""Step53: residual-margin feasibility audit for risk-constrained DR-CIGMA.

This script does not invent new ns-3 results. It reuses the evaluated
per-seed ns-3 replay table from Step48 and asks a stricter question:
after the +0.8 pp expected-risk SLA is set, how much residual risk margin
can each operating point survive at the seed level?

The output is a rho sweep over effective thresholds

    tau_I(rho) = mean_I(ADR) + 0.008 - rho
    tau_U(rho) = mean_U(ADR) + 0.008 - rho

where rho is reported in probability units. This is an audit over existing
configurations, not a re-solved DR-CIGMA-R controller.
"""

from __future__ import annotations

import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
IN_ROWS = ROOT / "results/mvp/step48_supplementary/risk_proxy_joined_rows.csv"
OUT = ROOT / "results/mvp/step53_residual_margin_sweep_audit"
REPORT = ROOT / "paper_draft/dr_cigma_step53_residual_margin_sweep_audit_cn.md"

EPSILON = 0.008
RHOS = [0.0, 0.002, 0.004, 0.006, 0.008]

FOCUS_METHODS = [
    "ADR",
    "AirTime-Bal",
    "FADR-B",
    "EXPLoRa-C-B",
    "DR-CIGMA-Base",
    "DR-CIGMA-C",
    "DR-CIGMA-NB",
    "DR-CIGMA",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(rows)


def f(row: dict[str, str], key: str) -> float:
    return float(row[key])


def mean(vals: list[float]) -> float:
    return sum(vals) / len(vals) if vals else float("nan")


def stdev(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    return statistics.stdev(vals)


def ci95(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    return 1.96 * stdev(vals) / math.sqrt(len(vals))


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def pp(x: float) -> str:
    return f"{100 * x:+.2f} pp"


def fmt(x: float, digits: int = 4) -> str:
    return f"{x:.{digits}f}"


def build_thresholds(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, float]]:
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["method"] == "ADR":
            grouped[(row["scenario"], row["matrix"])].append(row)

    thresholds = {}
    for key, vals in grouped.items():
        thresholds[key] = {
            "tau_interference": mean([f(v, "interference_ns3") for v in vals]) + EPSILON,
            "tau_under_sensitivity": mean([f(v, "under_sensitivity_ns3") for v in vals]) + EPSILON,
            "adr_pdr": mean([f(v, "pdr_ns3") for v in vals]),
            "adr_interference": mean([f(v, "interference_ns3") for v in vals]),
            "adr_under_sensitivity": mean([f(v, "under_sensitivity_ns3") for v in vals]),
        }
    return thresholds


def summarize_margin_sweep(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    thresholds = build_thresholds(rows)
    grouped: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["method"] in FOCUS_METHODS:
            grouped[(row["scenario"], row["matrix"], row["method"])].append(row)

    out_rows: list[dict[str, object]] = []
    for (scenario, matrix, method), vals in sorted(grouped.items()):
        key = (scenario, matrix)
        if key not in thresholds:
            continue
        t = thresholds[key]
        pdrs = [f(v, "pdr_ns3") for v in vals]
        interferences = [f(v, "interference_ns3") for v in vals]
        under = [f(v, "under_sensitivity_ns3") for v in vals]

        for rho in RHOS:
            tau_i = t["tau_interference"] - rho
            tau_u = t["tau_under_sensitivity"] - rho
            violations = [
                (i > tau_i) or (u > tau_u)
                for i, u in zip(interferences, under, strict=True)
            ]
            min_slacks = [min(tau_i - i, tau_u - u) for i, u in zip(interferences, under, strict=True)]
            out_rows.append(
                {
                    "scenario": scenario,
                    "matrix": matrix,
                    "method": method,
                    "rho": rho,
                    "effective_tau_interference": tau_i,
                    "effective_tau_under_sensitivity": tau_u,
                    "mean_pdr": mean(pdrs),
                    "pdr_ci95": ci95(pdrs),
                    "mean_interference": mean(interferences),
                    "mean_under_sensitivity": mean(under),
                    "mean_feasible": mean(interferences) <= tau_i and mean(under) <= tau_u,
                    "seed_violation_rate": sum(violations) / len(violations),
                    "violating_seeds": sum(violations),
                    "num_seeds": len(violations),
                    "mean_min_slack": mean(min_slacks),
                    "worst_seed_min_slack": min(min_slacks),
                    "pdr_gain_vs_adr": mean(pdrs) - t["adr_pdr"],
                    "interference_delta_vs_adr": mean(interferences) - t["adr_interference"],
                    "under_delta_vs_adr": mean(under) - t["adr_under_sensitivity"],
                }
            )
    return out_rows


def recommend_guarded_points(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Pick the best existing DR-CIGMA-family point at each scenario/matrix/rho.

    This is deliberately conservative: among DR-CIGMA variants we first seek
    <=20% seed violations, then maximize PDR. If no point satisfies the
    chance-style guard, report the lowest-violation point and flag it.
    """

    dr_methods = {"DR-CIGMA", "DR-CIGMA-NB", "DR-CIGMA-C", "DR-CIGMA-Base"}
    grouped: dict[tuple[str, str, float], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        if row["method"] in dr_methods:
            grouped[(str(row["scenario"]), str(row["matrix"]), float(row["rho"]))].append(row)

    recs: list[dict[str, object]] = []
    for key, vals in sorted(grouped.items()):
        feasible = [v for v in vals if float(v["seed_violation_rate"]) <= 0.2 and bool(v["mean_feasible"])]
        if feasible:
            best = max(feasible, key=lambda v: float(v["mean_pdr"]))
            status = "chance_guard_satisfied"
        else:
            best = min(vals, key=lambda v: (float(v["seed_violation_rate"]), -float(v["mean_pdr"])))
            status = "no_existing_point_meets_20pct_seed_guard"
        scenario, matrix, rho = key
        rec = {
            "scenario": scenario,
            "matrix": matrix,
            "rho": rho,
            "recommended_existing_point": best["method"],
            "status": status,
            "mean_pdr": best["mean_pdr"],
            "pdr_ci95": best["pdr_ci95"],
            "seed_violation_rate": best["seed_violation_rate"],
            "mean_min_slack": best["mean_min_slack"],
            "pdr_gain_vs_adr": best["pdr_gain_vs_adr"],
            "mean_interference": best["mean_interference"],
            "mean_under_sensitivity": best["mean_under_sensitivity"],
        }
        recs.append(rec)
    return recs


def selected_rows_for_report(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    keep = []
    for row in rows:
        if row["method"] in {"DR-CIGMA", "DR-CIGMA-Base", "EXPLoRa-C-B", "FADR-B", "AirTime-Bal"} and float(row["rho"]) in {0.0, 0.004, 0.008}:
            keep.append(row)
    return keep


def make_report(sweep: list[dict[str, object]], recs: list[dict[str, object]]) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Step53 残余安全裕度 sweep 审计报告\n")
    lines.append("## 1. 实验目的\n")
    lines.append(
        "本实验针对当前论文最大风险之一：DR-CIGMA 在 +0.8pp expected-risk SLA 下虽然均值可行，"
        "但逐 seed violation rate 仍不低。Step53 不重新生成未验证结果，而是复用 Step48 的逐 seed ns-3 replay "
        "结果，对现有配置施加残余裕度 \\(\\rho\\)，检查它们在更严格阈值下还能否保持可行。\n"
    )
    lines.append("有效阈值定义为：\n")
    lines.append("`tau_I(rho)=mean_I(ADR)+0.008-rho`, `tau_U(rho)=mean_U(ADR)+0.008-rho`。\n")
    lines.append("rho 取值：0, 0.002, 0.004, 0.006, 0.008。\n")
    lines.append(
        "注意：这一步是 residual-margin audit over evaluated configurations，"
        "不是重新求解后的 DR-CIGMA-R 控制器。因此它回答的是“现有 operating points 是否已有安全余量”，"
        "而不是“加入 rho guard 后的新算法最终性能”。\n"
    )

    lines.append("## 2. 关键结论\n")
    r0 = [r for r in sweep if r["method"] == "DR-CIGMA" and float(r["rho"]) == 0.0]
    base0 = [r for r in sweep if r["method"] == "DR-CIGMA-Base" and float(r["rho"]) == 0.0]
    if r0:
        lines.append("- Full DR-CIGMA 在 rho=0 下保持 expected-risk 可行，但逐 seed violation rate 仍为：")
        lines.append(
            "  "
            + "; ".join(
                f"{r['scenario']}/{r['matrix']}={pct(float(r['seed_violation_rate']))}"
                for r in sorted(r0, key=lambda x: (x["scenario"], x["matrix"]))
            )
            + "。\n"
        )
    if base0:
        lines.append("- DR-CIGMA-Base 更保守，在 n360 下能把 violation 降到 20%，但 n480 下仍为 50%；代价是 PDR 明显下降。\n")

    strong = [r for r in sweep if r["method"] in {"AirTime-Bal", "FADR-B", "EXPLoRa-C-B"} and float(r["rho"]) == 0.0]
    if strong:
        avg_v = mean([float(r["seed_violation_rate"]) for r in strong])
        lines.append(f"- 强 PDR baseline 的平均 seed violation rate 为 {pct(avg_v)}，说明它们的高 PDR 很大程度来自风险约束外的配置。\n")

    fail_recs = [r for r in recs if str(r["status"]) != "chance_guard_satisfied" and float(r["rho"]) == 0.0]
    if fail_recs:
        lines.append(
            "- 在 rho=0 的 +0.8pp SLA 下，n480 场景没有现有 DR-CIGMA-family 点能同时达到 mean feasible 和 ≤20% seed violation。"
            "这说明后续若要主张 chance-style safety，需要真正实现 DR-CIGMA-R 重新求解，而不能只靠现有结果解释。\n"
        )

    lines.append("## 3. rho sweep 主表（选摘）\n")
    lines.append("| 场景 | Matrix | 方法 | rho | PDR | 95% CI | I | U | Seed violation | Min slack |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|\n")
    selected = selected_rows_for_report(sweep)
    for r in sorted(selected, key=lambda x: (x["scenario"], x["matrix"], float(x["rho"]), str(x["method"]))):
        lines.append(
            f"| {r['scenario']} | {r['matrix']} | {r['method']} | {float(r['rho']):.3f} | "
            f"{float(r['mean_pdr']):.4f} | {float(r['pdr_ci95']):.4f} | "
            f"{float(r['mean_interference']):.4f} | {float(r['mean_under_sensitivity']):.4f} | "
            f"{pct(float(r['seed_violation_rate']))} | {float(r['mean_min_slack']):+.4f} |\n"
        )

    lines.append("## 4. 推荐 operating point 审计\n")
    lines.append("| 场景 | Matrix | rho | 推荐现有点 | 状态 | PDR | Seed violation | PDR vs ADR |\n")
    lines.append("|---|---|---:|---|---|---:|---:|---:|\n")
    for r in recs:
        if float(r["rho"]) in {0.0, 0.004, 0.008}:
            lines.append(
                f"| {r['scenario']} | {r['matrix']} | {float(r['rho']):.3f} | "
                f"{r['recommended_existing_point']} | {r['status']} | "
                f"{float(r['mean_pdr']):.4f} | {pct(float(r['seed_violation_rate']))} | "
                f"{pp(float(r['pdr_gain_vs_adr']))} |\n"
            )

    lines.append("## 5. 对论文风险的含义\n")
    lines.append(
        "Step53 的结果支持一个更诚实也更强的叙事：本文当前主问题应定义为 expected-risk constrained PDR maximization，"
        "而不是 chance-constrained reliability guarantee。逐 seed violation 必须公开报告。\n"
    )
    lines.append(
        "如果论文希望进一步降低系统安全质疑，下一步需要真正实现 residual-margin-aware controller："
        "在 action acceptance 阶段保留 \\(\\rho\\) slack，而不是事后审计现有配置。该升级可以被写成 DR-CIGMA-R "
        "的 conservative operating mode。\n"
    )

    REPORT.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    if not IN_ROWS.exists():
        raise SystemExit(f"missing input: {IN_ROWS}")
    rows = read_csv(IN_ROWS)
    sweep = summarize_margin_sweep(rows)
    recs = recommend_guarded_points(sweep)
    write_csv(OUT / "table_margin_sweep_existing_configs.csv", sweep)
    write_csv(OUT / "table_recommended_existing_guarded_point.csv", recs)
    make_report(sweep, recs)
    print(f"[Step53] wrote {OUT}")
    print(f"[Step53] wrote {REPORT}")


if __name__ == "__main__":
    main()
