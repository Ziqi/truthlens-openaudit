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
    orcid: 0009-0009-8338-0363
    affiliation: 1
affiliations:
  - name: TruthLens OpenAudit Initiative
    index: 1
date: 15 December 2026
bibliography: paper.bib
---
<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Summary

Scientific journals, clinical trial registries (`ClinicalTrials.gov`), and machine-learning leaderboards increasingly publish multi-layer quantitative records—OOXML `Source Data` workbooks (`.xlsx` [@ECMA376]), GraphPad Prism archives (`.pzfx`/`.prism`), multi-panel vector PDF plots (`.pdf`), binary instrument recordings (`.abf`/`.fcs`), and registry JSON summaries. `TruthLens OpenAudit` (`truthlens-openaudit` v0.5.0) is an MIT-licensed, zero-dependency Python $\ge 3.10$ toolkit (`dependencies = []`) providing `19` CLI subcommands, a Python API, an offline Composite GitHub Action, and a `19`-tool read-only Model Context Protocol (`MCP`) server for pre-submission laboratory self-auditing and reproducible meta-science research:

- **Exact Granularity, Distributional, SEM & Clinical Solvers:** Exact rational pre-image `GRIM` [@Brown2017GRIM] across seven elementary rounding modes (strict informativeness $Nk < 10^d$), Diophantine-complete `GRIMMER` [@Anaya2016GRIMMER] ($N \in \{1..4\}$ quadratic realizability and orthogonal sample $N-1$ vs. population $N$ `POPULATION_SD_ONLY` triage), zero-recursion frequency-simplex `CLOSURE`/`SPRITE` [@Heathers2018SPRITE; @Jung2025Unsum] with `horns` dispersion and quartile envelopes, exact $O(1)$ binary `DEBIT` [@Heathers2019DEBIT], finite-$N$ continuous `TIDES` bounds [@Jung2025Strait], modified Lentz and Temme/Peizer–Pratt saddle-point evaluators [@Press2007NR; @Temme1979Gamma; @PeizerPratt1968] for $(t, F, \chi^2, Q, r, z) \leftrightarrow p$, $\eta_p^2$ cross-locks, and two-group Student/Welch/Fisher checks (`stat-verify`), 50-digit Cauchy–Schwarz and $O(k \log k)$ water-filling `SEM CR/AVE` feasibility (`sem-verify`), cross-precision `table-reconcile`, and `ClinicalTrials.gov` v2 Clopper–Pearson inversion (`clinical-verify` [@Clopper1934]).
- **Container, PRNG, Vector-Plot & Provenance Auditors:** Streaming anti-zip-bomb/XXE OOXML `<v>`/`<f>`/`numFmt` and erratum stacked-subtable auditing (`lint`), Prism exclusion asymmetry checks (`prism-lint`), 8-stream PRNG period verification with 2D categorical `Plot Jitter` orthogonal geometric exemption (`rng-verify`), bounded multi-panel PDF subplot-to-spreadsheet affine registration (`plot-reconcile`, `plot-selfcheck`) and 64-point affine dihedral vector polyline reuse fingerprinting (`curve-reuse`), Levenberg–Marquardt curve-fit sensitivity [@More1978LM], binary `.abf`/`.fcs` header checks (`trace-header`), five-class benign duplicate-reuse suppression (`duplicates`), and RFC 6962 Merkle watch ledgers (`watch-ledger` [@RFC6962]) anchored via `RFC 3161` timestamps [@RFC3161] with zero raw cell retention.

# Statement of Need

Researchers, medical writers, and peer reviewers need a deterministic, air-gapped preflight linter (`pip install truthlens-openaudit` or single-file `openaudit.pyz`) that checks spreadsheet containers, statistical prose, clinical and psychometric tables, and vector figures together without uploading confidential manuscripts to external servers or installing compiled C/Fortran/Rust stacks. Exposing exact rational and 50-digit interval solvers via a read-only `stdio` `MCP` server (enforcing string-typed decimal literals) also decouples unstructured LLM document parsing from deterministic mathematical verification.

# State of the Field

Existing consistency packages primarily target scalar summaries in R: `statcheck` [@Nuijten2016Statcheck] recomputes inline APA $p$-values, `scrutiny` [@Jung2024Scrutiny] provides a general R framework for `GRIM`/`GRIMMER`/`DEBIT` and rounding simulation, `rsprite2` [@Wallrich2024Rsprite2] reconstructs heuristic `SPRITE` distributions, `unsum` [@Jung2025Unsum] enumerates exhaustive `CLOSURE` sets in Rust/R, and `strait` [@Jung2025Strait] bounds continuous `TIDES` intervals. Conversely, general Python libraries (`SciPy`, `PyMuPDF`, `openpyxl`) either ship compiled C/C++ extensions or coerce raw OOXML `<v>` strings into binary `float` values upon load.

| Capability | `truthlens-openaudit` (`v0.5.0`) | `scrutiny` | `rsprite2` | `unsum` (`CLOSURE`) | `strait` (`TIDES`) | `statcheck` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Zero-dependency Python CI & `19`-tool `MCP` | Yes | No (R) | No (R) | No (R+Rust) | No (R) | No (R) |
| `GRIM` (7 modes) + Diophantine `GRIMMER` ($N \ge 1$) | Yes | Yes | No | No | No | No |
| Zero-recursion bounded `CLOSURE`/`SPRITE` + `horns` | Yes | No | Heuristic | Exhaustive | No | No |
| Binary `DEBIT` + finite-$N$ continuous `TIDES` | Yes | `DEBIT` | No | No | `TIDES` | No |
| $(t,F,\chi^2,Q,r,z)$, two-group $\leftrightarrow p$ & `SEM CR/AVE` | Yes | No | No | No | No | APA text |
| `.xlsx`, `.pzfx`, vector `.pdf` `curve-reuse`, PRNG+jitter, `CT.gov` | Yes | No | No | No | No | PDF text |

# Software Design

All parsers enforce streaming zip-bomb, anti-XXE, symlink, and acyclic PDF `Form XObject` expansion budgets (`depth <= 8`, `expansions <= 512`), structured exit codes (`INPUT_ERROR` `2`, `ENGINE_LIMIT` `3`), and bounded discrete search (`N <= 100,000`). Version `0.5.0` passes `1,525` cross-tool verification vectors, `52` shared Node.js/Python Golden parity vectors across six browser solvers, `57` unit tests, `5,000` stdlib fuzzing rounds, and `95.11%` statement / `89.31%` branch coverage (OpenSSF Best Practices Silver `#17730`, Scorecard `8.0/10`, Ed25519 + SLSA Level 3). Outer PDF incremental-revision (`%%EOF` / `/ObjStm`) and `8BIM` triage interoperate via clean file-format handoff (`0%` shared code) with `StarShield Forensics` [@Xiao2026StarShield].

# Research Impact Statement

Across `13` DigiCert `RFC 3161`-timestamped waves auditing `10,613` strictly deduplicated public records (`14,390,211+` primary cells)—comprising the frozen `906`-record `v0.4.1` baseline anchor (`632` records / `10,333,677` cells [@TruthLens2026Zenodo] plus `274` out-of-sample records in `OAC-007..009`, alongside a `20`-article, `4,738,000`-cell duplicate-reuse ablation corpus achieving `92.96%` noise reduction) and `OAC-010..014A` multi-domain expansion (`6,972` `ClinicalTrials.gov` trials, `277` AI/LLM evaluation reports where `85.9%` of off-lattice scores are benignly explained by `avg@R` multi-seed averaging or two-stage rounding, `445` `.xlsx/.pzfx` supplementary tables across `3.36M+` cells with `0` unexplained PRNG false alerts, and `200` four-discipline vector PDFs with `6,020` polyline comparisons and `0` crashes)—the toolkit validated high-specificity domain guards. Every diagnostic mandates a neutral three-part output (*Observed Facts*, *Multi-Convention Mathematical Tests*, *Benign Technical Explanations*) with `UNINFORMATIVE_GRANULARITY` and `INCONCLUSIVE_*` abstention outside decidable bounds. Methodological comments generated with `TruthLens OpenAudit` are archived on PubPeer, and `PEP 740`-attested releases are distributed on Official PyPI.

# AI Usage Disclosure

Generative AI coding and editorial assistants were used under human supervision during test scaffolding, copy-editing, and adversarial review. All mathematical solvers, container parsers, verification vectors (`1,525/1,525`), and empirical outputs were deterministically verified under direct human engineering review; the `truthlens-openaudit` runtime executes `100%` deterministic symbolic Python standard-library code with zero generative AI calls.

# Acknowledgements

We thank Dr. Lukas Wallrich (`rsprite2`) for insightful live testing feedback regarding default sample-versus-population standard-deviation diagnostics and high-$N$ recursion elimination. `TruthLens OpenAudit` (`<= v0.5.0`) was developed as independent unfunded research with no conflict of interest (prospective open-science grant proposals for future `v0.6+` extensions are currently under review).

# References
