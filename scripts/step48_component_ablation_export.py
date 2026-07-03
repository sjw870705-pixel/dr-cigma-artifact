#!/usr/bin/env python3
"""Step48-A: export physical-risk component ablations for ns-3 replay."""

from __future__ import annotations

import argparse
import copy
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15
import step27_safe_airtime_compression as s27


METHOD_NAMES = [
    "ADR-Random",
    "NoCapture-Full",
    "NoBaseLink-Full",
    "NoDiversity-Full",
    "NominalOnly-Full",
    "DR-CIGMA-Full",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export Step48 component ablations.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step48_component_ablation"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--topology-mode", type=str, default="uniform")
    return parser.parse_args()


def default_s15_args(out_dir: Path, topology_mode: str) -> argparse.Namespace:
    saved = sys.argv[:]
    try:
        sys.argv = [saved[0]]
        args = s15.parse_args()
    finally:
        sys.argv = saved
    args.out_dir = out_dir
    args.topology_mode = topology_mode
    args.num_gateways = 3
    args.num_channels = 1
    args.sim_time = 360.0
    args.area_m = 12_000.0
    args.candidate_devices = 80
    args.exact_candidates_per_device = 4
    args.solver_passes = 1
    args.marginal_mode = "incremental"
    args.theta_profile = "strong"
    args.safe_link_margin_db = 2.5
    args.safe_robust_margin_db = 0.0
    args.safe_under_sensitivity_risk = 0.42
    args.safe_airtime_utility_weight = 14.0
    return args


def scenario_size(token: str) -> int:
    return int(token[1:] if token.startswith("n") else token)


def default_budget(num_devices: int) -> int:
    return max(1, int(round(num_devices / 10.0)))


def main() -> None:
    cli = parse_args()
    cli.out_dir.mkdir(parents=True, exist_ok=True)
    seeds = [int(seed.strip()) for seed in cli.seeds.split(",") if seed.strip()]
    scenarios = [token.strip() for token in cli.scenarios.split(",") if token.strip()]
    specs = {method.name: method for method in s15.method_specs()}
    nominal_theta, robust_thetas, shifted_theta = s27.theta_sets("strong")
    rows: list[dict[str, object]] = []

    for token in scenarios:
        num_devices = scenario_size(token)
        args = default_s15_args(cli.out_dir, cli.topology_mode)
        args.num_devices = num_devices
        args.max_actions = default_budget(num_devices)
        scenario_id = f"n{num_devices}_g{args.num_gateways}_c{args.num_channels}_b{args.max_actions}_{args.topology_mode}"
        for seed in seeds:
            topology, base_devices = s15.make_topology_and_devices(args, seed)
            for method_name in METHOD_NAMES:
                method = specs[method_name]
                started = time.perf_counter()
                devices, action_stats = s15.run_safe_solver(
                    copy.deepcopy(base_devices),
                    topology,
                    args,
                    method,
                    nominal_theta,
                    robust_thetas,
                )
                action_stats["export_runtime_s"] = time.perf_counter() - started
                nominal = s15.evaluate_physical(devices, topology, args, nominal_theta)
                shifted = s15.evaluate_physical(devices, topology, args, shifted_theta)
                rows.append(
                    s27.export_case(
                        cli.out_dir,
                        scenario_id,
                        seed,
                        method,
                        devices,
                        topology,
                        args,
                        nominal,
                        shifted,
                        action_stats,
                    )
                )
                print(f"exported {scenario_id} seed={seed} method={method_name}")

    s27.write_csv(cli.out_dir / "manifest.csv", rows)
    print(f"wrote {cli.out_dir / 'manifest.csv'}")


if __name__ == "__main__":
    main()
