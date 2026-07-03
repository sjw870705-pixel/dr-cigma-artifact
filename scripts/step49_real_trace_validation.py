#!/usr/bin/env python3
"""Step49: real-trace system-realism validation from LoED.

This step does not pretend to be a physical A/B testbed.  It uses the existing
LoED real LoRaWAN trace tables to validate the physical mechanisms that
DR-CIGMA relies on:

  1. SNR sensitivity margin vs CRC/decode success;
  2. capture/interference screening from overlapping real packets;
  3. gateway-reception diversity/multiplicity from real logs;
  4. calibration parameters that can be used by dense replay.
"""

from __future__ import annotations

import csv
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable


ROOT = Path(".")
PACKETS = ROOT / "data/processed/loed_packets_dedup.csv"
RAW_PACKETS = ROOT / "data/processed/loed_packets.csv"
PRESSURES = ROOT / "data/processed/loed_packet_pressures_dedup.csv"
EDGES = ROOT / "data/processed/loed_conflict_edges_sample_dedup.csv"
OUT_DIR = ROOT / "results/mvp/step49_real_trace_validation"
REPORT = ROOT / "paper_draft/dr_cigma_step49_real_system_validation_report_cn.md"

REQ_SNR = {7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}
MARGIN_BINS = [(-math.inf, -10.0), (-10.0, -5.0), (-5.0, 0.0), (0.0, 5.0), (5.0, 10.0), (10.0, 15.0), (15.0, math.inf)]


def read_csv(path: Path) -> Iterable[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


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


def f(value: object, default: float = float("nan")) -> float:
    try:
        if value in ("", None):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def i(value: object, default: int = -1) -> int:
    try:
        if value in ("", None):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def mean(values: list[float]) -> float:
    values = [value for value in values if math.isfinite(value)]
    return statistics.mean(values) if values else float("nan")


def percentile(values: list[float], p: float) -> float:
    values = sorted(value for value in values if math.isfinite(value))
    if not values:
        return float("nan")
    pos = (len(values) - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return values[lo]
    return values[lo] * (hi - pos) + values[hi] * (pos - lo)


def margin_bin(value: float) -> str:
    for lo, hi in MARGIN_BINS:
        if lo <= value < hi:
            left = "-inf" if lo == -math.inf else f"{lo:.0f}"
            right = "inf" if hi == math.inf else f"{hi:.0f}"
            return f"[{left},{right})"
    return "NA"


def auc(labels: list[int], scores: list[float]) -> float:
    pairs = [(score, label) for score, label in zip(scores, labels) if math.isfinite(score)]
    pos = sum(1 for _score, label in pairs if label == 1)
    neg = sum(1 for _score, label in pairs if label == 0)
    if pos == 0 or neg == 0:
        return float("nan")
    pairs.sort(key=lambda item: item[0])
    rank_sum = 0.0
    idx = 0
    rank = 1
    while idx < len(pairs):
        j = idx
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[idx][0]:
            j += 1
        avg_rank = (rank + rank + (j - idx)) / 2.0
        for k in range(idx, j + 1):
            if pairs[k][1] == 1:
                rank_sum += avg_rank
        rank += j - idx + 1
        idx = j + 1
    return (rank_sum - pos * (pos + 1) / 2.0) / (pos * neg)


def pearson(x: list[float], y: list[float]) -> float:
    pairs = [(a, b) for a, b in zip(x, y) if math.isfinite(a) and math.isfinite(b)]
    if len(pairs) < 2:
        return float("nan")
    xs, ys = zip(*pairs)
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    sx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    sy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if sx <= 1e-15 or sy <= 1e-15:
        return float("nan")
    return sum((a - mx) * (b - my) for a, b in pairs) / (sx * sy)


def dataset_summary() -> list[dict[str, object]]:
    counters: dict[str, Counter[str]] = {
        "sf": Counter(),
        "gateway": Counter(),
        "source_file": Counter(),
        "crc": Counter(),
        "device_valid": Counter(),
    }
    rssi_values: list[float] = []
    snr_values: list[float] = []
    margins: list[float] = []
    packets = 0
    valid_devices: set[str] = set()
    for row in read_csv(PACKETS):
        packets += 1
        sf = i(row.get("sf"))
        counters["sf"][str(sf)] += 1
        counters["gateway"][row.get("gateway_id", "")] += 1
        counters["source_file"][row.get("source_file", "")] += 1
        crc_ok = i(row.get("crc_ok"), 0)
        counters["crc"][str(crc_ok)] += 1
        did = row.get("device_id", "")
        valid = did not in {"", "-1"} and i(row.get("valid_decoded_device"), 0) == 1
        counters["device_valid"]["valid" if valid else "invalid_or_undecoded"] += 1
        if valid:
            valid_devices.add(did)
        rssi = f(row.get("rssi"))
        snr = f(row.get("snr"))
        if math.isfinite(rssi):
            rssi_values.append(rssi)
        if math.isfinite(snr):
            snr_values.append(snr)
        if sf in REQ_SNR and math.isfinite(snr):
            margins.append(snr - REQ_SNR[sf])
    return [
        {
            "packets": packets,
            "crc_success": counters["crc"]["1"],
            "crc_failure": counters["crc"]["0"],
            "crc_success_rate": counters["crc"]["1"] / max(packets, 1),
            "valid_devices": len(valid_devices),
            "gateways": len([key for key in counters["gateway"] if key]),
            "source_files": len([key for key in counters["source_file"] if key]),
            "rssi_mean": mean(rssi_values),
            "rssi_p05": percentile(rssi_values, 0.05),
            "rssi_p50": percentile(rssi_values, 0.50),
            "rssi_p95": percentile(rssi_values, 0.95),
            "snr_mean": mean(snr_values),
            "snr_p05": percentile(snr_values, 0.05),
            "snr_p50": percentile(snr_values, 0.50),
            "snr_p95": percentile(snr_values, 0.95),
            "margin_mean": mean(margins),
            "margin_p05": percentile(margins, 0.05),
            "margin_p50": percentile(margins, 0.50),
            "margin_p95": percentile(margins, 0.95),
        }
    ]


def sensitivity_calibration() -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    bin_groups: dict[tuple[str, int], list[dict[str, float]]] = defaultdict(list)
    sf_groups: dict[int, list[dict[str, float]]] = defaultdict(list)
    labels: list[int] = []
    margin_scores: list[float] = []
    rssi_scores: list[float] = []
    snr_scores: list[float] = []
    low_margin_flags: list[float] = []

    for row in read_csv(PACKETS):
        sf = i(row.get("sf"))
        snr = f(row.get("snr"))
        rssi = f(row.get("rssi"))
        crc_ok = i(row.get("crc_ok"), 0)
        if sf not in REQ_SNR or not math.isfinite(snr):
            continue
        margin = snr - REQ_SNR[sf]
        item = {"crc_ok": float(crc_ok), "snr": snr, "rssi": rssi, "margin": margin}
        bin_groups[(margin_bin(margin), sf)].append(item)
        sf_groups[sf].append(item)
        labels.append(crc_ok)
        margin_scores.append(margin)
        rssi_scores.append(rssi)
        snr_scores.append(snr)
        low_margin_flags.append(1.0 if margin < 0.0 else 0.0)

    bin_rows: list[dict[str, object]] = []
    for (bin_name, sf), items in sorted(bin_groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if len(items) < 30:
            continue
        bin_rows.append(
            {
                "sf": sf,
                "margin_bin": bin_name,
                "packets": len(items),
                "crc_success_rate": mean([item["crc_ok"] for item in items]),
                "failure_rate": 1.0 - mean([item["crc_ok"] for item in items]),
                "mean_margin_db": mean([item["margin"] for item in items]),
                "mean_snr_db": mean([item["snr"] for item in items]),
                "mean_rssi_dbm": mean([item["rssi"] for item in items]),
            }
        )

    sf_rows: list[dict[str, object]] = []
    for sf, items in sorted(sf_groups.items()):
        sf_rows.append(
            {
                "sf": sf,
                "packets": len(items),
                "crc_success_rate": mean([item["crc_ok"] for item in items]),
                "failure_rate": 1.0 - mean([item["crc_ok"] for item in items]),
                "mean_margin_db": mean([item["margin"] for item in items]),
                "low_margin_fraction": mean([1.0 if item["margin"] < 0.0 else 0.0 for item in items]),
                "mean_snr_db": mean([item["snr"] for item in items]),
                "mean_rssi_dbm": mean([item["rssi"] for item in items]),
            }
        )

    metric_rows = [
        {
            "metric": "sensitivity_margin_vs_success",
            "n": len(labels),
            "auc": auc(labels, margin_scores),
            "pearson": pearson(margin_scores, [float(label) for label in labels]),
            "success_rate_low_margin": mean([float(label) for label, flag in zip(labels, low_margin_flags) if flag > 0.5]),
            "success_rate_nonlow_margin": mean([float(label) for label, flag in zip(labels, low_margin_flags) if flag <= 0.5]),
        },
        {
            "metric": "snr_vs_success",
            "n": len(labels),
            "auc": auc(labels, snr_scores),
            "pearson": pearson(snr_scores, [float(label) for label in labels]),
        },
        {
            "metric": "rssi_vs_success",
            "n": len(labels),
            "auc": auc(labels, rssi_scores),
            "pearson": pearson(rssi_scores, [float(label) for label in labels]),
        },
    ]
    return bin_rows, sf_rows, metric_rows


def pressure_auc() -> list[dict[str, object]]:
    labels: list[int] = []
    scores: dict[str, list[float]] = defaultdict(list)
    for row in read_csv(PRESSURES):
        failure = i(row.get("failure"), 0)
        labels.append(failure)
        for key in ["binary_pressure", "weighted_pressure", "capture_pressure", "overlap_count", "overlap_time_s"]:
            scores[key].append(f(row.get(key), 0.0))
    rows = []
    for key, values in scores.items():
        rows.append(
            {
                "risk_score": key,
                "n": len(labels),
                "failure_rate": mean([float(label) for label in labels]),
                "auc_for_failure": auc(labels, values),
                "pearson_for_failure": pearson(values, [float(label) for label in labels]),
                "score_mean_success": mean([score for score, label in zip(values, labels) if label == 0]),
                "score_mean_failure": mean([score for score, label in zip(values, labels) if label == 1]),
            }
        )
    return rows


def capture_interference() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    condition_groups: dict[tuple[str, str, str], list[dict[str, float]]] = defaultdict(list)
    labels: list[int] = []
    flags: list[int] = []
    for row in read_csv(EDGES):
        sf_t = i(row.get("sf_target"))
        sf_j = i(row.get("sf_interferer"))
        same_sf = "same_sf" if sf_t == sf_j else "inter_sf"
        overlap = f(row.get("overlap_frac"), 0.0)
        overlap_group = "high_overlap" if overlap >= 0.5 else "partial_overlap" if overlap >= 0.1 else "low_overlap"
        rssi_gap = f(row.get("rssi_target")) - f(row.get("rssi_interferer"))
        if sf_t == sf_j:
            power_group = "target_stronger" if rssi_gap >= 6.0 else "similar" if rssi_gap > -6.0 else "target_weaker"
        else:
            power_group = "target_stronger" if rssi_gap >= 0.0 else "target_weaker"
        success = i(row.get("crc_ok_target"), 0)
        failure = 1 - success
        capture_risk = f(row.get("capture_risk"), 0.0)
        high_pressure = int(overlap >= 0.25 and capture_risk >= 0.5)
        condition_groups[(same_sf, overlap_group, power_group)].append(
            {
                "success": float(success),
                "failure": float(failure),
                "overlap_frac": overlap,
                "rssi_gap_db": rssi_gap,
                "capture_risk": capture_risk,
                "capture_weight": f(row.get("capture_weight"), 0.0),
            }
        )
        labels.append(failure)
        flags.append(high_pressure)

    rows: list[dict[str, object]] = []
    for (same_sf, overlap_group, power_group), items in sorted(condition_groups.items()):
        if len(items) < 20:
            continue
        rows.append(
            {
                "sf_relation": same_sf,
                "overlap_group": overlap_group,
                "power_group": power_group,
                "edges": len(items),
                "target_success_rate": mean([item["success"] for item in items]),
                "target_failure_rate": mean([item["failure"] for item in items]),
                "mean_overlap_frac": mean([item["overlap_frac"] for item in items]),
                "mean_rssi_gap_db": mean([item["rssi_gap_db"] for item in items]),
                "mean_capture_risk": mean([item["capture_risk"] for item in items]),
            }
        )

    tp = sum(1 for flag, label in zip(flags, labels) if flag and label)
    fp = sum(1 for flag, label in zip(flags, labels) if flag and not label)
    tn = sum(1 for flag, label in zip(flags, labels) if not flag and not label)
    fn = sum(1 for flag, label in zip(flags, labels) if not flag and label)
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2.0 * precision * recall / (precision + recall) if math.isfinite(precision) and math.isfinite(recall) and precision + recall else float("nan")
    odds_ratio = (tp * tn) / max(fp * fn, 1)
    screening_rows = [
        {
            "screening_rule": "overlap_frac>=0.25 and capture_risk>=0.5",
            "n_edges": len(labels),
            "target_failure_rate": mean([float(label) for label in labels]),
            "flag_rate": mean([float(flag) for flag in flags]),
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "odds_ratio": odds_ratio,
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
        }
    ]
    return rows, screening_rows


def gateway_diversity() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    # Decoded-frame diversity from raw gateway logs.
    groups: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in read_csv(RAW_PACKETS):
        did = row.get("device_id", "")
        fcnt = row.get("frame_counter", "")
        if did in {"", "-1"} or fcnt in {"", "-1"}:
            continue
        key = (row.get("source_file", ""), did, fcnt)
        sf = i(row.get("sf"))
        snr = f(row.get("snr"))
        margin = snr - REQ_SNR[sf] if sf in REQ_SNR and math.isfinite(snr) else float("nan")
        item = groups.setdefault(
            key,
            {
                "gateways": set(),
                "crc_any": 0,
                "rssi": [],
                "snr": [],
                "margin": [],
            },
        )
        item["gateways"].add(row.get("gateway_id", ""))
        item["crc_any"] = max(int(item["crc_any"]), i(row.get("crc_ok"), 0))
        item["rssi"].append(f(row.get("rssi")))
        item["snr"].append(snr)
        item["margin"].append(margin)

    diversity_groups: dict[int, list[dict[str, float]]] = defaultdict(list)
    for item in groups.values():
        d = len([gw for gw in item["gateways"] if gw])
        diversity_groups[d].append(
            {
                "crc_any": float(item["crc_any"]),
                "rssi": mean(item["rssi"]),
                "snr": mean(item["snr"]),
                "margin": mean(item["margin"]),
                "low_margin": 1.0 if mean(item["margin"]) < 0.0 else 0.0,
            }
        )

    rows: list[dict[str, object]] = []
    for diversity, items in sorted(diversity_groups.items()):
        rows.append(
            {
                "gateway_diversity": diversity,
                "decoded_frame_groups": len(items),
                "crc_any_success_rate": mean([item["crc_any"] for item in items]),
                "mean_rssi_dbm": mean([item["rssi"] for item in items]),
                "mean_snr_db": mean([item["snr"] for item in items]),
                "mean_margin_db": mean([item["margin"] for item in items]),
                "low_margin_fraction": mean([item["low_margin"] for item in items]),
            }
        )

    # Dedup multiplicity can include multiple gateway receptions and repeated
    # raw rows. Use it only as a reception-multiplicity proxy.
    mult_groups: dict[int, list[dict[str, float]]] = defaultdict(list)
    for row in read_csv(PACKETS):
        mult = max(1, i(row.get("dedup_size"), 1))
        sf = i(row.get("sf"))
        snr = f(row.get("snr"))
        margin = snr - REQ_SNR[sf] if sf in REQ_SNR and math.isfinite(snr) else float("nan")
        mult_groups[min(mult, 6)].append(
            {
                "crc_ok": float(i(row.get("crc_ok"), 0)),
                "rssi": f(row.get("rssi")),
                "snr": snr,
                "margin": margin,
            }
        )
    mult_rows: list[dict[str, object]] = []
    for mult, items in sorted(mult_groups.items()):
        mult_rows.append(
            {
                "dedup_multiplicity_capped": mult,
                "packets": len(items),
                "crc_success_rate": mean([item["crc_ok"] for item in items]),
                "mean_rssi_dbm": mean([item["rssi"] for item in items]),
                "mean_snr_db": mean([item["snr"] for item in items]),
                "mean_margin_db": mean([item["margin"] for item in items]),
            }
        )
    return rows, mult_rows


def calibration_parameters(summary: list[dict[str, object]], sf_rows: list[dict[str, object]], pressure_rows: list[dict[str, object]]) -> list[dict[str, object]]:
    s = summary[0]
    rows = [
        {"item": "rssi_mean_dbm", "value": s["rssi_mean"], "use_in_replay": "path-loss intercept / shadowing calibration"},
        {"item": "rssi_p05_dbm", "value": s["rssi_p05"], "use_in_replay": "edge-device RSSI tail"},
        {"item": "rssi_p95_dbm", "value": s["rssi_p95"], "use_in_replay": "near-device RSSI tail"},
        {"item": "snr_mean_db", "value": s["snr_mean"], "use_in_replay": "sensitivity model"},
        {"item": "snr_p05_db", "value": s["snr_p05"], "use_in_replay": "weak-link tail"},
        {"item": "margin_p05_db", "value": s["margin_p05"], "use_in_replay": "under-sensitivity risk budget"},
    ]
    for row in sf_rows:
        rows.append(
            {
                "item": f"sf{row['sf']}_crc_success_rate",
                "value": row["crc_success_rate"],
                "use_in_replay": "per-SF decoding prior",
            }
        )
    for row in pressure_rows:
        if row["risk_score"] in {"weighted_pressure", "capture_pressure"}:
            rows.append(
                {
                    "item": f"{row['risk_score']}_auc_for_failure",
                    "value": row["auc_for_failure"],
                    "use_in_replay": "interference screening quality",
                }
            )
    return rows


def fmt(value: object, digits: int = 3) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return "NA"
    return f"{number:.{digits}f}"


def write_report(
    summary: list[dict[str, object]],
    sensitivity_metrics: list[dict[str, object]],
    sensitivity_bins: list[dict[str, object]],
    sf_rows: list[dict[str, object]],
    pressure_rows: list[dict[str, object]],
    capture_rows: list[dict[str, object]],
    screening_rows: list[dict[str, object]],
    diversity_rows: list[dict[str, object]],
    multiplicity_rows: list[dict[str, object]],
    calibration_rows: list[dict[str, object]],
) -> None:
    s = summary[0]
    lines = [
        "# DR-CIGMA Real-System Validation Report\n\n",
        "本报告补充系统真实性证据。由于当前电脑环境没有真实 LoRaWAN 网关、终端节点和 network-server 日志，本步骤不能完成物理 testbed A/B 闭环；但仓库中已有 LoED 真实 LoRaWAN 网关 trace，因此本报告完成 `real trace mechanism validation` 和 `real-calibrated replay inputs`。这可以显著补强系统真实性，但不能完全替代后续硬件 testbed。\n\n",
        "## 1. Feasibility and Difficulty Assessment\n\n",
        "| Validation layer | Local completion | Difficulty | Need user/hardware? |\n",
        "|---|---|---|---|\n",
        "| Real trace mechanism validation | Completed with LoED | Low | No |\n",
        "| Sensitivity-margin calibration | Completed with LoED CRC/SNR/SF | Low | No |\n",
        "| Capture/interference screening | Completed with LoED overlap edges | Medium | No |\n",
        "| Gateway diversity validation | Completed as gateway-log diversity/multiplicity proxy | Medium | No |\n",
        "| Physical LoRaWAN testbed A/B | Not executable on this PC alone | High | Yes: 2-3 gateways, 15-30+ nodes, network server logs |\n",
        "| Real-calibrated dense replay | Calibration inputs extracted; full replay calibration remains next step | Medium-High | No for software; stronger with hardware logs |\n\n",
        "## 2. LoED Real Trace Summary\n\n",
        "| Packets | CRC success | CRC failure | Success rate | Valid devices | Gateways | RSSI mean | SNR mean | Margin p05/p50/p95 |\n",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n",
        f"| {s['packets']} | {s['crc_success']} | {s['crc_failure']} | {fmt(s['crc_success_rate'])} | {s['valid_devices']} | {s['gateways']} | {fmt(s['rssi_mean'])} | {fmt(s['snr_mean'])} | {fmt(s['margin_p05'])}/{fmt(s['margin_p50'])}/{fmt(s['margin_p95'])} |\n\n",
        "## 3. Sensitivity-Margin Calibration\n\n",
        "LoED 提供真实网关侧 `SNR/SF/CRC` 字段，因此可以验证 under-sensitivity proxy 的物理合理性。这里的成功率是网关日志中的 CRC/decode success rate，不是设备端 generated-packet PDR。\n\n",
        "| Metric | N | AUC | Pearson | Low-margin success | Non-low-margin success |\n",
        "|---|---:|---:|---:|---:|---:|\n",
    ]
    for row in sensitivity_metrics:
        lines.append(
            f"| {row['metric']} | {row['n']} | {fmt(row.get('auc'))} | {fmt(row.get('pearson'))} | "
            f"{fmt(row.get('success_rate_low_margin'))} | {fmt(row.get('success_rate_nonlow_margin'))} |\n"
        )
    lines.append("\n### Per-SF Summary\n\n")
    lines.append("| SF | Packets | CRC success | Failure | Mean margin | Low-margin fraction |\n")
    lines.append("|---:|---:|---:|---:|---:|---:|\n")
    for row in sf_rows:
        lines.append(
            f"| {row['sf']} | {row['packets']} | {fmt(row['crc_success_rate'])} | {fmt(row['failure_rate'])} | "
            f"{fmt(row['mean_margin_db'])} | {fmt(row['low_margin_fraction'])} |\n"
        )
    lines.append("\n### Margin Bins (selected)\n\n")
    lines.append("| SF | Margin bin | Packets | CRC success | Failure | Mean SNR | Mean RSSI |\n")
    lines.append("|---:|---|---:|---:|---:|---:|---:|\n")
    for row in sensitivity_bins[:36]:
        lines.append(
            f"| {row['sf']} | {row['margin_bin']} | {row['packets']} | {fmt(row['crc_success_rate'])} | "
            f"{fmt(row['failure_rate'])} | {fmt(row['mean_snr_db'])} | {fmt(row['mean_rssi_dbm'])} |\n"
        )

    lines.extend(
        [
            "\n## 4. Capture / Interference Screening\n\n",
            "该实验使用真实 overlap edges，检验 capture-aware pressure 是否能作为结构性高风险筛选信号。结论应写成 screening signal，而不是精确 interference predictor。\n\n",
            "| Score | N | Failure rate | AUC for failure | Success mean score | Failure mean score |\n",
            "|---|---:|---:|---:|---:|---:|\n",
        ]
    )
    for row in pressure_rows:
        lines.append(
            f"| {row['risk_score']} | {row['n']} | {fmt(row['failure_rate'])} | {fmt(row['auc_for_failure'])} | "
            f"{fmt(row['score_mean_success'])} | {fmt(row['score_mean_failure'])} |\n"
        )
    lines.append("\n### Controlled-by-trace Collision Conditions\n\n")
    lines.append("| SF relation | Overlap | Power group | Edges | Target success | Failure | Mean gap | Capture risk |\n")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|\n")
    for row in capture_rows[:36]:
        lines.append(
            f"| {row['sf_relation']} | {row['overlap_group']} | {row['power_group']} | {row['edges']} | "
            f"{fmt(row['target_success_rate'])} | {fmt(row['target_failure_rate'])} | {fmt(row['mean_rssi_gap_db'])} | {fmt(row['mean_capture_risk'])} |\n"
        )
    lines.append("\n### High-pressure Screening Rule\n\n")
    lines.append("| Rule | Flag rate | Precision | Recall | F1 | Odds ratio |\n")
    lines.append("|---|---:|---:|---:|---:|---:|\n")
    for row in screening_rows:
        lines.append(
            f"| {row['screening_rule']} | {fmt(row['flag_rate'])} | {fmt(row['precision'])} | {fmt(row['recall'])} | "
            f"{fmt(row['f1'])} | {fmt(row['odds_ratio'])} |\n"
        )

    lines.extend(
        [
            "\n## 5. Gateway Diversity Validation\n\n",
            "LoED 的公开 trace 不是设备端 generated-packet log，因此这里不能直接给出 diversity 对真实 PDR 的因果影响。我们报告两个可审计代理：decoded-frame distinct-gateway diversity，以及 dedup reception multiplicity 与 CRC success 的关系。\n\n",
            "| Gateway diversity | Decoded frame groups | CRC-any success | Mean RSSI | Mean SNR | Mean margin | Low-margin fraction |\n",
            "|---:|---:|---:|---:|---:|---:|---:|\n",
        ]
    )
    for row in diversity_rows:
        lines.append(
            f"| {row['gateway_diversity']} | {row['decoded_frame_groups']} | {fmt(row['crc_any_success_rate'])} | "
            f"{fmt(row['mean_rssi_dbm'])} | {fmt(row['mean_snr_db'])} | {fmt(row['mean_margin_db'])} | {fmt(row['low_margin_fraction'])} |\n"
        )
    lines.append("\n### Reception Multiplicity Proxy\n\n")
    lines.append("| Dedup multiplicity | Packets | CRC success | Mean RSSI | Mean SNR | Mean margin |\n")
    lines.append("|---:|---:|---:|---:|---:|---:|\n")
    for row in multiplicity_rows:
        lines.append(
            f"| {row['dedup_multiplicity_capped']} | {row['packets']} | {fmt(row['crc_success_rate'])} | "
            f"{fmt(row['mean_rssi_dbm'])} | {fmt(row['mean_snr_db'])} | {fmt(row['mean_margin_db'])} |\n"
        )

    lines.extend(
        [
            "\n## 6. Real-Calibrated Replay Inputs\n\n",
            "| Calibration item | Value | Use in replay |\n",
            "|---|---:|---|\n",
        ]
    )
    for row in calibration_rows:
        lines.append(f"| {row['item']} | {fmt(row['value'])} | {row['use_in_replay']} |\n")

    lines.extend(
        [
            "\n## 7. What Is Resolved and What Remains\n\n",
            "- Resolved: under-sensitivity risk has real-trace support through SNR margin and CRC success; this directly supports base-link safety and weak-link budgets.\n",
            "- Partly resolved: capture/interference pressure is supported as a structural screening signal. It should not be claimed as an accurate standalone interference predictor.\n",
            "- Partly resolved: gateway diversity is visible in real gateway logs, but LoED lacks full device-generated packet logs, so diversity-vs-PDR should be phrased carefully.\n",
            "- Not resolved by this PC-only experiment: physical network-server closed loop, real downlink/configuration overhead, and ADR/AirTime/FADR/DR-CIGMA A/B testbed comparison.\n\n",
            "## 8. Required User-Side Hardware Step\n\n",
            "To fully eliminate the system-realism risk for TOSN/strong-Q1, the remaining experiment needs real hardware/logs:\n\n",
            "| Requirement | Minimum | Strong version |\n",
            "|---|---:|---:|\n",
            "| Gateways | 2 | 3 |\n",
            "| End devices | 15-20 | 30-50 |\n",
            "| Alternating windows | 10+ | 20+ over 7-14 days |\n",
            "| Methods | ADR, AirTime-Bal, FADR-style, DR-CIGMA | plus EXPLoRa-C-style |\n",
            "| Logs | device seq_no + network-server RSSI/SNR/SF/gateway | plus downlink/config logs |\n\n",
            "如果你能提供这些真实日志，我可以直接写解析脚本、计算 Real-1 到 Real-6 表格，并把真实 A/B 结果并入论文实验章节。\n\n",
            "## 9. Artifacts\n\n",
            "- Dataset summary: `results/mvp/step49_real_trace_validation/real_trace_dataset_summary.csv`\n",
            "- Sensitivity bins: `results/mvp/step49_real_trace_validation/sensitivity_margin_bins.csv`\n",
            "- Per-SF sensitivity: `results/mvp/step49_real_trace_validation/sensitivity_sf_summary.csv`\n",
            "- Pressure AUC: `results/mvp/step49_real_trace_validation/pressure_auc.csv`\n",
            "- Capture conditions: `results/mvp/step49_real_trace_validation/capture_condition_summary.csv`\n",
            "- Gateway diversity: `results/mvp/step49_real_trace_validation/gateway_diversity_summary.csv`\n",
            "- Calibration inputs: `results/mvp/step49_real_trace_validation/real_calibration_parameters.csv`\n",
        ]
    )
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("".join(lines), encoding="utf-8-sig")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = dataset_summary()
    sensitivity_bins, sf_rows, sensitivity_metrics = sensitivity_calibration()
    pressure_rows = pressure_auc()
    capture_rows, screening_rows = capture_interference()
    diversity_rows, multiplicity_rows = gateway_diversity()
    calibration_rows = calibration_parameters(summary, sf_rows, pressure_rows)

    write_csv(OUT_DIR / "real_trace_dataset_summary.csv", summary)
    write_csv(OUT_DIR / "sensitivity_margin_bins.csv", sensitivity_bins)
    write_csv(OUT_DIR / "sensitivity_sf_summary.csv", sf_rows)
    write_csv(OUT_DIR / "sensitivity_metric_summary.csv", sensitivity_metrics)
    write_csv(OUT_DIR / "pressure_auc.csv", pressure_rows)
    write_csv(OUT_DIR / "capture_condition_summary.csv", capture_rows)
    write_csv(OUT_DIR / "capture_screening_summary.csv", screening_rows)
    write_csv(OUT_DIR / "gateway_diversity_summary.csv", diversity_rows)
    write_csv(OUT_DIR / "gateway_multiplicity_summary.csv", multiplicity_rows)
    write_csv(OUT_DIR / "real_calibration_parameters.csv", calibration_rows)
    write_report(
        summary,
        sensitivity_metrics,
        sensitivity_bins,
        sf_rows,
        pressure_rows,
        capture_rows,
        screening_rows,
        diversity_rows,
        multiplicity_rows,
        calibration_rows,
    )
    print(f"wrote {OUT_DIR}")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
