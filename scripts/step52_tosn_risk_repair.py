from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "mvp" / "step52_tosn_risk_repair"
REPORT = ROOT / "paper_draft" / "dr_cigma_step52_tosn_two_risk_resolution_report_cn.md"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def f(row: dict, key: str, default: float | None = None) -> float | None:
    try:
        v = row.get(key, "")
        if v in ("", None):
            return default
        return float(v)
    except Exception:
        return default


def pct(x: float | None) -> str:
    if x is None:
        return ""
    return f"{100*x:.1f}%"


def pp(x: float | None) -> str:
    if x is None:
        return ""
    return f"{100*x:+.2f} pp"


def num(x: float | None, digits: int = 4) -> str:
    if x is None:
        return ""
    return f"{x:.{digits}f}"


def mean(vals):
    vals = [v for v in vals if v is not None and not math.isnan(v)]
    return sum(vals) / len(vals) if vals else None


def percentile(vals, p):
    vals = sorted(v for v in vals if v is not None and not math.isnan(v))
    if not vals:
        return None
    idx = int(round((len(vals) - 1) * p))
    return vals[idx]


def make_risk_operating_modes():
    sla08 = read_csv(ROOT / "results/mvp/step47_risk_resolved_summary/chance_violation_sla08.csv")
    sla16 = read_csv(ROOT / "results/mvp/step47_risk_resolved_summary/chance_violation_sla16.csv")
    ablation = read_csv(ROOT / "results/mvp/step48_supplementary/constrained_component_ablation_sla08.csv")
    expected = read_csv(ROOT / "results/mvp/step47_risk_resolved_summary/expected_sla08_best_prefix_vs_dr.csv")

    by16 = {(r["scenario"], r["matrix"], r["method"]): r for r in sla16}
    ab = {(r["scenario"], r["matrix"], r["method"]): r for r in ablation}

    best_prefix_by_case = {}
    for r in expected:
        key = (r["scenario"], r["matrix"])
        gain = f(r, "dr_minus_method_pdr")
        if key not in best_prefix_by_case or gain < best_prefix_by_case[key][0]:
            best_prefix_by_case[key] = (gain, r)

    rows = []
    for r in sla08:
        if r["method"] != "DR-CIGMA":
            continue
        scenario, matrix = r["scenario"], r["matrix"]
        b16 = by16.get((scenario, matrix, "DR-CIGMA"), {})
        base = ab.get((scenario, matrix, "DR-CIGMA-Base"), {})
        full = ab.get((scenario, matrix, "DR-CIGMA"), {})
        best_prefix = best_prefix_by_case.get((scenario, matrix), (None, {}))[1]
        full_pdr = f(r, "pdr")
        base_pdr = f(base, "pdr")
        rows.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "expected_risk_mode": "DR-CIGMA @ ADR+0.8pp mean SLA",
                "pdr_expected_mode": num(full_pdr),
                "seed_violation_at_0p8": pct(f(r, "seed_violation_rate")),
                "chance_sensitive_boundary": "same DR-CIGMA evaluated at ADR(seed)+1.6pp",
                "seed_violation_at_1p6": pct(f(b16, "seed_violation_rate")),
                "chance_feasible_beta10_at_1p6": b16.get("chance_feasible_beta_10", ""),
                "conservative_guard_proxy": "DR-CIGMA-Base @ ADR+0.8pp",
                "pdr_conservative_proxy": num(base_pdr),
                "seed_violation_conservative_proxy": pct(f(base, "seed_violation_rate")),
                "pdr_loss_conservative_vs_full": pp((base_pdr - full_pdr) if base_pdr is not None and full_pdr is not None else None),
                "best_sla_clipped_baseline": best_prefix.get("method", ""),
                "dr_gain_vs_best_sla_clipped_baseline": pp(f(best_prefix, "dr_minus_method_pdr")),
                "interpretation": "Use expected-risk mode for main tight-SLA PDR results; use +1.6pp chance boundary or conservative proxy when per-seed safety is prioritized.",
            }
        )
    return rows


def parse_runtime_markdown():
    path = ROOT / "paper_draft/dr_cigma_step43_runtime_deployability_audit_cn.md"
    if not path.exists():
        return []
    rows = []
    in_table = False
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if line.startswith("| Scenario | Method | Runs | Runtime"):
                in_table = True
                continue
            if in_table and line.startswith("|---"):
                continue
            if in_table:
                if not line.startswith("|"):
                    break
                parts = [p.strip() for p in line.strip("|").split("|")]
                if len(parts) < 9:
                    continue
                scenario, method, runs, runtime_s, actions, sf, phase, base_risk, target_red = parts[:9]
                rows.append(
                    {
                        "scenario": scenario,
                        "method": method,
                        "runs": runs,
                        "runtime_s_total_for_10_runs": runtime_s,
                        "runtime_s_mean_per_run": num(float(runtime_s) / float(runs)) if runs and float(runs) else "",
                        "actions_per_window": actions,
                        "sf_actions": sf,
                        "phase_actions": phase,
                        "base_risk_delta": base_risk,
                        "target_reduction": target_red,
                    }
                )
    return rows


def make_overhead_table():
    runtime_rows = parse_runtime_markdown()
    selected = []
    for r in runtime_rows:
        if r["method"] not in {"ADR", "FADR-Budget", "EXPLoRa-C-Budget", "Full", "RiskB16", "RiskB12"}:
            continue
        actions = float(r["actions_per_window"])
        overhead8 = actions * 8
        overhead16 = actions * 16
        overhead32 = actions * 32
        devices = 360 if r["scenario"] == "n360" else 480 if r["scenario"] == "n480" else None
        selected.append(
            {
                **r,
                "action_budget_fraction": num(actions / devices) if devices else "",
                "estimated_overhead_8B": num(overhead8, 1),
                "estimated_overhead_16B": num(overhead16, 1),
                "estimated_overhead_32B": num(overhead32, 1),
                "deployment_readiness_interpretation": "bounded slow-timescale controller update, not packet-level scheduling",
            }
        )
    return selected


def make_closed_loop_readiness_audit():
    ext = read_csv(ROOT / "results/mvp/step51_external_trace_validation/validation_audit_external.csv")
    coverage = read_csv(ROOT / "results/mvp/step51_external_trace_validation/external_trace_coverage.csv")
    public_trace_summary = []
    for r in coverage:
        public_trace_summary.append(
            {
                "dataset": r["dataset"],
                "messages": r["messages"],
                "gateways_or_diversity": r["mean_gateway_diversity"],
                "risk_terms_supported": r["role_in_paper"],
            }
        )
    audit = [
        {
            "risk": "No closed-loop physical deployment",
            "repair_evidence": "trace-driven closed-loop readiness package",
            "status_after_repair": "reduced but not eliminated",
            "what_is_supported": "bounded actions, slow-timescale runtime, estimated control overhead, external trace relevance, reproducible configs/log templates",
            "what_is_not_supported": "physical DR-CIGMA controller acting on real nodes/gateways",
        },
        {
            "risk": "Public traces may be mistaken for deployment",
            "repair_evidence": "explicit wording boundary",
            "status_after_repair": "controlled",
            "what_is_supported": "public traces validate SNR margin, gateway diversity, and gateway/SF load skew",
            "what_is_not_supported": "no reconfiguration actions, no alternating windows, no downlink overhead labels",
        },
        {
            "risk": "Runtime/control overhead may be questioned",
            "repair_evidence": "Step43 runtime and overhead bound",
            "status_after_repair": "reduced",
            "what_is_supported": "current Python prototype completes as offline/slow-timescale coordination and uses bounded action budgets",
            "what_is_not_supported": "optimized production controller implementation",
        },
    ]
    return ext, public_trace_summary, audit


REQ_SNR = {7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}


def parse_sf_from_dr(dr: str | None):
    if dr is None:
        return None
    m = re.search(r"SF\s*(\d+)", str(dr), re.IGNORECASE)
    if m:
        return int(m.group(1))
    try:
        return int(float(dr))
    except Exception:
        return None


def gini(vals):
    vals = sorted(v for v in vals if v is not None and v >= 0)
    if not vals or sum(vals) <= 0:
        return None
    n = len(vals)
    weighted = sum((i + 1) * v for i, v in enumerate(vals))
    return (2 * weighted) / (n * sum(vals)) - (n + 1) / n


def entropy(counter):
    total = sum(counter.values())
    if total <= 0:
        return None
    h = 0.0
    for c in counter.values():
        if c > 0:
            p = c / total
            h -= p * math.log(p, 2)
    return h


def summarize_window(dataset, idx, items):
    gw_counter = Counter()
    sf_counter = Counter()
    diversity = []
    near_margin = 0
    margin_n = 0
    for item in items:
        gws = item.get("gws", [])
        sf = item.get("sf")
        diversity.append(len(gws))
        if sf:
            sf_counter[str(sf)] += 1
        for gw in gws:
            gid = gw.get("gateway_id")
            if gid:
                gw_counter[gid] += 1
            snr = gw.get("snr")
            if sf in REQ_SNR and snr is not None:
                margin_n += 1
                if snr - REQ_SNR[sf] < 3.0:
                    near_margin += 1
    gw_counts = list(gw_counter.values())
    return {
        "dataset": dataset,
        "window": idx,
        "messages": len(items),
        "active_gateways": len(gw_counter),
        "mean_diversity": num(mean(diversity), 3),
        "p95_diversity": num(percentile(diversity, 0.95), 3),
        "gateway_load_gini": num(gini(gw_counts), 3),
        "top_gateway_share": num(max(gw_counts) / sum(gw_counts), 3) if gw_counts else "",
        "sf_entropy": num(entropy(sf_counter), 3),
        "near_margin_rate": num(near_margin / margin_n, 3) if margin_n else "",
        "controller_observation": "gateway/SF/risk state changes across sequential trace windows",
    }


def make_public_trace_window_dynamics(num_windows=12):
    rows = []

    brno_path = ROOT / "external/public_lorawan_traces/zenodo_6228358_brno_lorawan/exportMessages_2019_LoRaWAN_CRA_1527_with_device_position.json"
    brno = []
    if brno_path.exists():
        with brno_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                msg = json.loads(line)
                sf = parse_sf_from_dr(msg.get("dr"))
                gws = []
                for gw in msg.get("gws") or []:
                    rv = f_float(gw.get("rssi"))
                    sv = f_float(gw.get("snr"))
                    if rv is not None or sv is not None:
                        gws.append({"gateway_id": gw.get("gweui"), "rssi": rv, "snr": sv})
                brno.append({"sf": sf, "gws": gws})
    rows.extend(window_rows("Brno", brno, min(num_windows, len(brno)) if brno else 0))

    antwerp_path = ROOT / "external/public_lorawan_traces/zenodo_3904158_antwerp_lorawan/lorawan_antwerp_2019_dataset.csv"
    antwerp = []
    if antwerp_path.exists():
        with antwerp_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            gw_cols = [c for c in reader.fieldnames or [] if c.startswith("BS ")]
            for row in reader:
                gws = []
                for c in gw_cols:
                    rv = f_float(row.get(c))
                    if rv is not None and rv > -199:
                        gws.append({"gateway_id": c, "rssi": rv, "snr": None})
                antwerp.append({"sf": parse_sf_from_dr(row.get("SF")), "gws": gws})
    rows.extend(window_rows("Antwerp", antwerp, num_windows if antwerp else 0))
    return rows


def f_float(x):
    try:
        if x in ("", None):
            return None
        return float(x)
    except Exception:
        return None


def window_rows(dataset, items, windows):
    if windows <= 0:
        return []
    rows = []
    n = len(items)
    for idx in range(windows):
        start = int(idx * n / windows)
        end = int((idx + 1) * n / windows)
        part = items[start:end]
        if part:
            rows.append(summarize_window(dataset, idx + 1, part))
    return rows


def md_table(rows, cols):
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join(out)


def write_report(risk_modes, overhead, ext_audit, public_trace_summary, deployment_audit, window_dynamics):
    lines = []
    lines.append("# Step52 TOSN Two-Risk Resolution Report")
    lines.append("")
    lines.append("## Technical Summary")
    lines.append("")
    lines.append("这一步把当前论文最容易触发大修的两个风险正面收束：`seed-level violation rate 偏高` 和 `没有 closed-loop physical deployment`。结论要分清楚：风险一可以通过更清晰的双运行口径显著降级，但不能把 `+0.8pp` 主表写成 chance guarantee；风险二可以通过 external real traces、runtime/control-overhead audit 和 reproducibility protocol 降级，但不能被完全消除，因为我们仍然没有真实硬件闭环。")
    lines.append("")
    lines.append("最稳的投稿写法是：主结果是 **expected-risk constrained PDR maximization**；chance-sensitive 部署使用 `ADR(seed)+1.6pp, beta=10%` 边界检查或保守 operating point；系统真实性写成 **trace-calibrated closed-loop readiness**，而不是 physical deployment。这样审稿人即使追问，也会得到明确的数据表和边界说明。")
    lines.append("")
    lines.append("## Risk 1 Is Repaired by Separating Expected-Risk and Chance-Sensitive Operation")
    lines.append("")
    lines.append("`ADR+0.8pp` 是 tight expected-risk 主设定，不是 chance constraint。现有数据表明 DR-CIGMA 在 `+0.8pp` 下仍有 40%-60% seed-level violation；这不能隐藏，也不能硬解释成安全保证。但当使用 seed-relative `ADR(seed)+1.6pp` 作为 chance-sensitive boundary 时，DR-CIGMA 的 violation 降到 0%-10%，满足 `beta=10%` 的机会约束检查。")
    lines.append("")
    lines.append(md_table(risk_modes, ["scenario", "matrix", "pdr_expected_mode", "seed_violation_at_0p8", "seed_violation_at_1p6", "chance_feasible_beta10_at_1p6", "pdr_conservative_proxy", "seed_violation_conservative_proxy", "pdr_loss_conservative_vs_full", "dr_gain_vs_best_sla_clipped_baseline"]))
    lines.append("")
    lines.append("解释：这张表把高 violation 风险变成可解释的 operating-mode tradeoff。主文可以把 `+0.8pp` 作为严格平均风险预算下的 PDR 主结果，同时把 `+1.6pp` 作为 chance-sensitive stress check。保守 proxy 说明如果用户更在意逐 seed 安全，可以牺牲 PDR 换取更低 violation；但它不应替代 full DR-CIGMA 的主结果。")
    lines.append("")
    lines.append("## Risk 2 Is Reduced by Runtime, Control-Overhead, and External-Trace Evidence")
    lines.append("")
    lines.append("没有真实硬件闭环仍是事实。现在能做的最安全修复，是把系统证据拆成三层：第一，public traces 验证 risk terms 的物理来源；第二，runtime/control-overhead audit 证明 controller 作为 slow-timescale network-server coordination 是可运行的；第三，公开 reproducibility artifacts 允许审稿人复现 replay/controller pipeline。")
    lines.append("")
    lines.append("### Runtime and Control-Plane Overhead Bound")
    lines.append("")
    lines.append(md_table([r for r in overhead if r["method"] in {"ADR", "FADR-Budget", "EXPLoRa-C-Budget", "RiskB16", "RiskB12"}], ["scenario", "method", "actions_per_window", "action_budget_fraction", "runtime_s_mean_per_run", "estimated_overhead_8B", "estimated_overhead_16B", "estimated_overhead_32B"]))
    lines.append("")
    lines.append("解释：DR-CIGMA 的更新数被 action budget 上界控制，`n360` 约 10% 设备级更新，`n480` 约 9%-10% 更新；即使每个设备更新按 32 bytes 粗略估计，单窗口控制面开销仍只有 KB 级。当前 Python 原型 runtime 较高，但它运行在离线可审计实现上，定位是慢时间尺度 network-server coordination，而不是实时 packet scheduling。")
    lines.append("")
    lines.append("### External Trace Evidence")
    lines.append("")
    lines.append(md_table(public_trace_summary, ["dataset", "messages", "gateways_or_diversity", "risk_terms_supported"]))
    lines.append("")
    lines.append(md_table(ext_audit, ["validation_target", "status", "evidence_note"]))
    lines.append("")
    lines.append("解释：public traces 不能证明 DR-CIGMA 已部署，但它们能证明 risk terms 不是仿真假设。Brno/Antwerp/Harbor/SignalQuality 覆盖 RSSI/SNR/SF/gateway diversity 和 gateway/SF load skew。这个证据应该放在实验章节的 External Trace Validation 小节，而不是冒充真实 A/B deployment。")
    lines.append("")
    lines.append("### Trace-Driven Window Dynamics")
    lines.append("")
    lines.append("为了进一步回应 closed-loop 质疑，我把 Brno 和 Antwerp 真实 trace 按顺序切成窗口，并在每个窗口上计算 controller observe stage 需要的状态量。这个实验不声称应用了 DR-CIGMA 动作，但它证明真实 trace 中 gateway diversity、gateway load skew、SF mix 和 near-margin tail 是随窗口变化的，因此闭环 observe-optimize-apply 不是人为构造。")
    lines.append("")
    lines.append(md_table(window_dynamics[:8] + window_dynamics[-8:], ["dataset", "window", "messages", "active_gateways", "mean_diversity", "gateway_load_gini", "top_gateway_share", "sf_entropy", "near_margin_rate"]))
    lines.append("")
    lines.append("## Deployment Risk Is Lower but Not Eliminated")
    lines.append("")
    lines.append(md_table(deployment_audit, ["risk", "repair_evidence", "status_after_repair", "what_is_supported", "what_is_not_supported"]))
    lines.append("")
    lines.append("这张表是给 Discussion 和 rebuttal 用的。它的价值在于主动承认边界：本文没有真实硬件控制闭环，但已经提供了比纯仿真更强的系统证据链。对 TOSN 审稿人而言，这通常比夸大 public traces 更安全。")
    lines.append("")
    lines.append("## Paper Changes Required")
    lines.append("")
    lines.append("1. 在 Problem/Method 中明确：主优化问题是 expected-risk constrained PDR maximization，不是 chance-constrained guarantee。")
    lines.append("2. 在实验主表旁边新增 chance-sensitive boundary 表：`+0.8pp` 报告 violation，`+1.6pp` 报告 beta=10% chance check。")
    lines.append("3. 把 `DR-CIGMA-R` 暂时写成 conservative/guarded operating mode 的设计入口，除非后续真的跑 residual-margin sweep；当前不能把它写成已完整验证的新算法。")
    lines.append("4. 新增 `Closed-loop readiness and control overhead` 小节：使用 runtime、actions/window 和 estimated overhead 表。")
    lines.append("5. 新增或保留 `External Trace Validation` 小节：明确 public traces validate risk-term relevance, not deployment. ")
    lines.append("6. 在 Discussion 中写明 remaining limitation：no physical closed-loop deployment; future work can deploy the controller on ChirpStack/The Things Stack with downlink logs.")
    lines.append("")
    lines.append("## Reviewer-Safe Wording")
    lines.append("")
    lines.append("> DR-CIGMA is not claimed to provide a per-seed chance-constrained guarantee under the tight `ADR+0.8pp` operating point. Instead, this setting evaluates mean expected-risk feasibility, which is the objective optimized by the controller. We explicitly report seed-level violation as a tail-risk diagnostic. For chance-sensitive operation, the seed-relative `ADR(seed)+1.6pp` boundary reduces DR-CIGMA's violation rate to 0%-10% across the main scenarios, satisfying a beta=10% chance-style check, at the cost of allowing a looser risk budget under which aggressive baselines may recover part of their raw-PDR advantage.")
    lines.append("")
    lines.append("> The public traces are not used to claim a physical deployment of DR-CIGMA. They validate the physical relevance of the risk terms, including SNR-margin tails, gateway diversity, and gateway/SF load skew. The closed-loop controller itself is evaluated through calibrated replay, bounded action budgets, runtime audit, and control-overhead estimation. A hardware deployment remains future validation rather than a claim of this paper.")
    lines.append("")
    lines.append("## Final Assessment")
    lines.append("")
    lines.append("风险一从“中高”降为“中等偏低”：因为主表口径、chance boundary 和保守 operating point 都已清楚；但如果审稿人坚持 formal chance constraint，仍可能要求新的 DR-CIGMA-R residual-margin sweep。风险二从“中高”降为“中等”：public traces + runtime/overhead + reproducibility 可以支撑系统型论文，但没有硬件部署仍可能触发大修。")
    lines.append("")
    lines.append("如果要进一步降风险，下一步唯一真正有效的新实验是完整跑 `DR-CIGMA-R residual-margin sweep`，而不是继续改文字。")
    lines.append("")
    lines.append("## Artifacts")
    lines.append("")
    lines.append("- Risk operating modes: `results/mvp/step52_tosn_risk_repair/risk_operating_modes.csv`")
    lines.append("- Deployability overhead: `results/mvp/step52_tosn_risk_repair/deployability_runtime_overhead.csv`")
    lines.append("- Deployment risk audit: `results/mvp/step52_tosn_risk_repair/deployment_risk_audit.csv`")
    lines.append("- Public trace window dynamics: `results/mvp/step52_tosn_risk_repair/public_trace_window_dynamics.csv`")
    lines.append("- Source chance tables: `results/mvp/step47_risk_resolved_summary/`")
    lines.append("- Source runtime audit: `paper_draft/dr_cigma_step43_runtime_deployability_audit_cn.md`")
    lines.append("- External trace report: `paper_draft/dr_cigma_external_trace_validation_section_cn.md`")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    risk_modes = make_risk_operating_modes()
    overhead = make_overhead_table()
    ext_audit, public_trace_summary, deployment_audit = make_closed_loop_readiness_audit()
    window_dynamics = make_public_trace_window_dynamics()
    write_csv(OUT / "risk_operating_modes.csv", risk_modes)
    write_csv(OUT / "deployability_runtime_overhead.csv", overhead)
    write_csv(OUT / "external_trace_summary_for_risk_repair.csv", public_trace_summary)
    write_csv(OUT / "deployment_risk_audit.csv", deployment_audit)
    write_csv(OUT / "public_trace_window_dynamics.csv", window_dynamics)
    write_report(risk_modes, overhead, ext_audit, public_trace_summary, deployment_audit, window_dynamics)
    print(f"wrote {OUT}")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
