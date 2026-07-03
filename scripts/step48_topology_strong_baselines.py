#!/usr/bin/env python3
"""Step48-G: export ADR/FADR/EXPLoRa budget baselines for new topologies."""

from __future__ import annotations

import argparse
import copy
import csv
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27
import step29_prepare_budget_baselines_multiseed as s29


ADR_METHOD = s15.MethodSpec("ADR-Random", "calibrated", "noisy_or", True, False, "none", "none")
FADR_BUDGET = s15.MethodSpec("FADR-Budget", "calibrated", "noisy_or", True, False, "fadr_budget", "sf_power")
EXPLORA_BUDGET = s15.MethodSpec("EXPLoRa-C-Budget", "calibrated", "noisy_or", True, False, "explora_budget", "sf")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export topology-generalization strong baselines.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step48_topology_strong_baselines"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--num-gateways", type=int, default=3)
    parser.add_argument("--num-channels", type=int, default=1)
    parser.add_argument("--sim-time", type=float, default=360.0)
    parser.add_argument("--area-m", type=float, default=12_000.0)
    parser.add_argument(
        "--topology-mode",
        choices=["clustered", "edge_heavy", "capture_stress", "gateway_diversity", "uniform"],
        default="clustered",
    )
    parser.add_argument("--shadow-std-db", type=float, default=4.0)
    parser.add_argument("--payload-bytes", type=int, default=20)
    parser.add_argument("--min-period", type=float, default=35.0)
    parser.add_argument("--max-period", type=float, default=95.0)
    parser.add_argument("--traffic-jitter-s", type=float, default=4.0)
    parser.add_argument("--adr-margin-db", type=float, default=7.0)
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


def scenario_size(token: str) -> int:
    return int(token[1:] if token.startswith("n") else token)


def default_budget(num_devices: int) -> int:
    return max(1, int(round(num_devices / 10.0)))


def make_scenario_args(args: argparse.Namespace, num_devices: int) -> argparse.Namespace:
    scenario_args = s29.make_scenario_args(args, num_devices)
    scenario_args.topology_mode = args.topology_mode
    scenario_args.num_gateways = args.num_gateways
    scenario_args.num_channels = args.num_channels
    scenario_args.sim_time = args.sim_time
    scenario_args.area_m = args.area_m
    scenario_args.shadow_std_db = args.shadow_std_db
    scenario_args.payload_bytes = args.payload_bytes
    scenario_args.min_period = args.min_period
    scenario_args.max_period = args.max_period
    scenario_args.traffic_jitter_s = args.traffic_jitter_s
    scenario_args.adr_margin_db = args.adr_margin_db
    return scenario_args


def export_method(
    out_dir: Path,
    scenario_id: str,
    seed: int,
    method: s15.MethodSpec,
    devices: list[s15.Device],
    topology: s15.Topology,
    scenario_args: argparse.Namespace,
    nominal_theta: s15.Theta,
    shifted_theta: s15.Theta,
    before: list[s15.Device],
    runtime_s: float,
) -> dict[str, object]:
    stats = s15.summarize_device_changes(before, devices, scenario_args, runtime_s)
    nominal = s15.evaluate_physical(devices, topology, scenario_args, nominal_theta)
    shifted = s15.evaluate_physical(devices, topology, scenario_args, shifted_theta)
    return s27.export_case(out_dir, scenario_id, seed, method, devices, topology, scenario_args, nominal, shifted, stats)


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    seeds = [int(seed.strip()) for seed in args.seeds.split(",") if seed.strip()]
    scenarios = [token.strip() for token in args.scenarios.split(",") if token.strip()]
    nominal_theta, _robust, shifted_theta = s27.theta_sets("strong")
    manifest_rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []

    for token in scenarios:
        num_devices = scenario_size(token)
        scenario_args = make_scenario_args(args, num_devices)
        scenario_args.max_actions = default_budget(num_devices)
        scenario_id = (
            f"n{num_devices}_g{args.num_gateways}_c{args.num_channels}_b{scenario_args.max_actions}_"
            f"{args.topology_mode}"
        )
        for seed in seeds:
            topology, adr_devices = s15.make_topology_and_devices(scenario_args, seed)
            manifest_rows.append(
                export_method(
                    args.out_dir,
                    scenario_id,
                    seed,
                    ADR_METHOD,
                    copy.deepcopy(adr_devices),
                    topology,
                    scenario_args,
                    nominal_theta,
                    shifted_theta,
                    adr_devices,
                    0.0,
                )
            )

            started = time.perf_counter()
            fadr_full = s15.apply_fadr_reimpl(copy.deepcopy(adr_devices), topology, scenario_args, nominal_theta)
            fadr_devices, fadr_selected = s29.cap_baseline(adr_devices, fadr_full, scenario_args.max_actions)
            fadr_runtime = time.perf_counter() - started
            manifest_rows.append(
                export_method(
                    args.out_dir,
                    scenario_id,
                    seed,
                    FADR_BUDGET,
                    fadr_devices,
                    topology,
                    scenario_args,
                    nominal_theta,
                    shifted_theta,
                    adr_devices,
                    fadr_runtime,
                )
            )
            audit_rows.append(
                {
                    "scenario_id": scenario_id,
                    "seed": seed,
                    "method": FADR_BUDGET.name,
                    "selected_devices": len(fadr_selected),
                    "source_changed_devices": len(s29.changed_device_ids(adr_devices, fadr_full)),
                }
            )

            started = time.perf_counter()
            explora_full = s15.apply_explora_c_reimpl(copy.deepcopy(adr_devices), topology, scenario_args, nominal_theta)
            explora_devices, explora_selected = s29.cap_baseline(adr_devices, explora_full, scenario_args.max_actions)
            explora_runtime = time.perf_counter() - started
            manifest_rows.append(
                export_method(
                    args.out_dir,
                    scenario_id,
                    seed,
                    EXPLORA_BUDGET,
                    explora_devices,
                    topology,
                    scenario_args,
                    nominal_theta,
                    shifted_theta,
                    adr_devices,
                    explora_runtime,
                )
            )
            audit_rows.append(
                {
                    "scenario_id": scenario_id,
                    "seed": seed,
                    "method": EXPLORA_BUDGET.name,
                    "selected_devices": len(explora_selected),
                    "source_changed_devices": len(s29.changed_device_ids(adr_devices, explora_full)),
                }
            )
            print(f"exported {scenario_id} seed={seed}")

    write_csv(args.out_dir / "manifest.csv", manifest_rows)
    write_csv(args.out_dir / "budget_audit.csv", audit_rows)
    print(f"wrote {args.out_dir / 'manifest.csv'}")


if __name__ == "__main__":
    main()
