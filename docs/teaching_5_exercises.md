<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# 15-Minute Zero-Install Classroom Worksheet: Arithmetic Consistency & Epistemic Humility in Scientific Tables

- **Target Courses**: Undergraduate / Graduate Biostatistics, Quantitative Psychology, Clinical Trial Reporting, Open & Reproducible Science Journal Clubs (`FORRT` / `ReproducibiliTea`), and AI Evaluation Methodology
- **Prerequisites**: Any laptop, tablet, or smartphone browser — **zero software installation, zero student accounts, zero data uploads**
- **Interactive Browser Console (`0` network calls)**: **[`https://ziqi.github.io/truthlens-openaudit/?ws=5`](https://ziqi.github.io/truthlens-openaudit/?ws=5)** (click **`EN`** in the top-right bar for full English UI)
- **License**: MIT / CC-BY-4.0 (freely adaptable for syllabi, lab handouts, and journal-club sessions)

---

## Pedagogical Philosophy: The Three-Part Epistemic Rule

Across **906 deduplicated public records** audited by TruthLens OpenAudit (`632` baseline records spanning `10,333,677` numeric cells + `274` out-of-sample 2025–2026 records across `OAC-007`, `OAC-008`, and `OAC-009`), **92.9% (`842/906`) pass deterministic consistency checks cleanly, and 96.5% (`874/906`) are consistent or match documented benign domain conventions** (`32` exemptions).

When a published summary triplet fails a mathematical consistency check, **arithmetic alone never reveals human intent**. Every student diagnosis in this lab must include three distinct components:

1. **Observed Artifact**: What exact numbers are printed in the published table or text?
2. **Closed-Interval Mathematics**: Over the pre-rounding closed interval (`ROUND_HALF_UP` and `ROUND_HALF_EVEN`), do feasible parameter ranges overlap?
3. **Candidate Benign Technical Explanations**: What routine workflow mechanics (row copy-paste carry-over, unrefreshed denominator headers, decimal-point typos, multi-run `avg@R` pooling) could produce the exact discrepancy?

---

## 5 Hands-On Classroom Exercises (3 Minutes Each)

### Exercise 1 · Omnibus ANOVA vs. Post-Hoc Contrast Paste (`SHOW-02`)
1. Open **[`https://ziqi.github.io/truthlens-openaudit/?ws=5`](https://ziqi.github.io/truthlens-openaudit/?ws=5)** -> Tab **`1. Stat ↔ p (F / t / χ² / z)`** (or inspect dossier **[`?inspect=SHOW-02`](https://ziqi.github.io/truthlens-openaudit/?inspect=SHOW-02)**).
2. Enter the published repeated-measures ANOVA triplet from *Scientific Reports* (2025, `PMC11968998`):
   - Type: `F`, `df1 = 19`, `df2 = 52`, `Statistic = 0.57`, `Reported p = 0.01`, `Optional partial eta^2 = 0.176`.
3. Click **`Run Closed-Interval Check`**.
4. **Lab Questions**:
   - What is the exact upper-tail $p$-value interval over $F \in [0.565, 0.575]$? Does it cross $\alpha = 0.05$?
   - Using $\eta_p^2 = \frac{\mathrm{df}_1 F}{\mathrm{df}_1 F + \mathrm{df}_2}$, does the printed $\eta_p^2 = 0.176$ agree with $F \approx 0.57$ (non-significant) or with a hypothetical typo $F = 5.7$?
   - Why does $\eta_p^2$ confirm that the omnibus $F$ really was small, pointing toward an adjacent post-hoc contrast's `p < 0.01` label pasted onto the omnibus row?

---

### Exercise 2 · When Forensic Math *Protects* a Strong Scientific Finding (`SHOW-04`)
1. Stay on **`1. Stat ↔ p (F / t / χ² / z)`** (or inspect **[`?inspect=SHOW-04`](https://ziqi.github.io/truthlens-openaudit/?inspect=SHOW-04)**).
2. Enter the published triplet from *PLOS ONE* (2025, `PMC12367138`):
   - Type: `F`, `df1 = 2`, `df2 = 42`, `Statistic = 1.184`, `Reported p = 0.0001` (printed `0.000`), `Optional partial eta^2 = 0.867`.
3. Click **`Run Closed-Interval Check`**.
4. **Lab Questions**:
   - A naive `statcheck` scan sees $F(2, 42) = 1.184$ ($p \approx 0.316$) vs. printed $p = 0.000$ and might hastily call the result a "false positive."
   - Now check the algebraic effect-size inversion: what true $F$-statistic corresponds to $\eta_p^2 \in [0.8665, 0.8675]$ with $\mathrm{df} = (2, 42)$?
   - How does three-way $(F, p, \eta_p^2)$ triangulation distinguish an isolated transcription mismatch in the printed $F$ cell (where $p = 0.000$ and $\eta_p^2 = 0.867$ agree with each other on a genuinely strong effect $F \in [136.30, 137.49], p < 10^{-18}$) from an unsupported significance claim?

---

### Exercise 3 · Clinical Trial Clopper–Pearson 95% CI Denominator Recovery (`SHOW-13`)
1. Switch to verifier sub-tab **`2. Clinical % + 95% CI`** (or inspect **[`?inspect=SHOW-13`](https://ziqi.github.io/truthlens-openaudit/?inspect=SHOW-13)**).
2. Enter the published Day 29 SARS-CoV-2 seroresponse row (`ClinicalTrials.gov NCT06864143`):
   - `Analyzed N = 97`, `Reported % = 60.4`, `95% CI Low = 49.9`, `95% CI High = 70.3`.
3. Click **`Invert Exact Clopper-Pearson 95% CI`**.
4. **Lab Questions**:
   - On denominator $N = 97$, what percentages do $58/97$ and $59/97$ produce? Why can *no* integer responder count out of $97$ round to `60.4%`?
   - Which exact $(k, n)$ pair simultaneously reproduces **both** `60.4%` and the exact incomplete-Beta 95% CI `[49.9%, 70.3%]` (with the other two arms `N=91 -> 70/90` and `N=93 -> 61/92` showing the identical $N - 1$ pattern)?
   - What common clinical-registry workflow step causes a table header to display overall per-protocol `N = 97` while an antigen-specific assay row computes $58/96$?

---

### Exercise 4 · Small-Sample Integer Granularity (`GRIM`) & Effective Sample Size
1. Switch to verifier sub-tab **`3. GRIM Integer Mean`**.
2. Suppose a 5-point Likert survey (`1` to `5`, integer responses per item) reports `N = 14`, single-item `Mean = 3.45` (`2` decimal places).
3. Click **`Check GRIM Feasibility`**.
4. **Lab Questions**:
   - Over $N = 14$, what are $48/14$ and $49/14$ rounded to two decimal places?
   - Now change `N` from `14` to `11` (or consider a 4-item composite subscale where `N_effective = 14 × 4 = 56`). Does `3.45` become feasible?
   - Why must an auditor check **both** multi-item scale granularity ($k > 1$) and missing-response effective $N$ before flagging a `GRIM` discrepancy?

---

### Exercise 5 · Open-LLM Leaderboard Fixed-$N$ Lattice vs. `avg@R` Exemptions (`SHOW-21`)
1. Switch to verifier sub-tab **`4. AI Macro-Average`** (or inspect **[`?inspect=SHOW-21`](https://ziqi.github.io/truthlens-openaudit/?inspect=SHOW-21)**).
2. Enter the 4-model LiveCodeBench v4 ablation column from `arXiv:2502.14382` (`tab:diff_selection`, *Generated Tests* baseline):
   - Sub-scores: `42.3, 57.8, 55.2, 65.9`, Printed `Avg. = 53.1`.
3. Click **`Check Closed-Interval Mean`**.
4. **Lab Questions**:
   - What is the exact unweighted mean and its pre-rounding closed interval `[min, max]` across the four 1-decimal sub-scores? How does `53.1` vs. `55.30` affect ranking against the `53.8` row above it?
   - Next, browse workspace **`● Benign Exemptions (32)`** in the Observatory (`https://ziqi.github.io/truthlens-openaudit/`, second tab). Why is a score of `79.8%` on `AIME 2024` (`N = 30` problems, where single-run pass@1 steps by `3.33%`) **mathematically valid** when evaluated under `avg@64` ($30 \times 64 = 1,920$ rollouts)?

---

## Instructor Answer Key (Summary)

| Exercise | Exact Mathematical Result | Candidate Benign Mechanism |
| :--- | :--- | :--- |
| **Ex 1 (`SHOW-02`)** | $p \in [0.9072, 0.9139]$ ($\alpha=0.05$ crossed); $\eta_p^2(0.57) = 0.1724 \approx 0.176$ (whereas $F=5.7 \Rightarrow 0.6756$) | Adjacent significant contrast's `p < 0.01` threshold pasted onto a non-significant omnibus row |
| **Ex 2 (`SHOW-04`)** | $\eta_p^2 = 0.867 \Rightarrow F \in [136.30, 137.49]$, where $p < 10^{-18}$ (`0.000`) | Transcription or cell-paste mismatch in printed $F$ (`1.184`), while printed $p$ and $\eta_p^2$ agree on a genuinely strong statistical effect |
| **Ex 3 (`SHOW-13`)** | $58/97 = 59.79\%$, $59/97 = 60.82\%$; exact CP inversion uniquely yields **$58/96 = 60.42\%$ `[49.9%, 70.3%]`** | 1 participant without post-baseline assessment excluded from cell denominator without adding a footnote to header `N = 97` |
| **Ex 4 (`GRIM`)** | $48/14 = 3.43$, $49/14 = 3.50$ (infeasible at $N=14, k=1$); feasible at **$38/11 = 3.4545$** or **$k=4$ (`193/56 = 3.4464`)** | Unreported item-level missing responses ($N=11$) or multi-item composite subscale ($k \ge 4$) |
| **Ex 5 (`SHOW-21`)** | Unweighted mean = **$55.30$** (`[55.25, 55.35]`) vs. printed `53.1` (`-2.20 pp`); `avg@64` on $N=30$ yields $0.052\%$ step | Summary `Avg.` cell not refreshed after updating one model column during revision |

---

## Offline CLI Follow-Up (Optional Homework for Python / Data-Science Labs)

```bash
pip install -U truthlens-openaudit
openaudit stat-verify --type F --df1 19 --df2 52 --stat 0.57 --op "<" --p 0.01
openaudit grim 3.45 14 --min 1 --max 5
openaudit lint ./My_Thesis_Source_Data.xlsx --post-correction-check --mask-author
```
