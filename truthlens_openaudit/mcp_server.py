# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-dependency stdlib JSON-RPC 2.0 stdio MCP server for truthlens-openaudit (v0.6.0, 21 tools)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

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
from truthlens_openaudit.lint import _safe_eval_granularity_row, lint_source_path
from truthlens_openaudit.ooxml import parse_xlsx_file
from truthlens_openaudit.plot_reconcile import reconcile_pdf_plot_with_xlsx_files
from truthlens_openaudit.plot_selfcheck import check_pdf_bar_dot_file, verify_bar_dot_errorbar_groups
from truthlens_openaudit.prism_lint import audit_prism_file
from truthlens_openaudit.stat_verify import (
    scan_text_stat_triplets,
    verify_stat_triplet,
    verify_two_group_summary,
)
from truthlens_openaudit.t0_snapshot import create_t0_snapshot, diff_t0_snapshot
from truthlens_openaudit.table_reconcile import reconcile_table_files, reconcile_table_texts
from truthlens_openaudit.trace_header import inspect_trace_header_file
from truthlens_openaudit.rng_verify import (
    DEFAULT_FWER_THRESHOLD,
    DEFAULT_MAX_OFFSET,
    DEFAULT_SEEDS,
    verify_numeric_series_prng,
    verify_rng_file,
)
from truthlens_openaudit.sem_verify import (
    verify_sem_construct,
    verify_sem_file,
    verify_sem_text,
)
from truthlens_openaudit.watch_ledger import init_watch_ledger, verify_watch_ledger
from truthlens_openaudit.observatory_v4 import (
    DEFAULT_WAVE_SIZE,
    build_observatory_v4_shards,
    classify_record_with_benign_guards,
    evaluate_neuro_symbolic_tuple_v1,
    query_observatory_v4_shard,
    verify_observatory_v4_wave,
)
from truthlens_openaudit.preflight import DEFAULT_MAX_FILES, run_preflight

MCP_PROTOCOL_VERSION = "2024-11-05"

_ROUNDING_ENUM = [
    "either",
    "half_up",
    "half_even",
    "half_down",
    "trunc",
    "anti_trunc",
    "floor",
    "ceiling",
    "up_or_down",
]

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "check_grim_grimmer_sprite",
        "description": "Zero-recursion exact rational/Decimal GRIM / GRIMMER / CLOSURE-SPRITE / DEBIT / TIDES check (single or batch via rows). Mean and dispersion MUST be JSON strings preserving trailing zeros.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mean": {"type": "string"},
                "n": {"type": "integer"},
                "dispersion": {"type": "string"},
                "dispersion_kind": {"type": "string", "enum": ["SD", "SEM"], "default": "SD"},
                "decimals_mean": {"type": "integer"},
                "decimals_dispersion": {"type": "integer"},
                "items_per_scale": {"type": "integer", "default": 1},
                "scale_min": {"type": "integer"},
                "scale_max": {"type": "integer"},
                "sd_convention": {"type": "string", "enum": ["sample", "population", "either"], "default": "sample"},
                "rounding": {"type": "string", "enum": _ROUNDING_ENUM, "default": "either"},
                "bounds_type": {"type": "string", "enum": ["theoretical", "observed_range", "range"], "default": "theoretical"},
                "reported_median": {"type": "string"},
                "binary": {"type": "boolean", "default": False},
                "rows": {"type": "array"},
                "records": {"type": "array"},
                "entries": {"type": "array"},
            },
        },
    },
    {
        "name": "check_debit",
        "description": "Exact O(1) DEBIT binary {0, 1} mean & SD consistency check across sample/population SD and 7 rounding modes. Mean and sd MUST be JSON strings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mean": {"type": "string"},
                "sd": {"type": "string"},
                "n": {"type": "integer"},
                "dispersion_kind": {"type": "string", "enum": ["SD", "SEM"], "default": "SD"},
                "decimals_mean": {"type": "integer"},
                "decimals_sd": {"type": "integer"},
                "sd_convention": {"type": "string", "enum": ["sample", "population", "either"], "default": "sample"},
                "rounding": {"type": "string", "enum": _ROUNDING_ENUM, "default": "either"},
                "label": {"type": "string", "default": ""},
            },
            "required": ["mean", "sd", "n"],
        },
    },
    {
        "name": "check_tides_bounds",
        "description": "Exact O(1) finite-N continuous TIDES [sd_min, sd_max] bounded envelope on [scale_min, scale_max]^N under theoretical or observed_range bounds.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mean": {"type": "string"},
                "n": {"type": "integer"},
                "scale_min": {"type": "string"},
                "scale_max": {"type": "string"},
                "dispersion": {"type": "string"},
                "dispersion_kind": {"type": "string", "enum": ["SD", "SEM"], "default": "SD"},
                "decimals_mean": {"type": "integer"},
                "decimals_dispersion": {"type": "integer"},
                "sd_convention": {"type": "string", "enum": ["sample", "population", "either"], "default": "sample"},
                "rounding": {"type": "string", "enum": _ROUNDING_ENUM, "default": "either"},
                "bounds_type": {"type": "string", "enum": ["theoretical", "observed_range", "range"], "default": "theoretical"},
            },
            "required": ["mean", "n", "scale_min", "scale_max"],
        },
    },
    {
        "name": "lint_source_data",
        "description": "Offline pre-submission lint for .xlsx/.csv/.tsv/.json with optional --post-correction-check final gate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "mask_personal_author": {"type": "boolean", "default": False},
                "post_correction_check": {"type": "boolean", "default": False},
            },
            "required": ["path"],
        },
    },
    {
        "name": "scan_duplicate_blocks",
        "description": "D3 five-class benign scientific reuse suppressor & small-sample high-entropy Tier-2 manual triage scanner.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "min_run_length": {"type": "integer", "default": 3},
            },
            "required": ["paths"],
        },
    },
    {
        "name": "create_t0_snapshot",
        "description": "Generate a zero-copyright T0 structural fingerprint snapshot JSON for local .xlsx/.pdf artifacts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "source_doi": {"type": "string", "default": ""},
                "enable_tsa": {"type": "boolean", "default": False},
            },
            "required": ["target"],
        },
    },
    {
        "name": "diff_t0_snapshot",
        "description": "Compare a T0 structural snapshot against a current workbook/PDF to pinpoint in-place modifications.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "t0_snapshot_path": {"type": "string"},
                "current_path": {"type": "string"},
            },
            "required": ["t0_snapshot_path", "current_path"],
        },
    },
    {
        "name": "verify_stat_triplet",
        "description": "Verify test-statistic <-> p-value rounding pre-image consistency (t, F, chi2, Cochran's Q, r, z) or scan inline text with OneTailedTxt detection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stat_type": {"type": "string", "enum": ["t", "f", "chi2", "q", "r", "z"]},
                "stat": {"type": "string"},
                "p": {"type": "string"},
                "df1": {"type": "string"},
                "df2": {"type": "string"},
                "p_operator": {"type": "string", "enum": ["=", "<", "<=", ">", ">="], "default": "="},
                "tails": {"type": "integer", "enum": [1, 2], "default": 2},
                "text": {"type": "string"},
            },
        },
    },
    {
        "name": "verify_two_group_summary",
        "description": "Verify single-row two-group summary <-> p-value consistency (continuous Mean+-SD Student/Welch t envelope or binary 2x2 Pearson/Yates/Fisher exact).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "outcome_type": {"type": "string", "enum": ["auto", "continuous", "binary"], "default": "auto"},
                "mean1": {"type": "string"},
                "sd1": {"type": "string"},
                "n1": {"type": "integer"},
                "mean2": {"type": "string"},
                "sd2": {"type": "string"},
                "n2": {"type": "integer"},
                "k1": {"type": "integer"},
                "k2": {"type": "integer"},
                "p": {"type": "string"},
                "p_operator": {"type": "string", "enum": ["=", "<", "<=", ">", ">="], "default": "="},
                "tails": {"type": "integer", "enum": [1, 2], "default": 2},
                "test_variant": {"type": "string", "default": "either"},
                "label": {"type": "string", "default": ""},
            },
            "required": ["n1", "n2", "p"],
        },
    },
    {
        "name": "audit_prism_project",
        "description": "Read-only in-memory audit of GraphPad Prism (.pzfx XML & .prism ZIP) Excluded masks and fit constraints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "mask_author": {"type": "boolean", "default": False},
            },
            "required": ["path"],
        },
    },
    {
        "name": "check_pdf_bar_dot_geometry",
        "description": "Verify single-panel Bar + Dot + ErrorBar intra-plot geometric self-consistency from a PDF path or groups list.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "groups": {"type": "array"},
                "rel_tol": {"type": "number", "default": 0.035},
            },
        },
    },
    {
        "name": "inspect_trace_header",
        "description": "Read-only binary header consistency check for Axon (.abf v1/v2) and Flow Cytometry (.fcs 2.0-3.2).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "reconcile_pdf_plot_xlsx",
        "description": "Bidirectional PDF vector axis affine calibration (linear & 10^k log) <-> .xlsx sorted-L1 reconciler.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pdf_path": {"type": "string"},
                "xlsx_path": {"type": "string"},
                "sheet_name": {"type": "string"},
                "columns": {"type": "array", "items": {"type": "string"}},
                "y_ticks": {"type": "array", "items": {"type": "number"}},
                "panel_index": {"type": "integer"},
                "rel_tol": {"type": "number", "default": 0.025},
            },
            "required": ["pdf_path", "xlsx_path"],
        },
    },
    {
        "name": "watch_ledger",
        "description": "Read-only zero-copyright T0 Merkle watch ledger (init in-memory or <1 ms verify against ledger JSON/dict).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["init", "verify"], "default": "init"},
                "targets": {"type": "array", "items": {"type": "string"}},
                "ledger_path": {"type": "string"},
                "ledger": {"type": "object"},
                "source_doi": {"type": "string", "default": ""},
                "tsr_path": {"type": "string"},
            },
            "required": ["action", "targets"],
        },
    },
    {
        "name": "reconcile_tables",
        "description": "Main table <-> Appendix/Clinical table cross-precision dual-rounding closed-interval reconciler (files or inline Markdown/CSV/TSV).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "main_path": {"type": "string"},
                "appendix_path": {"type": "string"},
                "main_text": {"type": "string"},
                "appendix_text": {"type": "string"},
                "main_format": {"type": "string", "default": "auto"},
                "appendix_format": {"type": "string", "default": "auto"},
                "main_sheet": {"type": "string"},
                "appendix_sheet": {"type": "string"},
                "main_table_index": {"type": "integer", "default": 0},
                "appendix_table_index": {"type": "integer", "default": 0},
                "row_key_col": {"type": "integer", "default": 0},
                "auto_transpose": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "verify_clinical_trial_summary",
        "description": "Verify ClinicalTrials.gov v2 results JSON or clinical trial summary CSV/TSV/Markdown tables (file, directory, inline text, or payload).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "payload": {"type": "object"},
                "text": {"type": "string"},
                "format": {"type": "string", "enum": ["auto", "json", "csv", "tsv", "markdown"], "default": "auto"},
            },
        },
    },
    {
        "name": "verify_rng_sequences",
        "description": "Verify .xlsx/.csv/.tsv/.json/.pdf or inline numeric series against bit-exact PRNG placeholder streams under Fourier-Motzkin rounding intervals & Bonferroni FWER.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "values": {"type": "array", "items": {"type": "string"}},
                "context_text": {"type": "string", "default": ""},
                "seeds": {"type": "array", "items": {"type": "integer"}},
                "max_offset": {"type": "integer", "default": 64},
                "fwer_threshold": {"type": "number", "default": 1e-12},
                "decoy": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "verify_sem_construct",
        "description": "Verify SEM measurement-model Composite Reliability (CR) and Average Variance Extracted (AVE) closed intervals from standardized factor loadings, summary (k, CR, AVE), or table file/text. Loadings, cr, and ave MUST be JSON strings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "loadings": {"type": "array", "items": {"type": "string"}},
                "reported_cr": {"type": "string"},
                "reported_ave": {"type": "string"},
                "k": {"type": "integer"},
                "label": {"type": "string", "default": "Construct"},
                "path": {"type": "string"},
                "text": {"type": "string"},
                "format": {"type": "string", "enum": ["auto", "markdown", "csv", "tsv", "json"], "default": "auto"},
                "sheet_name": {"type": "string"},
            },
        },
    },
    {
        "name": "scan_curve_reuse",
        "description": "Scan vector .pdf/.pzfx/.prism/.xlsx/.csv/.tsv/.json files or directories for affine-normalized [0, 1]^2 trajectory reuse across dihedral symmetries.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "min_vertices": {"type": "integer", "default": 8},
                "rmse_tol": {"type": "number", "default": 0.012},
                "max_dev_tol": {"type": "number", "default": 0.030},
                "min_diff_r": {"type": "number", "default": 0.975},
                "min_quad_residual": {"type": "number", "default": 0.028},
                "allow_reflections": {"type": "boolean", "default": True},
            },
            "required": ["paths"],
        },
    },
    {
        "name": "query_observatory_v4",
        "description": "Observatory v4.0 4,096-bucket static `.json.gz` shard query (<50 ms), shard builder, RFC 6962 wave verifier, and 6-guard benign auto-exemption classifier.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["query", "build", "verify_wave", "classify", "verify_anchored_tuple"],
                    "default": "query",
                },
                "repo_dir": {"type": "string"},
                "record_id": {"type": "string"},
                "verify_merkle": {"type": "boolean", "default": True},
                "prefer_raw_json": {"type": "boolean", "default": False},
                "records": {"type": "array"},
                "out_dir": {"type": "string"},
                "wave_size": {"type": "integer", "default": DEFAULT_WAVE_SIZE},
                "bloom_mode": {"type": "string", "enum": ["auto", "inline", "partitioned_16"], "default": "auto"},
                "shard_format": {"type": "string", "enum": ["json.gz", "json", "both"], "default": "json.gz"},
                "wave_id": {"type": "string"},
                "signal": {"type": "object"},
                "source_text": {"type": "string"},
                "anchored_tuple": {"type": "object"},
            },
        },
    },
    {
        "name": "run_preflight",
        "description": "One-command offline pre-submission lab preflight across single files or directories (.xlsx, .csv, .tsv, JATS .xml, .html, .md, .tex, .txt), chaining 8-stream PRNG placeholder screening (with 2D Plot Jitter & simulation exemptions), OOXML formula/error checks, stat triplets (with B6 monotonicity), GRIM/GRIMMER, and SEM CR/AVE.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "context_text": {"type": "string", "default": ""},
                "max_files": {"type": "integer", "default": DEFAULT_MAX_FILES},
                "report_md_path": {"type": "string"},
                "json_out_path": {"type": "string"},
                "multiqc_json_path": {"type": "string"},
            },
        },
    },
]


def _require_decimal_str(val: Any, field_name: str, *, allow_none: bool = False) -> str | None:
    """Enforce JSON string representation for mean/dispersion so trailing zeros ('3.10') are never stripped."""
    if val is None:
        if allow_none:
            return None
        raise ValueError(f"Missing required string parameter {field_name!r}")
    if not isinstance(val, str):
        raise ValueError(
            f"Parameter {field_name!r} MUST be a JSON string (e.g. \"3.10\") to preserve trailing decimal zeros; "
            f"received {type(val).__name__} ({val!r})."
        )
    return val


def _extract_disp_and_kind(obj: dict[str, Any]) -> tuple[Any, str]:
    has_sd = obj.get("sd") is not None and str(obj.get("sd")).strip() != ""
    has_sem = obj.get("sem") is not None and str(obj.get("sem")).strip() != ""
    if has_sd and has_sem:
        raise ValueError("'sd' and 'sem' are mutually exclusive; provide only one dispersion parameter.")
    disp = obj.get("dispersion")
    dkind = str(obj.get("dispersion_kind") or "SD").upper()
    if disp is None and has_sd:
        disp = obj["sd"]
        dkind = "SD"
    elif disp is None and has_sem:
        disp = obj["sem"]
        dkind = "SEM"
    return disp, dkind


def _dispatch_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "check_grim_grimmer_sprite":
        # Disambiguate 'items' (deprecated batch alias ONLY when list) vs 'items_per_scale' (fixes Opus B3-17!)
        if "items" in args and args["items"] is not None and not isinstance(args["items"], list):
            raise ValueError(
                "Ambiguous 'items' parameter: pass 'items_per_scale' (integer k) for multi-item scale granularity, "
                "or 'rows' (array) for batch verification."
            )

        batch = None
        for b_key in ("rows", "records", "entries", "items"):
            if isinstance(args.get(b_key), list):
                batch = args[b_key]
                break

        if isinstance(batch, list):
            results = []
            for idx, entry in enumerate(batch, start=1):
                if not isinstance(entry, dict):
                    continue
                lbl = str(entry.get("label") or f"row#{idx}")
                try:
                    m_s = _require_decimal_str(entry.get("mean"), "mean")
                    disp_raw, dkind = _extract_disp_and_kind(entry)
                    d_s = _require_decimal_str(disp_raw, "dispersion", allow_none=True)
                    rep_med = _require_decimal_str(entry.get("reported_median"), "reported_median", allow_none=True)
                except ValueError as exc:
                    results.append({"label": lbl, "status": "INPUT_ERROR", "error_code": "INPUT_ERROR", "error": str(exc)})
                    continue

                results.append(
                    _safe_eval_granularity_row(
                        {
                            "label": lbl,
                            "mean": m_s,
                            "n": entry.get("n"),
                            "dispersion": d_s,
                            "dispersion_kind": dkind,
                            "decimals_mean": entry.get("decimals_mean", args.get("decimals_mean")),
                            "decimals_dispersion": entry.get(
                                "decimals_dispersion", entry.get("decimals_sd", args.get("decimals_dispersion"))
                            ),
                            "items_per_scale": entry.get("items_per_scale", args.get("items_per_scale", 1)),
                            "scale_min": entry.get("scale_min", args.get("scale_min")),
                            "scale_max": entry.get("scale_max", args.get("scale_max")),
                            "sd_convention": entry.get("sd_convention", args.get("sd_convention", "sample")),
                            "rounding": entry.get("rounding", args.get("rounding", "either")),
                            "bounds_type": entry.get("bounds_type", args.get("bounds_type", "theoretical")),
                            "reported_median": rep_med,
                            "binary": bool(entry.get("binary", args.get("binary", False))),
                        }
                    )
                )
            return {"mode": "BATCH_ROWS", "count": len(results), "results": results}

        mean_single = _require_decimal_str(args.get("mean"), "mean")
        if mean_single is None:
            raise ValueError("mean is required")
        disp_raw_s, dkind_single = _extract_disp_and_kind(args)
        disp_single = _require_decimal_str(disp_raw_s, "dispersion", allow_none=True)
        med_single = _require_decimal_str(args.get("reported_median"), "reported_median", allow_none=True)
        return check_grim_grimmer_sprite(
            mean=mean_single,
            n=args["n"],
            dispersion=disp_single,
            dispersion_kind=dkind_single,
            decimals_mean=args.get("decimals_mean"),
            decimals_dispersion=args.get("decimals_dispersion", args.get("decimals_sd")),
            items_per_scale=args.get("items_per_scale", 1),
            scale_min=args.get("scale_min"),
            scale_max=args.get("scale_max"),
            sd_convention=args.get("sd_convention", "sample"),
            rounding=args.get("rounding", "either"),
            bounds_type=args.get("bounds_type", "theoretical"),
            reported_median=med_single,
            binary=bool(args.get("binary", False)),
        )

    if name == "check_debit":
        m_d = _require_decimal_str(args.get("mean"), "mean")
        s_d = _require_decimal_str(args.get("sd"), "sd")
        if m_d is None or s_d is None:
            raise ValueError("check_debit requires string 'mean' and 'sd'")
        return check_debit(
            m_d,
            s_d,
            args["n"],
            dispersion_kind=str(args.get("dispersion_kind") or "SD"),
            decimals_mean=args.get("decimals_mean"),
            decimals_sd=args.get("decimals_sd"),
            sd_convention=args.get("sd_convention", "sample"),
            rounding=args.get("rounding", "either"),
            label=str(args.get("label") or ""),
        )

    if name == "check_tides_bounds":
        m_t = _require_decimal_str(args.get("mean"), "mean")
        if m_t is None:
            raise ValueError("check_tides_bounds requires string 'mean'")
        disp_t_raw, dkind_t = _extract_disp_and_kind(args)
        disp_t = _require_decimal_str(disp_t_raw, "dispersion", allow_none=True)
        return check_tides_bounds(
            m_t,
            args["n"],
            args["scale_min"],
            args["scale_max"],
            dispersion=disp_t,
            dispersion_kind=dkind_t,
            decimals_mean=args.get("decimals_mean"),
            decimals_dispersion=args.get("decimals_dispersion", args.get("decimals_sd")),
            sd_convention=args.get("sd_convention", "sample"),
            rounding=args.get("rounding", "either"),
            bounds_type=args.get("bounds_type", "theoretical"),
        )

    if name == "lint_source_data":
        return lint_source_path(
            Path(str(args["path"])),
            mask_personal_author=bool(args.get("mask_personal_author", False)),
            post_correction_check=bool(args.get("post_correction_check", False)),
        )

    if name == "scan_duplicate_blocks":
        wbs = [parse_xlsx_file(Path(str(p))) for p in (args.get("paths") or [])]
        return scan_duplicate_blocks(wbs, min_run_length=int(args.get("min_run_length", 3)))

    if name == "create_t0_snapshot":
        return create_t0_snapshot(
            str(args["target"]),
            source_doi=str(args.get("source_doi") or ""),
            enable_tsa=bool(args.get("enable_tsa", False)),
        )

    if name == "diff_t0_snapshot":
        return diff_t0_snapshot(Path(str(args["t0_snapshot_path"])), Path(str(args["current_path"])))

    if name == "verify_stat_triplet":
        if args.get("text"):
            return scan_text_stat_triplets(str(args["text"]))
        return verify_stat_triplet(
            str(args.get("stat_type") or ""),
            str(args.get("stat") or ""),
            str(args.get("p") or ""),
            df1=args.get("df1"),
            df2=args.get("df2"),
            p_operator=str(args.get("p_operator") or "="),
            tails=int(args.get("tails", 2)),
        )

    if name == "verify_two_group_summary":
        m1 = _require_decimal_str(args.get("mean1"), "mean1", allow_none=True)
        s1 = _require_decimal_str(args.get("sd1"), "sd1", allow_none=True)
        m2 = _require_decimal_str(args.get("mean2"), "mean2", allow_none=True)
        s2 = _require_decimal_str(args.get("sd2"), "sd2", allow_none=True)
        raw_p = args.get("p") if args.get("p") is not None else args.get("p_str")
        p_s = _require_decimal_str(raw_p, "p")
        if p_s is None:
            raise ValueError("verify_two_group_summary requires string 'p'")
        return verify_two_group_summary(
            p_str=p_s,
            n1=args["n1"],
            n2=args["n2"],
            mean1=m1,
            sd1=s1,
            mean2=m2,
            sd2=s2,
            k1=args.get("k1"),
            k2=args.get("k2"),
            outcome_type=str(args.get("outcome_type") or "auto"),
            test_variant=str(args.get("test_variant") or "either"),
            p_operator=str(args.get("p_operator") or "="),
            tails=int(args.get("tails", 2)),
            label=str(args.get("label") or ""),
        )

    if name == "audit_prism_project":
        return audit_prism_file(Path(str(args["path"])), mask_author=bool(args.get("mask_author", False)))

    if name == "check_pdf_bar_dot_geometry":
        rel_tol = float(args.get("rel_tol", 0.035))
        if isinstance(args.get("groups"), list):
            return verify_bar_dot_errorbar_groups(args["groups"], rel_tol=rel_tol)
        return check_pdf_bar_dot_file(Path(str(args["path"])), rel_tol=rel_tol)

    if name == "inspect_trace_header":
        return inspect_trace_header_file(Path(str(args["path"])))

    if name == "reconcile_pdf_plot_xlsx":
        cols = [str(c) for c in args["columns"]] if isinstance(args.get("columns"), list) else None
        yt = [float(v) for v in args["y_ticks"]] if isinstance(args.get("y_ticks"), list) else None
        p_idx = int(args["panel_index"]) if args.get("panel_index") is not None else None
        return reconcile_pdf_plot_with_xlsx_files(
            Path(str(args["pdf_path"])),
            Path(str(args["xlsx_path"])),
            sheet_name=str(args["sheet_name"]) if args.get("sheet_name") else None,
            columns=cols,
            y_ticks=yt,
            panel_index=p_idx,
            rel_tol=float(args.get("rel_tol", 0.025)),
        )

    if name == "watch_ledger":
        act = str(args.get("action") or "init").lower()
        raw_targets = args.get("targets") or []
        t_paths = [Path(str(p)) for p in raw_targets] if isinstance(raw_targets, list) else [Path(str(raw_targets))]
        tsr_p = Path(str(args["tsr_path"])) if args.get("tsr_path") else None
        if act == "init":
            return init_watch_ledger(
                t_paths,
                source_doi=str(args.get("source_doi") or ""),
                tsr_path=tsr_p,
            )
        if act == "verify":
            led_src: dict[str, Any] | Path
            if isinstance(args.get("ledger"), dict):
                led_src = args["ledger"]
            elif args.get("ledger_path"):
                led_src = Path(str(args["ledger_path"]))
            else:
                raise ValueError("watch_ledger verify requires 'ledger' object or 'ledger_path'")
            return verify_watch_ledger(led_src, t_paths, tsr_path=tsr_p)
        raise ValueError(f"Unsupported watch_ledger action: {act!r}")

    if name == "reconcile_tables":
        if args.get("main_text") is not None and args.get("appendix_text") is not None:
            return reconcile_table_texts(
                str(args["main_text"]),
                str(args["appendix_text"]),
                main_format=str(args.get("main_format") or "auto"),
                appendix_format=str(args.get("appendix_format") or "auto"),
                main_table_index=int(args.get("main_table_index", 0)),
                appendix_table_index=int(args.get("appendix_table_index", 0)),
                row_key_col=int(args.get("row_key_col", 0)),
                auto_transpose=bool(args.get("auto_transpose", True)),
            )
        if args.get("main_path") and args.get("appendix_path"):
            return reconcile_table_files(
                Path(str(args["main_path"])),
                Path(str(args["appendix_path"])),
                main_sheet=str(args["main_sheet"]) if args.get("main_sheet") else None,
                appendix_sheet=str(args["appendix_sheet"]) if args.get("appendix_sheet") else None,
                main_table_index=int(args.get("main_table_index", 0)),
                appendix_table_index=int(args.get("appendix_table_index", 0)),
                row_key_col=int(args.get("row_key_col", 0)),
                auto_transpose=bool(args.get("auto_transpose", True)),
            )
        raise ValueError("reconcile_tables requires ('main_path', 'appendix_path') or ('main_text', 'appendix_text')")

    if name == "verify_clinical_trial_summary":
        fmt_c = str(args.get("format") or "auto")
        if isinstance(args.get("payload"), (dict, list)):
            return verify_clinical_trial_summary(args["payload"], fmt="json")
        if args.get("text") is not None:
            return verify_clinical_trial_summary(text=str(args["text"]), fmt=fmt_c)
        if args.get("path"):
            return verify_clinical_trial_summary(Path(str(args["path"])), fmt=fmt_c)
        raise ValueError("verify_clinical_trial_summary requires 'path', 'payload', or 'text'")

    if name == "verify_rng_sequences":
        seeds_arg = tuple(int(x) for x in args["seeds"]) if isinstance(args.get("seeds"), list) else DEFAULT_SEEDS
        max_off = int(args.get("max_offset", DEFAULT_MAX_OFFSET))
        fwer_t = float(args.get("fwer_threshold", DEFAULT_FWER_THRESHOLD))
        decoy_b = bool(args.get("decoy", False))
        ctx_t = str(args.get("context_text") or "")
        if isinstance(args.get("values"), list):
            return verify_numeric_series_prng(
                [str(x) for x in args["values"]],
                context_text=ctx_t,
                seeds=seeds_arg,
                decoy=decoy_b,
                max_offset=max_off,
                fwer_threshold=fwer_t,
            )
        if args.get("path"):
            return verify_rng_file(
                Path(str(args["path"])),
                context_text=ctx_t,
                seeds=seeds_arg,
                decoy=decoy_b,
                max_offset=max_off,
                fwer_threshold=fwer_t,
            )
        raise ValueError("verify_rng_sequences requires 'path' or 'values'")

    if name == "verify_sem_construct":
        fmt_s = str(args.get("format") or "auto")
        if args.get("path"):
            return verify_sem_file(
                Path(str(args["path"])),
                fmt=fmt_s,
                sheet_name=str(args["sheet_name"]) if args.get("sheet_name") else None,
            )
        if args.get("text") is not None:
            return verify_sem_text(str(args["text"]), fmt=fmt_s)
        r_cr = _require_decimal_str(args.get("reported_cr", args.get("cr")), "reported_cr", allow_none=True)
        r_ave = _require_decimal_str(args.get("reported_ave", args.get("ave")), "reported_ave", allow_none=True)
        raw_lds = args.get("loadings")
        lds_s: list[str] | None = None
        if isinstance(raw_lds, list):
            lds_s = []
            for idx, item in enumerate(raw_lds):
                s_item = _require_decimal_str(item, f"loadings[{idx}]")
                assert s_item is not None
                lds_s.append(s_item)
        return verify_sem_construct(
            lds_s,
            reported_cr=r_cr,
            reported_ave=r_ave,
            k=args.get("k"),
            label=str(args.get("label") or "Construct"),
        )

    if name == "scan_curve_reuse":
        raw_paths = args.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ValueError("scan_curve_reuse requires non-empty 'paths' array")
        return scan_curve_reuse_files(
            [Path(str(x)) for x in raw_paths],
            min_vertices=int(args.get("min_vertices", DEFAULT_MIN_VERTICES)),
            rmse_tol=float(args.get("rmse_tol", DEFAULT_RMSE_TOL)),
            max_dev_tol=float(args.get("max_dev_tol", DEFAULT_MAX_DEV_TOL)),
            min_diff_r=float(args.get("min_diff_r", DEFAULT_MIN_DIFF_R)),
            min_quad_residual=float(args.get("min_quad_residual", DEFAULT_MIN_QUAD_RESIDUAL)),
            allow_reflections=bool(args.get("allow_reflections", True)),
        )

    if name == "query_observatory_v4":
        act_o = str(args.get("action") or "query").lower()
        if act_o == "query":
            if not args.get("repo_dir") or not args.get("record_id"):
                raise ValueError("query_observatory_v4 'query' requires 'repo_dir' and 'record_id'")
            return query_observatory_v4_shard(
                Path(str(args["repo_dir"])),
                str(args["record_id"]),
                verify_merkle=bool(args.get("verify_merkle", True)),
                prefer_raw_json=bool(args.get("prefer_raw_json", False)),
            )
        if act_o == "build":
            if not isinstance(args.get("records"), list) or not args.get("out_dir"):
                raise ValueError("query_observatory_v4 'build' requires 'records' array and 'out_dir'")
            return build_observatory_v4_shards(
                args["records"],
                Path(str(args["out_dir"])),
                wave_size=int(args.get("wave_size", DEFAULT_WAVE_SIZE)),
                bloom_mode=str(args.get("bloom_mode") or "auto"),
                shard_format=str(args.get("shard_format") or "json.gz"),
            )
        if act_o == "verify_wave":
            if not args.get("repo_dir") or not args.get("wave_id"):
                raise ValueError("query_observatory_v4 'verify_wave' requires 'repo_dir' and 'wave_id'")
            return verify_observatory_v4_wave(Path(str(args["repo_dir"])), str(args["wave_id"]))
        if act_o == "classify":
            if not isinstance(args.get("signal"), dict):
                raise ValueError("query_observatory_v4 'classify' requires 'signal' object")
            return classify_record_with_benign_guards(args["signal"])
        if act_o == "verify_anchored_tuple":
            if args.get("source_text") is None or not isinstance(args.get("anchored_tuple"), dict):
                raise ValueError("query_observatory_v4 'verify_anchored_tuple' requires 'source_text' and 'anchored_tuple'")
            return evaluate_neuro_symbolic_tuple_v1(
                str(args["source_text"]).encode("utf-8"),
                args["anchored_tuple"],
                record_id=str(args.get("record_id") or "MCP-TUPLE"),
            )
        raise ValueError(f"Unsupported query_observatory_v4 action: {act_o!r}")

    if name == "run_preflight":
        raw_targets: list[str] = []
        if isinstance(args.get("paths"), list) and args["paths"]:
            raw_targets = [str(x) for x in args["paths"]]
        elif args.get("path"):
            raw_targets = [str(args["path"])]
        if not raw_targets:
            raise ValueError("run_preflight requires 'path' or non-empty 'paths' array")
        return run_preflight(
            raw_targets,
            context_text=str(args.get("context_text") or ""),
            max_files=int(args.get("max_files", DEFAULT_MAX_FILES)),
            report_md_path=str(args["report_md_path"]) if args.get("report_md_path") else None,
            json_out_path=str(args["json_out_path"]) if args.get("json_out_path") else None,
            multiqc_json_path=str(args["multiqc_json_path"]) if args.get("multiqc_json_path") else None,
        )

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_jsonrpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    req_id = req.get("id")
    method = str(req.get("method") or "")
    params = req.get("params") if isinstance(req.get("params"), dict) else {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "truthlens-openaudit", "version": __version__},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}

    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = _dispatch_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except EngineLimitError as exc:
            err_obj = {"ok": False, "status": "ENGINE_LIMIT", "error_code": "ENGINE_LIMIT", "error": str(exc)}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(err_obj, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        except (ValueError, KeyError, TypeError) as exc:
            err_obj = {"ok": False, "status": "INPUT_ERROR", "error_code": "INPUT_ERROR", "error": str(exc)}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(err_obj, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        except Exception as exc:
            err_code = "INPUT_ERROR" if isinstance(exc, OSError) else "ENGINE_LIMIT"
            err_obj = {"ok": False, "status": err_code, "error_code": err_code, "error": str(exc)}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(err_obj, ensure_ascii=False)}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    """Serve newline-delimited JSON-RPC 2.0 MCP requests over stdin/stdout."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
        else:
            resp = handle_jsonrpc_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
