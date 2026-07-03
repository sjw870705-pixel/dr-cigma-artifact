#!/usr/bin/env python3
"""Step 15: cached pairwise event graph and incremental robust delta for DR-CIGMA.

This script keeps the Step 14 physical/modeling assumptions, but upgrades the
solver computation structure:

  - cache pairwise same-channel event overlaps as an event graph;
  - evaluate each device action by replacing only that device's event set;
  - compute robust marginal gain on the affected old/new event neighborhood.

  Layer 1: calibrated gateway interference;
  Layer 2: diversity-aware reliability potential;
  Layer 3: robust device-level multi-timescale control.

Enhancements:
  - criticality-guided device scoring from dU/dP;
  - conflict-window phase candidates;
  - ADR-anchored SF/power refinement;
  - stronger LoRaWAN baselines and action-budget sweep.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import random
import statistics
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable


REQ_SNR = {7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}
SF_PROFILE = {0: 1.0, 1: 0.35, 2: 0.20, 3: 0.10, 4: 0.05, 5: 0.02}
NOISE_DBM = -174.0 + 10.0 * math.log10(125_000.0) + 6.0
EPS_R = 1e-4


@dataclass(frozen=True)
class Theta:
    name: str
    sf_scale: float = 1.0
    same_capture_db: float = 6.0
    inter_capture_db: float = 0.0
    link_margin_db: float = 0.0
    rho_scale: float = 1.0


@dataclass(frozen=True)
class Gateway:
    gid: int
    x: float
    y: float
    rho: float


@dataclass(frozen=True)
class Device:
    did: int
    x: float
    y: float
    period: float
    base_phase: float
    phase_shift: float
    channel: int
    sf: int
    tx_power_dbm: float
    payload_bytes: int
    jitters: tuple[float, ...]


@dataclass(frozen=True)
class Event:
    eid: int
    did: int
    start: float
    end: float
    airtime: float
    channel: int
    sf: int
    payload_bits: int
    tx_power_dbm: float
    phase_delay: float


@dataclass(frozen=True)
class Topology:
    seed: int
    area_m: float
    gateways: tuple[Gateway, ...]
    rssi: tuple[tuple[float, ...], ...]
    snr: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class MethodSpec:
    name: str
    layer_mode: str
    diversity_mode: str
    base_link: bool
    robust: bool
    solver: str
    action_space: str
    scoring: str = "criticality"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Step 15 cached-incremental DR-CIGMA simulation.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/mvp/lorasim_step15"))
    parser.add_argument("--paper-dir", type=Path, default=Path("paper_draft"))
    parser.add_argument("--num-devices", type=int, default=360)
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
    parser.add_argument("--seeds", type=str, default="0,1,2")
    parser.add_argument("--candidate-devices", type=int, default=24)
    parser.add_argument("--max-actions", type=int, default=36)
    parser.add_argument("--payload-bytes", type=int, default=20)
    parser.add_argument("--min-period", type=float, default=35.0)
    parser.add_argument("--max-period", type=float, default=95.0)
    parser.add_argument("--traffic-jitter-s", type=float, default=4.0)
    parser.add_argument("--adr-margin-db", type=float, default=7.0)
    parser.add_argument("--phase-cost", type=float, default=0.00005)
    parser.add_argument("--channel-cost", type=float, default=0.0008)
    parser.add_argument("--sf-cost", type=float, default=0.0003)
    parser.add_argument("--power-cost", type=float, default=0.0005)
    parser.add_argument("--power-increase-cost", type=float, default=0.0015)
    parser.add_argument("--min-gain", type=float, default=0.0)
    parser.add_argument("--max-phase-candidates", type=int, default=6)
    parser.add_argument("--solver-passes", type=int, default=2)
    parser.add_argument("--phase-guard-s", type=float, default=0.20)
    parser.add_argument("--budget-sweep", type=str, default="0,18,36")
    parser.add_argument("--exact-candidates-per-device", type=int, default=3)
    parser.add_argument("--marginal-mode", choices=["exact", "local", "hybrid", "incremental"], default="incremental")
    parser.add_argument("--local-neighbor-hop", type=int, default=1)
    parser.add_argument("--hybrid-exact-top", type=int, default=1)
    parser.add_argument("--theta-profile", choices=["standard", "strong"], default="strong")
    parser.add_argument(
        "--methods",
        type=str,
        default="ADR-Random,NominalOnly-Full,DR-CIGMA-Full",
        help="Comma-separated method names to run. Use ALL to run every registered method.",
    )
    return parser.parse_args()


def sigmoid(x: float) -> float:
    if x >= 40.0:
        return 1.0
    if x <= -40.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    pos = (len(xs) - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    return xs[lo] * (hi - pos) + xs[hi] * (pos - lo)


def jain(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sum(values)
    ss = sum(v * v for v in values)
    if ss <= 0.0:
        return 0.0
    return (s * s) / (len(values) * ss)


def mean_ci95(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return values[0], 0.0
    sd = statistics.stdev(values)
    return statistics.mean(values), 1.96 * sd / math.sqrt(len(values))


def stable_uniform(seed: int, event_id: int, gateway_id: int, theta_name: str) -> float:
    raw = f"{seed}:{event_id}:{gateway_id}:{theta_name}".encode("utf-8")
    digest = hashlib.blake2b(raw, digest_size=8).digest()
    integer = int.from_bytes(digest, "big")
    return (integer + 0.5) / (2**64)


def lora_airtime_s(sf: int, payload_bytes: int, bw: int = 125_000, cr: int = 1) -> float:
    """LoRa airtime formula used by LoRaSim-style simulators."""
    preamble = 8
    ih = 0
    crc = 1
    de = 1 if sf >= 11 else 0
    tsym = (2**sf) / bw
    tpreamble = (preamble + 4.25) * tsym
    numerator = 8 * payload_bytes - 4 * sf + 28 + 16 * crc - 20 * ih
    denominator = 4 * (sf - 2 * de)
    payload_sym = 8 + max(math.ceil(numerator / denominator) * (cr + 4), 0)
    return tpreamble + payload_sym * tsym


def gateway_positions(num_gateways: int, area_m: float) -> tuple[Gateway, ...]:
    cx = area_m / 2.0
    cy = area_m / 2.0
    if num_gateways == 1:
        return (Gateway(0, cx, cy, 1.0),)
    radius = area_m * 0.30
    out: list[Gateway] = []
    for gid in range(num_gateways):
        angle = 2.0 * math.pi * gid / num_gateways - math.pi / 2.0
        out.append(Gateway(gid, cx + radius * math.cos(angle), cy + radius * math.sin(angle), 1.0))
    return tuple(out)


def path_loss_db(distance_m: float, shadow_db: float) -> float:
    distance_km = max(distance_m / 1000.0, 0.02)
    return 127.41 + 20.8 * math.log10(distance_km) + shadow_db


def choose_adr_sf(best_snr: float, margin_db: float = 3.0) -> int:
    for sf in range(7, 13):
        if best_snr >= REQ_SNR[sf] + margin_db:
            return sf
    return 12


def make_topology_and_devices(args: argparse.Namespace, seed: int) -> tuple[Topology, list[Device]]:
    rng = random.Random(seed)
    gateways = gateway_positions(args.num_gateways, args.area_m)

    def clipped_position(x: float, y: float) -> tuple[float, float]:
        return (min(max(x, 0.0), args.area_m), min(max(y, 0.0), args.area_m))

    def polar_position(cx: float, cy: float, radius: float, angle: float) -> tuple[float, float]:
        return clipped_position(cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    raw_positions: list[tuple[float, float]] = []
    if args.topology_mode == "uniform":
        raw_positions = [(rng.uniform(0, args.area_m), rng.uniform(0, args.area_m)) for _ in range(args.num_devices)]
    elif args.topology_mode == "capture_stress":
        focus = gateways[0]
        for did in range(args.num_devices):
            angle = rng.uniform(0.0, 2.0 * math.pi)
            if did % 3 == 0:
                radius = rng.uniform(250.0, 900.0)
            elif did % 3 == 1:
                radius = rng.uniform(1800.0, 3200.0)
            else:
                radius = rng.uniform(3800.0, 5600.0)
            raw_positions.append(polar_position(focus.x, focus.y, radius, angle))
    elif args.topology_mode == "gateway_diversity":
        cx = args.area_m / 2.0
        cy = args.area_m / 2.0
        for did in range(args.num_devices):
            angle = rng.uniform(0.0, 2.0 * math.pi)
            radius = args.area_m * math.sqrt(rng.random()) * 0.16
            raw_positions.append(polar_position(cx, cy, radius, angle))
    elif args.topology_mode == "clustered":
        centers = []
        for gw in gateways[: max(1, min(len(gateways), 3))]:
            angle = rng.uniform(0.0, 2.0 * math.pi)
            radius = rng.uniform(500.0, 1500.0)
            centers.append(polar_position(gw.x, gw.y, radius, angle))
        while len(centers) < 4:
            centers.append((rng.uniform(0.15 * args.area_m, 0.85 * args.area_m), rng.uniform(0.15 * args.area_m, 0.85 * args.area_m)))
        for did in range(args.num_devices):
            cx, cy = centers[did % len(centers)]
            raw_positions.append(clipped_position(rng.gauss(cx, 650.0), rng.gauss(cy, 650.0)))
    elif args.topology_mode == "edge_heavy":
        cx = args.area_m / 2.0
        cy = args.area_m / 2.0
        for did in range(args.num_devices):
            angle = rng.uniform(0.0, 2.0 * math.pi)
            radius = rng.uniform(0.40 * args.area_m, 0.58 * args.area_m)
            if did % 5 == 0:
                radius = rng.uniform(0.58 * args.area_m, 0.70 * args.area_m)
            raw_positions.append(polar_position(cx, cy, radius, angle))
    else:
        raise ValueError(f"unknown topology_mode: {args.topology_mode}")

    rssi: list[list[float]] = []
    snr: list[list[float]] = []
    for did, (x, y) in enumerate(raw_positions):
        row_rssi: list[float] = []
        row_snr: list[float] = []
        for gw in gateways:
            dist = math.hypot(x - gw.x, y - gw.y)
            shadow_rng = random.Random((seed + 1) * 100_003 + did * 997 + gw.gid)
            shadow = shadow_rng.gauss(0.0, args.shadow_std_db)
            rx = 14.0 - path_loss_db(dist, shadow)
            row_rssi.append(rx)
            row_snr.append(rx - NOISE_DBM)
        rssi.append(row_rssi)
        snr.append(row_snr)

    devices: list[Device] = []
    max_possible_packets = int(args.sim_time / max(args.min_period, 1.0)) + 8
    for did, (x, y) in enumerate(raw_positions):
        period = rng.uniform(args.min_period, args.max_period)
        phase = rng.uniform(0.0, period)
        best_snr = max(snr[did])
        sf = choose_adr_sf(best_snr, margin_db=args.adr_margin_db)
        jitters = tuple(rng.uniform(-args.traffic_jitter_s, args.traffic_jitter_s) for _ in range(max_possible_packets))
        devices.append(
            Device(
                did=did,
                x=x,
                y=y,
                period=period,
                base_phase=phase,
                phase_shift=0.0,
                channel=rng.randrange(args.num_channels),
                sf=sf,
                tx_power_dbm=14.0,
                payload_bytes=args.payload_bytes,
                jitters=jitters,
            )
        )

    topology = Topology(
        seed=seed,
        area_m=args.area_m,
        gateways=gateways,
        rssi=tuple(tuple(row) for row in rssi),
        snr=tuple(tuple(row) for row in snr),
    )
    return topology, devices


def clone_devices(devices: list[Device]) -> list[Device]:
    return list(devices)


def apply_load_balanced_channels(devices: list[Device], num_channels: int) -> list[Device]:
    loads = [0.0 for _ in range(num_channels)]
    out = list(devices)
    order = sorted(range(len(out)), key=lambda i: lora_airtime_s(out[i].sf, out[i].payload_bytes) / out[i].period, reverse=True)
    for did in order:
        channel = min(range(num_channels), key=lambda c: loads[c])
        d = out[did]
        out[did] = replace(d, channel=channel)
        loads[channel] += lora_airtime_s(d.sf, d.payload_bytes) / d.period
    return out


def build_device_events(device: Device, sim_time: float, start_eid: int = 0) -> list[Event]:
    events: list[Event] = []
    airtime = lora_airtime_s(device.sf, device.payload_bytes)
    phase = (device.base_phase + device.phase_shift) % device.period
    phase_delay = min(device.phase_shift % device.period, (-device.phase_shift) % device.period)
    k = 0
    while True:
        jitter = device.jitters[k] if k < len(device.jitters) else 0.0
        start = phase + k * device.period + jitter
        if start >= sim_time:
            break
        if start >= 0.0:
            events.append(
                Event(
                    eid=start_eid + len(events),
                    did=device.did,
                    start=start,
                    end=start + airtime,
                    airtime=airtime,
                    channel=device.channel,
                    sf=device.sf,
                    payload_bits=8 * device.payload_bytes,
                    tx_power_dbm=device.tx_power_dbm,
                    phase_delay=phase_delay,
                )
            )
        k += 1
        if k > len(device.jitters) + 4:
            break
    return events


def build_events(devices: list[Device], sim_time: float) -> list[Event]:
    events: list[Event] = []
    next_eid = 0
    for d in devices:
        new_events = build_device_events(d, sim_time, next_eid)
        next_eid += len(new_events)
        events.extend(new_events)
    events.sort(key=lambda e: e.start)
    return [replace(e, eid=i) for i, e in enumerate(events)]


def sf_weight(sf_target: int, sf_interferer: int, theta: Theta) -> float:
    diff = abs(sf_target - sf_interferer)
    return min(1.0, theta.sf_scale * SF_PROFILE.get(diff, SF_PROFILE[5]))


def rx_rssi_dbm(event: Event, topology: Topology, gateway_id: int) -> float:
    return topology.rssi[event.did][gateway_id] + (event.tx_power_dbm - 14.0)


def rx_snr_db(event: Event, topology: Topology, gateway_id: int) -> float:
    return rx_rssi_dbm(event, topology, gateway_id) - NOISE_DBM


def capture_risk(
    target: Event,
    interferer: Event,
    gateway_id: int,
    topology: Topology,
    theta: Theta,
) -> float:
    rssi_target = rx_rssi_dbm(target, topology, gateway_id)
    rssi_interferer = rx_rssi_dbm(interferer, topology, gateway_id)
    margin = rssi_target - rssi_interferer
    threshold = theta.same_capture_db if target.sf == interferer.sf else theta.inter_capture_db
    return sigmoid((threshold - margin) / 2.0)


def capture_floor(target: Event, gateway_id: int, topology: Topology) -> float:
    rssi_target = rx_rssi_dbm(target, topology, gateway_id)
    return 0.30 if rssi_target >= -105.0 else 0.10


def edge_weight(
    target: Event,
    interferer: Event,
    gateway_id: int,
    overlap_s: float,
    topology: Topology,
    theta: Theta,
    layer_mode: str,
) -> float:
    if overlap_s <= 0.0:
        return 0.0
    if layer_mode == "binary":
        return 1.0
    tau = min(1.0, overlap_s / max(target.airtime, 1e-9))
    sfw = sf_weight(target.sf, interferer.sf, theta)
    if layer_mode == "sf_time":
        return tau * sfw
    cap = capture_risk(target, interferer, gateway_id, topology, theta)
    if layer_mode == "full_capture":
        return tau * sfw * cap
    if layer_mode == "calibrated":
        return tau * sfw * max(capture_floor(target, gateway_id, topology), cap)
    raise ValueError(f"unknown layer_mode: {layer_mode}")


def compute_pressures(
    events: list[Event],
    topology: Topology,
    theta: Theta,
    layer_mode: str,
) -> tuple[list[list[float]], dict[str, float]]:
    g_count = len(topology.gateways)
    pressures = [[0.0 for _ in range(g_count)] for _ in events]
    overlap_pairs = 0
    weighted_sum = 0.0

    by_channel: dict[int, list[Event]] = {}
    for e in events:
        by_channel.setdefault(e.channel, []).append(e)

    for channel_events in by_channel.values():
        ordered = sorted(channel_events, key=lambda e: e.start)
        n = len(ordered)
        for i in range(n):
            a = ordered[i]
            j = i + 1
            while j < n and ordered[j].start < a.end:
                b = ordered[j]
                overlap = min(a.end, b.end) - max(a.start, b.start)
                if overlap > 0.0:
                    overlap_pairs += 1
                    for gw_id in range(g_count):
                        wab = edge_weight(a, b, gw_id, overlap, topology, theta, layer_mode)
                        wba = edge_weight(b, a, gw_id, overlap, topology, theta, layer_mode)
                        pressures[a.eid][gw_id] += wab
                        pressures[b.eid][gw_id] += wba
                        weighted_sum += wab + wba
                j += 1

    return pressures, {"overlap_pairs": float(overlap_pairs), "weighted_pressure_sum": weighted_sum}


def base_link_prob(event: Event, topology: Topology, gateway_id: int, theta: Theta, enabled: bool) -> float:
    if not enabled:
        return 1.0
    snr = rx_snr_db(event, topology, gateway_id)
    threshold = REQ_SNR[event.sf] + theta.link_margin_db
    return sigmoid((snr - threshold) / 1.8)


def event_reliabilities(
    events: list[Event],
    topology: Topology,
    theta: Theta,
    layer_mode: str,
    diversity_mode: str,
    base_link: bool,
) -> tuple[list[float], list[list[float]], dict[str, float]]:
    pressures, stats = compute_pressures(events, topology, theta, layer_mode)
    reliabilities: list[float] = []
    for e in events:
        q_by_g: list[float] = []
        b_by_g: list[float] = []
        for gw in topology.gateways:
            b = base_link_prob(e, topology, gw.gid, theta, base_link)
            p = pressures[e.eid][gw.gid]
            q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-p))
            q_by_g.append(q)
            b_by_g.append(min(0.999, gw.rho * theta.rho_scale * b))
        if diversity_mode == "noisy_or":
            miss = 1.0
            for q in q_by_g:
                miss *= 1.0 - q
            r = 1.0 - miss
        elif diversity_mode == "single":
            r = max(q_by_g)
        elif diversity_mode == "naive_sum":
            base_miss = 1.0
            for b in b_by_g:
                base_miss *= 1.0 - b
            base_any = 1.0 - base_miss
            r = base_any * math.exp(-sum(pressures[e.eid]))
        else:
            raise ValueError(f"unknown diversity_mode: {diversity_mode}")
        reliabilities.append(max(0.0, min(0.999, r)))
    return reliabilities, pressures, stats


def utility_for_theta(
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> float:
    events = build_events(devices, args.sim_time)
    if not events:
        return -1e9
    reliabilities, _, _ = event_reliabilities(
        events,
        topology,
        theta,
        method.layer_mode,
        method.diversity_mode,
        method.base_link,
    )
    return sum(math.log(EPS_R + r) for r in reliabilities) / len(reliabilities)


def robust_utility(
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta_set: tuple[Theta, ...],
) -> float:
    return min(utility_for_theta(devices, topology, args, method, theta) for theta in theta_set)


def overlap_seconds(a: Event, b: Event) -> float:
    if a.channel != b.channel:
        return 0.0
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


@dataclass(frozen=True)
class EventGraph:
    """Cached pairwise event-overlap graph for incremental action evaluation."""

    events: dict[int, Event]
    device_to_eids: dict[int, set[int]]
    channel_to_eids: dict[int, list[int]]
    pairs: tuple[tuple[int, int, float], ...]
    incident_pairs: dict[int, tuple[tuple[int, float], ...]]
    neighbor_eids: dict[int, set[int]]
    max_eid: int

    @classmethod
    def from_devices(cls, devices: list[Device], sim_time: float) -> "EventGraph":
        events = {event.eid: event for event in build_events(devices, sim_time)}
        return cls.from_event_dict(events)

    @classmethod
    def from_event_dict(cls, events: dict[int, Event]) -> "EventGraph":
        device_to_eids: dict[int, set[int]] = {}
        channel_to_eids: dict[int, list[int]] = {}
        for eid, event in events.items():
            device_to_eids.setdefault(event.did, set()).add(eid)
            channel_to_eids.setdefault(event.channel, []).append(eid)
        for eids in channel_to_eids.values():
            eids.sort(key=lambda eid: events[eid].start)

        pairs: list[tuple[int, int, float]] = []
        incident_tmp: dict[int, list[tuple[int, float]]] = {eid: [] for eid in events}
        neighbor_eids: dict[int, set[int]] = {eid: set() for eid in events}
        for channel_eids in channel_to_eids.values():
            n = len(channel_eids)
            for i in range(n):
                a = events[channel_eids[i]]
                j = i + 1
                while j < n and events[channel_eids[j]].start < a.end:
                    b = events[channel_eids[j]]
                    overlap = overlap_seconds(a, b)
                    if overlap > 0.0:
                        pairs.append((a.eid, b.eid, overlap))
                        incident_tmp[a.eid].append((b.eid, overlap))
                        incident_tmp[b.eid].append((a.eid, overlap))
                        neighbor_eids[a.eid].add(b.eid)
                        neighbor_eids[b.eid].add(a.eid)
                    j += 1
        return cls(
            events=events,
            device_to_eids=device_to_eids,
            channel_to_eids=channel_to_eids,
            pairs=tuple(pairs),
            incident_pairs={eid: tuple(items) for eid, items in incident_tmp.items()},
            neighbor_eids=neighbor_eids,
            max_eid=max(events, default=-1),
        )

    def replace_device(self, device: Device, sim_time: float) -> "EventGraph":
        old_eids = set(self.device_to_eids.get(device.did, set()))
        new_events = build_device_events(device, sim_time, self.max_eid + 1)
        new_eids = {event.eid for event in new_events}

        events = {eid: event for eid, event in self.events.items() if eid not in old_eids}
        for event in new_events:
            events[event.eid] = event

        channel_to_eids: dict[int, list[int]] = {}
        device_to_eids: dict[int, set[int]] = {}
        for eid, event in events.items():
            channel_to_eids.setdefault(event.channel, []).append(eid)
            device_to_eids.setdefault(event.did, set()).add(eid)
        for eids in channel_to_eids.values():
            eids.sort(key=lambda eid: events[eid].start)

        pairs: list[tuple[int, int, float]] = []
        incident_tmp: dict[int, list[tuple[int, float]]] = {eid: [] for eid in events}
        neighbor_eids: dict[int, set[int]] = {eid: set() for eid in events}
        pair_keys: set[tuple[int, int]] = set()

        def add_pair(aid: int, bid: int, overlap: float) -> None:
            if aid == bid or overlap <= 0.0:
                return
            lo, hi = (aid, bid) if aid < bid else (bid, aid)
            key = (lo, hi)
            if key in pair_keys:
                return
            pair_keys.add(key)
            pairs.append((lo, hi, overlap))
            incident_tmp[lo].append((hi, overlap))
            incident_tmp[hi].append((lo, overlap))
            neighbor_eids[lo].add(hi)
            neighbor_eids[hi].add(lo)

        for aid, bid, overlap in self.pairs:
            if aid in old_eids or bid in old_eids:
                continue
            if aid in events and bid in events:
                add_pair(aid, bid, overlap)

        for aid in new_eids:
            a = events[aid]
            for bid in channel_to_eids.get(a.channel, []):
                if bid == aid:
                    continue
                overlap = overlap_seconds(a, events[bid])
                if overlap > 0.0:
                    add_pair(aid, bid, overlap)

        return EventGraph(
            events=events,
            device_to_eids=device_to_eids,
            channel_to_eids=channel_to_eids,
            pairs=tuple(pairs),
            incident_pairs={eid: tuple(items) for eid, items in incident_tmp.items()},
            neighbor_eids=neighbor_eids,
            max_eid=max(self.max_eid, max(new_eids, default=self.max_eid)),
        )

    def patch_device(self, device: Device, sim_time: float) -> "EventGraphPatch":
        return EventGraphPatch.from_replacement(self, device, sim_time)

    def local_eids_for_devices(self, focus_dids: set[int], neighbor_hop: int) -> set[int]:
        local_eids: set[int] = set()
        for did in focus_dids:
            local_eids.update(self.device_to_eids.get(did, set()))
        frontier = set(local_eids)
        for _ in range(max(0, neighbor_hop)):
            next_frontier: set[int] = set()
            for eid in frontier:
                for neighbor in self.neighbor_eids.get(eid, set()):
                    if neighbor not in local_eids:
                        next_frontier.add(neighbor)
            if not next_frontier:
                break
            local_eids.update(next_frontier)
            frontier = next_frontier
        return local_eids

    def device_ids_from_eids(self, eids: set[int]) -> set[int]:
        return {self.events[eid].did for eid in eids if eid in self.events}

    def affected_dids(self, after: "EventGraph", did: int, neighbor_hop: int) -> set[int]:
        before_eids = self.local_eids_for_devices({did}, neighbor_hop)
        after_eids = after.local_eids_for_devices({did}, neighbor_hop)
        out = {did}
        out.update(self.device_ids_from_eids(before_eids))
        out.update(after.device_ids_from_eids(after_eids))
        return out

    def local_utility(
        self,
        focus_dids: set[int],
        topology: Topology,
        method: MethodSpec,
        theta: Theta,
        neighbor_hop: int = 0,
    ) -> float:
        local_eids = self.local_eids_for_devices(focus_dids, neighbor_hop)
        if not local_eids:
            return -1e9

        g_count = len(topology.gateways)
        pressures: dict[int, list[float]] = {eid: [0.0 for _ in range(g_count)] for eid in local_eids}
        visited_pairs: set[tuple[int, int]] = set()
        for source_eid in local_eids:
            for neighbor_eid, overlap in self.incident_pairs.get(source_eid, ()):
                aid, bid = (source_eid, neighbor_eid) if source_eid < neighbor_eid else (neighbor_eid, source_eid)
                key = (aid, bid)
                if key in visited_pairs:
                    continue
                visited_pairs.add(key)
                a_local = aid in local_eids
                b_local = bid in local_eids
                if not a_local and not b_local:
                    continue
                a = self.events[aid]
                b = self.events[bid]
                for gw in topology.gateways:
                    if a_local:
                        pressures[aid][gw.gid] += edge_weight(a, b, gw.gid, overlap, topology, theta, method.layer_mode)
                    if b_local:
                        pressures[bid][gw.gid] += edge_weight(b, a, gw.gid, overlap, topology, theta, method.layer_mode)

        logs: list[float] = []
        for eid in sorted(local_eids, key=lambda item: self.events[item].start):
            e = self.events[eid]
            q_by_g: list[float] = []
            b_by_g: list[float] = []
            for gw in topology.gateways:
                b = base_link_prob(e, topology, gw.gid, theta, method.base_link)
                p = pressures[eid][gw.gid]
                q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-p))
                q_by_g.append(q)
                b_by_g.append(min(0.999, gw.rho * theta.rho_scale * b))
            if method.diversity_mode == "noisy_or":
                miss = 1.0
                for q in q_by_g:
                    miss *= 1.0 - q
                reliability = 1.0 - miss
            elif method.diversity_mode == "single":
                reliability = max(q_by_g)
            elif method.diversity_mode == "naive_sum":
                base_miss = 1.0
                for b in b_by_g:
                    base_miss *= 1.0 - b
                reliability = (1.0 - base_miss) * math.exp(-sum(pressures[eid]))
            else:
                raise ValueError(f"unknown diversity_mode: {method.diversity_mode}")
            logs.append(math.log(EPS_R + max(0.0, min(0.999, reliability))))
        return sum(logs) / len(logs) if logs else -1e9


def robust_incremental_delta(
    before_graph: EventGraph,
    after_graph: "EventGraph | EventGraphPatch",
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta_set: tuple[Theta, ...],
) -> float:
    affected_dids = before_graph.affected_dids(after_graph, did, args.local_neighbor_hop)
    deltas: list[float] = []
    for theta in theta_set:
        before_u = before_graph.local_utility(affected_dids, topology, method, theta, neighbor_hop=0)
        after_u = after_graph.local_utility(affected_dids, topology, method, theta, neighbor_hop=0)
        deltas.append(after_u - before_u)
    return min(deltas) if deltas else 0.0


@dataclass(frozen=True)
class EventGraphPatch:
    """Single-device replacement view used for candidate marginal evaluation."""

    base: EventGraph
    device: Device
    sim_time: float
    old_eids: set[int]
    new_events: dict[int, Event]
    new_eids: set[int]
    added_pairs: tuple[tuple[int, int, float], ...]
    added_incident_pairs: dict[int, tuple[tuple[int, float], ...]]
    added_neighbor_eids: dict[int, set[int]]

    @classmethod
    def from_replacement(cls, base: EventGraph, device: Device, sim_time: float) -> "EventGraphPatch":
        old_eids = set(base.device_to_eids.get(device.did, set()))
        new_events_list = build_device_events(device, sim_time, base.max_eid + 1)
        new_events = {event.eid: event for event in new_events_list}
        new_eids = set(new_events)
        added_pairs: list[tuple[int, int, float]] = []
        added_incident_tmp: dict[int, list[tuple[int, float]]] = {eid: [] for eid in new_eids}
        added_neighbor_eids: dict[int, set[int]] = {eid: set() for eid in new_eids}
        pair_keys: set[tuple[int, int]] = set()

        def event_for(eid: int) -> Event:
            return new_events[eid] if eid in new_events else base.events[eid]

        def add_pair(aid: int, bid: int, overlap: float) -> None:
            if aid == bid or overlap <= 0.0:
                return
            lo, hi = (aid, bid) if aid < bid else (bid, aid)
            key = (lo, hi)
            if key in pair_keys:
                return
            pair_keys.add(key)
            added_pairs.append((lo, hi, overlap))
            added_incident_tmp.setdefault(lo, []).append((hi, overlap))
            added_incident_tmp.setdefault(hi, []).append((lo, overlap))
            added_neighbor_eids.setdefault(lo, set()).add(hi)
            added_neighbor_eids.setdefault(hi, set()).add(lo)

        for aid in new_eids:
            a = new_events[aid]
            for bid in base.channel_to_eids.get(a.channel, []):
                if bid in old_eids:
                    continue
                overlap = overlap_seconds(a, base.events[bid])
                if overlap > 0.0:
                    add_pair(aid, bid, overlap)
            for bid in new_eids:
                if bid == aid:
                    continue
                overlap = overlap_seconds(a, event_for(bid))
                if overlap > 0.0:
                    add_pair(aid, bid, overlap)

        return cls(
            base=base,
            device=device,
            sim_time=sim_time,
            old_eids=old_eids,
            new_events=new_events,
            new_eids=new_eids,
            added_pairs=tuple(added_pairs),
            added_incident_pairs={eid: tuple(items) for eid, items in added_incident_tmp.items()},
            added_neighbor_eids=added_neighbor_eids,
        )

    def materialize(self) -> EventGraph:
        return self.base.replace_device(self.device, self.sim_time)

    def has_event(self, eid: int) -> bool:
        return eid in self.new_events or (eid in self.base.events and eid not in self.old_eids)

    def event(self, eid: int) -> Event:
        if eid in self.new_events:
            return self.new_events[eid]
        return self.base.events[eid]

    def neighbors(self, eid: int) -> set[int]:
        if eid in self.old_eids or not self.has_event(eid):
            return set()
        out: set[int] = set()
        if eid in self.base.events:
            out.update(n for n in self.base.neighbor_eids.get(eid, set()) if n not in self.old_eids)
        out.update(self.added_neighbor_eids.get(eid, set()))
        return {neighbor for neighbor in out if self.has_event(neighbor)}

    def incident_pairs(self, eid: int) -> tuple[tuple[int, float], ...]:
        if eid in self.old_eids or not self.has_event(eid):
            return ()
        out: list[tuple[int, float]] = []
        if eid in self.base.events:
            out.extend((n, overlap) for n, overlap in self.base.incident_pairs.get(eid, ()) if n not in self.old_eids)
        out.extend(self.added_incident_pairs.get(eid, ()))
        return tuple((n, overlap) for n, overlap in out if self.has_event(n))

    def local_eids_for_devices(self, focus_dids: set[int], neighbor_hop: int) -> set[int]:
        local_eids: set[int] = set()
        for did in focus_dids:
            if did == self.device.did:
                local_eids.update(self.new_eids)
            else:
                local_eids.update(eid for eid in self.base.device_to_eids.get(did, set()) if eid not in self.old_eids)
        frontier = set(local_eids)
        for _ in range(max(0, neighbor_hop)):
            next_frontier: set[int] = set()
            for eid in frontier:
                for neighbor in self.neighbors(eid):
                    if neighbor not in local_eids:
                        next_frontier.add(neighbor)
            if not next_frontier:
                break
            local_eids.update(next_frontier)
            frontier = next_frontier
        return local_eids

    def device_ids_from_eids(self, eids: set[int]) -> set[int]:
        return {self.event(eid).did for eid in eids if self.has_event(eid)}

    def local_utility(
        self,
        focus_dids: set[int],
        topology: Topology,
        method: MethodSpec,
        theta: Theta,
        neighbor_hop: int = 0,
    ) -> float:
        local_eids = self.local_eids_for_devices(focus_dids, neighbor_hop)
        if not local_eids:
            return -1e9

        g_count = len(topology.gateways)
        pressures: dict[int, list[float]] = {eid: [0.0 for _ in range(g_count)] for eid in local_eids}
        visited_pairs: set[tuple[int, int]] = set()
        for source_eid in local_eids:
            for neighbor_eid, overlap in self.incident_pairs(source_eid):
                aid, bid = (source_eid, neighbor_eid) if source_eid < neighbor_eid else (neighbor_eid, source_eid)
                key = (aid, bid)
                if key in visited_pairs:
                    continue
                visited_pairs.add(key)
                a_local = aid in local_eids
                b_local = bid in local_eids
                if not a_local and not b_local:
                    continue
                a = self.event(aid)
                b = self.event(bid)
                for gw in topology.gateways:
                    if a_local:
                        pressures[aid][gw.gid] += edge_weight(a, b, gw.gid, overlap, topology, theta, method.layer_mode)
                    if b_local:
                        pressures[bid][gw.gid] += edge_weight(b, a, gw.gid, overlap, topology, theta, method.layer_mode)

        logs: list[float] = []
        for eid in sorted(local_eids, key=lambda item: self.event(item).start):
            e = self.event(eid)
            q_by_g: list[float] = []
            b_by_g: list[float] = []
            for gw in topology.gateways:
                b = base_link_prob(e, topology, gw.gid, theta, method.base_link)
                p = pressures[eid][gw.gid]
                q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-p))
                q_by_g.append(q)
                b_by_g.append(min(0.999, gw.rho * theta.rho_scale * b))
            if method.diversity_mode == "noisy_or":
                miss = 1.0
                for q in q_by_g:
                    miss *= 1.0 - q
                reliability = 1.0 - miss
            elif method.diversity_mode == "single":
                reliability = max(q_by_g)
            elif method.diversity_mode == "naive_sum":
                base_miss = 1.0
                for b in b_by_g:
                    base_miss *= 1.0 - b
                reliability = (1.0 - base_miss) * math.exp(-sum(pressures[eid]))
            else:
                raise ValueError(f"unknown diversity_mode: {method.diversity_mode}")
            logs.append(math.log(EPS_R + max(0.0, min(0.999, reliability))))
        return sum(logs) / len(logs) if logs else -1e9


def local_event_ids(events: list[Event], focus_dids: set[int], neighbor_hop: int = 1) -> set[int]:
    focus_ids = {e.eid for e in events if e.did in focus_dids}
    local_ids = set(focus_ids)
    if not focus_ids:
        return local_ids

    frontier = set(focus_ids)
    hops = max(1, neighbor_hop)
    by_channel: dict[int, list[Event]] = {}
    for e in events:
        by_channel.setdefault(e.channel, []).append(e)

    for _ in range(hops):
        next_frontier: set[int] = set()
        frontier_ids = set(frontier)
        for channel_events in by_channel.values():
            ordered = sorted(channel_events, key=lambda e: e.start)
            n = len(ordered)
            for i in range(n):
                a = ordered[i]
                j = i + 1
                while j < n and ordered[j].start < a.end:
                    b = ordered[j]
                    if min(a.end, b.end) > max(a.start, b.start):
                        if a.eid in frontier_ids or b.eid in frontier_ids:
                            if a.eid not in local_ids:
                                next_frontier.add(a.eid)
                            if b.eid not in local_ids:
                                next_frontier.add(b.eid)
                            local_ids.add(a.eid)
                            local_ids.add(b.eid)
                    j += 1
        frontier = next_frontier
        if not frontier:
            break
    return local_ids


def local_event_reliabilities(
    events: list[Event],
    local_ids: set[int],
    topology: Topology,
    theta: Theta,
    layer_mode: str,
    diversity_mode: str,
    base_link: bool,
) -> list[float]:
    g_count = len(topology.gateways)
    pressures: dict[int, list[float]] = {eid: [0.0 for _ in range(g_count)] for eid in local_ids}
    by_channel: dict[int, list[Event]] = {}
    for e in events:
        by_channel.setdefault(e.channel, []).append(e)

    for channel_events in by_channel.values():
        ordered = sorted(channel_events, key=lambda e: e.start)
        n = len(ordered)
        for i in range(n):
            a = ordered[i]
            j = i + 1
            while j < n and ordered[j].start < a.end:
                b = ordered[j]
                overlap = min(a.end, b.end) - max(a.start, b.start)
                if overlap > 0.0 and (a.eid in local_ids or b.eid in local_ids):
                    for gw_id in range(g_count):
                        if a.eid in local_ids:
                            pressures[a.eid][gw_id] += edge_weight(a, b, gw_id, overlap, topology, theta, layer_mode)
                        if b.eid in local_ids:
                            pressures[b.eid][gw_id] += edge_weight(b, a, gw_id, overlap, topology, theta, layer_mode)
                j += 1

    reliabilities: list[float] = []
    for e in events:
        if e.eid not in local_ids:
            continue
        q_by_g: list[float] = []
        b_by_g: list[float] = []
        for gw in topology.gateways:
            b = base_link_prob(e, topology, gw.gid, theta, base_link)
            p = pressures[e.eid][gw.gid]
            q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-p))
            q_by_g.append(q)
            b_by_g.append(min(0.999, gw.rho * theta.rho_scale * b))
        if diversity_mode == "noisy_or":
            miss = 1.0
            for q in q_by_g:
                miss *= 1.0 - q
            r = 1.0 - miss
        elif diversity_mode == "single":
            r = max(q_by_g)
        elif diversity_mode == "naive_sum":
            base_miss = 1.0
            for b in b_by_g:
                base_miss *= 1.0 - b
            r = (1.0 - base_miss) * math.exp(-sum(pressures[e.eid]))
        else:
            raise ValueError(f"unknown diversity_mode: {diversity_mode}")
        reliabilities.append(max(0.0, min(0.999, r)))
    return reliabilities


def local_utility_for_theta(
    devices: list[Device],
    focus_dids: set[int],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> float:
    events = build_events(devices, args.sim_time)
    local_ids = local_event_ids(events, focus_dids, args.local_neighbor_hop)
    if not local_ids:
        return utility_for_theta(devices, topology, args, method, theta)
    reliabilities = local_event_reliabilities(
        events,
        local_ids,
        topology,
        theta,
        method.layer_mode,
        method.diversity_mode,
        method.base_link,
    )
    if not reliabilities:
        return utility_for_theta(devices, topology, args, method, theta)
    return sum(math.log(EPS_R + r) for r in reliabilities) / len(reliabilities)


def robust_local_delta(
    before: list[Device],
    after: list[Device],
    focus_dids: set[int],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta_set: tuple[Theta, ...],
) -> float:
    deltas: list[float] = []
    for theta in theta_set:
        before_u = local_utility_for_theta(before, focus_dids, topology, args, method, theta)
        after_u = local_utility_for_theta(after, focus_dids, topology, args, method, theta)
        deltas.append(after_u - before_u)
    return min(deltas) if deltas else 0.0


def event_utility_sensitivities(
    events: list[Event],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> tuple[list[list[float]], list[list[float]], dict[str, float]]:
    reliabilities, pressures, stats = event_reliabilities(
        events,
        topology,
        theta,
        method.layer_mode,
        method.diversity_mode,
        method.base_link,
    )
    sensitivities = [[0.0 for _ in topology.gateways] for _ in events]
    if method.diversity_mode != "noisy_or":
        for e in events:
            for gw in topology.gateways:
                sensitivities[e.eid][gw.gid] = 1.0 / (EPS_R + reliabilities[e.eid])
        return sensitivities, pressures, stats

    for e in events:
        q_by_g: list[float] = []
        for gw in topology.gateways:
            b = base_link_prob(e, topology, gw.gid, theta, method.base_link)
            q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-pressures[e.eid][gw.gid]))
            q_by_g.append(q)
        phi_prime = 1.0 / (EPS_R + reliabilities[e.eid])
        for gw in topology.gateways:
            miss_except = 1.0
            for other_gw in topology.gateways:
                if other_gw.gid != gw.gid:
                    miss_except *= 1.0 - q_by_g[other_gw.gid]
            sensitivities[e.eid][gw.gid] = phi_prime * q_by_g[gw.gid] * miss_except
    return sensitivities, pressures, stats


def event_utility_sensitivities_from_graph(
    graph: EventGraph,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> tuple[dict[int, list[float]], dict[int, list[float]], dict[str, float]]:
    g_count = len(topology.gateways)
    pressures: dict[int, list[float]] = {eid: [0.0 for _ in range(g_count)] for eid in graph.events}
    weighted_sum = 0.0
    for aid, bid, overlap in graph.pairs:
        a = graph.events[aid]
        b = graph.events[bid]
        for gw_id in range(g_count):
            wab = edge_weight(a, b, gw_id, overlap, topology, theta, method.layer_mode)
            wba = edge_weight(b, a, gw_id, overlap, topology, theta, method.layer_mode)
            pressures[aid][gw_id] += wab
            pressures[bid][gw_id] += wba
            weighted_sum += wab + wba

    reliabilities: dict[int, float] = {}
    for eid, e in graph.events.items():
        q_by_g: list[float] = []
        b_by_g: list[float] = []
        for gw in topology.gateways:
            b = base_link_prob(e, topology, gw.gid, theta, method.base_link)
            p = pressures[eid][gw.gid]
            q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-p))
            q_by_g.append(q)
            b_by_g.append(min(0.999, gw.rho * theta.rho_scale * b))
        if method.diversity_mode == "noisy_or":
            miss = 1.0
            for q in q_by_g:
                miss *= 1.0 - q
            r = 1.0 - miss
        elif method.diversity_mode == "single":
            r = max(q_by_g)
        elif method.diversity_mode == "naive_sum":
            base_miss = 1.0
            for b in b_by_g:
                base_miss *= 1.0 - b
            r = (1.0 - base_miss) * math.exp(-sum(pressures[eid]))
        else:
            raise ValueError(f"unknown diversity_mode: {method.diversity_mode}")
        reliabilities[eid] = max(0.0, min(0.999, r))

    sensitivities: dict[int, list[float]] = {eid: [0.0 for _ in topology.gateways] for eid in graph.events}
    if method.diversity_mode != "noisy_or":
        for eid in graph.events:
            for gw in topology.gateways:
                sensitivities[eid][gw.gid] = 1.0 / (EPS_R + reliabilities[eid])
        return sensitivities, pressures, {"overlap_pairs": float(len(graph.pairs)), "weighted_pressure_sum": weighted_sum}

    for eid, e in graph.events.items():
        q_by_g = []
        for gw in topology.gateways:
            b = base_link_prob(e, topology, gw.gid, theta, method.base_link)
            q = min(0.999, gw.rho * theta.rho_scale * b * math.exp(-pressures[eid][gw.gid]))
            q_by_g.append(q)
        phi_prime = 1.0 / (EPS_R + reliabilities[eid])
        for gw in topology.gateways:
            miss_except = 1.0
            for other_gw in topology.gateways:
                if other_gw.gid != gw.gid:
                    miss_except *= 1.0 - q_by_g[other_gw.gid]
            sensitivities[eid][gw.gid] = phi_prime * q_by_g[gw.gid] * miss_except
    return sensitivities, pressures, {"overlap_pairs": float(len(graph.pairs)), "weighted_pressure_sum": weighted_sum}


def iter_overlaps_by_channel(events: list[Event]) -> Iterable[tuple[Event, Event, float]]:
    by_channel: dict[int, list[Event]] = {}
    for e in events:
        by_channel.setdefault(e.channel, []).append(e)
    for channel_events in by_channel.values():
        ordered = sorted(channel_events, key=lambda e: e.start)
        n = len(ordered)
        for i in range(n):
            a = ordered[i]
            j = i + 1
            while j < n and ordered[j].start < a.end:
                b = ordered[j]
                overlap = min(a.end, b.end) - max(a.start, b.start)
                if overlap > 0.0:
                    yield a, b, overlap
                j += 1


def device_criticality_scores(
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> dict[int, float]:
    events = build_events(devices, args.sim_time)
    sensitivities, pressures, _ = event_utility_sensitivities(events, topology, args, method, theta)
    scores: dict[int, float] = {d.did: 0.0 for d in devices}
    if method.scoring == "pressure":
        counts: dict[int, int] = {d.did: 0 for d in devices}
        for e in events:
            scores[e.did] += max(pressures[e.eid]) if pressures else 0.0
            counts[e.did] += 1
        for did in scores:
            scores[did] /= max(1, counts[did])
        return scores

    for a, b, overlap in iter_overlaps_by_channel(events):
        for gw in topology.gateways:
            wab = edge_weight(a, b, gw.gid, overlap, topology, theta, method.layer_mode)
            wba = edge_weight(b, a, gw.gid, overlap, topology, theta, method.layer_mode)
            harm_to_a = sensitivities[a.eid][gw.gid] * wab
            harm_to_b = sensitivities[b.eid][gw.gid] * wba
            scores[b.did] += harm_to_a
            scores[a.did] += harm_to_b
            scores[a.did] += 0.20 * harm_to_a
            scores[b.did] += 0.20 * harm_to_b
    return scores


def device_criticality_scores_from_graph(
    graph: EventGraph,
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> dict[int, float]:
    sensitivities, pressures, _ = event_utility_sensitivities_from_graph(graph, topology, args, method, theta)
    scores: dict[int, float] = {d.did: 0.0 for d in devices}
    if method.scoring == "pressure":
        counts: dict[int, int] = {d.did: 0 for d in devices}
        for eid, e in graph.events.items():
            scores[e.did] += max(pressures[eid]) if pressures else 0.0
            counts[e.did] += 1
        for did in scores:
            scores[did] /= max(1, counts[did])
        return scores

    for aid, bid, overlap in graph.pairs:
        a = graph.events[aid]
        b = graph.events[bid]
        for gw in topology.gateways:
            wab = edge_weight(a, b, gw.gid, overlap, topology, theta, method.layer_mode)
            wba = edge_weight(b, a, gw.gid, overlap, topology, theta, method.layer_mode)
            harm_to_a = sensitivities[aid][gw.gid] * wab
            harm_to_b = sensitivities[bid][gw.gid] * wba
            scores[b.did] += harm_to_a
            scores[a.did] += harm_to_b
            scores[a.did] += 0.20 * harm_to_a
            scores[b.did] += 0.20 * harm_to_b
    return scores


def conflict_window_phase_candidates(
    devices: list[Device],
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> list[float]:
    d = devices[did]
    events = build_events(devices, args.sim_time)
    sensitivities, _, _ = event_utility_sensitivities(events, topology, args, method, theta)
    candidates: list[tuple[float, float]] = []
    guard = args.phase_guard_s
    for a, b, overlap in iter_overlaps_by_channel(events):
        if a.did != did and b.did != did:
            continue
        own = a if a.did == did else b
        other = b if a.did == did else a
        criticality = 0.0
        for gw in topology.gateways:
            criticality += sensitivities[own.eid][gw.gid] * edge_weight(own, other, gw.gid, overlap, topology, theta, method.layer_mode)
        for desired_start in (other.end + guard, other.start - own.airtime - guard):
            shift = (d.phase_shift + desired_start - own.start) % d.period
            delay = min(shift % d.period, (-shift) % d.period)
            if delay <= 0.35 * d.period and abs(shift - d.phase_shift) > 1e-9:
                candidates.append((criticality, shift))

    for frac in (0.125, 0.25, 0.375, 0.50, 0.625, 0.75, 0.875):
        shift = (d.phase_shift + d.period * frac) % d.period
        delay = min(shift % d.period, (-shift) % d.period)
        if delay <= 0.35 * d.period:
            candidates.append((0.0, shift))

    unique: dict[int, tuple[float, float]] = {}
    for score, shift in candidates:
        key = int(round(shift * 1000.0))
        if key not in unique or score > unique[key][0]:
            unique[key] = (score, shift)
    ranked = sorted(unique.values(), key=lambda item: item[0], reverse=True)
    return [shift for _, shift in ranked[: args.max_phase_candidates]]


def conflict_window_phase_candidates_cached(
    devices: list[Device],
    graph: EventGraph,
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> list[float]:
    d = devices[did]
    candidates: list[tuple[float, float]] = []
    guard = args.phase_guard_s
    own_eids = graph.device_to_eids.get(did, set())
    for own_eid in own_eids:
        own = graph.events[own_eid]
        for other_eid in graph.neighbor_eids.get(own_eid, set()):
            other = graph.events[other_eid]
            overlap = overlap_seconds(own, other)
            if overlap <= 0.0:
                continue
            criticality = 0.0
            for gw in topology.gateways:
                criticality += edge_weight(own, other, gw.gid, overlap, topology, theta, method.layer_mode)
            for desired_start in (other.end + guard, other.start - own.airtime - guard):
                shift = (d.phase_shift + desired_start - own.start) % d.period
                delay = min(shift % d.period, (-shift) % d.period)
                if delay <= 0.35 * d.period and abs(shift - d.phase_shift) > 1e-9:
                    candidates.append((criticality, shift))

    for frac in (0.125, 0.25, 0.375, 0.50, 0.625, 0.75, 0.875):
        shift = (d.phase_shift + d.period * frac) % d.period
        delay = min(shift % d.period, (-shift) % d.period)
        if delay <= 0.35 * d.period:
            candidates.append((0.0, shift))

    unique: dict[int, tuple[float, float]] = {}
    for score, shift in candidates:
        key = int(round(shift * 1000.0))
        if key not in unique or score > unique[key][0]:
            unique[key] = (score, shift)
    ranked = sorted(unique.values(), key=lambda item: item[0], reverse=True)
    return [shift for _, shift in ranked[: args.max_phase_candidates]]


def robust_link_margin(devices: list[Device], d: Device, topology: Topology, theta: Theta, sf: int, tx_power: float) -> float:
    margins = []
    for gw in topology.gateways:
        snr = topology.snr[d.did][gw.gid] + (tx_power - 14.0)
        margins.append(snr - (REQ_SNR[sf] + theta.link_margin_db))
    return max(margins) if margins else -999.0


def candidate_actions(
    devices: list[Device],
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> Iterable[tuple[str, float]]:
    d = devices[did]
    if method.action_space in {"channel", "cp", "full"}:
        for channel in range(args.num_channels):
            if channel != d.channel:
                yield ("channel", float(channel))
    if method.action_space in {"phase", "cp", "full"}:
        for shift in conflict_window_phase_candidates(devices, did, topology, args, method, theta):
            yield ("phase", shift)
    if method.action_space in {"sf_power", "full"}:
        if d.sf > 7 and robust_link_margin(devices, d, topology, theta, d.sf - 1, d.tx_power_dbm) >= 1.0:
            yield ("sf", float(d.sf - 1))
        if d.sf < 12:
            yield ("sf", float(d.sf + 1))
        if d.tx_power_dbm > 2.0 and robust_link_margin(devices, d, topology, theta, d.sf, d.tx_power_dbm - 2.0) >= 1.0:
            yield ("power", d.tx_power_dbm - 2.0)
        if d.tx_power_dbm < 14.0:
            yield ("power", d.tx_power_dbm + 2.0)


def candidate_actions_cached(
    devices: list[Device],
    graph: EventGraph,
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> Iterable[tuple[str, float]]:
    d = devices[did]
    if method.action_space in {"channel", "cp", "full"}:
        for channel in range(args.num_channels):
            if channel != d.channel:
                yield ("channel", float(channel))
    if method.action_space in {"phase", "cp", "full"}:
        for shift in conflict_window_phase_candidates_cached(devices, graph, did, topology, args, method, theta):
            yield ("phase", shift)
    if method.action_space in {"sf_power", "full"}:
        if d.sf > 7 and robust_link_margin(devices, d, topology, theta, d.sf - 1, d.tx_power_dbm) >= 1.0:
            yield ("sf", float(d.sf - 1))
        if d.sf < 12:
            yield ("sf", float(d.sf + 1))
        if d.tx_power_dbm > 2.0 and robust_link_margin(devices, d, topology, theta, d.sf, d.tx_power_dbm - 2.0) >= 1.0:
            yield ("power", d.tx_power_dbm - 2.0)
        if d.tx_power_dbm < 14.0:
            yield ("power", d.tx_power_dbm + 2.0)


def apply_action(devices: list[Device], did: int, action_type: str, value: float) -> list[Device]:
    out = list(devices)
    d = out[did]
    if action_type == "channel":
        out[did] = replace(d, channel=int(value))
    elif action_type == "phase":
        out[did] = replace(d, phase_shift=value % d.period)
    elif action_type == "sf":
        out[did] = replace(d, sf=max(7, min(12, int(value))))
    elif action_type == "power":
        out[did] = replace(d, tx_power_dbm=max(2.0, min(14.0, value)))
    else:
        raise ValueError(action_type)
    return out


def action_cost(args: argparse.Namespace, devices: list[Device], did: int, action_type: str, value: float) -> float:
    d = devices[did]
    if action_type == "channel":
        return args.channel_cost
    if action_type == "phase":
        delay = min(value % d.period, (-value) % d.period)
        return args.phase_cost * (1.0 + delay / max(d.period, 1e-9))
    if action_type == "sf":
        new_sf = int(value)
        return args.sf_cost * (1.0 + max(0, new_sf - d.sf))
    if action_type == "power":
        if value > d.tx_power_dbm:
            return args.power_increase_cost * ((value - d.tx_power_dbm) / 2.0)
        return args.power_cost * ((d.tx_power_dbm - value) / 2.0)
    return 0.0


def channel_airtime_loads(devices: list[Device], num_channels: int) -> list[float]:
    loads = [0.0 for _ in range(num_channels)]
    for d in devices:
        loads[d.channel] += lora_airtime_s(d.sf, d.payload_bytes) / max(d.period, 1e-9)
    return loads


def action_heuristic_score(
    args: argparse.Namespace,
    devices: list[Device],
    did: int,
    action_type: str,
    value: float,
) -> float:
    d = devices[did]
    if action_type == "sf":
        old_airtime = lora_airtime_s(d.sf, d.payload_bytes)
        new_airtime = lora_airtime_s(int(value), d.payload_bytes)
        return 100.0 * (old_airtime - new_airtime) / max(old_airtime, 1e-9)
    if action_type == "phase":
        delay = min(value % d.period, (-value) % d.period)
        return 20.0 * (1.0 - delay / max(0.35 * d.period, 1e-9))
    if action_type == "channel":
        loads = channel_airtime_loads(devices, args.num_channels)
        return 50.0 * (loads[d.channel] - loads[int(value)])
    if action_type == "power":
        if value < d.tx_power_dbm:
            return 2.0 * (d.tx_power_dbm - value)
        return -2.0 * (value - d.tx_power_dbm)
    return 0.0


def shortlisted_candidate_actions(
    devices: list[Device],
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> list[tuple[str, float]]:
    raw = list(candidate_actions(devices, did, topology, args, method, theta))
    grouped: dict[str, list[tuple[float, tuple[str, float]]]] = {}
    for action_type, value in raw:
        score = action_heuristic_score(args, devices, did, action_type, value)
        grouped.setdefault(action_type, []).append((score, (action_type, value)))
    for action_type in grouped:
        grouped[action_type].sort(key=lambda item: item[0], reverse=True)

    selected: list[tuple[str, float]] = []
    quotas = {
        "sf": 2,
        "phase": max(1, args.exact_candidates_per_device // 2),
        "channel": 1,
        "power": 1,
    }
    for action_type in ("sf", "phase", "channel", "power"):
        for _, action in grouped.get(action_type, [])[: quotas.get(action_type, 1)]:
            if action not in selected:
                selected.append(action)

    leftovers: list[tuple[float, tuple[str, float]]] = []
    for items in grouped.values():
        leftovers.extend(items)
    leftovers.sort(key=lambda item: item[0], reverse=True)
    for _, action in leftovers:
        if len(selected) >= args.exact_candidates_per_device:
            break
        if action not in selected:
            selected.append(action)
    return selected[: args.exact_candidates_per_device]


def shortlisted_candidate_actions_cached(
    devices: list[Device],
    graph: EventGraph,
    did: int,
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    theta: Theta,
) -> list[tuple[str, float]]:
    raw = list(candidate_actions_cached(devices, graph, did, topology, args, method, theta))
    grouped: dict[str, list[tuple[float, tuple[str, float]]]] = {}
    for action_type, value in raw:
        score = action_heuristic_score(args, devices, did, action_type, value)
        grouped.setdefault(action_type, []).append((score, (action_type, value)))
    for action_type in grouped:
        grouped[action_type].sort(key=lambda item: item[0], reverse=True)

    selected: list[tuple[str, float]] = []
    quotas = {
        "sf": 2,
        "phase": max(1, args.exact_candidates_per_device // 2),
        "channel": 1,
        "power": 1,
    }
    for action_type in ("sf", "phase", "channel", "power"):
        for _, action in grouped.get(action_type, [])[: quotas.get(action_type, 1)]:
            if action not in selected:
                selected.append(action)

    leftovers: list[tuple[float, tuple[str, float]]] = []
    for items in grouped.values():
        leftovers.extend(items)
    leftovers.sort(key=lambda item: item[0], reverse=True)
    for _, action in leftovers:
        if len(selected) >= args.exact_candidates_per_device:
            break
        if action not in selected:
            selected.append(action)
    return selected[: args.exact_candidates_per_device]


def summarize_device_changes(
    before: list[Device],
    after: list[Device],
    args: argparse.Namespace,
    runtime_s: float,
) -> dict[str, float]:
    channel_actions = sum(1 for a, b in zip(before, after) if a.channel != b.channel)
    phase_actions = sum(1 for a, b in zip(before, after) if abs(a.phase_shift - b.phase_shift) > 1e-9)
    sf_actions = sum(1 for a, b in zip(before, after) if a.sf != b.sf)
    power_actions = sum(1 for a, b in zip(before, after) if abs(a.tx_power_dbm - b.tx_power_dbm) > 1e-9)
    total_cost = (
        args.channel_cost * channel_actions
        + args.phase_cost * phase_actions
        + args.sf_cost * sf_actions
        + args.power_cost * power_actions
    )
    return {
        "actions": float(channel_actions + phase_actions + sf_actions + power_actions),
        "channel_actions": float(channel_actions),
        "phase_actions": float(phase_actions),
        "sf_actions": float(sf_actions),
        "power_actions": float(power_actions),
        "solver_runtime_s": runtime_s,
        "accepted_gain": 0.0,
        "action_cost": total_cost,
    }


def apply_slotted_phase(devices: list[Device], args: argparse.Namespace) -> list[Device]:
    slot = max(lora_airtime_s(12, args.payload_bytes), 1.0)
    out = list(devices)
    by_channel: dict[int, list[Device]] = {}
    for d in devices:
        by_channel.setdefault(d.channel, []).append(d)
    for channel, channel_devices in by_channel.items():
        ordered = sorted(channel_devices, key=lambda d: (d.sf, d.did))
        for rank, d in enumerate(ordered):
            desired_phase = (rank * slot) % d.period
            shift = (desired_phase - d.base_phase) % d.period
            out[d.did] = replace(d, phase_shift=shift)
    return out


def choose_fastest_safe_sf(d: Device, topology: Topology, theta: Theta, margin_db: float) -> int:
    for sf in range(7, 13):
        if robust_link_margin([], d, topology, theta, sf, d.tx_power_dbm) >= margin_db:
            return sf
    return 12


def choose_lowest_safe_power(d: Device, topology: Topology, theta: Theta, sf: int, margin_db: float) -> float:
    best = d.tx_power_dbm
    for power in (2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0):
        if robust_link_margin([], d, topology, theta, sf, power) >= margin_db:
            best = power
            break
    return best


def hamilton_counts(weights: dict[int, float], total: int) -> dict[int, int]:
    if total <= 0:
        return {key: 0 for key in weights}
    weight_sum = sum(max(0.0, value) for value in weights.values())
    if weight_sum <= 0.0:
        keys = sorted(weights)
        return {key: total // len(keys) + (1 if i < total % len(keys) else 0) for i, key in enumerate(keys)}
    raw = {key: total * max(0.0, value) / weight_sum for key, value in weights.items()}
    counts = {key: int(math.floor(value)) for key, value in raw.items()}
    remaining = total - sum(counts.values())
    for key, _frac in sorted(((key, raw[key] - counts[key]) for key in weights), key=lambda item: item[1], reverse=True)[:remaining]:
        counts[key] += 1
    return counts


def fadr_target_sf_counts(num_devices: int, payload_bytes: int) -> dict[int, int]:
    # FADR's fair SF distribution is approximated by equalizing aggregate airtime
    # across SF groups, which yields counts proportional to 1 / ToA(SF).
    weights = {sf: 1.0 / max(lora_airtime_s(sf, payload_bytes), 1e-9) for sf in range(7, 13)}
    return hamilton_counts(weights, num_devices)


def min_feasible_sf_for_device(d: Device, topology: Topology, theta: Theta, margin_db: float) -> int:
    for sf in range(7, 13):
        if robust_link_margin([], d, topology, theta, sf, 14.0) >= margin_db:
            return sf
    return 12


def best_gateway_id_for_device(d: Device, topology: Topology) -> int:
    return max(range(len(topology.gateways)), key=lambda gid: topology.rssi[d.did][gid])


def assign_load_balanced_channels(out: list[Device], num_channels: int) -> list[Device]:
    if num_channels <= 1:
        return out
    loads = [0.0 for _ in range(num_channels)]
    assigned = list(out)
    order = sorted(range(len(assigned)), key=lambda did: lora_airtime_s(assigned[did].sf, assigned[did].payload_bytes) / assigned[did].period, reverse=True)
    for did in order:
        d = assigned[did]
        channel = min(range(num_channels), key=lambda c: loads[c])
        assigned[did] = replace(d, channel=channel)
        loads[channel] += lora_airtime_s(d.sf, d.payload_bytes) / max(d.period, 1e-9)
    return assigned


def apply_fadr_reimpl(devices: list[Device], topology: Topology, args: argparse.Namespace, theta: Theta) -> list[Device]:
    """Paper-faithful FADR reimplementation.

    The implementation follows FADR's RSSI-ordered SF distribution and RSSI
    equalization idea. Channel balancing is added as a deployment wrapper so the
    baseline is not unfairly penalized in multi-channel simulations.
    """
    out = list(devices)
    target_counts = fadr_target_sf_counts(len(devices), args.payload_bytes)
    sf_slots: list[int] = []
    for sf in range(7, 13):
        sf_slots.extend([sf] * target_counts[sf])
    sf_slots.sort()

    sorted_dids = sorted(range(len(devices)), key=lambda did: max(topology.rssi[did]), reverse=True)
    remaining_slots = list(sf_slots)
    assigned_by_sf: dict[int, list[int]] = {sf: [] for sf in range(7, 13)}

    for did in sorted_dids:
        d = out[did]
        min_sf = min_feasible_sf_for_device(d, topology, theta, margin_db=2.5)
        slot_index = next((i for i, sf in enumerate(remaining_slots) if sf >= min_sf), None)
        if slot_index is None:
            sf = 12
        else:
            sf = remaining_slots.pop(slot_index)
        out[did] = replace(d, sf=sf)
        assigned_by_sf[sf].append(did)

    for sf, dids in assigned_by_sf.items():
        if not dids:
            continue
        best_rx_at_max = {
            did: max(topology.rssi[did][gid] for gid in range(len(topology.gateways)))
            for did in dids
        }
        weakest_rx = min(best_rx_at_max.values())
        target_upper_rx = weakest_rx + theta.same_capture_db - 0.5
        for did in dids:
            d = out[did]
            best_gid = best_gateway_id_for_device(d, topology)
            feasible_powers: list[tuple[float, float]] = []
            for power in (2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0):
                if robust_link_margin([], d, topology, theta, sf, power) >= 2.5:
                    rx = topology.rssi[did][best_gid] + (power - 14.0)
                    feasible_powers.append((abs(rx - target_upper_rx), power))
            power = min(feasible_powers)[1] if feasible_powers else d.tx_power_dbm
            out[did] = replace(d, tx_power_dbm=power)

    return assign_load_balanced_channels(out, args.num_channels)


def explora_c_candidate_gateways(d: Device, topology: Topology, sf: int, theta: Theta, margin_db: float) -> list[int]:
    out = []
    for gw in topology.gateways:
        snr = topology.snr[d.did][gw.gid]
        if snr >= REQ_SNR[sf] + theta.link_margin_db + margin_db:
            out.append(gw.gid)
    return out


def apply_explora_c_reimpl(devices: list[Device], topology: Topology, args: argparse.Namespace, theta: Theta) -> list[Device]:
    """EXPLoRa-C / capture-aware sequential waterfilling reimplementation.

    It performs ToA-based SF waterfilling over feasible gateway/SF choices and
    adds a capture-risk cost inside each gateway/SF bucket.
    """
    out = list(devices)
    gateway_sf_loads = {(gw.gid, sf): 0.0 for gw in topology.gateways for sf in range(7, 13)}
    gateway_loads = {gw.gid: 0.0 for gw in topology.gateways}
    sf_loads = {sf: 0.0 for sf in range(7, 13)}
    bucket_rssi: dict[tuple[int, int], list[float]] = {(gw.gid, sf): [] for gw in topology.gateways for sf in range(7, 13)}

    def feasible_options(d: Device) -> list[tuple[int, int]]:
        options: list[tuple[int, int]] = []
        for sf in range(7, 13):
            for gid in explora_c_candidate_gateways(d, topology, sf, theta, margin_db=2.5):
                options.append((gid, sf))
        if options:
            return options
        best_gid = best_gateway_id_for_device(d, topology)
        return [(best_gid, 12)]

    # Scarce gateway choices first, then weaker links first, matching EXPLoRa's
    # topology-aware sequential assignment spirit.
    order = sorted(
        range(len(devices)),
        key=lambda did: (len({gid for gid, _sf in feasible_options(devices[did])}), max(topology.rssi[did])),
    )

    for did in order:
        d = out[did]
        best: tuple[float, int, int] | None = None
        for gid, sf in feasible_options(d):
            load = lora_airtime_s(sf, d.payload_bytes) / max(d.period, 1e-9)
            rssi = topology.rssi[did][gid]
            close_rssi_penalty = 0.0
            for other_rssi in bucket_rssi[(gid, sf)]:
                close_rssi_penalty += sigmoid((theta.same_capture_db - abs(rssi - other_rssi)) / 2.0)
            cost = (
                gateway_sf_loads[(gid, sf)]
                + 0.35 * sf_loads[sf]
                + 0.20 * gateway_loads[gid]
                + 0.15 * close_rssi_penalty * load
                + load
            )
            if best is None or cost < best[0]:
                best = (cost, gid, sf)
        assert best is not None
        _cost, gid, sf = best
        load = lora_airtime_s(sf, d.payload_bytes) / max(d.period, 1e-9)
        out[did] = replace(d, sf=sf, tx_power_dbm=14.0)
        gateway_sf_loads[(gid, sf)] += load
        gateway_loads[gid] += load
        sf_loads[sf] += load
        bucket_rssi[(gid, sf)].append(topology.rssi[did][gid])

    return assign_load_balanced_channels(out, args.num_channels)


def apply_fadr_like(devices: list[Device], topology: Topology, args: argparse.Namespace, theta: Theta) -> list[Device]:
    out = list(devices)
    loads = [0.0 for _ in range(args.num_channels)]
    order = sorted(range(len(devices)), key=lambda did: max(topology.snr[did]), reverse=True)
    for did in order:
        d = out[did]
        sf = choose_fastest_safe_sf(d, topology, theta, margin_db=4.0)
        power = choose_lowest_safe_power(d, topology, theta, sf, margin_db=4.0)
        channel = min(range(args.num_channels), key=lambda c: loads[c])
        new_d = replace(d, sf=sf, tx_power_dbm=power, channel=channel)
        out[did] = new_d
        loads[channel] += lora_airtime_s(sf, d.payload_bytes) / d.period
    return out


def apply_casw_like(devices: list[Device], topology: Topology, args: argparse.Namespace, theta: Theta) -> list[Device]:
    out = list(devices)
    sf_loads = {sf: 0.0 for sf in range(7, 13)}
    channel_loads = [0.0 for _ in range(args.num_channels)]
    order = sorted(range(len(devices)), key=lambda did: max(topology.snr[did]))
    for did in order:
        d = out[did]
        feasible = []
        for sf in range(7, 13):
            if robust_link_margin([], d, topology, theta, sf, d.tx_power_dbm) >= 2.5:
                feasible.append(sf)
        if not feasible:
            feasible = [12]
        sf = min(feasible, key=lambda candidate: sf_loads[candidate] + lora_airtime_s(candidate, d.payload_bytes) / d.period)
        channel = min(range(args.num_channels), key=lambda c: channel_loads[c])
        new_d = replace(d, sf=sf, channel=channel)
        out[did] = new_d
        load = lora_airtime_s(sf, d.payload_bytes) / d.period
        sf_loads[sf] += load
        channel_loads[channel] += load
    return out


def run_safe_solver(
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    method: MethodSpec,
    nominal_theta: Theta,
    robust_thetas: tuple[Theta, ...],
) -> tuple[list[Device], dict[str, float]]:
    if method.solver == "none":
        return devices, {
            "actions": 0.0,
            "channel_actions": 0.0,
            "phase_actions": 0.0,
            "sf_actions": 0.0,
            "power_actions": 0.0,
            "solver_runtime_s": 0.0,
            "accepted_gain": 0.0,
            "action_cost": 0.0,
        }
    if method.solver == "load_balance":
        started = time.perf_counter()
        out = apply_load_balanced_channels(devices, args.num_channels)
        changed = sum(1 for a, b in zip(devices, out) if a.channel != b.channel)
        return out, {
            "actions": float(changed),
            "channel_actions": float(changed),
            "phase_actions": 0.0,
            "sf_actions": 0.0,
            "power_actions": 0.0,
            "solver_runtime_s": time.perf_counter() - started,
            "accepted_gain": 0.0,
            "action_cost": args.channel_cost * changed,
        }
    if method.solver in {"fadr_reimpl", "explora_c_reimpl", "fadr_like", "casw_like", "slotted"}:
        started = time.perf_counter()
        if method.solver == "fadr_reimpl":
            out = apply_fadr_reimpl(devices, topology, args, nominal_theta)
        elif method.solver == "explora_c_reimpl":
            out = apply_explora_c_reimpl(devices, topology, args, nominal_theta)
        elif method.solver == "fadr_like":
            out = apply_fadr_like(devices, topology, args, nominal_theta)
        elif method.solver == "casw_like":
            out = apply_casw_like(devices, topology, args, nominal_theta)
        else:
            out = apply_slotted_phase(devices, args)
        return out, summarize_device_changes(devices, out, args, time.perf_counter() - started)

    started = time.perf_counter()
    theta_set = (nominal_theta,) if not method.robust else robust_thetas
    current_devices = list(devices)
    current_utility = robust_utility(current_devices, topology, args, method, theta_set) if args.marginal_mode in {"exact", "hybrid"} else 0.0
    current_graph = EventGraph.from_devices(current_devices, args.sim_time) if args.marginal_mode == "incremental" else None

    actions = 0
    channel_actions = 0
    phase_actions = 0
    sf_actions = 0
    power_actions = 0
    accepted_gain = 0.0
    total_cost = 0.0
    for _solver_pass in range(max(1, args.solver_passes)):
        if actions >= args.max_actions:
            break
        selection_theta = nominal_theta
        if args.marginal_mode == "incremental" and current_graph is not None:
            scores = device_criticality_scores_from_graph(current_graph, current_devices, topology, args, method, selection_theta)
        else:
            scores = device_criticality_scores(current_devices, topology, args, method, selection_theta)
        ranked = [did for did, score in sorted(scores.items(), key=lambda item: item[1], reverse=True) if score > 0.0]
        ranked = ranked[: args.candidate_devices]
        accepted_this_pass = 0
        for did in ranked:
            if actions >= args.max_actions:
                break
            best_gain = 0.0
            best_devices: list[Device] | None = None
            best_graph: EventGraph | None = None
            best_patch: EventGraphPatch | None = None
            best_type = ""
            best_cost = 0.0
            if args.marginal_mode == "incremental" and current_graph is not None:
                candidates = shortlisted_candidate_actions_cached(
                    current_devices,
                    current_graph,
                    did,
                    topology,
                    args,
                    method,
                    selection_theta,
                )
            else:
                candidates = shortlisted_candidate_actions(current_devices, did, topology, args, method, selection_theta)
            if args.marginal_mode == "hybrid":
                local_ranked: list[tuple[float, tuple[str, float]]] = []
                for action_type, value in candidates:
                    trial_devices = apply_action(current_devices, did, action_type, value)
                    cost = action_cost(args, current_devices, did, action_type, value)
                    local_gain = robust_local_delta(current_devices, trial_devices, {did}, topology, args, method, theta_set) - cost
                    local_ranked.append((local_gain, (action_type, value)))
                local_ranked.sort(key=lambda item: item[0], reverse=True)
                candidates = [action for _, action in local_ranked[: max(1, args.hybrid_exact_top)]]

            for action_type, value in candidates:
                trial_devices = apply_action(current_devices, did, action_type, value)
                cost = action_cost(args, current_devices, did, action_type, value)
                trial_graph: EventGraph | None = None
                if args.marginal_mode == "incremental":
                    if current_graph is None:
                        current_graph = EventGraph.from_devices(current_devices, args.sim_time)
                    trial_patch = current_graph.patch_device(trial_devices[did], args.sim_time)
                    delta = robust_incremental_delta(current_graph, trial_patch, did, topology, args, method, theta_set)
                    gain = delta - cost
                elif args.marginal_mode == "local":
                    delta = robust_local_delta(current_devices, trial_devices, {did}, topology, args, method, theta_set)
                    gain = delta - cost
                else:
                    trial_utility = robust_utility(trial_devices, topology, args, method, theta_set)
                    gain = trial_utility - current_utility - cost
                if gain > best_gain:
                    best_gain = gain
                    best_devices = trial_devices
                    best_graph = trial_graph
                    best_patch = trial_patch if args.marginal_mode == "incremental" else None
                    best_type = action_type
                    best_cost = cost
            if best_devices is not None and best_gain > args.min_gain:
                current_devices = best_devices
                if args.marginal_mode in {"exact", "hybrid"}:
                    current_utility = robust_utility(current_devices, topology, args, method, theta_set)
                elif args.marginal_mode == "incremental":
                    current_graph = best_patch.materialize() if best_patch is not None else EventGraph.from_devices(current_devices, args.sim_time)
                actions += 1
                accepted_this_pass += 1
                accepted_gain += best_gain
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
        "action_cost": total_cost,
    }


def evaluate_physical(
    devices: list[Device],
    topology: Topology,
    args: argparse.Namespace,
    eval_theta: Theta,
) -> dict[str, float]:
    events = build_events(devices, args.sim_time)
    reliabilities, pressures, stats = event_reliabilities(
        events,
        topology,
        eval_theta,
        layer_mode="full_capture",
        diversity_mode="noisy_or",
        base_link=True,
    )
    delivered = 0
    delivered_bits = 0
    per_device_generated = {d.did: 0 for d in devices}
    per_device_delivered = {d.did: 0 for d in devices}
    delays: list[float] = []
    collision_failures = 0
    weak_link_failures = 0
    positive_pressures: list[float] = []
    expected_delivered = sum(reliabilities)
    expected_goodput_bits = 0.0

    for e, r in zip(events, reliabilities):
        per_device_generated[e.did] += 1
        expected_goodput_bits += e.payload_bits * r
        if max(pressures[e.eid]) > 0.0:
            positive_pressures.append(max(pressures[e.eid]))
        ok = stable_uniform(topology.seed, e.eid, 10_000, eval_theta.name) < r
        if ok:
            delivered += 1
            delivered_bits += e.payload_bits
            per_device_delivered[e.did] += 1
            delays.append(e.phase_delay + e.airtime)
        else:
            best_base = max(base_link_prob(e, topology, gw.gid, eval_theta, True) for gw in topology.gateways)
            if best_base < 0.5:
                weak_link_failures += 1
            elif max(pressures[e.eid]) > 0.05:
                collision_failures += 1

    generated = len(events)
    tx_energy_mj = 0.0
    for e in events:
        mw = 10 ** (e.tx_power_dbm / 10.0)
        tx_energy_mj += mw * e.airtime

    pdrs = []
    for did, generated_count in per_device_generated.items():
        if generated_count > 0:
            pdrs.append(per_device_delivered[did] / generated_count)

    return {
        "generated": float(generated),
        "delivered": float(delivered),
        "expected_delivered": expected_delivered,
        "pdr": delivered / generated if generated else 0.0,
        "expected_pdr": expected_delivered / generated if generated else 0.0,
        "goodput_bps": delivered_bits / max(args.sim_time, 1.0),
        "expected_goodput_bps": expected_goodput_bits / max(args.sim_time, 1.0),
        "collision_rate": collision_failures / generated if generated else 0.0,
        "weak_link_failure_rate": weak_link_failures / generated if generated else 0.0,
        "jain_fairness": jain(pdrs),
        "energy_per_delivered_mj": tx_energy_mj / delivered if delivered else float("inf"),
        "p95_delay_s": percentile(delays, 0.95),
        "overlap_pairs": stats["overlap_pairs"],
        "weighted_pressure_sum": stats["weighted_pressure_sum"],
        "mean_positive_pressure": statistics.mean(positive_pressures) if positive_pressures else 0.0,
        "p95_positive_pressure": percentile(positive_pressures, 0.95) if positive_pressures else 0.0,
    }


def method_specs() -> list[MethodSpec]:
    return [
        MethodSpec("ADR-Random", "calibrated", "noisy_or", True, False, "none", "none"),
        MethodSpec("LoadBalance", "calibrated", "noisy_or", True, False, "load_balance", "channel"),
        MethodSpec("SlottedALOHA", "calibrated", "noisy_or", True, False, "slotted", "phase"),
        MethodSpec("FADR-reimpl", "calibrated", "noisy_or", True, False, "fadr_reimpl", "sf_power"),
        MethodSpec("EXPLoRa-C-reimpl", "calibrated", "noisy_or", True, False, "explora_c_reimpl", "sf"),
        MethodSpec("FADR-like", "calibrated", "noisy_or", True, False, "fadr_like", "sf_power"),
        MethodSpec("CASW-like", "calibrated", "noisy_or", True, False, "casw_like", "sf_power"),
        MethodSpec("BinaryGraph-CP", "binary", "noisy_or", True, True, "safe", "cp", "pressure"),
        MethodSpec("BinaryGraph-Full", "binary", "noisy_or", True, True, "safe", "full", "pressure"),
        MethodSpec("NoCapture-Full", "sf_time", "noisy_or", True, True, "safe", "full"),
        MethodSpec("NoBaseLink-Full", "calibrated", "noisy_or", False, True, "safe", "full"),
        MethodSpec("NoDiversity-Full", "calibrated", "single", True, True, "safe", "full"),
        MethodSpec("NaiveSum-Full", "calibrated", "naive_sum", True, True, "safe", "full"),
        MethodSpec("NominalOnly-Full", "calibrated", "noisy_or", True, False, "safe", "full"),
        MethodSpec("DR-CIGMA-Phase", "calibrated", "noisy_or", True, True, "safe", "phase"),
        MethodSpec("DR-CIGMA-SFPower", "calibrated", "noisy_or", True, True, "safe", "sf_power"),
        MethodSpec("DR-CIGMA-CP", "calibrated", "noisy_or", True, True, "safe", "cp"),
        MethodSpec("DR-CIGMA-Full", "calibrated", "noisy_or", True, True, "safe", "full"),
    ]


def summarize(rows: list[dict[str, float | str]]) -> list[dict[str, str | float]]:
    metrics = [
        "pdr_nominal",
        "pdr_shifted",
        "expected_pdr_nominal",
        "expected_pdr_shifted",
        "goodput_bps_nominal",
        "expected_goodput_bps_nominal",
        "collision_rate_nominal",
        "jain_fairness_nominal",
        "energy_per_delivered_mj_nominal",
        "p95_delay_s_nominal",
        "actions",
        "channel_actions",
        "phase_actions",
        "sf_actions",
        "power_actions",
        "action_cost",
        "accepted_gain",
        "solver_runtime_s",
        "worst_utility_nominal_theta",
        "worst_utility_robust_theta",
        "common_dr_utility_nominal_theta",
        "common_dr_utility_robust_theta",
        "common_dr_utility_shifted_theta",
        "common_dr_net_utility_robust_theta",
        "common_dr_net_utility_shifted_theta",
    ]
    by_method: dict[str, list[dict[str, float | str]]] = {}
    for row in rows:
        by_method.setdefault(str(row["method"]), []).append(row)
    out: list[dict[str, str | float]] = []
    for method, method_rows in by_method.items():
        item: dict[str, str | float] = {"method": method, "seeds": len(method_rows)}
        for metric in metrics:
            values = [float(r[metric]) for r in method_rows if metric in r and math.isfinite(float(r[metric]))]
            mean, ci = mean_ci95(values)
            item[f"{metric}_mean"] = mean
            item[f"{metric}_ci95"] = ci
        out.append(item)
    order = {m.name: i for i, m in enumerate(method_specs())}
    out.sort(key=lambda r: order.get(str(r["method"]), 999))
    return out


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def claim_rows(summary_rows: list[dict[str, str | float]]) -> list[dict[str, object]]:
    by_method = {str(r["method"]): r for r in summary_rows}

    def metric(method: str, name: str) -> float:
        return float(by_method[method][f"{name}_mean"])

    dr = "DR-CIGMA-Full"
    if dr not in by_method:
        return []
    rows: list[dict[str, object]] = []
    comparisons = [
        ("Layer 1", "C1", "Calibrated interference beats binary graph under common robust net utility", "BinaryGraph-CP", "common_dr_net_utility_robust_theta", "better"),
        ("Layer 1", "C2", "Calibrated interference beats no-capture SF/time graph under common robust net utility", "NoCapture-Full", "common_dr_net_utility_robust_theta", "better"),
        ("Layer 2", "C3", "Base link term improves control under weak-link variation under common robust net utility", "NoBaseLink-Full", "common_dr_net_utility_robust_theta", "better"),
        ("Layer 2", "C4", "Noisy-OR diversity beats single-gateway/no-diversity objective under common robust net utility", "NoDiversity-Full", "common_dr_net_utility_robust_theta", "better"),
        ("Layer 2", "C5", "Noisy-OR diversity beats naive gateway pressure sum under common robust net utility", "NaiveSum-Full", "common_dr_net_utility_robust_theta", "better"),
        ("Layer 3", "C6", "Robust update beats nominal-only under theta shift", "NominalOnly-Full", "expected_pdr_shifted", "better"),
        ("Layer 3", "C7", "ADR-anchored SF/power refinement improves over channel/phase-only DR-CIGMA", "DR-CIGMA-CP", "expected_pdr_nominal", "better"),
        ("All", "C8", "DR-CIGMA-Full beats ADR-Random baseline", "ADR-Random", "expected_pdr_nominal", "better"),
        ("All", "C9", "DR-CIGMA-Full beats load-balanced channel baseline", "LoadBalance", "expected_pdr_nominal", "better"),
        ("Strong", "C10", "DR-CIGMA-Full beats FADR reimplementation in robust net utility", "FADR-reimpl", "common_dr_net_utility_robust_theta", "better"),
        ("Strong", "C11", "DR-CIGMA-Full beats EXPLoRa-C reimplementation in robust net utility", "EXPLoRa-C-reimpl", "common_dr_net_utility_robust_theta", "better"),
        ("Strong", "C12", "DR-CIGMA-Full beats FADR reimplementation under theta shift", "FADR-reimpl", "expected_pdr_shifted", "better"),
        ("Strong", "C13", "DR-CIGMA-Full beats EXPLoRa-C reimplementation under theta shift", "EXPLoRa-C-reimpl", "expected_pdr_shifted", "better"),
    ]
    for layer, cid, claim, baseline, metric_name, support_type in comparisons:
        if baseline not in by_method:
            continue
        dr_value = metric(dr, metric_name)
        base_value = metric(baseline, metric_name)
        supported = dr_value > base_value if support_type == "better" else dr_value >= base_value - 1e-12
        rows.append(
            {
                "layer": layer,
                "claim_id": cid,
                "claim": claim,
                "metric": metric_name,
                "dr_cigma": dr_value,
                "baseline": baseline,
                "baseline_value": base_value,
                "absolute_gain": dr_value - base_value,
                "relative_gain_pct": 100.0 * (dr_value - base_value) / max(abs(base_value), 1e-9),
                "support_type": support_type,
                "mvp_supported": "yes" if supported else "no",
            }
        )
    return rows


def write_report(
    args: argparse.Namespace,
    summary_rows: list[dict[str, str | float]],
    claims: list[dict[str, object]],
    seed_rows: list[dict[str, float | str]],
    elapsed_s: float,
) -> Path:
    path = args.paper_dir / "dr_cigma_step15_cached_incremental.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    by_method = {str(r["method"]): r for r in summary_rows}

    def f(method: str, metric: str) -> float:
        return float(by_method[method][f"{metric}_mean"])

    lines: list[str] = []
    lines.append("# Step 15: Cached-Incremental LoRaSim-Style Simulation\n")
    lines.append("## Purpose\n")
    lines.append(
        "This simulation checks whether the enhanced three-layer DR-CIGMA framework can improve simulated LoRaWAN delivery outcomes against stronger baselines. "
        "It implements a lightweight LoRaSim-style pipeline: random topology, ADR-like SF assignment, LoRa airtime, periodic uplinks, same-channel time overlap, capture/inter-SF interference, multi-gateway delivery, criticality-guided safe updates, ADR-anchored SF/power refinement, cached pairwise event graphs, and single-device incremental robust marginal evaluation.\n"
    )
    lines.append("## MVP Settings\n")
    lines.append(f"- Devices: {args.num_devices}\n")
    lines.append(f"- Gateways: {args.num_gateways}\n")
    lines.append(f"- Channels: {args.num_channels}\n")
    lines.append(f"- Simulation time: {args.sim_time:.0f} s\n")
    lines.append(f"- Seeds: {args.seeds}\n")
    lines.append(f"- Candidate devices per solver: {args.candidate_devices}\n")
    lines.append(f"- Max accepted actions: {args.max_actions}\n")
    lines.append(f"- Total runtime: {elapsed_s:.2f} s\n")
    lines.append("\n## Method-Level Summary\n")
    lines.append("| Method | Expected PDR nominal | Expected PDR shifted | Sampled PDR nominal | Common robust net utility | Collision nominal | Fairness | Actions | SF | Power | Runtime s |\n")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for row in summary_rows:
        method = str(row["method"])
        lines.append(
            f"| {method} | "
            f"{f(method, 'expected_pdr_nominal'):.4f} | "
            f"{f(method, 'expected_pdr_shifted'):.4f} | "
            f"{f(method, 'pdr_nominal'):.4f} | "
            f"{f(method, 'common_dr_net_utility_robust_theta'):.4f} | "
            f"{f(method, 'collision_rate_nominal'):.4f} | "
            f"{f(method, 'jain_fairness_nominal'):.4f} | "
            f"{f(method, 'actions'):.1f} | "
            f"{f(method, 'sf_actions'):.1f} | "
            f"{f(method, 'power_actions'):.1f} | "
            f"{f(method, 'solver_runtime_s'):.2f} |\n"
        )
    lines.append("\n## Claim-Level Check\n")
    lines.append("| Layer | Claim | Baseline | Metric | DR-CIGMA | Baseline | Gain | MVP supported |\n")
    lines.append("|---|---|---|---|---:|---:|---:|---|\n")
    for row in claims:
        lines.append(
            f"| {row['layer']} | {row['claim_id']}: {row['claim']} | {row['baseline']} | {row['metric']} | "
            f"{float(row['dr_cigma']):.4f} | {float(row['baseline_value']):.4f} | "
            f"{float(row['absolute_gain']):.4f} | {row['mvp_supported']} |\n"
        )
    supported = sum(1 for r in claims if r["mvp_supported"] == "yes")
    lines.append("\n## Interpretation\n")
    lines.append(
        f"The MVP supports {supported}/{len(claims)} predefined claim checks. "
        "A failed check should be treated as a method or experiment-design risk, not hidden. "
        "This stage is only a minimum feasibility test; final paper evidence still requires larger density/gateway sweeps, more seeds, and formal baseline implementations.\n"
    )
    lines.append("## Output Files\n")
    lines.append(f"- Seed-level results: `{(args.out_dir / 'step15_seed_results.csv').as_posix()}`\n")
    lines.append(f"- Method summary: `{(args.out_dir / 'step15_method_summary.csv').as_posix()}`\n")
    lines.append(f"- Claim checks: `{(args.out_dir / 'step15_claim_checks.csv').as_posix()}`\n")
    lines.append(f"- Budget sweep: `{(args.out_dir / 'step15_budget_sweep.csv').as_posix()}`\n")
    lines.append(f"- JSON summary: `{(args.out_dir / 'step15_summary.json').as_posix()}`\n")
    lines.append("\n## Boundary\n")
    lines.append(
        "This is a LoRaSim-style simulator created for DR-CIGMA Step 15 validation. "
        "Before submission, the same experiment logic should be replicated or cross-checked in an official LoRaSim/FLoRa/ns-3 LoRaWAN setup.\n"
    )
    path.write_text("".join(lines), encoding="utf-8")
    return path


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.paper_dir.mkdir(parents=True, exist_ok=True)
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]

    nominal_theta = Theta("nominal", sf_scale=1.0, same_capture_db=6.0, inter_capture_db=0.0, link_margin_db=0.0, rho_scale=1.0)
    if args.theta_profile == "strong":
        robust_thetas = (
            nominal_theta,
            Theta("strict_capture", sf_scale=1.30, same_capture_db=9.0, inter_capture_db=2.5, link_margin_db=1.5, rho_scale=0.92),
            Theta("strict_link", sf_scale=1.10, same_capture_db=7.5, inter_capture_db=1.5, link_margin_db=2.5, rho_scale=0.88),
            Theta("strict_leakage", sf_scale=1.55, same_capture_db=10.0, inter_capture_db=4.0, link_margin_db=2.0, rho_scale=0.86),
            Theta("lenient", sf_scale=0.85, same_capture_db=4.0, inter_capture_db=-1.0, link_margin_db=-1.0, rho_scale=1.0),
        )
        shifted_theta = Theta("shifted_strong", sf_scale=1.75, same_capture_db=11.5, inter_capture_db=5.0, link_margin_db=3.2, rho_scale=0.80)
    else:
        robust_thetas = (
            nominal_theta,
            Theta("strict", sf_scale=1.20, same_capture_db=8.0, inter_capture_db=2.0, link_margin_db=1.0, rho_scale=0.95),
            Theta("lenient", sf_scale=0.85, same_capture_db=4.0, inter_capture_db=-1.0, link_margin_db=-1.0, rho_scale=1.0),
        )
        shifted_theta = Theta("shifted", sf_scale=1.30, same_capture_db=8.5, inter_capture_db=2.5, link_margin_db=1.5, rho_scale=0.92)

    started_all = time.perf_counter()
    seed_rows: list[dict[str, float | str]] = []
    budget_rows: list[dict[str, float | str]] = []
    all_methods = method_specs()
    if args.methods.strip().upper() == "ALL":
        methods = all_methods
    else:
        wanted = {name.strip() for name in args.methods.split(",") if name.strip()}
        methods = [method for method in all_methods if method.name in wanted]
        missing = sorted(wanted - {method.name for method in methods})
        if missing:
            raise ValueError(f"unknown methods requested: {missing}")
    final_method = next(m for m in methods if m.name == "DR-CIGMA-Full")
    budgets = [int(s.strip()) for s in args.budget_sweep.split(",") if s.strip()]
    for seed in seeds:
        topology, base_devices = make_topology_and_devices(args, seed)
        for method in methods:
            devices = copy.deepcopy(base_devices)
            controlled_devices, action_stats = run_safe_solver(devices, topology, args, method, nominal_theta, robust_thetas)
            nominal_metrics = evaluate_physical(controlled_devices, topology, args, nominal_theta)
            shifted_metrics = evaluate_physical(controlled_devices, topology, args, shifted_theta)
            worst_nominal = robust_utility(controlled_devices, topology, args, method, (nominal_theta,))
            worst_robust = robust_utility(controlled_devices, topology, args, method, robust_thetas)
            common_nominal = robust_utility(controlled_devices, topology, args, final_method, (nominal_theta,))
            common_robust = robust_utility(controlled_devices, topology, args, final_method, robust_thetas)
            common_shifted = utility_for_theta(controlled_devices, topology, args, final_method, shifted_theta)
            total_action_cost = float(action_stats.get("action_cost", 0.0))
            row: dict[str, float | str] = {
                "seed": seed,
                "method": method.name,
                "layer_mode": method.layer_mode,
                "diversity_mode": method.diversity_mode,
                "base_link": str(method.base_link),
                "robust": str(method.robust),
                "solver": method.solver,
                "worst_utility_nominal_theta": worst_nominal,
                "worst_utility_robust_theta": worst_robust,
                "common_dr_utility_nominal_theta": common_nominal,
                "common_dr_utility_robust_theta": common_robust,
                "common_dr_utility_shifted_theta": common_shifted,
                "common_dr_net_utility_robust_theta": common_robust - total_action_cost,
                "common_dr_net_utility_shifted_theta": common_shifted - total_action_cost,
            }
            for key, value in action_stats.items():
                row[key] = value
            for key, value in nominal_metrics.items():
                row[f"{key}_nominal"] = value
            for key, value in shifted_metrics.items():
                row[f"{key}_shifted"] = value
            seed_rows.append(row)
        for budget in budgets:
            budget_args = copy.copy(args)
            budget_args.max_actions = budget
            controlled_devices, action_stats = run_safe_solver(
                copy.deepcopy(base_devices),
                topology,
                budget_args,
                final_method,
                nominal_theta,
                robust_thetas,
            )
            nominal_metrics = evaluate_physical(controlled_devices, topology, budget_args, nominal_theta)
            shifted_metrics = evaluate_physical(controlled_devices, topology, budget_args, shifted_theta)
            common_robust = robust_utility(controlled_devices, topology, budget_args, final_method, robust_thetas)
            budget_row: dict[str, float | str] = {
                "seed": seed,
                "budget": budget,
                "method": final_method.name,
                "common_dr_utility_robust_theta": common_robust,
            }
            for key, value in action_stats.items():
                budget_row[key] = value
            for key, value in nominal_metrics.items():
                budget_row[f"{key}_nominal"] = value
            for key, value in shifted_metrics.items():
                budget_row[f"{key}_shifted"] = value
            budget_rows.append(budget_row)

    summary_rows = summarize(seed_rows)
    claims = claim_rows(summary_rows)
    elapsed_s = time.perf_counter() - started_all

    write_csv(args.out_dir / "step15_seed_results.csv", seed_rows)
    write_csv(args.out_dir / "step15_method_summary.csv", summary_rows)
    write_csv(args.out_dir / "step15_claim_checks.csv", claims)
    write_csv(args.out_dir / "step15_budget_sweep.csv", budget_rows)
    summary_json = {
        "settings": {
            "num_devices": args.num_devices,
            "num_gateways": args.num_gateways,
            "num_channels": args.num_channels,
            "sim_time": args.sim_time,
            "topology_mode": args.topology_mode,
            "shadow_std_db": args.shadow_std_db,
            "seeds": seeds,
            "candidate_devices": args.candidate_devices,
            "max_actions": args.max_actions,
            "marginal_mode": args.marginal_mode,
            "theta_profile": args.theta_profile,
            "exact_candidates_per_device": args.exact_candidates_per_device,
        },
        "runtime_s": elapsed_s,
        "supported_claims": sum(1 for r in claims if r["mvp_supported"] == "yes"),
        "total_claims": len(claims),
    }
    (args.out_dir / "step15_summary.json").write_text(json.dumps(summary_json, indent=2), encoding="utf-8")
    report = write_report(args, summary_rows, claims, seed_rows, elapsed_s)

    print(f"Wrote {args.out_dir / 'step15_seed_results.csv'}")
    print(f"Wrote {args.out_dir / 'step15_method_summary.csv'}")
    print(f"Wrote {args.out_dir / 'step15_claim_checks.csv'}")
    print(f"Wrote {args.out_dir / 'step15_budget_sweep.csv'}")
    print(f"Wrote {report}")
    print(json.dumps(summary_json, indent=2))


if __name__ == "__main__":
    main()
