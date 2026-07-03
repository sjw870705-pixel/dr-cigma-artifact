#!/usr/bin/env python3
"""Summarize Step55 DR-CIGMA-R true-controller experiments."""

from __future__ import annotations

import csv
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "results/mvp/step55_drcigma_r_true_controller_seed0/manifest_seed0_sweep.csv"
NS3 = ROOT / "results/mvp/step55_drcigma_r_true_controller_seed0_ns3_package/ns3_replay_status.csv"
BASE = ROOT / "results/mvp/step48_supplementary/risk_proxy_joined_rows.csv"
OUT = ROOT / "results/mvp/step55_drcigma_r_true_controller"
REPORT = ROOT / "paper_draft/dr_cigma_step55_drcigma_r_true_controller_seed0_report_cn.md"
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


def f(row: dict[str, str], key: str, default: float = 0.0) -> float:
    try:
        value = row.get(key, "")
        if value == "":
            return default
        return float(value)
    except Exception:
        return default


def scenario_short(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def pp(x: float) -> str:
    return f"{100*x:+.2f} pp"


def pct(x: float) -> str:
    return f"{100*x:.1f}%"


def mean_thresholds(base_rows_all: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, float]]:
    out: dict[tuple[str, str], dict[str, float]] = {}
    for scenario in sorted({r["scenario"] for r in base_rows_all}):
        for matrix in sorted({r["matrix"] for r in base_rows_all if r["scenario"] == scenario}):
            adr = [
                r
                for r in base_rows_all
                if r["scenario"] == scenario and r["matrix"] == matrix and r["method"] == "ADR"
            ]
            if not adr:
                continue
            out[(scenario, matrix)] = {
                "tau_i": sum(f(r, "interference_ns3") for r in adr) / len(adr) + EPS,
                "tau_u": sum(f(r, "under_sensitivity_ns3") for r in adr) / len(adr) + EPS,
                "adr_pdr_mean": sum(f(r, "pdr_ns3") for r in adr) / len(adr),
                "adr_i_mean": sum(f(r, "interference_ns3") for r in adr) / len(adr),
                "adr_u_mean": sum(f(r, "under_sensitivity_ns3") for r in adr) / len(adr),
            }
    return out


def build_rows() -> tuple[list[dict[str, object]], dict[tuple[str, str, str], dict[str, str]]]:
    manifest_rows = {
        (r["scenario_id"], r["seed"], r["method"]): r
        for r in read_csv(MANIFEST)
    }
    base_all = read_csv(BASE)
    thresholds = mean_thresholds(base_all)
    base_rows = {
        (r["scenario"], r["matrix"], r["method"]): r
        for r in base_all
        if r["seed"] == "0" and r["method"] in {"ADR", "DR-CIGMA"}
    }
    out: list[dict[str, object]] = []
    for row in read_csv(NS3):
        key = (row["scenario_id"], row["seed"], row["method"])
        m = manifest_rows[key]
        scenario = scenario_short(row["scenario_id"])
        matrix = row["matrix"]
        dr = base_rows[(scenario, matrix, "DR-CIGMA")]
        t = thresholds[(scenario, matrix)]
        tau_i = t["tau_i"]
        tau_u = t["tau_u"]
        ns3_i = f(row, "interference_rate")
        ns3_u = f(row, "under_sensitivity_rate")
        pdr = f(row, "pdr")
        out.append(
            {
                "scope": "seed0_true_controller_smoke",
                "scenario_id": row["scenario_id"],
                "scenario": scenario,
                "seed": row["seed"],
                "matrix": matrix,
                "method": row["method"],
                "rho": f(m, "rho_i"),
                "pdr_ns3": pdr,
                "interference_ns3": ns3_i,
                "under_sensitivity_ns3": ns3_u,
                "tau_interference_ns3": tau_i,
                "tau_under_sensitivity_ns3": tau_u,
                "seed_violation": ns3_i > tau_i or ns3_u > tau_u,
                "pdr_gain_vs_adr": pdr - t["adr_pdr_mean"],
                "pdr_loss_vs_drcigma": f(dr, "pdr_ns3") - pdr,
                "interference_delta_vs_drcigma": ns3_i - f(dr, "interference_ns3"),
                "under_delta_vs_drcigma": ns3_u - f(dr, "under_sensitivity_ns3"),
                "actions": f(m, "actions"),
                "accepted_sf_actions": f(m, "sf_actions"),
                "rejected_I_proxy_guard": f(m, "rejected_I_proxy_guard"),
                "rejected_U_proxy_guard": f(m, "rejected_U_proxy_guard"),
                "rejected_I_budget_guard": f(m, "rejected_I_budget_guard"),
                "rejected_U_budget_guard": f(m, "rejected_U_budget_guard"),
                "initial_interference_proxy": f(m, "initial_interference_proxy"),
                "final_interference_proxy": f(m, "final_interference_proxy"),
                "initial_under_sensitivity_proxy": f(m, "initial_under_sensitivity_proxy"),
                "final_under_sensitivity_proxy": f(m, "final_under_sensitivity_proxy"),
                "hard_tau_interference_proxy": f(m, "hard_tau_interference_proxy"),
                "hard_tau_under_sensitivity_proxy": f(m, "hard_tau_under_sensitivity_proxy"),
                "proxy_mean_feasible": f(m, "proxy_mean_feasible"),
                "solver_runtime_s": f(m, "solver_runtime_s"),
            }
        )
    return out, base_rows


def summarize(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, float], list[dict[str, object]]] = {}
    for row in rows:
        groups.setdefault((str(row["scenario"]), str(row["matrix"]), float(row["rho"])), []).append(row)
    out = []
    for (scenario, matrix, rho), vals in sorted(groups.items()):
        out.append(
            {
                "scope": "seed0_true_controller_smoke",
                "scenario": scenario,
                "matrix": matrix,
                "rho": rho,
                "method": vals[0]["method"],
                "runs": len(vals),
                "pdr": sum(float(v["pdr_ns3"]) for v in vals) / len(vals),
                "interference": sum(float(v["interference_ns3"]) for v in vals) / len(vals),
                "under_sensitivity": sum(float(v["under_sensitivity_ns3"]) for v in vals) / len(vals),
                "seed_violation_rate": sum(1.0 for v in vals if bool(v["seed_violation"])) / len(vals),
                "actions": sum(float(v["actions"]) for v in vals) / len(vals),
                "rejected_U_proxy_guard": sum(float(v["rejected_U_proxy_guard"]) for v in vals) / len(vals),
                "pdr_gain_vs_adr": sum(float(v["pdr_gain_vs_adr"]) for v in vals) / len(vals),
                "pdr_loss_vs_drcigma": sum(float(v["pdr_loss_vs_drcigma"]) for v in vals) / len(vals),
                "under_delta_vs_drcigma": sum(float(v["under_delta_vs_drcigma"]) for v in vals) / len(vals),
            }
        )
    return out


def recommendations(summary: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in summary:
        groups.setdefault((str(row["scenario"]), str(row["matrix"])), []).append(row)
    out = []
    for (scenario, matrix), vals in sorted(groups.items()):
        feasible = [v for v in vals if float(v["seed_violation_rate"]) <= 0.0]
        if feasible:
            best = max(feasible, key=lambda v: (float(v["pdr"]), -float(v["rho"])))
            status = "feasible_seed0_point"
        else:
            best = max(vals, key=lambda v: (float(v["pdr"]), -float(v["rho"])))
            status = "no_seed0_point_meets_mean_sla"
        out.append(
            {
                "scope": "seed0_true_controller_smoke",
                "scenario": scenario,
                "matrix": matrix,
                "recommended_rho": best["rho"],
                "method": best["method"],
                "status": status,
                "pdr": best["pdr"],
                "seed_violation_rate": best["seed_violation_rate"],
                "pdr_loss_vs_drcigma": best["pdr_loss_vs_drcigma"],
                "under_delta_vs_drcigma": best["under_delta_vs_drcigma"],
                "actions": best["actions"],
            }
        )
    return out


def make_report(rows: list[dict[str, object]], summary: list[dict[str, object]], recs: list[dict[str, object]]) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Step55 DR-CIGMA-R 真控制器 seed0 实验报告\n\n")
    lines.append("## 1. 实验状态\n\n")
    lines.append(
        "本轮已经不是 Step53 的事后 audit，而是在 Step40/DR-CIGMA 的 action acceptance 路径中加入 residual-margin guard 后重新运行控制器。"
        "控制器内部使用 Step48 验证过的结构风险 proxy：interference 使用 weighted pressure，under-sensitivity 使用 margin_fail_3db。"
        "随后对生成的新配置重新运行 ns-3 replay。\n\n"
    )
    lines.append("当前完成范围：n360/n480，seed0，rho={0,0.002,0.004,0.006,0.008}，Goursaud/ALOHA 两种 matrix 的 ns-3 replay。\n\n")
    lines.append("注意：这是 true-controller seed0 smoke，不是 10-seed 主表。它能验证控制旋钮和外部 ns-3 趋势，但还不能证明 seed-level violation rate 已解决。\n\n")

    lines.append("## 2. ns-3 rho sweep\n\n")
    lines.append("| Scenario | Matrix | rho | PDR | I | U | Violation | Actions | U-guard rejects | PDR loss vs DR | U delta vs DR |\n")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in summary:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {float(row['rho']):.3f} | "
            f"{float(row['pdr']):.4f} | {float(row['interference']):.4f} | {float(row['under_sensitivity']):.4f} | "
            f"{pct(float(row['seed_violation_rate']))} | {float(row['actions']):.1f} | "
            f"{float(row['rejected_U_proxy_guard']):.1f} | {pp(float(row['pdr_loss_vs_drcigma']))} | "
            f"{pp(float(row['under_delta_vs_drcigma']))} |\n"
        )

    lines.append("\n## 3. 推荐 operating point（seed0 范围）\n\n")
    lines.append("| Scenario | Matrix | rho | PDR | Violation | PDR loss vs DR | U delta vs DR | Actions |\n")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|\n")
    for row in recs:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {float(row['recommended_rho']):.3f} | "
            f"{float(row['pdr']):.4f} | {pct(float(row['seed_violation_rate']))} | "
            f"{pp(float(row['pdr_loss_vs_drcigma']))} | {pp(float(row['under_delta_vs_drcigma']))} | "
            f"{float(row['actions']):.1f} |\n"
        )

    lines.append("\n## 4. 关键发现\n\n")
    lines.append(
        "1. DR-CIGMA-R 已经是真控制器重跑：rho 改变的是动作接受阶段的可行动作集合，"
        "不是对既有配置事后收紧阈值。\n\n"
    )
    lines.append(
        "2. rho 对动作集合有明显影响。seed0 中 n360 接受动作数从 rho=0 的 13 个降到 rho=0.008 的 0 个；"
        "n480 从 15 个降到 0 个。U proxy guard 是主要约束来源。\n\n"
    )
    lines.append(
        "3. 外部 ns-3 replay 显示 n480 下 under-sensitivity 随 rho 增大单调下降："
        "ALOHA 从 0.0643 降到 0.0597，Goursaud 同样下降到 0.0597。"
        "这说明 residual-margin guard 确实能压低真实 replay 中的弱链路风险。\n\n"
    )
    lines.append(
        "4. 代价也很清楚：rho 增大带来 PDR 损失。n480/Goursaud 从 rho=0 的 0.2491 降到 rho=0.008 的 0.2261；"
        "n480/ALOHA 从 0.1776 降到 0.1618。\n\n"
    )
    lines.append(
        "5. seed0 不是高 violation seed，因此所有 rho 的 seed-level violation 都为 0。"
        "这一步不能替代 10-seed violation-rate confirmation；下一步应只扩展少数候选 rho，而不是全量重跑所有 rho。\n\n"
    )

    lines.append("## 5. 下一步建议\n\n")
    lines.append(
        "建议进入 Step55B-lite：选择 rho=0、0.002、0.004 三个点做 n360/n480 的 10-seed replay。"
        "rho=0.006/0.008 在 seed0 中 PDR 代价已经偏大，更适合作为 appendix 极端保守点。\n\n"
    )
    lines.append(
        "成功标准仍然是：相对当前 DR-CIGMA，n480 seed violation rate 明显下降；"
        "PDR loss 最好控制在 1.5--2.5 pp；mean expected-risk feasibility 继续成立。"
    )
    REPORT.write_text("".join(lines), encoding="utf-8")


def make_report_v2(rows: list[dict[str, object]], summary: list[dict[str, object]], recs: list[dict[str, object]]) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Step55 DR-CIGMA-R 真控制器 seed0 实验报告\n\n")
    lines.append("## 1. 实验状态\n\n")
    lines.append(
        "本轮已经不是 Step53 的事后 audit，而是在 Step40/DR-CIGMA 的 action acceptance 路径中加入 "
        "residual-margin guard 后重新运行控制器。控制器内部使用 Step48 验证过的结构风险 proxy："
        "interference 使用 weighted pressure，under-sensitivity 使用 margin_fail_3db。随后对生成的新配置重新运行 ns-3 replay。\n\n"
    )
    lines.append(
        "当前完成范围：n360/n480，seed0，rho={0,0.002,0.004,0.006,0.008}，"
        "Goursaud/ALOHA 两种 matrix 的 ns-3 replay。注意：这是 true-controller seed0 smoke，不是 10-seed 主表。\n\n"
    )
    lines.append(
        "评价口径已经修正为主文一致口径：SLA 阈值使用 10-seed ADR mean +0.8pp，而不是 seed0 自己的 ADR +0.8pp。\n\n"
    )

    lines.append("## 2. ns-3 rho sweep\n\n")
    lines.append("| Scenario | Matrix | rho | PDR | I | U | Violation | Actions | U-guard rejects | PDR loss vs DR | U delta vs DR |\n")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in summary:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {float(row['rho']):.3f} | "
            f"{float(row['pdr']):.4f} | {float(row['interference']):.4f} | {float(row['under_sensitivity']):.4f} | "
            f"{pct(float(row['seed_violation_rate']))} | {float(row['actions']):.1f} | "
            f"{float(row['rejected_U_proxy_guard']):.1f} | {pp(float(row['pdr_loss_vs_drcigma']))} | "
            f"{pp(float(row['under_delta_vs_drcigma']))} |\n"
        )

    lines.append("\n## 3. Seed0 operating-point audit\n\n")
    lines.append("| Scenario | Matrix | rho | Status | PDR | Violation | PDR loss vs DR | U delta vs DR | Actions |\n")
    lines.append("|---|---|---:|---|---:|---:|---:|---:|---:|\n")
    for row in recs:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {float(row['recommended_rho']):.3f} | "
            f"{row['status']} | {float(row['pdr']):.4f} | {pct(float(row['seed_violation_rate']))} | "
            f"{pp(float(row['pdr_loss_vs_drcigma']))} | {pp(float(row['under_delta_vs_drcigma']))} | "
            f"{float(row['actions']):.1f} |\n"
        )

    lines.append("\n## 4. 关键发现\n\n")
    lines.append(
        "1. DR-CIGMA-R 已经是真控制器重跑：rho 改变的是动作接受阶段的可行动作集合，"
        "不是对既有配置事后收紧阈值。\n\n"
    )
    lines.append(
        "2. rho 对动作集合有明显影响。seed0 中 n360 接受动作数从 rho=0 的 13 个降到 rho=0.008 的 0 个；"
        "n480 从 15 个降到 0 个。U proxy guard 是主要约束来源。\n\n"
    )
    lines.append(
        "3. 外部 ns-3 replay 显示 n480 下 under-sensitivity 随 rho 增大下降：ALOHA 从 0.0643 降到 0.0597，"
        "Goursaud 同样降到 0.0597。这说明 residual-margin guard 能压低真实 replay 中的弱链路风险。\n\n"
    )
    lines.append(
        "4. 但按主文 mean ADR+0.8pp SLA cap，seed0 在所有 rho 下仍然 violation。原因很关键：rho=0.008 时动作数已为 0，"
        "也就是退回 ADR 配置，但该 seed 的 ADR under-sensitivity 本身仍高于 mean SLA cap。"
        "因此，仅靠保守动作接受无法修复 ADR 本身已经高于 mean cap 的 seed。\n\n"
    )
    lines.append(
        "5. 这一步修正了论文风险判断：DR-CIGMA-R 可以降低 DR-CIGMA 引入的额外 weak-link risk，"
        "但不能被写成解决 per-seed chance violation 的最终方案，除非重新定义为 excess-risk constraint "
        "或加入 SF expansion / power rescue 类的 base-link repair 控制变量。\n\n"
    )

    lines.append("## 5. 下一步建议\n\n")
    lines.append(
        "不建议立刻扩大完整 10-seed rho sweep，因为 seed0 已经证明：如果 chance-style cap 用 10-seed mean ADR cap，"
        "部分 ADR seed 天然不可行，DR-CIGMA-R 无法通过少动作解决。更合理的下一步是二选一：\n\n"
    )
    lines.append(
        "1. 将 chance-style 约束改为 excess-risk 口径，即约束 U(method)-U(ADR_seed) 和 I(method)-I(ADR_seed)，"
        "再跑 rho=0/0.004/0.008 的 10-seed confirmation；或\n\n"
    )
    lines.append(
        "2. 如果坚持 absolute mean SLA cap，就需要新增 base-link repair 动作，例如 SF expansion 或 power rescue。"
        "这已经不是单纯 residual-margin guard，而是新的可靠性修复控制层。\n\n"
    )
    lines.append(
        "当前可写结论：DR-CIGMA-R 真控制器实现并通过 ns-3 验证了可控的 PDR-risk tradeoff；"
        "但它不能单独解决以 mean ADR cap 定义的 per-seed chance violation。"
    )
    REPORT.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    rows, _base = build_rows()
    summary = summarize(rows)
    recs = recommendations(summary)
    write_csv(OUT / "raw_per_seed_results.csv", rows)
    write_csv(OUT / "table_margin_sweep_summary.csv", summary)
    write_csv(OUT / "table_recommended_operating_point.csv", recs)
    rejection = [
        {
            "scope": row["scope"],
            "scenario": row["scenario"],
            "matrix": row["matrix"],
            "rho": row["rho"],
            "method": row["method"],
            "actions": row["actions"],
            "rejected_I_proxy_guard": row["rejected_I_proxy_guard"],
            "rejected_U_proxy_guard": row["rejected_U_proxy_guard"],
            "rejected_I_budget_guard": row["rejected_I_budget_guard"],
            "rejected_U_budget_guard": row["rejected_U_budget_guard"],
        }
        for row in rows
    ]
    write_csv(OUT / "table_rejection_breakdown.csv", rejection)
    make_report_v2(rows, summary, recs)
    print(f"[Step55] wrote {OUT}")
    print(f"[Step55] wrote {REPORT}")


if __name__ == "__main__":
    main()
