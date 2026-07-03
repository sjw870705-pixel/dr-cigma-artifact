from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "external" / "public_lorawan_traces"
OUT = ROOT / "results" / "mvp" / "step50_public_real_trace_inventory"
REPORT = ROOT / "paper_draft" / "dr_cigma_step50_public_real_trace_acquisition_report_cn.md"


DATASET_META = {
    "brno": {
        "record": "zenodo_6228358_brno_lorawan",
        "title": 'Supplementary Materials for "Measurements of LoRaWAN Technology in Urban Scenarios: A Data Descriptor"',
        "doi": "10.5281/zenodo.6228358",
        "url": "https://zenodo.org/records/6228358",
        "license": "CC-BY-4.0",
        "role": "multi-gateway LoRaWAN server-message metadata",
    },
    "antwerp": {
        "record": "zenodo_3904158_antwerp_lorawan",
        "title": "Sigfox and LoRaWAN Datasets for Fingerprint Localization in Large Urban and Rural Areas",
        "doi": "10.5281/zenodo.3904158",
        "url": "https://zenodo.org/records/3904158",
        "license": "open Zenodo record",
        "role": "large-scale multi-gateway LoRaWAN RSSI/SF fingerprint trace",
    },
    "harbor": {
        "record": "zenodo_10142174_harbor_lorawan",
        "title": "A dataset for RSSI based outdoor localization using LoRaWAN in a harbor as a harsh and industrial environment",
        "doi": "10.5281/zenodo.10142174",
        "url": "https://zenodo.org/records/10142174",
        "license": "open Zenodo record",
        "role": "industrial/harbor multi-gateway RSSI/SNR LoRaWAN trace",
    },
    "urban_lora": {
        "record": "zenodo_10380403_urban_lora",
        "title": "SNR and RSSI from an urban LoRa Network",
        "doi": "10.5281/zenodo.10380403",
        "url": "https://zenodo.org/records/10380403",
        "license": "open Zenodo record",
        "role": "urban LoRa SNR/RSSI propagation calibration",
    },
    "signal_quality": {
        "record": "zenodo_13835721_lora_signal_quality",
        "title": "LoRa signal quality and GPS positioning time series dataset",
        "doi": "10.5281/zenodo.13835721",
        "url": "https://zenodo.org/records/13835721",
        "license": "open Zenodo record",
        "role": "3-receiver LoRa RSSI/SNR/SF time-series trace",
    },
}


def q(values, p):
    vals = sorted(v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v)))
    if not vals:
        return None
    idx = int(round((len(vals) - 1) * p))
    return vals[idx]


def mean(values):
    vals = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return sum(vals) / len(vals) if vals else None


def safe_float(x):
    if x is None:
        return None
    try:
        if isinstance(x, str):
            x = x.strip().strip("'")
        if x == "" or x == "-":
            return None
        return float(x)
    except Exception:
        return None


def parse_sf_dr(dr):
    if dr is None:
        return None
    m = re.search(r"SF\s*(\d+)", str(dr), re.IGNORECASE)
    return int(m.group(1)) if m else None


def summarize_brno():
    meta = DATASET_META["brno"].copy()
    path = BASE / meta["record"] / "exportMessages_2019_LoRaWAN_CRA_1527_with_device_position.json"
    long_files = [
        BASE / meta["record"] / "BUT_Long-Term.csv",
        BASE / meta["record"] / "City_center_Long-Term.csv",
    ]
    messages = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                messages.append(json.loads(line))

    gateways = Counter()
    sf_counter = Counter()
    freq_counter = Counter()
    gws_per_msg = []
    rssi = []
    snr = []
    times = []
    device_positions = set()
    euis = set()
    reception_rows = []
    for msg_idx, msg in enumerate(messages):
        eui = msg.get("EUI")
        if eui:
            euis.add(eui)
        lat = safe_float(msg.get("device_Lat"))
        lon = safe_float(msg.get("device_Lon"))
        if lat is not None and lon is not None:
            device_positions.add((round(lat, 6), round(lon, 6)))
        sf = parse_sf_dr(msg.get("dr"))
        if sf:
            sf_counter[sf] += 1
        freq = msg.get("freq")
        if freq:
            freq_counter[freq] += 1
        t = safe_float(msg.get("ts"))
        if t:
            times.append(t / 1000.0)
        gws = msg.get("gws") or []
        gws_per_msg.append(len(gws))
        for gw in gws:
            gweui = gw.get("gweui")
            if gweui:
                gateways[gweui] += 1
            rv = safe_float(gw.get("rssi"))
            sv = safe_float(gw.get("snr"))
            if rv is not None:
                rssi.append(rv)
            if sv is not None:
                snr.append(sv)
            reception_rows.append(
                {
                    "dataset": "brno",
                    "message_id": msg_idx,
                    "device_id": eui,
                    "gateway_id": gweui,
                    "timestamp": t / 1000.0 if t else None,
                    "frequency": freq,
                    "sf": sf,
                    "rssi": rv,
                    "snr": sv,
                    "lat": lat,
                    "lon": lon,
                }
            )

    long_rows = 0
    long_rssi = []
    long_snr = []
    for f in long_files:
        with f.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                long_rows += 1
                rv = safe_float(row.get("rssi"))
                sv = safe_float(row.get("snr"))
                if rv is not None:
                    long_rssi.append(rv)
                if sv is not None:
                    long_snr.append(sv)

    return {
        **meta,
        "dataset": "brno",
        "messages_or_rows": len(messages),
        "device_count": len(euis),
        "position_count": len(device_positions),
        "gateway_count": len(gateways),
        "gateway_receptions": len(reception_rows),
        "mean_gateway_diversity": mean(gws_per_msg),
        "p95_gateway_diversity": q(gws_per_msg, 0.95),
        "sf_values": " ".join(map(str, sorted(sf_counter))),
        "frequency_count": len(freq_counter),
        "has_rssi": True,
        "has_snr": True,
        "has_sf": True,
        "has_timestamp": True,
        "has_location": True,
        "has_crc_or_pdr_ground_truth": False,
        "rssi_p05": q(rssi, 0.05),
        "rssi_p50": q(rssi, 0.50),
        "rssi_p95": q(rssi, 0.95),
        "snr_p05": q(snr, 0.05),
        "snr_p50": q(snr, 0.50),
        "snr_p95": q(snr, 0.95),
        "time_start": datetime.fromtimestamp(min(times), timezone.utc).replace(tzinfo=None).isoformat() if times else "",
        "time_end": datetime.fromtimestamp(max(times), timezone.utc).replace(tzinfo=None).isoformat() if times else "",
        "long_term_rows": long_rows,
        "suitability": "strong for multi-gateway reception/diversity and SNR/RSSI calibration; not a multi-node control A/B trace",
    }, reception_rows


def summarize_antwerp():
    meta = DATASET_META["antwerp"].copy()
    path = BASE / meta["record"] / "lorawan_antwerp_2019_dataset.csv"
    gw_cols = []
    rows = 0
    active_gateway_counter = Counter()
    diversity = []
    rssi_values = []
    sf_counter = Counter()
    times = []
    positions = set()
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        gw_cols = [c for c in reader.fieldnames or [] if c.startswith("BS ")]
        for row in reader:
            rows += 1
            active = 0
            for c in gw_cols:
                rv = safe_float(row.get(c))
                if rv is not None and rv > -199:
                    active += 1
                    active_gateway_counter[c] += 1
                    rssi_values.append(rv)
            diversity.append(active)
            sf = row.get("SF")
            if sf not in (None, ""):
                sf_counter[str(sf)] += 1
            rt = row.get("RX Time")
            if rt:
                times.append(rt)
            lat = safe_float(row.get("Latitude"))
            lon = safe_float(row.get("Longitude"))
            if lat is not None and lon is not None:
                positions.add((round(lat, 5), round(lon, 5)))
    return {
        **meta,
        "dataset": "antwerp",
        "messages_or_rows": rows,
        "device_count": "",
        "position_count": len(positions),
        "gateway_count": len(active_gateway_counter),
        "gateway_receptions": sum(active_gateway_counter.values()),
        "mean_gateway_diversity": mean(diversity),
        "p95_gateway_diversity": q(diversity, 0.95),
        "sf_values": " ".join(sorted(sf_counter, key=lambda x: int(float(x)) if x else 0)),
        "frequency_count": "",
        "has_rssi": True,
        "has_snr": False,
        "has_sf": True,
        "has_timestamp": True,
        "has_location": True,
        "has_crc_or_pdr_ground_truth": False,
        "rssi_p05": q(rssi_values, 0.05),
        "rssi_p50": q(rssi_values, 0.50),
        "rssi_p95": q(rssi_values, 0.95),
        "snr_p05": "",
        "snr_p50": "",
        "snr_p95": "",
        "time_start": min(times) if times else "",
        "time_end": max(times) if times else "",
        "long_term_rows": "",
        "suitability": "strong external multi-gateway RSSI/SF trace; no SNR or CRC/PDR labels",
    }


def summarize_harbor():
    meta = DATASET_META["harbor"].copy()
    path = BASE / meta["record"] / "2022-10-16_v2.xlsx"
    df = pd.read_excel(path, sheet_name="Sheet1")
    cols = list(df.columns)
    rssi_cols = [c for c in cols if str(c).strip().lower().startswith("rssi")]
    snr_cols = [c for c in cols if str(c).strip().lower().startswith("snr")]
    rows = len(df)
    devices = set()
    diversity = []
    rssi = []
    snr = []
    for _, row in df.iterrows():
        dev = str(row.get("DEVID", "")).strip("' ")
        if dev:
            devices.add(dev)
        active = 0
        for c in rssi_cols:
            rv = safe_float(row.get(c))
            if rv is not None and rv != 0:
                active += 1
                rssi.append(rv)
        for c in snr_cols:
            sv = safe_float(row.get(c))
            if sv is not None and sv != 0:
                snr.append(sv)
        diversity.append(active)
    return {
        **meta,
        "dataset": "harbor",
        "messages_or_rows": rows,
        "device_count": len(devices),
        "position_count": "",
        "gateway_count": len(rssi_cols),
        "gateway_receptions": sum(diversity),
        "mean_gateway_diversity": mean(diversity),
        "p95_gateway_diversity": q(diversity, 0.95),
        "sf_values": "",
        "frequency_count": "",
        "has_rssi": True,
        "has_snr": True,
        "has_sf": False,
        "has_timestamp": True,
        "has_location": True,
        "has_crc_or_pdr_ground_truth": False,
        "rssi_p05": q(rssi, 0.05),
        "rssi_p50": q(rssi, 0.50),
        "rssi_p95": q(rssi, 0.95),
        "snr_p05": q(snr, 0.05),
        "snr_p50": q(snr, 0.50),
        "snr_p95": q(snr, 0.95),
        "time_start": str(df["Time"].min()) if "Time" in df else "",
        "time_end": str(df["Time"].max()) if "Time" in df else "",
        "long_term_rows": "",
        "suitability": "useful industrial multi-gateway RSSI/SNR trace; missing SF/control labels",
    }


def summarize_urban_lora():
    meta = DATASET_META["urban_lora"].copy()
    path = BASE / meta["record"] / "LoRa_Dataset.xlsx"
    df = pd.read_excel(path, sheet_name="Sheet1")
    df_data = df[pd.to_numeric(df["Node ID"], errors="coerce").notna()].copy()
    rssi = [safe_float(x) for x in df_data.get("RSSI (dBm)", [])]
    snr = [safe_float(x) for x in df_data.get("SNR", [])]
    sf = Counter(str(int(float(x))) for x in df_data.get("Spreading Factor", []) if safe_float(x) is not None)
    return {
        **meta,
        "dataset": "urban_lora",
        "messages_or_rows": len(df_data),
        "device_count": len(set(df_data["Node ID"].astype(str))) if "Node ID" in df_data else "",
        "position_count": len(df_data),
        "gateway_count": 1,
        "gateway_receptions": len(df_data),
        "mean_gateway_diversity": 1,
        "p95_gateway_diversity": 1,
        "sf_values": " ".join(sorted(sf, key=lambda x: int(x))),
        "frequency_count": len(set(df_data["Frequency (Hz)"].dropna())) if "Frequency (Hz)" in df_data else "",
        "has_rssi": True,
        "has_snr": True,
        "has_sf": True,
        "has_timestamp": False,
        "has_location": True,
        "has_crc_or_pdr_ground_truth": False,
        "rssi_p05": q(rssi, 0.05),
        "rssi_p50": q(rssi, 0.50),
        "rssi_p95": q(rssi, 0.95),
        "snr_p05": q(snr, 0.05),
        "snr_p50": q(snr, 0.50),
        "snr_p95": q(snr, 0.95),
        "time_start": "",
        "time_end": "",
        "long_term_rows": "",
        "suitability": "single-gateway propagation/SNR-RSSI calibration only",
    }


def summarize_signal_quality():
    meta = DATASET_META["signal_quality"].copy()
    path = BASE / meta["record"] / "dataset.csv"
    rows = 0
    devices = set()
    rssi = []
    snr = []
    sf_counter = Counter()
    diversity = []
    times = []
    positions = set()
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh, skipinitialspace=True)
        fieldnames = reader.fieldnames or []
        rssi_cols = [c for c in fieldnames if c.strip().startswith("rssi_")]
        snr_cols = [c for c in fieldnames if c.strip().startswith("snr_")]
        paired_cols = []
        for rc in rssi_cols:
            suffix = rc.split("_", 1)[1]
            sc = f"snr_{suffix}"
            if sc in fieldnames:
                paired_cols.append((rc, sc))
        for row in reader:
            rows += 1
            dev = row.get("#device_id") or row.get("device_id")
            if dev:
                devices.add(str(dev))
            active = 0
            for rc, sc in paired_cols:
                rv = safe_float(row.get(rc))
                if rv is not None and rv != 0:
                    active += 1
                    rssi.append(rv)
                    sv = safe_float(row.get(sc))
                    if sv is not None:
                        snr.append(sv)
            for c in snr_cols:
                if any(c == sc for _, sc in paired_cols):
                    continue
                sv = safe_float(row.get(c))
                if sv is not None and sv != 0:
                    snr.append(sv)
            diversity.append(active)
            sf = safe_float(row.get("spreading_factor"))
            if sf is not None:
                sf_counter[str(int(sf))] += 1
            t = safe_float(row.get("ts"))
            if t is not None:
                times.append(t)
            lat = safe_float(row.get("lat"))
            lon = safe_float(row.get("long"))
            if lat is not None and lon is not None:
                positions.add((round(lat, 5), round(lon, 5)))
    return {
        **meta,
        "dataset": "signal_quality",
        "messages_or_rows": rows,
        "device_count": len(devices),
        "position_count": len(positions),
        "gateway_count": 3,
        "gateway_receptions": sum(diversity),
        "mean_gateway_diversity": mean(diversity),
        "p95_gateway_diversity": q(diversity, 0.95),
        "sf_values": " ".join(sorted(sf_counter, key=lambda x: int(x))),
        "frequency_count": "",
        "has_rssi": True,
        "has_snr": True,
        "has_sf": True,
        "has_timestamp": True,
        "has_location": True,
        "has_crc_or_pdr_ground_truth": False,
        "rssi_p05": q(rssi, 0.05),
        "rssi_p50": q(rssi, 0.50),
        "rssi_p95": q(rssi, 0.95),
        "snr_p05": q(snr, 0.05),
        "snr_p50": q(snr, 0.50),
        "snr_p95": q(snr, 0.95),
        "time_start": datetime.fromtimestamp(min(times), timezone.utc).replace(tzinfo=None).isoformat() if times else "",
        "time_end": datetime.fromtimestamp(max(times), timezone.utc).replace(tzinfo=None).isoformat() if times else "",
        "long_term_rows": "",
        "suitability": "compact 3-receiver RSSI/SNR/SF time-series validation trace",
    }


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def fmt(x):
    if isinstance(x, float):
        return f"{x:.3f}"
    return "" if x is None else str(x)


def write_report(rows):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    lines.append("# Step50 Public Real LoRaWAN Trace Acquisition Report")
    lines.append("")
    lines.append("本报告记录已经联网下载并验收的公开真实 LoRaWAN/LoRa 接收日志。目标不是伪装成我们自己的 physical testbed，而是补充 external real-trace validation，用于支撑 DR-CIGMA 的 RSSI/SNR/SF/gateway-diversity 真实性。")
    lines.append("")
    lines.append("## 1. Downloaded Public Datasets")
    lines.append("")
    lines.append("| Dataset | Source | DOI | Local path | Main fields | Suitability |")
    lines.append("|---|---|---|---|---|---|")
    for r in rows:
        fields = []
        for key, label in [
            ("has_rssi", "RSSI"),
            ("has_snr", "SNR"),
            ("has_sf", "SF"),
            ("has_timestamp", "time"),
            ("has_location", "location"),
        ]:
            if r.get(key):
                fields.append(label)
        local = f"`external/public_lorawan_traces/{r['record']}`"
        lines.append(
            f"| {r['dataset']} | [{r['title']}]({r['url']}) | {r['doi']} | {local} | {', '.join(fields)} | {r['suitability']} |"
        )
    lines.append("")
    lines.append("## 2. Schema and Coverage Summary")
    lines.append("")
    lines.append("| Dataset | Rows/messages | Devices | Positions | Gateways | GW receptions | Mean diversity | P95 diversity | SF values | RSSI p05/p50/p95 | SNR p05/p50/p95 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|")
    for r in rows:
        lines.append(
            "| {dataset} | {messages_or_rows} | {device_count} | {position_count} | {gateway_count} | {gateway_receptions} | {mean_gateway_diversity} | {p95_gateway_diversity} | {sf_values} | {rssi_p05}/{rssi_p50}/{rssi_p95} | {snr_p05}/{snr_p50}/{snr_p95} |".format(
                **{k: fmt(v) for k, v in r.items()}
            )
        )
    lines.append("")
    lines.append("## 3. What These Traces Can Support")
    lines.append("")
    lines.append("- Brno trace: strongest supplement for multi-gateway real LoRaWAN metadata. It has one measurement EUI but many device positions and up to many gateways per message, so it supports gateway diversity, RSSI/SNR margin, SF, frequency and ToA calibration.")
    lines.append("- Antwerp trace: strongest supplement for dense urban multi-gateway RSSI/SF distribution, with 72 gateway columns and large row count. It lacks SNR and CRC/PDR labels, so it should be used for gateway-diversity and RSSI/load-shaping realism, not decoding/PDR claims.")
    lines.append("- Harbor trace: useful independent industrial scenario with multiple gateways and RSSI/SNR, but it lacks SF/control labels.")
    lines.append("- Urban LoRa and signal-quality traces: useful as auxiliary RSSI/SNR/SF propagation checks, not as main system validation.")
    lines.append("")
    lines.append("## 4. What They Still Cannot Prove")
    lines.append("")
    lines.append("- None of these public datasets is a DR-CIGMA physical A/B deployment.")
    lines.append("- They do not provide real reconfiguration actions, downlink control overhead, or direct comparison against ADR/FADR/EXPLoRa under identical windows.")
    lines.append("- Most traces lack generated-packet ground truth, so they cannot replace ns-3/FLoRa replay for controlled PDR comparison.")
    lines.append("")
    lines.append("## 5. Recommended Paper Use")
    lines.append("")
    lines.append("建议把这些数据写成一个新的 external trace validation 小节：")
    lines.append("")
    lines.append("> We complement the ns-3 replay experiments with public real LoRaWAN traces from urban and industrial deployments. These traces are not used to claim a physical deployment of DR-CIGMA; instead, they validate the physical relevance of the risk terms and calibrate realistic RSSI/SNR/SF/gateway-diversity distributions.")
    lines.append("")
    lines.append("主文可放一张表：`External Trace Coverage`；附录放 schema 和统计结果。")
    lines.append("")
    lines.append("## 6. Generated Artifacts")
    lines.append("")
    lines.append("- Inventory CSV: `results/mvp/step50_public_real_trace_inventory/public_trace_inventory.csv`")
    lines.append("- Brno normalized gateway receptions: `results/mvp/step50_public_real_trace_inventory/brno_gateway_receptions_sample.csv`")
    lines.append("- Raw public traces: `external/public_lorawan_traces/`")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    brno, brno_receptions = summarize_brno()
    rows.append(brno)
    rows.append(summarize_antwerp())
    rows.append(summarize_harbor())
    rows.append(summarize_urban_lora())
    rows.append(summarize_signal_quality())
    write_csv(OUT / "public_trace_inventory.csv", rows)
    write_csv(OUT / "brno_gateway_receptions_sample.csv", brno_receptions[:5000])
    write_report(rows)
    print(f"wrote {OUT}")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
