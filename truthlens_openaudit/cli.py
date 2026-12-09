# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-dependency stdlib CLI for TruthLens OpenAudit (`openaudit`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from truthlens_openaudit import __version__
from truthlens_openaudit.clinical_verify import verify_clinical_trial_summary
from truthlens_openaudit.duplicate_blocks import scan_duplicate_blocks
from truthlens_openaudit.grim import check_grim_grimmer_sprite
from truthlens_openaudit.lint import lint_source_path, render_lint_markdown
from truthlens_openaudit.mcp_server import main as mcp_main
from truthlens_openaudit.ooxml import parse_xlsx_file
from truthlens_openaudit.plot_reconcile import reconcile_pdf_plot_with_xlsx_files
from truthlens_openaudit.plot_selfcheck import check_pdf_bar_dot_file
from truthlens_openaudit.prism_lint import audit_prism_file
from truthlens_openaudit.stat_verify import scan_text_stat_triplets, verify_stat_triplet
from truthlens_openaudit.t0_snapshot import create_t0_snapshot, diff_t0_snapshot
from truthlens_openaudit.table_reconcile import reconcile_table_files
from truthlens_openaudit.trace_header import inspect_trace_header_file
from truthlens_openaudit.watch_ledger import init_watch_ledger, verify_watch_ledger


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
    p_grim = sub.add_parser("grim", help="Exact 50-digit Decimal GRIM / GRIMMER / SPRITE check")
    p_grim.add_argument("mean", help="Reported mean preserving trailing zeros (e.g. '3.45')")
    p_grim.add_argument("n", help="Exact integer sample size N")
    p_grim.add_argument("--sd", default="", help="Optional reported SD")
    p_grim.add_argument("--sem", default="", help="Optional reported SEM")
    p_grim.add_argument("--items", "-k", type=int, default=1, help="Items per scale (granularity 1/k)")
    p_grim.add_argument("--min", dest="scale_min", type=int, default=None, help="Lower integer bound L for SPRITE")
    p_grim.add_argument("--max", dest="scale_max", type=int, default=None, help="Upper integer bound U for SPRITE")

    # 3. openaudit duplicates
    p_dup = sub.add_parser("duplicates", help="D3 five-class benign reuse suppressor & Tier-2 duplicate block triage")
    p_dup.add_argument("paths", nargs="+", type=Path, help="One or more .xlsx workbooks")
    p_dup.add_argument("--min-run", type=int, default=3, help="Minimum contiguous match length (>=3)")

    # 4. openaudit snapshot-t0
    p_snap = sub.add_parser("snapshot-t0", help="Generate zero-copyright T0 structural fingerprint snapshot")
    p_snap.add_argument("target", help="Local .xlsx/.pdf/dir or public https:// URL")
    p_snap.add_argument("--doi", default="", help="Optional source DOI metadata")
    p_snap.add_argument("--tsa", action="store_true", help="Request optional RFC 3161 TSA timestamp (graceful offline fallback)")
    p_snap.add_argument("--output", "-o", type=Path, default=None, help="Optional destination JSON path")

    # 5. openaudit diff-snapshot
    p_diff = sub.add_parser("diff-snapshot", help="Compare T0 snapshot JSON against current workbook/PDF")
    p_diff.add_argument("t0_json", type=Path, help="Baseline T0 snapshot JSON file")
    p_diff.add_argument("current_target", type=Path, help="Current local .xlsx/.pdf/dir")

    # 6. openaudit mcp
    sub.add_parser("mcp", help="Run zero-dependency read-only JSON-RPC 2.0 stdio MCP server")

    # 7. openaudit stat-verify
    p_stat = sub.add_parser("stat-verify", help="Verify (t/F/chi2/r/z, df, p) interval consistency or scan text")
    p_stat.add_argument("--type", dest="stat_type", choices=("t", "f", "F", "chi2", "r", "z"), default=None)
    p_stat.add_argument("--stat", default=None, help="Reported test statistic string (e.g. '2.20')")
    p_stat.add_argument("--df1", default=None, help="Primary degrees of freedom")
    p_stat.add_argument("--df2", default=None, help="Secondary degrees of freedom (for F)")
    p_stat.add_argument("--p", dest="p_str", default=None, help="Reported p-value string (e.g. '0.038')")
    p_stat.add_argument("--op", "--p-op", dest="p_op", default="=", choices=("=", "<", "<=", ">", ">="))
    p_stat.add_argument("--tails", type=int, default=2, choices=(1, 2))
    p_stat.add_argument("--scan-text", default=None, help="Inline text containing APA/biomedical test triplets")
    p_stat.add_argument("--scan-file", type=Path, default=None, help="UTF-8 text/Markdown file to scan")

    # 8. openaudit prism-lint
    p_prism = sub.add_parser("prism-lint", help="Read-only in-memory GraphPad Prism (.pzfx/.prism) audit")
    p_prism.add_argument("target", type=Path, help="Local .pzfx or .prism file")
    p_prism.add_argument("--mask-author", action="store_true", help="Mask author string in metadata")

    # 9. openaudit plot-selfcheck
    p_plot = sub.add_parser("plot-selfcheck", help="Single-panel PDF vector Bar+Dot+ErrorBar geometric self-check")
    p_plot.add_argument("target", type=Path, help="Local vector PDF file")
    p_plot.add_argument("--rel-tol", type=float, default=0.035, help="Relative geometric tolerance (default 0.035)")

    # 10. openaudit trace-header
    p_trace = sub.add_parser("trace-header", help="Read-only binary header check for Axon .abf and Flow .fcs")
    p_trace.add_argument("target", type=Path, help="Local .abf or .fcs recording file")

    # 11. openaudit plot-reconcile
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

    # 12. openaudit watch-ledger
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

    # 13. openaudit table-reconcile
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

    # 14. openaudit clinical-verify
    p_clin = sub.add_parser(
        "clinical-verify",
        help="Verify ClinicalTrials.gov v2 results JSON or clinical trial summary CSV/TSV/Markdown tables",
    )
    p_clin.add_argument("target", nargs="?", type=Path, default=None, help="Local .json/.csv/.tsv/.md clinical summary file")
    p_clin.add_argument("--text", default=None, help="Optional inline clinical summary table or JSON string")
    p_clin.add_argument("--format", dest="clin_fmt", choices=("auto", "json", "csv", "tsv", "markdown"), default="auto")

    return ap


def main(argv: Sequence[str] | None = None) -> int:
    ap = _build_parser()
    args = ap.parse_args(argv)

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
        if args.format == "json":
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
            items_per_scale=args.items,
            scale_min=args.scale_min,
            scale_max=args.scale_max,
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
            p_err = {"status": "INPUT_ERROR", "error": "Provide (--type, --stat, --p) or --scan-text / --scan-file"}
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
            p_err = {"status": "INPUT_ERROR", "error": "Provide a target clinical file path or --text"}
            print(json.dumps(p_err, ensure_ascii=False, indent=2))
            return 2
        res = verify_clinical_trial_summary(args.target, text=args.text, fmt=args.clin_fmt)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
