# X / Bluesky Technical Thread — 8 Posts (Pure-English, Objective & Reproducible)

---

### Post 1 / 8 (Hook + Scope, Source Transparency & Neutrality)
Introducing TruthLens OpenAudit (v0.1.0) — an open-source, zero-dependency OOXML & biophysical curve-fit sensitivity auditor.

For Case 01, we audited all 10 official Source Data .xlsx workbooks downloaded on Dec 7, 2026 from the same published Nature article page (10.1038/s41586-026-10661-x; 56,471 cells) alongside 15 OA Nature Communications controls (3.14M cells).

Pure math, both sides shown, no inference of intent. Thread 1/8:

---

### Post 2 / 8 (What Checks Out 100% — Setting the Balanced Baseline)
First, what checks out 100% in 10.1038/s41586-026-10661-x:
- All 3 cryo-EM PDB/EMDB entries (25IH/EMD-80133 2.8 A, 25II/EMD-80134 2.5 A, 25IJ/EMD-80135 3.1 A) match published resolutions 100%.
- Both supplementary PDFs show 0 Photoshop 8BIM markers (verified with StarShield Forensics v0.4.1; routine publisher InDesign / Print-to-PDF workflow).
- 16 aligned cross-sheet dataset pairs match 100.0% (0 diffs).

2/8

---

### Post 3 / 8 (Full-Corpus Cell-Level Metrics: 61 Activation Cells + 1 Boundary Cell)
Comparing same-day official supplementary sheets Version A (MOESM6 Fig1c right / MOESM14 FigED5d) vs Version B (MOESM14 FigED5e / FigED5f), discrepancies cluster in 5 activation groups (G1–G5: 61 cells) plus 1 tail cell at 0 mV in FigSI5b vs FigED1c (0.017977 vs 0).

In G1–G5:
- 61/61 (100%) are strictly closer to 1.0 in Version A (p = 8.67e-19; 5/5 activation groups unidirectional, noting within-group cell clustering).
- 40/61 (65.6%) are non-prefix interior single-digit insertions (+1 decimal place, >=3 trailing digits preserved, e.g. 0.903766 vs 0.9903766; 1.29636 vs 1.029636).
- 16/61 are exact integer 1 vs multi-digit floats; 1/61 is a sign inversion (+0.4303 vs -0.4303 at -35 mV).

3/8

---

### Post 4 / 8 (Exact Bidirectional Row/Column Shift Alignment Test)
Could adjacent row/column pasting shifts explain those 61 discrepancies?

We tested adjacent +-5 rows and +-5 columns in both directions:
- Forward (45 non-binary Version A values, excluding 16 exact integer 1 boundary cells, searched in Version B): 0 / 45 (0.00%).
- Reverse (all 61 multi-digit floating-point Version B values searched in Version A): 0 / 61 (0.00%).

4/8

---

### Post 5 / 8 (The Other Half of the Math: Bidirectional Boltzmann Refitting)
Do these 61 cells shift the core biophysical activation midpoint (V50)? We ran a deterministic Levenberg-Marquardt Boltzmann refit (verified to 4 sig figs against embedded Prism output in FigED5f: -64.62 mV, Slope 4.584).

Result:
- 59/61 (96.7%) lie in the depolarized plateau (V >= -30 mV).
- Primary V50 shifts are tiny (<0.8%): G1 dV502 = +0.34 mV (0.47%), G4 -0.0004 mV, G5 +0.013 mV (0.02%).
- HOWEVER, residual sum of squares (SS) and R^2 shift sharply in G3 (SS 15.96x, R^2 0.941 vs 0.534, max dSEM 0.535) and G5 (SS 3.55x, R^2 0.962 vs 0.884).

[Attach PNG: figures/fig1_boltzmann_refit_3panel.png]

5/8

---

### Post 6 / 8 (Track B Calibration: 15 OA Nature Communications Papers, 3.14M Cells)
To avoid false alarms, we audited 15 anonymized recent OA Nature Communications papers (24 workbooks, 558 sheets, 3,138,692 numeric cells; $0 API cost via Europe PMC; 1.27 s/paper):
- 46.7% (7/15) also have 0 live Excel formulas -> benign static export.
- 80.0% (12/15) have non-sequential sheetIds -> benign editing artifact.
- Naive Levenshtein=1 caught 3,387 benign trailing truncations (e.g. 450.21 vs 450.2).

6/8

---

### Post 7 / 8 (Calibrated Specificity, Rule-of-Three Bound & 100/100 Sensitivity)
Once trailing decimal truncations are excluded—requiring a non-prefix interior single-digit insertion preserving >=3 trailing digits—by comparison:

- Track B (15 OA papers): 0 observed among 3,138,692 evaluated numeric cells (95% Rule-of-Three UCB < 9.6e-7), and 0 sign inversions.
- Synthetic positive-injection recall (reproduce.py --self-test): 100/100 (100.0%) on injected interior edits & sign inversions (0/100 on trailing truncations).
- Case 01 (56,471 cells): 40 interior single-digit insertions, 1 sign inversion.

[Attach PNG: figures/fig2_track_a_vs_track_b_calibration.png]

7/8

---

### Post 8 / 8 (Open Science, Attribution Boundary & Non-Endorsement)
Supplementary PDF container & JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, OpenSSF Silver #16602, DOI: 10.5281/zenodo.24145804). Spreadsheet consistency, RFC 3161 timestamping & curve-fit analyses are independently implemented in TruthLens OpenAudit (v0.1.0) by Ziqi Xiao (COI: None; no endorsement from OpenSSF/DigiCert/Zenodo/grantmakers).

100% reproducible in ~10s (standard Python 3; zero copyright redistribution; no inference of intent).

Code: github.com/Ziqi/truthlens-openaudit
Technical Note (Zenodo DOI): https://doi.org/10.5281/zenodo.24943547

8/8
