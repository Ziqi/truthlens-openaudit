<!--
SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
SPDX-License-Identifier: MIT
-->
# Contributing to `truthlens-openaudit`

Thank you for contributing to `truthlens-openaudit`. All contributions must preserve **zero-dependency Python stdlib portability, mathematical exactness (no silent truncation), bounded OOXML parsing, and strict scientific neutrality**.

## 1. Quick Development Setup

`truthlens-openaudit` requires **Python >= 3.10** and **zero external runtime dependencies**:

```bash
# Run unit & adversarial tests under strict warnings
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -W error -m unittest discover -s tests -v

# Verify >=92% statement and >=85% branch coverage
python3 -m coverage run --branch --source=truthlens_openaudit -m unittest discover -s tests
python3 -m coverage report --show-missing

# Run 560+ deterministic verification vectors
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -W error scripts/verify_cross_tool_openaudit.py

# Run deterministic stdlib parser fuzzing harness
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -W error tests/fuzz_parsers.py --stdlib --iterations 2500

# Build and verify bit-for-bit reproducible distributions
python3 scripts/build_reproducible.py --all-dists --dist-dir dist --verify
```

## 2. Developer Certificate of Origin (DCO 1.1) & Licensing

All contributions are licensed under the **MIT License** (`LICENSE`) and tracked with **FSFE REUSE** (`SPDX-FileCopyrightText` and `SPDX-License-Identifier: MIT`). Every commit MUST include a `Signed-off-by:` trailer (`git commit -s`) certifying compliance with DCO v1.1.

**Clean-Room Fixture Rule:** Never submit copyrighted publisher source files, embargoed data, or personal PII. All test fixtures MUST be 100% synthetic.

## 3. Coding Standards, Coverage & Automated Gates

- **Zero Runtime Dependencies:** Modules under `truthlens_openaudit/` MUST import exclusively from Python >= 3.10 stdlib.
- **Static & Security Checks:** `ruff check`, `bandit -q -r`, CodeQL SAST, and ClusterFuzzLite / Atheris continuous fuzzing.
- **Coverage Policy:** Automated CI enforces **`>= 92%` statement coverage** and **`>= 85%` branch coverage** via `coverage.py`.
- **Regression Tests:** Every bug fix MUST add a deterministic regression test in `tests/test_adversarial.py`.
