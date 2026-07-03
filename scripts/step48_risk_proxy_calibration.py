#!/usr/bin/env python3
"""Step48-P1: risk proxy calibration and diagnostic.

This diagnostic checks whether the structural risk proxies used by DR-CIGMA
track the external ns-3 replay risks. It is intentionally lightweight: the
goal is not to train another model, but to quantify rank agreement, scale
error, and SLA-violation detection quality for interference and
under-sensitivity risks.
"""

from __future__ import annotations

import csv
import math
import re
import statistics
import sys
from pathlib import Path
from types import SimpleNamespace

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27
import step47_sla_clipped_baselines as s47


ROOT = Path(".")
OUT_DIR = ROOT / "results/mvp/step48_supplementary"
PAPER = ROOT / "paper_draft/dr_cigma_step48_supplementary_experiment_report_cn.md"

STATUS_SOURCES = [
    ROOT / "results/mvp/step44_combined_baseline_results/combined_ns3_status.csv",
    ROOT / "results/mvp/step47_prefix_sla_upper_bound_ns3_package/ns3_replay_status.csv",
]

MANIFEST_SOURCES = [
    ROOT / "results/mvp/step41_strong_baseline_samebatch_manifest/manifest.csv",
    ROOT / "results/mvp/step42_risk_b16_manifest/manifest.csv",
    ROOT / "results/mvp/step44_mechanism_baselines/manifest.csv",
    ROOT / "results/mvp/step47_prefix_sla_upper_bound/manifest.csv",
]

NAME_MAP = {
    "ADR-Random": "ADR",
    "DR-CIGMA-Full": "DR-CIGMA-Base",
    "DR-CIGMA-Step40RiskBudget": "DR-CIGMA-C",
    "DR-CIGMA-RiskB16": "DR-CIGMA",
    "DR-CIGMA-Step40Target": "DR-CIGMA-NB",
    "FADR-Budget": "FADR-B",
    "EXPLoRa-C-Budget": "EXPLoRa-C-B",
    "Equal-SF": "Equal-SF",
    "AirTime-Bal": "AirTime-Bal",
    "Cap-Greedy": "Cap-Greedy",
}

MAIN_METHODS = {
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
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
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


def f(row: dict[str, str], key: str, default: float = 0.0) -> float:
    try:
        return float(row.get(key, default))
    except (TypeError, ValueError):
        return default


def scenario_label(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def parse_scenario(scenario_id: str) -> SimpleNamespace:
    match = re.match(r"n(?P<n>\d+)_g(?P<g>\d+)_c(?P<c>\d+)_b(?P<b>\d+)", scenario_id)
    if not match:
        n = s47.scenario_size(scenario_id)
        return SimpleNamespace(num_devices=n, num_gateways=3, num_channels=1, max_actions=s47.default_budget(n))
    n = int(match.group("n"))
    return SimpleNamespace(
        num_devices=n,
        num_gateways=int(match.group("g")),
        num_channels=int(match.group("c")),
        max_actions=int(match.group("b")),
    )


def normalized_method(name: str) -> str:
    return NAME_MAP.get(name, name)


def ranks(values: list[float]) -> list[float]:
    indexed = sorted(enumerate(values), key=lambda item: item[1])
    out = [0.0 for _ in values]
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        rank = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            out[indexed[k][0]] = rank
        i = j + 1
    return out


def pearson(x: list[float], y: list[float]) -> float:
    if len(x) < 2 or len(y) < 2:
        return float("nan")
    mx = statistics.mean(x)
    my = statistics.mean(y)
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if sx <= 1e-15 or sy <= 1e-15:
        return float("nan")
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


def spearman(x: list[float], y: list[float]) -> float:
    return pearson(ranks(x), ranks(y))


def normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    lo = min(values)
    hi = max(values)
    if hi - lo <= 1e-15:
        return [0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def manifest_index() -> dict[tuple[str, int, str], dict[str, str]]:
    out: dict[tuple[str, int, str], dict[str, str]] = {}
    for path in MANIFEST_SOURCES:
        for row in read_csv(path):
            key = (row["scenario_id"], int(row["seed"]), normalized_method(row["method"]))
            if key not in out:
                out[key] = row
    return out


def status_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    seen: set[tuple[str, int, str, str]] = set()
    for path in STATUS_SOURCES:
        for row in read_csv(path):
            if row.get("status", "complete") != "complete":
                continue
            method = normalized_method(row["method"])
            key = (row["scenario_id"], int(row["seed"]), row["matrix"], method)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "scenario_id": row["scenario_id"],
                    "scenario": row.get("scenario", scenario_label(row["scenario_id"])),
                    "seed": int(row["seed"]),
                    "matrix": row["matrix"],
                    "method": method,
                    "generated": f(row, "generated"),
                    "pdr_ns3": f(row, "pdr"),
                    "interference_ns3": f(row, "interference_rate"),
                    "under_sensitivity_ns3": f(row, "under_sensitivity_rate"),
                }
            )
    return rows


def export_args_for(scenario_id: str) -> SimpleNamespace:
    spec = parse_scenario(scenario_id)
    return SimpleNamespace(
        sim_time=360.0,
        num_devices=spec.num_devices,
        num_gateways=spec.num_gateways,
        num_channels=spec.num_channels,
        max_actions=spec.max_actions,
        candidate_devices=240,
        safe_link_margin_db=0.0,
        safe_robust_margin_db=0.0,
        safe_under_sensitivity_risk=0.0,
        safe_airtime_utility_weight=0.0,
    )


def compute_proxy(row: dict[str, str], theta: s15.Theta) -> dict[str, float]:
    seed = int(row["seed"])
    devices_rows = s47.read_device_rows(Path(row["devices_csv"]))
    topology = s47.rows_to_topology(devices_rows, Path(row["gateways_csv"]), seed)
    devices = s47.rows_to_devices(devices_rows)
    args = export_args_for(row["scenario_id"])
    metrics = s15.evaluate_physical(devices, topology, args, theta)
    events = s15.build_events(devices, args.sim_time)
    margin_fail_sum = 0.0
    margin_fail_3db_sum = 0.0
    low_margin_sum = 0.0
    low_margin_3db_sum = 0.0
    margin_shortfall_sum = 0.0
    for event in events:
        margins = [topology.snr[event.did][gw.gid] - s15.REQ_SNR[event.sf] for gw in topology.gateways]
        best_margin = max(margins) if margins else -100.0
        # Sensitivity-risk proxy: probability that all gateways sit below a
        # soft decoding margin. This is structural and monotone in SF/margin.
        fail_prob = 1.0
        fail_prob_3db = 1.0
        for margin in margins:
            success = s15.sigmoid((margin - 0.0) / 2.5)
            success_3db = s15.sigmoid((margin - 3.0) / 2.5)
            fail_prob *= 1.0 - success
            fail_prob_3db *= 1.0 - success_3db
        margin_fail_sum += fail_prob
        margin_fail_3db_sum += fail_prob_3db
        low_margin_sum += 1.0 if best_margin < 0.0 else 0.0
        low_margin_3db_sum += 1.0 if best_margin < 3.0 else 0.0
        margin_shortfall_sum += max(0.0, 3.0 - best_margin)
    generated = max(float(metrics["generated"]), 1.0)
    return {
        "pdr_proxy": metrics["expected_pdr"],
        "interference_proxy": metrics["collision_rate"],
        "under_sensitivity_proxy": metrics["weak_link_failure_rate"],
        "pressure_proxy": metrics.get("mean_positive_pressure", 0.0),
        "p95_pressure_proxy": metrics.get("p95_positive_pressure", 0.0),
        "weighted_pressure_proxy": metrics.get("weighted_pressure_sum", 0.0) / generated,
        "margin_fail_proxy": margin_fail_sum / generated,
        "margin_fail_3db_proxy": margin_fail_3db_sum / generated,
        "low_margin_proxy": low_margin_sum / generated,
        "low_margin_3db_proxy": low_margin_3db_sum / generated,
        "margin_shortfall_proxy": margin_shortfall_sum / generated,
    }


def joined_rows() -> list[dict[str, object]]:
    manifests = manifest_index()
    nominal_theta, _robust_thetas, _shifted_theta = s27.theta_sets("strong")
    proxy_cache: dict[tuple[str, int, str], dict[str, float]] = {}
    out: list[dict[str, object]] = []
    for status in status_rows():
        key = (str(status["scenario_id"]), int(status["seed"]), str(status["method"]))
        manifest = manifests.get(key)
        if manifest is None:
            continue
        if key not in proxy_cache:
            proxy_cache[key] = compute_proxy(manifest, nominal_theta)
        proxy = proxy_cache[key]
        out.append(
            {
                **status,
                **proxy,
                "family": "main" if status["method"] in MAIN_METHODS else "prefix",
            }
        )
    return out


def summarize_correlations(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for row in rows:
        for family in ("all", str(row["family"])):
            groups.setdefault((str(row["scenario"]), str(row["matrix"]), family), []).append(row)
    out: list[dict[str, object]] = []
    risk_pairs = [
        ("interference", "interference_proxy", "interference_ns3"),
        ("under_sensitivity", "under_sensitivity_proxy", "under_sensitivity_ns3"),
    ]
    for (scenario, matrix, family), items in sorted(groups.items()):
        if len(items) < 3:
            continue
        for risk_name, proxy_key, ns3_key in risk_pairs:
            x = [float(item[proxy_key]) for item in items]
            y = [float(item[ns3_key]) for item in items]
            nx = normalize(x)
            ny = normalize(y)
            errors = [a - b for a, b in zip(x, y)]
            nerrors = [a - b for a, b in zip(nx, ny)]
            out.append(
                {
                    "scenario": scenario,
                    "matrix": matrix,
                    "family": family,
                    "risk": risk_name,
                    "n": len(items),
                    "pearson": pearson(x, y),
                    "spearman": spearman(x, y),
                    "mae_raw": statistics.mean(abs(e) for e in errors),
                    "rmse_raw": math.sqrt(statistics.mean(e * e for e in errors)),
                    "mae_minmax": statistics.mean(abs(e) for e in nerrors),
                    "rmse_minmax": math.sqrt(statistics.mean(e * e for e in nerrors)),
                }
            )
    return out


def summarize_candidate_proxy_correlations(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for row in rows:
        for family in ("all", str(row["family"])):
            groups.setdefault((str(row["scenario"]), str(row["matrix"]), family), []).append(row)
    candidates = {
        "interference": [
            "interference_proxy",
            "pressure_proxy",
            "p95_pressure_proxy",
            "weighted_pressure_proxy",
        ],
        "under_sensitivity": [
            "under_sensitivity_proxy",
            "margin_fail_proxy",
            "margin_fail_3db_proxy",
            "low_margin_proxy",
            "low_margin_3db_proxy",
            "margin_shortfall_proxy",
        ],
    }
    out: list[dict[str, object]] = []
    for (scenario, matrix, family), items in sorted(groups.items()):
        if len(items) < 3:
            continue
        for risk_name, proxy_keys in candidates.items():
            y_key = f"{risk_name}_ns3"
            y = [float(item[y_key]) for item in items]
            for proxy_key in proxy_keys:
                x = [float(item[proxy_key]) for item in items]
                nx = normalize(x)
                ny = normalize(y)
                nerrors = [a - b for a, b in zip(nx, ny)]
                out.append(
                    {
                        "scenario": scenario,
                        "matrix": matrix,
                        "family": family,
                        "risk": risk_name,
                        "proxy": proxy_key,
                        "n": len(items),
                        "pearson": pearson(x, y),
                        "spearman": spearman(x, y),
                        "mae_minmax": statistics.mean(abs(e) for e in nerrors),
                    }
                )
    out.sort(
        key=lambda row: (
            str(row["scenario"]),
            str(row["matrix"]),
            str(row["family"]),
            str(row["risk"]),
            -abs(float(row["spearman"])) if math.isfinite(float(row["spearman"])) else 999.0,
        )
    )
    return out


def summarize_violation_detection(rows: list[dict[str, object]], epsilon: float = 0.008) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for row in rows:
        for family in ("all", str(row["family"])):
            groups.setdefault((str(row["scenario"]), str(row["matrix"]), family), []).append(row)
    out: list[dict[str, object]] = []
    risk_pairs = [
        ("interference", "interference_proxy", "interference_ns3"),
        ("under_sensitivity", "under_sensitivity_proxy", "under_sensitivity_ns3"),
    ]
    for (scenario, matrix, family), items in sorted(groups.items()):
        adr = [item for item in items if item["method"] == "ADR"]
        if not adr:
            continue
        for risk_name, proxy_key, ns3_key in risk_pairs:
            proxy_tau = statistics.mean(float(item[proxy_key]) for item in adr) + epsilon
            ns3_tau = statistics.mean(float(item[ns3_key]) for item in adr) + epsilon
            tp = fp = tn = fn = 0
            for item in items:
                pred = float(item[proxy_key]) > proxy_tau
                actual = float(item[ns3_key]) > ns3_tau
                if pred and actual:
                    tp += 1
                elif pred and not actual:
                    fp += 1
                elif not pred and actual:
                    fn += 1
                else:
                    tn += 1
            precision = tp / (tp + fp) if tp + fp else float("nan")
            recall = tp / (tp + fn) if tp + fn else float("nan")
            f1 = 2.0 * precision * recall / (precision + recall) if math.isfinite(precision) and math.isfinite(recall) and precision + recall else float("nan")
            out.append(
                {
                    "scenario": scenario,
                    "matrix": matrix,
                    "family": family,
                    "risk": risk_name,
                    "epsilon_pp": epsilon * 100.0,
                    "n": len(items),
                    "proxy_tau": proxy_tau,
                    "ns3_tau": ns3_tau,
                    "tp": tp,
                    "fp": fp,
                    "tn": tn,
                    "fn": fn,
                    "precision": precision,
                    "recall": recall,
                    "f1": f1,
                    "violation_rate_proxy": (tp + fp) / len(items),
                    "violation_rate_ns3": (tp + fn) / len(items),
                }
            )
    return out


def summarize_structural_violation_detection(rows: list[dict[str, object]], epsilon: float = 0.008) -> list[dict[str, object]]:
    """Same diagnostic using the stronger structural proxy family.

    Interference uses weighted overlap pressure per generated event; under
    sensitivity uses a gateway-diversity margin-failure proxy.
    """

    groups: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for row in rows:
        for family in ("all", str(row["family"])):
            groups.setdefault((str(row["scenario"]), str(row["matrix"]), family), []).append(row)
    risk_pairs = [
        ("interference", "weighted_pressure_proxy", "interference_ns3"),
        ("under_sensitivity", "margin_fail_3db_proxy", "under_sensitivity_ns3"),
    ]
    out: list[dict[str, object]] = []
    for (scenario, matrix, family), items in sorted(groups.items()):
        adr = [item for item in items if item["method"] == "ADR"]
        if not adr:
            continue
        for risk_name, proxy_key, ns3_key in risk_pairs:
            proxy_tau = statistics.mean(float(item[proxy_key]) for item in adr) + epsilon
            ns3_tau = statistics.mean(float(item[ns3_key]) for item in adr) + epsilon
            tp = fp = tn = fn = 0
            for item in items:
                pred = float(item[proxy_key]) > proxy_tau
                actual = float(item[ns3_key]) > ns3_tau
                if pred and actual:
                    tp += 1
                elif pred and not actual:
                    fp += 1
                elif not pred and actual:
                    fn += 1
                else:
                    tn += 1
            precision = tp / (tp + fp) if tp + fp else float("nan")
            recall = tp / (tp + fn) if tp + fn else float("nan")
            f1 = 2.0 * precision * recall / (precision + recall) if math.isfinite(precision) and math.isfinite(recall) and precision + recall else float("nan")
            out.append(
                {
                    "scenario": scenario,
                    "matrix": matrix,
                    "family": family,
                    "risk": risk_name,
                    "proxy": proxy_key,
                    "epsilon_pp": epsilon * 100.0,
                    "n": len(items),
                    "proxy_tau": proxy_tau,
                    "ns3_tau": ns3_tau,
                    "tp": tp,
                    "fp": fp,
                    "tn": tn,
                    "fn": fn,
                    "precision": precision,
                    "recall": recall,
                    "f1": f1,
                    "violation_rate_proxy": (tp + fp) / len(items),
                    "violation_rate_ns3": (tp + fn) / len(items),
                }
            )
    return out


def summarize_delta_correlations(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    by_key = {
        (str(row["scenario"]), str(row["matrix"]), int(row["seed"]), str(row["method"])): row
        for row in rows
    }
    delta_rows: list[dict[str, object]] = []
    proxy_pairs = [
        ("interference", "weighted_pressure_proxy", "interference_ns3"),
        ("interference_original", "interference_proxy", "interference_ns3"),
        ("under_sensitivity", "margin_fail_3db_proxy", "under_sensitivity_ns3"),
        ("under_sensitivity_original", "under_sensitivity_proxy", "under_sensitivity_ns3"),
    ]
    for row in rows:
        adr = by_key.get((str(row["scenario"]), str(row["matrix"]), int(row["seed"]), "ADR"))
        if adr is None or row["method"] == "ADR":
            continue
        for risk_name, proxy_key, ns3_key in proxy_pairs:
            delta_rows.append(
                {
                    "scenario": row["scenario"],
                    "matrix": row["matrix"],
                    "family": row["family"],
                    "risk": risk_name,
                    "method": row["method"],
                    "seed": row["seed"],
                    "delta_proxy": float(row[proxy_key]) - float(adr[proxy_key]),
                    "delta_ns3": float(row[ns3_key]) - float(adr[ns3_key]),
                }
            )
    groups: dict[tuple[str, str, str, str], list[dict[str, object]]] = {}
    for row in delta_rows:
        for family in ("all", str(row["family"])):
            groups.setdefault((str(row["scenario"]), str(row["matrix"]), family, str(row["risk"])), []).append(row)
    out: list[dict[str, object]] = []
    for (scenario, matrix, family, risk_name), items in sorted(groups.items()):
        x = [float(item["delta_proxy"]) for item in items]
        y = [float(item["delta_ns3"]) for item in items]
        if len(x) < 3:
            continue
        nx = normalize(x)
        ny = normalize(y)
        nerrors = [a - b for a, b in zip(nx, ny)]
        out.append(
            {
                "scenario": scenario,
                "matrix": matrix,
                "family": family,
                "risk": risk_name,
                "n": len(items),
                "pearson_delta": pearson(x, y),
                "spearman_delta": spearman(x, y),
                "mae_delta_minmax": statistics.mean(abs(e) for e in nerrors),
                "delta_proxy_mean": statistics.mean(x),
                "delta_ns3_mean": statistics.mean(y),
            }
        )
    return out


def write_markdown(
    path: Path,
    corr: list[dict[str, object]],
    candidate_corr: list[dict[str, object]],
    delta_corr: list[dict[str, object]],
    detect: list[dict[str, object]],
    structural_detect: list[dict[str, object]],
    joined_count: int,
) -> None:
    def fmt(value: object) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if not math.isfinite(number):
            return "NA"
        return f"{number:.3f}"

    selected_corr = [
        row
        for row in corr
        if row["family"] in {"all", "main"}
    ]
    selected_detect = [
        row
        for row in detect
        if row["family"] in {"all", "main"}
    ]
    lines = [
        "# Step48-P1 Risk Proxy Calibration / Diagnostic\n\n",
        "本实验对齐内部结构风险代理与外部 ns-3 replay 指标，检查 DR-CIGMA 的风险约束是否具备可解释的预测基础，而不是事后筛选结果。\n\n",
        f"- Joined configurations: `{joined_count}`\n",
        "- Internal proxies: structural interference risk and under-sensitivity risk recomputed from exported configurations.\n",
        "- External labels: ns-3 replay interference failure rate and under-sensitivity failure rate.\n",
        "- SLA diagnostic threshold: ADR-relative `+0.8 pp` expected-risk threshold.\n\n",
        "## Table P1. Proxy-to-ns-3 Correlation\n\n",
        "| Scenario | Matrix | Set | Risk | N | Pearson | Spearman | Raw MAE | MinMax MAE |\n",
        "|---|---|---|---|---:|---:|---:|---:|---:|\n",
    ]
    for row in selected_corr:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {row['family']} | {row['risk']} | {row['n']} | "
            f"{fmt(row['pearson'])} | {fmt(row['spearman'])} | {fmt(row['mae_raw'])} | {fmt(row['mae_minmax'])} |\n"
        )
    lines.extend(
        [
            "\n## Table P1b. Candidate Structural Proxy Check\n\n",
            "| Scenario | Matrix | Set | Risk | Proxy | N | Pearson | Spearman | MinMax MAE |\n",
            "|---|---|---|---|---|---:|---:|---:|---:|\n",
        ]
    )
    for row in candidate_corr:
        if row["family"] not in {"all", "main"}:
            continue
        if row["proxy"] not in {"weighted_pressure_proxy", "margin_fail_3db_proxy"}:
            continue
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {row['family']} | {row['risk']} | {row['proxy']} | {row['n']} | "
            f"{fmt(row['pearson'])} | {fmt(row['spearman'])} | {fmt(row['mae_minmax'])} |\n"
        )
    lines.extend(
        [
            "\n## Table P1c. ADR-relative Delta Correlation\n\n",
            "| Scenario | Matrix | Set | Risk | N | Pearson(delta) | Spearman(delta) | Delta MinMax MAE |\n",
            "|---|---|---|---|---:|---:|---:|---:|\n",
        ]
    )
    for row in delta_corr:
        if row["family"] not in {"all", "main"}:
            continue
        if row["risk"] not in {"interference", "under_sensitivity"}:
            continue
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {row['family']} | {row['risk']} | {row['n']} | "
            f"{fmt(row['pearson_delta'])} | {fmt(row['spearman_delta'])} | {fmt(row['mae_delta_minmax'])} |\n"
        )
    lines.extend(
        [
            "\n## Table P2. ADR+0.8pp Violation Detection\n\n",
            "| Scenario | Matrix | Set | Risk | Proxy type | N | Precision | Recall | F1 | Proxy violation | ns-3 violation |\n",
            "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|\n",
        ]
    )
    for row in selected_detect:
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {row['family']} | {row['risk']} | original | {row['n']} | "
            f"{fmt(row['precision'])} | {fmt(row['recall'])} | {fmt(row['f1'])} | "
            f"{fmt(100.0 * float(row['violation_rate_proxy']))}% | {fmt(100.0 * float(row['violation_rate_ns3']))}% |\n"
        )
    for row in structural_detect:
        if row["family"] not in {"all", "main"}:
            continue
        lines.append(
            f"| {row['scenario']} | {row['matrix']} | {row['family']} | {row['risk']} | {row['proxy']} | {row['n']} | "
            f"{fmt(row['precision'])} | {fmt(row['recall'])} | {fmt(row['f1'])} | "
            f"{fmt(100.0 * float(row['violation_rate_proxy']))}% | {fmt(100.0 * float(row['violation_rate_ns3']))}% |\n"
        )
    lines.extend(
        [
            "\n## Interpretation\n\n",
            "- The original `evaluate_physical` weak-link counter is not a usable under-sensitivity proxy in all regimes; this diagnostic is important because it exposes that limitation instead of hiding it.\n",
            "- The stronger structural proxy should therefore use a LoRa sensitivity-margin term for under-sensitivity and an overlap-pressure term for interference. These are still explainable structural signals, not black-box fitting.\n",
            "- If violation recall remains weak in dense n480, the manuscript should avoid claiming deterministic SLA satisfaction from the internal proxy alone. The safer claim is expected-risk control plus external tail validation.\n\n",
            "## Artifacts\n\n",
            "- Joined rows: `results/mvp/step48_supplementary/risk_proxy_joined_rows.csv`\n",
            "- Correlation table: `results/mvp/step48_supplementary/risk_proxy_correlation.csv`\n",
            "- Candidate proxy table: `results/mvp/step48_supplementary/risk_proxy_candidate_correlation.csv`\n",
            "- ADR-relative delta table: `results/mvp/step48_supplementary/risk_proxy_delta_correlation.csv`\n",
            "- Violation table: `results/mvp/step48_supplementary/risk_proxy_violation_detection.csv`\n",
            "- Structural violation table: `results/mvp/step48_supplementary/risk_proxy_structural_violation_detection.csv`\n",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8-sig")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    joined = joined_rows()
    corr = summarize_correlations(joined)
    candidate_corr = summarize_candidate_proxy_correlations(joined)
    delta_corr = summarize_delta_correlations(joined)
    detect = summarize_violation_detection(joined, epsilon=0.008)
    structural_detect = summarize_structural_violation_detection(joined, epsilon=0.008)
    write_csv(OUT_DIR / "risk_proxy_joined_rows.csv", joined)
    write_csv(OUT_DIR / "risk_proxy_correlation.csv", corr)
    write_csv(OUT_DIR / "risk_proxy_candidate_correlation.csv", candidate_corr)
    write_csv(OUT_DIR / "risk_proxy_delta_correlation.csv", delta_corr)
    write_csv(OUT_DIR / "risk_proxy_violation_detection.csv", detect)
    write_csv(OUT_DIR / "risk_proxy_structural_violation_detection.csv", structural_detect)
    write_markdown(PAPER, corr, candidate_corr, delta_corr, detect, structural_detect, len(joined))
    print(f"joined rows: {len(joined)}")
    print(f"wrote {OUT_DIR / 'risk_proxy_correlation.csv'}")
    print(f"wrote {OUT_DIR / 'risk_proxy_violation_detection.csv'}")
    print(f"wrote {PAPER}")


if __name__ == "__main__":
    main()
