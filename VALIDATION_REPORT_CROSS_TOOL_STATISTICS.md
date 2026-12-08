<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Cross-Tool & Mathematical Specification Validation Summary (`truthlens-openaudit v0.2.0`)

> [!IMPORTANT]
> **Scope & Non-Endorsement Notice**: Open-source engineering and mathematical verification summary documenting reproducible execution of `scripts/verify_cross_tool_openaudit.py` (**579 deterministic verification vectors** across `GRIM`, `GRIMMER`, `SPRITE`, streaming `OOXML` container/format/security parsing, 5-class benign scientific reuse suppression, and `T0` structural snapshots + strict ASN.1 DER `RFC 3161` checks, including optional differential checks against isolated QA installations of `scipy` and `openpyxl` via `--require-external`). **This document is an open-source technical verification record, NOT a claim of laboratory accreditation, regulatory certification, or endorsement by OpenSSF, DigiCert, Zenodo, or external grantmakers.**

---

## 1. Technical Scope & Architectural Invariants (`v0.2.0`)

`truthlens-openaudit` (`v0.2.0`) is a zero-dependency Python >= 3.10 standard-library framework comprising four deterministic auditing engines:

1. **Zero-Truncation Integer-Granularity Summary Statistics (`truthlens_openaudit/grim.py`)**:
   - **GRIM** (Brown & Heathers, 2017): 50-digit `Decimal` binary search over complete feasible integer-sum closed intervals $[S_{\min}, S_{\max}]$ under both `ROUND_HALF_UP` and IEEE-754 `ROUND_HALF_EVEN`, explicitly flagging effective domain membership ($N \cdot k \le 10^d$).
   - **GRIMMER** (Anaya, 2016; Allard, 2018): Full closed-interval traversal across all GRIM-compatible integer sums $S$ (up to `max_enumerated_sums = 10,000`, emitting `INCONCLUSIVE_DOMAIN_TOO_WIDE` rather than false mismatches above budget), supporting both sample ($N - 1$) and population ($N$) denominators, `SD` and `SEM` inputs, and the parity invariant $(Q - S) \equiv 0 \pmod 2$ across multi-item scales ($k \ge 1$).
   - **SPRITE** (Heathers et al., 2018): Complete $(S, Q)$ candidate-set feasibility verification within bounded integer scales $[L, U]^N$ via $O(1)$ envelope pruning + non-decreasing memoized exact DFS, returning constructive witness vectors when feasible and `INCONCLUSIVE_BUDGET_LIMITED` whenever any candidate exceeds search node budgets.
2. **Bounded OOXML (`.xlsx`) Consistency, `numFmt` Display Precision & Residual Lint (`truthlens_openaudit/ooxml.py` & `lint.py`)**:
   - Enforces `<= 32 MiB` input size, `<= 64 MiB` cumulative ZIP decompression, `<= 100:1` entry inflation ratio, `<= 2,000` ZIP entries, and upfront `<!DOCTYPE` / `<!ENTITY` XML rejection.
   - Extracts raw `<v>` cached literals, `<f>` formula expressions, `xl/calcChain.xml` state, residual Excel error tokens (`#DIV/0!`, `#REF!`, `#VALUE!`, `#NAME?`, `#N/A`), and `xl/styles.xml` `numFmt` display decimal precision (preventing false GRIM triggers on unrounded IEEE-754 float caches).
3. **Empirically Calibrated Tier-2 Duplicate Sub-Vector Triage (`truthlens_openaudit/duplicate_blocks.py`)**:
   - Incorporates a 5-class deterministic semantic suppressor calibrated on 25+ Open-Access *Nature Portfolio* multi-sheet workbooks (`> 6.6M` evaluated numeric cells) to suppress benign scientific reuse: (i) single-comparison `pvalue == p.adjust` identity, (ii) monotonic physical coordinate grids (`mV`, `Q [1/A]`, `nm`, `t`), (iii) shared `t = 0` or pre-divergence baselines, (iv) low-cardinality survival/enrichment step functions, and (v) explicit Main-to-Supplementary reference cohort replots.
   - Isolates remaining high-entropy cross-header matches (`W >= 6` or `n = 3..5` with `>= 5` significant digits) strictly to `TIER2_MANUAL_TRIAGE` (never conflated with Tier-1 deterministic mismatches).
4. **Zero-Copyright `T0` Structural Snapshot & In-Place Replacement Diffing (`truthlens_openaudit/t0_snapshot.py`)**:
   - Generates copyright-safe structural JSON fingerprints (per-file, per-sheet, and per-column SHA-256 digests + optional DigiCert `RFC 3161` `.tsr` timestamping) and detects post-publication silent workbook overwrites via `openaudit diff-snapshot`.

---

## 2. Verification Matrix Summary (`579` Deterministic Vectors)

| Suite ID | Verification Domain | Vector Count | Reference Oracle / Comparator | Verified Gate Criterion |
| :--- | :--- | ---: | :--- | :--- |
| **`V1-GRIM`** | Single & multi-item (`k=1..3`) GRIM dual-rounding & effective-domain boundaries | `212` | Exhaustive 50-digit `Decimal` oracle & published Brown & Heathers (2017) tables | `100%` match; `0` rounding-convention false positives |
| **`V2-GRIMMER`** | Full-interval `[S_min, S_max]` GRIMMER (`SD` & `SEM`, `ddof in {0,1}`, `>20` candidate sums) | `160` | Un-truncated brute-force integer sum-of-squares enumeration (`N=5..89`) | `100%` match; `P0-3` wide-interval index `>20` regression `PASS` |
| **`V3-SPRITE`** | Bounded `[L, U]^N` exact feasibility & `>12` `(S, Q)` pair traversal | `60` | Bounded combinatorial lattice verification + witness sum/sq check | `100%` exact equivalence; `P0-4` pair-15 witness recovery `PASS` |
| **`V4-OOXML`** | `numFmt` decimal & `%` exclusion, `<f>/<v>` cache desync, `#DIV/0!` residual check, streaming spoofed-ZIP & UTF-16/UTF-32 XXE rejection | `66` | `openpyxl` (when `--require-external`) + crafted adversarial OOXML ZIP/XML corpus | `100%` concordance on valid sheets; `100%` fail-closed block on bombs/XXE |
| **`V5-D3-CALIB`** | 5-class `D3` benign reuse suppressors & heterogeneous high-entropy `TIER2_MANUAL_TRIAGE` | `40` | Synthetic defect-injection suite + 5 empirical benign reuse archetypes | `100%` positive recall; `0` Tier-1 auto-alerts |
| **`V6-T0-TSA`** | Zero-copyright `T0` snapshot diffing, strict `https://` (`TLS >= 1.2`), and ASN.1 DER `PKIStatus` + `MessageImprint` verification | `41` | Crafted valid/forged ASN.1 DER `TimeStampResp` & multi-version `.xlsx` diff suite | `100%` fail-closed rejection on forged/HTTP TSR; `0` raw value retention |
