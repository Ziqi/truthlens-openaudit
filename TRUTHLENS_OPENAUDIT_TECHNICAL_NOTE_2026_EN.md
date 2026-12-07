# TruthLens OpenAudit (v0.1.0): Cross-Sheet Numerical Consistency, OOXML Container Anatomy, and Biophysical Curve-Fit Sensitivity Audit of Publicly Available Source Data

**Author:** Ziqi Xiao — TruthLens OpenAudit Initiative  
**Conflict of Interest:** None — independent unfunded methodological audit.  
**Date:** December 7, 2026  
**Document Type:** Independent Open-Science Technical Note  
**Zenodo DOI:** `10.5281/zenodo.24943547` (https://doi.org/10.5281/zenodo.24943547; Concept DOI: `10.5281/zenodo.24943546`)  
**Built-in Benchmark Case:** `Case 01: 2026-nature-nav16-source-data` (DOI: `10.1038/s41586-026-10661-x`, *Nature* 656, 250–259, 2026)  
**Code Repository:** `github.com/Ziqi/truthlens-openaudit` (`reproduce.py`, Python 3 standard library only, MIT License)  

> **Attribution & Non-Endorsement Notice:** Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.0) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.

---

## Epistemic Scope, Source Transparency, and Neutrality Notice

This technical note reports strictly observable, deterministic, and independently reproducible computations derived exclusively from publicly accessible scientific spreadsheets (`.xlsx`), supplementary PDFs, and public structural biology repositories (RCSB PDB and EBI EMDB).

In **Case 01 (`2026-nature-nav16-source-data`)**, both **Version A** (`MOESM6_ESM.xlsx :: Fig1c right` and `MOESM14_ESM.xlsx :: FigED5d`) and **Version B** (`MOESM14_ESM.xlsx :: FigED5e middle and right` and `MOESM14_ESM.xlsx :: FigED5f`) are official supplementary `Source Data` worksheets downloaded on the same day (`2026-12-07`) directly from the same published *Nature* article landing page (`10.1038/s41586-026-10661-x`).

**No inference regarding author intent, causality, or ethical or regulatory determination is made.** All interpretive and adjudicative authority rests solely with journal editorial offices, independent expert review panels, and relevant institutional committees. All 15 Open-Access control articles in Track B (`OA-CTRL-01` through `OA-CTRL-15`) are strictly anonymized in text and tables to avoid attributing background baseline statistics to uncontested third-party research groups.

---

## Abstract

Routine deposition of figure-level `Source Data` spreadsheets alongside published life-science articles enables automated, quantitative verification of cross-table numerical consistency and downstream biophysical model sensitivity. However, naive automated checks often conflate benign scientific spreadsheet artifacts (such as static value exports without live formulas, non-sequential worksheet identifiers, or trailing decimal rounding) with structurally unusual cell-level discrepancies.

We introduce **`TruthLens OpenAudit (v0.1.0)`**, a zero-dependency two-track spreadsheet and curve-fit sensitivity auditing protocol (independently implementing spreadsheet consistency, DigiCert RFC 3161 timestamping, and Levenberg-Marquardt curve-fit sensitivity, paired with StarShield Forensics v0.4.1 for supplementary PDF container and JPEG 8BIM inspection) and evaluate it across: **(Track A / Case 01)** all 10 publicly released `Source Data` workbooks (28 worksheets; 56,471 numeric cells), 2 supplementary PDFs, and 3 cryo-EM PDB/EMDB depositions associated with *Nature* `10.1038/s41586-026-10661-x`, and **(Track B)** an anonymized open-access background baseline of 15 recent *Nature Communications* articles (24 workbooks; 558 worksheets; 3,138,692 numeric cells; `$0.00` API cost; mean audit runtime `1.27 s/article`).

In **Track A (`Case 01`)**, all 3 structural depositions (`25IH/EMD-80133`, `25II/EMD-80134`, `25IJ/EMD-80135`) match published resolutions `100%`, both supplementary PDFs show zero Photoshop `8BIM` raw-image markers, and 16 aligned cross-sheet dataset pairs match `100.0%` with zero discrepancies. Across five overlapping voltage-dependent activation groups (`G1`–`G5`) drawn from the same article's public `Source Data` attachments downloaded on `2026-12-07`, we observe **61 cell-level numerical discrepancies** (plus 1 boundary asymptote discrepancy at `0 mV` in an inactivation control subset `G6b`). All `61/61` discrepancies in `G1`–`G5` are strictly closer to `1.0` in Version A than in Version B (`two-sided binomial p = 8.674e-19`; `5/5 activation groups unidirectional`, noting within-group cell clustering); `40/61 (65.6%)` are non-prefix interior single-digit insertions preserving `>=3` trailing digits (all with `+1` decimal place in raw OOXML `<v>` literals), `16/61 (26.2%)` are exact integer `1` in Version A versus multi-digit floats in Version B, and `1/61` is a sign inversion (`+0.4303` vs `-0.4303` at `-35 mV`). Testing adjacent `+-5` rows and columns yields **`0 / 45 (0.00%)`** matches for the 45 non-binary Version A values (excluding 16 literal `1` cells) searched in Version B, and **`0 / 61 (0.00%)`** matches in the reverse search of all 61 multi-digit floating-point Version B values in Version A. Simultaneously, **bidirectional biophysical refitting** via Levenberg-Marquardt nonlinear least squares demonstrates that `59/61 (96.7%)` of differing cells reside in the depolarized plateau (`V >= -30 mV`), producing minimal shifts in primary activation midpoints ($V_{50}$ shift `<0.8%`; e.g., `G1` double-Boltzmann $\Delta V_{50,2} = +0.34\text{ mV}$, `G4` $-0.0004\text{ mV}$, `G5` $+0.013\text{ mV}$), while substantially altering residual sum of squares (`15.96x` in `G3`; `3.55x` in `G5`), goodness-of-fit $R^2$ (`0.9414` vs `0.5342` in `G3`; `0.9624` vs `0.8842` in `G5`), and upper-plateau error bars (`SEM`).

In **Track B**, `46.7% (7/15)` of normal Open-Access articles likewise contain zero live Excel formulas and `80.0% (12/15)` contain non-sequential `sheetId` attributes, empirically confirming that these OOXML properties are benign background characteristics. While uncalibrated `Levenshtein = 1` matching yields `3,387` trailing decimal truncation/rounding hits across Track B, enforcing the calibrated **non-prefix interior single-character insertion (`>=3` preserved trailing digits)** discriminator yields **`0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three upper confidence bound < 9.6e-7)`**, alongside **`0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three upper confidence bound < 9.6e-7)`** for cross-sheet sign inversions. To rule out an insensitive detector, `reproduce.py --self-test` verifies deterministic **synthetic positive-injection recall: `100/100 (100.0%)`** for interior single-digit insertions and **`100/100 (100.0%)`** for non-zero sign inversions (`0/100` triggered on synthetic trailing decimal truncations).

---

## 1. Methods and Cryptographic Provenance

### 1.1 Read-Only Collection and DigiCert RFC 3161 Timestamping

All files were retrieved via direct, unauthenticated HTTPS requests to public endpoints without institutional proxies, cookies, or paywall circumvention. Supplementary PDF container and JPEG 8BIM inspection was performed with **StarShield Forensics v0.4.1** (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`); spreadsheet consistency, DigiCert RFC 3161 timestamping (`timestamp.digicert.com`, Policy OID `2.16.840.1.114412.7.1`), and biophysical curve-fit sensitivity analyses are independently implemented in **TruthLens OpenAudit (v0.1.0)** by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers:

- **Track A (`Case 01`) Manifest SHA-256:** `c68687580a44715ee8089268b42c2e3b2bf65f6964247066e292882c628fa586`
  - DigiCert Serial: `0x3443A0F4BF2B09CF2C23720CFB85F3AB` | Time: `Dec 7 13:39:45 2026 GMT` | Status: `VERIFIED_RFC3161`
- **Track B Anonymized Manifest SHA-256:** `f5ad300a8f4ff4e0d68c764316326a0332988295e16fc826b5ede9712f8303f8`
  - DigiCert Serial: `0x3FB1074B5A2EA269270A922C1E5674AA` | Time: `Dec 7 14:00:38 2026 GMT` | Status: `VERIFIED_RFC3161`

### 1.2 Direct OOXML Parsing and Calibrated Edit Taxonomy

`reproduce.py` reads `xl/worksheets/sheet*.xml`, `xl/sharedStrings.xml`, `docProps/core.xml`, and `docProps/app.xml` directly from each `.xlsx` ZIP archive. Numeric cells are compared both as IEEE-754 doubles (`|a - b| > 1e-12`) and via shortest exact round-trip decimal strings (`canon_a`, `canon_b`). Each aligned cross-sheet discrepancy is assigned one mutually exclusive structural category:

1. `SINGLE_CHAR_INSERT_DELETE` (`Levenshtein = 1`, `|len(a) - len(b)| = 1`) — further tested for **non-prefix interior single-character insertion**: neither string is a prefix of the other, and the inserted/deleted digit precedes `>= 3` preserved trailing digits after the decimal point (excluding trailing truncation/rounding such as `450.21` vs `450.2`);
2. `LITERAL_ONE_BOUNDARY` (exact integer `"1"` on one side vs multi-digit float on the other);
3. `SINGLE_CHAR_SUBSTITUTION` (`Levenshtein = 1`, `len(a) = len(b)`);
4. `TWO_CHAR_EDIT` (`Levenshtein = 2`);
5. `SIGN_INVERSION` (`|a + b| < 1e-12`, `|a| > 1e-12`);
6. `LITERAL_ZERO_BOUNDARY` (exact `"0"` vs non-zero float).

### 1.3 Bidirectional Adjacent Row/Column Shift Alignment Test

To evaluate whether cell-level differences can be accounted for by vertical or horizontal pasting misalignment, we perform exact directional searches within `+-5` rows (same column) and `+-5` columns (same row) across paired worksheets:
- **Forward test (Version A -> Version B):** Excluding the 16 exact integer `1` boundary cells in Version A (whose trivial value `1` naturally recurs along saturation plateaus), all **45 non-binary Version A values** are searched within `+-5` adjacent rows/columns in Version B.
- **Reverse test (Version B -> Version A):** All **61 multi-digit floating-point Version B values** (none of which equals `0` or `1`) are searched within `+-5` adjacent rows/columns in Version A.

### 1.4 Bidirectional Biophysical Curve-Fit Sensitivity

We implemented a deterministic pure-Python Levenberg-Marquardt unweighted nonlinear least-squares solver (matching GraphPad Prism's default objective) for Single Boltzmann (`Bottom = 0`, `Top = 1`, $G/G_{\max}(V) = [1 + \exp((V_{50}-V)/\text{Slope})]^{-1}$) and Double Boltzmann (`Boltzmann sigmoidal-two sum_0121`). On `G5` (`FigED5f`), our solver yields $V_{50} = -64.6220\text{ mV}$, $\text{Slope} = 4.5842\text{ mV}$, matching the workbook's embedded GraphPad Prism output (`-64.62 mV`, `4.584 mV`) to four significant figures.

---

## 2. Track A Results (`Case 01: 2026-nature-nav16-source-data`)

### 2.1 Structural Repository Cross-Check and Container Anatomy

All three cryo-EM structures deposited in RCSB PDB and EBI EMDB show `100%` consistency with published nominal resolutions (`25IH / EMD-80133`: `2.8 A`, `203,018` particles; `25II / EMD-80134`: `2.5 A`, `179,486` particles; `25IJ / EMD-80135`: `3.1 A`, `191,257` particles; all deposited `2026-04-06`, released `2026-05-20`).

Binary container inspection (StarShield Forensics v0.4.1 criteria) of `MOESM1_ESM.pdf` and `MOESM2_ESM.pdf` detected **`0` Photoshop `8BIM` markers**. `MOESM1_ESM.pdf` carries `Adobe InDesign 17.4` / `Adobe PDF Library 16.0.7` metadata dated `2026-06-08` (`+05:30` timezone), and `MOESM2_ESM.pdf` carries `Microsoft: Print To PDF` dated `2026-05-12` (`+01:00` timezone), both fully consistent with standard Springer Nature production typesetting and editorial workflows (epistemic tier: `OBSERVED`).

Across all 10 `Source Data` `.xlsx` workbooks (`MOESM5`–`MOESM14`, 28 worksheets, 56,471 numeric cells), `0` live Excel formulas (`calcChain.xml` absent) were present, all created in `Microsoft Macintosh Excel (16.0300)` on `2026-03-03` and last saved on `2026-05-08` or `2026-05-10`. Two workbooks (`MOESM9`, `MOESM14`) contain non-sequential `sheetId` attributes. Track B confirms both characteristics occur routinely in normal published workbooks (`46.7%` and `80.0%`).

### 2.2 Global Cross-Sheet Consistency Inventory and Bidirectional Sensitivity

Exhaustive pairwise column alignment across all 28 worksheets identified **16 cross-sheet pairs with `100.0%` exact numerical agreement (`0` discrepancies)**, including `FigSI5a <-> Fig3e` (87 columns), `FigED5h left <-> right` (54 columns), `Fig1c right <-> FigEd5b` (26 columns), `FigSI5b <-> FigED1c Block-1` (270/270 cells), `Fig1a left <-> Fig 2e left` (18 columns), and `Fig1c left <-> FigED5e left` (9 columns). Zero intra-sheet partial-diff column pairs were detected.

All numerical discrepancies across the 10-workbook corpus are confined to **5 activation dataset pairs (`G1`–`G5`, 61 cells total)** plus **1 boundary asymptote cell (`G6b`, `V = 0 mV`: `0.017977` vs `0`)**:

| Group | Paired Worksheets (Version A vs Version B, same-day official downloads) | Paired / Diff Cells | Closer to 1.0 (A) | Interior 1-Char (+1 dp) | `+-5` Shift (Fwd / Rev) | Max `|dMean|` / `|dSEM|` | Pooled Boltzmann Midpoint (A vs B) | Midpoint Shift (`%`) | Per-Cell Mean `dV50` | `R^2` (A vs B) | Residual `SS` Ratio (B/A) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: |
| `G1` | WT 30 nM (`Fig1c right` vs `FigED5e`) | 404 / **24** | 24/24 | 13 | 0/15 · 0/24 | 0.0367 / 0.0122 | Double Boltz `V502`: `-71.71` vs `-72.04 mV` | `+0.34 mV (0.47%)` | `-0.0021 mV` | `0.8981` vs `0.8990` | `0.99x` |
| `G2` | Triple-Mut 10 nM (`FigED5d` vs `FigED5e`) | 367 / **4** | 4/4 | 3 | 0/3 · 0/4 | 0.0453 / 0.0258 | Single Boltz `V50`: `-28.73` vs `-29.60 mV`* | `+0.86 mV (2.92%)`* | `-0.0248 mV` | `0.9650` vs `0.9532` | `1.37x` |
| `G3` | Triple-Mut 30 nM (`FigED5d` vs `FigED5e`) | 406 / **15** | 15/15 | 13 | 0/14 · 0/15 | **0.5653 / 0.5353** | Single Boltz `V50`: `-36.93` vs `-36.65 mV` | `-0.28 mV (0.75%)` | `-0.5125 mV` | **`0.9414` vs `0.5342`** | **`15.96x`** |
| `G4` | Double-Mut 30 nM (`FigED5d` vs `FigED5e`) | 435 / **3** | 3/3 | 0 | 0/0 · 0/3 | 0.0216 / 0.0146 | Single Boltz `V50`: `-31.36` vs `-31.36 mV` | `-0.0004 mV (0.001%)` | `+0.0080 mV` | `0.9618` vs `0.9596` | `1.07x` |
| `G5` | Double-Mut 1 uM (`FigED5d` vs `FigED5f`) | 345 / **15** | 15/15 | 11 | 0/13 · 0/15 | **0.2230 / 0.1618** | Single Boltz `V50`: `-64.61` vs `-64.62 mV` | `+0.013 mV (0.02%)` | `+0.0030 mV` | **`0.9624` vs `0.8842`** | **`3.55x`** |
| `G6a` | WT Inact Block-1 (`FigSI5b` vs `FigED1c`) | 270 / **0** | 0/0 | 0 | 0/0 · 0/0 | 0.0000 / 0.0000 | Single Boltz `V50`: `-56.24` vs `-56.24 mV` | `0.00 mV (0.00%)` | `0.0000 mV` | `0.9887` vs `0.9887` | `1.00x` |
| `G6b` | WT Inact Block-2 (`FigSI5b` vs `FigED1c`) | 162 / **1** | 1/1 | 0 | 0/1 · 0/0 | 0.0231 / 0.0056 | Single Boltz `V50`: `-56.24` vs `-55.88 mV` | `-0.36 mV (0.64%)` | `0.0000 mV` | `0.9887` vs `0.9860` | `1.23x` |

*\*Note on `G2`: Version A contains 9 fewer populated cells than Version B (`367` vs `376` points); on strictly matched 13 individual replicates, mean per-cell $\Delta V_{50} = -0.0248\text{ mV}$.*

**Two-Sided Quantitative Synthesis of Track A (`Case 01`):**

1. **Cell-Level Pattern Metrics (`G1`–`G5`, 61 cells):** `61/61 (100.0%)` cells in Version A are strictly closer to `1.0` than their paired coordinates in Version B (`two-sided binomial p = 8.674e-19`; **`5/5 activation groups unidirectional`**, noting within-group cell clustering). Forty cells (`40/61`, `65.6%`) exhibit non-prefix interior single-character insertions (preserving 3–6 trailing digits, every one increasing decimal places by exactly `+1` in Version A, e.g., `0.903766` vs `0.9903766`, `1.29636` vs `1.029636`, `0.8309` vs `0.98309`). Sixteen cells (`26.2%`) contain literal integer `1` in Version A versus multi-digit floats in Version B (including `8.58157`, `2.07174`, `2.17046`). Two cells show single-character substitution (`1.094318` vs `1.014318`; `1.135062` vs `1.035062`), two show two-character edits (`1.159872` vs `1.0259872`; `2.68338` vs `0.968338`), and one shows exact sign inversion at `-35 mV` (`BY50: +0.4303` vs `X83: -0.4303`). Adjacent `+-5` row/column shift matching is **`0 / 45 (0.00%)`** in the forward non-binary search (excluding 16 exact integer `1` boundary cells) and **`0 / 61 (0.00%)`** in the reverse search of all 61 multi-digit floating-point Version B values in Version A.
2. **Biophysical Sensitivity Metrics (`G1`–`G5`):** `59/61 (96.7%)` of discrepancies occur in the depolarized plateau (`V >= -30 mV`; the two exceptions are `G3 BY50/X83` at `-35 mV` and `G5 EQ16/AK59` at `-40 mV`). Consequently, primary activation midpoints ($V_{50}$) shift minimally across matched groups (`<0.8%`), whereas upper-plateau dispersion, error bars (`SEM`), residual sum of squares (`SS`), and goodness-of-fit ($R^2$) change markedly in `G3` (`SS` ratio `15.96x`, $R^2$ `0.9414` vs `0.5342`, max `|dSEM| = 0.5353`, single-cell `BY/X` $V_{50}$ shift `7.57 mV`) and `G5` (`SS` ratio `3.55x`, $R^2$ `0.9624` vs `0.8842`, max `|dSEM| = 0.1618`).

---

## 3. Track B Results: 15-Paper Anonymized Open-Access Calibration Baseline

Using the free Europe PMC REST API and public Springer Nature Open-Access `Source Data` endpoints (`$0.00` API cost), we audited 15 recent multi-sheet *Nature Communications* Open-Access articles (`OA-CTRL-01` through `OA-CTRL-15`; **24 workbooks, 558 worksheets, 3,138,692 numeric cells**; total CPU runtime `19.05 s`, mean `1.27 s/article`):

| Control ID | SHA-256 Prefix | Sheets | Numeric Cells | Live Formulas | Non-Seq `sheetId` | Exact Aligned Cols | Partial-Diff Cols / Cells | Raw `Lev=1` Hits | Calibrated Interior 1-Char (`>=3` tail) | Sign Inversion | Runtime (ms) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `OA-CTRL-01` | `0767091e2736` | 15 | 73,346 | 12,701 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 426.0 |
| `OA-CTRL-02` | `78f69272b8f5` | 31 | 494,172 | 20 | Yes | 0 | 1 / 42 | 0 | **0** | 0 | 2,487.1 |
| `OA-CTRL-03` | `9ef86122f308` | 3 | 6,720 | 0 | No | 0 | 0 / 0 | 0 | **0** | 0 | 52.3 |
| `OA-CTRL-04` | `f6be27206c8e` | 33 | 153,240 | 20,881 | No | 3 | 4 / 4 | 0 | **0** | 0 | 2,668.1 |
| `OA-CTRL-05` | `157e36946b4c` | 34 | 135,890 | 12 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 502.7 |
| `OA-CTRL-06` | `3b91463a2a1d` | 96 | 108,325 | 7 | Yes | 40 | 0 / 0 | 0 | **0** | 0 | 772.1 |
| `OA-CTRL-07` | `4684829a087e` | 162 | 97,932 | 22 | Yes | 82 | 21 / 119 | 3 | **0** | 0 | 578.5 |
| `OA-CTRL-08` | `6f6279660f46` | 70 | 501,381 | 0 | Yes | 47 | 55 / 6,746 | 20 | **0** | 0 | 2,271.7 |
| `OA-CTRL-09` | `1495bd17bd4e` | 3 | 813 | 0 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 16.0 |
| `OA-CTRL-10` | `704569cc8f53` | 22 | 826,797 | 0 | Yes | 41 | 3 / 60 | 0 | **0** | 0 | 4,216.9 |
| `OA-CTRL-11` | `20b09b578191` | 22 | 693,996 | 267 | Yes | 0 | 3 / 4,250 | 3,360 | **0** | 0 | 4,651.0 |
| `OA-CTRL-12` | `aa382491b6b6` | 16 | 532 | 0 | Yes | 0 | 0 / 0 | 0 | **0** | 0 | 15.6 |
| `OA-CTRL-13` | `d1c4d191188a` | 8 | 340 | 0 | Yes | 1 | 0 / 0 | 0 | **0** | 0 | 8.1 |
| `OA-CTRL-14` | `f8220ec10128` | 10 | 32,303 | 669 | Yes | 3 | 6 / 45 | 4 | **0** | 0 | 325.0 |
| `OA-CTRL-15` | `c8a5e00371fb` | 33 | 12,905 | 0 | No | 20 | 4 / 4 | 0 | **0** | 0 | 60.1 |
| **Total** | **15 OA Papers** | **558** | **3,138,692** | **34,579** | **12/15 (80%)** | **237** | **97 / 11,270** | **3,387** | **0 (95% UCB < 9.6e-7)** | **0** | **Mean 1,270 ms** |

### Empirical Calibration Insights

1. **Elimination of Structural False Alarms:** Nearly half (`46.7%`) of normal Open-Access articles publish static zero-formula `.xlsx` files, and `80.0%` have non-sequential `sheetId` values. Treating either feature as an anomaly signal would generate unacceptable false-alarm rates.
2. **Elimination of Trailing-Rounding Noise, Rule-of-Three Bound & Synthetic Sensitivity:** Inspection of all `3,387` raw `Levenshtein = 1` hits in Track B (`OA-CTRL-07/08/11/14`) showed `100%` were benign trailing decimal truncations (e.g., `450.21` vs `450.2` in a wavelength axis, `1.57` vs `1.5`, `0.82` vs `0.8`). Filtering out prefix truncations via the non-prefix interior single-character insertion discriminator (`>=3` preserved trailing digits) resulted in **`0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three upper confidence bound < 9.6e-7)`** while retaining `40/40 (100%)` of Track A's interior single-character discrepancies. Deterministic positive-injection validation (`reproduce.py --self-test`, seed `20261207`) confirms **synthetic positive-injection recall: `100/100 (100.0%)`** for interior single-digit insertions and **`100/100 (100.0%)`** for non-zero sign inversions (`0/100` triggered on synthetic trailing decimal truncations).

---

## 4. Limitations and Independent Reproduction

Public `Source Data` spreadsheets do not contain primary electrophysiological acquisition files (e.g., `.abf` or `.dat` raw current traces) or laboratory versioning logs. Accordingly, spreadsheet-level auditing can precisely characterize observable numerical patterns and downstream model sensitivity, but cannot establish how or why specific spreadsheets diverged across versions.

Any reader can independently verify every metric in `Case 01` in under 10 seconds using standard Python 3 without installing third-party libraries:

```bash
python3 reproduce.py --out-dir ./repro_out
```

All 10 official `Source Data` SHA-256 digests are verified automatically against the `2026-12-07` DigiCert RFC 3161 sealed snapshot (`all_hashes_match_20261207_seal = true`), ensuring transparent detection if publisher attachments are subsequently updated or corrected.
