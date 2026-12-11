<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# TruthLens OpenAudit (`truthlens-openaudit` v0.4.0)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-ziqi-truthlens-openaudit-afad6a29/badge.svg)](https://www.tensorblock.co/mcp/servers/github-ziqi-truthlens-openaudit-afad6a29)

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17730/badge)](https://www.bestpractices.dev/projects/17730) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Ziqi/truthlens-openaudit/badge)](https://securityscorecards.dev/viewer/?uri=github.com/Ziqi/truthlens-openaudit) [![PyPI version](https://img.shields.io/pypi/v/truthlens-openaudit?color=0284c7&label=PyPI%20%28PEP%20740%29)](https://pypi.org/project/truthlens-openaudit/0.4.0/) [![PyPI Downloads](https://static.pepy.tech/personalized-badge/truthlens-openaudit?period=total&units=international_system&left_color=black&right_color=green&left_text=PyPI%20Downloads)](https://pepy.tech/projects/truthlens-openaudit) [![SLSA 3](https://img.shields.io/badge/SLSA-Level_3-16a34a.svg)](https://github.com/Ziqi/truthlens-openaudit/attestations) [![Zenodo Record](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://zenodo.org/records/24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B_stdlib_only-334155.svg)](pyproject.toml) [![REUSE compliant](https://img.shields.io/badge/REUSE-3.3_compliant-15803d.svg)](REUSE.toml)

Deterministic, offline, **zero-dependency** (`Python >= 3.10` standard library only, `dependencies = []`) pre-submission preflight linter, cross-layer reproducibility toolkit (`14` CLI subcommands), and read-only Model Context Protocol (`MCP`) server (`13` tools) for scientific Source Data workbooks (`.xlsx`), GraphPad Prism projects (`.pzfx`/`.prism`), `ClinicalTrials.gov` v2 results & clinical summary tables (`.json`/`.csv`/`.tsv`/`.md`), multi-panel vector bar-dot PDF figures (`.pdf` $\leftrightarrow$ `.xlsx`), binary instrument headers (`.abf`/`.fcs`), AI evaluation leaderboards, and zero-copyright `T0` Merkle watch ledgers.

> **10-Second Pre-Submission Safety Check (Air-Gapped · Unpublished Data Never Leaves Your Machine)**
> ```bash
> pip install -U truthlens-openaudit
> openaudit stat-verify --type F --df1 19 --df2 52 --stat 0.57 --op "<" --p 0.01
> # -> STAT_P_MISMATCH (alpha=0.05 crossed): exact closed interval p in [0.90723, 0.91395] vs reported p < 0.01
> openaudit lint ./Source_Data.xlsx --post-correction-check --mask-author
> ```
> *If TruthLens OpenAudit saves your lab, editorial desk, or AI agent from a preventable erratum, please consider giving this repository a **Star** (`⭐`) so more researchers can run preflight checks before submission.*
>
> **`>_` Live Public Forensic Master Ledger, Bilingual Original Study Titles & Zero-Exfiltration Browser Console (`Omarchy + Tailwind CSS v4 · v3.2 Mobile-First`):** **[`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/)** *(Opens directly to all `32` discrepancy & two-sided dossiers alongside `32` benign exemptions and `842` verified-clean records [`906` total = `632` baseline + `274` out-of-sample 2025–2026], each displaying the original published study/report title, zero-jargon plain-language overview, `8` DigiCert `RFC 3161` batch timestamp proofs, `4` client-side solvers, and a [15-minute 5-exercise university classroom worksheet](docs/teaching_5_exercises.md) — 0 network calls, bilingual 中文/EN)*

![30-Second Live Walkthrough of OPENAUDIT // OBSERVATORY v3.1](figures/fig_observatory_live_demo.gif)

![Multi-Domain 10.33M-Cell Empirical Calibration & Flagship Cases](figures/fig_v040_10m_flagship_cases_en.png)

## Scientific Neutrality & Epistemic Boundaries

TruthLens OpenAudit outputs **strictly objective arithmetic, structural, and cryptographic observations** — never accusations, intent attribution, or adjudicative labels:

- Every diagnostic follows a mandatory three-part structure: **(1) Observed Facts $\rightarrow$ (2) Dual-Rounding (`ROUND_HALF_UP` & `ROUND_HALF_EVEN`) / Dual-Denominator (`N-1` & `N`) Mathematical & Baseline Tests $\rightarrow$ (3) Benign Technical Explanations**.
- When search domains or pair budgets exceed deterministic bounds, OpenAudit emits `INCONCLUSIVE_DOMAIN_TOO_WIDE` or `INCONCLUSIVE_BUDGET_LIMITED` instead of `GRANULARITY_MISMATCH`.
- Duplicate numeric block scans suppress five documented benign scientific reuse patterns and route heterogeneous high-entropy blocks strictly to `TIER2_MANUAL_TRIAGE` (`0` Tier-1 automatic alerts).

## Core Capabilities (`v0.4.0` · `14` CLI Subcommands & `13` Read-Only MCP Tools)

1. **Exact 50-Digit Decimal GRIM / GRIMMER / SPRITE (`openaudit grim`)**
   - Closed integer feasible sum intervals (`[s_min, s_max]`) with zero `[:20]` truncation, exhaustive GRIMMER parity & Cauchy–Schwarz checking (`ddof=1` & `ddof=0`, `SD` & `SEM`, `k >= 1`), and exact bounded SPRITE DFS witness construction (zero `[:12]` pair truncation).
2. **Closed-Interval Test-Statistic $\leftrightarrow p$ Verifier (`openaudit stat-verify`)**
   - Pure-stdlib log-space Lentz continued-fraction incomplete Beta and Gamma evaluators (`< 1e-13` precision) checking $(t, F, \chi^2, r, z, \mathrm{df}) \leftrightarrow p$ closed rounding intervals and inline APA/biomedical manuscript strings (`--scan-text` / `--scan-file`), isolating `alpha = 0.05` boundary crossings and algebraic $\eta_p^2 = \frac{df_1 F}{df_1 F + df_2}$ cross-locks.
3. **`ClinicalTrials.gov` v2 & Exact Clopper–Pearson Binomial Verifier (`openaudit clinical-verify`)**
   - Audits `ClinicalTrials.gov` v2 JSON records and clinical/AI percentage tables: prioritizes longitudinal `class.denoms` visit denominators, exempts continuous `%` means (`HbA1c %`, `LVEF %`), multiple imputation (MI), Kaplan–Meier survival estimates, and diagnostic sensitivity/specificity/PPV/NPV ratios, checks demographic/subgroup partition closure, and inverts exact incomplete-Beta Clopper–Pearson 95% CIs to pinpoint row-template denominator carry-overs.
4. **Multi-Panel PDF $\leftrightarrow$ `.xlsx` Affine Plot Reconciler & Bar-Dot Self-Check (`openaudit plot-reconcile` & `openaudit plot-selfcheck`)**
   - Unrolls rectangular `W / W*` clipping masks and nested `/Subtype /Form` XObjects (`Do`, `depth <= 8`) across full `q/Q/cm` CTM affine stacks and `/Rotate` metadata, fits linear and `10^k` logarithmic y-axes via OLS, and reconciles vector bar heights and scatter dots against `.xlsx` replicate columns via scale-normalized sorted-$L_1$ bipartite matching (cleanly abstaining on violin/Bezier densities).
5. **Cross-Table Dual-Rounding Interval Reconciler (`openaudit table-reconcile`)**
   - Aligns main-text Markdown/CSV/TSV/`.xlsx` summary tables against detailed appendix tables (with automatic transposition alignment), distinguishing benign cross-precision rounding (`81.5` vs `81.48` $\rightarrow$ `[81.475, 81.485]`) from stale summary rows or dual evaluation regimes (e.g., Thinking vs. Non-Thinking).
6. **Hardened OOXML, Erratum Stacked-Subtable Gate & GraphPad Prism Auditor (`openaudit lint` & `openaudit prism-lint`)**
   - Streaming ZIP-bomb (`<= 32 MiB` file, `<= 64 MiB` uncompressed, `<= 2,000` entries, `<= 100:1` ratio) and UTF-8/16/32 anti-XXE XML guards; `xl/styles.xml` `numFmt` precision parsing; `--post-correction-check` with stacked-subtable segmentation, `0.5 ULP` display-rounding tolerance, compound formula `<f>`/`<v>` cache desync checks, and `#DIV/0!` / `#NAME?` scanning; in-memory `.pzfx`/`.prism` audit filtering empty `<d Excluded="1"/>` placeholders while flagging numeric exclusion asymmetry and locked `Top/Bottom` curve bounds.
7. **Binary Instrument Headers, `D3` Benign Reuse Suppressor & Zero-Copyright `T0` Merkle Watch Ledger (`trace-header`, `duplicates`, `snapshot-t0`, `diff-snapshot`, `watch-ledger`)**
   - Read-only Axon `.abf` (`v1`/`v2`) & Flow Cytometry `.fcs` (`2.0`–`3.2`) payload verification; 5-class `D3` duplicate-block suppressor (`92.96%` background noise reduction across `4.738M` cells); `< 1 ms` zero-copyright SHA-256 column snapshots and Merkle `watch-ledger` (`contains_raw_cell_values = false`) with strict ASN.1 DER `RFC 3161` timestamp verification.
8. **13-Tool Read-Only Stdio MCP Server (`openaudit mcp` / `openaudit-mcp`) & Offline GitHub Action (`action.yml`)**
   - Zero-dependency JSON-RPC 2.0 MCP server exposing **13 read-only deterministic tools** (`check_grim_grimmer_sprite`, `lint_source_data`, `scan_duplicate_blocks`, `create_t0_snapshot`, `diff_t0_snapshot`, `verify_stat_triplet`, `audit_prism_project`, `check_pdf_bar_dot_geometry`, `inspect_trace_header`, `reconcile_pdf_plot_xlsx`, `watch_ledger`, `reconcile_tables`, `verify_clinical_trial_summary`), plus `uses: Ziqi/truthlens-openaudit@v0.4.0`.

## Quickstart

```bash
pip install -U truthlens-openaudit

# 1. Exact 50-digit GRIM / GRIMMER / SPRITE check
openaudit grim 3.00 5 --sd 1.58 --min 1 --max 5

# 2. Closed-interval ANOVA / t / chi2 / r / z <-> p-value check & manuscript scan
openaudit stat-verify --type F --df1 1 --df2 17 --stat 3.57 --p 0.001
openaudit stat-verify --scan-file ./manuscript.md

# 3. ClinicalTrials.gov v2 JSON & exact Clopper-Pearson 95% CI verification
openaudit clinical-verify ./NCT05620823_v2.json

# 4. Multi-panel vector PDF <-> .xlsx affine plot reconciliation & cross-table check
openaudit plot-reconcile ./Figure2_multipanel.pdf ./Source_Data/Fig2.xlsx
openaudit table-reconcile ./README_main.md ./appendix_detailed.csv

# 5. Offline pre-submission lint + erratum gate (.xlsx / .pzfx / .prism / .abf / .fcs)
openaudit lint source_data.xlsx --post-correction-check --mask-author
openaudit prism-lint experiment_curves.pzfx --mask-author
openaudit trace-header recording_01.abf

# 6. Zero-copyright T0 Merkle watch ledger (< 1 ms verification) & 13-tool MCP server
openaudit watch-ledger init ./source_data --doi 10.1038/example -o t0_ledger.json
openaudit watch-ledger verify t0_ledger.json ./source_data
openaudit mcp
```

### GitHub Action (Offline Pre-Submission Check)

```yaml
- uses: Ziqi/truthlens-openaudit@v0.4.0
  with:
    target: ./source_data
    post-correction-check: 'true'
```

## Reproducible Flagship Cases, Builds & Verification (`1,049` Vectors)

```bash
# Reproduce all 7 multi-domain flagship case suites (22 showcases) offline in < 0.5 s (zero copyrighted files)
python3 benchmarks/reproduce_flagship_cases.py

# Run all 1,049 deterministic verification vectors & 32 unit/adversarial test suites
python3 scripts/verify_cross_tool_openaudit.py
python3 -m unittest discover -s tests -v

# Build bit-for-bit reproducible openaudit.pyz, wheel, sdist & SPDX 2.3 SBOM
python3 scripts/build_reproducible.py --all-dists --dist-dir dist --verify
python3 scripts/generate_spdx_sbom.py --verify --require-dists

# Run structure-aware stdlib parser fuzzing (5,000 iterations)
python3 tests/fuzz_parsers.py --stdlib --iterations 5000
```

## Empirical Calibration Across `10,333,677` Public Cells (`632` Records)

- **10.33-Million-Cell Multi-Domain Calibration ([`benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md`](./benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md))**: Across **`632` public records (`10,333,677` verified cells, `0` crashes)** spanning biomedical Source Data, `280` PMC full texts (`1,384` statistical triplets), `78` `ClinicalTrials.gov` Phase 2/3 trials, `22` recent 2026 supplements & *Author Corrections*, Zenodo/Dryad archives, and `61` AI technical reports (`OA-BENCH` + Reasoning/VLM/Agent waves), OpenAudit reproducibly isolates:
  - **Published ANOVA $F \leftrightarrow p$ reversals & $\eta_p^2$ locks (`SHOW-01`..`SHOW-04`)**: e.g., `PMC11126597` Fig. 1e `F(1,17)=3.57, p=0.001 -> p=0.0760 [0.0758, 0.0762]` & `F(1,17)=0.78, p=0.04 -> p=0.3895 [0.3880, 0.3910]`; `PMC11968998` Fig. 4 `F(19,52)=0.57, p<0.01, partial eta2=0.176 -> p=0.9106`, with `(19*0.57)/(19*0.57+52)=0.1724` algebraically locking `F=0.57`.
  - **Phase 3 clinical registry denominator carry-over (`SHOW-05`, `NCT05620823`)**: Week 42 `N=57, 78.0%, 95% CI [65.3%, 87.7%]` has no integer solution on $N=57$ (`44/57=77.2%`, `45/57=78.9%`), and uniquely inverts via Clopper–Pearson bounds to **`46/59 = 77.97% [65.3%, 87.7%]`**, matching adjacent Week 36 (`N=59`).
  - **AI benchmark pre-rounding saves vs. stale summaries & sampling lattices (`SHOW-08`, [`benchmarks/AI_LEADERBOARD_BENCHMARK_REPORT_2026.md`](./benchmarks/AI_LEADERBOARD_BENCHMARK_REPORT_2026.md))**: Closed interval `[47.90, 48.00]` reconciles `Phi-3.5-mini` Table 1 `47.9` vs displayed `47.95` without false alarm while catching `6/27` out-of-interval summaries (`29.29` vs `[33.37, 33.40]`) and fingerprinting multi-run `avg@R` evaluations (`DeepSeek-V3` `SWE-bench Verified` $N=500 \rightarrow 24.5\%$ halfway between `122/500` and `123/500`).
  - **Supplement errata & Prism checks (`SHOW-06` & `SHOW-07`)**: Isolated `T0-10` summary offset and `CORR-03` `6` hardcoded formula breaks across `1.74M` erratum cells, `2,440` `#NAME?/#DIV/0!` errors + `793` uncached `<f>` cells in Zenodo workbooks, and `33.3%` single-arm `Excluded="1"` asymmetry in Dryad `.pzfx` files.
  - **Two Out-of-Sample 2025–2026 Validation Waves (`OAC-007` + `OAC-008`, `172` Fresh Public Records · `SHOW-09`..`SHOW-21`)**: Across two strictly deduplicated 86-record post-freeze waves (`RFC 3161` serials `0x41009649797E203CF03801B38AE2F76E` & `0x31F931976B333BFA535B73230EF988F4`), **`79/86` (`91.9%`) and `80/86` (`93.0%`) records passed cleanly** (`1,414/1,414` clinical demographic/subtotal partitions closed with `0` false alarms), while deterministic closed-interval solvers isolated `SHOW-09`..`SHOW-21` (including 3-decimal $\eta_p^2$-locked ANOVA reversals in `PMC12714972` and `PMC13624110`, Phase 2/3 vaccine Clopper–Pearson evaluable denominator recoveries in `NCT05620836` [`59/96`], `NCT06864143` [`58/96, 70/90, 61/92`], `NCT05127434` [`73/465`], and `NCT06602531` [`2/22`], HumanEval two-stage `ROUND_HALF_UP` `128/164 -> 78.05% -> 78.1%` exemptions, and `LiveCodeBench v4` `arXiv:2502.14382` baseline summary discrepancy `53.1` vs. exact `55.3` `[55.25, 55.35]` reversing method ranking). All `36` positive-control, exemption, and discrepancy entries are browsable at [`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/).
- **1,049 Deterministic Vectors, Coverage & Fuzzing**: `scripts/verify_cross_tool_openaudit.py` verifies **1,049 vectors** (`GRIM 212`, `GRIMMER 160`, `SPRITE 60`, `OOXML/Security 66`, `D3 40`, `T0/TSA 41`, `stat-verify 109`, `Prism/Formulas 19`, `Plot/Trace 68`, `Reconcile/Watch 104`, `MultiPanel/Clinical 170`); statement coverage **95.60%** / branch coverage **88.01%**; `5,000` stdlib fuzzing rounds; NIST IR 7608 assurance case ([`SECURITY_ASSURANCE_CASE.md`](./SECURITY_ASSURANCE_CASE.md)); and JOSS manuscript ([`paper/paper.md`](./paper/paper.md)).

## Benchmark Case 01 (`reproduce.py`) & Citable Technical Note

![Case 01 3-Step Visual Summary](figures/fig_first_principles_en.png)

Alongside the general-purpose `openaudit` CLI and `openaudit-mcp` server, this repository preserves the standalone, zero-dependency reproduction script [`reproduce.py`](./reproduce.py) and DigiCert `RFC 3161` timestamped provenance manifests ([`provenance/`](./provenance/)) for **Benchmark Case 01** (`10.1038/s41586-026-10661-x`, 10 official workbooks / 56,471 numeric cells calibrated against 15 anonymized Open-Access control articles / 3,138,692 scanned cells / 107,208 paired aligned cells; two-sided disclosure of `3/3` cryo-EM concordance & `< 0.8%` Boltzmann $V_{50}$ shift in `4/5` groups alongside `40/61` interior `+1`-digit insertions vs. `0/107,208` controls and `15.96x` plateau `SS` ratio):

```bash
python3 reproduce.py --self-test
python3 reproduce.py --out-dir ./repro_out
```

- **Citable Technical Note (`DOI: 10.5281/zenodo.24943547`):** [`TruthLens_OpenAudit_Technical_Note_2026_EN.pdf`](./TruthLens_OpenAudit_Technical_Note_2026_EN.pdf) · [https://zenodo.org/records/24943547](https://zenodo.org/records/24943547)
- **Open-Science Lab Index:** [MatrixStone Labs](https://matrixstone.xcore.bot) (`Conflict of Interest: None — independent unfunded methodological toolkit`).

## License

MIT License — see [`LICENSE`](./LICENSE) and [`REUSE.toml`](./REUSE.toml).
