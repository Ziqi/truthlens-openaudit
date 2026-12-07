# TruthLens OpenAudit (v0.1.0) (`truthlens-openaudit`)

[![DOI](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://doi.org/10.5281/zenodo.24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B_stdlib_only-334155.svg)](reproduce.py)

**Author:** Ziqi Xiao — TruthLens OpenAudit Initiative  
**Conflict of Interest:** None — independent unfunded methodological audit.  
**Public Repository:** `https://github.com/Ziqi/truthlens-openaudit`  
**Zenodo Technical Note DOI:** [`10.5281/zenodo.24943547`](https://doi.org/10.5281/zenodo.24943547) (Concept DOI: `10.5281/zenodo.24943546`)  
**Built-in Benchmark Case:** `Case 01: 2026-nature-nav16-source-data` (DOI: `10.1038/s41586-026-10661-x`)  
**License:** MIT License  

> **Attribution & Non-Endorsement Notice:** Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.0) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.

---

## Epistemic Scope & Neutrality Statement

`TruthLens OpenAudit (v0.1.0)` provides a zero-dependency Python 3 auditing framework for inspecting publicly distributed scientific spreadsheets (OOXML `.xlsx`) and biophysical curve-fitting parameter sensitivity, paired with StarShield Forensics v0.4.1 for supplementary PDF container and JPEG 8BIM inspection.

All metrics reported by this software are strictly **observable, deterministic, and independently reproducible**. In built-in **Case 01 (`2026-nature-nav16-source-data`)**, both Version A (`MOESM6 Fig1c right` / `MOESM14 FigED5d`) and Version B (`MOESM14 FigED5e middle and right` / `MOESM14 FigED5f`) are official supplementary `Source Data` sheets downloaded on the same day (`2026-12-07`) directly from the same published *Nature* article landing page (`10.1038/s41586-026-10661-x`).

**No inference regarding author intent, causality, or ethical or regulatory determination is made.** Interpretive and adjudicative authority rests solely with journal editorial offices, independent expert review panels, and relevant institutional committees.

## Zero Copyright Redistribution Policy

To strictly respect publisher copyrights, **no publisher `.xlsx` workbooks or `.pdf` files are bundled in this repository**. Running `reproduce.py` fetches publicly accessible files directly from official publisher and public structural-repository endpoints (Springer Nature public media URLs, RCSB PDB, EBI EMDB, and optionally Europe PMC Open Access), verifies SHA-256 digests against the 2026-12-07 DigiCert RFC 3161 sealed snapshot, and recomputes every table and Boltzmann curve fit locally in seconds.

## Quick Reproduction (Python 3.9+, Standard Library Only)

```bash
# 0. Verify detector sensitivity via built-in synthetic positive-injection self-test (100/100 recall)
python3 reproduce.py --self-test

# 1. Reproduce Case 01 (2026-nature-nav16-source-data + PDB/EMDB cross-check; also runs self-test)
python3 reproduce.py --out-dir ./repro_out

# 2. Optional: Sample a fresh live Open-Access Nature Communications baseline (15 papers, $0 API cost)
python3 reproduce.py --out-dir ./repro_out --oa-baseline 15
```

## Key Reproduced Results (2026-12-07 Verified Snapshot)

- **Synthetic Positive-Injection Sensitivity Self-Test (`--self-test`, seed `20261207`):** Synthetic positive-injection recall **`100/100 (100.0%)`** for interior single-digit insertions (`>=3` preserved trailing digits) and **`100/100 (100.0%)`** for non-zero sign inversions, with **`0/100`** triggered on synthetic trailing decimal truncations.

| Objective Metric | Case 01 (`10.1038/s41586-026-10661-x`) | Track B (15 Anonymized OA Controls, `OA-CTRL-01..15`) |
| :--- | :--- | :--- |
| Scope | 10 workbooks · 28 sheets · **56,471** numeric cells | 24 workbooks · 558 sheets · **3,138,692** numeric cells |
| Zero-formula workbooks | 10/10 workbooks (0 live formulas) | **7/15 papers (46.7%)** — benign export baseline |
| Non-sequential `sheetId` | 2/10 workbooks (`MOESM9`, `MOESM14`) | **12/15 papers (80.0%)** — benign editing baseline |
| Cross-sheet 100% exact pairs | 16 worksheet pairs (0 diffs) | 237 aligned columns (0 diffs) |
| Calibrated non-prefix interior single-char insertion (`>=3` trailing digits) | **40 / 56,471 cells** (all `+1` decimal place) | **0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three UCB < 9.6e-7)** |
| Cross-sheet sign inversion | **1 cell** (`V = -35 mV`, `+0.4303` vs `-0.4303`) | **0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three UCB < 9.6e-7)** |
| Directional proximity to `1.0` (`G1`–`G5`) | **61 / 61 (100.0%)** (`two-sided binomial p = 8.674e-19`, **5/5 activation groups unidirectional**, noting within-group cell clustering) | No directional cluster observed |
| Adjacent `+-5` row/column shift match | Forward non-binary Version A -> B: **0 / 45 (0.00%)** (excluding 16 literal `1` cells); Reverse all Version B -> A: **0 / 61 (0.00%)** | 2,213 / 11,270 (19.64%) |
| Biophysical Boltzmann $V_{50}$ sensitivity | 59/61 at `V >= -30 mV`; primary $V_{50}$ shift `<0.8%` (`G1`: `+0.34 mV`; `G4`: `-0.0004 mV`; `G5`: `+0.013 mV`); residual `SS` ratio up to **15.96x** (`G3`) & **3.55x** (`G5`) | N/A |
| Structural PDB / EMDB cross-check | 3/3 entries (`25IH/EMD-80133`, `25II/EMD-80134`, `25IJ/EMD-80135`) **100% consistent** | N/A |

## Repository Contents

- `reproduce.py` — Zero-dependency Python 3 reproduction engine (`Case 01` + optional live OA baseline)
- `TruthLens_OpenAudit_Technical_Note_2026_EN.pdf` — Typeset 5-page English Technical Note archived on CERN Zenodo
- `TRUTHLENS_OPENAUDIT_TECHNICAL_NOTE_2026_EN.md` — Markdown source of the English Technical Note
- `TRUTHLENS_OPENAUDIT_TECHNICAL_NOTE_2026_ZH.md` — Concise Chinese executive guide paired with the English Technical Note
- `PUBPEER_SUBMISSION_EN.md` — Concise quantitative technical comment formatted for PubPeer
- `X_TWITTER_THREAD_EN.md` — 8-post objective data-visualization thread for X / Bluesky
- `figures/fig1_boltzmann_refit_3panel.png` — High-resolution 3-panel Boltzmann refit sensitivity figure (`G1`, `G3`, `G5`)
- `figures/fig2_track_a_vs_track_b_calibration.png` — High-resolution Case 01 vs 3.14M-cell OA baseline calibration figure
- `LICENSE` — MIT License

## Third-Party Control Anonymization

No identifying DOIs, author names, or institutional metadata for the 15 uncontested Open-Access control papers (`OA-CTRL-01..15`) are included in this repository. Anyone may sample a fresh independent OA control cohort via `--oa-baseline 15`.

## Open-Science Initiative & Citation

- **Citable Preprint / Technical Note:** Ziqi Xiao (2026). *TruthLens OpenAudit (v0.1.0): Cross-Sheet Numerical Consistency, OOXML Container Anatomy, and Biophysical Curve-Fit Sensitivity Audit of Publicly Available Source Data*. Zenodo. [https://doi.org/10.5281/zenodo.24943547](https://doi.org/10.5281/zenodo.24943547)
- **Open-Science Lab Index:** Maintained as an independent open-science methodological benchmark at [MatrixStone Labs](https://matrixstone.xcore.bot) (`Conflict of Interest: None — independent unfunded methodological audit`).
