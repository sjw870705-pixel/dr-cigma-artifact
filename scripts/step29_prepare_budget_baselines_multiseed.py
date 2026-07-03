#!/usr/bin/env python3
"""Step 29: prepare 10-seed budget-normalized FADR/EXPLoRa baselines.

This script complements the Step28 SafeAC multi-seed package. It reuses the
fixed ADR/DR/SafeAC configurations from Step28 and generates FADR-Budget and
EXPLoRa-C-Budget for the same scenario/seed pairs. Budget normalization follows
Step24: start from ADR-Random and retain only K devices changed by the full
baseline, where K is the number of devices changed by DR-CIGMA-Full in the same
scenario and seed. Retained devices are selected by baseline-native airtime-load
reduction, which is favorable to SF-allocation baselines.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27


CORE_METHODS = ("ADR-Random", "DR-CIGMA-Full", "DR-CIGMA-SafeAC")
FADR_BUDGET = s15.MethodSpec("FADR-Budget", "calibrated", "noisy_or", True, False, "fadr_budget", "sf_power")
EXPLORA_BUDGET = s15.MethodSpec(
    "EXPLoRa-C-Budget", "calibrated", "noisy_or", True, False, "explora_budget", "sf"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare Step29 budget-normalized baselines.")
    parser.add_argument("--step28-manifest", type=Path, default=Path("results/mvp/step28_safe_ac_multiseed/manifest.csv"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step29_budget_baselines_multiseed"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--num-gateways", type=int, default=3)
    parser.add_argument("--num-channels", type=int, default=1)
    parser.add_argument("--sim-time", type=float, default=360.0)
    parser.add_argument("--area-m", type=float, default=12_000.0)
    parser.add_argument(
        "--topology-mode",
        choices=["uniform", "capture_stress", "gateway_diversity", "clustered", "edge_heavy"],
        default="uniform",
    )
    parser.add_argument("--shadow-std-db", type=float, default=4.0)
    parser.add_argument("--payload-bytes", type=int, default=20)
    parser.add_argument("--min-period", type=float, default=35.0)
    parser.add_argument("--max-period", type=float, default=95.0)
    parser.add_argument("--traffic-jitter-s", type=float, default=4.0)
    parser.add_argument("--adr-margin-db", type=float, default=7.0)
    return parser.parse_args()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    s27.write_csv(path, rows)


def scenario_size(token: str) -> int:
    if token.startswith("n"):
        return int(token[1:])
    return int(token)


def scenario_default_budget(num_devices: int) -> int:
    return max(1, int(round(num_devices / 10.0)))


def device_changed(a: s15.Device, b: s15.Device) -> bool:
    return (
        a.channel != b.channel
        or a.sf != b.sf
        or abs(a.tx_power_dbm - b.tx_power_dbm) > 1e-9
        or abs(a.phase_shift - b.phase_shift) > 1e-9
    )


def changed_device_ids(before: list[s15.Device], after: list[s15.Device]) -> list[int]:
    return [a.did for a, b in zip(before, after) if device_changed(a, b)]


def rank_baseline_changes(adr: list[s15.Device], baseline: list[s15.Device]) -> list[tuple[float, int]]:
    ranked: list[tuple[float, int]] = []
    for did in changed_device_ids(adr, baseline):
        old = adr[did]
        new = baseline[did]
        old_load = s15.lora_airtime_s(old.sf, old.payload_bytes) / max(old.period, 1e-9)
        new_load = s15.lora_airtime_s(new.sf, new.payload_bytes) / max(new.period, 1e-9)
        load_reduction = old_load - new_load
        sf_reduction = (old.sf - new.sf) * 1e-5
        power_reduction = max(0.0, old.tx_power_dbm - new.tx_power_dbm) * 1e-6
        ranked.append((load_reduction + sf_reduction + power_reduction, did))
    ranked.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    return ranked


def cap_baseline(adr: list[s15.Device], full: list[s15.Device], budget_k: int) -> tuple[list[s15.Device], list[int]]:
    ranked = rank_baseline_changes(adr, full)
    selected = [did for _score, did in ranked[:budget_k]]
    selected_set = set(selected)
    out = list(adr)
    for did in selected_set:
        out[did] = full[did]
    return out, selected


def rows_by_key(manifest: list[dict[str, str]]) -> dict[tuple[str, int, str], dict[str, str]]:
    out: dict[tuple[str, int, str], dict[str, str]] = {}
    for row in manifest:
        out[(row["scenario_id"], int(float(row["seed"])), row["method"])] = row
    return out


def safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def summarize_manifest(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in rows:
        groups.setdefault((str(row["scenario_id"]), str(row["method"])), []).append(row)
    out: list[dict[str, object]] = []
    for (scenario_id, method), items in sorted(groups.items()):
        out.append(
            {
                "scenario_id": scenario_id,
                "method": method,
                "runs": len(items),
                "nominal_expected_pdr_mean": sum(safe_float(row.get("nominal_expected_pdr")) for row in items) / len(items),
                "nominal_pdr_mean": sum(safe_float(row.get("nominal_pdr")) for row in items) / len(items),
                "shifted_expected_pdr_mean": sum(safe_float(row.get("shifted_expected_pdr")) for row in items) / len(items),
                "shifted_pdr_mean": sum(safe_float(row.get("shifted_pdr")) for row in items) / len(items),
                "actions_mean": sum(safe_float(row.get("actions")) for row in items) / len(items),
                "sf_actions_mean": sum(safe_float(row.get("sf_actions")) for row in items) / len(items),
                "phase_actions_mean": sum(safe_float(row.get("phase_actions")) for row in items) / len(items),
                "power_actions_mean": sum(safe_float(row.get("power_actions")) for row in items) / len(items),
                "accepted_airtime_load_delta_mean": sum(
                    safe_float(row.get("accepted_airtime_load_delta")) for row in items
                )
                / len(items),
                "accepted_base_risk_delta_mean": sum(safe_float(row.get("accepted_base_risk_delta")) for row in items)
                / len(items),
            }
        )
    return out


def make_scenario_args(args: argparse.Namespace, num_devices: int) -> argparse.Namespace:
    scenario_args = copy.copy(args)
    scenario_args.num_devices = num_devices
    scenario_args.max_actions = scenario_default_budget(num_devices)
    scenario_args.candidate_devices = 220
    scenario_args.solver_passes = 2
    scenario_args.phase_cost = 0.00005
    scenario_args.channel_cost = 0.0008
    scenario_args.sf_cost = 0.0003
    scenario_args.power_cost = 0.0005
    scenario_args.power_increase_cost = 0.0015
    scenario_args.min_gain = 0.0
    scenario_args.max_phase_candidates = 6
    scenario_args.phase_guard_s = 0.20
    scenario_args.exact_candidates_per_device = 12
    scenario_args.marginal_mode = "incremental"
    scenario_args.local_neighbor_hop = 1
    scenario_args.hybrid_exact_top = 1
    scenario_args.theta_profile = "strong"
    scenario_args.safe_link_margin_db = 2.5
    scenario_args.safe_robust_margin_db = 0.0
    scenario_args.safe_diversity_drop = 1
    scenario_args.safe_diversity_margin_db = 0.0
    scenario_args.safe_max_base_drop = 0.32
    scenario_args.safe_under_sensitivity_risk = 0.42
    scenario_args.safe_min_load_reduction = 0.00025
    scenario_args.safe_airtime_utility_weight = 14.0
    scenario_args.safe_airtime_score_weight = 120.0
    scenario_args.safe_under_sensitivity_penalty = 0.03
    scenario_args.include_safe_power_reduction = False
    return scenario_args


def copy_core_rows(
    lookup: dict[tuple[str, int, str], dict[str, str]],
    scenario_id: str,
    seed: int,
) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for method in CORE_METHODS:
        key = (scenario_id, seed, method)
        if key not in lookup:
            raise KeyError(f"missing Step28 core row for {key}")
        out.append(dict(lookup[key]))
    return out


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    seeds = [int(seed.strip()) for seed in args.seeds.split(",") if seed.strip()]
    scenario_tokens = [token.strip() for token in args.scenarios.split(",") if token.strip()]
    step28_manifest = read_csv(args.step28_manifest)
    step28_lookup = rows_by_key(step28_manifest)
    nominal_theta, _robust_thetas, shifted_theta = s27.theta_sets("strong")

    manifest_rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []
    for token in scenario_tokens:
        num_devices = scenario_size(token)
        scenario_args = make_scenario_args(args, num_devices)
        scenario_id = f"n{num_devices}_g{args.num_gateways}_c{args.num_channels}_b{scenario_args.max_actions}_uniform"
        for seed in seeds:
            manifest_rows.extend(copy_core_rows(step28_lookup, scenario_id, seed))
            topology, adr_devices = s15.make_topology_and_devices(scenario_args, seed)
            dr_row = step28_lookup[(scenario_id, seed, "DR-CIGMA-Full")]
            # The exported Step28 DR row stores accepted actions; Step24 used changed devices.
            # For this solver each accepted action is device-level, and changed-device count
            # equals the default budget in the n360/n480 cases. Keeping this explicit makes
            # the Step29 budget easy to audit.
            budget_k = int(round(float(dr_row.get("actions", scenario_args.max_actions))))
            budget_k = min(budget_k, scenario_args.max_actions)

            started = time.perf_counter()
            fadr_full = s15.apply_fadr_reimpl(copy.deepcopy(adr_devices), topology, scenario_args, nominal_theta)
            fadr_capped, fadr_selected = cap_baseline(adr_devices, fadr_full, budget_k)
            fadr_runtime = time.perf_counter() - started

            started = time.perf_counter()
            explora_full = s15.apply_explora_c_reimpl(copy.deepcopy(adr_devices), topology, scenario_args, nominal_theta)
            explora_capped, explora_selected = cap_baseline(adr_devices, explora_full, budget_k)
            explora_runtime = time.perf_counter() - started

            for method, devices, selected, full, runtime_s in [
                (FADR_BUDGET, fadr_capped, fadr_selected, fadr_full, fadr_runtime),
                (EXPLORA_BUDGET, explora_capped, explora_selected, explora_full, explora_runtime),
            ]:
                action_stats = s15.summarize_device_changes(adr_devices, devices, scenario_args, runtime_s)
                # Report the normalized device budget explicitly even if FADR changes SF and power
                # on the same selected device.
                action_stats["actions"] = float(budget_k)
                action_stats["budget_devices"] = float(len(selected))
                action_stats["source_changed_devices"] = float(len(changed_device_ids(adr_devices, full)))
                nominal_metrics = s15.evaluate_physical(devices, topology, scenario_args, nominal_theta)
                shifted_metrics = s15.evaluate_physical(devices, topology, scenario_args, shifted_theta)
                manifest_rows.append(
                    s27.export_case(
                        args.out_dir,
                        scenario_id,
                        seed,
                        method,
                        devices,
                        topology,
                        scenario_args,
                        nominal_metrics,
                        shifted_metrics,
                        action_stats,
                    )
                )
                audit_rows.append(
                    {
                        "scenario_id": scenario_id,
                        "seed": seed,
                        "method": method.name,
                        "budget_k": budget_k,
                        "selected_devices": len(selected),
                        "source_changed_devices": len(changed_device_ids(adr_devices, full)),
                        "sf_actions": action_stats["sf_actions"],
                        "power_actions": action_stats["power_actions"],
                        "selected_device_ids": json.dumps(selected, ensure_ascii=True, separators=(",", ":")),
                    }
                )

    write_csv(args.out_dir / "manifest.csv", manifest_rows)
    write_csv(args.out_dir / "step29_budget_audit.csv", audit_rows)
    write_csv(args.out_dir / "step29_summary.csv", summarize_manifest(manifest_rows))

    lines = [
        "# Step 29: Multi-Seed Budget Baseline Preparation\n\n",
        "## Purpose\n\n",
        "Step29 prepares FADR-Budget and EXPLoRa-C-Budget for the same n360/n480, seed 0-9 configurations used by Step28 SafeAC. "
        "The Step28 ADR-Random, DR-CIGMA-Full, and DR-CIGMA-SafeAC rows are reused without rerunning SafeAC.\n\n",
        "## Budget Rule\n\n",
        "For each scenario and seed, the full FADR/EXPLoRa-C reimplementation is generated from the same ADR topology. "
        "Only K changed devices are retained, where K is the Step28 DR-CIGMA-Full action budget. "
        "The retained devices are selected by largest airtime-load reduction, which is favorable to SF-allocation baselines.\n\n",
        "## Audit\n\n",
        "| Scenario | Seed | Method | K | Source changed | SF actions | Power actions |\n",
        "|---|---:|---|---:|---:|---:|---:|\n",
    ]
    for row in audit_rows:
        lines.append(
            f"| {row['scenario_id']} | {row['seed']} | {row['method']} | {row['budget_k']} | "
            f"{row['source_changed_devices']} | {float(row['sf_actions']):.0f} | {float(row['power_actions']):.0f} |\n"
        )
    lines.append("\n## Artifacts\n\n")
    lines.append(f"- Combined manifest: `{(args.out_dir / 'manifest.csv').as_posix()}`\n")
    lines.append(f"- Audit CSV: `{(args.out_dir / 'step29_budget_audit.csv').as_posix()}`\n")
    report = args.paper_dir / "dr_cigma_step29_budget_baseline_preparation.md"
    report.write_text("".join(lines), encoding="utf-8")

    print(f"Wrote {args.out_dir / 'manifest.csv'}")
    print(f"Wrote {args.out_dir / 'step29_budget_audit.csv'}")
    print(f"Wrote {args.out_dir / 'step29_summary.csv'}")
    print(f"Wrote {report}")


if __name__ == "__main__":
    main()
