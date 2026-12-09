---
title: 'TruthLens OpenAudit: A Zero-Dependency Python Framework for Deterministic Scientific Spreadsheet Consistency, Integer-Granularity Statistics, and Biophysical Curve-Fit Sensitivity Auditing'
tags:
  - Python
  - reproducible research
  - scientific data integrity
  - OOXML spreadsheets
  - GRIM
  - GRIMMER
  - SPRITE
  - meta-science
authors:
  - name: Ziqi Xiao
    affiliation: 1
affiliations:
 - name: MatrixStone Labs — TruthLens OpenAudit Initiative
   index: 1
date: 9 December 2026
bibliography: paper.bib
---
<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Summary

Leading scientific journals increasingly mandate the publication of raw figure-level `Source Data` spreadsheets (OOXML `.xlsx`) alongside manuscripts. While open data availability enables post-publication verification and pre-submission quality control, existing auditing scripts suffer from two opposing failure modes: naive string or metadata checks generate severe false-positive alarms on routine scientific workflows (such as formula-free Prism/R exports, non-sequential `sheetId` attributes, trailing decimal rounding, or shared control curves re-plotted across main and supplementary panels), whereas manual spot-checking misses subtle formula-cache desynchronizations, residual `#DIV/0!` errors in corrected supplements, or mathematically impossible integer-granularity summary means and standard deviations.

`TruthLens OpenAudit` (`truthlens-openaudit`) is an open-source (MIT), zero-dependency Python $\ge 3.10$ command-line toolkit, library, Composite GitHub Action, and Model Context Protocol (`MCP`) server designed for both **pre-submission laboratory self-auditing** (`openaudit lint`) and **reproducible cross-layer meta-science benchmarking**. Using only the Python standard library, it combines bounded streaming OOXML `<v>`/`<f>`/`numFmt` and compound-formula inspection, read-only GraphPad Prism (`.pzfx`/`.prism`) excluded-value and curve-fit constraint auditing, 50-digit `Decimal` full-interval `GRIM` [@Brown2017GRIM], `GRIMMER` [@Anaya2016GRIMMER], exact-pruning `SPRITE` [@Heathers2018SPRITE], and Lentz continued-fraction test-statistic $\leftrightarrow p$ (`stat-verify`) solvers, single-panel PDF vector `Bar+Dot+ErrorBar` geometry self-checks, binary `.abf`/`.fcs` instrument header verification, empirically calibrated benign-reuse suppression, Levenberg–Marquardt curve-fit sensitivity analysis, and copyright-safe `T0` structural SHA-256 / `RFC 3161` [@RFC3161] snapshot diffing.

# Statement of Need

Researchers, peer reviewers, and journal data editors lack a single, lightweight, air-gapped preflight linter (`pip install truthlens-openaudit` or single-file `openaudit.pyz`) that simultaneously checks spreadsheet container integrity and summary-table mathematical granularity without uploading unpublished manuscripts to third-party cloud servers or installing heavy compiled dependency trees. Furthermore, meta-science tools frequently conflate rounding conventions (`ROUND_HALF_UP` versus IEEE-754 `ROUND_HALF_EVEN`), sample versus population variance denominators ($N-1$ versus $N$), or Excel display formatting (`xl/styles.xml` `numFmt`) versus raw IEEE-754 cached floats, producing preventable false accusations.

`TruthLens OpenAudit` addresses these gaps through four principled engineering decisions:

1. **Zero-Truncation Interval Arithmetic & Dual-Convention Tolerance:** Unlike implementations that slice candidate integer sums before variance testing, `TruthLens OpenAudit` evaluates complete closed integer intervals $[S_{\min}, S_{\max}]$ across dual rounding modes and dual variance denominators, emitting explicit `INCONCLUSIVE_*` bounds rather than false mismatches whenever wide-domain inputs exceed enumeration budgets.
2. **Empirical Background Calibration Across $>6.6\times 10^6$ Open-Access Cells:** Auditing multi-sheet Open-Access life-science workbooks [@TruthLens2026Zenodo] established that zero live formulas (`46.7%`–`70.0%`), non-sequential `sheetId` attributes (`80.0%`–`90.0%`), trailing rounding (`3,387` raw `Levenshtein=1` hits), and five recurring sub-vector reuse archetypes (`pvalue == p.adjust`, monotonic physical axes, `t=0` baselines, discrete survival steps, and Main-to-Supplementary reference replots) are routine benign features that must be deterministically suppressed from Tier-1 alerts.
3. **Two-Sided Scientific Sensitivity & Mandatory Alternative Explanations:** Every diagnostic report separates Tier-1 deterministic mismatches from Tier-2 manual-triage cues, pairs numerical discrepancies with downstream model parameter sensitivity, and mandates a neutral three-part structure (*Observed Facts*, *Mathematical Tests*, *Legitimate Technical Alternative Explanations*) with zero inference of intent.
4. **Copyright-Safe `T0` Structural Snapshots:** Because publishers overwrite supplementary `.xlsx` files in place in up to `80%` of author corrections without versioned archival, `openaudit snapshot-t0` records column-level cryptographic digests and optional `RFC 3161` timestamps without storing copyrighted data.

# Acknowledgements

Supplementary PDF and JPEG `8BIM` container structure checks in benchmark case studies interoperate with `StarShield Forensics v0.4.1` [@Xiao2026StarShield]. This work is independent unfunded methodological research with no conflict of interest.

# References
