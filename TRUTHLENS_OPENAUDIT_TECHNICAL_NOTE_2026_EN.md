# TruthLens OpenAudit (v0.1.1): Cross-Sheet Numerical Consistency, OOXML Container Anatomy, and Biophysical Curve-Fit Sensitivity Audit of Publicly Available Source Data

**Author:** Ziqi Xiao — TruthLens OpenAudit Initiative  
**Conflict of Interest:** None — independent unfunded methodological audit.  
**Date:** December 8, 2026  
**Document Type:** Independent Open-Science Technical Note (v0.1.1 Archival Update)  
**Zenodo DOI:** [`https://zenodo.org/records/24943547`](https://zenodo.org/records/24943547) (Concept DOI: [`10.5281/zenodo.24943546`](https://doi.org/10.5281/zenodo.24943546))  
**Built-in Benchmark Case:** `Case 01: 2026-nature-nav16-source-data` (DOI: `10.1038/s41586-026-10661-x`, *Nature* 656, 250–259, 2026)  
**Code Repository:** [https://github.com/Ziqi/truthlens-openaudit](https://github.com/Ziqi/truthlens-openaudit) (`reproduce.py`, Python 3 standard library only, MIT License)  

> **Attribution & Non-Endorsement Notice:** Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.1) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.

---

## Epistemic Scope, Source Transparency, and Neutrality Notice

This technical note reports strictly observable, deterministic, and independently reproducible computations derived exclusively from publicly accessible scientific spreadsheets (`.xlsx`), supplementary PDFs, and public structural biology repositories (RCSB PDB and EBI EMDB).

In **Case 01 (`2026-nature-nav16-source-data`)**, both **Worksheet Set A** (`MOESM6_ESM.xlsx :: Fig1c right` and `MOESM14_ESM.xlsx :: FigED5d`) and **Worksheet Set B** (`MOESM14_ESM.xlsx :: FigED5e middle and right` and `MOESM14_ESM.xlsx :: FigED5f`) are official supplementary `Source Data` worksheets downloaded on the same day (`2026-12-07`) directly from the same published *Nature* article landing page (`10.1038/s41586-026-10661-x`). The labels *Worksheet Set A* and *Worksheet Set B* denote purely positional groupings of co-published attachments and carry no implication of chronological priority or editing sequence.

**No inference regarding author intent, causality, or ethical or regulatory determination is made.** All interpretive and adjudicative authority rests solely with journal editorial offices, independent expert review panels, and relevant institutional committees. All 15 Open-Access control articles in Track B (`OA-CTRL-01` through `OA-CTRL-15`) are strictly anonymized in text and tables to avoid attributing background baseline statistics to uncontested third-party research groups.

---

## Abstract

Routine deposition of figure-level `Source Data` spreadsheets alongside published life-science articles enables automated, quantitative verification of cross-table numerical consistency and downstream biophysical model sensitivity. However, naive automated checks often conflate benign scientific spreadsheet artifacts (such as static value exports without live formulas, non-sequential worksheet identifiers, or trailing decimal rounding) with structurally unusual cell-level discrepancies.

We introduce **`TruthLens OpenAudit (v0.1.1)`**, a zero-dependency two-track spreadsheet and curve-fit sensitivity auditing protocol (independently implementing spreadsheet consistency, DigiCert RFC 3161 timestamping, and Levenberg-Marquardt curve-fit sensitivity, paired with StarShield Forensics v0.4.1 for supplementary PDF container and JPEG 8BIM inspection) and evaluate it across: **(Track A / Case 01)** all 10 publicly released `Source Data` workbooks (28 worksheets; 56,471 numeric cells), 2 supplementary PDFs, and 3 cryo-EM PDB/EMDB depositions associated with *Nature* `10.1038/s41586-026-10661-x`, and **(Track B)** an anonymized open-access background baseline of 15 recent *Nature Communications* articles (24 workbooks; 558 worksheets; 3,138,692 scanned numeric cells of corpus throughput, containing 334 aligned cross-sheet candidate column pairs and 107,208 paired aligned cells; `$0.00` API cost; mean audit runtime `1.27 s/article`).

In **Track A (`Case 01`)**, all 3 structural depositions (`25IH/EMD-80133`, `25II/EMD-80134`, `25IJ/EMD-80135`) match published resolutions `100%`, both supplementary PDFs show zero Photoshop `8BIM` raw-image markers, and 16 aligned cross-sheet dataset pairs match `100.0%` with zero discrepancies. Across five overlapping voltage-dependent activation groups (`G1`–`G5`) drawn from the same article's public `Source Data` attachments downloaded on `2026-12-07`, we observe **61 cell-level numerical discrepancies** (plus 1 boundary asymptote discrepancy at `0 mV` in an inactivation control subset `G6b`). Because these 61 discrepancies cluster within five experimental activation curves rather than arising as independent Bernoulli trials, our **primary inferential test operates at the independent experimental-group level**: **`5/5` activation groups are unidirectional** (closer to `1.0` in Worksheet Set A than in Worksheet Set B; **exact two-sided sign test `p = 0.0625`**, **one-sided `p = 0.03125`**), with descriptive cell-level directional concordance `61/61 (100.0%)` (non-independent). Structurally, `40/61 (65.6%)` are non-prefix interior single-digit insertions preserving `>=3` trailing digits (all with `+1` decimal place in raw OOXML `<v>` literals), `16/61 (26.2%)` are exact integer `1` in Worksheet Set A versus multi-digit floats in Worksheet Set B, and `1/61` is a sign inversion (`+0.4303` vs `-0.4303` at `-35 mV`). Testing adjacent `+-5` rows and columns under both `1e-9` tolerance matching and raw literal exact matching yields **`0 / 45 (0.00%)`** for the 45 non-binary Worksheet Set A values (excluding 16 literal `1` cells) searched in Worksheet Set B, and **`0 / 61 (0.00%)`** in the reverse search of all 61 multi-digit floating-point Worksheet Set B values in Worksheet Set A. Simultaneously, **bidirectional biophysical refitting** strictly over matched replicate columns via Levenberg-Marquardt nonlinear least squares demonstrates that `59/61 (96.7%)` of differing cells reside in the depolarized plateau (`V >= -30 mV`): **four groups (`G1, G3, G4, G5`) exhibit primary $V_{50}$ shifts `<0.8%`** (`G1` double-Boltzmann $\Delta V_{50,2} = +0.34\text{ mV} [0.47\%]$, `G3` $-0.28\text{ mV} [0.75\%]$, `G4` $-0.0004\text{ mV} [0.001\%]$, `G5` $+0.013\text{ mV} [0.02\%]$), whereas **`G2` (`Triple-Mutant 10 nM`, which has 9 unpaired missing cells in Worksheet Set A: `367` vs `376` populated points) shifts by `+0.86 mV (2.92%)`** (reducing to **`-0.0019 mV [0.007%]`** when restricted strictly to the `367` mutually paired non-empty cells). In contrast, residual sum of squares (`SS`), mean squared error (`MSE`), goodness-of-fit $R^2$, and upper-plateau `SEM` change markedly in `G3` (`SS` ratio `15.96x`, `MSE` `0.00980` vs `0.15630`, $R^2$ `0.9414` vs `0.5342`) and `G5` (`SS` ratio `3.55x`, `MSE` `0.00703` vs `0.02497`, $R^2$ `0.9624` vs `0.8842`).

In **Track B**, `46.7% (7/15)` of normal Open-Access articles contain zero live Excel formulas and `80.0% (12/15)` contain non-sequential `sheetId` attributes, empirically confirming that these OOXML properties are benign background characteristics. While uncalibrated `Levenshtein = 1` matching yields `3,387` trailing decimal truncation/rounding hits across Track B, enforcing the calibrated **non-prefix interior single-character insertion (`>=3` preserved trailing digits)** discriminator yields **`0 / 15` OA papers (`95% Rule-of-Three UCB < 20.0%`)**, **`0 / 334` aligned cross-sheet candidate column pairs (`UCB < 0.90%`)**, and **`0 / 107,208` paired aligned numeric cells (`UCB < 2.80e-5`; `0 / 11,270` aligned differing cells)** across `3,138,692` scanned numeric cells of corpus throughput, alongside identical zero counts for cross-sheet sign inversions. Deterministic positive-injection self-testing (`reproduce.py --self-test`) verifies **synthetic positive-injection recall: `100/100 (100.0%)`** for interior single-digit insertions and **`100/100 (100.0%)`** for non-zero sign inversions (`0/100` triggered on synthetic trailing decimal truncations).

---

## 1. Methods and Cryptographic Provenance

### 1.1 Read-Only Collection and DigiCert RFC 3161 Timestamping

All files were retrieved via direct, unauthenticated HTTPS requests to public endpoints without institutional proxies, cookies, or paywall circumvention. Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.1) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.

- **Track A (`Case 01`) Manifest SHA-256:** `c68687580a44715ee8089268b42c2e3b2bf65f6964247066e292882c628fa586`
  - DigiCert Serial: `0x3443A0F4BF2B09CF2C23720CFB85F3AB` | Time: `Dec  7 13:39:45 2026 GMT` | Policy OID: `2.16.840.1.114412.7.1` | Status: `VERIFIED_RFC3161`
- **Track B Anonymized Manifest SHA-256:** `f5ad300a8f4ff4e0d68c764316326a0332988295e16fc826b5ede9712f8303f8`
  - DigiCert Serial: `0x3FB1074B5A2EA269270A922C1E5674AA` | Time: `Dec  7 14:00:38 2026 GMT` | Policy OID: `2.16.840.1.114412.7.1` | Status: `VERIFIED_RFC3161`

Starting in `v0.1.1`, `reproduce.py` enforces the `2026-12-07` sealed SHA-256 digests strictly by default (exiting with status code `1` on any mismatch) unless `--allow-unsealed-inputs` is explicitly supplied, in which case output is tagged `"seal_status": "UNSEALED"`.

### 1.2 Direct OOXML Parsing and Calibrated Edit Taxonomy

`reproduce.py` reads `xl/worksheets/sheet*.xml`, `xl/sharedStrings.xml`, `docProps/core.xml`, and `docProps/app.xml` directly from each `.xlsx` ZIP archive. Numeric cells are compared both as IEEE-754 doubles (`|a - b| > 1e-12`) and via shortest exact round-trip decimal strings (`canon_a`, `canon_b`). Each aligned cross-sheet discrepancy is assigned one mutually exclusive structural category:

1. `SINGLE_CHAR_INSERT_DELETE` (`Levenshtein = 1`, `|len(a) - len(b)| = 1`) — further tested for **non-prefix interior single-character insertion**: neither string is a prefix of the other, and the inserted/deleted digit precedes `>= 3` preserved trailing digits after the decimal point (excluding trailing truncation/rounding such as `450.21` vs `450.2`);
2. `LITERAL_ONE_BOUNDARY` (exact integer `"1"` on one side vs multi-digit float on the other);
3. `SINGLE_CHAR_SUBSTITUTION` (`Levenshtein = 1`, `len(a) = len(b)`);
4. `TWO_CHAR_EDIT` (`Levenshtein = 2`);
5. `SIGN_INVERSION` (`|a + b| < 1e-12`, `|a| > 1e-12`);
6. `LITERAL_ZERO_BOUNDARY` (exact `"0"` vs non-zero float).

### 1.3 Bidirectional Adjacent Row/Column Shift Alignment Test (`1e-9` Tolerance & Raw Literal Exact Match)

To evaluate whether cell-level differences can be accounted for by vertical or horizontal pasting misalignment, we perform directional searches within `+-5` rows (same column) and `+-5` columns (same row) across paired worksheets using **both `1e-9` numeric tolerance matching and raw `<v>` / canonical literal exact matching**:
- **Forward test (Worksheet Set A -> Worksheet Set B):** Excluding the 16 exact integer `1` boundary cells in Worksheet Set A (whose trivial value `1` naturally recurs along saturation plateaus), all **45 non-binary Worksheet Set A values** are searched within `+-5` adjacent rows/columns in Worksheet Set B.
- **Reverse test (Worksheet Set B -> Worksheet Set A):** All **61 multi-digit floating-point Worksheet Set B values** (none of which equals `0` or `1`) are searched within `+-5` adjacent rows/columns in Worksheet Set A.

### 1.4 Bidirectional Biophysical Curve-Fit Sensitivity (Matched Replicate Columns + Strictly Paired Sensitivity)

We implemented a deterministic pure-Python Levenberg-Marquardt unweighted nonlinear least-squares solver (matching GraphPad Prism's default objective) for Single Boltzmann (`Bottom = 0`, `Top = 1`, $G/G_{\max}(V) = [1 + \exp((V_{50}-V)/\text{Slope})]^{-1}$) and Double Boltzmann (`Boltzmann sigmoidal-two sum_0121`). On `G5` (`FigED5f`), our solver yields $V_{50} = -64.6220\text{ mV}$, $\text{Slope} = 4.5842\text{ mV}$, matching the workbook's embedded GraphPad Prism output (`-64.62 mV`, `4.584 mV`) to four significant figures.

In `v0.1.1`, primary curve fits in `reproduce.py` are strictly locked to **matched replicate columns over common voltages** (`matched_replicate_columns_common_voltages`), eliminating residual confounding from unmatched columns (notably in `G6b`, where only 6 of 10 sheet columns are shared across the two blocks). In addition, `reproduce.py` outputs **mean squared error (`MSE`)**, a **strictly paired non-empty cell sensitivity fit** (`fit_strictly_paired_cells`), and the unpruned **full-column auxiliary sensitivity fit** (`fit_full_columns_auxiliary`).

---

## 2. Track A Results (`Case 01: 2026-nature-nav16-source-data`)

### 2.1 Structural Repository Cross-Check and Container Anatomy

All three cryo-EM structures deposited in RCSB PDB and EBI EMDB show `100%` consistency with published nominal resolutions (`25IH / EMD-80133`: `2.8 A`, `203,018` particles; `25II / EMD-80134`: `2.5 A`, `179,486` particles; `25IJ / EMD-80135`: `3.1 A`, `191,257` particles; all deposited `2026-04-06`, released `2026-05-20`).

Binary container inspection (StarShield Forensics v0.4.1 criteria) of `MOESM1_ESM.pdf` and `MOESM2_ESM.pdf` detected **`0` Photoshop `8BIM` markers**. `MOESM1_ESM.pdf` carries `Adobe InDesign 17.4` / `Adobe PDF Library 16.0.7` metadata dated `2026-06-08` (`+05:30` timezone), and `MOESM2_ESM.pdf` carries `Microsoft: Print To PDF` dated `2026-05-12` (`+01:00` timezone), both fully consistent with standard Springer Nature production typesetting and editorial workflows (epistemic tier: `OBSERVED`).

Across all 10 `Source Data` `.xlsx` workbooks (`MOESM5`–`MOESM14`, 28 worksheets, 56,471 numeric cells), `0` live Excel formulas (`calcChain.xml` absent) were present, all created in `Microsoft Macintosh Excel (16.0300)` on `2026-03-03` and last saved on `2026-05-08` or `2026-05-10`. Two workbooks (`MOESM9`, `MOESM14`) contain non-sequential `sheetId` attributes. Track B confirms both characteristics occur routinely in normal published workbooks (`46.7%` and `80.0%`).

### 2.2 Global Cross-Sheet Consistency Inventory and Bidirectional Sensitivity (Table 1)

Exhaustive pairwise column alignment across all 28 worksheets identified **16 cross-sheet pairs with `100.0%` exact numerical agreement (`0` discrepancies)**, including `FigSI5a <-> Fig3e` (87 columns), `FigED5h left <-> right` (54 columns), `Fig1c right <-> FigEd5b` (26 columns), `FigSI5b <-> FigED1c Block-1` (270/270 cells), `Fig1a left <-> Fig 2e left` (18 columns), and `Fig1c left <-> FigED5e left` (9 columns). Zero intra-sheet partial-diff column pairs were detected.

All numerical discrepancies across the 10-workbook corpus are confined to **5 activation dataset pairs (`G1`–`G5`, 61 cells total)** plus **1 boundary asymptote cell (`G6b`, `V = 0 mV`: `0.017977` vs `0`)**:

| Group | Paired Worksheets (Worksheet Set A vs Worksheet Set B, same-day official downloads) | Matched Cols / Paired / Diff | Closer to 1.0 (Set A) | Interior 1-Char (+1 dp) | `+-5` Shift Fwd · Rev (`1e-9` & raw) | Max `\|dMean\|` / `\|dSEM\|` | Matched-Column Boltzmann Midpoint (Set A vs Set B) | Midpoint Shift (`%`) | Per-Cell Mean `dV50` | `R^2` (A vs B) | `MSE` (A vs B) / `SS` Ratio |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: |
| `G1` | WT 30 nM (Fig1c right vs FigED5e) | 14 / 404 / **24** | 24/24 | 12 | 0/15 · 0/24 | 0.0367 / 0.0122 | Double Boltz `V502`: `-71.71` vs `-72.04 mV` | `+0.34 mV (0.47%)` | `-0.0021 mV` | `0.8981` vs `0.8990` | `0.01761` / `0.01745` (`0.99x`) |
| `G2` | Triple-Mutant 10 nM (FigED5d vs FigED5e) | 13 / 367 / **4** | 4/4 | 3 | 0/3 · 0/4 | 0.0453 / 0.0258 | Single Boltz `V50`: `-28.73` vs `-29.60 mV`* | `+0.86 mV (2.92%)`* | `-0.0248 mV` | `0.9650` vs `0.9532` | `0.00647` / `0.00865` (`1.37x`) |
| `G3` | Triple-Mutant 30 nM (FigED5d vs FigED5e) | 14 / 406 / **15** | 15/15 | 13 | 0/14 · 0/15 | 0.5653 / 0.5353 | Single Boltz `V50`: `-36.93` vs `-36.65 mV` | `-0.28 mV (0.75%)` | `-0.5125 mV` | **`0.9414` vs `0.5342`** | **`0.00980` / `0.15630` (`15.96x`)** |
| `G4` | Double-Mutant 30 nM (FigED5d vs FigED5e) | 15 / 435 / **3** | 3/3 | 0 | 0/0 · 0/3 | 0.0216 / 0.0146 | Single Boltz `V50`: `-31.36` vs `-31.36 mV` | `-0.0004 mV (0.001%)` | `+0.0080 mV` | `0.9618` vs `0.9596` | `0.00708` / `0.00760` (`1.07x`) |
| `G5` | Double-Mutant 1 uM (FigED5d vs FigED5f) | 12 / 345 / **15** | 15/15 | 12 | 0/13 · 0/15 | 0.2230 / 0.1618 | Single Boltz `V50`: `-64.61` vs `-64.62 mV` | `+0.0133 mV (0.021%)` | `+0.0030 mV` | **`0.9624` vs `0.8842`** | **`0.00703` / `0.02497` (`3.55x`)** |
| `G6a` | WT Inactivation Block-1 (FigSI5b vs FigED1c) | 10 / 270 / **0** | 0/0 | 0 | 0/0 · 0/0 | 0.0000 / 0.0000 | Single Boltz `V50`: `-56.24` vs `-56.24 mV` | `+0.00 mV (0.00%)` | `+0.0000 mV` | `0.9887` vs `0.9887` | `0.00211` / `0.00211` (`1.00x`) |
| `G6b` | WT Inactivation Block-2 (FigSI5b vs FigED1c) | 6 / 162 / **1** | 1/1 | 0 | 0/1 · 0/0 | 0.0231 / 0.0056 | Single Boltz `V50`: `-57.56` vs `-57.56 mV` | `+0.00 mV (0.00%)` | `+0.0000 mV` | `0.9913` vs `0.9913` | `0.00160` / `0.00160` (`1.00x`) |

*\*Note on `G2` (`Triple-Mutant 10 nM`): On matched replicate columns, Worksheet Set A contains 9 fewer populated cells than Worksheet Set B (`367` vs `376` points), yielding a pooled $V_{50}$ shift of `+0.86 mV (2.92%)` (`MSE` `0.00647` vs `0.00865`, `SS` ratio `1.37x`). When restricted strictly to the `367` mutually non-empty paired cells (`fit_strictly_paired_cells`), $V_{50}$ is `-28.7340` vs `-28.7321 mV` (`-0.0019 mV`, `0.007%`; `R^2` `0.9650` vs `0.9620`; `MSE` `0.00647` vs `0.00716`, `SS` ratio `1.11x`), and mean per-cell $\Delta V_{50} = -0.0248\text{ mV}$. Note on `G6b`: Primary fit uses only the 6 matched replicate columns (`162` paired points, `dV50 = 0.00 mV`, `SS` ratio `1.00x`); the unpruned 10-column auxiliary fit (`270` points, mixing 4 unmatched cells) is retained separately in `repro_summary.json` under `fit_full_columns_auxiliary`.*

**Two-Sided Quantitative Synthesis of Track A (`Case 01`):**

1. **Clustered Group-Level & Cell-Level Pattern Metrics (`G1`–`G5`, 61 cells across 5 activation groups):** Because individual cells within a voltage-activation curve are statistically clustered rather than independent trials, the **primary inferential statistic is the experimental-group sign test**: **`5/5` independent activation groups are unidirectional** toward `1.0` in Worksheet Set A (**exact two-sided sign test `p = 0.0625`**, **one-sided `p = 0.03125`**). At the descriptive cell level (non-independent concordance), `61/61 (100.0%)` differing cells are closer to `1.0` in Worksheet Set A than in Worksheet Set B. Forty cells (`40/61`, `65.6%`) exhibit non-prefix interior single-character insertions (preserving 3–6 trailing digits, every one increasing decimal places by exactly `+1` in Worksheet Set A, e.g., `0.903766` vs `0.9903766`, `1.29636` vs `1.029636`, `0.8309` vs `0.98309`). Sixteen cells (`26.2%`) contain literal integer `1` in Worksheet Set A versus multi-digit floats in Worksheet Set B (including `8.58157`, `2.07174`, `2.17046`). Two cells show single-character substitution (`1.094318` vs `1.014318`; `1.135062` vs `1.035062`), two show two-character edits (`1.159872` vs `1.0259872`; `2.68338` vs `0.968338`), and one shows exact sign inversion at `-35 mV` (`BY50: +0.4303` vs `X83: -0.4303`). Adjacent `+-5` row/column shift matching (`1e-9` tolerance matching and raw literal exact matching) is **`0 / 45 (0.00%)`** in the forward non-binary search (excluding 16 exact integer `1` boundary cells) and **`0 / 61 (0.00%)`** in the reverse search of all 61 multi-digit floating-point Worksheet Set B values in Worksheet Set A.
2. **Biophysical Sensitivity Metrics (`G1`–`G5`):** `59/61 (96.7%)` of discrepancies occur in the depolarized plateau (`V >= -30 mV`; the two exceptions are `G3 BY50/X83` at `-35 mV` and `G5 EQ16/AK59` at `-40 mV`). Across matched replicate columns, **4 groups (`G1, G3, G4, G5`) shift $V_{50}$ by `<0.8%`** (`0.0004–0.34 mV`), while **`G2` (`Triple-Mutant 10 nM`, `367` vs `376` populated points) shifts by `+0.86 mV (2.92%)`** (`-0.0019 mV [0.007%]` on the `367` strictly paired cells). Conversely, upper-plateau dispersion, error bars (`SEM`), residual sum of squares (`SS`), mean squared error (`MSE`), and goodness-of-fit ($R^2$) change markedly in `G3` (`SS` ratio `15.96x`, `MSE` `0.00980` vs `0.15630`, $R^2$ `0.9414` vs `0.5342`, max `|dSEM| = 0.5353`, single-cell `BY/X` $V_{50}$ shift `7.57 mV`) and `G5` (`SS` ratio `3.55x`, `MSE` `0.00703` vs `0.02497`, $R^2$ `0.9624` vs `0.8842`, max `|dSEM| = 0.1618`).

---

## 3. Track B Results: 15-Paper Anonymized Open-Access Calibration Baseline (Table 2)

Using the free Europe PMC REST API and public Springer Nature Open-Access `Source Data` endpoints (`$0.00` API cost), we audited 15 recent multi-sheet *Nature Communications* Open-Access articles (`OA-CTRL-01` through `OA-CTRL-15`; **24 workbooks, 558 worksheets, 3,138,692 scanned numeric cells of corpus throughput; 334 aligned cross-sheet candidate column pairs and 107,208 paired aligned cells**; total CPU runtime `19.05 s`, mean `1.27 s/article`). All 15 SHA-256 prefixes below are programmatically extracted from the DigiCert RFC 3161 sealed `provenance/track_b_anon_manifest.json`:

| Control ID | Sealed SHA-256 Prefix (`provenance/track_b_anon_manifest.json`) | Sheets | Numeric Cells (Throughput) | Live Formulas | Non-Seq `sheetId` | Exact Aligned Cols | Partial-Diff Cols / Cells | Raw `Lev=1` Hits | Calibrated Interior 1-Char (`>=3` tail) | Sign Inversion | Runtime (ms) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `OA-CTRL-01` | `ce32bef2861e` | 15 | 73,346 | 12,701 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 426.0 |
| `OA-CTRL-02` | `fc353cce945e` | 31 | 494,172 | 20 | Yes | 0 | 1 / 42 | 0 | **0** | 0 | 2487.1 |
| `OA-CTRL-03` | `fe06774ab60e` | 3 | 6,720 | 0 | No | 0 | 0 / 0 | 0 | **0** | 0 | 52.3 |
| `OA-CTRL-04` | `88946638bd9c` | 33 | 153,240 | 20,881 | No | 3 | 4 / 4 | 0 | **0** | 0 | 2668.1 |
| `OA-CTRL-05` | `8e41d24493ef` | 34 | 135,890 | 12 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 502.7 |
| `OA-CTRL-06` | `f85b7d7ac57a` | 96 | 108,325 | 7 | Yes | 40 | 0 / 0 | 0 | **0** | 0 | 772.1 |
| `OA-CTRL-07` | `fccd41b6f734` | 162 | 97,932 | 22 | Yes | 82 | 21 / 119 | 3 | **0** | 0 | 578.5 |
| `OA-CTRL-08` | `af32b982bc66` | 70 | 501,381 | 0 | Yes | 47 | 55 / 6,746 | 20 | **0** | 0 | 2271.7 |
| `OA-CTRL-09` | `fd5cde32ea22` | 3 | 813 | 0 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 16.0 |
| `OA-CTRL-10` | `63d68bebe948` | 22 | 826,797 | 0 | Yes | 41 | 3 / 60 | 0 | **0** | 0 | 4216.9 |
| `OA-CTRL-11` | `051f4e706808` | 22 | 693,996 | 267 | Yes | 0 | 3 / 4,250 | 3,360 | **0** | 0 | 4651.0 |
| `OA-CTRL-12` | `b6d7c14cf462` | 16 | 532 | 0 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 15.6 |
| `OA-CTRL-13` | `55fc349ac85e` | 8 | 340 | 0 | Yes | 1 | 0 / 0 | 0 | **0** | 0 | 8.1 |
| `OA-CTRL-14` | `f7fbf64c2573` | 10 | 32,303 | 669 | Yes | 3 | 6 / 45 | 4 | **0** | 0 | 325.0 |
| `OA-CTRL-15` | `29d45bf3710c` | 33 | 12,905 | 0 | No | 20 | 4 / 4 | 0 | **0** | 0 | 60.1 |
| **Total** | **15 OA Papers (`0/15` UCB `<20.0%`)** | **558** | **3,138,692** | **34,579** | **12/15 (80%)** | **237** | **97 / 11,270** | **3,387** | **0 (`0/334` pairs; `0/107,208` paired)** | **0** | **Mean 1,270 ms** |

### Empirical Calibration Insights & Multi-Level Rule-of-Three Bounds

1. **Elimination of Structural False Alarms:** Nearly half (`46.7%`, `7/15`) of normal Open-Access articles publish static zero-formula `.xlsx` files, and `80.0%` (`12/15`) have non-sequential `sheetId` values. Treating either feature as an anomaly signal would generate unacceptable false-alarm rates.
2. **Elimination of Trailing-Rounding Noise, Clustered Rule-of-Three Bounds & Synthetic Sensitivity:** Inspection of all `3,387` raw `Levenshtein = 1` hits in Track B (`OA-CTRL-07/08/11/14`) showed `100%` were benign trailing decimal truncations (e.g., `450.21` vs `450.2` in a wavelength axis, `1.57` vs `1.5`, `0.82` vs `0.8`). Because cells within spreadsheets are clustered and not all scanned cells belong to aligned cross-sheet pairs, we report calibrated zero-hit Rule-of-Three 95% upper confidence bounds at three explicit denominator levels (distinguishing `3,138,692` strictly as corpus scanning throughput):
   - **Independent paper level (primary clustered unit):** **`0 / 15` papers (`95% Rule-of-Three UCB < 20.0%`)**;
   - **Aligned cross-sheet candidate column-pair level:** **`0 / 334` aligned column pairs (`237` exact + `97` partial-diff; `95% UCB < 0.90%`)**;
   - **Paired aligned numeric cell level:** **`0 / 107,208` paired aligned cells (`95% UCB < 2.80e-5`; `0 / 11,270` aligned differing cells)** — while retaining `40/40 (100%)` of Case 01's interior single-character discrepancies and `1/1` sign inversion.
   - Deterministic positive-injection validation (`reproduce.py --self-test`, seed `20261207`) confirms **synthetic positive-injection recall: `100/100 (100.0%)`** for interior single-digit insertions and **`100/100 (100.0%)`** for non-zero sign inversions (`0/100` triggered on synthetic trailing decimal truncations).

---

## 4. Limitations and Independent Reproduction

Public `Source Data` spreadsheets do not contain primary electrophysiological acquisition files (e.g., `.abf` or `.dat` raw current traces) or laboratory versioning logs. Accordingly, spreadsheet-level auditing can precisely characterize observable numerical patterns and downstream model sensitivity, but cannot establish how or why specific spreadsheets diverged across worksheet sets.

Any reader can independently verify every metric in `Case 01` in under 10 seconds using standard Python 3 without installing third-party libraries:

```bash
python3 reproduce.py --self-test
python3 reproduce.py --out-dir ./repro_out
```

All 10 official `Source Data` SHA-256 digests are enforced automatically against the `2026-12-07` DigiCert RFC 3161 sealed snapshot (`seal_status = VERIFIED_20261207_SEAL`; hard failure exit code `1` on mismatch unless `--allow-unsealed-inputs` is passed), ensuring transparent detection if publisher attachments are subsequently updated or corrected.
