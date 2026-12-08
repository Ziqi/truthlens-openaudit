<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# TruthLens OpenAudit (`truthlens-openaudit` v0.2.0)

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17730/badge)](https://www.bestpractices.dev/projects/17730) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Ziqi/truthlens-openaudit/badge)](https://securityscorecards.dev/viewer/?uri=github.com/Ziqi/truthlens-openaudit) [![PyPI version](https://img.shields.io/pypi/v/truthlens-openaudit?color=0284c7&label=PyPI%20%28PEP%20740%29)](https://pypi.org/project/truthlens-openaudit/0.2.0/) [![SLSA 3](https://img.shields.io/badge/SLSA-Level_3-16a34a.svg)](https://github.com/Ziqi/truthlens-openaudit/attestations) [![Zenodo Record](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://zenodo.org/records/24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B_stdlib_only-334155.svg)](pyproject.toml) [![REUSE compliant](https://img.shields.io/badge/REUSE-3.3_compliant-15803d.svg)](REUSE.toml)

Deterministic, offline, **zero-dependency** (`Python >= 3.10` standard library only) pre-submission verifier and reproducibility toolkit for scientific Source Data workbooks (`.xlsx`), summary tables (`.csv`/`.tsv`/`.json`), and publication snapshots.

## Scientific Neutrality & Epistemic Boundaries

TruthLens OpenAudit outputs **strictly objective arithmetic, structural, and cryptographic observations** — never accusations, intent attribution, or misconduct determinations:

- All numeric checks document rounding conventions (`ROUND_HALF_UP` & `ROUND_HALF_EVEN`), denominator conventions (`N-1` & `N`), and benign alternative explanations (non-integer scales, missing values, transforms, or software export defaults).
- When search domains or pair budgets exceed deterministic bounds, OpenAudit honestly reports `INCONCLUSIVE_DOMAIN_TOO_WIDE` or `INCONCLUSIVE_BUDGET_LIMITED` rather than fabricating `GRANULARITY_MISMATCH`.
- Duplicate numeric block scans suppress five documented benign scientific reuse patterns and route heterogeneous high-entropy blocks strictly to `TIER2_MANUAL_TRIAGE` (zero Tier-1 automatic alerts).

## Core Capabilities

1. **Exact 50-Digit Decimal GRIM / GRIMMER / SPRITE (`truthlens_openaudit.grim`)**
   - Closed integer feasible sum intervals (`[s_min, s_max]`) with zero `[:20]` truncation.
   - Exhaustive GRIMMER parity & Cauchy-Schwarz checking across sample (`ddof=1`) and population (`ddof=0`) denominators, `SD` and `SEM`, and multi-item scales (`k >= 1`).
   - Exhaustive bounded SPRITE verification with `O(1)` `[N*L, N*U]` / `[Q_min, Q_max]` pruning and deterministic DFS witness construction (zero `[:12]` pair truncation).
2. **Hardened OOXML & Pre-Submission Linter (`openaudit lint`)**
   - ZIP-bomb defense (`<= 32 MiB` file, `<= 64 MiB` uncompressed, `<= 2,000` entries, `<= 100:1` ratio) and anti-XXE XML guard (rejects `<!DOCTYPE` / `<!ENTITY`).
   - Parses `xl/styles.xml` built-in and custom `numFmt` display decimals (`decimals_source: "numfmt" | "literal" | "explicit"`).
   - Supports `--post-correction-check` erratum final gate (formula errors `#DIV/0!`/`#REF!`/`#VALUE!`/`#NAME?`/`#N/A`, `<f>`/`<v>` cache desync, hardcoded breaks in formula columns, summary row Mean/SD recomputation, and GRIM/GRIMMER mismatches).
3. **D3 Five-Class Benign Scientific Reuse Suppressor (`openaudit duplicates`)**
   - Automatically recognizes and suppresses: (1) `p` vs `padj`/`FDR` identity, (2) monotonic arithmetic/geometric axis grids, (3) shared `t=0` / pre-differentiation baseline prefixes, (4) low-cardinality step/count sequences (e.g. Kaplan-Meier steps), and (5) cross Main-Fig vs Supplementary shared cohort reference re-plots (`INFO_SHARED_COHORT_REPLOT`).
   - Routes heterogeneous high-entropy blocks (length `>= 6`, or small-sample `n = 3..5` with `>= 5` non-zero significant digits and unique ratio `>= 0.8`) strictly to `TIER2_MANUAL_TRIAGE`.
4. **Zero-Copyright `T0` Structural Fingerprints & In-Place Diff (`openaudit snapshot-t0` / `diff-snapshot`)**
   - Captures SHA-256 digests per file, worksheet, and numeric column vector without retaining copyrighted table values, with optional pure-stdlib RFC 3161 TSA timestamping (`--tsa`, graceful offline fallback).
   - Pinpoints exact modified worksheets and columns when publishers perform silent in-place file replacements.
5. **Read-Only Stdio MCP Server (`openaudit mcp` / `openaudit-mcp`)**
   - Zero-dependency JSON-RPC 2.0 Model Context Protocol server exposing 5 structured verification tools.

## Quickstart

```bash
# Single GRIM / GRIMMER / SPRITE check
openaudit grim 3.00 5 --sd 1.58 --min 1 --max 5

# Offline pre-submission lint + erratum final gate
openaudit lint source_data.xlsx --post-correction-check --format markdown

# D3 duplicate block scan with benign suppression
openaudit duplicates fig1_source.xlsx supp_source.xlsx

# Zero-copyright T0 structural snapshot & diff
openaudit snapshot-t0 published_v1.xlsx --doi 10.1038/example -o t0_snapshot.json
openaudit diff-snapshot t0_snapshot.json published_v2.xlsx

# Start read-only JSON-RPC 2.0 MCP server
openaudit mcp
```

## Reproducible Builds, SBOM & Verification

```bash
# Build bit-for-bit reproducible openaudit.pyz, wheel & sdist and verify twice
python3 scripts/build_reproducible.py --all-dists --dist-dir dist --verify

# Generate and verify deterministic SPDX 2.3 JSON SBOM
python3 scripts/generate_spdx_sbom.py --verify --require-dists

# Run 520+ deterministic verification vectors
python3 scripts/verify_cross_tool_openaudit.py

# Run deterministic zero-dependency parser fuzzing harness
python3 tests/fuzz_parsers.py --stdlib --iterations 2500
```

## Empirical Calibration & Verification Summary

- **Zero-Truncation Arithmetic & Security Verification**: `scripts/verify_cross_tool_openaudit.py` verifies **579 deterministic vectors** across GRIM dual rounding (`212`), GRIMMER sample/population denominators (`160`), SPRITE bounded feasibility & budget honesty (`60`), OOXML `numFmt` / percentage / streaming ZIP-bomb / UTF-16/UTF-32 XXE / post-correction defenses (`66`), D3 benign reuse suppression (`40`), and T0 snapshots & strict HTTPS/ASN.1 DER RFC 3161 verification (`41`). See [`VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md`](./VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md).
- **D3 Five-Class Benign Suppression Ablation**: Evaluated on a 20-article multi-journal Source Data corpus (4.738M numeric cells), the five benign reuse suppressors reduce control-article noise pairs from `497 -> 35` (**92.96% noise reduction**) and control-article trigger rate from `60% -> 20%` while retaining 100% of true heterogeneous high-entropy review items.
- **Sub-Millisecond Zero-Copyright `T0` Diff**: Structural column-vector SHA-256 diffing pinpoints exact modified worksheets and columns in `< 1 ms` (`0.389 ms` measured across a 22-sheet workbook) with zero raw copyrighted cell retention.
- **Coverage, Assurance & Fuzzing**: Enforces `>= 92%` statement coverage and `>= 85%` branch coverage via `coverage.py` (currently **94.87% statement / 88.32% branch**), 2,500-iteration structure-aware stdlib fuzzing (`tests/fuzz_parsers.py`), ClusterFuzzLite / Atheris continuous fuzzing, a NIST IR 7608 security assurance case ([`SECURITY_ASSURANCE_CASE.md`](./SECURITY_ASSURANCE_CASE.md)), and JOSS manuscript sources ([`paper/paper.md`](./paper/paper.md)).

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
