<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Benchmark Case 03 (`OA-BENCH-01`): Deterministic Arithmetic & Discrete-Granularity Audit Across 17 Open-Weights LLM Technical Reports (`2,060` Cells)

> **Scope & Epistemic Neutrality Statement:** This report documents reproducible arithmetic observations across publicly posted Markdown and HTML evaluation tables in official open-weights Large Language Model (LLM) repositories. Every case follows the three-part epistemic structure (**Observed Facts** $\to$ **Mathematical Tests** $\to$ **Benign Technical Explanations**). No inference about intent is made.

![Benchmark Case 03 (OA-BENCH-01) Visual Summary](../figures/fig_v030_ai_benchmark_en.png)

## 1. Corpus Provenance & Mathematical Operators

### 1.1 Observed Facts
- **Evaluated Corpus ([`ai_leaderboard_benchmark_2026.json`](./ai_leaderboard_benchmark_2026.json)):** `17` official open-weights model repositories (`DeepSeek-V3`, `DeepSeek-R1`, `DeepSeek-Coder-V2-Instruct`, `Qwen2.5-Coder-32B`, `Llama-3.1-70B-Instruct`, `Llama-3.3-70B-Instruct`, `OLMo-2-1124-13B-Instruct`, `Phi-4`, `Phi-3.5-mini-instruct`, `Mistral-Small-24B-Instruct-2501`, `Mistral-Nemo-Instruct-2407`, `InternLM2.5-20B-Chat`, `GLM-4-9B-Chat`, `Yi-1.5-34B-Chat`, `SmolLM2-1.7B-Instruct`, `Nemotron-4-340B-Instruct`, and `Falcon3-10B-Instruct`), comprising **`62` evaluation tables** and **`2,060` numeric metric cells**, each pinned by full 64-hex `SHA-256` digests in `ai_leaderboard_benchmark_2026.json`.
- **Offline Runtime:** Executed locally in `< 0.5 s` using `truthlens-openaudit v0.3.0` (`Python >= 3.10` standard library `decimal` 50-digit arithmetic).

### 1.2 Mathematical Tests & False-Positive Suppression Rules
1. **Discrete-Question Granularity (`Discrete-Question GRIM`):** On benchmarks with fixed integer test-set sizes ($N = 164$ for `HumanEval`, $N = 1,319$ for `GSM8K`, $N = 500$ for `MATH-500` and `SWE-bench Verified`), a single-run ($R = 1$) accuracy reported to $d$ percentage decimal places is feasible if and only if at least one integer $m \in [0, N]$ rounds to $P/100$ at $d+2$ decimal places under either `ROUND_HALF_UP` or IEEE-754 `ROUND_HALF_EVEN`. **Multi-Sample Exemption:** Any table or protocol explicitly noting multi-sample averaging (`avg@R`, `maj@R`, `cons@R`, or multi-seed runs) is automatically exempted.
2. **Closed-Interval Macro-Average Verification (`Average` / `Avg.` / `Mean`):** Given $K \ge 3$ component benchmark scores $x_1, \dots, x_K$, where cell $x_i$ is printed with $d_i$ decimal places (including $d_i = 0$, i.e., $\pm 0.5$, when printed as an integer without trailing decimals), averaging *unrounded* floats prior to display formatting can legitimately differ from averaging *displayed* rounded numbers. OpenAudit computes the exact closed feasible interval of the unweighted unrounded mean:
   $$\left[\frac{1}{K}\sum_{i=1}^{K}\left(x_i - \frac{1}{2}10^{-d_i}\right),\; \frac{1}{K}\sum_{i=1}^{K}\left(x_i + \frac{1}{2}10^{-d_i}\right)\right]$$
   and classifies cells as `EXACT_POST_ROUNDING_MATCH`, `PRE_ROUNDING_COMPATIBLE`, or `MACRO_AVERAGE_DISCREPANCY` (when the reported `Average` rounding interval $\left[A - \frac{1}{2}10^{-d_A},\, A + \frac{1}{2}10^{-d_A}\right]$ is disjoint from the feasible mean interval). Rows labeled `Overall` on unequal-size category breakdowns (such as `KMMLU` or `HAERAE` sub-tables) are exempted as question-weighted micro-averages.

---

## 2. Empirical Results Summary

| Verification Operator | Eligible Cells / Summaries | Exact / Single-Run Consistent | Pre-Rounding Compatible | Outside Closed Feasible Interval |
| :--- | :---: | :---: | :---: | :---: |
| **1. Discrete-Question `GRIM`** (`HumanEval` $N=164$, `GSM8K` $N=1,319$, `MATH-500` $N=500$) | `14` | **`13 / 14` (`92.86%`)** | — | **`1 / 14` (`7.14%`)** |
| **2. Closed-Interval Macro-Average** (`Average` / `Avg.` across $K \ge 3$ tasks) | `27` | **`20 / 27` (`74.07%`)** | **`1 / 27` (`3.70%`)** | **`6 / 27` (`22.22%`)** |

---

## 3. Case-Level Three-Part Technical Observations

### 3.1 Discrete-Question `GRIM` Inconsistency at $R = 1$ (`GLM-4-9B-Chat` Table 1)
- **Observed Facts:** In `GLM-4-9B-Chat` (`SHA-256: 015d2a493396b4d241cc6dc553486c35dd608841478b658003b99f41d3cdd4ac`, Table 1), `HumanEval` ($N = 164$ problems) is reported as **`71.8`** without an inline `avg@R` annotation on that cell.
- **Mathematical Tests:** Under 50-digit `Decimal` evaluation at $N = 164$, $117 / 164 = 71.3415\% \to 71.3$ and $118 / 164 = 71.9512\% \to 72.0$ under both `ROUND_HALF_UP` and `ROUND_HALF_EVEN`. No integer $m \in [0, 164 \cdot R]$ maps to `71.8` for $R \in \{1, 2, 3\}$; feasibility first occurs at $R = 4$ sample runs ($N_{\text{eff}} = 656$, $471 / 656 = 71.7988\% \to 71.8$).
- **Benign Technical Explanations:** Compatible hypotheses (not distinguishable from the table alone) include multi-sample stochastic decoding (`temperature > 0`, `avg@R` with $R \ge 4$), evaluation on a filtered or modified problem subset ($N \ne 164$), or transcription rounding from an internal summary sheet.

### 3.2 Reconciling Pre-Rounding vs. Post-Rounding Means (`Phi-3.5-mini-instruct` Table 1)
- **Observed Facts:** In `Phi-3.5-mini-instruct` (`SHA-256: cab9d7e23368cf9e8ba469e6c9facf2535f4d32eb9381a604d6d6757f9915b94`, Table 1, column `Mistral-7B-Instruct-v0.3`), the 8 multilingual benchmark scores (`47.4, 15.0, 31.8, 43.9, 54.0, 57.2, 58.8, 75.5`, sum `383.6`) have a displayed arithmetic mean of **`47.95`**, while the `**Average**` row reports **`47.9`**.
- **Mathematical Tests:** A post-rounding `ROUND_HALF_UP` check flags `47.95 -> 48.0 != 47.9`. Propagating $\pm 0.05$ across each of the 8 one-decimal component scores yields a closed feasible true-mean interval of **`[47.90, 48.00]`**, which overlaps the reported value's `[47.85, 47.95]` rounding interval (`PRE_ROUNDING_COMPATIBLE`; e.g., any unrounded mean in `[47.90, 47.95)` rounds to `47.9` under both `ROUND_HALF_UP` and `ROUND_HALF_EVEN`).
- **Benign Technical Explanations:** A compatible explanation is that the column mean was computed over full-precision floating-point evaluation scores prior to formatting Markdown cells to 1 decimal place.

### 3.3 Reported `Average` Rows Outside the Closed Feasible Interval (`Phi-3.5-mini-instruct` Table 13, `6/27` Summaries)
- **Observed Facts:** In `Phi-3.5-mini-instruct` (`SHA-256: cab9d7e23368cf9e8ba469e6c9facf2535f4d32eb9381a604d6d6757f9915b94`, Table 13, 6 Korean benchmark rows: `CLIcK`, `HAERAE 1.0`, `KMMLU 0-shot CoT`, `KMMLU 5-shot`, `KMMLU-HARD 0-shot CoT`, `KMMLU-HARD 5-shot`), column `GPT-4o` (`80.46, 85.7, 64.26, 64.28, 39.62, 40.94`; five 2-decimal cells $\pm 0.005$ and one 1-decimal cell $\pm 0.05 \implies$ mean half-width $\pm 0.075/6 = \pm 0.0125$) reports `**Average** = 62.54` (sum `375.26`, mean `62.5433`, feasible interval **`[62.5308, 62.5558]`**), whereas the other 6 model columns in Table 13 account for all `6/27` observed `MACRO_AVERAGE_DISCREPANCY` entries across the 17-repository corpus:
  1. `Llama-3.1-8B-Instruct` (`47.82, 53.9, 38.54, 20.21, 24.03, 15.81`; five 2-d.p. + one 1-d.p. $\implies \pm 0.0125$, sum `200.31`): reported `29.29`, displayed mean `33.3850`, feasible interval **`[33.3725, 33.3975]`** (`4.08`–`4.11` points below the feasible interval; `-4.10` from midpoint).
  2. `GPT-4-turbo` (`72.82, 77.76, 58.75, 59.29, 30.56, 31.12`; six 2-d.p. $\implies \pm 0.030/6 = \pm 0.0050$, sum `330.30`): reported `56.74`, displayed mean `55.0500`, feasible interval **`[55.0450, 55.0550]`** (`1.68`–`1.70` points above the feasible interval; `+1.69` from midpoint).
  3. `GPT-3.5-turbo` (`50.98, 52.67, 40.3, 42.28, 20.97, 21.19`; five 2-d.p. + one 1-d.p. $\implies \pm 0.0125$, sum `228.39`): reported `39.61`, displayed mean `38.0650`, feasible interval **`[38.0525, 38.0775]`** (`1.53`–`1.56` points above the feasible interval; `+1.55` from midpoint).
  4. `Phi-3.5-Mini-Instruct` (`42.99, 44.21, 35.87, 37.35, 24, 24.76`; five 2-d.p. + integer `24` conservatively treated as $d_i=0 \implies \pm 0.5$, half-width $\pm 0.525/6 = \pm 0.0875$, sum `209.18`): reported `35.62`, displayed mean `34.8633`, feasible interval **`[34.7758, 34.9508]`** (`0.67`–`0.84` points above the feasible interval; `+0.76` from midpoint).
  5. `Phi-3.0-Mini-128k-Instruct (June2024)` (`29.12, 36.41, 30.82, 29.98, 25.68, 25.73`; six 2-d.p. $\implies \pm 0.0050$, sum `177.74`): reported `29.99`, displayed mean `29.6233`, feasible interval **`[29.6183, 29.6283]`** (`0.36`–`0.37` points above the feasible interval; `+0.37` from midpoint).
  6. `GPT-4o-mini` (`68.5, 76.4, 52.63, 51.62, 24.56, 24.63`; four 2-d.p. + two 1-d.p. $\implies \pm 0.120/6 = \pm 0.0200$, sum `298.34`): reported `50.08`, displayed mean `49.7233`, feasible interval **`[49.7033, 49.7433]`** (`0.34`–`0.38` points above the feasible interval; `+0.36` from midpoint).
- **Mathematical Tests:** Even under conservative per-cell decimal bounds ($\pm 0.5$ on integer-formatted cells and $\pm 0.05$ on one-decimal cells), the reported `[A - 0.005, A + 0.005]` intervals for these 6 columns do not intersect their 6-row unweighted feasible mean intervals (point-to-interval offsets above compare the printed scalar $A$ against the interval endpoints and midpoint), whereas `GPT-4o` in the same table matches the unweighted 6-row mean.
- **Benign Technical Explanations:** Plausible hypotheses (indistinguishable from the Markdown table alone) include draft revision desynchronization when `0-shot CoT` vs. `5-shot` rows were added or updated without refreshing earlier summary cells, or a weighted/subset aggregation formula applied to certain columns (e.g., averaging task families rather than all 6 rows) while `GPT-4o` was computed as an unweighted 6-row mean.
