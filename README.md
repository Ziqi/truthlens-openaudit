# TruthLens OpenAudit (v0.1.1) (`truthlens-openaudit`)

[![Zenodo Record](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://zenodo.org/records/24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B_stdlib_only-334155.svg)](reproduce.py)

## First-Principles Summary in 3 Steps ($X \rightarrow P(X) \rightarrow f(X)$)

![First-Principles 3-Step Visual Summary](figures/fig_first_principles_en.png)

1. **Step 1 — Raw Byte Anatomy ($X$):** Across all 10 official *Nature* `Source Data` workbooks (`10.1038/s41586-026-10661-x`, 56,471 numeric cells), 3/3 cryo-EM PDB/EMDB depositions and 16 cross-sheet datasets match **100%** (0 PDF `8BIM` markers). Discrepancies cluster in 5 activation curves (**61 cells**): **5/5 curves (61/61 cells) shift unidirectionally** closer to `1.0` in Worksheet Set A (exact group-level two-sided sign test `p = 0.0625`), **40/61 (65.6%) are non-prefix interior `+1`-digit insertions** preserving `>=3` identical trailing digits (e.g., `0.903766` vs `0.9903766`; `1.29636` vs `1.029636`), and adjacent `+-5` row/column shift search matches **`0/45` forward & `0/61` reverse (`0%`)**.
2. **Step 2 — Natural Baseline ($P(X)$):** Across **15 anonymized Open-Access *Nature Communications* control papers** (3,138,692 scanned numeric cells; 334 aligned cross-sheet column pairs; 107,208 paired aligned cells), zero formulas (`46.7%`), `sheetId` gaps (`80.0%`), and trailing decimal rounding (`3,387` cells) are routine—whereas **non-prefix interior `+1`-digit insertions (`>=3` preserved tail digits) occur in `0 / 15` papers (`0 / 334` pairs; `0 / 107,208` paired cells; `95% Rule-of-Three UCB < 2.80e-5`)**, with **`100/100 (100.0%)`** synthetic positive-injection self-test recall (`reproduce.py --self-test`).
3. **Step 3 — Biophysical Equation Mapping ($f(X)$):** Because **59/61 (96.7%)** discrepancies reside in the high-voltage saturation plateau (`V >= -30 mV`), matched-column Levenberg-Marquardt Boltzmann refits show **core half-activation midpoints ($V_{50}$) hold firm (`< 0.8%` shift in 4/5 groups**; `G2` shifts `+0.86 mV [2.92%]` with 9 missing cells, `-0.0019 mV` on strictly paired cells), while **upper-plateau residual sum of squares (`SS`) shifts by `15.96x` in `G3`** ($R^2$: `0.5342` vs `0.9414`, `max |dSEM| = 0.5353`) and **`3.55x` in `G5`**.

**Author:** Ziqi Xiao — TruthLens OpenAudit Initiative  
**Conflict of Interest:** None — independent unfunded methodological audit.  
**Public Repository:** [https://github.com/Ziqi/truthlens-openaudit](https://github.com/Ziqi/truthlens-openaudit)  
**Zenodo Archival DOI:** [`https://zenodo.org/records/24943547`](https://zenodo.org/records/24943547) (Concept DOI: [`10.5281/zenodo.24943546`](https://doi.org/10.5281/zenodo.24943546))  
**Built-in Benchmark Case:** `Case 01: 2026-nature-nav16-source-data` (DOI: `10.1038/s41586-026-10661-x`)  
**License:** MIT License  

> **Attribution & Non-Endorsement Notice:** Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.1) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.

---

## Epistemic Scope & Neutrality Statement

`TruthLens OpenAudit (v0.1.1)` provides a zero-dependency Python 3 auditing framework for inspecting publicly distributed scientific spreadsheets (OOXML `.xlsx`) and biophysical curve-fitting parameter sensitivity, paired with StarShield Forensics v0.4.1 for supplementary PDF container and JPEG 8BIM inspection.

All metrics reported by this software are strictly **observable, deterministic, and independently reproducible**. In built-in **Case 01 (`2026-nature-nav16-source-data`)**, both **Worksheet Set A** (`MOESM6 Fig1c right` / `MOESM14 FigED5d`) and **Worksheet Set B** (`MOESM14 FigED5e middle and right` / `MOESM14 FigED5f`) are official supplementary `Source Data` sheets downloaded on the same day (`2026-12-07`) directly from the same published *Nature* article landing page (`10.1038/s41586-026-10661-x`).

**No inference regarding author intent, causality, or ethical or regulatory determination is made.** Interpretive and adjudicative authority rests solely with journal editorial offices, independent expert review panels, and relevant institutional committees.

## Zero Copyright Redistribution & Sealed Provenance Policy

To strictly respect publisher copyrights, **no publisher `.xlsx` workbooks or `.pdf` files are bundled in this repository**. Running `reproduce.py` fetches publicly accessible files directly from official publisher and structural-repository endpoints (Springer Nature public media URLs, RCSB PDB, EBI EMDB, and optionally Europe PMC Open Access), verifies SHA-256 digests against the `2026-12-07` DigiCert RFC 3161 sealed snapshot (aborting with exit code `1` on hash mismatch unless `--allow-unsealed-inputs` is explicitly passed, which marks output as `UNSEALED`), and recomputes every table and Boltzmann curve fit locally in seconds.

## Quick Reproduction (Python 3.9+, Standard Library Only)

```bash
# 0. Verify detector sensitivity via built-in synthetic positive-injection self-test (100/100 recall)
python3 reproduce.py --self-test

# 1. Reproduce Case 01 (strictly enforces 2026-12-07 DigiCert RFC 3161 SHA-256 seal by default)
python3 reproduce.py --out-dir ./repro_out

# 2. If publisher files are later updated, inspect with explicit UNSEALED marker:
python3 reproduce.py --out-dir ./repro_out --allow-unsealed-inputs

# 3. Optional: Sample a fresh live Open-Access Nature Communications baseline (15 papers, $0 API cost)
python3 reproduce.py --out-dir ./repro_out --oa-baseline 15
```

## Key Reproduced Results (v0.1.1 — Matched-Column Fits & Clustered Statistics)

- **Synthetic Positive-Injection Sensitivity Self-Test (`--self-test`, seed `20261207`):** Synthetic positive-injection recall **`100/100 (100.0%)`** for interior single-digit insertions (`>=3` preserved trailing digits) and **`100/100 (100.0%)`** for non-zero sign inversions, with **`0/100`** triggered on synthetic trailing decimal truncations.

| Objective Metric | Case 01 (`10.1038/s41586-026-10661-x`) | Track B (15 Anonymized OA Controls, `OA-CTRL-01..15`) |
| :--- | :--- | :--- |
| Corpus throughput | 10 workbooks · 28 sheets · **56,471** numeric cells | 24 workbooks · 558 sheets · **3,138,692** scanned numeric cells (throughput) |
| Zero-formula workbooks | 10/10 workbooks (0 live formulas) | **7/15 papers (46.7%)** — benign export baseline |
| Non-sequential `sheetId` | 2/10 workbooks (`MOESM9`, `MOESM14`) | **12/15 papers (80.0%)** — benign editing baseline |
| Cross-sheet aligned column pairs | 16 exact pairs (0 diffs) + 5 activation pairs (`G1`–`G5`) + `G6b` | **334** aligned cross-sheet pairs (`237` exact + `97` partial-diff; **107,208** paired aligned cells; **11,270** aligned diff cells) |
| Calibrated non-prefix interior single-char insertion (`>=3` trailing digits) | **40** cells (all `+1` decimal place) | **0/15 papers** (`95% Rule-of-Three UCB < 20.0%`); **0/334 aligned column pairs** (`UCB < 0.90%`); **0/107,208 paired aligned cells** (`UCB < 2.80e-5`) |
| Cross-sheet sign inversion | **1** cell (`V = -35 mV`, `+0.4303` vs `-0.4303`) | **0/15 papers** (`UCB < 20.0%`); **0/334 aligned column pairs** (`UCB < 0.90%`); **0/107,208 paired aligned cells** (`UCB < 2.80e-5`) |
| Directional proximity to `1.0` (`G1`–`G5`) | **Primary group-level test: 5/5 activation groups unidirectional** (exact two-sided sign test **`p = 0.0625`**, one-sided **`p = 0.03125`**); descriptive cell-level concordance `61/61 (100.0%)` (non-independent due to within-group clustering) | No directional cluster observed |
| Adjacent `+-5` row/column shift match (`1e-9` tolerance & raw literal exact) | Forward non-binary Worksheet Set A -> B: **0 / 45 (0.00%)** (excluding 16 literal `1` cells); Reverse all Worksheet Set B -> A: **0 / 61 (0.00%)** | 2,213 / 11,270 (19.64%) |
| Biophysical Boltzmann $V_{50}$ sensitivity (matched replicate columns + MSE) | 59/61 at `V >= -30 mV`; **4 groups (`G1, G3, G4, G5`) shift `<0.8%`** (`G1` `+0.34 mV [0.47%]`, `G3` `-0.28 mV [0.75%]`, `G4` `-0.0004 mV`, `G5` `+0.013 mV [0.02%]`), while **`G2` (`Triple-Mutant 10 nM`, `367` vs `376` points due to 9 unpaired missing cells in Set A) shifts `+0.86 mV (2.92%)`** (reducing to `-0.0019 mV [0.007%]` on the 367 strictly paired cells); residual `SS` ratio up to **15.96x** (`G3`, MSE `0.00980` vs `0.15630`) & **3.55x** (`G5`, MSE `0.00703` vs `0.02497`) | N/A |
| Structural PDB / EMDB cross-check | 3/3 entries (`25IH/EMD-80133`, `25II/EMD-80134`, `25IJ/EMD-80135`) **100% consistent** | N/A |

## Repository Contents

- `reproduce.py` — Zero-dependency Python 3 reproduction engine (`v0.1.1`, strict SHA-256 seal enforcement by default, matched-column & strictly-paired Boltzmann fits with MSE, optional live OA baseline)
- `TRUTHLENS_OPENAUDIT_TECHNICAL_NOTE_2026_EN.md` — Full English Technical Note (`v0.1.1`) with programmatically verified Track B SHA-256 table
- `TruthLens_OpenAudit_Technical_Note_2026_EN.pdf` — Formatted PDF rendering of the English Technical Note (`v0.1.1`)
- `TRUTHLENS_OPENAUDIT_TECHNICAL_NOTE_2026_ZH.md` — Concise Chinese executive guide paired with the English Technical Note
- `PUBPEER_SUBMISSION_EN.md` — Concise quantitative technical comment formatted for PubPeer
- `X_TWITTER_THREAD_EN.md` — 8-post objective data-visualization thread for X / Bluesky
- `figures/fig_first_principles_en.png` & `figures/fig_first_principles_zh.png` — High-resolution `2400x1350` First-Principles 3-step summary cards (EN & ZH)
- `figures/fig1_boltzmann_refit_3panel.png` — High-resolution 3-panel Boltzmann refit sensitivity figure (`G1`, `G3`, `G5`)
- `figures/fig2_track_a_vs_track_b_calibration.png` — High-resolution Case 01 vs Track B OA baseline calibration figure
- `provenance/` — Immutable `2026-12-07` DigiCert RFC 3161 timestamp tokens (`.tsr`), manifests, and verification receipts
- `CITATION.cff` & `.zenodo.json` — Archival citation metadata
- `LICENSE` — MIT License

## Third-Party Control Anonymization

No identifying DOIs, author names, or institutional metadata for the 15 uncontested Open-Access control papers (`OA-CTRL-01..15`) are included in this repository. Every SHA-256 prefix in Table 2 matches `provenance/track_b_anon_manifest.json` byte-for-byte. Anyone may sample a fresh independent OA control cohort via `--oa-baseline 15`.

## Open-Science Initiative & Citation

- **Citable Technical Note (`DOI: 10.5281/zenodo.24943547`):** Ziqi Xiao (2026). *TruthLens OpenAudit: Cross-Sheet Numerical Consistency, OOXML Container Anatomy, and Biophysical Curve-Fit Sensitivity Audit of Publicly Available Source Data*. Zenodo. [https://zenodo.org/records/24943547](https://zenodo.org/records/24943547)
- **Open-Science Lab Index:** Maintained as an independent open-science methodological benchmark at [MatrixStone Labs](https://matrixstone.xcore.bot) (`Conflict of Interest: None — independent unfunded methodological audit`).
