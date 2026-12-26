<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Security Policy & Vulnerability Response Process

## 1. Supported Versions

`truthlens-openaudit` follows Semantic Versioning (`MAJOR.MINOR.PATCH`).

| Version | Supported |
| :--- | :--- |
| `0.6.x` (latest) | Supported |
| `0.5.0` / `0.4.1` (archival tags) | Supported |
| `< 0.4.1` | Upgrade to `0.6.0` |

## 2. Private Vulnerability Reporting

Please **do not** report security vulnerabilities (such as ZIP-bomb bypasses, XML entity expansion / XXE, unbounded memory/CPU exhaustion in GRIMMER/SPRITE, or build reproducibility defects) in public issues.

Submit reports privately via **GitHub Private Vulnerability Reporting**:
- **URL:** <https://github.com/Ziqi/truthlens-openaudit/security/advisories/new>

## 3. Vulnerability Response Process

1. **Acknowledgement:** Within **48 hours** of private submission.
2. **Triage & Reproduction:** Within **5 calendar days** with CWE classification.
3. **Remediation & Regression Test:** Within **14 calendar days** for High/Critical issues (30 days for Low/Medium), including a dedicated adversarial test in `tests/test_adversarial.py`.
4. **Coordinated Disclosure & Signed Release:** Publication of a patched release signed with [`KEYS.pub`](./KEYS.pub) (`SHA256SUMS.sig`), SPDX 2.3 SBOM, and GitHub Security Advisory.

## 4. Security Controls Summary

- **Zero Runtime Dependencies:** Python >= 3.10 standard library only (`dependencies = []`).
- **Hardened OOXML Parsing:** Enforces `<= 32 MiB` file limit, `<= 64 MiB` uncompressed ZIP limit, `<= 2,000` entries, `<= 100:1` compression ratio (`CWE-409`), and explicit rejection of `<!DOCTYPE` / `<!ENTITY` (`CWE-611`).
- **Bounded Search Budgets:** Strict integer validation (`N <= 100,000`, `k <= 1,000`, numeric strings `<= 64` chars) and honest `INCONCLUSIVE_*` reporting when search budgets are exceeded.
- **Supply Chain & CI:** SHA-pinned GitHub Actions, `permissions: contents: read`, FSFE REUSE SPDX headers, Ruff, Bandit, CodeQL, OpenSSF Scorecard, ClusterFuzzLite / Atheris continuous fuzzing, `>= 92%` line / `>= 85%` branch coverage, SLSA Level 3 provenance, and SPDX 2.3 SBOM.
