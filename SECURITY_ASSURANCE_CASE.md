<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->

# Security Assurance Case, Architecture & Epistemic Boundaries (`truthlens-openaudit v0.4.1`)

> **Structured Software Assurance Case (per NIST IR 7608 & OpenSSF Best Practices Silver Criteria)** for `truthlens-openaudit` (`v0.4.1`).

---

## 1. High-Level Architecture (`documentation_architecture`)

`truthlens-openaudit` is a **deterministic, zero-dependency, read-only command-line toolkit, Python library, and stdio Model Context Protocol (`MCP`) server** implemented strictly in the Python >= 3.10 standard library for auditing scientific spreadsheet (`OOXML .xlsx`) consistency, integer-granularity summary statistics (`GRIM / GRIMMER / SPRITE`), biophysical curve-fit sensitivity, and publication-time (`T0`) read-only structural snapshots:

```text
  Untrusted Local Artifact (.xlsx / .csv / .json / T0 Snapshot)
                                │
                                ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ Trust Boundary 1: Bounded Streaming & Decompression Gate    │
  │  • Enforces `--max-mb` (default 32 MiB raw file ceiling)    │
  │  • Caps ZIP entry count (<= 2,000), cumulative uncompressed │
  │    bytes (<= 64 MiB), and per-entry compression ratio       │
  │    (<= 100:1); rejects XML `<!DOCTYPE` / `<!ENTITY` (XXE)   │
  │  • Strict read-only file descriptors; scrubs local OS paths │
  └─────────────────────────────┬───────────────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
  ┌───────────────┐     ┌───────────────┐     ┌─────────────────┐
  │ `ooxml_lint`  │     │ `grim.py`     │     │ `duplicate_blk` │
  │ • `<v>`/`<f>` │     │ • 50-digit    │     │ • 5-class       │
  │ • `numFmt`    │     │   Decimal     │     │   benign-reuse  │
  │ • `#DIV/0!`   │     │ • Full `[S]`  │     │   suppressor    │
  │ • `T0` diff   │     │ • Exact DFS   │     │ • Tier-2 triage │
  └───────┬───────┘     └───────┬───────┘     └────────┬────────┘
          └─────────────────────┼──────────────────────┘
                                ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ Trust Boundary 2: Epistemic Tiering & Neutral Output Gate   │
  │  • Separates Tier-1 deterministic mismatches from Tier-2    │
  │    manual-triage shared-cohort advisories                   │
  │  • Mandatory 3-part structure: OBSERVED_FACTS /             │
  │    MATHEMATICAL_TESTS / ALTERNATIVE_EXPLANATIONS            │
  │  • Offline by default; optional RFC 3161 TSA sends 32-byte  │
  │    SHA-256 digest only when `--tsa` is explicitly requested │
  └─────────────────────────────┬───────────────────────────────┘
                                ▼
               Deterministic JSON / Markdown (`stdout`)
```

---

## 2. Security Expectations & Operational Boundaries (`documentation_security`)

### What Users CAN Expect
- **Offline-by-Default Zero Exfiltration & Honest RFC 3161 Verification:** `openaudit lint`, `openaudit grim`, `openaudit snapshot-t0` (without `--tsa`), and `openaudit-mcp` execute 100% offline with zero telemetry, zero analytics, and zero third-party runtime packages (`dependencies = []`). When `--tsa` is explicitly requested by the operator, only a 32-byte non-reversible SHA-256 hash imprint is transmitted strictly over `https://` (`ssl.create_default_context()`, `TLS >= 1.2`; plaintext `http://` is rejected). Returned RFC 3161 `TimeStampResp` blobs undergo strict ASN.1 DER parsing verifying `PKIStatus in (0, 1)` and exact SHA-256 `MessageImprint` matching; `VERIFIED_RFC3161` is emitted *only* when local `openssl ts -verify` verifies the X.509 signature chain against a trusted CA bundle, otherwise an imprint-matched response is honestly reported as `RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED`.
- **Bounded Streaming Memory, ZIP-Bomb & UTF-16/UTF-32 XML Safety:** `.xlsx` OOXML parsing validates central-directory entry counts (`<= 2,000`), declared sizes, and header consistency upfront, and *never* calls `ZipFile.read()`. Instead, `_safe_zip_read()` streams each member via `ZipFile.open()` in 64 KiB chunks while enforcing live per-member and cumulative decompressed byte budgets (`<= 64 MiB`) and live inflation ratios (`<= 100:1`), aborting mid-stream even against spoofed ZIP Central Directory headers. XML payloads undergo BOM / XML 1.0 Appendix F encoding detection (`UTF-8`, `UTF-16LE`, `UTF-16BE`, `UTF-32`), embedded NUL-byte rejection, and decoded case-insensitive blocking of `<!DOCTYPE` and `<!ENTITY` prior to `xml.etree.ElementTree` parsing. Percentage-formatted (`0.00%`, built-in IDs `9, 10`) summary cells are automatically flagged and excluded from raw integer-scale GRIM checks.
- **Zero-Truncation Mathematical Soundness:** `GRIM` (`check_grim`), `GRIMMER` (`check_grimmer`), and `SPRITE` (`check_grim_grimmer_sprite`) use 50-digit `decimal.Decimal` arithmetic across complete feasible integer-sum closed intervals `[s_min, s_max]` and complete `(S, Q)` candidate sets; whenever a wide-domain input exceeds deterministic enumeration budgets (`max_enumerated_sums = 10,000` or DFS node cap), the engine emits `INCONCLUSIVE_DOMAIN_TOO_WIDE` or `INCONCLUSIVE_BUDGET_LIMITED` and **never** fabricates a false `GRANULARITY_MISMATCH`.
- **Cryptographic Release Reproducibility:** Official releases provide bit-for-bit reproducible zipapps (`openaudit.pyz` verified via `scripts/build_reproducible.py --verify`), SPDX 2.3 JSON SBOMs, GitHub OIDC Sigstore / SLSA Build Level 3 provenance attestations, and PyPI PEP 740 Trusted Publisher attestations.

### What Users CANNOT Expect (Explicit Non-Guarantees)
- **Not an Adjudication of Author Intent:** Every output quantifies mathematical or structural container properties accompanied by legitimate technical alternative explanations (e.g., revision-stage table desynchronization, baseline re-zeroing, rounding convention differences, shared control cohort replotting). Adjudicative authority rests exclusively with journal editors, authors, and institutional committees.
- **Not Copyrighted Content Archival:** `T0` structural snapshots store cryptographic SHA-256 digests and worksheet dimensional metadata only; they do not redistribute publisher-copyrighted workbooks.

---

## 3. Threat Model & Claims-Arguments-Evidence (`assurance_case`)

### Assumed Adversary & Failure Modes
1. **T1 — Malicious OOXML / CSV / JSON Resource Exhaustion:** Crafted `.xlsx` ZIP bombs, deeply nested XML, `<!ENTITY` billion-laughs payloads, or extreme `SPRITE` parameters (`N = 10^9`, `10,000`-digit decimals) designed to exhaust RAM or CPU.
2. **T2 — Statistical False-Positive / False-Negative Manipulation:** Boundary rounding differences (`ROUND_HALF_UP` vs IEEE-754 `ROUND_HALF_EVEN`), sample vs population `SD` (`N-1` vs `N`), Excel `numFmt` display rounding vs raw IEEE-754 `<v>` float cache, or benign scientific shared-control columns triggering false alarms.
3. **T3 — Path & Third-Party Control Identity Leakage:** Leaking operator home directory paths (`$HOME`) or uncontested control-cohort DOIs in exported reports or error tracebacks.
4. **T4 — Supply-Chain Compromise:** Tampered release wheels/zipapps or compromised GitHub Actions third-party workflows.

### Claims — Arguments — Evidence Matrix (NIST IR 7608)

| Claim ID | Security / Integrity Claim | Engineering Argument | Verifiable Evidence in Repository |
| :--- | :--- | :--- | :--- |
| **`C-1`** | Untrusted `.xlsx`, `.pzfx`, `.prism`, `.pdf`, `.abf`, `.fcs`, `.csv`, and `.json` inputs cannot trigger unbounded memory growth or XML entity expansion. | Upfront file-size gate (`<= 32 MiB` spreadsheets/PDFs, header-only reads for large `.abf`/`.fcs`), streaming ZIP/PDF decompression budget (`<= 64 MiB`, ratio `<= 100:1`, `<= 2,000` ZIP entries, `<= 4,096` PDF streams), upfront `<!DOCTYPE`/`<!ENTITY` rejection, and strict integer/decimal input bounds (`N <= 100,000`, `k <= 1,000`, `len <= 64`). | `truthlens_openaudit/{ooxml,prism_lint,plot_selfcheck,trace_header}.py`, `tests/test_adversarial.py`, `tests/fuzz_parsers.py` (`5,000` stdlib rounds) |
| **`C-2`** | `GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES / stat-verify` never emit false mismatches due to recursion limits, candidate list slicing, or rounding/denominator convention ambiguity. | Full closed-interval `[s_min, s_max]` rational pre-image evaluation (`7` rounding modes, strict `N*k < 10^d` informativeness), exact $N \in \{1..4\}$ Diophantine sum-of-squares filters, orthogonal `sample (N-1)` vs `population (N)` `POPULATION_SD_ONLY` matrix, zero-recursion frequency-simplex `CLOSURE/SPRITE`, log-space Lentz + Temme/Peizer-Pratt CDFs (`df <= 10^8`), and `INCONCLUSIVE_*` / `ENGINE_LIMIT` budget fallback. | `truthlens_openaudit/{grim,stat_verify}.py`, `scripts/verify_cross_tool_openaudit.py` (`1,265` vectors), `tests/test_v041_lukas_and_competitor_parity.py` |
| **`C-3`** | Benign scientific data-sharing patterns do not trigger Tier-1 automated anomaly alerts. | `duplicate_blocks.py` suppresses 5 empirically calibrated benign classes (`pvalue==padj`, monotonic physical axes, `t=0` baselines, discrete survival steps, and Main-to-Supp shared cohort replots) and isolates `D3` strictly to `TIER2_MANUAL_TRIAGE`. | `truthlens_openaudit/duplicate_blocks.py`, `VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md` |
| **`C-4`** | Distributed release artifacts are bit-for-bit reproducible and supply-chain attested with zero third-party runtime dependencies. | `pyproject.toml` declares `dependencies = []`; all GitHub Actions are pinned to full 40-char commit SHAs with `permissions: read-all`; `build_reproducible.py --verify` enforces deterministic `openaudit.pyz` digests. | `pyproject.toml`, `scripts/build_reproducible.py`, `scripts/generate_spdx_sbom.py`, `.github/workflows/{scorecard,codeql,attestations}.yml` |
