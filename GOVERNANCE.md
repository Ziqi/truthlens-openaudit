<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Project Governance & Continuity Policy

## 1. Governance Model

`truthlens-openaudit` follows an open, meritocratic **Lead Maintainer** governance model designed for high-integrity scientific reproducibility software:

- **Decision Making:** Mathematical operator changes, benign-suppression rules, OOXML security bounds, and release cuts are reviewed publicly via Pull Requests and Issues at <https://github.com/Ziqi/truthlens-openaudit>.
- **Precedence Invariants:** Where trade-offs arise between feature breadth and mathematical exactness, zero-dependency portability, or false-positive prevention, **exactness, bounded security, scientific neutrality, and stdlib-only isolation** take precedence.

## 2. Roles & Responsibilities

| Role | Current Holder(s) | Responsibilities |
| :--- | :--- | :--- |
| **Lead Maintainer** | Ziqi Xiao (`@Ziqi`) | Technical roadmap, deterministic release engineering, offline Ed25519 signing, and private security advisory triage. |
| **Contributors** | Open Community | Bug reports, synthetic test vectors, benign reuse taxonomy improvements, and peer code reviews under MIT + DCO 1.1. |

## 3. Access Continuity & Bus-Factor Resilience

1. **Unrestricted MIT Licensing:** 100% open source under the OSI-approved MIT License with zero proprietary build dependencies.
2. **Bit-for-Bit Reproducible Builds:** Any contributor can deterministically rebuild `openaudit.pyz`, `.whl`, and `.tar.gz` with identical SHA-256 digests via `scripts/build_reproducible.py --all-dists --verify`.
3. **GitHub Successor & Encrypted Lockbox Escrow:** Repository administration credentials and offline signing recovery material are maintained in an encrypted offline lockbox with custodian transfer instructions so issue triage and signed releases can resume within 7 days.
