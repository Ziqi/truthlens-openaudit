# X / Bluesky Technical Thread — 8 Posts (Pure-English, Objective & Reproducible, v0.1.1)

*(Author: Ziqi Xiao — TruthLens OpenAudit Initiative; Conflict of Interest: None — independent unfunded methodological audit. Attach standalone high-res PNGs from `figures/` to Posts 5 and 7.)*

---

### Post 1 / 8 (Hook + Scope, Source Transparency & Neutrality)
Introducing TruthLens OpenAudit (v0.1.1) — an open-source, zero-dependency OOXML & biophysical curve-fit sensitivity auditor.

For Case 01, we audited all 10 official Source Data .xlsx workbooks downloaded on Dec 7, 2026 from the same published Nature article page (10.1038/s41586-026-10661-x; 56,471 cells) alongside 15 OA Nature Communications controls (334 aligned cross-sheet pairs; 3.14M scanned cells).

Pure math, both sides shown, no inference of intent. Thread 1/8:

---

### Post 2 / 8 (What Checks Out 100% — Setting the Balanced Baseline)
First, what checks out 100% in 10.1038/s41586-026-10661-x:
- All 3 cryo-EM PDB/EMDB entries (25IH/EMD-80133 2.8 A, 25II/EMD-80134 2.5 A, 25IJ/EMD-80135 3.1 A) match published resolutions 100%.
- Both supplementary PDFs show 0 Photoshop 8BIM markers (verified with StarShield Forensics v0.4.1; routine publisher InDesign / Print-to-PDF workflow).
- 16 aligned cross-sheet dataset pairs match 100.0% (0 diffs).

2/8

---

### Post 3 / 8 (Full-Corpus Group-Level & Cell-Level Metrics: 5 Activation Groups, 61 Cells)
Comparing same-day official supplementary sheets Worksheet Set A (MOESM6 Fig1c right / MOESM14 FigED5d) vs Worksheet Set B (MOESM14 FigED5e / FigED5f), discrepancies cluster in 5 activation groups (G1–G5: 61 cells) plus 1 tail cell at 0 mV in G6b (0.017977 vs 0).

In G1–G5:
- Primary group-level sign test: 5/5 activation groups unidirectional toward 1.0 in Worksheet Set A (exact two-sided p = 0.0625, one-sided p = 0.03125; non-independent cell concordance 61/61).
- 40/61 (65.6%) are non-prefix interior single-digit insertions (+1 decimal place, >=3 trailing digits preserved, e.g. 0.903766 vs 0.9903766).
- 16/61 are exact integer 1 vs multi-digit floats; 1/61 is a sign inversion (+0.4303 vs -0.4303 at -35 mV).

3/8

---

### Post 4 / 8 (Bidirectional Row/Column Shift Alignment Test)
Could adjacent row/column pasting shifts explain those 61 discrepancies?

We tested adjacent +-5 rows and +-5 columns in both directions (1e-9 tolerance matching AND raw literal exact match):
- Forward (45 non-binary Worksheet Set A values, excluding 16 exact integer 1 boundary cells, searched in Set B): 0 / 45 (0.00%).
- Reverse (all 61 multi-digit floating-point Worksheet Set B values searched in Set A): 0 / 61 (0.00%).

4/8

---

### Post 5 / 8 (The Other Half of the Math: Matched-Column Boltzmann Refitting)
Do these 61 cells shift the core activation midpoint (V50)? We ran deterministic Levenberg-Marquardt Boltzmann refits strictly on matched replicate columns (matching embedded Prism in FigED5f to 4 sig figs):
- 59/61 (96.7%) lie in the plateau (V >= -30 mV).
- 4 groups (G1, G3, G4, G5) shift V50 <0.8% (0.0004–0.34 mV); G2 (Triple-Mutant 10 nM, 367 vs 376 points due to 9 missing cells in Set A) shifts +0.86 mV (2.92%), dropping to -0.0019 mV (0.007%) on strictly paired cells.
- Residual SS & MSE jump sharply in G3 (SS 15.96x, R^2 0.941 vs 0.534) and G5 (SS 3.55x, R^2 0.962 vs 0.884).

[Attach PNG: figures/fig1_boltzmann_refit_3panel.png]

5/8

---

### Post 6 / 8 (Track B Calibration: 15 OA Nature Communications Papers)
To avoid false alarms, we audited 15 anonymized recent OA Nature Communications papers (24 workbooks, 558 sheets, 3,138,692 scanned numeric cells of throughput; 334 aligned cross-sheet pairs; 107,208 paired aligned cells; $0 API cost; 1.27 s/paper):
- 46.7% (7/15) also have 0 live Excel formulas -> benign static export.
- 80.0% (12/15) have non-sequential sheetIds -> benign editing artifact.
- Naive Levenshtein=1 caught 3,387 benign trailing truncations (e.g. 450.21 vs 450.2).

6/8

---

### Post 7 / 8 (Calibrated Multi-Level Rule-of-Three Bounds & 100/100 Sensitivity)
Once trailing decimal truncations are excluded (requiring a non-prefix interior single-digit insertion with >=3 trailing digits):
- Track B (15 OA papers): 0/15 papers (95% UCB <20.0%), 0/334 aligned column pairs (UCB <0.90%), 0/107,208 paired aligned cells (UCB <2.80e-5), and 0 sign inversions.
- Synthetic positive-injection recall (reproduce.py --self-test): 100/100 (100.0%) on injected interior edits & sign inversions (0/100 on trailing truncations).
- Case 01 (56,471 cells): 40 interior single-digit insertions, 1 sign inversion.

[Attach PNG: figures/fig2_track_a_vs_track_b_calibration.png]

7/8

---

### Post 8 / 8 (Open Science, Attribution Boundary & Permanent Coordinates)
Supplementary PDF container & JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, OpenSSF Silver #16602, DOI: 10.5281/zenodo.24145804). Spreadsheet consistency, RFC 3161 timestamping & curve-fit analyses are independently implemented in TruthLens OpenAudit (v0.1.1) by Ziqi Xiao (COI: None; no endorsement from OpenSSF/DigiCert/Zenodo/grantmakers).

100% reproducible in ~10s (standard Python 3; strict SHA-256 seal check by default; zero copyright redistribution; no inference of intent).

Code: https://github.com/Ziqi/truthlens-openaudit
Technical Note (Zenodo DOI): https://zenodo.org/records/24943547 (Concept DOI: 10.5281/zenodo.24943546)

8/8
