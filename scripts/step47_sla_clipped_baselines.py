#!/usr/bin/env python3
"""Step47: algorithm-level SLA-clipped strong baselines.

This step closes the reviewer-facing gap left by Step45/Step46: the aggressive
raw-PDR baselines also receive the same explicit SLA gate.

For each baseline, we start from ADR, read the baseline's original changed
devices, scan those changes in a baseline-native priority order, and accept a
change only when a LoRa structural predictor keeps both interference and
under-sensitivity risk within an ADR-relative SLA budget.

The exported configurations are then replayed by ns-3 in Step47.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import statistics
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27


ROOT = Path(".")

BASELINE_MANIFESTS = [
    ROOT / "results/mvp/step41_strong_baseline_samebatch_manifest/manifest.csv",
    ROOT / "results/mvp/step44_mechanism_baselines/manifest.csv",
]

BASELINE_SOURCES = {
    "AirTime-Bal": {
        "raw_method": "AirTime-Bal",
        "prefix": "AirTime-Bal-SLA",
        "rank": "airtime",
    },
    "FADR-B": {
        "raw_method": "FADR-Budget",
        "prefix": "FADR-SLA",
        "rank": "airtime",
    },
    "EXPLoRa-C-B": {
        "raw_method": "EXPLoRa-C-Budget",
        "prefix": "EXPLoRa-C-SLA",
        "rank": "explora",
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export SLA-clipped strong baselines.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step47_sla_clipped_baselines"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--epsilons", type=str, default="0.008,0.016")
    parser.add_argument("--sim-time", type=float, default=360.0)
    parser.add_argument("--theta-profile", choices=["strong", "standard"], default="strong")
    parser.add_argument("--num-gateways", type=int, default=3)
    parser.add_argument("--num-channels", type=int, default=1)
    parser.add_argument("--candidate-devices", type=int, default=240)
    return parser.parse_args()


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


def scenario_prefix(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def scenario_size(scenario_id: str) -> int:
    token = scenario_prefix(scenario_id)
    return int(token[1:] if token.startswith("n") else token)


def default_budget(num_devices: int) -> int:
    return max(1, int(round(num_devices / 10.0)))


def parse_array(raw: str) -> tuple[float, ...]:
    return tuple(float(value) for value in json.loads(raw))


def manifest_index(rows: list[dict[str, str]]) -> dict[tuple[str, int, str], dict[str, str]]:
    return {(row["scenario_id"], int(row["seed"]), row["method"]): row for row in rows}


def load_all_manifests() -> dict[tuple[str, int, str], dict[str, str]]:
    out: dict[tuple[str, int, str], dict[str, str]] = {}
    for path in BASELINE_MANIFESTS:
        if not path.exists():
            continue
        out.update(manifest_index(read_csv(path)))
    return out


def read_device_rows(path: Path) -> dict[int, dict[str, str]]:
    return {int(row["device_id"]): row for row in read_csv(path)}


def rows_to_topology(rows: dict[int, dict[str, str]], gateways_csv: Path, seed: int) -> s15.Topology:
    gateways = tuple(
        s15.Gateway(int(row["gateway_id"]), float(row["x_m"]), float(row["y_m"]), 1.0)
        for row in read_csv(gateways_csv)
    )
    ordered = [rows[did] for did in sorted(rows)]
    rssi = tuple(parse_array(row["rssi_dbm_by_gateway"]) for row in ordered)
    snr = tuple(parse_array(row["snr_db_by_gateway"]) for row in ordered)
    area_m = max(
        [float(row["x_m"]) for row in ordered]
        + [float(row["y_m"]) for row in ordered]
        + [gw.x for gw in gateways]
        + [gw.y for gw in gateways]
    )
    return s15.Topology(seed=seed, area_m=area_m, gateways=gateways, rssi=rssi, snr=snr)


def row_to_device(row: dict[str, str]) -> s15.Device:
    return s15.Device(
        did=int(row["device_id"]),
        x=float(row["x_m"]),
        y=float(row["y_m"]),
        period=float(row["period_s"]),
        base_phase=float(row["base_phase_s"]),
        phase_shift=float(row["phase_shift_s"]),
        channel=int(row["channel"]),
        sf=int(row["sf"]),
        tx_power_dbm=float(row["tx_power_dbm"]),
        payload_bytes=int(row["payload_bytes"]),
        jitters=parse_array(row["jitters_s"]),
    )


def rows_to_devices(rows: dict[int, dict[str, str]]) -> list[s15.Device]:
    return [row_to_device(rows[did]) for did in sorted(rows)]


def changed_dids(adr: list[s15.Device], raw: list[s15.Device]) -> list[int]:
    out: list[int] = []
    for a, b in zip(adr, raw):
        if (
            a.sf != b.sf
            or a.channel != b.channel
            or abs(a.tx_power_dbm - b.tx_power_dbm) > 1e-9
            or abs(a.phase_shift - b.phase_shift) > 1e-9
        ):
            out.append(a.did)
    return out


def device_load(d: s15.Device, sf: int | None = None) -> float:
    return s15.lora_airtime_s(sf or d.sf, d.payload_bytes) / max(d.period, 1e-9)


def action_score(method_key: str, adr: s15.Device, raw: s15.Device, topology: s15.Topology) -> float:
    old_load = device_load(adr)
    new_load = device_load(raw, raw.sf)
    load_reduction = old_load - new_load
    sf_reduction = adr.sf - raw.sf
    power_reduction = max(0.0, adr.tx_power_dbm - raw.tx_power_dbm)
    best_snr = max(topology.snr[adr.did])
    if method_key == "EXPLoRa-C-B":
        # EXPLoRa-style waterfilling values scarce, strong links that can carry
        # lower SFs. This preserves the baseline's SF-allocation preference
        # without importing DR-CIGMA's target shaping.
        link_headroom = best_snr - s15.REQ_SNR.get(raw.sf, -20.0)
        return 8.0 * load_reduction + 1e-3 * sf_reduction + 1e-4 * link_headroom
    return 10.0 * load_reduction + 1e-3 * sf_reduction + 1e-5 * power_reduction


def rank_changes(
    method_key: str,
    adr_devices: list[s15.Device],
    raw_devices: list[s15.Device],
    topology: s15.Topology,
) -> list[int]:
    ranked = [
        (action_score(method_key, adr_devices[did], raw_devices[did], topology), did)
        for did in changed_dids(adr_devices, raw_devices)
    ]
    ranked.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    return [did for _score, did in ranked]


def action_stats(
    before: list[s15.Device],
    after: list[s15.Device],
    accepted: int,
    rejected: int,
    epsilon: float,
    tau_i: float,
    tau_u: float,
    final_i_pred: float,
    final_u_pred: float,
) -> dict[str, float]:
    changed = [
        did
        for did, (a, b) in enumerate(zip(before, after))
        if (
            a.sf != b.sf
            or a.channel != b.channel
            or abs(a.phase_shift - b.phase_shift) > 1e-9
            or abs(a.tx_power_dbm - b.tx_power_dbm) > 1e-9
        )
    ]
    return {
        "actions": float(len(changed)),
        "device_actions": float(len(changed)),
        "channel_actions": float(sum(1 for a, b in zip(before, after) if a.channel != b.channel)),
        "phase_actions": float(sum(1 for a, b in zip(before, after) if abs(a.phase_shift - b.phase_shift) > 1e-9)),
        "sf_actions": float(sum(1 for a, b in zip(before, after) if a.sf != b.sf)),
        "power_actions": float(sum(1 for a, b in zip(before, after) if abs(a.tx_power_dbm - b.tx_power_dbm) > 1e-9)),
        "solver_runtime_s": 0.0,
        "accepted_gain": 0.0,
        "action_cost": 0.0003 * len(changed),
        "sla_epsilon": epsilon,
        "accepted_raw_actions": float(accepted),
        "rejected_raw_actions": float(rejected),
        "pred_tau_interference": tau_i,
        "pred_tau_under_sensitivity": tau_u,
        "pred_final_interference": final_i_pred,
        "pred_final_under_sensitivity": final_u_pred,
    }


def dummy_export_args(args: argparse.Namespace, scenario_id: str, epsilon: float) -> SimpleNamespace:
    num_devices = scenario_size(scenario_id)
    return SimpleNamespace(
        sim_time=args.sim_time,
        num_devices=num_devices,
        num_gateways=args.num_gateways,
        num_channels=args.num_channels,
        max_actions=default_budget(num_devices),
        candidate_devices=args.candidate_devices,
        safe_link_margin_db=0.0,
        safe_robust_margin_db=0.0,
        safe_under_sensitivity_risk=epsilon,
        safe_airtime_utility_weight=0.0,
    )


def apply_sla_clipped_baseline(
    method_key: str,
    adr_devices: list[s15.Device],
    raw_devices: list[s15.Device],
    topology: s15.Topology,
    export_args: SimpleNamespace,
    epsilon: float,
    theta: s15.Theta,
) -> tuple[list[s15.Device], dict[str, float], dict[str, object]]:
    adr_metrics = s15.evaluate_physical(adr_devices, topology, export_args, theta)
    tau_i = adr_metrics["collision_rate"] + epsilon
    tau_u = adr_metrics["weak_link_failure_rate"] + epsilon
    current = copy.deepcopy(adr_devices)
    accepted = 0
    rejected = 0
    audit_accepts: list[int] = []
    audit_rejects: list[int] = []
    budget = int(export_args.max_actions)
    for did in rank_changes(method_key, adr_devices, raw_devices, topology):
        if accepted >= budget:
            break
        trial = list(current)
        trial[did] = replace(
            trial[did],
            channel=raw_devices[did].channel,
            sf=raw_devices[did].sf,
            tx_power_dbm=raw_devices[did].tx_power_dbm,
            phase_shift=raw_devices[did].phase_shift,
        )
        metrics = s15.evaluate_physical(trial, topology, export_args, theta)
        if metrics["collision_rate"] <= tau_i and metrics["weak_link_failure_rate"] <= tau_u:
            current = trial
            accepted += 1
            audit_accepts.append(did)
        else:
            rejected += 1
            audit_rejects.append(did)
    final_metrics = s15.evaluate_physical(current, topology, export_args, theta)
    stats = action_stats(
        adr_devices,
        current,
        accepted,
        rejected,
        epsilon,
        tau_i,
        tau_u,
        final_metrics["collision_rate"],
        final_metrics["weak_link_failure_rate"],
    )
    audit = {
        "changed_raw_actions": len(changed_dids(adr_devices, raw_devices)),
        "accepted_device_ids": json.dumps(audit_accepts, separators=(",", ":")),
        "rejected_device_ids": json.dumps(audit_rejects, separators=(",", ":")),
        "adr_pred_interference": adr_metrics["collision_rate"],
        "adr_pred_under_sensitivity": adr_metrics["weak_link_failure_rate"],
        "final_pred_pdr": final_metrics["pdr"],
        "final_pred_expected_pdr": final_metrics["expected_pdr"],
        "final_pred_interference": final_metrics["collision_rate"],
        "final_pred_under_sensitivity": final_metrics["weak_link_failure_rate"],
    }
    return current, stats, audit


def summarize_export(rows: list[dict[str, object]]) -> list[dict[str, object]]:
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
                "actions_mean": statistics.mean(float(row["actions"]) for row in items),
                "accepted_raw_actions_mean": statistics.mean(float(row["accepted_raw_actions"]) for row in items),
                "rejected_raw_actions_mean": statistics.mean(float(row["rejected_raw_actions"]) for row in items),
                "pred_final_interference_mean": statistics.mean(float(row["pred_final_interference"]) for row in items),
                "pred_final_under_sensitivity_mean": statistics.mean(float(row["pred_final_under_sensitivity"]) for row in items),
                "nominal_expected_pdr_mean": statistics.mean(float(row["nominal_expected_pdr"]) for row in items),
                "nominal_pdr_mean": statistics.mean(float(row["nominal_pdr"]) for row in items),
            }
        )
    return out


def write_report(path: Path, summary: list[dict[str, object]]) -> None:
    lines = [
        "# Step47: SLA-Clipped Strong Baseline Export\n\n",
        "This step exports algorithm-level SLA-clipped versions of AirTime-Bal, FADR, and EXPLoRa-C. "
        "Each clipped baseline starts from ADR and accepts only actions from the corresponding raw baseline's action set when the same ADR-relative structural risk gate is satisfied.\n\n",
        "## Export Summary\n\n",
        "| Scenario | Method | Runs | Actions | Accepted raw actions | Rejected raw actions | Pred. I | Pred. U | Internal expected PDR |\n",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|\n",
    ]
    for row in summary:
        lines.append(
            f"| {row['scenario_id']} | {row['method']} | {row['runs']} | "
            f"{float(row['actions_mean']):.1f} | {float(row['accepted_raw_actions_mean']):.1f} | "
            f"{float(row['rejected_raw_actions_mean']):.1f} | {float(row['pred_final_interference_mean']):.4f} | "
            f"{float(row['pred_final_under_sensitivity_mean']):.4f} | {float(row['nominal_expected_pdr_mean']):.4f} |\n"
        )
    lines.extend(
        [
            "\n## Artifacts\n\n",
            "- Manifest: `results/mvp/step47_sla_clipped_baselines/manifest.csv`\n",
            "- Audit: `results/mvp/step47_sla_clipped_baselines/selection_audit.csv`\n",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    scenario_tokens = {item.strip() for item in args.scenarios.split(",") if item.strip()}
    seeds = {int(item.strip()) for item in args.seeds.split(",") if item.strip()}
    epsilons = [float(item.strip()) for item in args.epsilons.split(",") if item.strip()]
    nominal_theta, _robust_thetas, shifted_theta = s27.theta_sets(args.theta_profile)
    manifests = load_all_manifests()
    export_rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []

    adr_keys = [
        key
        for key in manifests
        if key[2] == "ADR-Random"
        and scenario_prefix(key[0]) in scenario_tokens
        and key[1] in seeds
    ]
    for scenario_id, seed, _method in sorted(adr_keys):
        adr_row = manifests[(scenario_id, seed, "ADR-Random")]
        adr_rows = read_device_rows(Path(adr_row["devices_csv"]))
        topology = rows_to_topology(adr_rows, Path(adr_row["gateways_csv"]), seed)
        adr_devices = rows_to_devices(adr_rows)
        for method_key, spec in BASELINE_SOURCES.items():
            raw_key = (scenario_id, seed, str(spec["raw_method"]))
            if raw_key not in manifests:
                raise SystemExit(f"Missing raw baseline manifest row: {raw_key}")
            raw_row = manifests[raw_key]
            raw_devices = rows_to_devices(read_device_rows(Path(raw_row["devices_csv"])))
            for epsilon in epsilons:
                method_name = f"{spec['prefix']}{int(round(epsilon * 1000)):02d}"
                export_args = dummy_export_args(args, scenario_id, epsilon)
                clipped, stats, audit = apply_sla_clipped_baseline(
                    method_key,
                    adr_devices,
                    raw_devices,
                    topology,
                    export_args,
                    epsilon,
                    nominal_theta,
                )
                nominal_metrics = s15.evaluate_physical(clipped, topology, export_args, nominal_theta)
                shifted_metrics = s15.evaluate_physical(clipped, topology, export_args, shifted_theta)
                method = s15.MethodSpec(method_name, "calibrated", "noisy_or", True, False, "sla_clip", "sf")
                manifest_row = s27.export_case(
                    args.out_dir,
                    scenario_id,
                    seed,
                    method,
                    clipped,
                    topology,
                    export_args,
                    nominal_metrics,
                    shifted_metrics,
                    stats,
                )
                manifest_row["source_raw_method"] = spec["raw_method"]
                manifest_row["source_method_key"] = method_key
                export_rows.append(manifest_row)
                audit_rows.append(
                    {
                        "scenario_id": scenario_id,
                        "seed": seed,
                        "method": method_name,
                        "source_raw_method": spec["raw_method"],
                        "epsilon": epsilon,
                        **stats,
                        **audit,
                    }
                )
                print(
                    f"exported {scenario_id} seed={seed} method={method_name} "
                    f"accepted={int(stats['accepted_raw_actions'])} rejected={int(stats['rejected_raw_actions'])}"
                )

    summary = summarize_export(export_rows)
    write_csv(args.out_dir / "manifest.csv", export_rows)
    write_csv(args.out_dir / "selection_audit.csv", audit_rows)
    write_csv(args.out_dir / "export_summary.csv", summary)
    write_report(args.paper_dir / "dr_cigma_step47_sla_clipped_baseline_export.md", summary)
    print(f"Wrote {args.out_dir / 'manifest.csv'}")
    print(f"Wrote {args.out_dir / 'selection_audit.csv'}")
    print(f"Wrote {args.paper_dir / 'dr_cigma_step47_sla_clipped_baseline_export.md'}")


if __name__ == "__main__":
    main()
