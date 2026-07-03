# DR-CIGMA Submission Single-Column Fix Report

## Scope

This revision addresses the six pre-submission risks identified before conversion to the review manuscript format. The main manuscript is now compiled with the ACM single-column review style:

```latex
\documentclass[manuscript,review,nonacm]{acmart}
```

## Fixes Completed

1. **Artifact statement made concrete.**  
   The reproducibility section now states that an anonymized supplementary artifact package is provided, instead of using the weak phrase "can be packaged". The manuscript also states that the anonymous review URL should be inserted after repository/archive finalization.

2. **Budget-normalized baseline suffix clarified.**  
   The previous `FADR-B` and `EXPLoRa-C-B` wording has been replaced by `FADR-Budget` and `EXPLoRa-C-Budget`. The experiment setup explicitly defines `Budget` as a 10% action-budget-normalized variant.

3. **Proxy definitions expanded.**  
   The method section now gives implementation-level definitions for `C_{g,s}`, `V_{g,s}`, and `B_{d,g}`. These definitions tie the proxy terms to gateway receptions, SF assignments, airtime, RSSI/SNR margins, SF sensitivity, and capture-margin settings.

4. **ns-3 replay pipeline clarified.**  
   The experiment setup now states that every method is exported into the same ns-3 LoRaWAN replay pipeline, using identical device positions, traffic windows, gateway placement, interference matrix, and random seeds.

5. **Looser-risk boundary quantified.**  
   The risk discussion now includes a short numeric summary: under a looser per-seed check, DR-CIGMA falls to a 0--10% chance-style violation rate, whereas aggressive baselines remain in the 10--50% range in several settings.

6. **Hidden appendix separated.**  
   The hidden appendix/biography material has been removed from the main TeX source and moved into `supplementary_material.tex`. The main manuscript no longer contains hidden `\iffalse...\fi` appendix blocks.

## Build Outputs

- Main manuscript: `DR_CIGMA_TOSN_submission_single_column.pdf`
- Supplementary material: `DR_CIGMA_TOSN_supplementary_material.pdf`
- Main source: `DR_CIGMA_TOSN_submission_single_column.tex`
- Clean LaTeX package directory: `DR_CIGMA_TOSN_submission_single_column_clean_package`
- Clean LaTeX package zip: `DR_CIGMA_TOSN_submission_single_column_clean_package.zip`

## Compile Check

Both main manuscript and supplementary material compile successfully with TeX Live 2026 using `latexmk`.

No undefined references, citation warnings, or overfull boxes are reported by the final log checks. Remaining messages are normal underfull box warnings caused by manuscript-mode line breaking and narrow tables.
