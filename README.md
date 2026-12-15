<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# TruthLens OpenAudit (`truthlens-openaudit` v0.5.0)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-ziqi-truthlens-openaudit-afad6a29/badge.svg)](https://www.tensorblock.co/mcp/servers/github-ziqi-truthlens-openaudit-afad6a29) [![Ziqi/truthlens-openaudit MCP server](https://glama.ai/mcp/servers/Ziqi/truthlens-openaudit/badges/score.svg)](https://glama.ai/mcp/servers/Ziqi/truthlens-openaudit)

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17730/badge)](https://www.bestpractices.dev/projects/17730) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Ziqi/truthlens-openaudit/badge)](https://securityscorecards.dev/viewer/?uri=github.com/Ziqi/truthlens-openaudit) [![PyPI version](https://img.shields.io/pypi/v/truthlens-openaudit?color=0284c7&label=PyPI%20%28PEP%20740%29)](https://pypi.org/project/truthlens-openaudit/) [![PyPI Downloads](https://static.pepy.tech/personalized-badge/truthlens-openaudit?period=total&units=international_system&left_color=black&right_color=green&left_text=PyPI%20Downloads)](https://pepy.tech/projects/truthlens-openaudit) [![SLSA 3](https://img.shields.io/badge/SLSA-Level_3-16a34a.svg)](https://github.com/Ziqi/truthlens-openaudit/attestations) [![Zenodo Record](https://img.shields.io/badge/Zenodo_DOI-10.5281%2Fzenodo.24943547-1d4ed8)](https://zenodo.org/records/24943547) [![License: MIT](https://img.shields.io/badge/License-MIT-0d9488.svg)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B_stdlib_only-334155.svg)](pyproject.toml) [![REUSE compliant](https://img.shields.io/badge/REUSE-3.3_compliant-15803d.svg)](REUSE.toml)

Deterministic, offline, **zero-dependency** (`Python >= 3.10` standard library only, `dependencies = []`) pre-submission preflight linter, cross-layer reproducibility toolkit (**`19` CLI subcommands**), and read-only Model Context Protocol (`MCP`) server (**`19` tools**) for discrete & continuous summary statistics (`GRIM` / `GRIMMER` / zero-recursion `CLOSURE-SPRITE` / `DEBIT` / `TIDES` / two-group `Mean±SD` & `2x2` $\leftrightarrow p$), Structural Equation Modeling (`SEM CR / AVE` closed-interval & $O(k \log k)$ joint water-filling feasibility), 8-stream PRNG verification with 2D categorical `Plot Jitter` geometric exemption, 64-point affine dihedral vector-curve reuse fingerprinting, scientific Source Data workbooks (`.xlsx`), GraphPad Prism projects (`.pzfx`/`.prism`), `ClinicalTrials.gov` v2 results & clinical summary tables (`.json`/`.csv`/`.tsv`/`.md`), multi-panel vector bar-dot PDF figures (`.pdf` $\leftrightarrow$ `.xlsx`), binary instrument headers (`.abf`/`.fcs`), AI evaluation leaderboards, and zero-copyright `T0` Merkle watch ledgers.

> **10-Second Pre-Submission Safety Check (Air-Gapped · Unpublished Data Never Leaves Your Machine)**
> ```bash
> pip install -U truthlens-openaudit
> openaudit grim 3.0 2 --sd 2.0 --min 1 --max 5
> # -> POPULATION_SD_ONLY (consistent_only_under=["population_sd"]): witness {"1": 1, "5": 1} has pop SD=2.00 vs sample SD=2.83
> openaudit sem-verify --loadings 0.60,0.62,0.63 --cr 0.94 --ave 0.38
> # -> SEM_DISCREPANCY: 50-digit closed interval & joint water-filling yields attainable CR in [0.6406, 0.6596] vs reported 0.94
> openaudit rng-verify ./Figure2_scatter.pdf
> # -> BENIGN_PLOT_JITTER_EXEMPT: 1D categorical strip x-jitter exempted because orthogonal y-measurement axis is non-PRNG
> openaudit curve-reuse ./Fig3_Panels.pdf ./Supplement_Curves.pzfx
> openaudit lint ./Source_Data.xlsx --post-correction-check --mask-author
> ```
> *If TruthLens OpenAudit saves your lab, editorial desk, or AI agent from a preventable erratum, please consider giving this repository a **Star** (`⭐`) so more researchers can run preflight checks before submission.*
>
> **`>_` Live `10,613`-Record Public Forensic Master Ledger, Bilingual Study Titles & 6-Solver Zero-Exfiltration Browser Console (`Omarchy + Tailwind CSS v4 · v3.4 Mobile-First`):** **[`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/)** *(Tracks **`10,613` strictly deduplicated public records (`14,390,211+` cells)** across `WAVE-01..OAC-014A` [`6,972` `ClinicalTrials.gov` trials, `277` AI/LLM benchmark reports, `EuropePMC` OA papers, `445` `Zenodo`/OA `.xlsx/.pzfx` tables & `200` four-discipline vector PDFs] alongside the itemized `906`-record Paper 1 anchor catalog [frozen at Git tag `v0.4.1` / Zenodo DOI `10.5281/zenodo.24943547`], `13` DigiCert `RFC 3161` batch timestamp proofs, **`6` client-side `BigInt`/Lentz/Temme solvers** [adding 40-digit `BigInt` `SEM CR/AVE` water-filling], and a [15-minute 5-exercise university classroom worksheet](docs/teaching_5_exercises.md) — 0 network calls, bilingual 中文/EN)*

![30-Second Live Walkthrough of OPENAUDIT // OBSERVATORY](figures/fig_observatory_live_demo.gif)

![Multi-Domain 10.33M-Cell Empirical Calibration & Flagship Cases](figures/fig_v040_10m_flagship_cases_en.png)

## Scientific Neutrality, Explicit Bounds & Epistemic Boundaries

TruthLens OpenAudit outputs **strictly objective arithmetic, structural, and cryptographic observations** — never accusations, intent attribution, or adjudicative labels:

- Every diagnostic follows a mandatory three-part structure: **(1) Observed Facts $\rightarrow$ (2) Multi-Rounding (`7` elementary modes incl. `ROUND_HALF_UP` & `ROUND_HALF_EVEN`) / Orthogonal Denominator (`sample N-1` vs. `population N`) Mathematical & Baseline Tests $\rightarrow$ (3) Benign Technical Explanations**.
- **Strict Informativeness & Honest Abstention:** Mean granularity checks enforce strict `N * k < 10^d` (`GRIM_UNINFORMATIVE` / `UNINFORMATIVE_GRANULARITY`, never counted as informative passes). Discrete `GRIM / GRIMMER / SPRITE` enforces `N <= 100,000` (`k <= 1,000`), exhaustive `CLOSURE` set enumeration covers support width `W <= 15` and `N <= 5,000` (`<= 50,000` histograms), and $O(1)$ `DEBIT` / `TIDES` supports `N <= 100,000,000`; exceeding search budgets or ceilings returns `INCONCLUSIVE_DOMAIN_TOO_WIDE`, `INCONCLUSIVE_BUDGET_LIMITED`, or structured `ENGINE_LIMIT` (exit code `3`, zero raw tracebacks).
- Duplicate numeric block scans suppress five documented benign scientific reuse patterns and route heterogeneous high-entropy blocks strictly to `TIER2_MANUAL_TRIAGE` (`0` Tier-1 automatic alerts).

## Core Capabilities (`v0.5.0` · `19` CLI Subcommands & `19` Read-Only MCP Tools)

1. **Exact Rational & Zero-Recursion `GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES` (`openaudit grim`, `debit`, `tides`)**
   - Pure integer/rational rounding pre-images across **7 elementary rounding modes** (`half_up`, `half_even`, `half_down`, `trunc`, `anti_trunc`, `floor`, `ceiling`); exact Diophantine integer sum-of-squares realizability for $N=1$, $N=2$ ($2Q-S^2=r^2$), $N=3$ ($M=(3Q-S^2)/2$ Loeschian via deterministic 64-bit Miller–Rabin + Pollard–Brent $\rho$), $N=4$ ($4Q-S^2 \ne 4^a(8b+7)$), and $N \ge 5$; default `sample` ($N-1$) denominator with orthogonal `POPULATION_SD_ONLY` matrix detection; zero-recursion frequency-simplex `CLOSURE / SPRITE` solver (`solution_count`, Type-7 `quantile_envelope`, `horns` dispersion index, `theoretical` vs. `observed_range`); exact $O(1)$ binary `{0, 1}` `DEBIT`; and exact $O(1)$ finite-$N$ continuous `TIDES` `[sd_min, sd_max]` bounds.
2. **Closed-Interval Test-Statistic & Two-Group Summary $\leftrightarrow p$ Verifier (`openaudit stat-verify`)**
   - Pure-stdlib log-space Lentz continued-fraction (`< 1e-13` precision across $\text{df} \le 10^6$) + Temme (1979) and Peizer–Pratt (1968) uniform saddle-point Beta/Gamma evaluators (`100%` convergence up to $\text{df} = 10^8$), 21-point + 32-step golden-section interior fractional-$\text{df}_1$ $F$-test optimization, scientific-notation $p$-values (`1e-4` and `2.1 × 10−8`), Cochran's heterogeneity $Q(\text{df})$ (with Tukey two-$\text{df}$ $q(k,\text{df})$ disambiguation), 3-tier APA `p = 0.000` / `p < 0.000` triage, context-aware `OneTailedTxt` inline manuscript scanning (`--scan-text` / `--scan-file`), algebraic $\eta_p^2 = \frac{df_1 F}{df_1 F + df_2}$ cross-locks, and single-row `--two-group` verification (`Mean±SD, N` Student/Welch $t$ + `2x2` Pearson/E. Pearson/Yates $\chi^2$ & Fisher exact).
3. **`ClinicalTrials.gov` v2 & Exact Clopper–Pearson Binomial Verifier (`openaudit clinical-verify`)**
   - Audits `ClinicalTrials.gov` v2 JSON records and clinical/AI percentage tables (single file or directory batch): prioritizes longitudinal `class.denoms` visit denominators, separates `UNINFORMATIVE` large-$N$ lattices (`N >= 100 * 10^d`) and `POPULATION_SD_ONLY` rows from clean passes, exempts continuous `%` means (`HbA1c %`, `LVEF %`), MI, Kaplan–Meier, and diagnostic ratios, checks demographic partition closure, and inverts exact Clopper–Pearson 95% CIs across arbitrary trial sizes ($N > 2,000$ uncapped).
4. **Multi-Panel PDF $\leftrightarrow$ `.xlsx` Affine Plot Reconciler & Bar-Dot Self-Check (`openaudit plot-reconcile` & `openaudit plot-selfcheck`)**
   - Unrolls rectangular `W / W*` clipping masks and nested `/Subtype /Form` XObjects (`Do`, `depth <= 8`) across `q/Q/cm` CTM stacks, computes exact Student-$t$ critical values $t_{0.975,\text{df}}$ via 60-step incomplete-Beta bisection for all $\text{df} \ge 1$, blocks cross-system `median bar + parametric SEM/SD` mix-and-match and intra-figure error-bar convention shopping, and reconciles vector plots against `.xlsx` replicate columns via scale-normalized sorted-$L_1$ bipartite matching.
5. **Cross-Table Dual-Rounding Interval Reconciler (`openaudit table-reconcile`)**
   - Aligns main-text Markdown/CSV/TSV/`.xlsx` summary tables against detailed appendix tables (with automatic transposition), distinguishing cross-precision compatibility (`81.5` vs `81.48`), same-precision decimal half-ULP ties (`78.4` vs `78.5` $\rightarrow$ `ROUNDING_CONVENTION_DEPENDENT`), and true integer/interval discrepancies (`12` vs `13` or `53.1` vs `55.3` $\rightarrow$ `CROSS_TABLE_INTERVAL_DISCREPANCY`).
6. **Hardened OOXML, Erratum Stacked-Subtable Gate & GraphPad Prism Auditor (`openaudit lint` & `openaudit prism-lint`)**
   - Streaming ZIP-bomb (`<= 32 MiB` file, `<= 64 MiB` uncompressed, `<= 2,000` entries, `<= 100:1` ratio) and UTF-8/16/32 anti-XXE XML guards; `xl/styles.xml` `numFmt` fixed, optional `#` (`0.0#`), and Excel `General` significant-figure parsing; `--post-correction-check` with stacked-subtable segmentation, `0.5 ULP` display tolerance, `pstdev (ddof=0)` `population_sd_warnings`, compound `<f>`/`<v>` cache desync checks, and `#DIV/0!` / `#NAME?` scanning; plus in-memory `.pzfx`/`.prism` exclusion asymmetry & locked curve-bound auditing.
7. **Binary Instrument Headers, `D3` Benign Reuse Suppressor & Zero-Copyright `T0` Merkle Watch Ledger (`trace-header`, `duplicates`, `snapshot-t0`, `diff-snapshot`, `watch-ledger`)**
   - Read-only Axon `.abf` (`v1`/`v2`) & Flow Cytometry `.fcs` (`2.0`–`3.2`) payload verification; 5-class `D3` duplicate-block suppressor (`92.96%` background noise reduction across `4.738M` cells); `< 1 ms` zero-copyright SHA-256 column snapshots and RFC 6962 domain-separated Merkle `watch-ledger` (`contains_raw_cell_values = false`) with strict ASN.1 DER `RFC 3161` timestamp verification.
8. **50-Digit `SEM CR / AVE` Closed-Interval & Joint Water-Filling Verifier (`openaudit sem-verify`)**
   - Audits CB-SEM / CFA / PLS-SEM reflective construct measurement tables (`.xlsx`/`.csv`/`.tsv`/`.md`/`.json` or inline `--loadings` / summary `--items`): evaluates exact 50-digit `Decimal` rounding pre-images under `ROUND_HALF_UP` and `ROUND_HALF_EVEN`, exact $O(k \log k)$ piecewise-linear water-filling `S_max(Q)` and concave secant-chord `S_min(Q)` joint `(CR, AVE)` feasibility, summary-only Cauchy-Schwarz Spearman-Brown envelopes, hard-negative unstandardized (`|lambda| > 1` / OR / HR) exemptions, and column-swap / Cronbach-$\alpha$ / truncation diagnostics.
9. **8-Stream PRNG Verifier with Zero-LLM 2D Categorical `Plot Jitter` Exemption (`openaudit rng-verify`)**
   - Audits `.xlsx`, `.csv`/`.tsv`, `.json`, and vector `.pdf` coordinate streams against 8 reference PRNG streams (`Python`/`NumPy`/`R`/`MATLAB` MT19937 & `NumPy` PCG64) via two-variable Fourier-Motzkin affine interval elimination and Bonferroni FWER control (`10^-12`), while automatically exempting disclosed Monte Carlo simulations and 2D categorical strip `geom_jitter`/Prism x-jitter whenever the paired orthogonal measurement axis is non-PRNG (`0` unexplained false positives across `3.36M+` real cells).
10. **64-Point Affine Dihedral Vector-Curve Reuse Detector (`openaudit curve-reuse`)**
   - Extracts multi-vertex vector curves across `.pdf`, `.pzfx`, `.prism`, `.xlsx`, `.csv`/`.tsv`, and `.json` (`0` GPU, `0` API calls), computes 64-point chord-length resampled `[0, 1]^2` affine-invariant signatures across all 4 axis-aligned dihedral reflections (`IDENTITY`, `VERTICAL_FLIP`, `HORIZONTAL_MIRROR`, `ROTATE_180`) with quadratic-residual complexity gating and shared-control / figure-to-source-data provenance exemptions.
11. **19-Tool Read-Only Stdio MCP Server (`openaudit mcp` / `openaudit-mcp`) & Offline GitHub Action (`action.yml`)**
   - Zero-dependency JSON-RPC 2.0 MCP server exposing **19 read-only deterministic tools** (enforcing strict JSON `string` types on decimal inputs so `"3.10"` never collapses to `3.1`, plus batch `rows` evaluation), and `uses: Ziqi/truthlens-openaudit@v0.5.0` (with frozen tag `v0.4.1` preserved for `906`-record manuscript reproduction).

### Complementary Ecosystem Matrix

| Capability | `truthlens-openaudit` (`v0.5.0`) | `scrutiny` (R) | `rsprite2` (R) | `unsum` / `CLOSURE` (R+Rust) | `strait` / `TIDES` (R) | `statcheck` (R) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Runtime & Dependencies** | **Python $\ge 3.10$ stdlib (`0` deps)** | R + CRAN deps | R + CRAN deps | R + compiled Rust | R + CRAN deps | R + CRAN deps |
| **`GRIM` (`7` modes, $Nk < 10^d$) & Exact `GRIMMER` ($N \in \{1..4\}$ Diophantine)** | **Yes (orthogonal `N-1` vs `N`)** | Yes | — | — | — | — |
| **Bounded Reconstruction & Exhaustive Set Envelope (`CLOSURE` + `horns`)** | **Yes (0-recursion frequency simplex)** | — | Heuristic SPRITE | Exhaustive `CLOSURE` + `horns` | — | — |
| **Binary `DEBIT` & Finite-$N$ Continuous `TIDES` Bounds** | **Yes ($O(1)$ `debit` & `tides`)** | `DEBIT` | — | — | `TIDES` | — |
| **Closed-Interval $(t,F,\chi^2,Q,r,z) \leftrightarrow p$, $\eta_p^2$, Two-Group & `SEM CR/AVE`** | **Yes (`df` $\le 10^8$, $O(k \log k)$ SEM)** | — | — | — | — | Inline APA text |
| **8-Stream PRNG + 2D `Plot Jitter` Guard, Vector `Curve-Reuse` & Containers (`MCP`)** | **Yes (`19` CLI + `19` MCP tools)** | — | — | — | — | PDF/HTML text |

## Quickstart

```bash
pip install -U truthlens-openaudit

# 1. Zero-recursion GRIM / GRIMMER / CLOSURE-SPRITE, binary DEBIT & continuous TIDES
openaudit grim 3.0 2 --sd 2.0 --min 1 --max 5
openaudit grim 1.0 2000 --sd 0.000 --min 1 --max 3
openaudit debit 0.30 0.48 10
openaudit tides 3.0 10 --min 1 --max 5 --sd 1.20 --bounds-type observed_range

# 2. Closed-interval ANOVA / t / chi2 / Q / r / z <-> p-value, two-group summary & manuscript scan
openaudit stat-verify --type F --df1 1 --df2 17 --stat 3.57 --p 0.001
openaudit stat-verify --two-group --mean1 10.2 --sd1 2.1 --n1 30 --mean2 8.9 --sd2 2.3 --n2 30 --p 0.026
openaudit stat-verify --scan-file ./manuscript.md

# 3. ClinicalTrials.gov v2 JSON / directory batch & exact Clopper-Pearson 95% CI verification
openaudit clinical-verify ./NCT05620823_v2.json

# 4. Multi-panel vector PDF <-> .xlsx affine plot reconciliation & cross-table check
openaudit plot-reconcile ./Figure2_multipanel.pdf ./Source_Data/Fig2.xlsx
openaudit table-reconcile ./README_main.md ./appendix_detailed.csv

# 5. Offline pre-submission lint + erratum gate (.xlsx / .pzfx / .prism / .abf / .fcs)
openaudit lint source_data.xlsx --post-correction-check --mask-author
openaudit prism-lint experiment_curves.pzfx --mask-author
openaudit trace-header recording_01.abf

# 6. SEM CR/AVE water-filling, 8-stream PRNG + Plot Jitter guard & 64-point vector curve-reuse (v0.5.0)
openaudit sem-verify ./cfa_measurement_table.xlsx
openaudit rng-verify ./Figure2_scatter.pdf
openaudit curve-reuse ./Figure3.pdf ./Supplement_Source.pzfx

# 7. Zero-copyright T0 Merkle watch ledger (< 1 ms verification) & 19-tool MCP server
openaudit watch-ledger init ./source_data --doi 10.1038/example -o t0_ledger.json
openaudit watch-ledger verify t0_ledger.json ./source_data
openaudit mcp
```

### GitHub Action (Offline Pre-Submission Check)

```yaml
- uses: Ziqi/truthlens-openaudit@v0.5.0
  with:
    target: ./source_data
    post-correction-check: 'true'
```

## Reproducible Flagship Cases, Builds & Verification (`1,525` Vectors)

```bash
# Reproduce all 7 multi-domain flagship case suites (22 showcases) offline in < 0.5 s (zero copyrighted files)
python3 benchmarks/reproduce_flagship_cases.py

# Run all 1,525 deterministic verification vectors & 57 unit tests (incl. 52 shared JS-Python Golden parity vectors & 500 randomized SEM soundness trials)
python3 scripts/verify_cross_tool_openaudit.py
python3 -m unittest discover -s tests -v

# Build bit-for-bit reproducible openaudit.pyz, wheel, sdist & SPDX 2.3 SBOM
python3 scripts/build_reproducible.py --all-dists --dist-dir dist --verify
python3 scripts/generate_spdx_sbom.py --verify --require-dists

# Run structure-aware stdlib parser fuzzing (5,000 iterations)
python3 tests/fuzz_parsers.py --stdlib --iterations 5000
```

## Empirical Calibration Across `10,613` Public Records (`906`-Record `v0.4.1` Paper 1 Anchor + `OAC-010..014A` Multi-Domain Expansion)

- **10,613 Public Records (`14,390,211+` Cells) & Multi-Domain Calibration ([`benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md`](./benchmarks/MULTI_DOMAIN_10M_CASE_REPORT_2026.md))**: Building upon the frozen **`906`-record Paper 1 anchor (`Git tag v0.4.1` / Zenodo DOI `10.5281/zenodo.24943547`: `632` baseline records [`10,333,677` cells, `0` crashes] + `274` out-of-sample 2025–2026 records across `OAC-007..009`)**, waves `OAC-010..014A` expand cumulative strictly deduplicated public auditing across **`13` DigiCert `RFC 3161`-timestamped batches** to **`10,613` public records** (`6,972` multi-specialty `ClinicalTrials.gov` completed trials, `277` AI/LLM evaluation reports [`85.9%` off-lattice scores benignly resolved via `avg@R` or two-stage rounding], `EuropePMC` Open-Access quantitative & `SEM` articles, `445` `Zenodo`/OA `.xlsx/.pzfx` supplementary tables [`3.36M+` wild cells, `0` unexplained PRNG false alerts], and `200` four-discipline vector PDFs [`390` curves, `6,020` affine polyline comparisons in `22.35s`, `0` crashes], all anchored by RFC 6962 Merkle Roots & DigiCert `RFC 3161` timestamps) — browsable and client-side verifiable at [`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/).
- **1,525 Deterministic Vectors, 52 JS/Python Golden Parity Vectors, Coverage & Fuzzing**: `scripts/verify_cross_tool_openaudit.py` verifies **1,525 vectors** (`GRIM 212`, `GRIMMER 160`, `SPRITE 60`, `OOXML/Security 66`, `D3 40`, `T0/TSA 41`, `stat-verify 109`, `Prism/Formulas 19`, `Plot/Trace 68`, `Reconcile/Watch 104`, `MultiPanel/Clinical 170`, `v0.4.1 Lukas/Competitor Parity 216`, `v0.5.0 RNG/SEM/Curve-Reuse 260`) plus **`52` dual-engine Node.js/Python Golden parity vectors** across all 6 browser solvers; `>= 93%` statement / `>= 88%` branch coverage (`0` Ruff errors, `0` Bandit issues); `5,000` stdlib fuzzing rounds; NIST IR 7608 assurance case ([`SECURITY_ASSURANCE_CASE.md`](./SECURITY_ASSURANCE_CASE.md)); and JOSS manuscript ([`paper/paper.md`](./paper/paper.md)).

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
