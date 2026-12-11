---
title: 'TruthLens OpenAudit: Zero-Dependency Deterministic Verification of Scientific Data Artifacts'
tags:
  - Python
  - reproducible research
  - scientific data verification
  - OOXML spreadsheets
  - clinical trials
  - GRIM
  - Model Context Protocol
  - meta-science
authors:
  - name: Ziqi Xiao
    affiliation: 1
affiliations:
  - name: TruthLens OpenAudit Initiative
    index: 1
date: 11 December 2026
bibliography: paper.bib
---
<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Summary

Scientific journals, public clinical trial registries (`ClinicalTrials.gov`), and machine-learning leaderboards increasingly publish multi-layer quantitative records—OOXML `Source Data` workbooks (`.xlsx` [@ECMA376]), GraphPad Prism archives (`.pzfx`/`.prism`), multi-panel vector PDF plots (`.pdf`), binary instrument recordings (`.abf`/`.fcs`), and registry JSON summaries. `TruthLens OpenAudit` (`truthlens-openaudit` v0.4.0) is an MIT-licensed, zero-dependency Python $\ge 3.10$ toolkit (`dependencies = []`) providing `14` CLI subcommands, a Python API, an offline Composite GitHub Action, and a `13`-tool read-only Model Context Protocol (`MCP`) server for pre-submission laboratory self-auditing and reproducible meta-science research:

- **Granularity, Statistical & Clinical Interval Solvers:** 50-digit `Decimal` closed-interval `GRIM` [@Brown2017GRIM], `GRIMMER` [@Anaya2016GRIMMER], and untruncated `SPRITE` [@Heathers2018SPRITE] checks; log-space modified Lentz continued-fraction evaluators [@Press2007NR] for $(t, F, \chi^2, r, z) \leftrightarrow p$ and $\eta_p^2$ cross-locks (`stat-verify`); cross-precision table reconciliation (`table-reconcile`); and `ClinicalTrials.gov` v2 longitudinal denominator and exact binomial confidence-interval inversion (`clinical-verify` [@Clopper1934]).
- **Container, Vector-Plot & Provenance Auditors:** Streaming anti-zip-bomb/XXE OOXML `<v>`/`<f>`/`numFmt` and erratum stacked-subtable auditing (`lint`), Prism exclusion asymmetry checks (`prism-lint`), bounded multi-panel PDF subplot-to-spreadsheet affine registration (`plot-reconcile`, `plot-selfcheck`), Levenberg–Marquardt curve-fit sensitivity [@More1978LM], binary `.abf`/`.fcs` header checks (`trace-header`), five-class benign duplicate-reuse suppression (`duplicates`), and RFC 6962 Merkle watch ledgers (`watch-ledger` [@RFC6962]) storing column SHA-256 digests (no raw cell values) anchored via `RFC 3161` timestamps [@RFC3161].

# Statement of Need

Researchers, medical writers, and peer reviewers need a deterministic, fully offline preflight linter (`pip install truthlens-openaudit` or single-file `openaudit.pyz`) that checks spreadsheet containers, statistical text, clinical tables, and vector figures together without uploading confidential manuscripts to external servers or installing compiled C/Fortran stacks. Moreover, because large language models (LLMs) frequently hallucinate tail probabilities and rounding bounds in token space, exposing exact 50-digit interval solvers via a read-only `stdio` `MCP` server decouples unstructured document parsing from deterministic mathematical verification.

# State of the Field

Existing open-source consistency tools primarily operate within R on extracted scalar summaries: `statcheck` [@Nuijten2016Statcheck] recomputes APA $p$-values from regular-expression text matches, `scrutiny` [@Jung2024Scrutiny] provides a rigorous R framework for `GRIM`/`GRIMMER` and rounding-bound simulation, and `rsprite2` [@Wallrich2024Rsprite2] reconstructs discrete `SPRITE` [@Heathers2018SPRITE] distributions in R. Conversely, general Python libraries target separate single-layer tasks without domain-calibrated scientific verification rules: `SciPy` and `PyMuPDF` ship compiled C/C++ extensions, whereas pure-Python `openpyxl` converts raw XML `<v>` numeral strings into binary `float`/`int` objects upon load.

`TruthLens OpenAudit` complements the R meta-science ecosystem by bringing `scrutiny`-compatible dual-rounding (`ROUND_HALF_UP` and IEEE-754 `ROUND_HALF_EVEN`) and dual-denominator ($N-1$ and $N$) interval arithmetic natively into zero-dependency Python CI/CD and `MCP` agent workflows, while directly inspecting raw OOXML `<v>` literals, Prism archives, `ClinicalTrials.gov` v2 JSON longitudinal denominators, and multi-panel vector PDF affine geometry.

# Software Design

All container parsers enforce streaming zip-bomb, anti-XXE, symlink, and acyclic PDF `Form XObject` expansion budgets (`depth <= 8`, `expansions <= 512`). Version `0.4.0` passes `1,049` cross-tool verification vectors, `5,000` structure-aware stdlib fuzzing rounds, and `95.60%` statement / `88.01%` branch coverage (OpenSSF Best Practices Silver `#17730`, Scorecard `8.0/10`). Outer PDF incremental-revision (`%%EOF` / `/ObjStm`) and `8BIM` metadata triage interoperate with `StarShield Forensics v0.4.1` [@Xiao2026StarShield].

# Research Impact Statement

Auditing `632` unique public biomedical, clinical (`78` trials), materials, psychology, and AI (`61` reports) records (`10,333,677` primary cells [@TruthLens2026Zenodo])—plus a `20`-article, `4,738,000`-cell duplicate-reuse ablation corpus (`92.96%` background noise reduction)—established quantitative false-positive guards (`0` Tier-1 false alerts across `40` wild multi-modal files). Every diagnostic mandates a neutral three-part output (*Observed Facts*, *Dual-Convention Mathematical Tests*, *Benign Technical Explanations*) with explicit `INCONCLUSIVE_*` abstention outside decidable bounds. Post-publication methodological notes generated and verified with `TruthLens OpenAudit` have passed independent human moderation on PubPeer, and the package is distributed on Official PyPI (`PEP 740` attested) for laboratory CI and `MCP` workflows.

# AI Usage Disclosure

Generative AI coding and editorial assistants were used under human supervision during test-case scaffolding, documentation copy-editing, and adversarial manuscript review. All core mathematical interval solvers, container parsers, verification vectors (`1,049/1,049`), and empirical outputs were deterministically verified and authored under direct human engineering review; the `truthlens-openaudit` runtime itself executes `100%` deterministic symbolic Python standard-library code with zero generative AI calls.

# Acknowledgements

`TruthLens OpenAudit` (`<= v0.4.0`) was developed as independent unfunded research with no conflict of interest (prospective open-science grant proposals for future `v0.5+` extensions are currently under review).

# References
