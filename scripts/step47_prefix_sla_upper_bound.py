#!/usr/bin/env python3
"""Step47b: prefix-SLA upper-bound baselines.

The structural SLA gate in Step47 is intentionally deployable, but its internal
risk predictor can be too weak for ns-3 under-sensitivity. This script builds a
stronger reviewer-facing upper bound: for each strong baseline, export several
prefixes of the baseline's own action ranking. After ns-3 replay, the summary
selects the best prefix that satisfies the same SLA.

This is favorable to the baselines because selection is done over multiple
prefix lengths. It is therefore useful as an upper-bound fairness check.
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


PREFIX_FRACTIONS = [0.25, 0.50, 0.75]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export prefix-SLA upper-bound baseline configs.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step47_prefix_sla_upper_bound"))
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
    fraction: float,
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
        "prefix_fraction": fraction,
    }


def summarize(rows: list[dict[str, object]]) -> list[dict[str, object]]:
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
                "nominal_expected_pdr_mean": statistics.mean(float(row["nominal_expected_pdr"]) for row in items),
                "nominal_collision_rate_mean": statistics.mean(float(row["nominal_collision_rate"]) for row in items),
            }
        )
    return out


def write_report(path: Path, summary: list[dict[str, object]]) -> None:
    lines = [
        "# Step47b: Prefix-SLA Upper-Bound Export\n\n",
        "This export creates baseline-native action-prefix configurations for AirTime-Bal, FADR, and EXPLoRa-C. "
        "The ns-3 summary will select the best prefix satisfying the same SLA, making this a strong upper-bound comparison for the baselines.\n\n",
        "| Scenario | Method | Runs | Actions | Internal expected PDR | Internal collision |\n",
        "|---|---|---:|---:|---:|---:|\n",
    ]
    for row in summary:
        lines.append(
            f"| {row['scenario_id']} | {row['method']} | {row['runs']} | "
            f"{float(row['actions_mean']):.1f} | {float(row['nominal_expected_pdr_mean']):.4f} | "
            f"{float(row['nominal_collision_rate_mean']):.4f} |\n"
        )
    lines.extend(
        [
            "\n## Artifacts\n\n",
            "- Manifest: `results/mvp/step47_prefix_sla_upper_bound/manifest.csv`\n",
            "- Prefix audit: `results/mvp/step47_prefix_sla_upper_bound/prefix_audit.csv`\n",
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
            for fraction in PREFIX_FRACTIONS:
                k = max(1, min(raw_k, int(round(raw_k * fraction))))
                method_name = f"{spec['prefix'].replace('-SLA', '')}-Prefix{k:02d}"
                devices = apply_prefix(adr_devices, raw_devices, ordered, k)
                stats = stats_for_prefix(adr_devices, devices, k, raw_k, fraction)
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
                        "prefix_fraction": fraction,
                    }
                )
                print(f"exported {scenario_id} seed={seed} method={method_name}")

    summary = summarize(rows)
    write_csv(args.out_dir / "manifest.csv", rows)
    write_csv(args.out_dir / "prefix_audit.csv", audit_rows)
    write_csv(args.out_dir / "export_summary.csv", summary)
    write_report(args.paper_dir / "dr_cigma_step47b_prefix_sla_upper_bound_export.md", summary)
    print(f"Wrote {args.out_dir / 'manifest.csv'}")
    print(f"Wrote {args.out_dir / 'prefix_audit.csv'}")
    print(f"Wrote {args.paper_dir / 'dr_cigma_step47b_prefix_sla_upper_bound_export.md'}")


if __name__ == "__main__":
    main()
