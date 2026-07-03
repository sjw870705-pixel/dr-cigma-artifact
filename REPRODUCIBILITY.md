# Reproducibility Guide

## Environment

Recommended environment:

- Python 3.10 or newer.
- `pandas` for public-trace processing scripts.
- ns-3 with a LoRaWAN module for full replay reproduction.
- A standard LaTeX installation only if the manuscript figures need to be regenerated from TikZ.

Install the light Python requirements:

```bash
python -m pip install -r requirements.txt
```

## Reproduction Levels

### Level 1: Table and Figure Audit

Inspect the released CSV files under `results/` and the figure assets under `figures/`. This is sufficient to audit the numerical claims in the submitted paper.

### Level 2: Summary-Script Regeneration

Run the summary scripts in `scripts/` against the released result directories. These scripts reproduce the constrained-performance summaries, fine-prefix diagnostics, risk-proxy diagnostics, external-trace summaries, and seed-relative excess-risk tables.

### Level 3: ns-3 Replay Reproduction

Full replay reproduction requires an ns-3 LoRaWAN setup. The script `scripts/step22_prepare_ns3_replay_package.py` records how replay packages are generated from controller configurations. Large per-packet conflict logs are intentionally not stored in this compact public repository.

## Main Metrics

The core released tables use the following columns when applicable:

```text
scenario, topology, n_devices, seed, method, matrix, pdr,
interference_risk, under_sensitivity_risk,
expected_risk_feasible, violation_rate, action_count,
runtime_seconds
```

DR-CIGMA is evaluated as an expected-risk constrained controller. DR-CIGMA-R is the guarded seed-relative excess-risk variant used as a robustness supplement.

