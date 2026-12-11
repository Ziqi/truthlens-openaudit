<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Multi-Domain 10.33-Million-Cell Empirical Calibration & Flagship Case Report (`v0.4.0`, 2026)

![Multi-Domain 10.33M-Cell Empirical Overview & Flagship Cases](../figures/fig_v040_10m_flagship_cases_en.png)

> **Software & Provenance Baseline:** `truthlens-openaudit v0.4.0` (`Python >= 3.10` standard library only, `dependencies = []`, MIT License, `REUSE 3.3` compliant, `14` CLI subcommands, `13` read-only JSON-RPC 2.0 MCP tools, `1,049 / 1,049` deterministic verification vectors, `5,000` structured parser-fuzzing iterations, OpenSSF Best Practices Silver `#17730` [`265%`], Archival Concept/Version DOI [`10.5281/zenodo.24943547`](https://zenodo.org/records/24943547)).
>
> **Zero-Copyright Offline Reproduction (`< 0.5 s`):**
> ```bash
> python3 benchmarks/reproduce_flagship_cases.py
> python3 benchmarks/reproduce_flagship_cases.py --json
> ```
>
> **Epistemic Neutrality Contract:** Every entry in this report adheres strictly to the three-part scientific reporting structure: **(1) Observed Facts $\rightarrow$ (2) Dual-Rounding / Dual-Denominator Mathematical & Baseline Tests $\rightarrow$ (3) Benign Technical Explanations**. No raw copyrighted third-party `.xlsx` or `.pdf` files are redistributed (`contains_raw_cell_values = false`), and zero inferences regarding author intent, causality, or regulatory/ethical determinations are made.

---

## 1. Cumulative Empirical Corpus Summary (`10,333,677` Cells Across `632` Public Records)

Across the initial biomedical and AI baselines plus six `OAC` clean-room waves (`8` primary tracks timestamped via DigiCert `RFC 3161` PKI tokens), `truthlens-openaudit` processed **`632` publicly accessible scientific, clinical, and machine-learning records (`10,333,677` verified cells)** offline with **`0` unhandled parser exceptions**:

| Corpus Wave | Domain & Container Modalities | Public Records | Verified Cells | Key Calibration & Verification Outcomes |
| :--- | :--- | :---: | :---: | :--- |
| **Biomedical Baseline (`Track B` + `Case 01`)** | `16` biomedical articles (`34` `.xlsx` workbooks, `586` sheets) | `16` | `3,195,163` | Across `15` Open-Access control papers (`3,138,692` cells), `46.7%` contain `0` live formulas, `80.0%` contain `sheetId` gaps, and non-prefix interior `+1`-digit insertions occur in **`0 / 107,208` paired cells** (`UCB < 2.80e-5`). |
| **`OAC-20261209-001` (Wild Multi-Modal)** | `40` wild files (`.xlsx`, vector `.pdf`, `.pzfx`, `.prism`, `.abf`, `.fcs`, PMC text) | `33` | `2,455,539` | **`0` unhandled exceptions and `0` Tier-1 false positives** (`RFC 3161` serial `0x2BE0C8F3F5FB37F69A1905CCB946898B`). |
| **`OA-BENCH-01` (Open-Weights LLM Wave 1)** | `17` open-weights LLM repositories (`62` evaluation tables) | `17` | `2,060` | `13/14` fixed-benchmark cells match `R=1` integer lattices; `1/27` macro-averages reconciled via pre-rounding interval `[47.90, 48.00]`; `6/27` fall outside closed component intervals. |
| **`OAC-20261209-002` (Paired Plot $\leftrightarrow$ Sheet)** | Biomedical, materials & psychology `.xlsx`/`.pzfx` paired with `27` vector PDFs | `28` | `1,738,838` | `0` false positives; empirically established that `24/27` publication PDFs use `W/W*` clip boxes and nested `/Form` XObjects (`Do`), motivating `v0.4.0` multi-panel affine unrolling. |
| **`OAC-20261209-003` (`T0` Ledger & Errata)** | `12` newly published 2026 *Nature*-portfolio supplements + `10` *Author Corrections* | `22` | `1,743,311` | Zero-copyright Merkle hashes over `1,083` numeric columns; isolated `1` summary-row offset (`T0-10`) and `6` hardcoded formula-column breaks (`CORR-03`). |
| **`OAC-20261209-004` (Reasoning/VLM & Clinical Wave 1)** | `17` Reasoning/VLM/Agent technical reports + `18` `ClinicalTrials.gov` v2 studies | `35` | `6,327` | Completed in **`0.41 s`**; `41/41` (`100%`) participant percentage lattices and `59/59` (`100%`) demographic partitions consistent. |
| **`OAC-20261209-005` (Broad Multi-Domain Sweep)** | `280` PMC full texts (`1,384` triplets), `72` `.xlsx`, `18` `.pzfx`, `27` AI reports, `60` Phase 2/3 trials | `457` | `1,170,014` | Four specificity rules suppressed `72/75` potential clinical false alarms while isolating `SHOW-01`..`SHOW-08` (`RFC 3161` serial `0x64834DA6723ACF054D209EE29100894C`). |
| **`OAC-20261209-006` (Isolated Holdout Vault)** | Physically isolated 2026 multi-modal holdout records | `34` | `22,425` | `0` parser crashes; sealed under HMAC-SHA256 zero-overlap decontamination (`RFC 3161` serial `0xFDDBA58EC85CDAB7F11B4B0FFA29379B`). |
| **Primary Empirical Total (Deduplicated\*)** | **Biomedicine, Clinical Registries, Materials/Chemistry, Psychology & AI** | **`632*`** | **`10,333,677`** | **Deterministic offline stdlib execution (`0` external runtime packages)** |
| *(Auxiliary `D3` Reuse Ablation)* | *20-article multi-journal Open-Access `.xlsx` reuse ablation* | *(20)* | *(4,738,000)* | *Five benign scientific reuse suppressors reduced control duplicate pairs from `497` to `35` (**`92.96%` noise reduction**).* |

> *\*Note: Per-wave record rows sum to `642` (`16 + 33 + 17 + 28 + 22 + 35 + 457 + 34`); deduplicating the `10` paired `Author Correction` records in `OAC-20261209-003` that share a parent publication identifier yields **`632` unique public records**, while verified cell counts across waves are strictly disjoint and sum to **`10,333,677` cells**.*

---

## 2. Nine Reproducible Flagship Case Studies (`Case 01` + `SHOW-01`..`SHOW-08`)

### 2.1 `Case 01`: Two-Sided Biophysical Sensitivity & OOXML Digit-Insertion Audit (`10.1038/s41586-026-10661-x`)

- **Observed Facts:** Across all `10` official `Source Data` `.xlsx` workbooks (`28` sheets, `56,471` numeric cells), `2` supplementary PDFs, and `3` cryo-EM entries (`25IH/EMD-80133`, `25II/EMD-80134`, `25IJ/EMD-80135`):
  1. *Concordant & robust elements:* `3/3` PDB/EMDB resolutions (`2.8 Å`, `2.5 Å`, `3.1 Å`) and `16` cross-sheet column pairs match `100.0%` (`0` PDF `8BIM` markers). Across `5` activation groups (`G1`–`G5`, `61` differing cells, `59/61 [96.7%]` on the `V >= -30 mV` plateau), matched-column Levenberg–Marquardt Boltzmann refitting shows **`4/5` groups (`G1, G3, G4, G5`) shift half-activation midpoint $V_{50}$ by `< 0.8%`** (`0.0004`–`0.34 mV`; `G2` shifts `+0.86 mV [2.92%]` overall and **`-0.0019 mV [0.007%]`** on its `367` strictly paired cells).
  2. *Cross-sheet digit & residual structure:* All `5/5` activation groups are closer to `1.0` in Worksheet Set A; **`40/61` (`65.6%`)** are post-decimal non-prefix interior `+1`-digit insertions preserving `>= 3` identical trailing digits (e.g., `0.903766` vs `0.9903766`, `0.8309` vs `0.98309`), `16/61` pair integer `1` against multi-digit floats, and `1/61` is an exact sign inversion (`+0.4303` vs `-0.4303`). Plateau residual `SS` changes by **`15.96x` in `G3`** ($R^2$: `0.9414` vs `0.5342`) and **`3.55x` in `G5`** ($R^2$: `0.9624` vs `0.8842`).
- **Mathematical & Baseline Tests:** Exact two-sided group-level sign test ($k = 5$): $p = 2 / 2^5 = 0.0625$ (one-sided $p = 0.03125$); $\pm 5$ row/column shift search matches `0/45` forward and `0/61` reverse. In `15` Open-Access *Nature Communications* control articles (`3,138,692` scanned cells; `107,208` paired cells), non-prefix interior `+1`-digit insertions (`>= 3` tail digits) occur in **`0 / 15` papers (`0 / 107,208` paired cells; `95% Rule-of-Three UCB < 2.80e-5`; `100/100` synthetic recall)**.
- **Benign Technical Explanations:** Manual cross-workbook table consolidation, intermediate re-normalization re-entry, or keyboard transcription artifacts concentrated on the depolarized plateau where $V_{50}$ remains insensitive.

---

### 2.2 `SHOW-01`..`SHOW-04`: Published ANOVA Test-Statistic $\leftrightarrow p$ Reversals & Effect-Size Cross-Locks (`openaudit stat-verify`)

Using pure-stdlib log-space modified Lentz continued fractions (`< 1e-13` accuracy against incomplete Beta $I_x(a, b)$) over closed input rounding intervals under both `ROUND_HALF_UP` and `ROUND_HALF_EVEN`:

| Case ID | Public Article & Location | Published Triplet | Closed-Interval Recomputed $p$ (`openaudit stat-verify`) | Mathematical & Effect-Size Cross-Check |
| :--- | :--- | :--- | :--- | :--- |
| **`SHOW-01`** | *Nature Communications* (2024)<br>`PMC11126597` (`10.1038/s41467-024-48331-z`), Fig. 1e | `F(1, 17) = 3.57, p = 0.001`<br>`F(1, 17) = 0.78, p = 0.04` | Point **`p = 0.0760`**, interval **`[0.0758, 0.0762]`** (`76x`)<br>Point **`p = 0.3895`**, interval **`[0.3880, 0.3910]`** (`9.7x`) | Both consecutive two-way RM-ANOVA main/interaction triplets cross $\alpha = 0.05$ (`STAT_P_MISMATCH`). |
| **`SHOW-02`** | *Scientific Reports* (2025)<br>`PMC11968998` (`10.1038/s41598-025-95948-1`), Fig. 4 | `F(19, 52) = 0.57, p < 0.01`,<br>`partial eta2 = 0.176` | Point **`p = 0.9106`**, interval **`[0.9072, 0.9139]`** (`> 91x`) | Identity $\eta_p^2 = \frac{19 \times 0.57}{19 \times 0.57 + 52} = \mathbf{0.1724} \approx 0.176$ algebraically confirms `F = 0.57` is not a `5.7` decimal typo (which would require $\eta_p^2 = 0.6756$). |
| **`SHOW-03`** | *Frontiers in Neuroscience* (2023)<br>`PMC10461095` (`10.3389/fnins.2023.1228062`) | `F(2, 216) = 2.25, p = 0.05`,<br>`partial eta2 = 0.02` | Point **`p = 0.1079`**, interval **`[0.1073, 0.1084]`** (`2.16x`) | Crosses $\alpha = 0.05$; $\eta_p^2 = \frac{2 \times 2.25}{2 \times 2.25 + 216} = \mathbf{0.0204} \approx 0.02$ confirms `F = 2.25` (sphericity $\epsilon \le 1$ only increases $p$). |
| **`SHOW-04`** | *PLOS ONE* (2025)<br>`PMC12367138` (`10.1371/journal.pone.0330874`) | `F(2, 42) = 1.184, p = 0.000`,<br>`partial eta2 = 0.867` | Point **`p = 0.3161`**, interval **`[0.3159, 0.3162]`** | Recomputed $\eta_p^2(1.184) = 0.0534$, whereas $\eta_p^2 = 0.867$ implies $F = \frac{42 \times 0.867}{2 \times 0.133} \approx \mathbf{136.9}$ (~`115x` internal ratio). |

- **Benign Technical Explanations:** Row/column transposition when copying multi-row ANOVA software tables (e.g., pairing an interaction $F$ and $\eta_p^2$ with an adjacent main-effect or post-hoc $p$-value), decimal-point shift in $F$ (`SHOW-04`) paired with 3-decimal `p = 0.000` display truncation, or covariate/multiplicity-adjusted model outputs reported alongside unadjusted degrees of freedom.
- **One-Command Reproduction:**
  ```bash
  openaudit stat-verify --type F --df1 1 --df2 17 --stat 3.57 --p 0.001
  openaudit stat-verify --type F --df1 19 --df2 52 --stat 0.57 --op "<" --p 0.01
  openaudit stat-verify --type F --df1 2 --df2 216 --stat 2.25 --p 0.05
  openaudit stat-verify --type F --df1 2 --df2 42 --stat 1.184 --p 0.000
  ```

---

### 2.3 `SHOW-05`: Phase 3 Clinical Registry Clopper–Pearson Dual Inversion (`ClinicalTrials.gov NCT05620823`)

- **Observed Facts:** Across `78` public `ClinicalTrials.gov` v2 studies (`18` in `OAC-004` + `60` Phase 2/3 studies in `OAC-005`), prioritizing `class.denoms` longitudinal visit denominators and exempting continuous `%` means (`HbA1c %`, `LVEF %`), multiple imputation (MI), Kaplan–Meier survival estimates, and diagnostic sensitivity/specificity/PPV/NPV ratios eliminated `72 / 75` potential false positives while isolating **Phase 3 study `NCT05620823` (Povorcitinib, Week 42)**:
  - **Week 36 row:** Denominator `N = 59`, response rate **`78.0%`**, 95% CI **`[65.3%, 87.7%]`**.
  - **Week 42 row (immediately adjacent):** Denominator `N = 57`, response rate **`78.0%`**, 95% CI **`[65.3%, 87.7%]`**.
- **Mathematical & Baseline Tests (`openaudit clinical-verify`):**
  - At integer denominator $N = 57$: $44 / 57 = 77.1930\% \rightarrow \mathbf{77.2\%}$ (exact Clopper–Pearson 95% CI **`[64.16%, 87.26%]`** $\rightarrow$ `[64.2%, 87.3%]`) and $45 / 57 = 78.9474\% \rightarrow \mathbf{78.9\% / 79.0\%}$ (exact 95% CI **`[66.11%, 88.62%]`** $\rightarrow$ `[66.1%, 88.6%]`). No integer $k \in [0, 57]$ rounds to `78.0%` under either `ROUND_HALF_UP` or `ROUND_HALF_EVEN`.
  - Inverting exact incomplete-Beta Clopper–Pearson bounds over $|n - 57| \le 25$ uniquely recovers **`k = 46, n = 59` (`46 / 59 = 77.9661% -> 78.0%`, 95% CI `[65.2743%, 87.7136%] -> [65.3%, 87.7%]`)**, matching the adjacent Week 36 (`N = 59`) row digit-for-digit.
- **Benign Technical Explanations:** Clerical row-template copy during PRS results entry where the Week 42 observed visit denominator was updated (`59 -> 57`) without refreshing the copied percentage and 95% CI fields, or a full-cohort (`N = 59`) LOCF/MI point estimate paired with an observed-case `class.denoms` count (`N = 57`).

---

### 2.4 `SHOW-06` & `SHOW-07`: Supplement OOXML Formula Errors, Erratum Breaks & GraphPad Prism Mask Asymmetry

- **Observed Facts:**
  - **`OAC-003` (`22` *Nature*-portfolio 2026 Source Data & *Author Correction* workbooks, `1,743,311` cells):** Detected `1` summary-row arithmetic offset (`T0-10`) and `6` hardcoded literal breaks inside contiguous formula columns (`CORR-03`).
  - **`SHOW-06` (Zenodo `10.5281/zenodo.14703641` & `10.5281/zenodo.17086441`):** Streaming OOXML inspection detected **`2,440` residual formula-error tokens** (`#NAME? = 1,396`, `#DIV/0! = 581` including summary header `B1 = #DIV/0!`, `#N/A = 380`, `#VALUE! = 83`) and **`793` formula `<f>` cells missing cached `<v>` values**.
  - **`SHOW-07` (Dryad `10.25338/B8M32V` & `10.5061/dryad.9p8cz8wf7`):** Against a `15 / 18` zero-warning `.pzfx` baseline (after filtering empty `<d Excluded="1"/>` XML tags), `openaudit prism-lint` observed **`33.3%` single-arm numeric `Excluded="1"` mask asymmetry** (`4` masked numeric replicates in a single `TNF` treatment arm vs. `0%` in control).
- **Mathematical & Structural Tests:** `post-correction` segments stacked subtables independently along blank/header boundaries and applies `0.5 ULP` IEEE-754 display-rounding tolerance on summary rows.
- **Benign Technical Explanations:** Programmatic `openpyxl` / `xlsxwriter` / R exports write `<f>` strings without evaluating `<v>` caches unless resaved in desktop Excel; `#NAME?` tokens arise when modern `_xlfn.` / `_xludf.` Excel functions are opened in older spreadsheet engines; Prism `Excluded="1"` flags routinely reflect pre-specified ROUT/Grubbs outlier screening or documented technical well failures.

---

### 2.5 `SHOW-08` & `OA-BENCH`: Pre-Rounding Saves, Stale Summaries & Sampling Lattices Across `61` AI Technical Reports

- **Observed Facts & 50-Digit `Decimal` Interval Tests (`17 + 17 + 27 = 61` AI Reports):**
  1. **Pre-Rounding False-Positive Prevention (`Phi-3.5-mini-instruct` Table 1):** `Mistral-7B-Instruct-v0.3` lists 8 scores (`47.4, 15.0, 31.8, 43.9, 54.0, 57.2, 58.8, 75.5`) whose displayed mean is `47.95` vs. printed `47.9`. Propagating $\pm 0.05$ per cell yields feasible unrounded mean **`[47.90, 48.00]`**, intersecting `[47.85, 47.95]` (`PRE_ROUNDING_COMPATIBLE`).
  2. **Out-of-Interval Summary Detection (`Phi-3.5-mini-instruct` Table 13):** `GPT-4o` (`62.54`) lies inside `[62.5308, 62.5558]`, whereas 6 adjacent columns fall outside their closed unweighted intervals (e.g., `Llama-3.1-8B-Instruct` printed **`29.29`** vs. feasible **`[33.3725, 33.3975]`**, `-4.10` points below its displayed sub-scores).
  3. **`SHOW-08` Discrete Benchmark Sampling Lattices (`DeepSeek-V3`, `Llama-3`, `GLM-4-9B` & `AIME24`):**
     - `DeepSeek-V3` (`arXiv:2412.19437`) reports **`24.5%`** on `SWE-bench Verified` ($N = 500$). At single-run $R = 1$, $122 / 500 = 24.4\%$ and $123 / 500 = 24.6\%$ (`0.2%` lattice step), whereas multi-run `avg@2` ($245 / 1000 = 24.50\%$) or even-$R$ averaging is exact.
     - `GLM-4-9B-Chat` reports `71.8%` on `HumanEval` ($N = 164$; infeasible at $R \in \{1,2,3\}$, exact at $R = 4$ via $471 / 656 = 71.80\%$); Meta `Llama-3` (`arXiv:2407.21783`) aligns `9/11` in-house `HumanEval` columns to $k/164$ while `2` cited external baseline columns (`92.0%`, `68.0%`) reflect integer-rounded or multi-seed literature citations; Reasoning reports on `AIME24` ($N = 30$) exhibit `31 / 107` sub-lattice values consistent with `avg@64` stochastic decoding.
  4. **Cross-Table Dual-Regime Reconciliation (`openaudit table-reconcile`):** Distinguishes benign `1`-decimal vs. `2`-decimal rounding (`81.5` vs. `81.48` $\rightarrow$ `TABLE_RECONCILE_CONSISTENT`) from `Qwen3` Thinking vs. Non-Thinking evaluation tables (`16 / 50` cross-table pairs).
- **Benign Technical Explanations:** Unannotated `avg@R` (`temperature > 0`) multi-sample evaluation, task-weighted vs. macro-unweighted aggregation, or late-stage sub-row refreshes prior to regenerating Markdown summary rows.

---

### 2.6 Out-of-Sample 2025–2026 Validation Waves (`OAC-007` & `OAC-008`: `172` Fresh Records, Clean Base Rates & `SHOW-09`..`SHOW-21`)

To evaluate out-of-sample generalization without rule retuning (and to document positive clean rates alongside deterministic discrepancies), two strictly deduplicated 86-record 2025–2026 waves (`172` cumulative out-of-sample public records, `804` total audited records when combined with the `632`-record primary baseline) were audited under frozen `v0.4.0` rules and anchored via DigiCert `RFC 3161` timestamps (`0x41009649797E203CF03801B38AE2F76E` and `0x31F931976B333BFA535B73230EF988F4`):

- **Negative-Control & Clean Pass-Rate Stability:** **`79 / 86` (`91.9%`)** records in `OAC-007` and **`80 / 86` (`93.0%`)** records in `OAC-008` passed all Tier-1 closed-interval checks cleanly (`0` crashes; `1,414 / 1,414` clinical demographic/subtotal closure checks passed with `0` false alarms). Full 4-state (`CONSISTENT`, `EXEMPT`, `DISCREPANCY`, `TWO_SIDED`) structured evidence tables are archived in [`docs/data/observatory_vault.json`](../docs/data/observatory_vault.json) and interactive at [`https://ziqi.github.io/truthlens-openaudit/`](https://ziqi.github.io/truthlens-openaudit/).

| Case ID | Verdict | Public Source & Wave | Printed Observation | 50-Digit Symbolic Closed-Interval Result & Candidate Benign Explanation |
| :--- | :---: | :--- | :--- | :--- |
| **`SHOW-09`** | `DISCREPANCY` | *Front. Neurosci.* (2025) `PMC12714972` (`OAC-007`) | `F(1,17)=2.953, p=0.012, eta2=0.148`; `F(1,17)=3.988, p=0.042, eta2=0.190`; `Z=-1.90, p=0.048` | `p in [0.10385, 0.10390]`, `[0.06208, 0.06211]`, `[0.05678, 0.05809]` (all `> 0.05`); exact 3-decimal $\eta_p^2$ (`0.1480`, `0.1900`) locks `F(1,17)`, consistent with cross-row `p` transcription. |
| **`SHOW-10`** | `DISCREPANCY` | *Transl. Psychiatry* (2025) `PMC11914586` (`OAC-007`) | Fig. 5A `F(1,7)=3.51, P=0.011` (adjacent `F(4,28)=2.02, P=0.119` exact) | `p in [0.10294, 0.10335]` (`9.4x`; asymptotic $\chi^2(1)$ lower bound `0.0610 > 0.05`); consistent with digit typo in `F` (~`11.8`) or row offset. |
| **`SHOW-11`** | `DISCREPANCY` | *Commun. Biol.* (2025) `PMC12722742` (`OAC-007`) | Control EGFP prose states "no significant changes", prints `F(1,12)=0.002, P=0.009` | `p in [0.96094, 0.96974]` (`pt 0.96506`); benign proofreading typo that leaves the paper's stated non-significant conclusion unchanged. |
| **`SHOW-12`** | `DISCREPANCY` | `ClinicalTrials.gov` `NCT05620836` (`OAC-007`) | Week 24 NRS30 header `N=103`, `61.5% [51.0%, 71.2%]` (`81/82` other `%` pass) | Clopper–Pearson uniquely locks **`59 / 96`** (`61.46% [50.97%, 71.22%]`), matching 7 participants missing Week-24 evaluable scores. |
| **`SHOW-13`** | `DISCREPANCY` | `ClinicalTrials.gov` `NCT06864143` (`OAC-007`) | Three vaccine arms (`N=97, 91, 93`): `60.4%`, `77.8%`, `66.3%` + 95% CIs | Simultaneously locks $N_{\text{eff}} = N - 1$ in all three arms: **`58/96`**, **`70/90`**, **`61/92`** (1 missing paired titer per arm). |
| **`SHOW-14`** | `DISCREPANCY` | `ClinicalTrials.gov` `NCT05480228` (`OAC-007`) | Four responder cells at `N=61` (`41.3%, 40.6%, 25.4%, 28.1%`) & CIs `[0.41, 1.83]` | `0/4` fit `N=61`; `4/4` match ITT Started `N=63/64`, with between-arm Odds Ratio CIs (`> 1.0`) pasted into single-arm dispersion fields. |
| **`SHOW-15`** | `EXEMPT` | `InternVL3` / `Phi-4-Mini` `arXiv:2504.10479` (`OAC-007`) | `HumanEval` ($N=164$) prints `78.1%` (`10/12` peer rows exact $k/164$) | `128/164 = 78.0488%` rounds in 1 step to `78.0%`, or via **two-stage decimal `ROUND_HALF_UP`** (`78.0488% -> 78.05% -> 78.1%`). |
| **`SHOW-16`** | `DISCREPANCY` | *Front. Nutr.* (2026) `PMC13230036` (`OAC-008`) | Claimed-sig `F(3,28)=2.89, P=0.047`; claimed-nonsig `F(5,24)=3.09, P=0.02` | Bidirectional swap: `F(3,28)=2.89 -> p = 0.0530 > 0.05`, while `F(5,24)=3.09 -> p = 0.0272 < 0.05`. |
| **`SHOW-17`** | `DISCREPANCY` | *Front. Nutr.* (2026) `PMC13624110` (`OAC-008`) | `df1=1` (`epsilon==1`): `F(1,9)=11.58, p=0.001, eta2=0.563` & `F(1,9)=5.14, p=0.049, eta2=0.364` | Exact 3-decimal $\eta_p^2$ (`0.5627 -> 0.563`, `0.3635 -> 0.364`) locks `F(1,9)`, while true `p = 0.00784` (`7.84x`) and `0.04959 -> 0.050`. |
| **`SHOW-18`** | `DISCREPANCY` | `ClinicalTrials.gov` `NCT05127434` (`OAC-008`) | Phase 2/3 RSV `mRNA-1345` Day 181 RSV-A `N=468`, `15.7% [12.5%, 19.3%]` | Unattainable at `N=468` (`15.6%`/`15.8%`); Clopper–Pearson recovers **`73 / 465 = 15.70%`**, matching adjacent RSV-B `N=465` (`-3` subjects). |
| **`SHOW-19`** | `DISCREPANCY` | `ClinicalTrials.gov` `NCT06602531` (`OAC-008`) | H5N1 saRNA vaccine `N=23, 9.1% [1.1%, 29.2%]` + `4.6% (N=22)` & `79.0% (N=19)` | Separates unique $N-1$ shift (**`2 / 22 = 9.09% [1.12%, 29.16%]`**) from two benign two-stage rounding cells (`1/22->4.55->4.6%`, `15/19->78.95->79.0%`). |
| **`SHOW-20`** | `DISCREPANCY` | `GLM-4.5` `arXiv:2508.06471` (`OAC-008`) | Agentic `o4-mini` prints `50.1` (`9/10` peers match formula); `SWE-bench` `N=500` `o3 = 69.1%` | Hierarchical formula yields `50.97 -> 51.0` (consistent with `51.0 <-> 50.1` transposition); `69.1%` odd tenth reflects multi-run citation. |
| **`SHOW-21`** | `DISCREPANCY` | `S*` `arXiv:2502.14382` (`OAC-008`) | `LiveCodeBench v4` `Generated Tests` `(42.3, 57.8, 55.2, 65.9)` prints `Avg. = 53.1` | Exact unweighted interval **`[55.25%, 55.35%]` (`55.3%`)** vs. printed `53.1%`, reversing baseline ranking against `Public Only (53.8%)`. |

---

## 3. Neuro-Symbolic Local Assist Benchmark (`Gemma-4-26B-A4B` `MLX rsLoRA v2`–`slot-v4`, Optional Layer)

While `truthlens-openaudit` remains **100% deterministic Python standard library (`dependencies = []`)** so every finding is mathematically provable without GPUs or LLMs, we evaluated optional local Apple Silicon `MLX rsLoRA` slot-extraction adapters (`71 MB`, trained in physical cleanroom isolation with `0%` 14-gram overlap against HMAC-sealed holdout vaults) strictly as front-end parsers feeding our 50-digit `Decimal` solvers:
- **186-Item Decontaminated Wild Holdout Exam (`rsLoRA v2` on `OAC-006`):** Achieved **`171 / 171` (`100.0%`)** unstructured prose statistical-triplet slot & operator concordance and **`68 / 68` (`100.0%`)** OOD dual-panel vector plot subpanel count concordance (`IoU` `0.5276 -> 0.8261`).
- **Multi-Row Clinical/AI Table & Warm-Batch Noisy Caption Holdouts (`slot-v3` & `slot-v4`):** Passed **`15 / 15` (`100.0%`)** multi-row `OAC-007` clinical/AI table holdout (`slot-v3`), **`36 / 36` (`100.0%`)** frozen `unseen36` regression, and **`20 / 20` (`100.0%`, `2.11 s/doc` warm single-load batch, `2.43x` steady speedup)** `OAC-008` + Unicode scientific-notation caption holdout (`slot-v4`).
