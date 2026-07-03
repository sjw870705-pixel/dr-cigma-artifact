# DR-CIGMA Artifact

This repository contains the public artifact for the paper:

**DR-CIGMA: Risk-Constrained Gateway-SF Load Shaping for Dense LoRaWAN Sensor Networks**

Public repository: <https://github.com/sjw870705-pixel/dr-cigma-artifact>

The artifact is organized to reproduce the paper-facing evidence without requiring reviewers to download multi-GB ns-3 packet-conflict logs. It includes the released summary CSV files, figure assets, TikZ figure sources, result-generation scripts, external-trace processing scripts, and detailed diagnostic reports.

## Repository Layout

```text
dr-cigma-artifact/
  README.md
  REPRODUCIBILITY.md
  DATA_MANIFEST.md
  EXPERIMENT_MATRIX.md
  SUPPLEMENTARY_RESULTS.md
  requirements.txt
  scripts/              Core experiment and summary scripts
  results/              Released CSV tables used by the paper
  figures/              Main figure assets used by the manuscript
  figure_sources/       TikZ sources for repaired Fig. 1 and Fig. 2
  docs/                 Detailed experiment reports
  data/                 Data notes and external-trace DOI list
```

## What Is Released

- Main expected-risk constrained performance tables.
- Fine-prefix and oracle-clipping baseline diagnostics.
- Component ablations under the expected-risk SLA.
- Topology generalization summaries.
- External public-trace validation summaries.
- DR-CIGMA-R seed-relative excess-risk sweeps.
- Runtime and sequential-window emulation summaries.
- Scripts used to generate and summarize the released evidence.

## Boundary of the Artifact

The released public traces validate the relevance of SNR margin, gateway diversity, and gateway/SF load skew in real LoRaWAN data. They do not contain DR-CIGMA reconfiguration actions, controlled capture windows, or a closed-loop physical deployment of DR-CIGMA. The paper therefore treats public traces as external risk-term validation, while ns-3 replay is used for controlled action-level evaluation.

Large raw replay logs and full ns-3 build directories are not included in this lightweight public repository. The included scripts and result CSVs support table/figure regeneration and audit of the claims reported in the manuscript.

## Quick Start

```bash
python -m pip install -r requirements.txt
python scripts/step56_58_seed_relative_excess_risk.py --help
```

Most released tables can be inspected directly from `results/`. Full replay reproduction requires an ns-3 installation with a LoRaWAN module and the corresponding replay inputs.

## License

Code is released under the MIT License. The generated tables, figures, and documentation are released for academic review and reuse with citation. Third-party public traces remain under their original dataset licenses.
