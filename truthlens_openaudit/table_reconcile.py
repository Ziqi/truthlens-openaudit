# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Cross-table alignment & dual-rounding closed-interval reconciler (`table_reconcile`).

Reconciles Main Manuscript Tables against Supplementary/Appendix Detailed Tables or Clinical Summary
Tables across Markdown (`.md`), CSV (`.csv`), TSV (`.tsv`), and OOXML (`.xlsx`) containers using
Python >= 3.10 standard library 50-digit `Decimal` arithmetic only:
  - Automatic row-key (model / clinical arm) and column-key (benchmark / endpoint) alignment,
    with optional automatic transpose recovery when row/column axes are swapped between tables.
  - Cross-precision closed-interval compatibility: a value $v_1$ printed at $d_1$ decimals represents
    $[v_1 - 0.5 \\cdot 10^{-d_1},\\, v_1 + 0.5 \\cdot 10^{-d_1}]$, and $v_2$ at $d_2$ decimals represents
    $[v_2 - 0.5 \\cdot 10^{-d_2},\\, v_2 + 0.5 \\cdot 10^{-d_2}]$. Whenever the intersection is non-empty
    (e.g., `78.4` $[78.35, 78.45]$ vs `78.38` $[78.375, 78.385]$), the pair is classified as
    `CONSISTENT_WITHIN_ROUNDING_INTERVAL`; only strictly disjoint intervals report
    `CROSS_TABLE_INTERVAL_DISCREPANCY` (Stale Appendix Cell candidate).
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    infer_excel_general_display,
    parse_xlsx_bytes,
    sha256_bytes,
)

TABLE_STATUS_CONSISTENT = "CONSISTENT_WITHIN_ROUNDING_INTERVAL"
TABLE_STATUS_ROUNDING_DEPENDENT = "ROUNDING_CONVENTION_DEPENDENT"
TABLE_STATUS_DISCREPANCY = "CROSS_TABLE_INTERVAL_DISCREPANCY"
TABLE_STATUS_NO_OVERLAP = "INCONCLUSIVE_NO_ALIGNED_CELLS"

_MD_SEP_CELL_RE = re.compile(r"^:?-{2,}:?$")
_LATEX_WRAP_RE = re.compile(r"\\(?:textbf|textit|underline|mathbf|mathrm)\{([^{}]*)\}")
_MD_EMPH_RE = re.compile(r"[*_`~]+")
_TRAILING_UNIT_KEY_RE = re.compile(r"\s*\((?:%|pct|percent)\)\s*$", re.IGNORECASE)
_PLUS_MINUS_SPLIT_RE = re.compile(r"\s*(?:\u00b1|\+/-|\+-)\s*")
_FOOTNOTE_DAGGER_RE = re.compile(r"[\u2020\u2021\u00a7]+$")
_DECIMAL_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")

TABLE_RECONCILE_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Late-stage manuscript revisions or camera-ready checkpoint updates may refresh a Main Table while leaving an Appendix/Supplementary summary cell unsynchronized (Stale Appendix Cell).",
    "Main and Appendix tables may report slightly different evaluation subsets (e.g., filtered vs unfiltered prompts, Intent-to-Treat vs Per-Protocol cohorts, or different decoding seeds).",
    "Proportion-to-percentage scaling (e.g., 0.784 vs 78.4%) or weighted micro-average vs unweighted macro-average conventions can produce systematic cross-table differences.",
)


def _strip_markup(text: str) -> str:
    s = text.strip()
    while True:
        nxt = _LATEX_WRAP_RE.sub(r"\1", s)
        if nxt == s:
            break
        s = nxt
    s = _MD_EMPH_RE.sub("", s)
    return " ".join(s.split())


def normalize_table_key(raw_key: str, *, strip_percent_unit: bool = True) -> str:
    """Normalize a row key (model / trial arm) or column key (metric / endpoint) for deterministic alignment."""
    s = _strip_markup(raw_key)
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    s = _FOOTNOTE_DAGGER_RE.sub("", s).strip()
    if strip_percent_unit:
        s = _TRAILING_UNIT_KEY_RE.sub("", s).strip()
    return s.lower()


def parse_reported_decimal_token(raw_cell: str) -> dict[str, Any] | None:
    """Parse a formatted table numeric string into exact 50-digit `Decimal`, decimal count $d$, and closed interval.

    Supports optional `mean ± sd` / `mean +/- sd` dispersion notation and trailing `%`.
    """
    cleaned = _strip_markup(raw_cell).replace(",", "").replace("\u2212", "-")
    cleaned = _FOOTNOTE_DAGGER_RE.sub("", cleaned).strip()
    if not cleaned or cleaned in {"-", "--", "N/A", "n/a", "NA", "—"}:
        return None

    parts = _PLUS_MINUS_SPLIT_RE.split(cleaned, maxsplit=1)
    primary_raw = parts[0].strip()
    disp_raw = parts[1].strip() if len(parts) == 2 else None

    is_pct = primary_raw.endswith("%")
    if is_pct:
        primary_raw = primary_raw[:-1].strip()

    if not _DECIMAL_NUM_RE.match(primary_raw):
        return None

    try:
        with localcontext() as ctx:
            ctx.prec = 50
            val = Decimal(primary_raw)
    except InvalidOperation:
        return None

    if "." in primary_raw:
        dec_places = len(primary_raw.split(".", 1)[1])
    else:
        dec_places = 0

    with localcontext() as ctx:
        ctx.prec = 50
        half_ulp = Decimal("0.5") * (Decimal(10) ** (-dec_places))
        lo = val - half_ulp
        hi = val + half_ulp

    disp_parsed: dict[str, Any] | None = None
    if disp_raw is not None:
        if disp_raw.endswith("%"):
            disp_raw = disp_raw[:-1].strip()
        if _DECIMAL_NUM_RE.match(disp_raw):
            with localcontext() as ctx:
                ctx.prec = 50
                d_val = Decimal(disp_raw)
                d_dec = len(disp_raw.split(".", 1)[1]) if "." in disp_raw else 0
                d_h = Decimal("0.5") * (Decimal(10) ** (-d_dec))
                disp_parsed = {
                    "raw": disp_raw,
                    "value": d_val,
                    "decimals": d_dec,
                    "lo": d_val - d_h,
                    "hi": d_val + d_h,
                }

    return {
        "raw": primary_raw,
        "value": val,
        "decimals": dec_places,
        "lo": lo,
        "hi": hi,
        "is_percent": is_pct,
        "dispersion": disp_parsed,
    }


def _dec_str(d: Decimal) -> str:
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def check_dual_rounding_interval_pair(main_cell: str, appendix_cell: str) -> dict[str, Any]:
    """Check closed-interval compatibility between two formatted strings (e.g., `'78.4'` vs `'78.38'`)."""
    p_main = parse_reported_decimal_token(main_cell)
    p_app = parse_reported_decimal_token(appendix_cell)
    if p_main is None or p_app is None:
        return {
            "comparable": False,
            "status": "NON_NUMERIC_SKIPPED",
            "main_raw": main_cell,
            "appendix_raw": appendix_cell,
        }

    with localcontext() as ctx:
        ctx.prec = 50
        lo_cap = max(p_main["lo"], p_app["lo"])
        hi_cap = min(p_main["hi"], p_app["hi"])
        primary_overlap = lo_cap <= hi_cap
        primary_gap = Decimal(0) if primary_overlap else (lo_cap - hi_cap)
        point_delta = abs(p_main["value"] - p_app["value"])

        disp_ok = True
        disp_tie_status: str | None = None
        disp_note = None
        if p_main["dispersion"] is not None and p_app["dispersion"] is not None:
            dm, da = p_main["dispersion"], p_app["dispersion"]
            d_lo = max(dm["lo"], da["lo"])
            d_hi = min(dm["hi"], da["hi"])
            disp_ok = d_lo <= d_hi
            if disp_ok and d_lo == d_hi and dm["decimals"] == da["decimals"] and dm["value"] != da["value"]:
                if dm["decimals"] == 0:
                    disp_ok = False
                    disp_tie_status = TABLE_STATUS_DISCREPANCY
                else:
                    disp_tie_status = TABLE_STATUS_ROUNDING_DEPENDENT
            disp_note = {
                "main_dispersion_interval": [_dec_str(dm["lo"]), _dec_str(dm["hi"])],
                "appendix_dispersion_interval": [_dec_str(da["lo"]), _dec_str(da["hi"])],
                "consistent": disp_ok and disp_tie_status != TABLE_STATUS_DISCREPANCY,
                "boundary_tie": bool(d_lo == d_hi and dm["value"] != da["value"]) if (d_lo <= d_hi) else False,
            }

    exact_match = (p_main["value"] == p_app["value"]) and (p_main["decimals"] == p_app["decimals"]) and disp_ok and (disp_tie_status is None)
    boundary_tie = primary_overlap and (lo_cap == hi_cap) and (p_main["value"] != p_app["value"])

    if not primary_overlap or not disp_ok:
        cell_status = TABLE_STATUS_DISCREPANCY
    elif boundary_tie and p_main["decimals"] == p_app["decimals"]:
        # Same-precision unequal values touching only at a half-ULP tie cannot both hold under a single fixed rounding rule
        cell_status = TABLE_STATUS_DISCREPANCY if p_main["decimals"] == 0 else TABLE_STATUS_ROUNDING_DEPENDENT
    elif disp_tie_status == TABLE_STATUS_ROUNDING_DEPENDENT:
        cell_status = TABLE_STATUS_ROUNDING_DEPENDENT
    else:
        cell_status = TABLE_STATUS_CONSISTENT

    return {
        "comparable": True,
        "status": cell_status,
        "exact_match": exact_match,
        "boundary_tie": boundary_tie,
        "stale_appendix_cell_candidate": cell_status == TABLE_STATUS_DISCREPANCY,
        "main_raw": main_cell.strip(),
        "appendix_raw": appendix_cell.strip(),
        "main_decimals": p_main["decimals"],
        "appendix_decimals": p_app["decimals"],
        "main_interval": [_dec_str(p_main["lo"]), _dec_str(p_main["hi"])],
        "appendix_interval": [_dec_str(p_app["lo"]), _dec_str(p_app["hi"])],
        "intersection_interval": [_dec_str(lo_cap), _dec_str(hi_cap)] if primary_overlap else None,
        "interval_gap": _dec_str(primary_gap),
        "point_abs_diff": _dec_str(point_delta),
        "dispersion_check": disp_note,
    }


def _split_md_pipe_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse_markdown_tables(md_text: str) -> list[list[list[str]]]:
    """Extract all GitHub-Flavored Markdown pipe tables from `md_text`."""
    tables: list[list[list[str]]] = []
    cur: list[list[str]] = []
    for raw_line in md_text.splitlines():
        s = raw_line.strip()
        if "|" in s and not s.startswith("```"):
            cells = _split_md_pipe_row(s)
            if len(cells) >= 2:
                if all(_MD_SEP_CELL_RE.match(c.replace(" ", "")) for c in cells if c):
                    continue
                cur.append(cells)
                continue
        if len(cur) >= 2:
            tables.append(cur)
        cur = []
    if len(cur) >= 2:
        tables.append(cur)
    return tables


def parse_grid_from_text(text: str, *, fmt: str = "auto", table_index: int = 0) -> list[list[str]]:
    """Parse a 2D string grid `[header_row, *data_rows]` from Markdown, CSV, or TSV text."""
    f = fmt.lower()
    if f == "auto":
        pipe_lines = [ln for ln in text.splitlines() if "|" in ln]
        if len(pipe_lines) >= 2:
            f = "markdown"
        elif "\t" in text:
            f = "tsv"
        else:
            f = "csv"

    if f in ("markdown", "md"):
        md_tables = parse_markdown_tables(text)
        if not md_tables:
            return []
        if table_index < 0 or table_index >= len(md_tables):
            raise ValueError(f"Markdown table_index={table_index} out of range (found {len(md_tables)} tables)")
        return md_tables[table_index]

    delim = "\t" if f == "tsv" else ","
    norm_txt = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    try:
        return [r for r in csv.reader(io.StringIO(norm_txt, newline=""), delimiter=delim) if any(c.strip() for c in r)]
    except csv.Error:
        return []


def parse_grid_from_xlsx_bytes(raw_bytes: bytes, *, filename: str = "table.xlsx", sheet_name: str | None = None) -> list[list[str]]:
    """Extract a 2D formatted string grid from an OOXML `.xlsx` worksheet honoring `numFmt` display precision."""
    wb = parse_xlsx_bytes(raw_bytes, filename=filename, mask_personal_author=True)
    sheets = wb.get("sheets") or []
    if not sheets:
        return []
    target_sh = None
    if sheet_name:
        q = sheet_name.strip().lower()
        for sh in sheets:
            if str(sh.get("sheet") or "").strip().lower() == q:
                target_sh = sh
                break
        if target_sh is None:
            raise ValueError(f"Worksheet {sheet_name!r} not found in {filename}")
    else:
        target_sh = sheets[0]

    cells = target_sh.get("cells") or {}
    max_r = int(target_sh.get("max_r") or 0)
    max_c = int(target_sh.get("max_c") or 0)
    grid: list[list[str]] = []

    for r in range(1, max_r + 1):
        row_vals: list[str] = []
        for c in range(1, max_c + 1):
            cell = cells.get((r, c))
            if not cell:
                row_vals.append("")
                continue
            if cell.get("is_num") and cell.get("raw_v") is not None:
                with localcontext() as ctx:
                    ctx.prec = 50
                    dv = Decimal(str(cell["raw_v"]))
                    if cell.get("is_percentage_format"):
                        dv = dv * Decimal(100)
                    s_dec = cell.get("style_decimals")
                    s_rng = cell.get("style_decimals_range")
                    if isinstance(s_dec, int) and 0 <= s_dec <= 12:
                        q_step = Decimal(1) if s_dec == 0 else Decimal(10) ** (-s_dec)
                        txt_v = format(dv.quantize(q_step, rounding=ROUND_HALF_UP), "f")
                    elif isinstance(s_rng, (list, tuple)) and len(s_rng) == 2:
                        txt_v, _, _ = infer_excel_general_display(format(dv, "f"), (int(s_rng[0]), int(s_rng[1])))
                    else:
                        txt_v, _, _ = infer_excel_general_display(format(dv, "f"))
                row_vals.append(txt_v)
            elif cell.get("val") is not None:
                row_vals.append(str(cell["val"]).strip())
            else:
                row_vals.append("")
        if any(v.strip() for v in row_vals):
            grid.append(row_vals)
    return grid


def _grid_to_keyed_map(grid: list[list[str]], *, row_key_col: int = 0) -> dict[str, Any]:
    if len(grid) < 2:
        return {"col_keys": {}, "row_keys": {}, "cells": {}}
    header = grid[0]
    col_keys: dict[str, tuple[int, str]] = {}
    for c_idx, raw_col in enumerate(header):
        if c_idx == row_key_col:
            continue
        nk = normalize_table_key(raw_col)
        if nk and nk not in col_keys:
            col_keys[nk] = (c_idx, _strip_markup(raw_col))

    row_keys: dict[str, str] = {}
    cell_map: dict[tuple[str, str], str] = {}
    for row in grid[1:]:
        if row_key_col >= len(row):
            continue
        raw_rk = row[row_key_col]
        nrk = normalize_table_key(raw_rk, strip_percent_unit=False)
        if not nrk or nrk in row_keys:
            continue
        row_keys[nrk] = _strip_markup(raw_rk)
        for nk, (c_idx, _col_disp) in col_keys.items():
            val_str = row[c_idx].strip() if c_idx < len(row) else ""
            if val_str:
                cell_map[(nrk, nk)] = val_str

    return {"col_keys": col_keys, "row_keys": row_keys, "cells": cell_map}


def _transpose_grid(grid: list[list[str]]) -> list[list[str]]:
    if not grid:
        return []
    max_c = max(len(r) for r in grid)
    padded = [r + [""] * (max_c - len(r)) for r in grid]
    return [[padded[r][c] for r in range(len(padded))] for c in range(max_c)]


def reconcile_table_grids(
    main_grid: list[list[str]],
    appendix_grid: list[list[str]],
    *,
    row_key_col: int = 0,
    auto_transpose: bool = True,
) -> dict[str, Any]:
    """Align two 2D table grids by `(row_key, col_key)` and verify cross-precision closed-interval overlap."""
    m_indexed = _grid_to_keyed_map(main_grid, row_key_col=row_key_col)
    a_indexed = _grid_to_keyed_map(appendix_grid, row_key_col=row_key_col)
    transposed_used = False

    direct_overlap = set(m_indexed["cells"].keys()) & set(a_indexed["cells"].keys())
    if not direct_overlap and auto_transpose and appendix_grid:
        a_trans = _grid_to_keyed_map(_transpose_grid(appendix_grid), row_key_col=0)
        trans_overlap = set(m_indexed["cells"].keys()) & set(a_trans["cells"].keys())
        if trans_overlap:
            a_indexed = a_trans
            direct_overlap = trans_overlap
            transposed_used = True

    common_rows = sorted(set(m_indexed["row_keys"].keys()) & set(a_indexed["row_keys"].keys()))
    common_cols = sorted(set(m_indexed["col_keys"].keys()) & set(a_indexed["col_keys"].keys()))
    unmatched_main_rows = [m_indexed["row_keys"][k] for k in sorted(set(m_indexed["row_keys"]) - set(a_indexed["row_keys"]))]
    unmatched_app_rows = [a_indexed["row_keys"][k] for k in sorted(set(a_indexed["row_keys"]) - set(m_indexed["row_keys"]))]
    unmatched_main_cols = [m_indexed["col_keys"][k][1] for k in sorted(set(m_indexed["col_keys"]) - set(a_indexed["col_keys"]))]
    unmatched_app_cols = [a_indexed["col_keys"][k][1] for k in sorted(set(a_indexed["col_keys"]) - set(m_indexed["col_keys"]))]

    aligned_cells: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []
    rounding_dep_cells: list[dict[str, Any]] = []
    exact_cnt = 0
    cross_prec_cnt = 0

    for rk in common_rows:
        for ck in common_cols:
            if (rk, ck) not in m_indexed["cells"] or (rk, ck) not in a_indexed["cells"]:
                continue
            v_main = m_indexed["cells"][(rk, ck)]
            v_app = a_indexed["cells"][(rk, ck)]
            chk = check_dual_rounding_interval_pair(v_main, v_app)
            if not chk["comparable"]:
                continue
            rec = {
                "row_key": m_indexed["row_keys"][rk],
                "col_key": m_indexed["col_keys"][ck][1],
                **chk,
            }
            aligned_cells.append(rec)
            if chk["status"] == TABLE_STATUS_CONSISTENT:
                if chk["exact_match"]:
                    exact_cnt += 1
                else:
                    cross_prec_cnt += 1
            elif chk["status"] == TABLE_STATUS_ROUNDING_DEPENDENT:
                rounding_dep_cells.append(rec)
            else:
                discrepancies.append(rec)

    if not aligned_cells:
        status = TABLE_STATUS_NO_OVERLAP
    elif discrepancies:
        status = TABLE_STATUS_DISCREPANCY
    elif rounding_dep_cells:
        status = TABLE_STATUS_ROUNDING_DEPENDENT
    else:
        status = TABLE_STATUS_CONSISTENT

    return {
        "status": status,
        "appendix_transposed": transposed_used,
        "aligned_rows_count": len(common_rows),
        "aligned_cols_count": len(common_cols),
        "aligned_numeric_cells": len(aligned_cells),
        "exact_match_count": exact_cnt,
        "cross_precision_compatible_count": cross_prec_cnt,
        "rounding_dependent_count": len(rounding_dep_cells),
        "discrepancy_count": len(discrepancies),
        "unmatched_keys": {
            "main_only_rows": unmatched_main_rows,
            "appendix_only_rows": unmatched_app_rows,
            "main_only_cols": unmatched_main_cols,
            "appendix_only_cols": unmatched_app_cols,
        },
        "cells": aligned_cells,
        "rounding_dependent_cells": rounding_dep_cells,
        "discrepancies": discrepancies,
        "observed_facts": (
            f"Aligned {len(aligned_cells)} numeric cell pair(s) across {len(common_rows)} row(s) and {len(common_cols)} column(s) "
            f"(appendix_transposed={transposed_used}): {exact_cnt} exact match(es), "
            f"{cross_prec_cnt} cross-precision compatible pair(s), and {len(discrepancies)} disjoint-interval discrepancy cell(s)."
        ),
        "mathematical_baseline_tests": (
            "50-digit Decimal closed-interval intersection test I_main = [v1 - 0.5*10^-d1, v1 + 0.5*10^-d1] vs "
            "I_appendix = [v2 - 0.5*10^-d2, v2 + 0.5*10^-d2] compatible with both ROUND_HALF_UP and ROUND_HALF_EVEN."
        ),
        "benign_explanations": list(TABLE_RECONCILE_BENIGN_EXPLANATIONS),
    }


def reconcile_table_texts(
    main_text: str,
    appendix_text: str,
    *,
    main_format: str = "auto",
    appendix_format: str = "auto",
    main_table_index: int = 0,
    appendix_table_index: int = 0,
    row_key_col: int = 0,
    auto_transpose: bool = True,
) -> dict[str, Any]:
    """Reconcile two in-memory Markdown/CSV/TSV table strings."""
    g_main = parse_grid_from_text(main_text, fmt=main_format, table_index=main_table_index)
    g_app = parse_grid_from_text(appendix_text, fmt=appendix_format, table_index=appendix_table_index)
    return reconcile_table_grids(g_main, g_app, row_key_col=row_key_col, auto_transpose=auto_transpose)


def _load_table_file_grid(path: Path, *, sheet_name: str | None = None, table_index: int = 0) -> tuple[list[list[str]], str]:
    if path.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Table file {path.name} exceeds 32 MiB single-file safety limit")
    raw = path.read_bytes()
    digest = sha256_bytes(raw)
    suf = path.suffix.lower()
    if suf == ".xlsx":
        return parse_grid_from_xlsx_bytes(raw, filename=path.name, sheet_name=sheet_name), digest
    fmt_map = {".md": "markdown", ".markdown": "markdown", ".csv": "csv", ".tsv": "tsv"}
    txt = raw.decode("utf-8-sig", errors="replace")
    return parse_grid_from_text(txt, fmt=fmt_map.get(suf, "auto"), table_index=table_index), digest


def reconcile_table_files(
    main_path: str | Path,
    appendix_path: str | Path,
    *,
    main_sheet: str | None = None,
    appendix_sheet: str | None = None,
    main_table_index: int = 0,
    appendix_table_index: int = 0,
    row_key_col: int = 0,
    auto_transpose: bool = True,
) -> dict[str, Any]:
    """Reconcile a Main Table file (`.md`/`.csv`/`.tsv`/`.xlsx`) against an Appendix/Supplementary Table file."""
    mp = Path(main_path)
    ap = Path(appendix_path)
    g_main, sha_main = _load_table_file_grid(mp, sheet_name=main_sheet, table_index=main_table_index)
    g_app, sha_app = _load_table_file_grid(ap, sheet_name=appendix_sheet, table_index=appendix_table_index)
    res = reconcile_table_grids(g_main, g_app, row_key_col=row_key_col, auto_transpose=auto_transpose)
    return {
        "main_filename": mp.name,
        "main_sha256": sha_main,
        "appendix_filename": ap.name,
        "appendix_sha256": sha_app,
        **res,
    }
