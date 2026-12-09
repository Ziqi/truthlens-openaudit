# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-dependency stdlib JSON-RPC 2.0 stdio MCP server for truthlens-openaudit."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from truthlens_openaudit import __version__
from truthlens_openaudit.clinical_verify import verify_clinical_trial_summary
from truthlens_openaudit.duplicate_blocks import scan_duplicate_blocks
from truthlens_openaudit.grim import check_grim_grimmer_sprite
from truthlens_openaudit.lint import _safe_eval_granularity_row, lint_source_path
from truthlens_openaudit.ooxml import parse_xlsx_file
from truthlens_openaudit.plot_reconcile import reconcile_pdf_plot_with_xlsx_files
from truthlens_openaudit.plot_selfcheck import check_pdf_bar_dot_file, verify_bar_dot_errorbar_groups
from truthlens_openaudit.prism_lint import audit_prism_file
from truthlens_openaudit.stat_verify import scan_text_stat_triplets, verify_stat_triplet
from truthlens_openaudit.t0_snapshot import create_t0_snapshot, diff_t0_snapshot
from truthlens_openaudit.table_reconcile import reconcile_table_files, reconcile_table_texts
from truthlens_openaudit.trace_header import inspect_trace_header_file
from truthlens_openaudit.watch_ledger import init_watch_ledger, verify_watch_ledger

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "check_grim_grimmer_sprite",
        "description": "Zero-truncation exact 50-digit Decimal GRIM / GRIMMER / SPRITE check (single or batch via items/records/entries).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mean": {"type": "string"},
                "n": {"type": "integer"},
                "dispersion": {"type": "string"},
                "dispersion_kind": {"type": "string", "enum": ["SD", "SEM"], "default": "SD"},
                "items_per_scale": {"type": "integer", "default": 1},
                "scale_min": {"type": "integer"},
                "scale_max": {"type": "integer"},
                "items": {"type": "array"},
                "records": {"type": "array"},
                "entries": {"type": "array"},
            },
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
        "description": "Verify test-statistic <-> p-value dual-rounding interval consistency (t, F, chi2, r, z) or scan inline text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stat_type": {"type": "string", "enum": ["t", "f", "chi2", "r", "z"]},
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
        "description": "Verify ClinicalTrials.gov v2 results JSON or clinical trial summary CSV/TSV/Markdown tables (percentage lattice, demographic/arm closure, and discrete rating-scale GRIM).",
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
]


def _dispatch_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "check_grim_grimmer_sprite":
        batch = args.get("items") or args.get("records") or args.get("entries")
        if isinstance(batch, list):
            results = []
            for idx, entry in enumerate(batch, start=1):
                if not isinstance(entry, dict):
                    continue
                disp = entry.get("dispersion")
                dkind = str(entry.get("dispersion_kind") or "SD").upper()
                if disp is None and entry.get("sd") is not None:
                    disp = entry["sd"]
                    dkind = "SD"
                elif disp is None and entry.get("sem") is not None:
                    disp = entry["sem"]
                    dkind = "SEM"
                results.append(
                    _safe_eval_granularity_row(
                        {
                            "label": str(entry.get("label") or f"item#{idx}"),
                            "mean": entry.get("mean"),
                            "n": entry.get("n"),
                            "dispersion": disp,
                            "dispersion_kind": dkind,
                            "items_per_scale": entry.get("items_per_scale", 1),
                            "scale_min": entry.get("scale_min"),
                            "scale_max": entry.get("scale_max"),
                        }
                    )
                )
            return {"mode": "BATCH_ITEMS", "count": len(results), "results": results}

        disp_single = args.get("dispersion")
        dkind_single = str(args.get("dispersion_kind") or "SD").upper()
        if disp_single is None and args.get("sd") is not None:
            disp_single = args["sd"]
            dkind_single = "SD"
        elif disp_single is None and args.get("sem") is not None:
            disp_single = args["sem"]
            dkind_single = "SEM"
        return check_grim_grimmer_sprite(
            mean=args["mean"],
            n=args["n"],
            dispersion=disp_single,
            dispersion_kind=dkind_single,
            items_per_scale=args.get("items_per_scale", 1),
            scale_min=args.get("scale_min"),
            scale_max=args.get("scale_max"),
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
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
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
