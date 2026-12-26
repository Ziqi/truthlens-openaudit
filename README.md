<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# TruthLens OpenAudit (`truthlens-openaudit` v0.5.0)

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17730/badge)](https://www.bestpractices.dev/projects/17730) [![PyPI version](https://img.shields.io/pypi/v/truthlens-openaudit?color=0284c7&label=PyPI)](https://pypi.org/project/truthlens-openaudit/) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE)

Offline, zero-dependency Python (`>= 3.10` standard library only, `dependencies = []`) CLI (`19` subcommands) and read-only `stdio` MCP server (`19` tools) for deterministic arithmetic, tabular, vector-figure, and container verification of scientific source data.

## Quickstart

```bash
pip install -U truthlens-openaudit

# Summary granularity (GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES)
openaudit grim 3.0 2 --sd 2.0 --min 1 --max 5
openaudit debit 0.30 0.48 10
openaudit tides 3.0 10 --min 1 --max 5 --sd 1.20 --bounds-type observed_range

# Test-statistic <-> p intervals, two-group summaries & SEM CR/AVE water-filling
openaudit stat-verify --type F --df1 1 --df2 17 --stat 3.57 --p 0.001
openaudit stat-verify --two-group --mean1 10.2 --sd1 2.1 --n1 30 --mean2 8.9 --sd2 2.3 --n2 30 --p 0.026
openaudit sem-verify --loadings 0.60,0.62,0.63 --cr 0.94 --ave 0.38

# PRNG + 2D Plot Jitter guard, vector curve reuse, plot/table & container checks
openaudit rng-verify ./Figure2_scatter.pdf
openaudit curve-reuse ./Fig3_Panels.pdf ./Supplement_Curves.pzfx
openaudit plot-reconcile ./Figure2_multipanel.pdf ./Source_Data/Fig2.xlsx
openaudit table-reconcile ./main_table.md ./appendix_detailed.csv
openaudit clinical-verify ./NCT05620823_v2.json
openaudit lint ./Source_Data.xlsx --post-correction-check --mask-author
openaudit watch-ledger init ./source_data --doi 10.1038/example -o t0_ledger.json
openaudit mcp
```

Offline GitHub Action (`action.yml`):

```yaml
- uses: Ziqi/truthlens-openaudit@v0.5.0
  with:
    target: ./source_data
    post-correction-check: 'true'
```

## Verification Modules (`19` CLI Subcommands & `19` MCP Tools)

Full mathematical bounds, MCP JSON-RPC schemas, and R/Rust ecosystem comparisons are documented in [`docs/CLI_REFERENCE.md`](docs/CLI_REFERENCE.md) (classroom worksheet: [`docs/teaching_5_exercises.md`](docs/teaching_5_exercises.md)).

| Subcommands | Scope & Deterministic Invariant |
| :--- | :--- |
| `grim`, `debit`, `tides` | Exact pre-images across 7 rounding modes, $N \in \{1..4\}$ Diophantine sum-of-squares, `N-1`/`N` SD matrix, zero-recursion `CLOSURE-SPRITE`, $O(1)$ `DEBIT` & `TIDES`. |
| `stat-verify`, `sem-verify` | Closed-interval $(t, F, \chi^2, Q, r, z) \leftrightarrow p$ (`df <= 10^8`), `--two-group` Student/Welch/$\chi^2$/Fisher, `OneTailedTxt` scan, and 50-digit $O(k \log k)$ `SEM CR/AVE`. |
| `clinical-verify`, `table-reconcile` | `ClinicalTrials.gov` v2 visit denominators, Clopper-Pearson 95% CI inversion, continuous `%` exemptions, and cross-table dual-rounding reconciliation. |
| `plot-selfcheck`, `plot-reconcile`, `curve-reuse` | PDF CTM/Form XObject unpacking, exact $t_{0.975,\text{df}}$ bar-dot geometry, PDF $\leftrightarrow$ `.xlsx` sorted-$L_1$ matching, and 64-point dihedral polyline fingerprints. |
| `rng-verify`, `duplicates` | 8-stream `MT19937`/`PCG64` Fourier-Motzkin elimination (`FWER <= 10^-12`) with 2D `Plot Jitter` & simulation exemptions; 5-class `D3` duplicate suppressor. |
| `lint`, `prism-lint`, `trace-header` | Hardened `.xlsx` ZIP/XXE guard, `<f>`/`<v>` cache & erratum gate, GraphPad `.pzfx`/`.prism` exclusion audit, and `.abf`/`.fcs` header checks. |
| `snapshot-t0`, `diff-snapshot`, `watch-ledger`, `mcp` | Zero-copyright SHA-256 column snapshots (`contains_raw_cell_values = false`), RFC 6962 Merkle watch ledgers with `RFC 3161` verification, and 19-tool `stdio` MCP server. |

## Epistemic Scope, Empirical Calibration & Reproducibility

- **Epistemic Neutrality:** **Reports arithmetic and structural inconsistencies only.** Every finding emits `(1) Observed Facts -> (2) Multi-Rounding / Dual-Denominator Closed-Interval Tests -> (3) Benign Technical Explanations`. Out-of-budget inputs return structured `INCONCLUSIVE_*` or `ENGINE_LIMIT` codes; no raw copyrighted cell values are retained or redistributed.
- **Public Observatory (`10,613` Public Records):** **[`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/)** indexes **`10,613`** deduplicated public records (**`14,390,211+`** primary cells) sealed across **`13`** DigiCert `RFC 3161` timestamped batches (`6,972` `ClinicalTrials.gov` trials, `2,719` Open-Access papers, `445` `.xlsx/.pzfx` supplements [`3.36M+` cells, `0` unexplained PRNG false alerts], `277` AI/LLM evaluation reports, and `200` vector PDFs [`390` curves, `6,020` comparisons]), alongside the frozen `906`-record `v0.4.1` baseline (`10,333,677` cells; [`benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md`](benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md)) and 6 client-side browser solvers.
- **Verification & Reproducible Builds (`1,525` Vectors):** Verified by **1,525** cross-tool vectors, **`52`** shared JavaScript/Python Golden parity vectors, `57` unit tests, and `5,000` stdlib parser fuzzing rounds ([`VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md`](VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md), [`SECURITY_ASSURANCE_CASE.md`](SECURITY_ASSURANCE_CASE.md), [`paper/paper.md`](paper/paper.md)). Includes standalone [`reproduce.py`](reproduce.py) and [`provenance/`](provenance/) for Benchmark Case 01 (`10.1038/s41586-026-10661-x`, 10 workbooks / 56,471 cells vs. 15 Open-Access control papers / 3,138,692 cells).

```bash
python3 benchmarks/reproduce_flagship_cases.py
python3 scripts/verify_cross_tool_openaudit.py
python3 -m unittest discover -s tests -v
python3 tests/fuzz_parsers.py --stdlib --iterations 5000
python3 reproduce.py --self-test
```

## Archival DOIs & License

- **Core Verification Framework & Baseline Archive:** [`10.5281/zenodo.24943547`](https://doi.org/10.5281/zenodo.24943547) ([`TruthLens_OpenAudit_Technical_Note_2026_EN.pdf`](TruthLens_OpenAudit_Technical_Note_2026_EN.pdf))
- **Local Extraction & Deterministic Routing Archive:** [`10.5281/zenodo.25324274`](https://doi.org/10.5281/zenodo.25324274)
- **License:** MIT License — see [`LICENSE`](LICENSE) and [`REUSE.toml`](REUSE.toml).
