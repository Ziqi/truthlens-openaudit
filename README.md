<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# TruthLens OpenAudit (`truthlens-openaudit` v0.3.0)

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17730/badge)](https://www.bestpractices.dev/projects/17730) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Ziqi/truthlens-openaudit/badge)](https://securityscorecards.dev/viewer/?uri=github.com/Ziqi/truthlens-openaudit) [![PyPI version](https://img.shields.io/pypi/v/truthlens-openaudit?color=0284c7&label=PyPI%20%28PEP%20740%29)](https://pypi.org/project/truthlens-openaudit/0.3.0/) [![SLSA 3](https://img.shields.io/badge/SLSA-Level_3-16a34a.svg)](https://github.com/Ziqi/truthlens-openaudit/attestations) [![Zenodo Record](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://zenodo.org/records/24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B_stdlib_only-334155.svg)](pyproject.toml) [![REUSE compliant](https://img.shields.io/badge/REUSE-3.3_compliant-15803d.svg)](REUSE.toml)

Deterministic, offline, **zero-dependency** (`Python >= 3.10` standard library only) pre-submission preflight linter, cross-layer reproducibility toolkit, and Model Context Protocol (`MCP`) server for scientific Source Data workbooks (`.xlsx`), GraphPad Prism projects (`.pzfx`/`.prism`), summary tables (`.csv`/`.tsv`/`.json`), vector bar-dot PDF panels (`.pdf`), binary instrument headers (`.abf`/`.fcs`), and publication snapshots.

## Scientific Neutrality & Epistemic Boundaries

TruthLens OpenAudit outputs **strictly objective arithmetic, structural, and cryptographic observations** — never accusations, intent attribution, or adjudicative labels:

- All numeric checks document rounding conventions (`ROUND_HALF_UP` & `ROUND_HALF_EVEN`), denominator conventions (`N-1` & `N`), and benign alternative explanations (non-integer scales, missing values, transforms, or software export defaults).
- When search domains or pair budgets exceed deterministic bounds, OpenAudit reports `INCONCLUSIVE_DOMAIN_TOO_WIDE` or `INCONCLUSIVE_BUDGET_LIMITED` instead of emitting `GRANULARITY_MISMATCH`.
- Duplicate numeric block scans suppress five documented benign scientific reuse patterns and route heterogeneous high-entropy blocks strictly to `TIER2_MANUAL_TRIAGE` (zero Tier-1 automatic alerts).

## Core Capabilities

1. **Exact 50-Digit Decimal GRIM / GRIMMER / SPRITE (`truthlens_openaudit.grim`)**
   - Closed integer feasible sum intervals (`[s_min, s_max]`) with zero `[:20]` truncation.
   - Exhaustive GRIMMER parity & Cauchy-Schwarz checking across sample (`ddof=1`) and population (`ddof=0`) denominators, `SD` and `SEM`, and multi-item scales (`k >= 1`).
   - Exhaustive bounded SPRITE verification with `O(1)` `[N*L, N*U]` / `[Q_min, Q_max]` pruning and deterministic DFS witness construction (zero `[:12]` pair truncation).
2. **Closed-Interval Test-Statistic $\leftrightarrow p$ Verifier (`openaudit stat-verify`)**
   - Pure-stdlib log-space Lentz continued-fraction incomplete Beta and Gamma evaluators (`< 1e-13` precision) checking $(t, F, \chi^2, r, z, \mathrm{df}) \leftrightarrow p$ closed rounding intervals and inline APA-formatted manuscript strings, distinguishing `DECISION_ERROR_AT_ALPHA_005` from rounding conventions and one-tailed hypotheses.
3. **Hardened OOXML, GraphPad Prism & Pre-Submission Linter (`openaudit lint` & `openaudit prism-lint`)**
   - ZIP-bomb defense (`<= 32 MiB` file, `<= 64 MiB` uncompressed, `<= 2,000` entries, `<= 100:1` ratio) and anti-XXE XML guard (rejects `<!DOCTYPE` / `<!ENTITY`).
   - Parses `xl/styles.xml` built-in and custom `numFmt` display decimals (`decimals_source: "numfmt" | "literal" | "explicit"`).
   - Supports `--post-correction-check` erratum final gate (formula errors `#DIV/0!`/`#REF!`/`#VALUE!`/`#NAME?`/`#N/A`, compound `SEM = STDEV.S/SQRT(COUNT)` / `MEDIAN` / cross-sheet `'Sheet 1'!B2` `<f>`/`<v>` cache desync, hardcoded breaks in formula columns, summary row Mean/SD recomputation, and GRIM/GRIMMER mismatches).
   - Audits GraphPad Prism XML (`.pzfx`) and Prism 9/10 ZIP (`.prism`) files in memory for data points flagged `Excluded="1"` and fixed nonlinear curve-fit parameter bounds (e.g., `Top = 1.0` or `Bottom = 0.0`).
4. **Cross-Layer PDF Vector Plot & Binary Instrument Header Checks (`openaudit plot-selfcheck` & `openaudit trace-header`)**
   - `plot-selfcheck`: Tracks PDF `/FlateDecode` `q/Q/cm` CTM affine transformations and `/Rotate` metadata on single-panel `Bar + Dot + ErrorBar` vector figures to verify bar-height vs. overlaid scatter-centroid and error-bar symmetry (safely abstaining on clipping masks or nested XObjects).
   - `trace-header`: Read-only binary header verification for Axon `.abf` (`ABF ` v1.x & `ABF2` v2.x) electrophysiology recordings and Flow Cytometry Standard `.fcs` (`FCS2.0`–`FCS3.2`) files against physical payload byte lengths.
5. **Five-Class Benign Scientific Reuse Suppressor (`D3` diagnostic module, `openaudit duplicates`)**
   - Automatically recognizes and suppresses: (1) `p` vs `padj`/`FDR` identity, (2) monotonic arithmetic/geometric axis grids, (3) shared `t=0` / pre-differentiation baseline prefixes, (4) low-cardinality step/count sequences (e.g. Kaplan-Meier steps), and (5) cross Main-Fig vs Supplementary shared cohort reference re-plots (`INFO_SHARED_COHORT_REPLOT`).
   - Routes heterogeneous high-entropy blocks (length `>= 6`, or small-sample `n = 3..5` with `>= 5` non-zero significant digits and unique ratio `>= 0.8`) strictly to `TIER2_MANUAL_TRIAGE`.
6. **Value-Free `T0` Structural Fingerprints & In-Place Diff (`openaudit snapshot-t0` / `diff-snapshot`)**
   - Captures SHA-256 digests per file, worksheet, and numeric column vector without retaining copyrighted table values, with optional pure-stdlib RFC 3161 TSA timestamping (`--tsa`, graceful offline fallback).
   - Pinpoints exact modified worksheets and columns when a published supplementary file is updated in place.
7. **Read-Only Stdio MCP Server (`openaudit mcp` / `openaudit-mcp`) & Composite GitHub Action (`action.yml`)**
   - Zero-dependency JSON-RPC 2.0 Model Context Protocol server exposing **9 structured verification tools** (`check_grim_grimmer_sprite`, `verify_stat_triplet`, `lint_source_data`, `audit_prism_project`, `check_pdf_bar_dot_geometry`, `inspect_trace_header`, `scan_duplicate_blocks`, `create_t0_snapshot`, `diff_t0_snapshot`), plus a zero-network Composite GitHub Action (`uses: Ziqi/truthlens-openaudit@v0.3.0`) for laboratory pre-submission repositories.

## Quickstart

```bash
# Single GRIM / GRIMMER / SPRITE check
openaudit grim 3.00 5 --sd 1.58 --min 1 --max 5

# Closed-interval test-statistic <-> p-value check (single or inline APA text)
openaudit stat-verify --stat-type t --df1 24 --stat 2.06 --p "= 0.020"
openaudit stat-verify --text "We observed F(2, 27) = 4.12, p = .027 and t(18) = 2.10, p = .010."

# Offline pre-submission lint + erratum final gate (.xlsx / .csv / .json)
openaudit lint source_data.xlsx --post-correction-check --format markdown

# Read-only GraphPad Prism (.pzfx / .prism), PDF bar-dot, and .abf/.fcs header checks
openaudit prism-lint experiment_curves.pzfx
openaudit plot-selfcheck fig2a_panel.pdf
openaudit trace-header recording_01.abf

# D3 duplicate block scan with benign suppression
openaudit duplicates fig1_source.xlsx supp_source.xlsx

# Zero-copyright T0 structural snapshot & diff
openaudit snapshot-t0 published_v1.xlsx --doi 10.1038/example -o t0_snapshot.json
openaudit diff-snapshot t0_snapshot.json published_v2.xlsx

# Start read-only JSON-RPC 2.0 MCP server (9 tools)
openaudit mcp
```

### GitHub Action (Offline Pre-Submission Check)

```yaml
- uses: Ziqi/truthlens-openaudit@v0.3.0
  with:
    target: ./source_data
    post-correction-check: 'true'
```

## Reproducible Builds, SBOM & Verification

```bash
# Build bit-for-bit reproducible openaudit.pyz, wheel & sdist and verify twice
python3 scripts/build_reproducible.py --all-dists --dist-dir dist --verify

# Generate and verify deterministic SPDX 2.3 JSON SBOM
python3 scripts/generate_spdx_sbom.py --verify --require-dists

# Run 774 deterministic verification vectors
python3 scripts/verify_cross_tool_openaudit.py

# Run deterministic zero-dependency parser fuzzing harness (5,000 rounds)
python3 tests/fuzz_parsers.py --stdlib --iterations 5000
```

## Empirical Calibration & Verification Summary

- **Zero-Truncation Arithmetic & Security Verification**: `scripts/verify_cross_tool_openaudit.py` verifies **774 deterministic vectors** across GRIM dual rounding (`212`), GRIMMER sample/population denominators (`160`), SPRITE bounded feasibility & budget honesty (`60`), OOXML `numFmt` / percentage / streaming ZIP-bomb / UTF-16/UTF-32 XXE / post-correction defenses (`66`), D3 benign reuse suppression (`40`), T0 snapshots & strict HTTPS/ASN.1 DER RFC 3161 verification (`41`), closed-interval `stat-verify` Lentz CDFs (`109`), GraphPad Prism `.pzfx`/`.prism` & compound `.xlsx` formulas (`19`), and PDF CTM vector `plot-selfcheck` + `.abf`/`.fcs` binary trace headers (`67`). See [`VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md`](./VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md).
- **D3 Five-Class Benign Suppression & Wild Cross-Layer Calibration**: Evaluated on a 20-article multi-journal Source Data corpus (4.738M numeric cells), the five benign reuse suppressors (`D3`) reduce control-article noise pairs from `497 -> 35` (**92.96% noise reduction**). Clean-room Open-Access calibration across **40 wild files** (`11` `.xlsx` + `9` vector `.pdf` + `4` `.pzfx` + `2` `.prism` + `4` Axon `.abf` v1/v2 + `3` `.fcs` 3.0 + `7` PMC statistical texts = `40` files across `33` public records, `2,455,539` scanned cells; DigiCert `RFC 3161` TSA `0x2BE0C8F3F5FB37F69A1905CCB946898B`) recorded `0` unhandled parser exceptions and `0` Tier-1 alerts upon manual verification.
- **Benchmark Case 03 (`OA-BENCH-01`, AI Technical Report & Leaderboard Audit)**: Auditing **`17` official open-weights LLM repositories (`62` evaluation tables, `2,060` numeric cells)** in `< 0.5 s` observed: (i) on fixed-size integer benchmarks (`14` cells), `13/14` are consistent with single-pass `pass@1` ($R=1$), while one (`GLM-4-9B-Chat` Table 1 `HumanEval = 71.8` at $N=164$) is infeasible at $R=1..3$ and first becomes feasible at $R=4$ sample runs ($471/656 = 71.80\%$); (ii) on macro-average summaries (`27` cells), `20/27` match post-rounding means, `1/27` (`Phi-3.5-mini-instruct` Table 1 `47.9` vs displayed mean `47.95`, feasible `[47.90, 48.00]`) is reconciled via pre-rounding interval propagation, and `6/27` fall outside the closed feasible interval of their displayed components (e.g., `Phi-3.5-mini-instruct` Table 13 `Llama-3.1-8B-Instruct`: reported `29.29` vs feasible `[33.3725, 33.3975]`). See [`benchmarks/AI_LEADERBOARD_BENCHMARK_REPORT_2026.md`](./benchmarks/AI_LEADERBOARD_BENCHMARK_REPORT_2026.md).
- **Sub-Millisecond Value-Free `T0` Diff**: Structural column-vector SHA-256 diffing pinpoints exact modified worksheets and columns in `< 1 ms` (`0.389 ms` measured across a 22-sheet workbook) with zero raw cell retention.
- **Coverage, Assurance & Fuzzing**: Enforces `>= 92%` statement coverage and `>= 85%` branch coverage via `coverage.py` (**95.17% statement / 88.19% branch**), 5,000-iteration structure-aware stdlib fuzzing (`tests/fuzz_parsers.py`), ClusterFuzzLite / Atheris continuous fuzzing, a NIST IR 7608 security assurance case ([`SECURITY_ASSURANCE_CASE.md`](./SECURITY_ASSURANCE_CASE.md)), and JOSS manuscript sources ([`paper/paper.md`](./paper/paper.md)).

## Benchmark Case 01 (`reproduce.py`) & Citable Technical Note

![Case 01 3-Step Visual Summary](figures/fig_first_principles_en.png)

Alongside the general-purpose `openaudit` CLI and `openaudit-mcp` server, this repository preserves the standalone, zero-dependency reproduction script [`reproduce.py`](./reproduce.py) and DigiCert `RFC 3161` timestamped provenance manifests ([`provenance/`](./provenance/)) for **Benchmark Case 01** (`10.1038/s41586-026-10661-x`, 10 official workbooks / 56,471 numeric cells calibrated against 15 anonymized Open-Access control articles / 3,138,692 scanned cells / 107,208 paired aligned cells):

```bash
python3 reproduce.py --self-test
python3 reproduce.py --out-dir ./repro_out
```

- **Citable Technical Note (`DOI: 10.5281/zenodo.24943547`):** [`TruthLens_OpenAudit_Technical_Note_2026_EN.pdf`](./TruthLens_OpenAudit_Technical_Note_2026_EN.pdf) · [https://zenodo.org/records/24943547](https://zenodo.org/records/24943547)
- **Open-Science Lab Index:** [MatrixStone Labs](https://matrixstone.xcore.bot) (`Conflict of Interest: None — independent unfunded methodological toolkit`).

## License

MIT License — see [`LICENSE`](./LICENSE) and [`REUSE.toml`](./REUSE.toml).
