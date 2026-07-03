# Experiment Matrix

## RQ1: Feasible-Set PDR

**Claim.** DR-CIGMA improves feasible PDR under a tight expected-risk SLA.

Evidence:

- `results/main/primary_expected_sla_0p8pp.csv`
- `results/main/expected_sla08_best_prefix_vs_dr.csv`
- `results/supplementary/finer_prefix_expected_sla08.csv`

## RQ2: Baseline Fairness Under SLA Gates

**Claim.** AirTime-Bal, FADR-Budget, and EXPLoRa-C-Budget can be strong in raw PDR but often become infeasible under the same risk constraints.

Evidence:

- `results/supplementary/finer_prefix_oracle_sla08.csv`
- `results/risk_guard/excess_baseline_comparison.csv`
- `results/risk_guard/best_excess_feasible_prefix.csv`

## RQ3: Mechanism Contribution

**Claim.** Capture-aware risk, base-link safety, density target shaping, and cumulative risk budgets are all needed for the constrained objective.

Evidence:

- `results/supplementary/constrained_component_ablation_sla08.csv`
- `results/supplementary/risk_proxy_correlation.csv`
- `results/supplementary/risk_proxy_delta_correlation.csv`

## RQ4: Robustness and External Validity

**Claim.** The risk terms are supported by independent real LoRaWAN traces and the conclusion is not limited to one uniform topology.

Evidence:

- `results/supplementary/topology_generalization_sla08.csv`
- `results/external_traces/external_trace_coverage.csv`
- `results/external_traces/gateway_diversity_external.csv`
- `results/external_traces/sensitivity_margin_external.csv`
- `results/external_traces/load_distribution_external.csv`

## Guarded Risk: DR-CIGMA-R

**Claim.** DR-CIGMA-R controls controller-induced seed-relative excess risk at representative guarded operating points.

Evidence:

- `results/risk_guard/drcigma_r_raw_per_seed_excess_results.csv`
- `results/risk_guard/drcigma_r_excess_margin_sweep_summary.csv`
- `results/risk_guard/method_excess_summary.csv`

