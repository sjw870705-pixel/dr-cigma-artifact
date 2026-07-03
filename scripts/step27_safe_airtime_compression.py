#!/usr/bin/env python3
"""Step 27: Safe reliability-preserving airtime-compression layer.

This script keeps the DR-CIGMA potential framework but upgrades SF/power
control from a small ADR-anchored refinement to a formal fourth layer. The new
layer generates multi-level SF-compression candidates under explicit
link-margin, gateway-diversity, and under-sensitivity-risk constraints, and
lets them compete with phase/channel actions through an augmented robust
potential.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Iterable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import step15_lorasim_cached_incremental as s15


SAFE_METHOD = s15.MethodSpec(
    "DR-CIGMA-SafeAC",
    "calibrated",
    "noisy_or",
    True,
    True,
    "safe_airtime",
    "full",
    "safe_airtime",
)
REFERENCE_METHOD = s15.MethodSpec(
    "DR-CIGMA-Full",
    "calibrated",
    "noisy_or",
    True,
    True,
    "safe",
    "full",
    "criticality",
)
ADR_METHOD = s15.MethodSpec("ADR-Random", "calibrated", "noisy_or", True, False, "none", "none")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Step27 safe airtime-compression DR-CIGMA.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/step27_safe_airtime_compression"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--scenarios", type=str, default="n360,n480")
    parser.add_argument("--seeds", type=str, default="0")
    parser.add_argument("--num-gateways", type=int, default=3)
    parser.add_argument("--num-channels", type=int, default=1)
    parser.add_argument("--sim-time", type=float, default=360.0)
    parser.add_argument("--area-m", type=float, default=12_000.0)
    parser.add_argument("--topology-mode", choices=["uniform", "capture_stress", "gateway_diversity"], default="uniform")
    parser.add_argument("--shadow-std-db", type=float, default=4.0)
    parser.add_argument("--payload-bytes", type=int, default=20)
    parser.add_argument("--min-period", type=float, default=35.0)
    parser.add_argument("--max-period", type=float, default=95.0)
    parser.add_argument("--traffic-jitter-s", type=float, default=4.0)
    parser.add_argument("--adr-margin-db", type=float, default=7.0)
    parser.add_argument("--candidate-devices", type=int, default=220)
    parser.add_argument("--max-actions", type=int, default=0, help="0 means scenario default: n360->36, n480->48")
    parser.add_argument("--solver-passes", type=int, default=2)
    parser.add_argument("--phase-cost", type=float, default=0.00005)
    parser.add_argument("--channel-cost", type=float, default=0.0008)
    parser.add_argument("--sf-cost", type=float, default=0.0003)
    parser.add_argument("--power-cost", type=float, default=0.0005)
    parser.add_argument("--power-increase-cost", type=float, default=0.0015)
    parser.add_argument("--min-gain", type=float, default=0.0)
    parser.add_argument("--max-phase-candidates", type=int, default=6)
    parser.add_argument("--phase-guard-s", type=float, default=0.20)
    parser.add_argument("--exact-candidates-per-device", type=int, default=12)
    parser.add_argument("--marginal-mode", choices=["incremental"], default="incremental")
    parser.add_argument("--local-neighbor-hop", type=int, default=1)
    parser.add_argument("--hybrid-exact-top", type=int, default=1)
    parser.add_argument("--theta-profile", choices=["strong", "standard"], default="strong")
    parser.add_argument("--safe-link-margin-db", type=float, default=2.5)
    parser.add_argument("--safe-robust-margin-db", type=float, default=0.0)
    parser.add_argument("--safe-diversity-drop", type=int, default=1)
    parser.add_argument("--safe-diversity-margin-db", type=float, default=0.0)
    parser.add_argument("--safe-max-base-drop", type=float, default=0.32)
    parser.add_argument("--safe-under-sensitivity-risk", type=float, default=0.42)
    parser.add_argument("--safe-min-load-reduction", type=float, default=0.00025)
    parser.add_argument("--safe-airtime-utility-weight", type=float, default=14.0)
    parser.add_argument("--safe-airtime-score-weight", type=float, default=120.0)
    parser.add_argument("--safe-under-sensitivity-penalty", type=float, default=0.03)
    parser.add_argument("--include-safe-power-reduction", action="store_true")
    return parser.parse_args()


def scenario_size(token: str) -> int:
    if token.startswith("n"):
        return int(token[1:])
    return int(token)


def scenario_default_budget(num_devices: int) -> int:
    return max(1, int(round(num_devices / 10.0)))


def theta_sets(profile: str) -> tuple[s15.Theta, tuple[s15.Theta, ...], s15.Theta]:
    nominal = s15.Theta("nominal", sf_scale=1.0, same_capture_db=6.0, inter_capture_db=0.0, link_margin_db=0.0, rho_scale=1.0)
    if profile == "strong":
        robust = (
            nominal,
            s15.Theta("strict_capture", sf_scale=1.30, same_capture_db=9.0, inter_capture_db=2.5, link_margin_db=1.5, rho_scale=0.92),
            s15.Theta("strict_link", sf_scale=1.10, same_capture_db=7.5, inter_capture_db=1.5, link_margin_db=2.5, rho_scale=0.88),
            s15.Theta("strict_leakage", sf_scale=1.55, same_capture_db=10.0, inter_capture_db=4.0, link_margin_db=2.0, rho_scale=0.86),
            s15.Theta("lenient", sf_scale=0.85, same_capture_db=4.0, inter_capture_db=-1.0, link_margin_db=-1.0, rho_scale=1.0),
        )
        shifted = s15.Theta("shifted_strong", sf_scale=1.75, same_capture_db=11.5, inter_capture_db=5.0, link_margin_db=3.2, rho_scale=0.80)
    else:
        robust = (
            nominal,
            s15.Theta("strict", sf_scale=1.20, same_capture_db=8.0, inter_capture_db=2.0, link_margin_db=1.0, rho_scale=0.95),
            s15.Theta("lenient", sf_scale=0.85, same_capture_db=4.0, inter_capture_db=-1.0, rho_scale=1.0),
        )
        shifted = s15.Theta("shifted", sf_scale=1.30, same_capture_db=8.5, inter_capture_db=2.5, link_margin_db=1.5, rho_scale=0.92)
    return nominal, robust, shifted


def gateway_count(d: s15.Device, topology: s15.Topology, theta: s15.Theta, sf: int, tx_power: float, margin_db: float) -> int:
    count = 0
    for gw in topology.gateways:
        snr = topology.snr[d.did][gw.gid] + (tx_power - 14.0)
        if snr - (s15.REQ_SNR[sf] + theta.link_margin_db) >= margin_db:
            count += 1
    return count


def noisy_or_base_success(d: s15.Device, topology: s15.Topology, theta: s15.Theta, sf: int, tx_power: float) -> float:
    miss = 1.0
    for gw in topology.gateways:
        snr = topology.snr[d.did][gw.gid] + (tx_power - 14.0)
        threshold = s15.REQ_SNR[sf] + theta.link_margin_db
        base = s15.sigmoid((snr - threshold) / 1.8)
        base = max(0.0, min(0.999, gw.rho * theta.rho_scale * base))
        miss *= 1.0 - base
    return 1.0 - miss


def worst_base_success(d: s15.Device, topology: s15.Topology, thetas: tuple[s15.Theta, ...], sf: int, tx_power: float) -> float:
    return min(noisy_or_base_success(d, topology, theta, sf, tx_power) for theta in thetas)


def load_delta_for_sf(d: s15.Device, target_sf: int) -> float:
    old_load = s15.lora_airtime_s(d.sf, d.payload_bytes) / max(d.period, 1e-9)
    new_load = s15.lora_airtime_s(target_sf, d.payload_bytes) / max(d.period, 1e-9)
    return old_load - new_load


def safe_compression_ok(
    d: s15.Device,
    topology: s15.Topology,
    args: argparse.Namespace,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
    target_sf: int,
    target_power: float,
) -> bool:
    if target_sf >= d.sf:
        return False
    if load_delta_for_sf(d, target_sf) < args.safe_min_load_reduction:
        return False
    nominal_margin = s15.robust_link_margin([], d, topology, nominal_theta, target_sf, target_power)
    if nominal_margin < args.safe_link_margin_db:
        return False
    robust_margin = min(s15.robust_link_margin([], d, topology, theta, target_sf, target_power) for theta in robust_thetas)
    if robust_margin < args.safe_robust_margin_db:
        return False

    old_div = gateway_count(d, topology, nominal_theta, d.sf, d.tx_power_dbm, args.safe_diversity_margin_db)
    new_div = gateway_count(d, topology, nominal_theta, target_sf, target_power, args.safe_diversity_margin_db)
    if new_div < max(1, old_div - args.safe_diversity_drop):
        return False

    old_base = worst_base_success(d, topology, robust_thetas, d.sf, d.tx_power_dbm)
    new_base = worst_base_success(d, topology, robust_thetas, target_sf, target_power)
    if old_base - new_base > args.safe_max_base_drop:
        return False
    if 1.0 - new_base > args.safe_under_sensitivity_risk:
        return False
    return True


def safe_airtime_candidates(
    devices: list[s15.Device],
    did: int,
    topology: s15.Topology,
    args: argparse.Namespace,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
) -> list[tuple[str, float]]:
    d = devices[did]
    candidates: list[tuple[float, tuple[str, float]]] = []
    for sf in range(7, d.sf):
        if safe_compression_ok(d, topology, args, nominal_theta, robust_thetas, sf, d.tx_power_dbm):
            candidates.append((load_delta_for_sf(d, sf), ("sf", float(sf))))
    if args.include_safe_power_reduction and d.tx_power_dbm > 2.0:
        old_base = worst_base_success(d, topology, robust_thetas, d.sf, d.tx_power_dbm)
        for power in (12.0, 10.0, 8.0, 6.0, 4.0, 2.0):
            if power >= d.tx_power_dbm:
                continue
            new_base = worst_base_success(d, topology, robust_thetas, d.sf, power)
            robust_margin = min(s15.robust_link_margin([], d, topology, theta, d.sf, power) for theta in robust_thetas)
            if old_base - new_base <= args.safe_max_base_drop and robust_margin >= args.safe_robust_margin_db:
                candidates.append((0.00001 * (d.tx_power_dbm - power), ("power", power)))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [action for _score, action in candidates]


def safe_airtime_potential(
    devices: list[s15.Device],
    did: int,
    topology: s15.Topology,
    args: argparse.Namespace,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
) -> float:
    best = 0.0
    for action_type, value in safe_airtime_candidates(devices, did, topology, args, nominal_theta, robust_thetas):
        if action_type == "sf":
            best = max(best, load_delta_for_sf(devices[did], int(value)))
    return best


def action_load_delta(devices: list[s15.Device], did: int, action_type: str, value: float) -> float:
    d = devices[did]
    if action_type == "sf":
        return load_delta_for_sf(d, int(value))
    return 0.0


def base_risk_delta(
    devices: list[s15.Device],
    did: int,
    action_type: str,
    value: float,
    topology: s15.Topology,
    robust_thetas: tuple[s15.Theta, ...],
) -> float:
    d = devices[did]
    old_base = worst_base_success(d, topology, robust_thetas, d.sf, d.tx_power_dbm)
    if action_type == "sf":
        new_base = worst_base_success(d, topology, robust_thetas, int(value), d.tx_power_dbm)
    elif action_type == "power":
        new_base = worst_base_success(d, topology, robust_thetas, d.sf, value)
    else:
        new_base = old_base
    return max(0.0, old_base - new_base)


def action_heuristic_score_step27(
    devices: list[s15.Device],
    did: int,
    action_type: str,
    value: float,
    args: argparse.Namespace,
) -> float:
    d = devices[did]
    if action_type == "sf":
        load_delta = action_load_delta(devices, did, action_type, value)
        relative_airtime = 100.0 * (
            s15.lora_airtime_s(d.sf, d.payload_bytes) - s15.lora_airtime_s(int(value), d.payload_bytes)
        ) / max(s15.lora_airtime_s(d.sf, d.payload_bytes), 1e-9)
        return args.safe_airtime_score_weight * load_delta + relative_airtime
    return s15.action_heuristic_score(args, devices, did, action_type, value)


def candidate_actions_step27(
    devices: list[s15.Device],
    graph: s15.EventGraph,
    did: int,
    topology: s15.Topology,
    args: argparse.Namespace,
    method: s15.MethodSpec,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
) -> list[tuple[str, float]]:
    raw: list[tuple[str, float]] = []
    for action_type, value in s15.candidate_actions_cached(devices, graph, did, topology, args, method, nominal_theta):
        if action_type not in {"sf", "power"}:
            raw.append((action_type, value))
    raw.extend(safe_airtime_candidates(devices, did, topology, args, nominal_theta, robust_thetas))

    grouped: dict[str, list[tuple[float, tuple[str, float]]]] = {}
    seen: set[tuple[str, float]] = set()
    for action in raw:
        key = (action[0], round(action[1], 9))
        if key in seen:
            continue
        seen.add(key)
        score = action_heuristic_score_step27(devices, did, action[0], action[1], args)
        grouped.setdefault(action[0], []).append((score, action))
    for items in grouped.values():
        items.sort(key=lambda item: item[0], reverse=True)

    selected: list[tuple[str, float]] = []
    quotas = {
        "sf": min(4, max(2, args.exact_candidates_per_device // 2)),
        "phase": max(1, args.exact_candidates_per_device // 3),
        "channel": 1,
        "power": 1,
    }
    for action_type in ("sf", "phase", "channel", "power"):
        for _score, action in grouped.get(action_type, [])[: quotas.get(action_type, 1)]:
            if action not in selected:
                selected.append(action)
    leftovers = [item for items in grouped.values() for item in items]
    leftovers.sort(key=lambda item: item[0], reverse=True)
    for _score, action in leftovers:
        if len(selected) >= args.exact_candidates_per_device:
            break
        if action not in selected:
            selected.append(action)
    return selected[: args.exact_candidates_per_device]


def device_scores_step27(
    graph: s15.EventGraph,
    devices: list[s15.Device],
    topology: s15.Topology,
    args: argparse.Namespace,
    method: s15.MethodSpec,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
) -> dict[int, float]:
    scores = s15.device_criticality_scores_from_graph(graph, devices, topology, args, method, nominal_theta)
    out: dict[int, float] = {}
    for d in devices:
        airtime_potential = safe_airtime_potential(devices, d.did, topology, args, nominal_theta, robust_thetas)
        out[d.did] = scores.get(d.did, 0.0) + args.safe_airtime_score_weight * airtime_potential
    return out


def run_safe_airtime_solver(
    devices: list[s15.Device],
    topology: s15.Topology,
    args: argparse.Namespace,
    nominal_theta: s15.Theta,
    robust_thetas: tuple[s15.Theta, ...],
) -> tuple[list[s15.Device], dict[str, float]]:
    started = time.perf_counter()
    current_devices = list(devices)
    current_graph = s15.EventGraph.from_devices(current_devices, args.sim_time)
    actions = 0
    channel_actions = 0
    phase_actions = 0
    sf_actions = 0
    power_actions = 0
    accepted_gain = 0.0
    accepted_airtime_gain = 0.0
    accepted_base_risk_delta = 0.0
    total_cost = 0.0

    for _solver_pass in range(max(1, args.solver_passes)):
        if actions >= args.max_actions:
            break
        scores = device_scores_step27(current_graph, current_devices, topology, args, SAFE_METHOD, nominal_theta, robust_thetas)
        ranked = [did for did, score in sorted(scores.items(), key=lambda item: item[1], reverse=True) if score > 0.0]
        ranked = ranked[: args.candidate_devices]
        accepted_this_pass = 0
        for did in ranked:
            if actions >= args.max_actions:
                break
            candidates = candidate_actions_step27(current_devices, current_graph, did, topology, args, SAFE_METHOD, nominal_theta, robust_thetas)
            best_gain = 0.0
            best_devices: list[s15.Device] | None = None
            best_patch: s15.EventGraphPatch | None = None
            best_type = ""
            best_cost = 0.0
            best_load_delta = 0.0
            best_risk_delta = 0.0
            for action_type, value in candidates:
                trial_devices = s15.apply_action(current_devices, did, action_type, value)
                trial_patch = current_graph.patch_device(trial_devices[did], args.sim_time)
                robust_delta = s15.robust_incremental_delta(current_graph, trial_patch, did, topology, args, SAFE_METHOD, robust_thetas)
                load_delta = action_load_delta(current_devices, did, action_type, value)
                risk_delta = base_risk_delta(current_devices, did, action_type, value, topology, robust_thetas)
                cost = s15.action_cost(args, current_devices, did, action_type, value)
                gain = (
                    robust_delta
                    + args.safe_airtime_utility_weight * load_delta
                    - args.safe_under_sensitivity_penalty * risk_delta
                    - cost
                )
                if gain > best_gain:
                    best_gain = gain
                    best_devices = trial_devices
                    best_patch = trial_patch
                    best_type = action_type
                    best_cost = cost
                    best_load_delta = load_delta
                    best_risk_delta = risk_delta
            if best_devices is not None and best_patch is not None and best_gain > args.min_gain:
                current_devices = best_devices
                current_graph = best_patch.materialize()
                actions += 1
                accepted_this_pass += 1
                accepted_gain += best_gain
                accepted_airtime_gain += best_load_delta
                accepted_base_risk_delta += best_risk_delta
                total_cost += best_cost
                if best_type == "channel":
                    channel_actions += 1
                elif best_type == "phase":
                    phase_actions += 1
                elif best_type == "sf":
                    sf_actions += 1
                elif best_type == "power":
                    power_actions += 1
        if accepted_this_pass == 0:
            break

    return current_devices, {
        "actions": float(actions),
        "channel_actions": float(channel_actions),
        "phase_actions": float(phase_actions),
        "sf_actions": float(sf_actions),
        "power_actions": float(power_actions),
        "solver_runtime_s": time.perf_counter() - started,
        "accepted_gain": accepted_gain,
        "accepted_airtime_load_delta": accepted_airtime_gain,
        "accepted_base_risk_delta": accepted_base_risk_delta,
        "action_cost": total_cost,
    }


def json_compact(values: list[float]) -> str:
    return json.dumps(values, ensure_ascii=True, separators=(",", ":"))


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


def export_case(
    out_dir: Path,
    scenario_id: str,
    seed: int,
    method: s15.MethodSpec,
    devices: list[s15.Device],
    topology: s15.Topology,
    args: argparse.Namespace,
    nominal_metrics: dict[str, float],
    shifted_metrics: dict[str, float],
    action_stats: dict[str, float],
) -> dict[str, object]:
    case_dir = out_dir / "configs" / scenario_id / f"seed_{seed:02d}" / method.name
    case_dir.mkdir(parents=True, exist_ok=True)

    gateway_rows = [
        {"gateway_id": gw.gid, "x_m": gw.x, "y_m": gw.y}
        for gw in topology.gateways
    ]
    write_csv(case_dir / "gateways.csv", gateway_rows)

    device_rows: list[dict[str, object]] = []
    for d in devices:
        rssi = list(topology.rssi[d.did])
        snr = list(topology.snr[d.did])
        adjusted_rssi = [value + (d.tx_power_dbm - 14.0) for value in rssi]
        bgw = max(range(len(adjusted_rssi)), key=lambda gid: adjusted_rssi[gid])
        device_rows.append(
            {
                "scenario_id": scenario_id,
                "seed": seed,
                "method": method.name,
                "device_id": d.did,
                "x_m": d.x,
                "y_m": d.y,
                "period_s": d.period,
                "base_phase_s": d.base_phase,
                "phase_shift_s": d.phase_shift,
                "start_offset_s": (d.base_phase + d.phase_shift) % d.period,
                "channel": d.channel,
                "frequency_hz": 868100000 + d.channel * 200000,
                "sf": d.sf,
                "bandwidth_hz": 125000,
                "coding_rate_denom": 5,
                "tx_power_dbm": d.tx_power_dbm,
                "payload_bytes": d.payload_bytes,
                "best_gateway": bgw,
                "best_rssi_dbm": adjusted_rssi[bgw],
                "best_snr_db": snr[bgw] + (d.tx_power_dbm - 14.0),
                "rssi_dbm_by_gateway": json_compact(rssi),
                "snr_db_by_gateway": json_compact(snr),
                "jitters_s": json_compact(list(d.jitters)),
            }
        )
    write_csv(case_dir / "devices.csv", device_rows)

    events = s15.build_events(devices, args.sim_time)
    event_rows: list[dict[str, object]] = []
    for e in events:
        rssi = [value + (e.tx_power_dbm - 14.0) for value in topology.rssi[e.did]]
        bgw = max(range(len(rssi)), key=lambda gid: rssi[gid])
        event_rows.append(
            {
                "scenario_id": scenario_id,
                "seed": seed,
                "method": method.name,
                "event_id": e.eid,
                "device_id": e.did,
                "start_s": e.start,
                "end_s": e.end,
                "airtime_s": e.airtime,
                "phase_delay_s": e.phase_delay,
                "channel": e.channel,
                "frequency_hz": 868100000 + e.channel * 200000,
                "sf": e.sf,
                "bandwidth_hz": 125000,
                "tx_power_dbm": e.tx_power_dbm,
                "payload_bits": e.payload_bits,
                "payload_bytes": int(e.payload_bits / 8),
                "best_gateway": bgw,
                "best_rssi_dbm": rssi[bgw],
                "best_snr_db": rssi[bgw] - s15.NOISE_DBM,
                "rssi_dbm_by_gateway": json_compact(rssi),
            }
        )
    write_csv(case_dir / "events.csv", event_rows)

    scenario_payload = {
        "scenario_id": scenario_id,
        "seed": seed,
        "method": method.name,
        "step": 27,
        "safe_airtime_layer": method.name == SAFE_METHOD.name,
        "settings": {
            "num_devices": args.num_devices,
            "num_gateways": args.num_gateways,
            "num_channels": args.num_channels,
            "max_actions": args.max_actions,
            "candidate_devices": args.candidate_devices,
            "safe_link_margin_db": args.safe_link_margin_db,
            "safe_robust_margin_db": args.safe_robust_margin_db,
            "safe_under_sensitivity_risk": args.safe_under_sensitivity_risk,
            "safe_airtime_utility_weight": args.safe_airtime_utility_weight,
        },
        "action_stats": action_stats,
        "internal_reference_metrics": {
            "nominal": nominal_metrics,
            "shifted": shifted_metrics,
        },
    }
    (case_dir / "scenario.json").write_text(json.dumps(scenario_payload, ensure_ascii=True, indent=2), encoding="utf-8")

    return {
        "scenario_id": scenario_id,
        "seed": seed,
        "method": method.name,
        "num_devices": args.num_devices,
        "num_gateways": args.num_gateways,
        "num_channels": args.num_channels,
        "max_actions": args.max_actions,
        **action_stats,
        "gateways_csv": (case_dir / "gateways.csv").as_posix(),
        "devices_csv": (case_dir / "devices.csv").as_posix(),
        "events_csv": (case_dir / "events.csv").as_posix(),
        "scenario_json": (case_dir / "scenario.json").as_posix(),
        "nominal_expected_pdr": nominal_metrics["expected_pdr"],
        "nominal_pdr": nominal_metrics["pdr"],
        "nominal_collision_rate": nominal_metrics["collision_rate"],
        "nominal_energy_per_delivered_mj": nominal_metrics["energy_per_delivered_mj"],
        "shifted_expected_pdr": shifted_metrics["expected_pdr"],
        "shifted_pdr": shifted_metrics["pdr"],
        "shifted_collision_rate": shifted_metrics["collision_rate"],
        "shifted_energy_per_delivered_mj": shifted_metrics["energy_per_delivered_mj"],
    }


def summarize_step27(rows: list[dict[str, object]]) -> list[dict[str, object]]:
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
                "nominal_expected_pdr_mean": sum(float(row["nominal_expected_pdr"]) for row in items) / len(items),
                "nominal_pdr_mean": sum(float(row["nominal_pdr"]) for row in items) / len(items),
                "shifted_expected_pdr_mean": sum(float(row["shifted_expected_pdr"]) for row in items) / len(items),
                "shifted_pdr_mean": sum(float(row["shifted_pdr"]) for row in items) / len(items),
                "actions_mean": sum(float(row["actions"]) for row in items) / len(items),
                "sf_actions_mean": sum(float(row["sf_actions"]) for row in items) / len(items),
                "phase_actions_mean": sum(float(row["phase_actions"]) for row in items) / len(items),
                "accepted_airtime_load_delta_mean": sum(float(row.get("accepted_airtime_load_delta", 0.0)) for row in items) / len(items),
                "accepted_base_risk_delta_mean": sum(float(row.get("accepted_base_risk_delta", 0.0)) for row in items) / len(items),
            }
        )
    return out


def write_report(args: argparse.Namespace, summary_rows: list[dict[str, object]], manifest_rows: list[dict[str, object]]) -> Path:
    lines = [
        "# Step 27: Safe Airtime-Compression Layer\n\n",
        "## What Changed\n\n",
        "Step27 upgrades ADR-anchored SF/power refinement into a formal safe airtime-compression layer. Multi-level SF reductions are considered as single device-level actions only when they satisfy link-margin, robust-margin, gateway-diversity, and under-sensitivity-risk constraints. Accepted actions must improve the augmented robust potential: reliability potential plus airtime-load reduction minus safety-risk and reconfiguration costs.\n\n",
        "## Internal LoRaSim-Style Results\n\n",
        "| Scenario | Method | Exp. PDR | Sampled PDR | Shifted Exp. PDR | Actions | SF actions | Phase actions | Airtime delta | Base-risk delta |\n",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|\n",
    ]
    for row in summary_rows:
        lines.append(
            f"| {row['scenario_id']} | {row['method']} | {float(row['nominal_expected_pdr_mean']):.4f} | "
            f"{float(row['nominal_pdr_mean']):.4f} | {float(row['shifted_expected_pdr_mean']):.4f} | "
            f"{float(row['actions_mean']):.1f} | {float(row['sf_actions_mean']):.1f} | "
            f"{float(row['phase_actions_mean']):.1f} | {float(row['accepted_airtime_load_delta_mean']):.4f} | "
            f"{float(row['accepted_base_risk_delta_mean']):.4f} |\n"
        )
    lines.extend(
        [
            "\n## Replay Manifest\n\n",
            f"- Manifest rows: {len(manifest_rows)}\n",
            f"- Manifest: `{(args.out_dir / 'manifest.csv').as_posix()}`\n",
            "\n## Next Validation\n\n",
            "The immediate next check is action-budget-normalized ns-3 replay for `DR-CIGMA-SafeAC` against the Step24/Step26 budgeted FADR/EXPLoRa baselines. If the ns-3 PDR moves close to `Swap-DRPhase-FADRSF` while retaining lower conflict pressure than pure SF baselines, Step27 becomes the main method version.\n",
        ]
    )
    path = args.paper_dir / "dr_cigma_step27_safe_airtime_compression.md"
    path.write_text("".join(lines), encoding="utf-8")
    return path


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    seeds = [int(seed.strip()) for seed in args.seeds.split(",") if seed.strip()]
    nominal_theta, robust_thetas, shifted_theta = theta_sets(args.theta_profile)
    scenario_tokens = [token.strip() for token in args.scenarios.split(",") if token.strip()]

    manifest_rows: list[dict[str, object]] = []
    for token in scenario_tokens:
        num_devices = scenario_size(token)
        scenario_args = copy.copy(args)
        scenario_args.num_devices = num_devices
        scenario_args.max_actions = args.max_actions if args.max_actions > 0 else scenario_default_budget(num_devices)
        scenario_id = f"n{num_devices}_g{args.num_gateways}_c{args.num_channels}_b{scenario_args.max_actions}_uniform"
        for seed in seeds:
            topology, base_devices = s15.make_topology_and_devices(scenario_args, seed)
            for method in (ADR_METHOD, REFERENCE_METHOD, SAFE_METHOD):
                started = time.perf_counter()
                if method.name == SAFE_METHOD.name:
                    controlled, action_stats = run_safe_airtime_solver(copy.deepcopy(base_devices), topology, scenario_args, nominal_theta, robust_thetas)
                else:
                    controlled, action_stats = s15.run_safe_solver(copy.deepcopy(base_devices), topology, scenario_args, method, nominal_theta, robust_thetas)
                action_stats["export_runtime_s"] = time.perf_counter() - started
                nominal_metrics = s15.evaluate_physical(controlled, topology, scenario_args, nominal_theta)
                shifted_metrics = s15.evaluate_physical(controlled, topology, scenario_args, shifted_theta)
                manifest_rows.append(
                    export_case(
                        args.out_dir,
                        scenario_id,
                        seed,
                        method,
                        controlled,
                        topology,
                        scenario_args,
                        nominal_metrics,
                        shifted_metrics,
                        action_stats,
                    )
                )

    summary_rows = summarize_step27(manifest_rows)
    write_csv(args.out_dir / "manifest.csv", manifest_rows)
    write_csv(args.out_dir / "step27_summary.csv", summary_rows)
    report = write_report(args, summary_rows, manifest_rows)
    print(f"Wrote {args.out_dir / 'manifest.csv'}")
    print(f"Wrote {args.out_dir / 'step27_summary.csv'}")
    print(f"Wrote {report}")


if __name__ == "__main__":
    main()
