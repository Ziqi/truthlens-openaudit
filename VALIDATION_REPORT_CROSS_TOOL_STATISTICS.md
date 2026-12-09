<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Cross-Tool & Mathematical Specification Validation Summary (`truthlens-openaudit v0.4.0`)

> [!IMPORTANT]
> **Scope & Non-Endorsement Notice**: Open-source engineering and mathematical verification summary documenting reproducible execution of `scripts/verify_cross_tool_openaudit.py` (**1,049 deterministic verification vectors** across `GRIM`, `GRIMMER`, `SPRITE`, closed-interval `stat-verify` test-statistic $\leftrightarrow p$ checks, streaming `OOXML` & compound-formula parsing, GraphPad Prism `.pzfx`/`.prism` residual audit, PDF vector `plot-selfcheck` & multi-panel `plot-reconcile` (`W/W*` + nested `Form XObject`) geometry, `.abf`/`.fcs` binary trace headers, `ClinicalTrials.gov` v2 & Clopper–Pearson `clinical-verify`, cross-table `table-reconcile`, 5-class benign scientific reuse suppression, and `T0` structural snapshots + Merkle `watch-ledger` + strict ASN.1 DER `RFC 3161` checks, including optional differential checks against isolated QA installations of `scipy` and `openpyxl` via `--require-external`). **This document is an open-source technical verification record, NOT a claim of laboratory accreditation, regulatory certification, or endorsement by OpenSSF, DigiCert, Zenodo, or external grantmakers.**

---

## 1. Technical Scope & Architectural Invariants (`v0.4.0`)

`truthlens-openaudit` (`v0.4.0`) is a zero-dependency Python >= 3.10 standard-library framework comprising twelve deterministic auditing modules (`14` CLI subcommands & `13` read-only MCP tools):

1. **Zero-Truncation Integer-Granularity Summary Statistics (`truthlens_openaudit/grim.py`)**:
   - **GRIM** (Brown & Heathers, 2017): 50-digit `Decimal` binary search over complete feasible integer-sum closed intervals $[S_{\min}, S_{\max}]$ under both `ROUND_HALF_UP` and IEEE-754 `ROUND_HALF_EVEN`, explicitly flagging effective domain membership ($N \cdot k \le 10^d$).
   - **GRIMMER** (Anaya, 2016; Allard, 2018): Full closed-interval traversal across all GRIM-compatible integer sums $S$ (up to `max_enumerated_sums = 10,000`, emitting `INCONCLUSIVE_DOMAIN_TOO_WIDE` rather than false mismatches above budget), supporting both sample ($N - 1$) and population ($N$) denominators, `SD` and `SEM` inputs, and the parity invariant $(Q - S) \equiv 0 \pmod 2$ across multi-item scales ($k \ge 1$).
   - **SPRITE** (Heathers et al., 2018): Complete $(S, Q)$ candidate-set feasibility verification within bounded integer scales $[L, U]^N$ via $O(1)$ envelope pruning + non-decreasing memoized exact DFS, returning constructive witness vectors when feasible and `INCONCLUSIVE_BUDGET_LIMITED` whenever any candidate exceeds search node budgets.
2. **Bounded OOXML (`.xlsx`) Consistency, `numFmt` Display Precision & Stacked-Subtable Erratum Gate (`truthlens_openaudit/ooxml.py`, `lint.py` & `post_correction.py`)**:
   - Enforces `<= 32 MiB` input size, `<= 64 MiB` cumulative ZIP decompression, `<= 100:1` entry inflation ratio, `<= 2,000` ZIP entries, and upfront UTF-8/16/32 `<!DOCTYPE` / `<!ENTITY` XML rejection.
   - Extracts raw `<v>` cached literals, `<f>` formula expressions, `xl/calcChain.xml` state, residual Excel error tokens (`#DIV/0!`, `#REF!`, `#VALUE!`, `#NAME?`, `#N/A`), `xl/styles.xml` `numFmt` display precision, stacked-subtable formula-break segmentation, and `0.5 ULP` summary-row display rounding tolerance.
3. **Empirically Calibrated Tier-2 Duplicate Sub-Vector Triage (`truthlens_openaudit/duplicate_blocks.py`)**:
   - Incorporates a 5-class deterministic semantic suppressor calibrated on a 20-article multi-journal Open-Access corpus (`4.738M` numeric cells, `92.96%` background noise reduction) plus a 15-article Open-Access *Nature Communications* baseline (`3,138,692` cells) to suppress benign scientific reuse: (i) single-comparison `pvalue == p.adjust` identity, (ii) monotonic physical coordinate grids (`mV`, `Q [1/A]`, `nm`, `t`), (iii) shared `t = 0` or pre-divergence baselines, (iv) low-cardinality survival/enrichment step functions, and (v) explicit Main-to-Supplementary reference cohort replots.
4. **Zero-Copyright `T0` Structural Snapshots & `< 1 ms` Merkle Watch Ledgers (`t0_snapshot.py` & `watch_ledger.py`)**:
   - Generates copyright-safe structural JSON fingerprints and SHA-256 Merkle trees (`contains_raw_cell_values = false`) with strict `https://` (`TLS >= 1.2`) and ASN.1 DER `RFC 3161` timestamp verification.
5. **Closed-Interval Test-Statistic $\leftrightarrow p$-Value Verifier (`truthlens_openaudit/stat_verify.py`)**:
   - Evaluates $(t, F, \chi^2, r, z, \mathrm{df}) \leftrightarrow p$ consistency via log-space Lentz continued-fraction regularized incomplete Beta and Gamma functions (`< 1e-13` precision vs `scipy.special`) across exact dual-rounding closed intervals (`ROUND_HALF_UP` & `ROUND_HALF_EVEN`).
6. **GraphPad Prism `.pzfx` / `.prism` Residual & Fit-Constraint Auditor (`truthlens_openaudit/prism_lint.py`)**:
   - Read-only in-memory inspection of XML `.pzfx` and ZIP+JSON/CSV Prism 9/10 `.prism` archives for numeric excluded outlier masks (`Excluded="1"`, ignoring blank XML placeholders) and hard-locked nonlinear curve-fit bounds (`Top = 1.0`, `Bottom = 0.0`).
7. **Single- & Multi-Panel PDF Vector Geometry & `.xlsx` Affine Reconciler (`plot_selfcheck.py` & `plot_reconcile.py`)**:
   - Bounded `/FlateDecode` PDF content-stream parser (`<= 4,096` streams, `<= 64 MiB` cumulative decompression) unrolling `q / Q / cm` affine CTM stacks, `/Rotate` metadata, rectangular `W / W*` clipping masks, and nested `/Subtype /Form` XObjects (`Do`, `depth <= 8`), calibrating linear and `10^k` log y-axes via OLS against `.xlsx` replicate columns.
8. **Binary Instrument Header Verifier, Cross-Table Reconciler & `ClinicalTrials.gov` Verifier (`trace_header.py`, `table_reconcile.py` & `clinical_verify.py`)**:
   - Pure `struct` verification of Axon `.abf` (`v1`/`v2`) and Flow Cytometry `.fcs` (`2.0`–`3.2`) headers; dual-rounding cross-precision table alignment; and `ClinicalTrials.gov` v2 percentage lattice, MI/KM/diagnostic exemption, and exact Clopper–Pearson binomial 95% CI inversion.

---

## 2. Verification Matrix Summary (`1,049` Deterministic Vectors)

| Suite ID | Verification Domain | Vector Count | Reference Oracle / Comparator | Verified Gate Criterion |
| :--- | :--- | ---: | :--- | :--- |
| **`V1-GRIM`** | Single & multi-item (`k=1..3`) GRIM dual-rounding & effective-domain boundaries | `212` | Exhaustive 50-digit `Decimal` oracle & published Brown & Heathers (2017) tables | `100%` match; `0` rounding-convention false positives |
| **`V2-GRIMMER`** | Full-interval `[S_min, S_max]` GRIMMER (`SD` & `SEM`, `ddof in {0,1}`, `>20` candidate sums) | `160` | Un-truncated brute-force integer sum-of-squares enumeration (`N=5..89`) | `100%` match; `P0-3` wide-interval index `>20` regression `PASS` |
| **`V3-SPRITE`** | Bounded `[L, U]^N` exact feasibility & `>12` `(S, Q)` pair traversal | `60` | Bounded combinatorial lattice verification + witness sum/sq check | `100%` exact equivalence; `P0-4` pair-15 witness recovery `PASS` |
| **`V4-OOXML`** | `numFmt` decimal & `%` exclusion, `<f>/<v>` cache desync, `#DIV/0!` residual check, streaming spoofed-ZIP & UTF-16/UTF-32 XXE rejection | `66` | `openpyxl` (when `--require-external`) + crafted adversarial OOXML ZIP/XML corpus | `100%` concordance on valid sheets; `100%` fail-closed block on bombs/XXE |
| **`V5-D3-CALIB`** | 5-class `D3` benign reuse suppressors & heterogeneous high-entropy `TIER2_MANUAL_TRIAGE` | `40` | Synthetic defect-injection suite + 5 empirical benign reuse archetypes | `100%` positive recall; `0` Tier-1 auto-alerts |
| **`V6-T0-TSA`** | Zero-copyright `T0` snapshot diffing, strict `https://` (`TLS >= 1.2`), and ASN.1 DER `PKIStatus` + `MessageImprint` verification | `41` | Crafted valid/forged ASN.1 DER `TimeStampResp` & multi-version `.xlsx` diff suite | `100%` fail-closed rejection on forged/HTTP TSR; `0` raw value retention |
| **`V7-STAT-VERIFY`** | Closed-interval $(t, F, \chi^2, r, z) \leftrightarrow p$ Lentz continued-fraction CDFs, one/two-tailed exemptions & inline APA scanner | `109` | Reference mathematical quantiles & `scipy.special` (`< 1e-13` error) | `100%` boundary-rounding precision; `0` one-tailed false positives |
| **`V8-PRISM-FORMULA`** | `.pzfx` XML / Prism 9/10 `.prism` ZIP excluded-point & locked `Top/Bottom` constraints + compound `.xlsx` `SEM`/`MEDIAN`/cross-sheet `<f>/<v>` desync | `19` | Synthetic Prism XML/ZIP fixtures, XXE/ZIP-bomb payloads & formula caches | `100%` constraint & cache-desync recall; `100%` XXE rejection |
| **`V9-PLOT-TRACE`** | PDF `q/Q/cm` CTM vector `Bar+Dot+ErrorBar` self-consistency + Axon `.abf` (`v1`/`v2`) & `.fcs` (`2.0`–`3.2`) binary header bounds | `68` | Synthetic rotated/clipped PDFs + synthetic & wild OA `.abf`/`.fcs` headers | `100%` truncation/mean-shift detection; `0` wild OA false positives |
| **`V10-RECONCILE-WATCH`** | Single-panel linear/`10^k`-log `plot-reconcile`, cross-precision `table-reconcile`, and zero-copyright Merkle `watch-ledger` (`< 1 ms`) | `104` | Exact affine coordinate transformations, transposed Markdown/CSV/OOXML pairs & Merkle tree tamper vectors | `100%` dual-rounding interval accuracy; `0` raw cell retention |
| **`V11-MULTIPANEL-CLINICAL`** | Multi-panel PDF `W/W*` clip-box & nested `Form XObject` (`depth <= 8`) unrolling + `ClinicalTrials.gov` v2 & Clopper–Pearson `clinical-verify` | `170` | Nested `/Form` CTM fixtures + Phase 2/3 `ClinicalTrials.gov` v2 lattice, MI/KM exemption & exact incomplete-Beta CI inversion | `100%` panel separation & `NCT05620823` recovery; `0` continuous-`%` false alarms |
