# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-dependency stdlib CLI for TruthLens OpenAudit (`openaudit` v0.6.0, 21 subcommands)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from truthlens_openaudit import __version__
from truthlens_openaudit.clinical_verify import verify_clinical_trial_summary
from truthlens_openaudit.curve_reuse import (
    DEFAULT_MAX_DEV_TOL,
    DEFAULT_MIN_DIFF_R,
    DEFAULT_MIN_QUAD_RESIDUAL,
    DEFAULT_MIN_VERTICES,
    DEFAULT_RMSE_TOL,
    scan_curve_reuse_files,
)
from truthlens_openaudit.duplicate_blocks import scan_duplicate_blocks
from truthlens_openaudit.grim import EngineLimitError, check_debit, check_grim_grimmer_sprite, check_tides_bounds
from truthlens_openaudit.lint import lint_source_path, render_lint_markdown
from truthlens_openaudit.mcp_server import main as mcp_main
from truthlens_openaudit.ooxml import SourceSecurityError, parse_xlsx_file
from truthlens_openaudit.plot_reconcile import reconcile_pdf_plot_with_xlsx_files
from truthlens_openaudit.plot_selfcheck import check_pdf_bar_dot_file
from truthlens_openaudit.prism_lint import audit_prism_file
from truthlens_openaudit.stat_verify import (
    scan_text_stat_triplets,
    verify_stat_triplet,
    verify_two_group_summary,
)
from truthlens_openaudit.t0_snapshot import create_t0_snapshot, diff_t0_snapshot
from truthlens_openaudit.table_reconcile import reconcile_table_files
from truthlens_openaudit.trace_header import inspect_trace_header_file
from truthlens_openaudit.rng_verify import (
    DEFAULT_FWER_THRESHOLD,
    DEFAULT_MAX_OFFSET,
    DEFAULT_SEEDS,
    verify_numeric_series_prng,
    verify_rng_file,
)
from truthlens_openaudit.sem_verify import (
    SEM_STATUS_INPUT_ERROR,
    verify_sem_construct,
    verify_sem_file,
    verify_sem_text,
)
from truthlens_openaudit.watch_ledger import init_watch_ledger, verify_watch_ledger
from truthlens_openaudit.observatory_v4 import (
    DEFAULT_WAVE_SIZE,
    build_observatory_v4_shards,
    query_observatory_v4_shard,
    verify_observatory_v4_wave,
)
from truthlens_openaudit.preflight import (
    DEFAULT_MAX_FILES,
    render_preflight_compact,
    render_preflight_markdown,
    run_preflight,
)

_ROUNDING_CHOICES = (
    "either",
    "half_up",
    "half_even",
    "half_down",
    "trunc",
    "anti_trunc",
    "floor",
    "ceiling",
    "up_or_down",
    "all",
    "any7",
)


def _resolve_sd_conv(sd_convention: str, ddof_alias: str | None) -> str:
    if ddof_alias is not None:
        return {"1": "sample", "0": "population", "auto": "either"}[ddof_alias]
    return sd_convention


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="openaudit",
        description="TruthLens OpenAudit: offline deterministic source-data & statistical granularity verifier (stdlib only).",
    )
    ap.add_argument("--version", action="version", version=f"truthlens-openaudit {__version__}")
    sub = ap.add_subparsers(dest="command")

    # 1. openaudit lint
    p_lint = sub.add_parser("lint", help="Offline pre-submission lint for .xlsx/.csv/.tsv/.json")
    p_lint.add_argument("target", type=Path, help="Local .xlsx/.csv/.tsv/.json file or directory")
    p_lint.add_argument("--format", "-f", choices=("markdown", "json", "both"), default="markdown")
    p_lint.add_argument("--lang", choices=("en", "zh"), default="en")
    p_lint.add_argument("--mask-author", action="store_true", help="Mask docProps/core.xml creator/lastModifiedBy")
    p_lint.add_argument("--no-duplicate-scan", action="store_true", help="Skip D3 duplicate block scan")
    p_lint.add_argument(
        "--post-correction-check",
        action="store_true",
        help="Run zero-tolerance erratum/post-correction final gate (formula errors, cache desync, hardcoded breaks, summary checks)",
    )
    p_lint.add_argument("--json-out", type=Path, default=None)
    p_lint.add_argument("--md-out", type=Path, default=None)

    # 2. openaudit grim
    p_grim = sub.add_parser(
        "grim",
        help="Exact rational/Decimal GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES check (zero recursion)",
    )
    p_grim.add_argument("mean", help="Reported mean preserving trailing zeros (e.g. '3.45')")
    p_grim.add_argument("n", help="Exact integer sample size N")
    g_disp = p_grim.add_mutually_exclusive_group()
    g_disp.add_argument("--sd", default="", help="Optional reported SD (mutually exclusive with --sem)")
    g_disp.add_argument("--sem", default="", help="Optional reported SEM (mutually exclusive with --sd)")
    p_grim.add_argument("--items", "-k", type=int, default=1, help="Items per scale (granularity 1/k)")
    p_grim.add_argument("--min", dest="scale_min", type=int, default=None, help="Lower integer bound L (must pair with --max)")
    p_grim.add_argument("--max", dest="scale_max", type=int, default=None, help="Upper integer bound U (must pair with --min)")
    p_grim.add_argument(
        "--sd-convention",
        choices=("sample", "population", "either"),
        default="sample",
        help="SD denominator convention: sample (N-1, default), population (N), or either",
    )
    p_grim.add_argument(
        "--ddof",
        choices=("1", "0", "auto"),
        default=None,
        help="Alias for --sd-convention (1=sample, 0=population, auto=either)",
    )
    p_grim.add_argument("--rounding", choices=_ROUNDING_CHOICES, default="either", help="Rounding convention (default: either)")
    p_grim.add_argument(
        "--bounds-type",
        "--restrictions",
        dest="bounds_type",
        choices=("theoretical", "observed_range", "range"),
        default="theoretical",
        help="Bounds semantics: theoretical (default) or observed_range/range (c_min>=1 & c_max>=1)",
    )
    p_grim.add_argument("--decimals-mean", type=int, default=None, help="Explicit decimal places for mean")
    p_grim.add_argument("--decimals-sd", "--decimals-dispersion", dest="decimals_sd", type=int, default=None, help="Explicit decimal places for SD/SEM")
    p_grim.add_argument("--median", dest="reported_median", default=None, help="Optional reported median for CLOSURE envelope check")
    p_grim.add_argument("--binary", action="store_true", help="Shortcut for binary {0, 1} DEBIT + GRIM check")

    # 3. openaudit debit
    p_debit = sub.add_parser("debit", help="Exact O(1) DEBIT binary {0, 1} mean & SD consistency check")
    p_debit.add_argument("mean", help="Reported binary proportion mean (e.g. '0.50')")
    p_debit.add_argument("sd", help="Reported binary SD or SEM (e.g. '0.53')")
    p_debit.add_argument("n", help="Exact integer sample size N")
    p_debit.add_argument("--kind", choices=("SD", "SEM"), default="SD", help="Dispersion kind (SD or SEM)")
    p_debit.add_argument("--sd-convention", choices=("sample", "population", "either"), default="sample")
    p_debit.add_argument("--ddof", choices=("1", "0", "auto"), default=None)
    p_debit.add_argument("--rounding", choices=_ROUNDING_CHOICES, default="either")
    p_debit.add_argument("--decimals-mean", type=int, default=None)
    p_debit.add_argument("--decimals-sd", type=int, default=None)

    # 4. openaudit tides
    p_tides = sub.add_parser("tides", help="Exact O(1) finite-N continuous TIDES [sd_min, sd_max] bounded envelope")
    p_tides.add_argument("mean", help="Reported continuous mean string")
    p_tides.add_argument("n", help="Exact integer sample size N")
    p_tides.add_argument("--min", dest="scale_min", required=True, help="Continuous lower scale bound L")
    p_tides.add_argument("--max", dest="scale_max", required=True, help="Continuous upper scale bound U")
    t_disp = p_tides.add_mutually_exclusive_group()
    t_disp.add_argument("--sd", default="", help="Optional reported SD")
    t_disp.add_argument("--sem", default="", help="Optional reported SEM")
    p_tides.add_argument("--sd-convention", choices=("sample", "population", "either"), default="sample")
    p_tides.add_argument("--ddof", choices=("1", "0", "auto"), default=None)
    p_tides.add_argument("--rounding", choices=_ROUNDING_CHOICES, default="either")
    p_tides.add_argument(
        "--bounds-type",
        "--restrictions",
        dest="bounds_type",
        choices=("theoretical", "observed_range", "range"),
        default="theoretical",
    )
    p_tides.add_argument("--decimals-mean", type=int, default=None)
    p_tides.add_argument("--decimals-sd", type=int, default=None)

    # 5. openaudit duplicates
    p_dup = sub.add_parser("duplicates", help="D3 five-class benign reuse suppressor & Tier-2 duplicate block triage")
    p_dup.add_argument("paths", nargs="+", type=Path, help="One or more .xlsx workbooks")
    p_dup.add_argument("--min-run", type=int, default=3, help="Minimum contiguous match length (>=3)")

    # 6. openaudit snapshot-t0
    p_snap = sub.add_parser("snapshot-t0", help="Generate zero-copyright T0 structural fingerprint snapshot")
    p_snap.add_argument("target", help="Local .xlsx/.pdf/dir or public https:// URL")
    p_snap.add_argument("--doi", default="", help="Optional source DOI metadata")
    p_snap.add_argument("--tsa", action="store_true", help="Request optional RFC 3161 TSA timestamp (graceful offline fallback)")
    p_snap.add_argument("--output", "-o", type=Path, default=None, help="Optional destination JSON path")

    # 7. openaudit diff-snapshot
    p_diff = sub.add_parser("diff-snapshot", help="Compare T0 snapshot JSON against current workbook/PDF")
    p_diff.add_argument("t0_json", type=Path, help="Baseline T0 snapshot JSON file")
    p_diff.add_argument("current_target", type=Path, help="Current local .xlsx/.pdf/dir")

    # 8. openaudit mcp
    sub.add_parser("mcp", help="Run zero-dependency read-only JSON-RPC 2.0 stdio MCP server")

    # 9. openaudit stat-verify
    p_stat = sub.add_parser("stat-verify", help="Verify (t/F/chi2/Q/r/z, df, p), two-group summary -> p, or scan text")
    p_stat.add_argument("--type", dest="stat_type", choices=("t", "T", "f", "F", "chi2", "q", "Q", "r", "R", "z", "Z"), default=None)
    p_stat.add_argument("--stat", default=None, help="Reported test statistic string (e.g. '2.20')")
    p_stat.add_argument("--df1", "--df", dest="df1", default=None, help="Primary degrees of freedom")
    p_stat.add_argument("--df2", default=None, help="Secondary degrees of freedom (for F)")
    p_stat.add_argument("--p", dest="p_str", default=None, help="Reported p-value string (e.g. '0.038')")
    p_stat.add_argument("--op", "--p-op", dest="p_op", default="=", choices=("=", "<", "<=", ">", ">="))
    p_stat.add_argument("--tails", type=int, default=2, choices=(1, 2))
    p_stat.add_argument("--scan-text", "--text", dest="scan_text", default=None, help="Inline text containing APA/biomedical test triplets")
    p_stat.add_argument("--scan-file", type=Path, default=None, help="UTF-8 text/Markdown file to scan")
    p_stat.add_argument("--two-group", action="store_true", help="Verify two-group (Mean+-SD, N) or 2x2 (k, N) summary against reported p")
    p_stat.add_argument("--mean1", default=None)
    p_stat.add_argument("--sd1", default=None)
    p_stat.add_argument("--n1", default=None)
    p_stat.add_argument("--mean2", default=None)
    p_stat.add_argument("--sd2", default=None)
    p_stat.add_argument("--n2", default=None)
    p_stat.add_argument("--k1", default=None)
    p_stat.add_argument("--k2", default=None)
    p_stat.add_argument("--test-variant", default="either", help="Two-group test variant (either/student/welch or pearson/yates/fisher)")

    # 10. openaudit prism-lint
    p_prism = sub.add_parser("prism-lint", help="Read-only in-memory GraphPad Prism (.pzfx/.prism) audit")
    p_prism.add_argument("target", type=Path, help="Local .pzfx or .prism file")
    p_prism.add_argument("--mask-author", action="store_true", help="Mask author string in metadata")

    # 11. openaudit plot-selfcheck
    p_plot = sub.add_parser("plot-selfcheck", help="Single-panel PDF vector Bar+Dot+ErrorBar geometric self-check")
    p_plot.add_argument("target", type=Path, help="Local vector PDF file")
    p_plot.add_argument("--rel-tol", type=float, default=0.035, help="Relative geometric tolerance (default 0.035)")

    # 12. openaudit trace-header
    p_trace = sub.add_parser("trace-header", help="Read-only binary header check for Axon .abf and Flow .fcs")
    p_trace.add_argument("target", type=Path, help="Local .abf or .fcs recording file")

    # 13. openaudit plot-reconcile
    p_prec = sub.add_parser(
        "plot-reconcile",
        help="Bidirectional PDF vector axis affine calibration <-> .xlsx sorted-L1 reconciler",
    )
    p_prec.add_argument("pdf", type=Path, help="Local single-panel vector PDF file")
    p_prec.add_argument("xlsx", type=Path, help="Local .xlsx source-data workbook")
    p_prec.add_argument("--sheet", default=None, help="Optional target worksheet name")
    p_prec.add_argument("--columns", nargs="*", default=None, help="Optional column letters or headers")
    p_prec.add_argument("--y-ticks", nargs="*", type=float, default=None, help="Optional explicit numeric y-axis ticks")
    p_prec.add_argument("--panel-index", type=int, default=None, help="Optional 0-based panel index on multi-panel PDFs")
    p_prec.add_argument("--rel-tol", type=float, default=0.025, help="Relative physical tolerance (default 0.025)")

    # 14. openaudit watch-ledger
    p_watch = sub.add_parser("watch-ledger", help="Zero-copyright T0 Merkle watch ledger (init / verify)")
    w_sub = p_watch.add_subparsers(dest="watch_action")
    w_init = w_sub.add_parser("init", help="Initialize a zero-copyright T0 Merkle watch ledger")
    w_init.add_argument("targets", nargs="+", type=Path, help="Local .xlsx/.csv/.tsv/.pdf files or directories")
    w_init.add_argument("--doi", default="", help="Optional source DOI metadata")
    w_init.add_argument("--tsr", type=Path, default=None, help="Optional offline RFC 3161 .tsr file")
    w_init.add_argument("--tsq", type=Path, default=None, help="Optional offline RFC 3161 .tsq file")
    w_init.add_argument("--output", "-o", type=Path, default=None, help="Optional destination JSON path")

    w_ver = w_sub.add_parser("verify", help="Verify local files against a T0 Merkle watch ledger (<1 ms fast path)")
    w_ver.add_argument("ledger_json", type=Path, help="Baseline T0 watch-ledger JSON file")
    w_ver.add_argument("targets", nargs="+", type=Path, help="Current local .xlsx/.csv/.tsv/.pdf files or directories")
    w_ver.add_argument("--tsr", type=Path, default=None, help="Optional offline RFC 3161 .tsr file")

    # 15. openaudit table-reconcile
    p_trec = sub.add_parser(
        "table-reconcile",
        help="Main table <-> Appendix/Clinical table cross-precision closed-interval reconciler",
    )
    p_trec.add_argument("main_table", type=Path, help="Main table (.md/.csv/.tsv/.xlsx)")
    p_trec.add_argument("appendix_table", type=Path, help="Appendix or detailed summary table (.md/.csv/.tsv/.xlsx)")
    p_trec.add_argument("--main-sheet", default=None, help="Worksheet name if main_table is .xlsx")
    p_trec.add_argument("--appendix-sheet", default=None, help="Worksheet name if appendix_table is .xlsx")
    p_trec.add_argument("--main-table-index", type=int, default=0, help="0-based Markdown table index in main_table")
    p_trec.add_argument("--appendix-table-index", type=int, default=0, help="0-based Markdown table index in appendix_table")
    p_trec.add_argument("--row-key-col", type=int, default=0, help="0-based row-key column index (default 0)")
    p_trec.add_argument("--no-auto-transpose", action="store_true", help="Disable automatic transposed-axis alignment")

    # 16. openaudit clinical-verify
    p_clin = sub.add_parser(
        "clinical-verify",
        help="Verify ClinicalTrials.gov v2 results JSON or clinical trial summary CSV/TSV/Markdown tables (file or directory)",
    )
    p_clin.add_argument("target", nargs="?", type=Path, default=None, help="Local .json/.csv/.tsv/.md file or directory")
    p_clin.add_argument("--text", default=None, help="Optional inline clinical summary table or JSON string")
    p_clin.add_argument("--format", dest="clin_fmt", choices=("auto", "json", "csv", "tsv", "markdown"), default="auto")

    # 17. openaudit rng-verify
    p_rng = sub.add_parser(
        "rng-verify",
        help="Verify .xlsx/.csv/.tsv/.json/.pdf series against bit-exact PRNG placeholder streams under Fourier-Motzkin & Bonferroni FWER",
    )
    p_rng.add_argument("target", nargs="?", type=Path, default=None, help="Local .xlsx/.csv/.tsv/.json/.pdf file")
    p_rng.add_argument("--values", default=None, help="Comma/whitespace-separated numeric series to verify inline")
    p_rng.add_argument("--context", default="", help="Optional caption/methods text for simulation disclosure check")
    p_rng.add_argument("--seeds", default=None, help="Optional comma-separated integer seeds (defaults to 41 canonical seeds)")
    p_rng.add_argument("--max-offset", type=int, default=DEFAULT_MAX_OFFSET, help="Maximum PRNG draw/word offset (default 64)")
    p_rng.add_argument("--fwer", type=float, default=DEFAULT_FWER_THRESHOLD, help="Family-wise Bonferroni gate (default 1e-12)")
    p_rng.add_argument("--decoy", action="store_true", help="Run empirical null-calibration falsifier with disjoint decoy seeds")

    # 18. openaudit sem-verify
    p_sem = sub.add_parser(
        "sem-verify",
        help="Verify SEM measurement-model Composite Reliability (CR) and AVE closed intervals from loadings or tables",
    )
    p_sem.add_argument("target", nargs="?", type=Path, default=None, help="Optional .md/.csv/.tsv/.json/.xlsx SEM table file")
    p_sem.add_argument("--loadings", default=None, help="Comma/whitespace-separated standardized factor loadings")
    p_sem.add_argument("--cr", dest="reported_cr", default=None, help="Reported Composite Reliability decimal string")
    p_sem.add_argument("--ave", dest="reported_ave", default=None, help="Reported Average Variance Extracted decimal string")
    p_sem.add_argument("--items", "-k", dest="sem_k", type=int, default=None, help="Indicator count k for summary-only (k, CR, AVE) check")
    p_sem.add_argument("--label", default="Construct", help="Optional construct name")
    p_sem.add_argument("--text", default=None, help="Optional inline Markdown/CSV/TSV/JSON SEM table string")
    p_sem.add_argument("--format", dest="sem_fmt", choices=("auto", "markdown", "csv", "tsv", "json"), default="auto")
    p_sem.add_argument("--sheet", default=None, help="Optional worksheet name when target is .xlsx")

    # 19. openaudit curve-reuse
    p_crv = sub.add_parser(
        "curve-reuse",
        help="Scan vector .pdf/.pzfx/.prism/.xlsx/.csv/.json files for affine-normalized trajectory reuse",
    )
    p_crv.add_argument("targets", nargs="+", type=Path, help="One or more files or directories to compare")
    p_crv.add_argument("--min-vertices", type=int, default=DEFAULT_MIN_VERTICES, help="Minimum distinct vertices per curve (default 8)")
    p_crv.add_argument("--rmse-tol", type=float, default=DEFAULT_RMSE_TOL, help="Maximum normalized [0, 1] RMSE threshold (default 0.012)")
    p_crv.add_argument("--max-dev-tol", type=float, default=DEFAULT_MAX_DEV_TOL, help="Maximum normalized L_inf deviation (default 0.030)")
    p_crv.add_argument("--min-diff-r", type=float, default=DEFAULT_MIN_DIFF_R, help="Minimum first-difference wiggle correlation (default 0.975)")
    p_crv.add_argument("--min-quad-residual", type=float, default=DEFAULT_MIN_QUAD_RESIDUAL, help="Minimum non-quadratic complexity RMSE (default 0.028)")
    p_crv.add_argument("--no-reflections", action="store_true", help="Disable horizontal/vertical reflection matching")

    # 20. openaudit observatory-shard
    p_obs = sub.add_parser(
        "observatory-shard",
        help="Observatory v4.0 4,096-bucket static `.json.gz` shard engine & RFC 6962 Merkle wave verifier",
    )
    obs_sub = p_obs.add_subparsers(dest="obs_action")
    obs_build = obs_sub.add_parser("build", help="Build 4,096-bucket static shards + <150KB Bloom manifest from JSON/JSONL")
    obs_build.add_argument("input_records", type=Path, help="Input JSON array or JSONL file of zero-copyright records")
    obs_build.add_argument("out_dir", type=Path, help="Output directory for manifest.json, shards/, and waves/")
    obs_build.add_argument("--wave-size", type=int, default=DEFAULT_WAVE_SIZE, help="Records per RFC 6962 wave (default 10000)")
    obs_build.add_argument(
        "--bloom-mode",
        choices=("auto", "inline", "partitioned_16"),
        default="auto",
        help="Bloom filter layout mode (default auto: inline <=100k, partitioned_16 >100k)",
    )
    obs_build.add_argument(
        "--shard-format",
        choices=("json.gz", "json", "both"),
        default="json.gz",
        help="Shard output format: raw 'json' for orphan gh-pages CDN, 'json.gz' for offline CLI/.oapack, or 'both'",
    )

    obs_query = obs_sub.add_parser("query", help="Query a single DOI/NCT/PMC/arXiv ID in <50 ms against static shards")
    obs_query.add_argument("repo_dir", type=Path, help="Observatory v4.0 output directory containing manifest.json")
    obs_query.add_argument("record_id", help="Target DOI, NCT ID, PMCID, arXiv ID, or record identifier")
    obs_query.add_argument("--no-verify-merkle", action="store_true", help="Skip RFC 6962 Merkle inclusion verification")
    obs_query.add_argument("--prefer-raw-json", action="store_true", help="Prefer uncompressed .json shards when present")

    obs_vwave = obs_sub.add_parser("verify-wave", help="Verify an RFC 6962 Merkle wave descriptor and RFC 3161 DER TSQ")
    obs_vwave.add_argument("repo_dir", type=Path, help="Observatory v4.0 output directory containing manifest.json")
    obs_vwave.add_argument("wave_id", help="Wave identifier (e.g. WAVE-V4-0001)")

    # 21. openaudit preflight
    p_pref = sub.add_parser(
        "preflight",
        help="One-command offline lab pre-submission check (PRNG placeholders, .xlsx formulas/errors, stat triplets, GRIM, SEM)",
    )
    p_pref.add_argument(
        "targets",
        nargs="+",
        type=Path,
        help="One or more local files or experiment/manuscript directories to audit",
    )
    p_pref.add_argument(
        "--context",
        default="",
        help="Optional experiment context note (e.g. disclosed Monte Carlo simulation seed)",
    )
    p_pref.add_argument(
        "--max-files",
        type=int,
        default=DEFAULT_MAX_FILES,
        help="Maximum regular files to scan per invocation (default 500)",
    )
    p_pref.add_argument(
        "--report-md",
        "--md-out",
        dest="report_md",
        type=Path,
        default=None,
        help="Write neutral Markdown Pre-Submission Self-Check Receipt to explicit destination FILE",
    )
    p_pref.add_argument(
        "--json-out",
        dest="json_out",
        type=Path,
        default=None,
        help="Write structured JSON Pre-Submission Self-Check Receipt to explicit destination FILE",
    )
    p_pref.add_argument(
        "--multiqc-json",
        dest="multiqc_json",
        type=Path,
        default=None,
        help="Optional output path for MultiQC Custom Content table (*_mqc.json, zero GPL dependencies)",
    )
    p_pref.add_argument(
        "--compact",
        action="store_true",
        help="Emit concise single-line terminal summary (auto-enabled when PRE_COMMIT=1)",
    )

    # Add optional --json ergonomics flag across all structured subcommands (default output is JSON; on lint/preflight it selects JSON stdout)
    for sub_p in (
        p_lint,
        p_grim,
        p_debit,
        p_tides,
        p_dup,
        p_snap,
        p_diff,
        p_stat,
        p_prism,
        p_plot,
        p_trace,
        p_prec,
        w_init,
        w_ver,
        p_trec,
        p_clin,
        p_rng,
        p_sem,
        p_crv,
        obs_build,
        obs_query,
        obs_vwave,
        p_pref,
    ):
        sub_p.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output (default on verifier commands)")

    return ap


def _run_command(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if not args.command:
        ap.print_help()
        return 0

    if args.command == "mcp":
        return mcp_main()

    if args.command == "lint":
        report = lint_source_path(
            args.target,
            mask_personal_author=args.mask_author,
            include_duplicate_blocks=not args.no_duplicate_scan,
            post_correction_check=args.post_correction_check,
        )
        md_text = render_lint_markdown(report, lang=args.lang)
        json_text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json_text + "\n", encoding="utf-8")
        if args.md_out is not None:
            args.md_out.parent.mkdir(parents=True, exist_ok=True)
            args.md_out.write_text(md_text, encoding="utf-8")
        if args.format == "json" or (getattr(args, "as_json", False) and args.format != "both"):
            print(json_text)
        elif args.format == "both":
            print(md_text)
            print(json_text)
        else:
            print(md_text, end="")
        return 0

    if args.command == "grim":
        disp = args.sd.strip() or args.sem.strip() or None
        dkind = "SEM" if (args.sem.strip() and not args.sd.strip()) else "SD"
        res = check_grim_grimmer_sprite(
            mean=args.mean,
            n=args.n,
            dispersion=disp,
            dispersion_kind=dkind,
            decimals_mean=args.decimals_mean,
            decimals_dispersion=args.decimals_sd,
            items_per_scale=args.items,
            scale_min=args.scale_min,
            scale_max=args.scale_max,
            sd_convention=_resolve_sd_conv(args.sd_convention, args.ddof),
            rounding=args.rounding,
            bounds_type=args.bounds_type,
            reported_median=args.reported_median,
            binary=args.binary,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "debit":
        res = check_debit(
            args.mean,
            args.sd,
            args.n,
            dispersion_kind=args.kind,
            decimals_mean=args.decimals_mean,
            decimals_sd=args.decimals_sd,
            sd_convention=_resolve_sd_conv(args.sd_convention, args.ddof),
            rounding=args.rounding,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "tides":
        disp_t = args.sd.strip() or args.sem.strip() or None
        dkind_t = "SEM" if (args.sem.strip() and not args.sd.strip()) else "SD"
        res = check_tides_bounds(
            args.mean,
            args.n,
            args.scale_min,
            args.scale_max,
            dispersion=disp_t,
            dispersion_kind=dkind_t,
            decimals_mean=args.decimals_mean,
            decimals_dispersion=args.decimals_sd,
            sd_convention=_resolve_sd_conv(args.sd_convention, args.ddof),
            rounding=args.rounding,
            bounds_type=args.bounds_type,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "duplicates":
        wbs = [parse_xlsx_file(p) for p in args.paths]
        res = scan_duplicate_blocks(wbs, min_run_length=args.min_run)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "snapshot-t0":
        snap = create_t0_snapshot(args.target, source_doi=args.doi, enable_tsa=args.tsa)
        out_txt = json.dumps(snap, ensure_ascii=False, indent=2)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(out_txt + "\n", encoding="utf-8")
        print(out_txt)
        return 0

    if args.command == "diff-snapshot":
        diff = diff_t0_snapshot(args.t0_json, args.current_target)
        print(json.dumps(diff, ensure_ascii=False, indent=2))
        return 0

    if args.command == "stat-verify":
        if args.scan_file is not None:
            res = scan_text_stat_triplets(args.scan_file.read_text(encoding="utf-8", errors="replace"))
        elif args.scan_text is not None:
            res = scan_text_stat_triplets(args.scan_text)
        elif args.two_group or (args.n1 is not None and args.n2 is not None and args.p_str is not None):
            if args.p_str is None or args.n1 is None or args.n2 is None:
                p_err = {"status": "INPUT_ERROR", "error": "--two-group requires --n1, --n2, --p, and (--mean1/--sd1/--mean2/--sd2 or --k1/--k2)"}
                print(json.dumps(p_err, ensure_ascii=False, indent=2))
                return 2
            res = verify_two_group_summary(
                p_str=args.p_str,
                n1=args.n1,
                n2=args.n2,
                mean1=args.mean1,
                sd1=args.sd1,
                mean2=args.mean2,
                sd2=args.sd2,
                k1=args.k1,
                k2=args.k2,
                test_variant=args.test_variant,
                p_operator=args.p_op,
                tails=args.tails,
            )
            if res.get("status") == "INPUT_ERROR":
                print(json.dumps(res, ensure_ascii=False, indent=2))
                return 2
        elif args.stat_type and args.stat is not None and args.p_str is not None:
            res = verify_stat_triplet(
                args.stat_type,
                args.stat,
                args.p_str,
                df1=args.df1,
                df2=args.df2,
                p_operator=args.p_op,
                tails=args.tails,
            )
        else:
            p_err = {"status": "INPUT_ERROR", "error": "Provide (--type, --stat, --p), --two-group, or --scan-text / --scan-file"}
            print(json.dumps(p_err, ensure_ascii=False, indent=2))
            return 2
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "prism-lint":
        res = audit_prism_file(args.target, mask_author=args.mask_author)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "plot-selfcheck":
        res = check_pdf_bar_dot_file(args.target, rel_tol=args.rel_tol)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "trace-header":
        res = inspect_trace_header_file(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "plot-reconcile":
        res = reconcile_pdf_plot_with_xlsx_files(
            args.pdf,
            args.xlsx,
            sheet_name=args.sheet,
            columns=args.columns,
            y_ticks=args.y_ticks,
            panel_index=args.panel_index,
            rel_tol=args.rel_tol,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "watch-ledger":
        if args.watch_action == "init":
            led = init_watch_ledger(args.targets, source_doi=args.doi, tsr_path=args.tsr, tsq_path=args.tsq)
            out_s = json.dumps(led, ensure_ascii=False, indent=2)
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(out_s + "\n", encoding="utf-8")
            print(out_s)
            return 0
        if args.watch_action == "verify":
            ver = verify_watch_ledger(args.ledger_json, args.targets, tsr_path=args.tsr)
            print(json.dumps(ver, ensure_ascii=False, indent=2))
            return 0
        p_err = {"status": "INPUT_ERROR", "error": "Specify 'openaudit watch-ledger init' or 'openaudit watch-ledger verify'"}
        print(json.dumps(p_err, ensure_ascii=False, indent=2))
        return 2

    if args.command == "table-reconcile":
        res = reconcile_table_files(
            args.main_table,
            args.appendix_table,
            main_sheet=args.main_sheet,
            appendix_sheet=args.appendix_sheet,
            main_table_index=args.main_table_index,
            appendix_table_index=args.appendix_table_index,
            row_key_col=args.row_key_col,
            auto_transpose=not args.no_auto_transpose,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "clinical-verify":
        if args.target is None and args.text is None:
            p_err = {"status": "INPUT_ERROR", "error": "Provide a target clinical file/directory path or --text"}
            print(json.dumps(p_err, ensure_ascii=False, indent=2))
            return 2
        res = verify_clinical_trial_summary(args.target, text=args.text, fmt=args.clin_fmt)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "rng-verify":
        seed_list = (
            tuple(int(s.strip()) for s in args.seeds.split(",") if s.strip())
            if args.seeds
            else DEFAULT_SEEDS
        )
        if args.values is not None:
            toks = [t for t in args.values.replace(",", " ").split() if t.strip()]
            res = verify_numeric_series_prng(
                toks,
                context_text=args.context,
                seeds=seed_list,
                decoy=args.decoy,
                max_offset=args.max_offset,
                fwer_threshold=args.fwer,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.target is not None:
            res = verify_rng_file(
                args.target,
                context_text=args.context,
                seeds=seed_list,
                decoy=args.decoy,
                max_offset=args.max_offset,
                fwer_threshold=args.fwer,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        p_err = {"status": "INPUT_ERROR", "error": "Provide a target file (.xlsx/.csv/.tsv/.json/.pdf) or --values"}
        print(json.dumps(p_err, ensure_ascii=False, indent=2))
        return 2

    if args.command == "sem-verify":
        if args.loadings is not None or args.sem_k is not None:
            lds = [t for t in args.loadings.replace(",", " ").split() if t.strip()] if args.loadings else None
            res = verify_sem_construct(
                lds,
                reported_cr=args.reported_cr,
                reported_ave=args.reported_ave,
                k=args.sem_k,
                label=args.label,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 2 if res.get("status") == SEM_STATUS_INPUT_ERROR else 0
        if args.text is not None:
            res = verify_sem_text(args.text, fmt=args.sem_fmt)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 2 if res.get("status") == SEM_STATUS_INPUT_ERROR else 0
        if args.target is not None:
            res = verify_sem_file(args.target, fmt=args.sem_fmt, sheet_name=args.sheet)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 2 if res.get("status") == SEM_STATUS_INPUT_ERROR else 0
        p_err = {"status": "INPUT_ERROR", "error": "Provide a target SEM file, --text, --loadings, or (--items, --cr, --ave)"}
        print(json.dumps(p_err, ensure_ascii=False, indent=2))
        return 2

    if args.command == "curve-reuse":
        res = scan_curve_reuse_files(
            args.targets,
            min_vertices=args.min_vertices,
            rmse_tol=args.rmse_tol,
            max_dev_tol=args.max_dev_tol,
            min_diff_r=args.min_diff_r,
            min_quad_residual=args.min_quad_residual,
            allow_reflections=not args.no_reflections,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "observatory-shard":
        if args.obs_action == "build":
            raw_txt = args.input_records.read_text(encoding="utf-8").strip()
            if raw_txt.startswith("["):
                rec_iter = json.loads(raw_txt)
            elif raw_txt.startswith("{") and "\n" not in raw_txt:
                doc_in = json.loads(raw_txt)
                rec_iter = doc_in.get("records") or doc_in.get("entries") or [doc_in]
            else:
                rec_iter = [json.loads(line) for line in raw_txt.splitlines() if line.strip()]
            res = build_observatory_v4_shards(
                rec_iter,
                args.out_dir,
                wave_size=args.wave_size,
                bloom_mode=args.bloom_mode,
                shard_format=args.shard_format,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.obs_action == "query":
            res = query_observatory_v4_shard(
                args.repo_dir,
                args.record_id,
                verify_merkle=not args.no_verify_merkle,
                prefer_raw_json=args.prefer_raw_json,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.obs_action == "verify-wave":
            res = verify_observatory_v4_wave(args.repo_dir, args.wave_id)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        p_err = {
            "status": "INPUT_ERROR",
            "error": "Specify 'openaudit observatory-shard build', 'query', or 'verify-wave'",
        }
        print(json.dumps(p_err, ensure_ascii=False, indent=2))
        return 2

    if args.command == "preflight":
        receipt = run_preflight(
            args.targets,
            context_text=args.context,
            max_files=args.max_files,
            report_md_path=args.report_md,
            json_out_path=args.json_out,
            multiqc_json_path=args.multiqc_json,
        )
        use_compact = bool(args.compact or os.environ.get("PRE_COMMIT") == "1")
        if getattr(args, "as_json", False):
            print(json.dumps(receipt, ensure_ascii=False, indent=2))
        elif use_compact:
            print(render_preflight_compact(receipt), end="")
        else:
            print(render_preflight_markdown(receipt), end="")
        return int(receipt["exit_code"])

    ap.print_help()
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    ap = _build_parser()
    args = ap.parse_args(argv)
    try:
        return _run_command(ap, args)
    except (EngineLimitError, RecursionError, MemoryError) as exc:
        err_payload = {
            "status": "ENGINE_LIMIT",
            "error_code": "ENGINE_LIMIT",
            "command": args.command,
            "error": str(exc),
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        return 3
    except (ValueError, SourceSecurityError, OSError) as exc:
        err_payload = {
            "status": "INPUT_ERROR",
            "error_code": "INPUT_ERROR",
            "command": args.command,
            "error": str(exc),
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        return 2
    except Exception as exc:  # pragma: no cover - defensive structured JSON barrier
        err_payload = {
            "status": "ENGINE_LIMIT",
            "error_code": "ENGINE_LIMIT",
            "command": args.command,
            "error": f"{type(exc).__name__}: {exc}",
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        return 3


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
