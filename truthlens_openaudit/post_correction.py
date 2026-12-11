# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Post-Correction / Erratum Pre-Publication Final Gate (`--post-correction-check`).

Zero-tolerance deterministic checks before publishing an erratum or replacement Source Data workbook:
  1. Residual Excel formula errors (#DIV/0!, #REF!, #VALUE!, #NAME?, #N/A, #NUM!, #NULL!).
  2. Formula (<f>) vs cached value (<v>) desynchronization (missing cache OR recomputed value mismatch
     for SUM, AVERAGE/MEAN, STDEV/STDEV.S, STDEVP/STDEV.P, COUNT, MIN, MAX, and basic binary ops).
  3. Hardcoded break inside a contiguous formula column (e.g., manual overwrite leaving a non-formula cell
     embedded in a column of >=3 formula cells).
  4. Summary-row MEAN / SD arithmetic mismatch against the replicate numeric block directly above it.
  5. Integration with GRIM / GRIMMER granularity mismatches.
"""

from __future__ import annotations

import math
import re
import statistics
from typing import Any

from truthlens_openaudit.ooxml import EXCEL_ERROR_TOKENS, col_to_idx, idx_to_col

VERDICT_READY = "READY_FOR_PUBLICATION"
VERDICT_BLOCKED = "BLOCKED_CORRECTION_ISSUES_FOUND"

_FUNC_RANGE_RE = re.compile(
    r"^(SUM|AVERAGE|MEAN|MEDIAN|STDEV(?:\.S|\.P)?|STDEVP|COUNT|MIN|MAX)\s*\(\s*(?:(?:'([^']+)'|([A-Za-z0-9_.-]+))!)?\$?([A-Z]+)\$?(\d+)\s*:\s*\$?([A-Z]+)\$?(\d+)\s*\)$",
    flags=re.IGNORECASE,
)
_CELL_ATOM_RE = re.compile(
    r"^(?:(?:'([^']+)'|([A-Za-z0-9_.-]+))!)?\$?([A-Z]+)\$?(\d+)$",
    flags=re.IGNORECASE,
)
_MEAN_ROW_LBL_RE = re.compile(r"^(?:mean|average|avg|均值|平均值)$", flags=re.IGNORECASE)
_SD_ROW_LBL_RE = re.compile(r"^(?:sd|stdev|stdev\.s|std|标准差)$", flags=re.IGNORECASE)


def _resolve_target_cells(
    sh_quoted: str | None,
    sh_plain: str | None,
    cells: dict[tuple[int, int], dict[str, Any]],
    sheet_map: dict[str, dict[tuple[int, int], dict[str, Any]]] | None,
) -> dict[tuple[int, int], dict[str, Any]] | None:
    target_sheet = (sh_quoted or sh_plain or "").strip()
    if not target_sheet:
        return cells
    if not sheet_map:
        return None
    if target_sheet in sheet_map:
        return sheet_map[target_sheet]
    low = target_sheet.lower()
    for k, v in sheet_map.items():
        if k.lower() == low:
            return v
    return None


def _eval_range_func(
    expr: str,
    cells: dict[tuple[int, int], dict[str, Any]],
    sheet_map: dict[str, dict[tuple[int, int], dict[str, Any]]] | None,
) -> float | None:
    m_fn = _FUNC_RANGE_RE.match(expr.strip())
    if not m_fn:
        return None
    fn_name = m_fn.group(1).upper()
    t_cells = _resolve_target_cells(m_fn.group(2), m_fn.group(3), cells, sheet_map)
    if t_cells is None:
        return None
    c1, r1 = col_to_idx(m_fn.group(4)), int(m_fn.group(5))
    c2, r2 = col_to_idx(m_fn.group(6)), int(m_fn.group(7))
    r_lo, r_hi = min(r1, r2), max(r1, r2)
    c_lo, c_hi = min(c1, c2), max(c1, c2)
    if (r_hi - r_lo + 1) * (c_hi - c_lo + 1) > 50_000:
        return None
    vals: list[float] = []
    for r in range(r_lo, r_hi + 1):
        for c in range(c_lo, c_hi + 1):
            cell = t_cells.get((r, c))
            if cell and cell.get("is_num"):
                vals.append(float(cell["val"]))
    if not vals:
        return None
    if fn_name == "SUM":
        return sum(vals)
    if fn_name in {"AVERAGE", "MEAN"}:
        return sum(vals) / len(vals)
    if fn_name == "MEDIAN":
        return statistics.median(vals)
    if fn_name == "COUNT":
        return float(len(vals))
    if fn_name == "MIN":
        return min(vals)
    if fn_name == "MAX":
        return max(vals)
    if fn_name in {"STDEV", "STDEV.S"}:
        return statistics.stdev(vals) if len(vals) >= 2 else None
    if fn_name in {"STDEVP", "STDEV.P"}:
        return statistics.pstdev(vals) if len(vals) >= 1 else None
    return None


def _strip_outer_parens(s: str) -> str:
    s = s.strip()
    while s.startswith("(") and s.endswith(")"):
        depth = 0
        wrapped = True
        for idx, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(s) - 1:
                    wrapped = False
                    break
        if wrapped and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


def _split_top_level_op(s: str, ops: tuple[str, ...]) -> tuple[str, str, str] | None:
    depth = 0
    in_quote = False
    for idx in range(len(s) - 1, -1, -1):
        ch = s[idx]
        if ch == "'":
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch == ")":
            depth += 1
        elif ch == "(":
            depth -= 1
        elif depth == 0 and ch in ops:
            if ch in ("+", "-") and idx == 0:
                continue
            prev = s[:idx].rstrip()
            if ch in ("+", "-") and prev and prev[-1] in ("+", "-", "*", "/", "("):
                continue
            return s[:idx], ch, s[idx + 1 :]
    return None


def _eval_formula_expr(
    expr: str,
    cells: dict[tuple[int, int], dict[str, Any]],
    sheet_map: dict[str, dict[tuple[int, int], dict[str, Any]]] | None,
    depth: int = 0,
) -> float | None:
    if depth > 12:
        return None
    s = _strip_outer_parens(expr)
    if not s:
        return None

    add_split = _split_top_level_op(s, ("+", "-"))
    if add_split is not None:
        lhs, op, rhs = add_split
        a = _eval_formula_expr(lhs, cells, sheet_map, depth + 1)
        b = _eval_formula_expr(rhs, cells, sheet_map, depth + 1)
        if a is None or b is None:
            return None
        return (a + b) if op == "+" else (a - b)

    mul_split = _split_top_level_op(s, ("*", "/"))
    if mul_split is not None:
        lhs, op, rhs = mul_split
        a = _eval_formula_expr(lhs, cells, sheet_map, depth + 1)
        b = _eval_formula_expr(rhs, cells, sheet_map, depth + 1)
        if a is None or b is None:
            return None
        if op == "*":
            return a * b
        return (a / b) if abs(b) > 1e-15 else None

    if s.startswith("-"):
        sub = _eval_formula_expr(s[1:], cells, sheet_map, depth + 1)
        return (-sub) if sub is not None else None
    if s.startswith("+"):
        return _eval_formula_expr(s[1:], cells, sheet_map, depth + 1)

    up = s.upper()
    if up.startswith("SQRT(") and s.endswith(")"):
        inner = _eval_formula_expr(s[5:-1], cells, sheet_map, depth + 1)
        if inner is None or inner < 0.0:
            return None
        return math.sqrt(inner)
    if up.startswith("ABS(") and s.endswith(")"):
        inner = _eval_formula_expr(s[4:-1], cells, sheet_map, depth + 1)
        return abs(inner) if inner is not None else None

    rng_val = _eval_range_func(s, cells, sheet_map)
    if rng_val is not None:
        return rng_val

    m_cell = _CELL_ATOM_RE.match(s)
    if m_cell:
        t_cells = _resolve_target_cells(m_cell.group(1), m_cell.group(2), cells, sheet_map)
        if t_cells is None:
            return None
        rc = (int(m_cell.group(4)), col_to_idx(m_cell.group(3)))
        cl = t_cells.get(rc)
        return float(cl["val"]) if (cl and cl.get("is_num")) else None

    try:
        lit = float(s)
        return lit if math.isfinite(lit) else None
    except ValueError:
        return None


def _eval_simple_formula(
    formula: str,
    cells: dict[tuple[int, int], dict[str, Any]],
    *,
    sheet_map: dict[str, dict[tuple[int, int], dict[str, Any]]] | None = None,
) -> float | None:
    """Evaluate deterministic spreadsheet formulas (including SQRT, compound SEM, and cross-sheet refs)."""
    f = (formula or "").strip()
    if f.startswith("="):
        f = f[1:].strip()
    if not f or len(f) > 256:
        return None
    return _eval_formula_expr(f, cells, sheet_map, 0)


def run_post_correction_check(
    workbooks: list[dict[str, Any]],
    *,
    granularity_checks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute zero-tolerance post-correction/erratum validation across parsed OOXML workbooks."""
    formula_errors: list[dict[str, Any]] = []
    cache_desyncs: list[dict[str, Any]] = []
    hardcoded_breaks: list[dict[str, Any]] = []
    summary_mismatches: list[dict[str, Any]] = []
    population_sd_warnings: list[dict[str, Any]] = []

    for wb in workbooks:
        fname = str(wb.get("filename") or "")
        sheet_map = {str(sh.get("sheet") or ""): (sh.get("cells") or {}) for sh in (wb.get("sheets") or [])}
        for sh in wb.get("sheets") or []:
            sname = str(sh.get("sheet") or "")
            cells = sh.get("cells") or {}
            max_r = min(int(sh.get("max_r") or 0), 5000)
            max_c = min(int(sh.get("max_c") or 0), 200)

            # 1 & 2: Residual error tokens & formula-cache desynchronization
            for (_r, _c), cell in sorted(cells.items()):
                ref = str(cell.get("ref") or "")
                val_str = str(cell.get("val") or "").strip().upper()
                if cell.get("is_error") or val_str in EXCEL_ERROR_TOKENS:
                    formula_errors.append(
                        {
                            "file": fname,
                            "sheet": sname,
                            "ref": ref,
                            "error_token": str(cell.get("val") or cell.get("raw_v") or "#ERROR"),
                            "formula": str(cell.get("formula") or ""),
                        }
                    )

                if cell.get("has_f"):
                    formula = str(cell.get("formula") or "")
                    if cell.get("raw_v") is None or str(cell.get("raw_v")).strip() == "":
                        cache_desyncs.append(
                            {
                                "file": fname,
                                "sheet": sname,
                                "ref": ref,
                                "kind": "MISSING_CACHED_VALUE",
                                "formula": formula,
                                "cached_value": None,
                                "recomputed_value": None,
                            }
                        )
                    elif cell.get("is_num"):
                        recomp = _eval_simple_formula(formula, cells, sheet_map=sheet_map)
                        if recomp is not None and math.isfinite(recomp):
                            cached = float(cell["val"])
                            tol = max(1e-6, abs(recomp) * 1e-6)
                            if abs(cached - recomp) > tol:
                                cache_desyncs.append(
                                    {
                                        "file": fname,
                                        "sheet": sname,
                                        "ref": ref,
                                        "kind": "FORMULA_CACHE_DESYNC",
                                        "formula": formula,
                                        "cached_value": round(cached, 8),
                                        "recomputed_value": round(recomp, 8),
                                        "delta": round(cached - recomp, 8),
                                    }
                                )

            # 3: Hardcoded breaks inside contiguous subtable formula segments (>=3 formula cells per segment)
            # Empty rows or non-numeric subtable header rows split stacked subtables cleanly.
            for c in range(1, max_c + 1):
                segments_in_col: list[list[tuple[int, dict[str, Any]]]] = []
                cur_seg: list[tuple[int, dict[str, Any]]] = []
                for r in range(1, max_r + 1):
                    cl = cells.get((r, c))
                    if cl is not None and (cl.get("is_num") or cl.get("has_f")):
                        cur_seg.append((r, cl))
                    else:
                        if cur_seg:
                            segments_in_col.append(cur_seg)
                            cur_seg = []
                if cur_seg:
                    segments_in_col.append(cur_seg)

                for seg in segments_in_col:
                    formula_rows = [r for r, cl in seg if cl.get("has_f")]
                    if len(formula_rows) < 3:
                        continue
                    f_min, f_max = min(formula_rows), max(formula_rows)
                    for r, cl in seg:
                        if f_min < r < f_max and cl.get("is_num") and not cl.get("has_f"):
                            hardcoded_breaks.append(
                                {
                                    "file": fname,
                                    "sheet": sname,
                                    "ref": str(cl.get("ref") or f"{idx_to_col(c)}{r}"),
                                    "col": idx_to_col(c),
                                    "row": r,
                                    "value": cl.get("raw_v"),
                                    "formula_span": f"R{f_min}..R{f_max}",
                                }
                            )

            # 4: Summary row (Mean / SD labeled in Col 1) arithmetic check with 0.5 ULP display-precision tolerance
            for r in range(3, max_r + 1):
                c1 = cells.get((r, 1))
                if not c1 or c1.get("is_num") or not c1.get("val"):
                    continue
                lbl = str(c1["val"]).strip()
                is_mean_row = bool(_MEAN_ROW_LBL_RE.match(lbl))
                is_sd_row = bool(_SD_ROW_LBL_RE.match(lbl))
                if not (is_mean_row or is_sd_row):
                    continue
                for c in range(2, max_c + 1):
                    target_cell = cells.get((r, c))
                    if not target_cell or not target_cell.get("is_num"):
                        continue
                    # Collect contiguous numeric replicate rows directly above any Mean/SD summary block
                    block: list[float] = []
                    block_disp: list[float] = []
                    rr = r - 1
                    while rr >= 1:
                        rc1 = cells.get((rr, 1))
                        rc1_lbl = str(rc1["val"]).strip() if (rc1 and not rc1.get("is_num") and rc1.get("val")) else ""
                        if _MEAN_ROW_LBL_RE.match(rc1_lbl) or _SD_ROW_LBL_RE.match(rc1_lbl):
                            rr -= 1
                            continue
                        cell_above = cells.get((rr, c))
                        if cell_above and cell_above.get("is_num"):
                            fv_a = float(cell_above["val"])
                            block.append(fv_a)
                            rep_dec = cell_above.get("style_decimals")
                            block_disp.append(round(fv_a, int(rep_dec)) if rep_dec is not None else fv_a)
                            rr -= 1
                        else:
                            break
                    if len(block) < 2:
                        continue
                    reported = float(target_cell["val"])
                    dec = target_cell.get("style_decimals")
                    if dec is None:
                        # Normalize IEEE-754 XML float representation noise (e.g. 12.300000000000001 -> 12.3 -> dec=1)
                        norm_s = f"{reported:.10f}".rstrip("0").rstrip(".")
                        dec = len(norm_s.split(".", 1)[1]) if "." in norm_s else 0
                    half_ulp = 0.5 * (10.0 ** (-min(int(dec), 6))) + 1e-6
                    tol_use = max(half_ulp, 1e-4)
                    if is_mean_row:
                        expected = sum(block) / len(block)
                        expected_disp = sum(block_disp) / len(block_disp)
                        # Exempt Ratio-of-Means summary cells (e.g. Col D summary = Mean(C)/Mean(B) rather than Mean(C_i/B_i))
                        ratio_of_means_ok = False
                        if c >= 3:
                            left1 = cells.get((r, c - 1))
                            left2 = cells.get((r, c - 2))
                            if left1 and left2 and left1.get("is_num") and left2.get("is_num"):
                                m1, m2 = float(left1["val"]), float(left2["val"])
                                if abs(m2) > 1e-12 and abs(reported - (m1 / m2)) <= tol_use:
                                    ratio_of_means_ok = True
                                if abs(m1) > 1e-12 and abs(reported - (m2 / m1)) <= tol_use:
                                    ratio_of_means_ok = True
                        if not ratio_of_means_ok and min(abs(reported - expected), abs(reported - expected_disp)) > tol_use:
                            summary_mismatches.append(
                                {
                                    "file": fname,
                                    "sheet": sname,
                                    "ref": str(target_cell.get("ref") or f"{idx_to_col(c)}{r}"),
                                    "metric": "MEAN",
                                    "reported": reported,
                                    "recomputed": round(expected, 6),
                                    "n_replicates": len(block),
                                }
                            )
                    elif is_sd_row:
                        exp_s = statistics.stdev(block)
                        exp_p = statistics.pstdev(block)
                        exp_s_d = statistics.stdev(block_disp)
                        exp_p_d = statistics.pstdev(block_disp)
                        matches_sample = min(abs(reported - exp_s), abs(reported - exp_s_d)) <= tol_use
                        matches_pop = min(abs(reported - exp_p), abs(reported - exp_p_d)) <= tol_use
                        if not matches_sample and not matches_pop:
                            summary_mismatches.append(
                                {
                                    "file": fname,
                                    "sheet": sname,
                                    "ref": str(target_cell.get("ref") or f"{idx_to_col(c)}{r}"),
                                    "metric": "SD",
                                    "reported": reported,
                                    "recomputed_sample_sd": round(exp_s, 6),
                                    "recomputed_pop_sd": round(exp_p, 6),
                                    "n_replicates": len(block),
                                }
                            )
                        elif matches_pop and not matches_sample:
                            population_sd_warnings.append(
                                {
                                    "file": fname,
                                    "sheet": sname,
                                    "ref": str(target_cell.get("ref") or f"{idx_to_col(c)}{r}"),
                                    "metric": "POPULATION_SD_ONLY",
                                    "reported": reported,
                                    "recomputed_sample_sd": round(exp_s, 6),
                                    "recomputed_pop_sd": round(exp_p, 6),
                                    "n_replicates": len(block),
                                    "note": "Summary SD matches population SD (pstdev, denominator N) rather than standard sample SD (stdev, denominator N-1).",
                                }
                            )

    grim_mismatches = [
        {"label": g.get("label", ""), "status": g.get("status", "")}
        for g in (granularity_checks or [])
        if g.get("status") == "GRANULARITY_MISMATCH"
    ]

    for g in (granularity_checks or []):
        if g.get("status") == "POPULATION_SD_ONLY":
            population_sd_warnings.append(
                {
                    "label": g.get("label", ""),
                    "metric": "GRANULARITY_POPULATION_SD_ONLY",
                    "status": "POPULATION_SD_ONLY",
                    "note": "Summary granularity check is consistent ONLY under population SD (denominator N), not sample SD (denominator N-1).",
                }
            )

    total_blocking = (
        len(formula_errors)
        + len(cache_desyncs)
        + len(hardcoded_breaks)
        + len(summary_mismatches)
        + len(grim_mismatches)
    )
    verdict = VERDICT_READY if total_blocking == 0 else VERDICT_BLOCKED

    return {
        "schema_version": "openaudit.post_correction.v1",
        "verdict": verdict,
        "total_blocking_issues": total_blocking,
        "formula_errors_count": len(formula_errors),
        "formula_cache_desync_count": len(cache_desyncs),
        "hardcoded_breaks_count": len(hardcoded_breaks),
        "summary_arithmetic_mismatch_count": len(summary_mismatches),
        "granularity_mismatch_count": len(grim_mismatches),
        "population_sd_warnings_count": len(population_sd_warnings),
        "formula_errors": formula_errors,
        "formula_cache_desyncs": cache_desyncs,
        "hardcoded_breaks": hardcoded_breaks,
        "summary_mismatches": summary_mismatches,
        "granularity_mismatches": grim_mismatches,
        "population_sd_warnings": population_sd_warnings,
    }
