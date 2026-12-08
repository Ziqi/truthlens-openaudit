# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""TruthLens OpenAudit: zero-dependency scientific source-data & statistical granularity verifier."""

from __future__ import annotations

__version__ = "0.2.0"

from truthlens_openaudit.duplicate_blocks import (
    STATUS_BENIGN_LOW_CARDINALITY,
    STATUS_BENIGN_MONOTONIC_GRID,
    STATUS_BENIGN_PVAL_PADJ,
    STATUS_BENIGN_SHARED_T0,
    STATUS_INFO_COHORT_REPLOT,
    STATUS_TIER2_TRIAGE,
    classify_duplicate_block,
    scan_duplicate_blocks,
)
from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_INPUT_ERROR,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    check_grim,
    check_grim_grimmer_sprite,
    check_grimmer,
    check_sprite_feasibility,
    parse_strict_int,
    parse_summary_table_text,
)
from truthlens_openaudit.lint import lint_source_path, render_lint_markdown
from truthlens_openaudit.ooxml import (
    SourceSecurityError,
    inspect_pdf_bytes,
    parse_xlsx_bytes,
    parse_xlsx_file,
    safe_parse_xml_bytes,
    validate_ooxml_zip_safety,
)
from truthlens_openaudit.post_correction import (
    VERDICT_BLOCKED,
    VERDICT_READY,
    run_post_correction_check,
)
from truthlens_openaudit.t0_snapshot import (
    build_rfc3161_tsq,
    create_t0_snapshot,
    create_t0_snapshot_from_bytes,
    diff_t0_snapshot,
    diff_t0_snapshots,
    verify_rfc3161_response,
)

__all__ = [
    "__version__",
    "GRIM_STATUS_CONSISTENT",
    "GRIM_STATUS_ROUNDING_DEPENDENT",
    "GRIM_STATUS_MISMATCH",
    "GRIM_STATUS_INCONCLUSIVE_DOMAIN",
    "GRIM_STATUS_INCONCLUSIVE_BUDGET",
    "GRIM_STATUS_INPUT_ERROR",
    "STATUS_BENIGN_PVAL_PADJ",
    "STATUS_BENIGN_MONOTONIC_GRID",
    "STATUS_BENIGN_SHARED_T0",
    "STATUS_BENIGN_LOW_CARDINALITY",
    "STATUS_INFO_COHORT_REPLOT",
    "STATUS_TIER2_TRIAGE",
    "VERDICT_READY",
    "VERDICT_BLOCKED",
    "SourceSecurityError",
    "parse_strict_int",
    "parse_summary_table_text",
    "check_grim",
    "check_grimmer",
    "check_sprite_feasibility",
    "check_grim_grimmer_sprite",
    "parse_xlsx_bytes",
    "parse_xlsx_file",
    "inspect_pdf_bytes",
    "validate_ooxml_zip_safety",
    "safe_parse_xml_bytes",
    "classify_duplicate_block",
    "scan_duplicate_blocks",
    "run_post_correction_check",
    "build_rfc3161_tsq",
    "verify_rfc3161_response",
    "create_t0_snapshot",
    "create_t0_snapshot_from_bytes",
    "diff_t0_snapshot",
    "diff_t0_snapshots",
    "lint_source_path",
    "render_lint_markdown",
]
