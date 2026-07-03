# Scripts

The scripts in this directory are the cleaned copies of the experiment and summary scripts used to generate the released CSV evidence.

Important entry points:

- `step45_constrained_sla_evaluation.py`: expected-risk SLA evaluation.
- `step47_sla_clipped_baselines.py`: SLA-gated strong baseline diagnostics.
- `step48_finer_prefix_sweep.py`: finer prefix sweep.
- `step48_risk_proxy_calibration.py`: proxy-risk diagnostic.
- `step51_external_trace_validation.py`: public trace validation.
- `step55_summarize_drcigma_r_true_controller.py`: DR-CIGMA-R summary.
- `step56_58_seed_relative_excess_risk.py`: seed-relative excess-risk sweep.

The full ns-3 replay pipeline requires an external ns-3 LoRaWAN installation and replay input packages that are larger than this compact artifact.

