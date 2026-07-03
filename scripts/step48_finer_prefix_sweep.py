#!/usr/bin/env python3
"""Step48-F1: finer prefix sweep for strong baselines.

Step47 used coarse baseline action prefixes (25/50/75%). This script exports
additional prefix lengths so the SLA-constrained comparison cannot be dismissed
as missing the best feasible baseline prefix.
"""

from __future__ import annotations

import argparse
import copy
import csv
import statistics
import sys
from dataclasses import replace
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27
import step47_sla_clipped_baselines as s47


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export finer baseline prefix configurations.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step48_finer_prefix_sweep"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--sim-time", type=float, default=360.0)
    parser.add_argument("--theta-profile", choices=["strong", "standard"], default="strong")
    parser.add_argument("--num-gateways", type=int, default=3)
    parser.add_argument("--num-channels", type=int, default=1)
    parser.add_argument("--candidate-devices", type=int, default=240)
    return parser.parse_args()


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


def prefix_grid(num_devices: int, raw_k: int) -> list[int]:
    if num_devices == 360:
        grid = [4, 8, 12, 16, 20, 24, 28, 32]
    elif num_devices == 480:
        grid = [6, 18, 30, 42]
    else:
        step = max(1, raw_k // 8)
        grid = list(range(step, raw_k, step))
    return sorted({k for k in grid if 0 < k < raw_k})


def apply_prefix(
    adr_devices: list[s15.Device],
    raw_devices: list[s15.Device],
    ordered_dids: list[int],
    k: int,
) -> list[s15.Device]:
    out = copy.deepcopy(adr_devices)
    for did in ordered_dids[:k]:
        out[did] = replace(
            out[did],
            channel=raw_devices[did].channel,
            sf=raw_devices[did].sf,
            tx_power_dbm=raw_devices[did].tx_power_dbm,
            phase_shift=raw_devices[did].phase_shift,
        )
    return out


def stats_for_prefix(
    before: list[s15.Device],
    after: list[s15.Device],
    prefix_k: int,
    raw_k: int,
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
        "prefix_k": float(prefix_k),
        "raw_action_count": float(raw_k),
        "prefix_fraction": float(prefix_k) / max(raw_k, 1),
    }


def summarize(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in rows:
        groups.setdefault((str(row["scenario_id"]), str(row["source_method_key"])), []).append(row)
    out: list[dict[str, object]] = []
    for (scenario_id, source), items in sorted(groups.items()):
        out.append(
            {
                "scenario_id": scenario_id,
                "source_method": source,
                "configs": len(items),
                "prefix_min": min(float(row["prefix_k"]) for row in items),
                "prefix_max": max(float(row["prefix_k"]) for row in items),
                "actions_mean": statistics.mean(float(row["actions"]) for row in items),
                "nominal_expected_pdr_mean": statistics.mean(float(row["nominal_expected_pdr"]) for row in items),
                "nominal_collision_rate_mean": statistics.mean(float(row["nominal_collision_rate"]) for row in items),
            }
        )
    return out


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    scenario_tokens = {item.strip() for item in args.scenarios.split(",") if item.strip()}
    seeds = {int(item.strip()) for item in args.seeds.split(",") if item.strip()}
    nominal_theta, _robust_thetas, shifted_theta = s27.theta_sets(args.theta_profile)
    manifests = s47.load_all_manifests()
    rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []

    adr_keys = [
        key
        for key in manifests
        if key[2] == "ADR-Random"
        and s47.scenario_prefix(key[0]) in scenario_tokens
        and key[1] in seeds
    ]
    for scenario_id, seed, _ in sorted(adr_keys):
        adr_row = manifests[(scenario_id, seed, "ADR-Random")]
        adr_rows = s47.read_device_rows(Path(adr_row["devices_csv"]))
        topology = s47.rows_to_topology(adr_rows, Path(adr_row["gateways_csv"]), seed)
        adr_devices = s47.rows_to_devices(adr_rows)
        num_devices = s47.scenario_size(scenario_id)
        budget = s47.default_budget(num_devices)
        export_args = s47.dummy_export_args(args, scenario_id, epsilon=0.0)
        for method_key, spec in s47.BASELINE_SOURCES.items():
            raw_key = (scenario_id, seed, str(spec["raw_method"]))
            raw_row = manifests[raw_key]
            raw_devices = s47.rows_to_devices(s47.read_device_rows(Path(raw_row["devices_csv"])))
            ordered = s47.rank_changes(method_key, adr_devices, raw_devices, topology)
            raw_k = min(budget, len(ordered))
            for k in prefix_grid(num_devices, raw_k):
                method_name = f"{spec['prefix'].replace('-SLA', '')}-Prefix{k:02d}"
                devices = apply_prefix(adr_devices, raw_devices, ordered, k)
                stats = stats_for_prefix(adr_devices, devices, k, raw_k)
                nominal_metrics = s15.evaluate_physical(devices, topology, export_args, nominal_theta)
                shifted_metrics = s15.evaluate_physical(devices, topology, export_args, shifted_theta)
                method = s15.MethodSpec(method_name, "calibrated", "noisy_or", True, False, "prefix", "sf")
                manifest_row = s27.export_case(
                    args.out_dir,
                    scenario_id,
                    seed,
                    method,
                    devices,
                    topology,
                    export_args,
                    nominal_metrics,
                    shifted_metrics,
                    stats,
                )
                manifest_row["source_raw_method"] = spec["raw_method"]
                manifest_row["source_method_key"] = method_key
                rows.append(manifest_row)
                audit_rows.append(
                    {
                        "scenario_id": scenario_id,
                        "seed": seed,
                        "method": method_name,
                        "source_raw_method": spec["raw_method"],
                        "prefix_k": k,
                        "raw_action_count": raw_k,
                        "prefix_fraction": float(k) / max(raw_k, 1),
                    }
                )
                print(f"exported {scenario_id} seed={seed} method={method_name}")

    summary = summarize(rows)
    write_csv(args.out_dir / "manifest.csv", rows)
    write_csv(args.out_dir / "prefix_audit.csv", audit_rows)
    write_csv(args.out_dir / "export_summary.csv", summary)
    print(f"wrote {args.out_dir / 'manifest.csv'}")
    print(f"wrote {args.out_dir / 'prefix_audit.csv'}")


if __name__ == "__main__":
    main()
