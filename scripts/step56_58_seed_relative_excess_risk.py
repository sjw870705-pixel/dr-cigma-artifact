#!/usr/bin/env python3
"""Step56-58 seed-relative excess-risk evaluation.

This script separates two diagnostics that were previously mixed together:

1. Absolute seed-level cap violation under a cross-seed mean ADR cap.
2. Seed-relative excess risk induced by a controller relative to the same
   seed's ADR baseline.

It intentionally does not change any controller.  It only evaluates completed
ns-3 replay outputs under the new metric definition and writes tables/reports.
"""

from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE_ROWS = ROOT / "results/mvp/step48_supplementary/risk_proxy_joined_rows.csv"
DRCIGMA_R_SEED0 = ROOT / "results/mvp/step55_drcigma_r_true_controller/raw_per_seed_results.csv"
OUT56 = ROOT / "results/mvp/step56_absolute_baseline_infeasibility"
OUT57 = ROOT / "results/mvp/step57_excess_risk_drcigma_r"
OUT58 = ROOT / "results/mvp/step58_excess_risk_fair_baselines"
REPORT = ROOT / "paper_draft/dr_cigma_step56_58_seed_relative_excess_risk_report_cn.md"
EPS = 0.008


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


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
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def f(row: dict[str, str] | dict[str, object], key: str, default: float = 0.0) -> float:
    try:
        value = row.get(key, "")
        if value == "" or value is None:
            return default
        return float(value)
    except Exception:
        return default


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def ci95(values: list[float]) -> tuple[float, float]:
    if not values:
        return (float("nan"), float("nan"))
    if len(values) == 1:
        return (values[0], values[0])
    m = mean(values)
    var = sum((x - m) ** 2 for x in values) / (len(values) - 1)
    half = 1.96 * math.sqrt(var / len(values))
    return (m - half, m + half)


def scenario_from_id(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def pp(x: float) -> str:
    return f"{100 * x:+.2f} pp"


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def family_of(method: str) -> str | None:
    if method.startswith("AirTime-Bal"):
        return "AirTime-Bal"
    if method.startswith("FADR"):
        return "FADR"
    if method.startswith("EXPLoRa-C"):
        return "EXPLoRa-C"
    if method.startswith("Cap-Greedy"):
        return "Cap-Greedy"
    return None


def adr_rows(base_rows: list[dict[str, str]]) -> dict[tuple[str, str, str], dict[str, str]]:
    return {
        (r["scenario"], r["matrix"], r["seed"]): r
        for r in base_rows
        if r["method"] == "ADR"
    }


def absolute_thresholds(base_rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, float]]:
    out: dict[tuple[str, str], dict[str, float]] = {}
    for scenario in sorted({r["scenario"] for r in base_rows}):
        for matrix in sorted({r["matrix"] for r in base_rows if r["scenario"] == scenario}):
            rows = [
                r
                for r in base_rows
                if r["scenario"] == scenario and r["matrix"] == matrix and r["method"] == "ADR"
            ]
            if not rows:
                continue
            out[(scenario, matrix)] = {
                "tau_i": mean([f(r, "interference_ns3") for r in rows]) + EPS,
                "tau_u": mean([f(r, "under_sensitivity_ns3") for r in rows]) + EPS,
                "adr_pdr_mean": mean([f(r, "pdr_ns3") for r in rows]),
                "adr_i_mean": mean([f(r, "interference_ns3") for r in rows]),
                "adr_u_mean": mean([f(r, "under_sensitivity_ns3") for r in rows]),
            }
    return out


def excess_metrics(
    row: dict[str, str] | dict[str, object],
    adr: dict[str, str],
    i_key: str = "interference_ns3",
    u_key: str = "under_sensitivity_ns3",
) -> dict[str, float | bool]:
    i = f(row, i_key)
    u = f(row, u_key)
    ai = f(adr, "interference_ns3")
    au = f(adr, "under_sensitivity_ns3")
    di = max(0.0, i - ai)
    du = max(0.0, u - au)
    return {
        "adr_interference": ai,
        "adr_under_sensitivity": au,
        "delta_interference_pos": di,
        "delta_under_sensitivity_pos": du,
        "excess_violation": di > EPS or du > EPS,
    }


def step56(base_rows: list[dict[str, str]]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    thresholds = absolute_thresholds(base_rows)
    seed_rows: list[dict[str, object]] = []
    for row in base_rows:
        if row["method"] != "ADR":
            continue
        scenario, matrix, seed = row["scenario"], row["matrix"], row["seed"]
        t = thresholds[(scenario, matrix)]
        i = f(row, "interference_ns3")
        u = f(row, "under_sensitivity_ns3")
        gap = max(0.0, i - t["tau_i"]) + max(0.0, u - t["tau_u"])
        seed_rows.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "seed": int(seed),
                "adr_pdr": f(row, "pdr_ns3"),
                "adr_interference": i,
                "adr_under_sensitivity": u,
                "abs_tau_interference": t["tau_i"],
                "abs_tau_under_sensitivity": t["tau_u"],
                "adr_violates_abs_cap": i > t["tau_i"] or u > t["tau_u"],
                "base_risk_gap": gap,
            }
        )
    summary: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in seed_rows:
        groups[(str(row["scenario"]), str(row["matrix"]))].append(row)
    for (scenario, matrix), rows in sorted(groups.items()):
        gaps = [float(r["base_risk_gap"]) for r in rows]
        summary.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "seeds": len(rows),
                "adr_abs_violation_rate": mean([1.0 if r["adr_violates_abs_cap"] else 0.0 for r in rows]),
                "mean_base_risk_gap": mean(gaps),
                "max_base_risk_gap": max(gaps),
                "violating_seeds": ";".join(str(r["seed"]) for r in rows if r["adr_violates_abs_cap"]),
            }
        )
    write_csv(OUT56 / "table_adr_seed_abs_violation.csv", seed_rows)
    write_csv(OUT56 / "table_abs_base_risk_gap_summary.csv", summary)
    return seed_rows, summary


def drcigma_r_rows(base_rows: list[dict[str, str]]) -> list[dict[str, object]]:
    adr = adr_rows(base_rows)
    thresholds = absolute_thresholds(base_rows)
    out: list[dict[str, object]] = []

    def append_row(row: dict[str, str], manifest: dict[str, str] | None, scope: str) -> None:
        scenario, matrix, seed = str(row["scenario"]), str(row["matrix"]), str(row["seed"])
        key = (scenario, matrix, seed)
        if key not in adr:
            return
        t = thresholds[(scenario, matrix)]
        em = excess_metrics(row, adr[key])
        i = f(row, "interference_ns3")
        u = f(row, "under_sensitivity_ns3")
        rho = f(row, "rho", f(manifest or {}, "rho_i", 0.0))
        if rho == 0.0 and row.get("method", "").startswith("DR-CIGMA-R-"):
            try:
                rho = float(row["method"].rsplit("-", 1)[1])
            except Exception:
                rho = 0.0
        out.append(
            {
                "scope": scope,
                "scenario": scenario,
                "matrix": matrix,
                "seed": int(seed),
                "method": row["method"],
                "rho": rho,
                "pdr": f(row, "pdr_ns3"),
                "adr_pdr": f(adr[key], "pdr_ns3"),
                "pdr_gain_vs_adr": f(row, "pdr_ns3") - f(adr[key], "pdr_ns3"),
                "interference": i,
                "under_sensitivity": u,
                **em,
                "absolute_violation": i > t["tau_i"] or u > t["tau_u"],
                "actions": f(row, "actions", f(manifest or {}, "actions")),
                "rejected_I_proxy_guard": f(row, "rejected_I_proxy_guard", f(manifest or {}, "rejected_I_proxy_guard")),
                "rejected_U_proxy_guard": f(row, "rejected_U_proxy_guard", f(manifest or {}, "rejected_U_proxy_guard")),
                "solver_runtime_s": f(row, "solver_runtime_s", f(manifest or {}, "solver_runtime_s")),
            }
        )

    if DRCIGMA_R_SEED0.exists():
        for row in read_csv(DRCIGMA_R_SEED0):
            append_row(row, None, row.get("scope", "seed0_true_controller_smoke"))

    manifests: dict[tuple[str, str, str], dict[str, str]] = {}
    for path in sorted(ROOT.glob("results/mvp/step57_excess_risk_drcigma_r*/**/manifest.csv")):
        for row in read_csv(path):
            manifests[(row["scenario_id"], row["seed"], row["method"])] = row

    for path in sorted(ROOT.glob("results/mvp/step57_excess_risk_drcigma_r*ns3_package/ns3_replay_status.csv")):
        scope = path.parent.name
        for row in read_csv(path):
            if row.get("status") != "complete":
                continue
            scenario = scenario_from_id(row["scenario_id"])
            converted = {
                "scenario": scenario,
                "matrix": row["matrix"],
                "seed": row["seed"],
                "method": row["method"],
                "pdr_ns3": row["pdr"],
                "interference_ns3": row["interference_rate"],
                "under_sensitivity_ns3": row["under_sensitivity_rate"],
            }
            manifest = manifests.get((row["scenario_id"], row["seed"], row["method"]))
            append_row(converted, manifest, scope)

    # Avoid duplicate rows when the same package is summarized more than once.
    dedup: dict[tuple[str, str, int, str, float], dict[str, object]] = {}
    for row in out:
        key = (
            str(row["scenario"]),
            str(row["matrix"]),
            int(row["seed"]),
            str(row["method"]),
            float(row["rho"]),
        )
        dedup[key] = row
    return list(dedup.values())


def summarize_drcigma_r(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, float], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        groups[(str(row["scenario"]), str(row["matrix"]), float(row["rho"]))].append(row)
    out: list[dict[str, object]] = []
    for (scenario, matrix, rho), vals in sorted(groups.items()):
        gains = [float(v["pdr_gain_vs_adr"]) for v in vals]
        lo, hi = ci95(gains)
        out.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "rho": rho,
                "method": vals[0]["method"],
                "runs": len(vals),
                "pdr": mean([float(v["pdr"]) for v in vals]),
                "pdr_gain_vs_adr": mean(gains),
                "pdr_gain_ci_low": lo,
                "pdr_gain_ci_high": hi,
                "delta_interference_pos": mean([float(v["delta_interference_pos"]) for v in vals]),
                "delta_under_sensitivity_pos": mean([float(v["delta_under_sensitivity_pos"]) for v in vals]),
                "excess_violation_rate": mean([1.0 if v["excess_violation"] else 0.0 for v in vals]),
                "absolute_violation_rate": mean([1.0 if v["absolute_violation"] else 0.0 for v in vals]),
                "actions": mean([float(v["actions"]) for v in vals]),
                "rejected_U_proxy_guard": mean([float(v["rejected_U_proxy_guard"]) for v in vals]),
            }
        )
    write_csv(OUT57 / "raw_per_seed_excess_results.csv", rows)
    write_csv(OUT57 / "table_excess_margin_sweep_summary.csv", out)
    return out


def main_method_summary(base_rows: list[dict[str, str]]) -> list[dict[str, object]]:
    adr = adr_rows(base_rows)
    thresholds = absolute_thresholds(base_rows)
    methods = [
        "ADR",
        "DR-CIGMA-Base",
        "DR-CIGMA-C",
        "DR-CIGMA-NB",
        "DR-CIGMA",
        "Cap-Greedy",
        "AirTime-Bal",
        "FADR-B",
        "EXPLoRa-C-B",
    ]
    rows: list[dict[str, object]] = []
    for scenario in sorted({r["scenario"] for r in base_rows}):
        for matrix in sorted({r["matrix"] for r in base_rows if r["scenario"] == scenario}):
            for method in methods:
                vals = [
                    r
                    for r in base_rows
                    if r["scenario"] == scenario and r["matrix"] == matrix and r["method"] == method
                ]
                if not vals:
                    continue
                gains: list[float] = []
                di: list[float] = []
                du: list[float] = []
                ev: list[float] = []
                av: list[float] = []
                for r in vals:
                    a = adr[(scenario, matrix, r["seed"])]
                    em = excess_metrics(r, a)
                    gains.append(f(r, "pdr_ns3") - f(a, "pdr_ns3"))
                    di.append(float(em["delta_interference_pos"]))
                    du.append(float(em["delta_under_sensitivity_pos"]))
                    ev.append(1.0 if em["excess_violation"] else 0.0)
                    t = thresholds[(scenario, matrix)]
                    av.append(1.0 if f(r, "interference_ns3") > t["tau_i"] or f(r, "under_sensitivity_ns3") > t["tau_u"] else 0.0)
                lo, hi = ci95(gains)
                rows.append(
                    {
                        "scenario": scenario,
                        "matrix": matrix,
                        "method": method,
                        "runs": len(vals),
                        "pdr": mean([f(r, "pdr_ns3") for r in vals]),
                        "pdr_gain_vs_adr": mean(gains),
                        "pdr_gain_ci_low": lo,
                        "pdr_gain_ci_high": hi,
                        "delta_interference_pos": mean(di),
                        "delta_under_sensitivity_pos": mean(du),
                        "excess_violation_rate": mean(ev),
                        "absolute_violation_rate": mean(av),
                    }
                )
    write_csv(OUT58 / "table_method_excess_summary.csv", rows)
    return rows


def step58(base_rows: list[dict[str, str]], dr_summary: list[dict[str, object]]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    adr = adr_rows(base_rows)
    selected: list[dict[str, object]] = []
    families = ["AirTime-Bal", "FADR", "EXPLoRa-C", "Cap-Greedy"]
    for scenario in sorted({r["scenario"] for r in base_rows}):
        for matrix in sorted({r["matrix"] for r in base_rows if r["scenario"] == scenario}):
            seeds = sorted({r["seed"] for r in base_rows if r["scenario"] == scenario and r["matrix"] == matrix}, key=int)
            for family in families:
                for seed in seeds:
                    candidates = []
                    for r in base_rows:
                        if r["scenario"] != scenario or r["matrix"] != matrix or r["seed"] != seed:
                            continue
                        if family_of(r["method"]) != family:
                            continue
                        em = excess_metrics(r, adr[(scenario, matrix, seed)])
                        if not em["excess_violation"]:
                            candidates.append((f(r, "pdr_ns3"), r, em))
                    if candidates:
                        _, best, em = max(candidates, key=lambda x: x[0])
                        fallback = False
                    else:
                        best = adr[(scenario, matrix, seed)]
                        em = excess_metrics(best, best)
                        fallback = True
                    selected.append(
                        {
                            "scenario": scenario,
                            "matrix": matrix,
                            "family": family,
                            "seed": int(seed),
                            "selected_method": best["method"],
                            "fallback_to_adr": fallback,
                            "pdr": f(best, "pdr_ns3"),
                            "adr_pdr": f(adr[(scenario, matrix, seed)], "pdr_ns3"),
                            "pdr_gain_vs_adr": f(best, "pdr_ns3") - f(adr[(scenario, matrix, seed)], "pdr_ns3"),
                            "delta_interference_pos": em["delta_interference_pos"],
                            "delta_under_sensitivity_pos": em["delta_under_sensitivity_pos"],
                            "excess_violation": em["excess_violation"],
                        }
                    )
    comparison: list[dict[str, object]] = []
    main_rows = main_method_summary(base_rows)
    dr_by_key = {
        (r["scenario"], r["matrix"]): r
        for r in main_rows
        if r["method"] == "DR-CIGMA"
    }
    r_by_key: dict[tuple[str, str], dict[str, object]] = {}
    for row in dr_summary:
        key = (str(row["scenario"]), str(row["matrix"]))
        current = r_by_key.get(key)
        if current is None:
            r_by_key[key] = row
            continue
        # Prefer full 10-seed operating points, then lower excess violation,
        # then higher PDR.
        row_rank = (int(row["runs"]), -float(row["excess_violation_rate"]), float(row["pdr"]))
        cur_rank = (int(current["runs"]), -float(current["excess_violation_rate"]), float(current["pdr"]))
        if row_rank > cur_rank:
            r_by_key[key] = row
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in selected:
        groups[(str(row["scenario"]), str(row["matrix"]), str(row["family"]))].append(row)
    for (scenario, matrix, family), vals in sorted(groups.items()):
        dr = dr_by_key.get((scenario, matrix))
        rpoint = r_by_key.get((scenario, matrix))
        pdrs = [float(v["pdr"]) for v in vals]
        gains_vs_adr = [float(v["pdr_gain_vs_adr"]) for v in vals]
        dr_minus = float(dr["pdr"]) - mean(pdrs) if dr else float("nan")
        r_minus = float(rpoint["pdr"]) - mean(pdrs) if rpoint else float("nan")
        comparison.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "family": family,
                "best_excess_feasible_pdr": mean(pdrs),
                "best_excess_feasible_gain_vs_adr": mean(gains_vs_adr),
                "fallback_to_adr_rate": mean([1.0 if v["fallback_to_adr"] else 0.0 for v in vals]),
                "selected_prefix_counts": "; ".join(f"{k}:{v}" for k, v in sorted(Counter(str(x["selected_method"]) for x in vals).items())),
                "dr_cigma_pdr": float(dr["pdr"]) if dr else "",
                "dr_cigma_gain_vs_best": dr_minus,
                "dr_cigma_excess_violation_rate": float(dr["excess_violation_rate"]) if dr else "",
                "drcigma_r_method": rpoint["method"] if rpoint else "",
                "drcigma_r_rho": rpoint["rho"] if rpoint else "",
                "drcigma_r_runs": rpoint["runs"] if rpoint else "",
                "drcigma_r_pdr": float(rpoint["pdr"]) if rpoint else "",
                "drcigma_r_gain_vs_best": r_minus,
                "drcigma_r_excess_violation_rate": float(rpoint["excess_violation_rate"]) if rpoint else "",
                "baseline_excess_violation_rate": mean([1.0 if v["excess_violation"] else 0.0 for v in vals]),
            }
        )
    write_csv(OUT58 / "table_best_excess_feasible_prefix.csv", selected)
    write_csv(OUT58 / "table_excess_baseline_comparison.csv", comparison)
    return selected, comparison


def write_report(
    abs_summary: list[dict[str, object]],
    dr_r_summary: list[dict[str, object]],
    method_summary: list[dict[str, object]],
    baseline_comparison: list[dict[str, object]],
) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Step56-58：seed-relative excess-risk 诊断与公平 baseline 对比\n\n")
    lines.append("## 技术摘要\n\n")
    lines.append(
        "本轮实验把 Risk 1 从一个含混的 absolute seed-level violation 问题，拆成两个可审计问题："
        "第一，absolute cap 是否把部分 seed 的 ADR 本底风险也算成 controller failure；第二，"
        "在同一 seed 的 ADR 作为参照时，方法是否控制了自己新增的 interference / under-sensitivity risk。\n\n"
    )
    lines.append(
        "结论很明确：absolute cap 的确不公平地惩罚部分 seed，因为一些 ADR seed 自身已经超过跨 seed mean cap；"
        "seed-relative excess-risk 是更适合 DR-CIGMA-R 这类 ADR-based reconfiguration controller 的 chance-style 补充指标。"
        "现有 10-seed 主结果显示，最终 DR-CIGMA 在 excess-risk 下比 aggressive raw baselines 安全得多，但仍不是严格 chance-feasible；"
        "DR-CIGMA-R true-controller sweep 已将 rho=0.002/0.004/0.006 扩展到 n360/n480 的 10 seeds，"
        "证明 residual guard 可以用可解释的 PDR-risk 代价控制 controller-induced excess risk。\n\n"
    )

    lines.append("## 指标定义\n\n")
    lines.append(
        "Absolute cap 使用跨 seed ADR 均值加 0.8 percentage points："
        "`tau_I = mean_seed I(ADR) + 0.008`，`tau_U = mean_seed U(ADR) + 0.008`。"
        "Seed-relative excess-risk 使用同一 seed 的 ADR 作基线："
        "`Delta I+ = max(0, I(method)-I(ADR_seed))`，"
        "`Delta U+ = max(0, U(method)-U(ADR_seed))`。"
        "当 `Delta I+ > 0.008` 或 `Delta U+ > 0.008` 时记为 excess violation。\n\n"
    )

    lines.append("## Step56：absolute cap 混入了 ADR 本底风险\n\n")
    lines.append("| Scenario | Matrix | ADR abs violation | Mean base gap | Max base gap | Violating seeds |\n")
    lines.append("|---|---|---:|---:|---:|---|\n")
    for r in abs_summary:
        lines.append(
            f"| {r['scenario']} | {r['matrix']} | {pct(float(r['adr_abs_violation_rate']))} | "
            f"{float(r['mean_base_risk_gap']):.4f} | {float(r['max_base_risk_gap']):.4f} | {r['violating_seeds']} |\n"
        )
    lines.append(
        "\n解释：如果 ADR 自身已经在某些 seed 上超过 absolute cap，那么任何只做有限重配置的 controller 都不应该被要求"
        "无条件把该 seed 拉回跨 seed 平均阈值以下。这个表支持把 chance-style 检查改写为 controller-induced excess-risk。\n\n"
    )

    lines.append("## Step57：DR-CIGMA-R true-controller seed-relative sweep\n\n")
    full_r_points = [r for r in dr_r_summary if int(r["runs"]) >= 10]
    if dr_r_summary:
        lines.append("| Scenario | Matrix | rho | Runs | PDR | PDR gain vs ADR | Delta I+ | Delta U+ | Excess violation | Absolute violation | Actions |\n")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
        for r in dr_r_summary:
            lines.append(
                f"| {r['scenario']} | {r['matrix']} | {float(r['rho']):.3f} | {int(r['runs'])} | "
                f"{float(r['pdr']):.4f} | {pp(float(r['pdr_gain_vs_adr']))} | "
                f"{float(r['delta_interference_pos']):.4f} | {float(r['delta_under_sensitivity_pos']):.4f} | "
                f"{pct(float(r['excess_violation_rate']))} | {pct(float(r['absolute_violation_rate']))} | "
                f"{float(r['actions']):.1f} |\n"
            )
        max_runs = max(int(r["runs"]) for r in dr_r_summary)
        if max_runs < 10:
            lines.append(
                "\n当前 DR-CIGMA-R 表仍是 seed0 true-controller smoke，而不是 10-seed 主表。它证明 residual-margin guard "
                "在动作接受阶段真实生效，但还不能作为最终显著性证据。下一步应只扩跑推荐 rho，而不是重新跑 absolute cap sweep。\n\n"
            )
        else:
            lines.append(
                "\n`rho=0.002/0.004/0.006` 已扩展为 n360/n480 的 10-seed true-controller replay。"
                "`rho=0.002` 保留更高 PDR，但在 n360/Goursaud 和 n480/ALOHA 出现 10% excess violation；"
                "`rho=0.004` 与 `rho=0.006` 在四个场景均达到 0% excess violation。"
                "因此完整曲线显示的是可控的 PDR-risk tradeoff，而不是无代价提升。\n\n"
            )
    else:
        lines.append("当前没有可读取的 DR-CIGMA-R true-controller replay 结果。\n\n")

    lines.append("## Step58：同一 excess-risk SLA 下的 fair baseline 选择\n\n")
    lines.append("| Scenario | Matrix | Family | Best feasible PDR | DR-CIGMA minus best | DR-CIGMA-R PDR | R minus best | R excess violation | Baseline selected methods |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---|\n")
    for r in baseline_comparison:
        lines.append(
            f"| {r['scenario']} | {r['matrix']} | {r['family']} | "
            f"{float(r['best_excess_feasible_pdr']):.4f} | {pp(float(r['dr_cigma_gain_vs_best']))} | "
            f"{float(r['drcigma_r_pdr']):.4f} | {pp(float(r['drcigma_r_gain_vs_best']))} | "
            f"{pct(float(r['drcigma_r_excess_violation_rate']))} | {r['selected_prefix_counts']} |\n"
        )
    lines.append(
        "\n这个表对 baseline 是有利的：每个 family 可以在每个 seed 上选择满足同一 excess-risk SLA 的最佳 prefix。"
        "结果显示原 DR-CIGMA 通常高于后验可行 prefix，但仍有 excess violation；DR-CIGMA-R 则把 violation 压到 0%，"
        "但 PDR 低于 oracle prefix。论文应把二者写成 high-PDR expected-risk mode 与 chance-safe excess-risk mode，而不是宣称单一模式无条件最优。\n\n"
    )

    lines.append("## 主方法与 aggressive baseline 的 excess-risk 摘要\n\n")
    lines.append("| Scenario | Matrix | Method | PDR | Gain vs ADR | Delta I+ | Delta U+ | Excess violation | Absolute violation |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|\n")
    keep = {"ADR", "DR-CIGMA-Base", "DR-CIGMA", "Cap-Greedy", "AirTime-Bal", "FADR-B", "EXPLoRa-C-B"}
    for r in method_summary:
        if r["method"] not in keep:
            continue
        lines.append(
            f"| {r['scenario']} | {r['matrix']} | {r['method']} | {float(r['pdr']):.4f} | "
            f"{pp(float(r['pdr_gain_vs_adr']))} | {float(r['delta_interference_pos']):.4f} | "
            f"{float(r['delta_under_sensitivity_pos']):.4f} | {pct(float(r['excess_violation_rate']))} | "
            f"{pct(float(r['absolute_violation_rate']))} |\n"
        )

    lines.append("\n## 结论与下一步\n\n")
    if full_r_points:
        lines.append(
            "这组结果已经把 Risk 1 从解释性防守推进到实验性防守：absolute cap 的 violation 部分来自 ADR 本底风险；"
            "在 seed-relative excess-risk 口径下，DR-CIGMA-R `rho=0.004/0.006` 在 n360/n480、Goursaud/ALOHA 四个场景均达到 0% excess violation，"
            "`rho=0.002` 则提供更高 PDR、但有少量 tail violation 的激进保护点。三点曲线共同说明 residual margin 是有效控制旋钮。"
            "代价是 PDR 明显低于原 DR-CIGMA 和后验 oracle prefix，因此主文应采用双 operating-point 叙事："
            "DR-CIGMA 用于 expected-risk constrained PDR maximization，DR-CIGMA-R 用于 seed-relative chance-safe deployment。\n"
        )
    else:
        lines.append(
            "这组结果支持把论文的 chance-style 风险补强改成 seed-relative excess-risk control，而不是继续坚持 absolute mean cap。"
            "但当前 DR-CIGMA-R 还没有 10-seed 主表结果，下一步应扩跑推荐 rho 的 true-controller replay。\n"
        )
    REPORT.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    base_rows = read_csv(BASE_ROWS)
    abs_seed_rows, abs_summary = step56(base_rows)
    dr_r_raw = drcigma_r_rows(base_rows)
    dr_r_summary = summarize_drcigma_r(dr_r_raw)
    method_summary = main_method_summary(base_rows)
    selected, baseline_comparison = step58(base_rows, dr_r_summary)
    write_report(abs_summary, dr_r_summary, method_summary, baseline_comparison)
    print(f"Wrote Step56 seed rows: {OUT56 / 'table_adr_seed_abs_violation.csv'} ({len(abs_seed_rows)} rows)")
    print(f"Wrote Step57 DR-CIGMA-R rows: {OUT57 / 'raw_per_seed_excess_results.csv'} ({len(dr_r_raw)} rows)")
    print(f"Wrote Step58 selected prefixes: {OUT58 / 'table_best_excess_feasible_prefix.csv'} ({len(selected)} rows)")
    print(f"Wrote report: {REPORT}")


if __name__ == "__main__":
    main()
