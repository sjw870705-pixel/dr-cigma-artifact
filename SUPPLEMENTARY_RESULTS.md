# Supplementary Results Index

This file maps the manuscript claims to the released CSV files.

## Main Constrained Results

- `results/main/primary_expected_sla_0p8pp.csv`
- `results/main/best_feasible_main_0p8pp.csv`
- `results/main/sla_sweep.csv`

## Fine Prefix and Oracle Diagnostics

- `results/supplementary/finer_prefix_expected_sla08.csv`
- `results/supplementary/finer_prefix_oracle_sla08.csv`
- `results/main/expected_sla08_best_prefix_vs_dr.csv`

These diagnostics are intentionally favorable to aggressive baselines because they allow prefix choices after replay. DR-CIGMA remains evaluated as a deployable controller.

## Component Ablation and Proxy Diagnostics

- `results/supplementary/constrained_component_ablation_sla08.csv`
- `results/supplementary/risk_proxy_correlation.csv`
- `results/supplementary/risk_proxy_delta_correlation.csv`
- `results/supplementary/risk_proxy_violation_detection.csv`

## External Trace Validation

- `results/external_traces/external_trace_coverage.csv`
- `results/external_traces/gateway_diversity_external.csv`
- `results/external_traces/sensitivity_margin_external.csv`
- `results/external_traces/load_distribution_external.csv`

## Seed-Relative Excess Risk

- `results/risk_guard/adr_seed_absolute_violation.csv`
- `results/risk_guard/drcigma_r_raw_per_seed_excess_results.csv`
- `results/risk_guard/drcigma_r_excess_margin_sweep_summary.csv`
- `results/risk_guard/excess_baseline_comparison.csv`

## Runtime and Sequential Operation

- `results/runtime/deployability_runtime_overhead.csv`
- `results/runtime/dr_vs_adr_window_pair_summary.csv`
- `results/runtime/method_window_summary.csv`

