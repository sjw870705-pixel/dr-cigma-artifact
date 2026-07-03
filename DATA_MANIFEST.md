# Data Manifest

## Released Result Groups

| Directory | Contents |
|---|---|
| `results/main/` | Main expected-risk SLA tables and chance-style boundary diagnostics. |
| `results/supplementary/` | Fine-prefix sweeps, oracle diagnostics, ablations, topology generalization, and proxy-risk diagnostics. |
| `results/risk_guard/` | Absolute baseline infeasibility, DR-CIGMA-R, and seed-relative excess-risk comparisons. |
| `results/external_traces/` | Processed public-trace summaries for SNR margin, gateway diversity, and gateway/SF load skew. |
| `results/runtime/` | Runtime, deployability, and sequential-window emulation summaries. |

## Public External Traces

The paper uses public traces only to validate risk-term relevance, not to claim closed-loop deployment.

| Trace label | DOI/source | Role |
|---|---|---|
| Brno | `10.5281/zenodo.6228358` | Gateway diversity and reception-field validation. |
| Antwerp | `10.5281/zenodo.3904158` | Urban LoRaWAN reception statistics. |
| Harbor | `10.5281/zenodo.10142174` | Outdoor/industrial-style signal and load checks. |
| Signal-quality | `10.5281/zenodo.13835721` | SNR-margin and weak-link validation. |

Raw third-party datasets are not redistributed. Users should download them from the original DOI/source and follow the dataset licenses.

## Large Files Not Included

The compact artifact excludes large raw ns-3 conflict logs, full replay package directories, and local build products. Summary CSVs and scripts are included so the paper tables can be audited without multi-GB downloads.

