<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# `truthlens-openaudit` (`v0.6.0`) — CLI, MCP & Mathematical Reference

Complete subcommand, Model Context Protocol (`MCP`), domain-ceiling, and ecosystem comparison reference for [`truthlens-openaudit`](../README.md) (`Python >= 3.10` standard library only, `dependencies = []`).

## 0. One-Command Lab Pre-Submission Safety Belt (`openaudit preflight`, `v0.6.0`)

Scan a single file, staged `pre-commit` files, or an entire manuscript/supplement directory offline (`0` bytes uploaded):

```bash
openaudit preflight ./manuscript_dir \
  --report-md ./PREFLIGHT_RECEIPT.md \
  --json-out ./preflight_receipt.json \
  --multiqc-json ./openaudit_preflight_mqc.json
```

- **Chained Verifiers**: (1) 8-stream PRNG placeholder screening (`rng-verify`) with automatic exemptions for orthogonal 2D `Plot Jitter` and disclosed simulations; (2) OOXML `.xlsx` formula-cache desync, summary-row arithmetic, `#DIV/0! / #REF! / #NAME?` tokens, and ECMA-376 bounds; (3) inline `t / F / chi2 / Q / r / z -> p` (with `B6` upward monotonicity guard), `GRIM / GRIMMER`, `Clopper-Pearson 95% CI`, and `50-digit SEM CR/AVE`.
- **Exit Codes**: `0` (`PREFLIGHT_PASS`), `1` (`PREFLIGHT_DISCREPANCY_FOUND`), `2` (`INPUT_ERROR` — symlink/XXE/ZIP-bomb/overwrite block), `3` (`ENGINE_LIMIT` — file/byte cap exceeded).
- **Integrations**: Git `pre-commit` (`.pre-commit-hooks.yaml`, `id: openaudit-preflight`), GitHub Actions (`uses: Ziqi/truthlens-openaudit@v0.6.0`), 3-line Jupyter assertion (`from truthlens_openaudit import run_preflight`), MultiQC Custom Content (`--multiqc-json *_mqc.json`, zero GPL coupling), and 4,096-shard static ledger (`openaudit observatory-shard build|query|verify-wave`).

## 1. Explicit Domain Ceilings & Structured Abstention

- **Informativeness Gate:** Discrete mean granularity checks enforce strict `N * k < 10^d`; rows above the lattice threshold return `GRIM_UNINFORMATIVE` / `UNINFORMATIVE_GRANULARITY` and are never counted as informative passes.
- **Discrete & Continuous Ceilings:** `GRIM / GRIMMER / SPRITE` supports `N <= 100,000` (`k <= 1,000`); exhaustive `CLOSURE` set enumeration covers support width `W <= 15` and `N <= 5,000` (`<= 50,000` histograms); $O(1)$ `DEBIT` and `TIDES` support `N <= 100,000,000`. Exceeding search budgets or domain ceilings returns `INCONCLUSIVE_DOMAIN_TOO_WIDE`, `INCONCLUSIVE_BUDGET_LIMITED`, or structured `ENGINE_LIMIT` (exit code `3`, zero raw tracebacks).
- **Zero-Copyright & Epistemic Scope:** Reports arithmetic and structural inconsistencies only. Every diagnostic emits `(1) Observed Facts -> (2) Multi-Rounding / Dual-Denominator Closed-Interval Tests -> (3) Benign Technical Explanations`. Structural snapshots and watch ledgers enforce `contains_raw_cell_values = false`.

## 2. Subcommand & Mathematical Capability Reference (`21` CLI Commands & `21` MCP Tools)

1. **Discrete & Continuous Summary Granularity (`openaudit grim`, `debit`, `tides`)**
   - Exact rational rounding pre-images across **7 elementary rounding modes** (`half_up`, `half_even`, `half_down`, `trunc`, `anti_trunc`, `floor`, `ceiling`).
   - Exact Diophantine integer sum-of-squares realizability for $N=1$, $N=2$ ($2Q - S^2 = r^2$), $N=3$ ($M = (3Q - S^2)/2$ Loeschian via deterministic 64-bit Miller-Rabin + Pollard-Brent $\rho$), $N=4$ ($4Q - S^2 \ne 4^a(8b+7)$), and $N \ge 5$.
   - Default `sample` ($N - 1$) denominator with orthogonal `POPULATION_SD_ONLY` ($N$) detection; zero-recursion frequency-simplex `CLOSURE / SPRITE` (`solution_count`, Type-7 `quantile_envelope`, `horns` dispersion index, `theoretical` vs. `observed_range`); $O(1)$ binary `{0, 1}` `DEBIT`; and $O(1)$ finite-$N$ continuous `TIDES` `[sd_min, sd_max]` envelopes.
2. **Closed-Interval Test-Statistic & Two-Group $\leftrightarrow p$ Verifier (`openaudit stat-verify`)**
   - Log-space Lentz continued-fraction (`< 1e-13` precision across $\text{df} \le 10^6$) plus Temme (1979) and Peizer-Pratt (1968) uniform saddle-point Beta/Gamma evaluators (`100%` convergence up to $\text{df} = 10^8$).
   - Supports $t$, $F$ (including 21-point + 32-step golden-section interior fractional-$\text{df}_1$ optimization and $\eta_p^2 = \frac{\text{df}_1 F}{\text{df}_1 F + \text{df}_2}$ cross-locks), $\chi^2$, Cochran's $Q(\text{df})$ (disambiguated from two-$\text{df}$ Tukey $q(k, \text{df})$), $r$, and $z$; scientific-notation $p$-values; APA `p = 0.000` / `p < 0.000` triage; context-aware `OneTailedTxt` manuscript scanning (`--scan-text` / `--scan-file`); and single-row `--two-group` verification (`Mean+-SD, N` Student/Welch $t$ + `2x2` Pearson / $N-1$ / Yates $\chi^2$ and Fisher exact).
3. **`ClinicalTrials.gov` v2 & Clopper-Pearson Binomial Verifier (`openaudit clinical-verify`)**
   - Audits `ClinicalTrials.gov` v2 JSON results and clinical/AI percentage tables (file or directory batch): prioritizes longitudinal `class.denoms` visit denominators, separates `UNINFORMATIVE` large-$N$ lattices (`N >= 100 * 10^d`) and `POPULATION_SD_ONLY` rows, exempts continuous `%` biomarkers (`HbA1c %`, `LVEF %`), multiple imputation, Kaplan-Meier, and diagnostic ratios, checks demographic partition closure, and inverts exact Clopper-Pearson 95% CIs across arbitrary trial sizes ($N > 2,000$ uncapped).
4. **Multi-Panel PDF $\leftrightarrow$ `.xlsx` Affine Plot Reconciler & Bar-Dot Geometry (`openaudit plot-reconcile`, `plot-selfcheck`)**
   - Unpacks PDF streams, rectangular `W / W*` clipping masks, and nested `/Subtype /Form` XObjects (`Do`, `depth <= 8`) across `q/Q/cm` CTM stacks; computes exact Student-$t$ critical values $t_{0.975, \text{df}}$ via 60-step incomplete-Beta bisection; checks intra-panel bar-dot-errorbar geometry; and reconciles vector plots against `.xlsx` replicate columns via scale-normalized sorted-$L_1$ bipartite matching.
5. **Cross-Table Dual-Rounding Interval Reconciler (`openaudit table-reconcile`)**
   - Aligns main-text Markdown/CSV/TSV/`.xlsx` tables against appendix tables (with automatic transposition), separating cross-precision compatibility (`81.5` vs `81.48`), half-ULP rounding convention ties (`78.4` vs `78.5` -> `ROUNDING_CONVENTION_DEPENDENT`), and disjoint interval discrepancies (`CROSS_TABLE_INTERVAL_DISCREPANCY`).
6. **Hardened OOXML, Post-Correction Gate & GraphPad Prism Auditor (`openaudit lint`, `prism-lint`)**
   - Streaming ZIP-bomb (`<= 32 MiB` file, `<= 64 MiB` uncompressed, `<= 2,000` entries, `<= 100:1` ratio) and UTF-8/16/32 anti-XXE XML guards; `xl/styles.xml` `numFmt` fixed, `#`, and Excel `General` significant-figure inference; `--post-correction-check` stacked-subtable segmentation, `<f>`/`<v>` formula cache desync, and `#DIV/0!` / `#NAME?` scanning; plus in-memory `.pzfx`/`.prism` exclusion mask and fit-constraint inspection.
7. **Instrument Headers, `D3` Benign Reuse Suppressor & `T0` Merkle Watch Ledger (`trace-header`, `duplicates`, `snapshot-t0`, `diff-snapshot`, `watch-ledger`)**
   - Read-only Axon `.abf` (`v1`/`v2`) and Flow Cytometry `.fcs` (`2.0`–`3.2`) header checks; 5-class `D3` duplicate-block suppressor (`92.96%` noise reduction across `4.738M` cells); `< 1 ms` zero-copyright SHA-256 column snapshots and RFC 6962 domain-separated Merkle `watch-ledger` with ASN.1 DER `RFC 3161` timestamp verification.
8. **50-Digit `SEM CR / AVE` Closed-Interval & Water-Filling Verifier (`openaudit sem-verify`)**
   - Evaluates 50-digit `Decimal` loading pre-images under `ROUND_HALF_UP` and `ROUND_HALF_EVEN`, exact $O(k \log k)$ piecewise-linear water-filling `S_max(Q)` and concave secant-chord `S_min(Q)` joint `(CR, AVE)` feasibility, summary-only Cauchy-Schwarz Spearman-Brown envelopes, and unstandardized (`|lambda| > 1` / OR / HR) exemptions.
9. **8-Stream PRNG Verifier with 2D `Plot Jitter` Exemption (`openaudit rng-verify`)**
   - Tests `.xlsx`, `.csv`/`.tsv`, `.json`, and vector `.pdf` series against 8 reference PRNG streams (`Python`/`NumPy`/`R`/`MATLAB` MT19937 and `NumPy` PCG64) via Fourier-Motzkin affine interval elimination and Bonferroni FWER (`10^-12`), automatically exempting disclosed simulations and 2D categorical `geom_jitter`/Prism strip x-jitter when the orthogonal measurement axis is non-PRNG.
10. **64-Point Affine Dihedral Vector-Curve Reuse Detector (`openaudit curve-reuse`)**
    - Extracts vector polylines across `.pdf`, `.pzfx`, `.prism`, `.xlsx`, `.csv`/`.tsv`, and `.json`, computing 64-point chord-length resampled `[0, 1]^2` affine-invariant signatures across 4 axis-aligned dihedral symmetries with quadratic-residual complexity gating and shared-baseline exemptions.
11. **Read-Only Stdio MCP Server (`openaudit mcp` / `openaudit-mcp`)**
    - Zero-dependency JSON-RPC 2.0 `stdio` server exposing `21` read-only tools (`run_preflight`, `query_observatory_v4`, `check_grim_grimmer_sprite`, `check_debit`, `check_tides_bounds`, `lint_source_data`, `scan_duplicate_blocks`, `create_t0_snapshot`, `diff_t0_snapshot`, `verify_stat_triplet`, `verify_two_group_summary`, `audit_prism_project`, `check_pdf_bar_dot_geometry`, `inspect_trace_header`, `reconcile_pdf_plot_xlsx`, `watch_ledger`, `reconcile_tables`, `verify_clinical_trial_summary`, `verify_rng_sequences`, `verify_sem_construct`, `scan_curve_reuse`). Decimal values must be passed as JSON `string` literals to preserve trailing significant zeros.

## 3. Complementary Ecosystem Matrix

| Capability | `truthlens-openaudit` (`v0.6.0`) | `scrutiny` (R) | `rsprite2` (R) | `unsum` / `CLOSURE` (R+Rust) | `strait` / `TIDES` (R) | `statcheck` (R) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Runtime & Dependencies** | **Python $\ge 3.10$ stdlib (`0` deps)** | R + CRAN deps | R + CRAN deps | R + compiled Rust | R + CRAN deps | R + CRAN deps |
| **`GRIM` (`7` modes, $Nk < 10^d$) & Exact `GRIMMER` ($N \in \{1..4\}$ Diophantine)** | **Yes (`N-1` vs `N`)** | Yes | — | — | — | — |
| **Bounded Reconstruction & Exhaustive Set Envelope (`CLOSURE` + `horns`)** | **Yes (0-recursion simplex)** | — | Heuristic SPRITE | Exhaustive `CLOSURE` + `horns` | — | — |
| **Binary `DEBIT` & Finite-$N$ Continuous `TIDES` Bounds** | **Yes ($O(1)$ `debit` & `tides`)** | `DEBIT` | — | — | `TIDES` | — |
| **Closed-Interval $(t,F,\chi^2,Q,r,z) \leftrightarrow p$, $\eta_p^2$, Two-Group & `SEM CR/AVE`** | **Yes (`df` $\le 10^8$, $O(k \log k)$ SEM)** | — | — | — | — | Inline APA text |
| **8-Stream PRNG + 2D `Plot Jitter` Guard, Vector `Curve-Reuse` & Containers (`MCP`)** | **Yes (`21` CLI + `21` MCP tools)** | — | — | — | — | PDF/HTML text |
