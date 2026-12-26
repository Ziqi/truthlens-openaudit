# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Three-line Jupyter / Python pre-submission self-check before exporting manuscript tables & figures.

Paste the 3 lines inside `run_notebook_preflight` at the end of your analysis notebook:
  - Runs 100% offline in Python >= 3.10 standard library (`0` bytes uploaded, `0` extra dependencies);
  - Writes a neutral `PREFLIGHT_RECEIPT.md` with per-file SHA-256 digests (and optional MultiQC `*_mqc.json`);
  - Halts cleanly if an undeclared PRNG seed placeholder, broken `.xlsx` formula, or arithmetic discrepancy remains.
"""

from __future__ import annotations

from pathlib import Path


def run_notebook_preflight(target_dir: str | Path = ".") -> dict[str, object]:
    # --- 3-Line Notebook Pre-Submission Safety Belt ---
    from truthlens_openaudit import render_preflight_markdown, run_preflight

    receipt = run_preflight(target_dir, report_md_path=Path(target_dir) / "PREFLIGHT_RECEIPT.md")
    assert receipt["discrepancy_count"] == 0, render_preflight_markdown(receipt)
    return receipt


if __name__ == "__main__":
    run_notebook_preflight(".")
