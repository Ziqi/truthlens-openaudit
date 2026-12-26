<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Changelog

All notable changes to `truthlens-openaudit` are documented in this file.

## [0.6.0] - 2026-12-26

### Added
- **Unified Lab Pre-Submission Safety Belt (`truthlens_openaudit/preflight.py`, `openaudit preflight`, MCP `run_preflight`)**:
  - One-command offline directory and multi-file verifier across `.xlsx`, `.csv`, `.tsv`, `JATS .xml/.jats`, `.html`, `.md`, `.tex`, and `.txt`, chaining 8-stream PRNG placeholder screening, hardened OOXML formula/cache/error-token & ECMA-376 checks, closed-interval `t/F/chi2/Q/r/z -> p` verification (with `B6` upward p-value monotonicity), `GRIM/GRIMMER`, `Clopper-Pearson 95% CI`, and `50-digit SEM CR/AVE`.
  - Ships with `.pre-commit-hooks.yaml` (`id: openaudit-preflight`), GitHub Actions composite `action.yml` (`mode: preflight`, zero shell-interpolated inputs), 3-line Jupyter assertion helper, SHA-256 Markdown/JSON receipts, and declarative MultiQC Custom Content (`--multiqc-json *_mqc.json`) with zero GPL dependencies.
- **Observatory `v4.0` (`100,000` Public Records, 4,096 Static Shards & Zero-Upload Browser Dropzone)**:
  - Added `truthlens_openaudit/observatory_v4.py` (`openaudit observatory-shard build|query|verify-wave`, MCP `query_observatory_v4`) implementing 4,096-bucket `SHA-256[:3]` static sharding, Kirsch-Mitzenmacher Bloom filters, `AnchoredNumericTuple v1` UTF-8 byte-offset contracts, `B1..B7` domain auto-exemption guards, and RFC 6962 Certificate-Transparency Merkle trees across **`100,000` deduplicated public records** (`22,374,447` cells, `10` wave `RFC 3161` proofs + Super-Root `d1f8ed30ab245f77...`, DigiCert TSA `0x2BE2DB5C0F3280ECE55B5AB1054329BD`), while preserving the locked `10,613`-record `v0.5.0` snapshot (`10.5281/zenodo.25324274`) and `906`-record `v0.4.1` baseline (`10.5281/zenodo.24943547`).
  - Added `docs/observatory_v4.html`: pure-browser Zero-Upload Pre-Submission Dropzone (`DecompressionStream` OOXML `.xlsx` + `JATS` + `WebWorker` `BigInt` 50-digit engine under kernel-enforced `CSP connect-src 'none'`, verified by `40` cross-container Python/Node.js Golden parity vectors; `92` cumulative JS/Python parity vectors).

## [0.5.0] - 2026-12-14

### Added
- **50-Digit `Decimal` SEM `CR / AVE` Closed-Interval & Joint Water-Filling Verifier (`truthlens_openaudit/sem_verify.py`, `openaudit sem-verify`, MCP `verify_sem_construct`)**:
  - Exact pre-rounding intervals under `ROUND_HALF_UP` and `ROUND_HALF_EVEN` for reflective CFA / CB-SEM / PLS-SEM constructs, including marginal intervals for Average Variance Extracted ($\text{AVE} = \frac{1}{k}\sum \lambda_i^2$) and Jöreskog / Fornell–Larcker Composite Reliability ($\rho_c$), plus an exact $O(k \log k)$ event-sweep water-filling upper bound $S_{\max}(Q)$ and concave secant-chord fractional-knapsack lower bound $S_{\min}(Q)$ testing simultaneous `(CR, AVE)` joint realizability.
  - Summary-envelope mode `(k, CR, AVE)` via Cauchy–Schwarz / Spearman–Brown bounds, alternative-formula diagnostics (`CR/AVE` column swap, standardized Cronbach's $\alpha$ in `CR` column, single-item `k - 1` subset match, implied residual covariance sum), `OR / HR / B > 1.0` unstandardized regression hard-negative exemptions (`SEM_EXEMPT_UNSTANDARDIZED`), and strict table block-boundary ambiguity guards (`SEM_INPUT_ERROR`).
- **8-Stream Pure-Stdlib PRNG Verifier & 2D `Plot Jitter` Geometric Exemption (`truthlens_openaudit/rng_verify.py`, `openaudit rng-verify`, MCP `verify_rng_sequences`)**:
  - Bit-exact and 1-ULP outward-interval reference generators for `numpy_mt19937` (`rand`/`randn`), `numpy_pcg64` (`random`), `matlab_mt19937` (`rand`), `python_mt19937` (`random`/`gauss`), and `r_mt19937` (`runif`/`rnorm`), paired with 2D Fourier–Motzkin affine rounding-interval elimination and four-corner Bonferroni FWER $p$-value gating (`--decoy` null calibration).
  - Orthogonal 2D PDF scatter-strip (`tagged_markers` with calibrated numeric spine ticks) and strict tabular plot-X coordinate `Plot Jitter` exemption (`BENIGN_PLOT_JITTER_EXEMPT`), suppressing benign `ggplot2::geom_jitter` / GraphPad Prism horizontal jitter while retaining `100%` detection when biological measurement axes match PRNG streams.
- **`$0`-GPU Vector-Curve & Trajectory Affine Fingerprint Detector (`truthlens_openaudit/curve_reuse.py`, `openaudit curve-reuse`, MCP `scan_curve_reuse`)**:
  - Extracts multi-vertex trajectories (`n >= 8`) across vector `.pdf` panels (`ClipBox` + CTM unrolling), GraphPad Prism `.pzfx`/`.prism`, and `.xlsx`/`.csv`/`.tsv`/`.json`, filtering axes and smooth monotone curves via a quadratic-residual + slope-reversal complexity gate before resampling onto `M = 64` `[0, 1]^2` signatures across four dihedral symmetries (`IDENTITY`, `VERTICAL_FLIP`, `HORIZONTAL_MIRROR`, `ROTATE_180`) with first-difference wiggle correlation `diff_pearson_r`, double-stroke halo deduplication, and shared `Vehicle/Control` or `.pzfx` source-data correspondence classification.
- **Observatory `v3.4` (`10,000+` Public Records & 6-Solver Browser Workbench)**:
  - Added client-side JavaScript `oaSolveSem` `(CR, AVE)` closed-interval & joint water-filling solver (`52` shared Python/Node.js Golden parity vectors), `1,525` deterministic cross-tool verification vectors, and expanded empirical ledger (`> 10,000` deduplicated public records across `ClinicalTrials.gov` v2, `EuropePMC` OA, `270+` `arXiv` AI/LLM reports, and `Zenodo` supplementary containers).

## [0.4.1] - 2026-12-12

### Added
- **Zero-Recursion Frequency-Simplex `CLOSURE / SPRITE` Engine (`truthlens_openaudit/grim.py`)**:
  - Replaced element-wise recursive DFS with an explicit iterative stack over discrete support buckets $x \in [L, U]$ ($O(1)$ closed forms for $m \le 3$ and extremal $Q_{\min}/Q_{\max}$, Cantelli + Bhatia–Davis $O(1)$ bucket pruning, and $3 \times 3$ Vandermonde Cramer leaf solving), eliminating Python `RecursionError` at arbitrary $N \le 100,000$ (e.g., `openaudit grim 1.0 2000 --sd 0.000 --min 1 --max 3` completes in `~2 ms` with unique witness `{"1": 2000}`, `solution_count = 1`).
  - Added exhaustive `CLOSURE` distribution-set enumeration (`W <= 15, N <= 5,000`), Type-7 `quantile_envelope` (`q25`, `median`, `q75`, `iqr` + optional `--median` cross-check), `horns_index_envelope` (`unsum::horns` scale-invariant dispersion index), `--bounds-type {theoretical,observed_range}` (`u_0 >= 1, u_{m-1} >= 1`), `restrictions_minimum`, and `restrictions_exact`.
- **`DEBIT` & `TIDES` Solvers (`openaudit debit`, `openaudit tides`, `check_debit`, `check_tides_bounds`)**:
  - Exact $O(1)$ binary `{0, 1}` mean-dispersion feasibility solver (`DEBIT`) via integer square-root interval inversion.
  - Exact $O(1)$ finite-$N$ piecewise-convex continuous `[tides_sd_min, tides_sd_max]` envelope (`TIDES` / `strait` parity) under both `theoretical` and `observed_range` bounds.
- **Two-Group Summary $\leftrightarrow p$-Value Verifier (`openaudit stat-verify --two-group`, `verify_two_group_summary`)**:
  - Closed-interval Student equal-variance and Welch–Satterthwaite $t$-test $p$-value envelopes from single-row `(mean1, sd1, n1, mean2, sd2, n2)` summaries, plus exact binary `2x2` `(k1, n1, k2, n2)` Pearson $\chi^2$, E. Pearson $(N-1)/N\;\chi^2$, Yates continuity-corrected $\chi^2$, and Fisher exact (minimum-likelihood & doubled one-tail) verification.
- **7 Elementary Rounding Modes (`scrutiny` Parity) & Orthogonal `2 x M` Verdict Matrix**:
  - Exact integer numerator pre-images (`rounding_preimage_numerators`) for `half_up`, `half_even`, `half_down`, `trunc`, `anti_trunc`, `floor`, and `ceiling` (plus composite `either`, `up_or_down`, `all`).
  - Default `--sd-convention sample` ($N - 1$) co-evaluating `population` ($N$) in an orthogonal `verdict_matrix`, emitting **`POPULATION_SD_ONLY`** (`consistent_only_under = ["population_sd"]`) with explicit sample-vs-population witness SD comparisons instead of silently passing population-SD summaries (resolving live test feedback reported by Dr. Lukas Wallrich, maintainer of CRAN `rsprite2`).
- **Observatory `v3.3` Zero-Exfiltration 5-Solver Browser Workbench (`docs/index.html`)**:
  - Added `BigInt` frequency-simplex `GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES` and `Two-Group Mean±SD / 2x2 -> p` browser tabs (`globalThis.OpenAuditClientEngine`), verified against Python via 36 shared Golden JSON vectors (`tests/golden_v041_js_python_parity.json`) and automated `argparse` validation of all embedded CLI commands across `906` audited public records.

### Fixed
- **Strict `GRIM` Informativeness Criterion (`N * k < 10^d`) & Rational/Diophantine `GRIMMER`**:
  - Corrected off-by-one effective-domain boundary from `N * k <= 10^d` to strict `N * k < 10^d` (`max_informative_n = (10**d - 1) // k`), returning `GRIM_UNINFORMATIVE` / `UNINFORMATIVE_GRANULARITY` when unconstrained and excluding uninformative checks from `lint` and `clinical-verify` pass numerators.
  - Replaced float/sqrt decision boundaries with exact rational squared pre-images and exact Diophantine integer sum-of-squares realizability conditions for $N = 1$ ($Q = S^2$), $N = 2$ ($2Q - S^2 = r^2$), $N = 3$ ($M = (3Q - S^2)/2$ Loeschian via deterministic 64-bit Miller–Rabin + Pollard–Brent $\rho$), and $N = 4$ ($4Q - S^2 \ne 4^a(8b + 7)$).
  - Enforced paired `[scale_min, scale_max]` validation, range checking without `--sd`, structured CLI JSON errors (`INPUT_ERROR` exit `2`, `ENGINE_LIMIT` exit `3`), and strict string-typed numeric inputs on `openaudit-mcp` (`16` tools) to prevent JSON float trailing-zero erasure (`"3.10" -> 3.1`).
- **`stat-verify`, `table-reconcile`, `clinical-verify`, `ooxml`, `lint`, and `plot-*` Precision Guards**:
  - Added dynamic $O(\sqrt{\text{df}})$ Lentz budgets (`< 1e-13` precision for $\text{df} \le 10^6$) + Temme (1979) / Peizer–Pratt (1968) uniform saddle-point expansions (`100%` convergence up to $\text{df} = 10^8$), 21-point + 32-step golden-section optimization on fractional $\text{df}_1$ for $F$-tests, scale-relative scientific-notation $p$-values (`1e-4`, `2.1 × 10−8`), Cochran's $Q(\text{df})$ (excluding two-$\text{df}$ Tukey $q(k,\text{df})$), left word-boundary protection (`Effect =` / `Error =`), `±200`-char `OneTailedTxt` context detection, and 3-tier APA `p = 0.000` / `p < 0.000` triage.
  - Distinguished same-precision decimal half-ULP ties (`ROUNDING_CONVENTION_DEPENDENT`) from integer discrepancies (`CROSS_TABLE_INTERVAL_DISCREPANCY`) in `table-reconcile`; removed `N <= 2000` Clopper–Pearson cap and added directory batch support in `clinical-verify`; added optional `#` `numFmt` (`0.0#`) and `General` repeating-float display inference in `ooxml`; and replaced `df > 20 -> 1.96` with exact Student-$t$ bisection (`exact_t95_critical`) plus anti-convention-shopping guards in `plot-selfcheck` and `plot-reconcile`.

## [0.4.0] - 2026-12-09
- Multi-panel PDF `W/W*` clip-box & nested `/Form` XObject (`depth <= 8`) affine plot reconciliation, `ClinicalTrials.gov` v2 longitudinal denominator & exact Clopper–Pearson 95% CI verifier, cross-precision `table-reconcile`, zero-copyright RFC 6962 / RFC 3161 `watch-ledger`, `10,333,677`-cell empirical calibration (`632` records), and `1,049` verification vectors.
