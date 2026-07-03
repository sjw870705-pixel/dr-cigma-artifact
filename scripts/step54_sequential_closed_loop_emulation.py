#!/usr/bin/env python3
"""Step54: sequential closed-loop replay/emulation audit.

This is a deployment-readiness experiment, not a physical deployment.
It reuses exported event traces and controller manifests, partitions each
trace into alternating control windows, and measures whether the quantities
used by DR-CIGMA are observable and stable at window granularity.

The experiment intentionally avoids claiming downlink actuation on real
hardware. It reports:

* per-window gateway-SF airtime pressure,
* weak-link and gateway-diversity risk,
* residual same-SF overlap pressure,
* action count, runtime, and downlink configuration overhead.
"""

from __future__ import annotations

import ast
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/mvp/step54_sequential_closed_loop_emulation"
REPORT = ROOT / "paper_draft/dr_cigma_step54_sequential_closed_loop_emulation_cn.md"

CONTROL_WINDOWS = 10
DOWNLINK_BYTES_PER_ACTION = 32

SENSITIVITY_DBM = {
    7: -123.0,
    8: -126.0,
    9: -129.0,
    10: -132.0,
    11: -134.5,
    12: -137.0,
}

MANIFESTS = [
    ROOT / "results/mvp/step28_safe_ac_multiseed/manifest.csv",
    ROOT / "results/mvp/step42_risk_b16_n360_10seed/manifest.csv",
    ROOT / "results/mvp/step42_risk_b16_n480_10seed/manifest.csv",
    ROOT / "results/mvp/step47_sla_clipped_baselines/manifest.csv",
]

METHOD_NAME = {
    "ADR-Random": "ADR",
    "DR-CIGMA-RiskB16": "DR-CIGMA",
    "DR-CIGMA-Full": "DR-CIGMA-Full-old",
    "AirTime-Bal-SLA08": "AirTime-Bal-SLA08",
    "FADR-SLA08": "FADR-SLA08",
    "EXPLoRa-C-SLA08": "EXPLoRa-C-SLA08",
}

KEEP_METHODS = set(METHOD_NAME.keys())


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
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


def f(row: dict[str, str], key: str, default: float = 0.0) -> float:
    try:
        val = row.get(key, "")
        if val == "":
            return default
        return float(val)
    except Exception:
        return default


def i(row: dict[str, str], key: str, default: int = 0) -> int:
    try:
        val = row.get(key, "")
        if val == "":
            return default
        return int(float(val))
    except Exception:
        return default


def mean(vals: Iterable[float]) -> float:
    vals = list(vals)
    return sum(vals) / len(vals) if vals else float("nan")


def quantile(vals: list[float], q: float) -> float:
    vals = sorted(vals)
    if not vals:
        return float("nan")
    idx = min(len(vals) - 1, max(0, int(round((len(vals) - 1) * q))))
    return vals[idx]


def ci95(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    return 1.96 * statistics.stdev(vals) / math.sqrt(len(vals))


def pct(x: float) -> str:
    return f"{100*x:.1f}%"


def pp(x: float) -> str:
    return f"{100*x:+.2f} pp"


def parse_rssi_list(raw: str) -> list[float]:
    try:
        vals = ast.literal_eval(raw)
        if isinstance(vals, list):
            return [float(v) for v in vals]
    except Exception:
        return []
    return []


def collect_manifest_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    # Prefer the final RiskB16 manifest for DR-CIGMA, but use Step28 for ADR
    # because RiskB16 manifests only contain the optimized method.
    for manifest in MANIFESTS:
        for row in read_csv(manifest):
            method_raw = row.get("method", "")
            if method_raw not in KEEP_METHODS:
                continue
            scenario = row.get("scenario_id", "")
            if not (scenario.startswith("n360_") or scenario.startswith("n480_")):
                continue
            seed = row.get("seed", "")
            method = METHOD_NAME[method_raw]
            key = (scenario, seed, method)
            if key in seen:
                continue
            events = ROOT / row.get("events_csv", "")
            if not events.exists():
                continue
            out = dict(row)
            out["method_norm"] = method
            out["source_manifest"] = str(manifest.relative_to(ROOT))
            seen.add(key)
            rows.append(out)
    return rows


def same_sf_overlap_pressure(events: list[dict[str, str]]) -> tuple[float, float]:
    """Return mean and p95 same-channel same-SF overlap degree."""
    groups: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for row in events:
        groups[(row.get("channel", ""), row.get("sf", ""))].append((f(row, "start_s"), f(row, "end_s")))
    degrees: list[int] = []
    for spans in groups.values():
        spans.sort()
        for idx, (start, end) in enumerate(spans):
            degree = 0
            # Event counts per window are small enough for this direct audit.
            for j, (other_start, other_end) in enumerate(spans):
                if j == idx:
                    continue
                if other_start < end and other_end > start:
                    degree += 1
            degrees.append(degree)
    return mean(degrees), quantile([float(d) for d in degrees], 0.95)


def window_metrics(events_path: Path, scenario: str, seed: int, method: str) -> list[dict[str, object]]:
    events = read_csv(events_path)
    if not events:
        return []
    t0 = min(f(e, "start_s") for e in events)
    t1 = max(f(e, "end_s") for e in events)
    duration = max(1e-9, t1 - t0)
    win = duration / CONTROL_WINDOWS
    rows: list[dict[str, object]] = []
    for w in range(CONTROL_WINDOWS):
        lo = t0 + w * win
        hi = t0 + (w + 1) * win if w < CONTROL_WINDOWS - 1 else t1 + 1e-9
        cur = [e for e in events if f(e, "start_s") < hi and f(e, "end_s") >= lo]
        if not cur:
            continue
        window_duration = hi - lo
        bucket_airtime: dict[tuple[int, int], float] = defaultdict(float)
        sf_airtime: dict[int, float] = defaultdict(float)
        margins: list[float] = []
        divs: list[int] = []
        snrs: list[float] = []
        for e in cur:
            sf = i(e, "sf")
            gw = i(e, "best_gateway")
            airtime = f(e, "airtime_s")
            bucket_airtime[(gw, sf)] += airtime
            sf_airtime[sf] += airtime
            sens = SENSITIVITY_DBM.get(sf, -137.0)
            margin = f(e, "best_rssi_dbm") - sens
            margins.append(margin)
            snrs.append(f(e, "best_snr_db"))
            rssi_list = parse_rssi_list(e.get("rssi_dbm_by_gateway", ""))
            divs.append(sum(1 for rssi in rssi_list if rssi >= sens))
        overlap_mean, overlap_p95 = same_sf_overlap_pressure(cur)
        rows.append(
            {
                "scenario_id": scenario,
                "scenario": scenario.split("_")[0],
                "seed": seed,
                "method": method,
                "window_id": w,
                "window_start_s": lo,
                "window_end_s": hi,
                "window_duration_s": window_duration,
                "packets": len(cur),
                "active_devices": len({e.get("device_id", "") for e in cur}),
                "total_airtime_s": sum(f(e, "airtime_s") for e in cur),
                "airtime_load": sum(f(e, "airtime_s") for e in cur) / window_duration,
                "max_gateway_sf_airtime_load": max(bucket_airtime.values()) / window_duration,
                "max_sf_airtime_load": max(sf_airtime.values()) / window_duration,
                "mean_rssi_margin_db": mean(margins),
                "p10_rssi_margin_db": quantile(margins, 0.10),
                "low_margin_rate": sum(1 for m in margins if m < 0.0) / len(margins),
                "low_margin_3db_rate": sum(1 for m in margins if m < 3.0) / len(margins),
                "mean_gateway_diversity": mean([float(d) for d in divs]),
                "single_gateway_rate": sum(1 for d in divs if d <= 1) / len(divs),
                "mean_snr_db": mean(snrs),
                "p10_snr_db": quantile(snrs, 0.10),
                "same_sf_overlap_mean": overlap_mean,
                "same_sf_overlap_p95": overlap_p95,
            }
        )
    return rows


def summarize_windows(window_rows: list[dict[str, object]], manifests: list[dict[str, str]]) -> list[dict[str, object]]:
    manifest_by_key = {
        (m["scenario_id"], int(float(m["seed"])), m["method_norm"]): m for m in manifests
    }
    grouped: dict[tuple[str, int, str], list[dict[str, object]]] = defaultdict(list)
    for row in window_rows:
        grouped[(str(row["scenario_id"]), int(row["seed"]), str(row["method"]))].append(row)

    summary: list[dict[str, object]] = []
    for key, rows in sorted(grouped.items()):
        scenario_id, seed, method = key
        m = manifest_by_key.get(key, {})
        epoch_duration = max(float(r["window_end_s"]) for r in rows) - min(float(r["window_start_s"]) for r in rows)
        window_duration = epoch_duration / CONTROL_WINDOWS
        actions = f(m, "actions")
        runtime = f(m, "solver_runtime_s")
        overhead_bytes = actions * DOWNLINK_BYTES_PER_ACTION
        summary.append(
            {
                "scenario_id": scenario_id,
                "scenario": scenario_id.split("_")[0],
                "seed": seed,
                "method": method,
                "num_windows": len(rows),
                "control_epoch_duration_s": epoch_duration,
                "window_duration_s": window_duration,
                "actions": actions,
                "solver_runtime_s": runtime,
                "runtime_to_epoch_ratio": runtime / epoch_duration if epoch_duration > 0 else float("nan"),
                "runtime_to_window_ratio": runtime / window_duration if window_duration > 0 else float("nan"),
                "downlink_overhead_bytes": overhead_bytes,
                "mean_max_gateway_sf_airtime_load": mean([float(r["max_gateway_sf_airtime_load"]) for r in rows]),
                "p95_max_gateway_sf_airtime_load": quantile([float(r["max_gateway_sf_airtime_load"]) for r in rows], 0.95),
                "mean_low_margin_3db_rate": mean([float(r["low_margin_3db_rate"]) for r in rows]),
                "p95_low_margin_3db_rate": quantile([float(r["low_margin_3db_rate"]) for r in rows], 0.95),
                "mean_single_gateway_rate": mean([float(r["single_gateway_rate"]) for r in rows]),
                "p95_same_sf_overlap": quantile([float(r["same_sf_overlap_p95"]) for r in rows], 0.95),
                "nominal_pdr_lorasim": f(m, "nominal_pdr", float("nan")),
                "shifted_pdr_lorasim": f(m, "shifted_pdr", float("nan")),
                "source_manifest": m.get("source_manifest", ""),
            }
        )
    return summary


def paired_dr_vs_adr(summary: list[dict[str, object]]) -> list[dict[str, object]]:
    by_key = {
        (str(r["scenario_id"]), int(r["seed"]), str(r["method"])): r
        for r in summary
    }
    pairs: list[dict[str, object]] = []
    for (scenario_id, seed, method), dr in by_key.items():
        if method != "DR-CIGMA":
            continue
        adr = by_key.get((scenario_id, seed, "ADR"))
        if not adr:
            continue
        pairs.append(
            {
                "scenario_id": scenario_id,
                "scenario": str(dr["scenario"]),
                "seed": seed,
                "delta_mean_bucket_load": float(dr["mean_max_gateway_sf_airtime_load"]) - float(adr["mean_max_gateway_sf_airtime_load"]),
                "delta_p95_bucket_load": float(dr["p95_max_gateway_sf_airtime_load"]) - float(adr["p95_max_gateway_sf_airtime_load"]),
                "delta_low_margin_3db_rate": float(dr["mean_low_margin_3db_rate"]) - float(adr["mean_low_margin_3db_rate"]),
                "delta_single_gateway_rate": float(dr["mean_single_gateway_rate"]) - float(adr["mean_single_gateway_rate"]),
                "delta_same_sf_overlap_p95": float(dr["p95_same_sf_overlap"]) - float(adr["p95_same_sf_overlap"]),
                "delta_nominal_pdr_lorasim": float(dr["nominal_pdr_lorasim"]) - float(adr["nominal_pdr_lorasim"]),
                "delta_shifted_pdr_lorasim": float(dr["shifted_pdr_lorasim"]) - float(adr["shifted_pdr_lorasim"]),
                "actions": float(dr["actions"]),
                "solver_runtime_s": float(dr["solver_runtime_s"]),
                "downlink_overhead_bytes": float(dr["downlink_overhead_bytes"]),
                "runtime_to_epoch_ratio": float(dr["runtime_to_epoch_ratio"]),
            }
        )
    return pairs


def aggregate_pairs(pairs: list[dict[str, object]]) -> list[dict[str, object]]:
    grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
    for p in pairs:
        grouped[str(p["scenario"])].append(p)
    out: list[dict[str, object]] = []
    for scenario, vals in sorted(grouped.items()):
        out.append(
            {
                "scenario": scenario,
                "num_seeds": len(vals),
                "delta_mean_bucket_load": mean([float(v["delta_mean_bucket_load"]) for v in vals]),
                "delta_p95_bucket_load": mean([float(v["delta_p95_bucket_load"]) for v in vals]),
                "delta_low_margin_3db_rate": mean([float(v["delta_low_margin_3db_rate"]) for v in vals]),
                "delta_single_gateway_rate": mean([float(v["delta_single_gateway_rate"]) for v in vals]),
                "delta_same_sf_overlap_p95": mean([float(v["delta_same_sf_overlap_p95"]) for v in vals]),
                "delta_nominal_pdr_lorasim": mean([float(v["delta_nominal_pdr_lorasim"]) for v in vals]),
                "delta_shifted_pdr_lorasim": mean([float(v["delta_shifted_pdr_lorasim"]) for v in vals]),
                "mean_actions": mean([float(v["actions"]) for v in vals]),
                "mean_runtime_s": mean([float(v["solver_runtime_s"]) for v in vals]),
                "mean_downlink_overhead_bytes": mean([float(v["downlink_overhead_bytes"]) for v in vals]),
                "mean_runtime_to_epoch_ratio": mean([float(v["runtime_to_epoch_ratio"]) for v in vals]),
            }
        )
    return out


def method_summary(summary: list[dict[str, object]]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in summary:
        grouped[(str(row["scenario"]), str(row["method"]))].append(row)
    out: list[dict[str, object]] = []
    for (scenario, method), vals in sorted(grouped.items()):
        out.append(
            {
                "scenario": scenario,
                "method": method,
                "num_seeds": len(vals),
                "mean_p95_bucket_load": mean([float(v["p95_max_gateway_sf_airtime_load"]) for v in vals]),
                "ci95_p95_bucket_load": ci95([float(v["p95_max_gateway_sf_airtime_load"]) for v in vals]),
                "mean_low_margin_3db_rate": mean([float(v["mean_low_margin_3db_rate"]) for v in vals]),
                "mean_single_gateway_rate": mean([float(v["mean_single_gateway_rate"]) for v in vals]),
                "mean_same_sf_overlap_p95": mean([float(v["p95_same_sf_overlap"]) for v in vals]),
                "mean_actions": mean([float(v["actions"]) for v in vals]),
                "mean_runtime_s": mean([float(v["solver_runtime_s"]) for v in vals]),
                "mean_downlink_overhead_bytes": mean([float(v["downlink_overhead_bytes"]) for v in vals]),
                "mean_nominal_pdr_lorasim": mean([float(v["nominal_pdr_lorasim"]) for v in vals if not math.isnan(float(v["nominal_pdr_lorasim"]))]),
            }
        )
    return out


def make_report(m_summary: list[dict[str, object]], pair_summary: list[dict[str, object]]) -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Step54 顺序闭环 replay/emulation 审计报告\n")
    lines.append("## 1. 实验定位\n")
    lines.append(
        "本实验用于降低“没有 closed-loop physical deployment”的系统真实性风险。"
        "它不是硬件 testbed，也不声称真实 LoRaWAN network server 已执行 DR-CIGMA 下行重配置；"
        "它是 trace-driven sequential closed-loop emulation：将导出的事件流切分为 10 个控制窗口，"
        "在每个窗口读取 DR-CIGMA 所需的可观测量，再检查控制器动作数、运行时和下行配置开销是否处于可部署范围。\n"
    )
    lines.append("窗口级观测包括 gateway-SF airtime pressure、RSSI margin、gateway diversity、same-SF overlap pressure。\n")

    lines.append("## 2. 方法级窗口风险摘要\n")
    lines.append("| 场景 | 方法 | seeds | P95 bucket load | 低 margin<3dB | 单网关率 | P95 same-SF overlap | 动作数 | runtime(s) | 下行开销(bytes) |\n")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in sorted(m_summary, key=lambda r: (r["scenario"], r["method"])):
        if row["method"] not in {"ADR", "DR-CIGMA", "AirTime-Bal-SLA08", "FADR-SLA08", "EXPLoRa-C-SLA08"}:
            continue
        lines.append(
            f"| {row['scenario']} | {row['method']} | {int(row['num_seeds'])} | "
            f"{float(row['mean_p95_bucket_load']):.4f} | {pct(float(row['mean_low_margin_3db_rate']))} | "
            f"{pct(float(row['mean_single_gateway_rate']))} | {float(row['mean_same_sf_overlap_p95']):.2f} | "
            f"{float(row['mean_actions']):.1f} | {float(row['mean_runtime_s']):.1f} | "
            f"{float(row['mean_downlink_overhead_bytes']):.0f} |\n"
        )

    lines.append("## 3. DR-CIGMA 相对 ADR 的窗口级变化\n")
    lines.append("| 场景 | seeds | Δmean bucket | ΔP95 bucket | Δlow-margin<3dB | Δsingle-gw | ΔP95 overlap | ΔLoRaSim nominal PDR | runtime/epoch |\n")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in pair_summary:
        lines.append(
            f"| {row['scenario']} | {int(row['num_seeds'])} | "
            f"{float(row['delta_mean_bucket_load']):+.4f} | {float(row['delta_p95_bucket_load']):+.4f} | "
            f"{pp(float(row['delta_low_margin_3db_rate']))} | {pp(float(row['delta_single_gateway_rate']))} | "
            f"{float(row['delta_same_sf_overlap_p95']):+.2f} | {pp(float(row['delta_nominal_pdr_lorasim']))} | "
            f"{float(row['mean_runtime_to_epoch_ratio']):.3f} |\n"
        )

    lines.append("## 4. 对系统真实性风险的结论\n")
    lines.append(
        "Step54 能支持的结论是：DR-CIGMA 的风险项不是离线仿真里不可观测的抽象量；"
        "它们可以在控制窗口级由 packet metadata 计算，并且控制动作规模对应的下行开销约为几 KB 以内。"
        "这增强了 deployability discussion 和 reproducibility artifact 的可信度。\n"
    )
    lines.append(
        "Step54 不能支持的结论是：本文已经完成真实物理闭环部署。正文必须使用"
        "“sequential replay/emulation”或“closed-loop readiness audit”，不能写成 physical deployment。\n"
    )
    lines.append(
        "运行时方面，当前 Python 原型在 n480 上仍偏重。论文中应说明该实现未做工程优化，"
        "并把 runtime 作为可部署性边界报告；若要进一步补强，需要 C++/增量化实现或更长控制周期假设。\n"
    )
    REPORT.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    manifests = collect_manifest_rows()
    window_rows: list[dict[str, object]] = []
    for m in manifests:
        path = ROOT / m["events_csv"]
        window_rows.extend(window_metrics(path, m["scenario_id"], int(float(m["seed"])), m["method_norm"]))
    summary = summarize_windows(window_rows, manifests)
    pairs = paired_dr_vs_adr(summary)
    pair_summary = aggregate_pairs(pairs)
    m_summary = method_summary(summary)
    write_csv(OUT / "window_metrics.csv", window_rows)
    write_csv(OUT / "method_window_summary.csv", m_summary)
    write_csv(OUT / "dr_vs_adr_window_pairs.csv", pairs)
    write_csv(OUT / "dr_vs_adr_window_pair_summary.csv", pair_summary)
    make_report(m_summary, pair_summary)
    print(f"[Step54] manifests={len(manifests)} windows={len(window_rows)}")
    print(f"[Step54] wrote {OUT}")
    print(f"[Step54] wrote {REPORT}")


if __name__ == "__main__":
    main()
