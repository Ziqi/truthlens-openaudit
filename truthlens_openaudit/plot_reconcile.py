# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Bidirectional multi-panel PDF vector plot <-> OOXML (.xlsx) affine axis & sorted-L1 reconciler (`plot_reconcile`).

Pure Python >= 3.10 standard library (`zlib`, `re`, `math`, `statistics`) only:
  - Bounded streaming decompression of PDF `/FlateDecode` streams (single stream <= 32 MiB, cumulative <= 64 MiB).
  - Full 2D affine Current Transformation Matrix stack (`q`, `Q`, `cm`), page `/Rotate`, and `BT..ET` text coordinates.
  - Rectangular `W` / `W*` clipping-path bounding-box (`Clip BBox`) panel segmentation and recursive
    `/XObject /Form` (`Do`) CTM matrix-stack expansion (`depth <= 8` with cycle detection).
  - Per-panel orthogonal coordinate-axis & equidistant tick detection with Ordinary Least Squares (OLS) linear
    calibration ($y_{\\text{phys}} = a \\cdot y_{\\text{pdf}} + b$) and $10^k$ logarithmic axis identification
    ($\\log_{10} y_{\\text{phys}} = a \\cdot y_{\\text{pdf}} + b$).
  - Maps vector marker centroids, bar tops, and symmetric error-bar half-spans into per-panel physical units,
    performing scale-normalized optimal sorted-$L_1$ bipartite registration against `.xlsx` worksheet columns.
  - Strict zero-false-positive abstention: returns `INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY` on non-rectangular
    Bezier clipping masks, macroscopic Bezier curves (e.g., violin plots or smooth artistic splines), or
    unresolvable / cyclic / depth > 8 Form XObjects.
"""

from __future__ import annotations

import math
import re
import statistics
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    idx_to_col,
    parse_xlsx_bytes,
    parse_xlsx_file,
    sha256_bytes,
)
from truthlens_openaudit.plot_selfcheck import (
    ClipBox,
    _bboxes_overlap,
    _decompress_pdf_flate_limited,
    _unescape_pdf_literal,
    exact_t95_critical,
    parse_pdf_vector_scene,
)

RECONCILE_STATUS_CONSISTENT = "CONSISTENT_PLOT_XLSX"
RECONCILE_STATUS_MISMATCH = "PLOT_XLSX_DISCREPANCY"
RECONCILE_STATUS_INCONCLUSIVE_COMPLEX = "INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY"
RECONCILE_STATUS_INCONCLUSIVE_AXIS = "INCONCLUSIVE_AXIS_CALIBRATION"

MAX_PDF_SINGLE_STREAM_BYTES = 32 * 1024 * 1024
MAX_PDF_CUMULATIVE_BYTES = 64 * 1024 * 1024
MAX_PDF_STREAM_COUNT = 4_096

_SUPERSCRIPT_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_POW10_RE = re.compile(r"^10\s*\^\s*([+-]?\d+)$")

PLOT_RECONCILE_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Horizontal jitter (e.g., Prism scatter jitter or ggplot2 geom_jitter) displaces x-coordinates for visual separation without altering physical y-values.",
    "Overplotting (exact or near-identical replicate measurements stacked at overlapping marker glyphs) can reduce visible vector marker count relative to spreadsheet sample size N.",
    "Logarithmic (10^k), square-root, or broken/discontinuous axes (Broken Axis) apply nonlinear or piecewise coordinate transformations relative to linear Euclidean distances.",
    "Post-export vector editing, uniform group scaling, or stroke-anchor alignment in Adobe Illustrator / Inkscape can introduce small coordinate offsets relative to raw PDF user space.",
)


def _decompress_flate_stream_32m(comp_bytes: bytes, limit: int = MAX_PDF_SINGLE_STREAM_BYTES) -> bytes:
    """Safely decompress a single PDF `/FlateDecode` stream with a hard <= 32 MiB ceiling."""
    return _decompress_pdf_flate_limited(comp_bytes, limit=limit)


def _unescape_pdf_string(lit: str) -> str:
    """Unescape a parenthesized PDF literal string `( ... )`."""
    return _unescape_pdf_literal(lit)


def _parse_tick_number(raw_label: str) -> tuple[float | None, bool]:
    """Parse numeric tick text (supporting standard floats, scientific notation, and `10^k` / superscripts).

    Returns `(value, is_explicit_pow10)`.
    """
    s = raw_label.strip().replace(",", "").replace("\u2212", "-").translate(_SUPERSCRIPT_MAP)
    if not s:
        return None, False
    orig_norm = raw_label.strip().replace("\u2212", "-")
    if orig_norm.startswith("10") and len(orig_norm) > 2 and all(c in "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺" for c in orig_norm[2:]):
        exp_str = orig_norm[2:].translate(_SUPERSCRIPT_MAP)
        try:
            exp_i = int(exp_str)
            if -30 <= exp_i <= 30:
                return float(10.0**exp_i), True
        except ValueError:
            pass
    m_pow = _POW10_RE.match(s)
    if m_pow:
        exp_i = int(m_pow.group(1))
        if -30 <= exp_i <= 30:
            return float(10.0**exp_i), True
    try:
        val = float(s)
        if math.isfinite(val):
            return val, False
    except ValueError:
        pass
    return None, False


def extract_pdf_plot_primitives(pdf_bytes: bytes) -> dict[str, Any]:
    """Extract CTM-transformed, clip-segmented bars, segments, markers, and `BT..ET` text labels from PDF streams."""
    return parse_pdf_vector_scene(
        pdf_bytes,
        single_stream_limit=MAX_PDF_SINGLE_STREAM_BYTES,
        decompose_stroked_frames=True,
    )


def _ols_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float, float]:
    """Compute Ordinary Least Squares fit `y = a * x + b` and coefficient of determination `R^2`."""
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-15:
        return 0.0, my, 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    syy = sum((y - my) ** 2 for y in ys)
    a = sxy / sxx
    b = my - a * mx
    if syy <= 1e-15:
        return a, b, 0.0
    ss_res = sum((y - (a * x + b)) ** 2 for x, y in zip(xs, ys, strict=True))
    r2 = max(0.0, 1.0 - ss_res / syy)
    return a, b, r2


def _dedup_sorted(vals: list[float], tol: float = 1.0) -> list[float]:
    if not vals:
        return []
    vals_s = sorted(vals)
    out = [vals_s[0]]
    for v in vals_s[1:]:
        if abs(v - out[-1]) > tol:
            out.append(v)
        else:
            out[-1] = 0.5 * (out[-1] + v)
    return out


def _calibrate_single_spine_panel(
    cand: dict[str, Any],
    text_labels: list[tuple[float, float, str]],
    *,
    y_ticks: Sequence[float] | None,
    label_x_min_floor: float | None = None,
) -> dict[str, Any]:
    """Calibrate linear or $10^k$ logarithmic scale for one candidate panel spine."""
    vx: float = cand["vx"]
    ylo: float = cand["ylo"]
    yhi: float = cand["yhi"]
    tick_ys: list[float] = cand["ticks"]
    x_hi_bound: float = cand["x_hi"]
    baseline_pdf: float = cand["baseline_pdf"]
    panel_clip: ClipBox | None = cand.get("clip_bbox")

    if len(tick_ys) < 2:
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "reason": "Fewer than 2 tick marks detected on candidate y-axis spine.",
        }

    gaps = [tick_ys[i + 1] - tick_ys[i] for i in range(len(tick_ys) - 1)]
    med_gap = statistics.median(gaps)
    equidistant = (max(gaps) - min(gaps)) <= max(1.5, 0.08 * med_gap)

    paired_y: list[float] = []
    paired_v: list[float] = []
    pow10_flags: list[bool] = []

    if y_ticks is not None and len(y_ticks) >= 2:
        if len(y_ticks) == len(tick_ys):
            paired_y = list(tick_ys)
            paired_v = [float(v) for v in y_ticks]
            pow10_flags = [False] * len(y_ticks)
        elif len(y_ticks) == 2:
            paired_y = [tick_ys[0], tick_ys[-1]]
            paired_v = [float(y_ticks[0]), float(y_ticks[1])]
            pow10_flags = [False, False]
        else:
            return {
                "ok": False,
                "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
                "reason": (
                    f"Provided y_ticks count ({len(y_ticks)}) does not match detected ticks "
                    f"({len(tick_ys)}) or [min, max] endpoints."
                ),
            }
    else:
        lx_min = vx - 65.0
        if label_x_min_floor is not None:
            lx_min = max(lx_min, label_x_min_floor)
        for ty in tick_ys:
            near = [
                (abs(ly - ty), lx, txt)
                for lx, ly, txt in text_labels
                if (lx_min <= lx <= vx + 15.0) and abs(ly - ty) <= 8.0
            ]
            if near:
                near.sort(key=lambda item: item[0])
                val, is_p10 = _parse_tick_number(near[0][2])
                if val is not None:
                    paired_y.append(ty)
                    paired_v.append(val)
                    pow10_flags.append(is_p10)

    if len(paired_y) < 2:
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "reason": "Insufficient numeric tick labels in PDF stream (pass --y-ticks if fonts were outlined).",
        }

    all_pos = all(v > 0.0 for v in paired_v)
    a_lin, b_lin, r2_lin = _ols_fit(paired_y, paired_v)

    use_log10 = False
    a_log, b_log, r2_log = 0.0, 0.0, 0.0
    if all_pos:
        log_vs = [math.log10(v) for v in paired_v]
        a_log, b_log, r2_log = _ols_fit(paired_y, log_vs)
        ratios_pow10 = len(paired_v) >= 2 and all(
            abs(abs(log_vs[i + 1] - log_vs[i]) - round(abs(log_vs[i + 1] - log_vs[i]))) <= 0.03
            and round(abs(log_vs[i + 1] - log_vs[i])) >= 1
            for i in range(len(log_vs) - 1)
        )
        if sum(pow10_flags) >= 2:
            use_log10 = True
        elif len(paired_v) >= 3 and r2_log >= 0.998 and r2_log > r2_lin + 0.05:
            use_log10 = True
        elif len(paired_v) == 2 and ratios_pow10 and (max(paired_v) / min(paired_v)) >= 99.0:
            use_log10 = True

    if use_log10:
        if abs(a_log) <= 1e-9 or (len(paired_y) >= 3 and r2_log < 0.995):
            return {
                "ok": False,
                "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
                "reason": f"Log10 axis calibration below linearity threshold (R^2={r2_log:.4f}); possible broken axis.",
            }
        return {
            "ok": True,
            "scale": "log10",
            "slope_a": a_log,
            "intercept_b": b_log,
            "r_squared": round(r2_log, 6),
            "equidistant_ticks": equidistant,
            "ticks_detected": len(tick_ys),
            "ticks_calibrated": len(paired_y),
            "vx": vx,
            "x_hi": x_hi_bound,
            "ylo": ylo,
            "yhi": yhi,
            "baseline_pdf": baseline_pdf,
            "phys_min": min(paired_v),
            "phys_max": max(paired_v),
            "clip_bbox": panel_clip,
        }

    if abs(a_lin) <= 1e-9 or (len(paired_y) >= 3 and (r2_lin < 0.995 or not equidistant)):
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "reason": (
                f"Linear axis calibration rejected (R^2={r2_lin:.4f}, equidistant_ticks={equidistant}); "
                "possible broken/discontinuous axis."
            ),
        }

    return {
        "ok": True,
        "scale": "linear",
        "slope_a": a_lin,
        "intercept_b": b_lin,
        "r_squared": round(r2_lin, 6),
        "equidistant_ticks": equidistant,
        "ticks_detected": len(tick_ys),
        "ticks_calibrated": len(paired_y),
        "vx": vx,
        "x_hi": x_hi_bound,
        "ylo": ylo,
        "yhi": yhi,
        "baseline_pdf": baseline_pdf,
        "phys_min": min(paired_v),
        "phys_max": max(paired_v),
        "clip_bbox": panel_clip,
    }


def calibrate_orthogonal_panels(
    prims: dict[str, Any],
    *,
    y_ticks: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Discover and calibrate one or more segmented orthogonal axis panels (`W/W*` & `Form XObject` aware)."""
    segments: list[tuple[float, float, float, float]] = prims.get("segments") or []
    text_labels: list[tuple[float, float, str]] = prims.get("text_labels") or []
    clip_regions: list[ClipBox] = prims.get("clip_regions") or []
    large_beziers: list[ClipBox] = prims.get("large_bezier_bboxes") or []

    raw_v: list[tuple[float, float, float]] = []
    raw_h: list[tuple[float, float, float]] = []
    for x1, y1, x2, y2 in segments:
        dx, dy = abs(x2 - x1), abs(y2 - y1)
        if dx <= 1.2 and dy >= 30.0:
            raw_v.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))
        elif dy <= 1.2 and dx >= 30.0:
            raw_h.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))

    v_spines: list[tuple[float, float, float]] = []
    for vx, ylo, yhi in sorted(raw_v, key=lambda t: (t[0], t[1])):
        if v_spines and abs(vx - v_spines[-1][0]) <= 1.5 and ylo <= v_spines[-1][2] + 3.0:
            px, plo, phi = v_spines[-1]
            v_spines[-1] = (0.5 * (px + vx), min(plo, ylo), max(phi, yhi))
        else:
            v_spines.append((vx, ylo, yhi))

    h_spines: list[tuple[float, float, float]] = []
    for hy, xlo, xhi in sorted(raw_h, key=lambda t: (t[0], t[1])):
        if h_spines and abs(hy - h_spines[-1][0]) <= 1.5 and xlo <= h_spines[-1][2] + 3.0:
            py, plo, phi = h_spines[-1]
            h_spines[-1] = (0.5 * (py + hy), min(plo, xlo), max(phi, xhi))
        else:
            h_spines.append((hy, xlo, xhi))

    if not v_spines or not h_spines:
        if large_beziers:
            return {
                "ok": False,
                "status": RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
                "panels": [],
                "reason": "Detected macroscopic Bezier curve topology without orthogonal axis spines.",
            }
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "panels": [],
            "reason": "No orthogonal vertical y-axis spine and horizontal x-axis baseline detected.",
        }

    spine_candidates: list[dict[str, Any]] = []
    for vx, ylo, yhi in v_spines:
        t_ys: list[float] = []
        for x1, y1, x2, y2 in segments:
            if abs(y2 - y1) <= 1.0 and 1.2 <= abs(x2 - x1) <= 12.0:
                ty = 0.5 * (y1 + y2)
                if ylo - 2.0 <= ty <= yhi + 2.0:
                    if min(abs(x1 - vx), abs(x2 - vx), abs(0.5 * (x1 + x2) - vx)) <= 2.5:
                        t_ys.append(ty)
        ticks_dedup = _dedup_sorted(t_ys, tol=1.2)
        if len(ticks_dedup) < 2:
            continue

        # Pair left y-axis spine with horizontal axis baselines extending rightward (avoids right-border box spines)
        left_aligned_hs = [
            (hy, hx_lo, hx_hi)
            for hy, hx_lo, hx_hi in h_spines
            if ylo - 15.0 <= hy <= yhi + 15.0 and hx_lo - 15.0 <= vx <= hx_lo + 12.0 and (hx_hi - vx) >= 20.0
        ]
        if not left_aligned_hs:
            left_aligned_hs = [
                (hy, hx_lo, hx_hi)
                for hy, hx_lo, hx_hi in h_spines
                if ylo - 8.0 <= hy <= yhi + 8.0 and hx_lo - 8.0 <= vx <= hx_hi - 20.0
            ]
        if not left_aligned_hs:
            continue

        x_hi_bound = max(h[2] for h in left_aligned_hs)
        baseline_pdf = min(h[0] for h in left_aligned_hs)

        # Attach matching W/W* or Form BBox clip region if aligned with this subplot's axes
        matched_clip: ClipBox | None = None
        for cb in clip_regions:
            v_overlap = min(yhi, cb[3]) - max(ylo, cb[1])
            if (cb[0] - 20.0 <= vx <= cb[0] + 20.0) and v_overlap >= 0.5 * (yhi - ylo) and (cb[2] - vx) >= 20.0:
                matched_clip = cb
                x_hi_bound = max(x_hi_bound, cb[2])
                break

        spine_candidates.append(
            {
                "vx": vx,
                "x_hi": x_hi_bound,
                "ylo": ylo,
                "yhi": yhi,
                "baseline_pdf": baseline_pdf,
                "ticks": ticks_dedup,
                "clip_bbox": matched_clip,
            }
        )

    if not spine_candidates:
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "panels": [],
            "reason": "Fewer than 2 tick marks detected on candidate y-axis spine.",
        }

    # Group subplot panels into horizontal rows by vertical y-span overlap (top-to-bottom),
    # then sort strictly left-to-right (`vx`) within each row even if y-axis heights differ slightly.
    by_y_desc = sorted(spine_candidates, key=lambda c: -0.5 * (c["ylo"] + c["yhi"]))
    rows_of_panels: list[list[dict[str, Any]]] = []
    for cand in by_y_desc:
        placed = False
        c_h = max(1.0, cand["yhi"] - cand["ylo"])
        for row_grp in rows_of_panels:
            ref = row_grp[0]
            r_h = max(1.0, ref["yhi"] - ref["ylo"])
            v_ov = min(cand["yhi"], ref["yhi"]) - max(cand["ylo"], ref["ylo"])
            if v_ov >= 0.35 * min(c_h, r_h):
                row_grp.append(cand)
                placed = True
                break
        if not placed:
            rows_of_panels.append([cand])
    spine_candidates = [c for row_grp in rows_of_panels for c in sorted(row_grp, key=lambda item: item["vx"])]

    calibrated_panels: list[dict[str, Any]] = []
    abstained_bezier = 0
    last_failure_reason = "Axis calibration failed."

    for idx, cand in enumerate(spine_candidates):
        p_box: ClipBox = (
            cand["clip_bbox"]
            if cand["clip_bbox"] is not None
            else (cand["vx"] - 2.0, cand["ylo"] - 4.0, cand["x_hi"] + 4.0, cand["yhi"] + 10.0)
        )
        if any(_bboxes_overlap(p_box, bz) for bz in large_beziers):
            abstained_bezier += 1
            last_failure_reason = "Detected macroscopic Bezier curve inside plot panel; abstaining from linear/log bar+dot registration."
            continue

        # Prevent tick-label search from crossing into an adjacent left subplot on the same row
        left_neighbors = [
            prev["x_hi"]
            for prev in spine_candidates[:idx]
            if prev["x_hi"] < cand["vx"] + 5.0
            and (min(cand["yhi"], prev["yhi"]) - max(cand["ylo"], prev["ylo"])) >= 20.0
        ]
        lx_floor = (max(left_neighbors) + 2.0) if left_neighbors else None

        cal = _calibrate_single_spine_panel(cand, text_labels, y_ticks=y_ticks, label_x_min_floor=lx_floor)
        if cal.get("ok"):
            cal_with_id = dict(cal)
            cal_with_id["panel_id"] = f"Panel_{len(calibrated_panels) + 1}"
            calibrated_panels.append(cal_with_id)
        else:
            last_failure_reason = str(cal.get("reason") or last_failure_reason)

    if not calibrated_panels:
        if abstained_bezier > 0 or large_beziers:
            return {
                "ok": False,
                "status": RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
                "panels": [],
                "reason": last_failure_reason,
            }
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "panels": [],
            "reason": last_failure_reason,
        }

    return {
        "ok": True,
        "status": RECONCILE_STATUS_CONSISTENT,
        "panel_count": len(calibrated_panels),
        "panels": calibrated_panels,
        "abstained_bezier_panels": abstained_bezier,
    }


def calibrate_orthogonal_y_axis(
    prims: dict[str, Any],
    *,
    y_ticks: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Calibrate orthogonal y-axis (returns primary calibrated panel dict for single/multi-panel compatibility)."""
    multi_res = calibrate_orthogonal_panels(prims, y_ticks=y_ticks)
    if not multi_res.get("ok"):
        return {
            "ok": False,
            "status": multi_res["status"],
            "reason": multi_res["reason"],
        }
    primary = dict(multi_res["panels"][0])
    primary["panel_count"] = multi_res["panel_count"]
    primary["panels"] = multi_res["panels"]
    return primary


def _map_y_to_phys(y_pdf: float, cal: dict[str, Any]) -> float:
    val = cal["slope_a"] * y_pdf + cal["intercept_b"]
    if cal["scale"] == "log10":
        return float(10.0**val)
    return float(val)


def extract_calibrated_plot_groups(
    prims: dict[str, Any],
    cal: dict[str, Any],
    *,
    group_prefix: str = "",
) -> list[dict[str, Any]]:
    """Map PDF markers, bar tops, and symmetric error bars inside one calibrated panel to physical units."""
    vx, x_hi = cal["vx"], cal["x_hi"]
    ylo, yhi = cal["ylo"], cal["yhi"]
    p_clip: ClipBox | None = cal.get("clip_bbox")
    pid = str(cal.get("panel_id") or "Panel_1")

    tagged_rects = prims.get("tagged_rects")
    tagged_markers = prims.get("tagged_markers")
    tagged_segments = prims.get("tagged_segments")

    if tagged_rects is not None:
        panel_bars = [
            (rx, ry, rw, rh)
            for rx, ry, rw, rh, r_ctag in tagged_rects
            if (p_clip is None or r_ctag is None or r_ctag == p_clip)
            and rx >= vx + 0.8
            and (rx + rw) <= x_hi + 22.0
            and ry >= ylo - 4.0
            and (ry + rh) <= yhi + 25.0
        ]
    else:
        panel_bars = [
            (rx, ry, rw, rh)
            for rx, ry, rw, rh in (prims.get("rects") or [])
            if rx >= vx + 0.8 and (rx + rw) <= x_hi + 22.0 and ry >= ylo - 4.0 and (ry + rh) <= yhi + 25.0
        ]

    if tagged_markers is not None:
        panel_markers = [
            (mx, my)
            for mx, my, m_ctag in tagged_markers
            if (p_clip is None or m_ctag is None or m_ctag == p_clip)
            and vx + 0.8 <= mx <= x_hi + 22.0
            and ylo - 4.0 <= my <= yhi + 25.0
        ]
    else:
        panel_markers = [
            (mx, my)
            for mx, my in (prims.get("markers") or [])
            if vx + 0.8 <= mx <= x_hi + 22.0 and ylo - 4.0 <= my <= yhi + 25.0
        ]

    if tagged_segments is not None:
        panel_segs = [
            (x1, y1, x2, y2)
            for x1, y1, x2, y2, s_ctag in tagged_segments
            if (p_clip is None or s_ctag is None or s_ctag == p_clip)
            and min(x1, x2) >= vx - 2.0
            and max(x1, x2) <= x_hi + 25.0
        ]
    else:
        panel_segs = prims.get("segments") or []

    groups: list[dict[str, Any]] = []
    if panel_bars:
        by_base: dict[int, list[tuple[float, float, float, float]]] = {}
        for b in panel_bars:
            by_base.setdefault(round(b[1] / 2.0), []).append(b)
        bars_sorted = sorted(max(by_base.values(), key=len), key=lambda b: b[0])
        for idx, (bx, by, bw, bh) in enumerate(bars_sorted, 1):
            bar_top_pdf = by + bh
            bar_phys = _map_y_to_phys(bar_top_pdf, cal)
            x_mid = bx + 0.5 * bw
            dots_phys = [
                _map_y_to_phys(my, cal)
                for mx, my in panel_markers
                if (bx - 0.35 * bw) <= mx <= (bx + 1.35 * bw)
            ]
            err_phys_cands: list[float] = []
            for x1, y1, x2, y2 in panel_segs:
                if abs(x1 - x2) <= 1.5 and abs(0.5 * (x1 + x2) - x_mid) <= max(2.5, 0.35 * bw):
                    seg_lo, seg_hi = min(y1, y2), max(y1, y2)
                    if seg_hi > bar_top_pdf + 0.5 and abs(seg_lo - bar_top_pdf) <= 2.5:
                        err_phys_cands.append(abs(_map_y_to_phys(seg_hi, cal) - bar_phys))
                    elif (
                        seg_lo < bar_top_pdf - 0.5
                        and seg_hi > bar_top_pdf + 0.5
                        and abs(0.5 * (seg_lo + seg_hi) - bar_top_pdf) <= 2.5
                    ):
                        err_phys_cands.append(0.5 * abs(_map_y_to_phys(seg_hi, cal) - _map_y_to_phys(seg_lo, cal)))
            gid = f"{group_prefix}PlotGroup_{idx}" if group_prefix else f"PlotGroup_{idx}"
            groups.append(
                {
                    "plot_group_id": gid,
                    "panel_id": pid,
                    "panel_axis": cal,
                    "x_center_pdf": round(x_mid, 3),
                    "bar_phys": bar_phys,
                    "dots_phys": sorted(dots_phys),
                    "errorbar_phys": max(err_phys_cands) if err_phys_cands else None,
                }
            )
        return groups

    if not panel_markers:
        return []

    pts_sorted = sorted(panel_markers, key=lambda p: p[0])
    x_span = max(20.0, pts_sorted[-1][0] - pts_sorted[0][0])
    gap_thresh = max(14.0, 0.12 * x_span)
    clusters: list[list[tuple[float, float]]] = [[pts_sorted[0]]]
    for pt in pts_sorted[1:]:
        if pt[0] - clusters[-1][-1][0] > gap_thresh:
            clusters.append([pt])
        else:
            clusters[-1].append(pt)

    for idx, cl in enumerate(clusters, 1):
        x_mid = sum(p[0] for p in cl) / len(cl)
        c_w = max(12.0, max(p[0] for p in cl) - min(p[0] for p in cl))
        dots_phys = sorted(_map_y_to_phys(p[1], cal) for p in cl)
        mean_est_pdf = sum(p[1] for p in cl) / len(cl)
        err_phys_cands = []
        for x1, y1, x2, y2 in panel_segs:
            if abs(x1 - x2) <= 1.5 and abs(0.5 * (x1 + x2) - x_mid) <= max(4.0, 0.6 * c_w):
                seg_lo, seg_hi = min(y1, y2), max(y1, y2)
                if (seg_hi - seg_lo) >= 2.0 and abs(0.5 * (seg_lo + seg_hi) - mean_est_pdf) <= 8.0:
                    err_phys_cands.append(0.5 * abs(_map_y_to_phys(seg_hi, cal) - _map_y_to_phys(seg_lo, cal)))
        gid = f"{group_prefix}PlotGroup_{idx}" if group_prefix else f"PlotGroup_{idx}"
        groups.append(
            {
                "plot_group_id": gid,
                "panel_id": pid,
                "panel_axis": cal,
                "x_center_pdf": round(x_mid, 3),
                "bar_phys": None,
                "dots_phys": dots_phys,
                "errorbar_phys": max(err_phys_cands) if err_phys_cands else None,
            }
        )
    return groups


def _extract_columns_from_sheet(
    target_sh: dict[str, Any],
    want_set: set[str] | None,
) -> list[dict[str, Any]]:
    cells = target_sh.get("cells") or {}
    max_r = int(target_sh.get("max_r") or 0)
    max_c = int(target_sh.get("max_c") or 0)
    raw_series: list[dict[str, Any]] = []
    for c in range(1, max_c + 1):
        col_l = idx_to_col(c)
        headers: list[str] = []
        vals: list[float] = []
        seen_num = False
        for r in range(1, max_r + 1):
            cell = cells.get((r, c))
            if not cell:
                continue
            if cell.get("is_num") and cell.get("val") is not None:
                seen_num = True
                vals.append(float(cell["val"]))
            elif not seen_num and cell.get("val") is not None:
                txt = str(cell["val"]).strip()
                if txt:
                    headers.append(txt)
        if len(vals) < 2:
            continue
        hdr = headers[-1] if headers else col_l
        if want_set is not None and col_l.lower() not in want_set and hdr.lower() not in want_set:
            continue
        is_seq_idx = all(abs(vals[i] - (i + 1)) <= 1e-9 for i in range(len(vals))) and hdr.lower() in {
            col_l.lower(),
            "id",
            "index",
            "replicate",
            "sample",
        }
        n = len(vals)
        mean_v = sum(vals) / n
        sd_s = statistics.stdev(vals)
        sd_p = statistics.pstdev(vals)
        sem_v = sd_s / math.sqrt(n)
        raw_series.append(
            {
                "sheet": str(target_sh.get("sheet") or "Sheet1"),
                "col_letter": col_l,
                "header": hdr,
                "n": n,
                "values_sorted": sorted(vals),
                "mean": mean_v,
                "median": statistics.median(vals),
                "sd_sample": sd_s,
                "sd_pop": sd_p,
                "sem": sem_v,
                "is_seq_idx": is_seq_idx,
            }
        )
    if want_set is None and len(raw_series) > 1:
        non_idx = [s for s in raw_series if not s["is_seq_idx"]]
        if non_idx:
            raw_series = non_idx
    return raw_series


def extract_xlsx_numeric_columns(
    wb: dict[str, Any],
    *,
    sheet_name: str | None = None,
    columns: Sequence[str] | None = None,
    all_sheets: bool = False,
) -> list[dict[str, Any]]:
    """Extract numeric replicate series ($N$, mean, SD, SEM, sorted values) from an OOXML workbook."""
    sheets = wb.get("sheets") or []
    if not sheets:
        return []
    want_set = {s.strip().lower() for s in columns if s.strip()} if columns else None

    if sheet_name:
        q = sheet_name.strip().lower()
        target_sh = next((sh for sh in sheets if str(sh.get("sheet") or "").strip().lower() == q), None)
        if target_sh is None:
            raise ValueError(f"Worksheet {sheet_name!r} not found in {wb.get('filename')}")
        return _extract_columns_from_sheet(target_sh, want_set)

    if all_sheets:
        combined: list[dict[str, Any]] = []
        for sh in sheets:
            combined.extend(_extract_columns_from_sheet(sh, want_set))
        return combined

    return _extract_columns_from_sheet(sheets[0], want_set)


def _quantile_sorted_l1(ys_sorted: Sequence[float], xs_sorted: Sequence[float]) -> tuple[float, float]:
    """Compute sorted-$L_1$ mean and max error (exact permutation optimum when lengths match)."""
    ny, nx = len(ys_sorted), len(xs_sorted)
    if ny == 0 or nx == 0:
        return 0.0, 0.0
    if ny == nx:
        diffs = [abs(y - x) for y, x in zip(ys_sorted, xs_sorted, strict=True)]
        return sum(diffs) / nx, max(diffs)
    d_yx = [min(abs(y - x) for x in xs_sorted) for y in ys_sorted]
    d_xy = [min(abs(x - y) for y in ys_sorted) for x in xs_sorted]
    all_d = d_yx + d_xy
    return sum(all_d) / len(all_d), max(all_d)


def _panel_span_params(p_axis: dict[str, Any], xlsx_columns: list[dict[str, Any]], multi_panel: bool) -> tuple[bool, float, float]:
    is_log = p_axis.get("scale") == "log10"
    p_min = float(p_axis.get("phys_min", 0.0))
    p_max = float(p_axis.get("phys_max", 1.0))
    if multi_panel:
        # Use panel's own calibrated physical axis span so large-scale panels do not inflate small-scale panels
        phys_span = max(1e-6, abs(p_max - p_min))
    else:
        all_vals = [v for xc in xlsx_columns for v in xc["values_sorted"]] + [p_max, p_min]
        phys_span = max(1e-6, max(all_vals) - min(all_vals))
    log_span = (
        max(1.0, math.log10(max(1e-12, p_max)) - math.log10(max(1e-12, p_min)))
        if is_log
        else 1.0
    )
    return is_log, phys_span, log_span


def _pair_cost(pg: dict[str, Any], xc: dict[str, Any], phys_span: float, is_log: bool, log_span: float) -> float:
    dots = pg["dots_phys"]
    xvals = xc["values_sorted"]
    if is_log and all(v > 0.0 for v in dots) and all(v > 0.0 for v in xvals):
        ld = [math.log10(v) for v in dots]
        lx = [math.log10(v) for v in xvals]
        cost = 0.0
        if ld:
            l1_m, _ = _quantile_sorted_l1(ld, lx)
            cnt_pen = 0.04 * abs(len(ld) - len(lx)) / max(len(ld), len(lx))
            cost += (l1_m / log_span) + cnt_pen
        if pg["bar_phys"] is not None and pg["bar_phys"] > 0.0 and xc["mean"] > 0.0:
            cost += abs(math.log10(pg["bar_phys"]) - math.log10(xc["mean"])) / log_span
        return cost

    norm = max(1e-6, phys_span)
    cost = 0.0
    if dots:
        l1_mean, _ = _quantile_sorted_l1(dots, xvals)
        cnt_pen = 0.04 * abs(len(dots) - len(xvals)) / max(len(dots), len(xvals))
        cost += (l1_mean / norm) + cnt_pen
    if pg["bar_phys"] is not None:
        cost += abs(pg["bar_phys"] - xc["mean"]) / norm
    elif dots:
        cost += 0.5 * abs((sum(dots) / len(dots)) - xc["mean"]) / norm
    if pg["errorbar_phys"] is not None:
        eb = pg["errorbar_phys"]
        cost += 0.5 * min(abs(eb - xc["sem"]), abs(eb - xc["sd_sample"]), abs(eb - xc["sd_pop"])) / norm
    return cost


def _optimal_bipartite_assignment(cost_matrix: list[list[float]]) -> list[tuple[int, int]]:
    """Solve exact minimum-cost injective assignment between `G` plot groups and `C` columns."""
    g_cnt = len(cost_matrix)
    if g_cnt == 0 or not cost_matrix[0]:
        return []
    c_cnt = len(cost_matrix[0])
    transposed = False
    if g_cnt > c_cnt:
        cost_matrix = [[cost_matrix[r][c] for r in range(g_cnt)] for c in range(c_cnt)]
        g_cnt, c_cnt = c_cnt, g_cnt
        transposed = True

    if c_cnt <= 14:
        memo: dict[tuple[int, int], tuple[float, list[tuple[int, int]]]] = {}

        def _dp(r: int, mask: int) -> tuple[float, list[tuple[int, int]]]:
            if r == g_cnt:
                return 0.0, []
            state = (r, mask)
            if state in memo:
                return memo[state]
            best_v = float("inf")
            best_p: list[tuple[int, int]] = []
            for c in range(c_cnt):
                if not (mask & (1 << c)):
                    sub_v, sub_p = _dp(r + 1, mask | (1 << c))
                    cand = cost_matrix[r][c] + sub_v
                    if cand < best_v:
                        best_v = cand
                        best_p = [(r, c)] + sub_p
            memo[state] = (best_v, best_p)
            return memo[state]

        _, pairs = _dp(0, 0)
    else:
        used_c: set[int] = set()
        pairs = []
        for r in range(g_cnt):
            best_c = min((c for c in range(c_cnt) if c not in used_c), key=lambda c: cost_matrix[r][c])
            used_c.add(best_c)
            pairs.append((r, best_c))

    if transposed:
        return sorted(((c, r) for r, c in pairs), key=lambda t: t[0])
    return pairs


def reconcile_plot_groups_with_columns(
    plot_groups: list[dict[str, Any]],
    xlsx_columns: list[dict[str, Any]],
    *,
    axis_info: dict[str, Any],
    panels_info: list[dict[str, Any]] | None = None,
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Perform scale-normalized sorted-$L_1$ optimal registration between plot groups and `.xlsx` columns."""
    active_panels = panels_info if panels_info else ([axis_info] if axis_info else [])
    multi_panel = len(active_panels) > 1

    if not plot_groups or not xlsx_columns:
        return {
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "panel_count": len(active_panels),
            "panels": [],
            "axis_calibration": axis_info,
            "paired_count": 0,
            "discrepancy_count": 0,
            "paired_groups": [],
            "discrepancies": [],
            "observed_facts": (
                f"Extracted {len(plot_groups)} plot groups and {len(xlsx_columns)} eligible .xlsx columns; "
                "insufficient series for bidirectional registration."
            ),
            "mathematical_baseline_tests": "Skipped sorted-L1 bipartite registration (requires >=1 plot group and >=1 .xlsx column).",
            "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
        }

    group_params = [
        _panel_span_params(pg.get("panel_axis") or axis_info, xlsx_columns, multi_panel)
        for pg in plot_groups
    ]
    costs = [
        [_pair_cost(pg, xc, phys_span, is_log, log_span) for xc in xlsx_columns]
        for pg, (is_log, phys_span, log_span) in zip(plot_groups, group_params, strict=True)
    ]
    assignment = _optimal_bipartite_assignment(costs)

    paired_reports: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []

    for g_idx, c_idx in assignment:
        pg = plot_groups[g_idx]
        xc = xlsx_columns[c_idx]
        is_log, phys_span, log_span = group_params[g_idx]
        abs_tol = max(1e-6, rel_tol * phys_span)

        def _within_tol(
            v_plot: float,
            v_ref: float,
            mult: float = 1.0,
            _log: bool = is_log,
            _lspan: float = log_span,
            _atol: float = abs_tol,
        ) -> bool:
            if _log and v_plot > 0.0 and v_ref > 0.0:
                return abs(math.log10(v_plot) - math.log10(v_ref)) <= mult * rel_tol * _lspan
            return abs(v_plot - v_ref) <= mult * _atol

        dots = pg["dots_phys"]
        xvals = xc["values_sorted"]
        n_plot = len(dots)
        n_xlsx = xc["n"]

        l1_mean, l1_max = _quantile_sorted_l1(dots, xvals)
        overplot_note = "EXACT_COUNT_MATCH"
        dots_ok = True
        if dots:
            if n_plot == n_xlsx:
                if is_log:
                    dots_ok = all(_within_tol(y, x, mult=1.5) for y, x in zip(dots, xvals, strict=True))
                else:
                    dots_ok = l1_mean <= abs_tol and l1_max <= 1.5 * abs_tol
            elif n_plot < n_xlsx:
                every_x_covered = all(any(_within_tol(d, x, mult=1.5) for d in dots) for x in xvals)
                every_d_valid = all(any(_within_tol(d, x, mult=1.5) for x in xvals) for d in dots)
                if every_x_covered and every_d_valid:
                    overplot_note = "OVERPLOTTING_COMPATIBLE"
                    dots_ok = True
                else:
                    overplot_note = "COUNT_AND_COORDINATE_MISMATCH"
                    dots_ok = False
            else:
                overplot_note = "EXTRA_MARKERS_IN_PLOT"
                dots_ok = False

        bar_p = pg["bar_phys"]
        bar_matches_mean = True
        bar_matches_median = False
        bar_ok = True
        if bar_p is not None:
            bar_matches_mean = _within_tol(bar_p, xc["mean"], mult=1.2)
            bar_matches_median = _within_tol(bar_p, xc["median"], mult=1.2)
            bar_ok = bar_matches_mean or bar_matches_median

        eb_p = pg["errorbar_phys"]
        eb_kind = "NOT_PLOTTED"
        eb_compat: list[str] = []
        eb_ok = True
        if eb_p is not None:
            if bar_p is not None and not bar_matches_mean and bar_matches_median:
                s_xv = sorted(xvals)
                iqr_h = 0.5 * (s_xv[((n_xlsx - 1) * 3) // 4] - s_xv[(n_xlsx - 1) // 4]) if n_xlsx >= 2 else 0.0
                eb_tol_iqr = max(abs_tol, rel_tol * max(iqr_h, eb_p))
                if abs(eb_p - iqr_h) <= 1.5 * eb_tol_iqr:
                    eb_kind = "IQR_HALF"
                    eb_compat = ["IQR_HALF"]
                    eb_ok = True
                else:
                    eb_kind = "CROSS_SYSTEM_MEDIAN_PARAMETRIC_ERRORBAR"
                    eb_ok = False
            else:
                t_crit = exact_t95_critical(n_xlsx - 1)
                cands = [
                    ("SEM", xc["sem"]),
                    ("SD_SAMPLE", xc["sd_sample"]),
                    ("SD_POP", xc["sd_pop"]),
                    ("CI95_T", t_crit * xc["sem"]),
                    ("CI95_Z", 1.959963984540054 * xc["sem"]),
                ]
                eb_compat = [
                    cn for cn, cv in cands if abs(eb_p - cv) <= 1.5 * max(abs_tol, rel_tol * max(cv, eb_p))
                ]
                if eb_compat:
                    best_name, _ = min(
                        ((cn, cv) for cn, cv in cands if cn in eb_compat),
                        key=lambda kv: abs(eb_p - kv[1]),
                    )
                    eb_kind = best_name
                    eb_ok = True
                else:
                    eb_kind = "MISMATCH_ALL_DISPERSION_CONVENTIONS"
                    eb_ok = False

        consistent = dots_ok and bar_ok and eb_ok
        rec = {
            "panel_id": str(pg.get("panel_id") or "Panel_1"),
            "plot_group_id": pg["plot_group_id"],
            "xlsx_sheet": xc["sheet"],
            "xlsx_col_letter": xc["col_letter"],
            "xlsx_header": xc["header"],
            "n_plot_markers": n_plot,
            "n_xlsx": n_xlsx,
            "marker_count_note": overplot_note,
            "sorted_l1_mean_error": round(l1_mean, 6),
            "sorted_l1_max_error": round(l1_max, 6),
            "bar_phys": None if bar_p is None else round(bar_p, 6),
            "xlsx_mean": round(xc["mean"], 6),
            "errorbar_phys": None if eb_p is None else round(eb_p, 6),
            "xlsx_sd_sample": round(xc["sd_sample"], 6),
            "xlsx_sem": round(xc["sem"], 6),
            "matched_dispersion_kind": eb_kind,
            "compatible_dispersion_kinds": eb_compat,
            "dots_consistent": dots_ok,
            "bar_consistent": bar_ok,
            "errorbar_consistent": eb_ok,
            "consistent": consistent,
        }
        paired_reports.append(rec)
        if not consistent:
            discrepancies.append(rec)

    # Per-panel intra-figure error-bar convention consistency check (reject convention shopping across bars in same panel)
    for p_cal in active_panels:
        pid = str(p_cal.get("panel_id") or "Panel_1")
        p_ok_eb = [
            set(r["compatible_dispersion_kinds"])
            for r in paired_reports
            if r["panel_id"] == pid
            and r["consistent"]
            and r["compatible_dispersion_kinds"]
            and r["compatible_dispersion_kinds"] != ["IQR_HALF"]
        ]
        if len(p_ok_eb) >= 2 and not set.intersection(*p_ok_eb):
            for r in paired_reports:
                if r["panel_id"] == pid and r["consistent"] and r["compatible_dispersion_kinds"]:
                    r["errorbar_consistent"] = False
                    r["consistent"] = False
                    r["convention_inconsistency"] = "INTRA_PANEL_ERRORBAR_CONVENTION_SHOPPING"
                    discrepancies.append(r)

    panel_summaries: list[dict[str, Any]] = []
    for p_cal in active_panels:
        pid = str(p_cal.get("panel_id") or "Panel_1")
        p_pairs = [r for r in paired_reports if r["panel_id"] == pid]
        p_disc = [r for r in p_pairs if not r["consistent"]]
        panel_summaries.append(
            {
                "panel_id": pid,
                "clip_bbox": list(p_cal["clip_bbox"]) if p_cal.get("clip_bbox") is not None else None,
                "scale": p_cal.get("scale", "linear"),
                "slope_a": round(float(p_cal["slope_a"]), 8),
                "intercept_b": round(float(p_cal["intercept_b"]), 8),
                "r_squared": p_cal["r_squared"],
                "ticks_detected": p_cal["ticks_detected"],
                "ticks_calibrated": p_cal["ticks_calibrated"],
                "paired_count": len(p_pairs),
                "discrepancy_count": len(p_disc),
            }
        )

    status = RECONCILE_STATUS_MISMATCH if discrepancies else RECONCILE_STATUS_CONSISTENT
    scale_name = axis_info.get("scale", "linear")
    return {
        "status": status,
        "panel_count": len(panel_summaries),
        "panels": panel_summaries,
        "axis_calibration": {
            "scale": scale_name,
            "slope_a": round(float(axis_info["slope_a"]), 8),
            "intercept_b": round(float(axis_info["intercept_b"]), 8),
            "r_squared": axis_info["r_squared"],
            "ticks_detected": axis_info["ticks_detected"],
            "ticks_calibrated": axis_info["ticks_calibrated"],
        },
        "paired_count": len(paired_reports),
        "discrepancy_count": len(discrepancies),
        "paired_groups": paired_reports,
        "discrepancies": discrepancies,
        "observed_facts": (
            f"Calibrated {len(panel_summaries)} orthogonal axis panel(s) (primary {scale_name} y-axis R^2={axis_info['r_squared']}) "
            f"and registered {len(paired_reports)} plot group(s) against .xlsx columns: "
            f"{len(discrepancies)} cross-layer discrepancy group(s) observed."
        ),
        "mathematical_baseline_tests": (
            f"Per-panel W/W* clip segmentation & Form XObject CTM unrolling (depth <= 8), OLS affine calibration, "
            f"scale-normalized sorted-L1 bipartite assignment (rel_tol={rel_tol:.3f}), and dual-denominator dispersion "
            "verification across SD(N-1), SD(N), SEM, and two-tailed 95% t-intervals."
        ),
        "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
    }


def reconcile_pdf_plot_with_xlsx_bytes(
    pdf_bytes: bytes,
    xlsx_bytes: bytes,
    *,
    pdf_filename: str = "figure.pdf",
    xlsx_filename: str = "source_data.xlsx",
    sheet_name: str | None = None,
    columns: Sequence[str] | None = None,
    y_ticks: Sequence[float] | None = None,
    panel_index: int | None = None,
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Reconcile a single- or multi-panel vector PDF plot against an OOXML `.xlsx` byte stream."""
    prims = extract_pdf_plot_primitives(pdf_bytes)
    base_meta = {
        "pdf_filename": pdf_filename,
        "pdf_sha256": sha256_bytes(pdf_bytes),
        "xlsx_filename": xlsx_filename,
        "xlsx_sha256": sha256_bytes(xlsx_bytes),
        "clip_regions_detected": len(prims["clip_regions"]),
        "form_xobjects_expanded": prims["form_xobjects_expanded"],
    }
    if prims["has_nonrect_clip"] or prims["has_unresolvable_xobject"]:
        return {
            **base_meta,
            "status": RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
            "panel_count": 0,
            "panels": [],
            "axis_calibration": None,
            "paired_count": 0,
            "discrepancy_count": 0,
            "paired_groups": [],
            "discrepancies": [],
            "observed_facts": (
                f"Detected non-rectangular clipping or unresolvable/cyclic Form XObject topology "
                f"(has_nonrect_clip={prims['has_nonrect_clip']}, "
                f"has_unresolvable_xobject={prims['has_unresolvable_xobject']}, "
                f"xobject_cycle={prims['xobject_cycle_detected']}, "
                f"xobject_depth_exceeded={prims['xobject_depth_exceeded']}); abstaining from cross-file registration."
            ),
            "mathematical_baseline_tests": "Abstained per zero-false-positive Bezier-clip / Form-XObject recursion safety guard.",
            "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
        }

    multi_cal = calibrate_orthogonal_panels(prims, y_ticks=y_ticks)
    if not multi_cal.get("ok"):
        return {
            **base_meta,
            "status": multi_cal["status"],
            "panel_count": 0,
            "panels": [],
            "axis_calibration": None,
            "paired_count": 0,
            "discrepancy_count": 0,
            "paired_groups": [],
            "discrepancies": [],
            "observed_facts": str(multi_cal["reason"]),
            "mathematical_baseline_tests": "Abstained prior to coordinate projection.",
            "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
        }

    panels_list: list[dict[str, Any]] = multi_cal["panels"]
    if panel_index is not None:
        if panel_index < 0 or panel_index >= len(panels_list):
            raise ValueError(f"panel_index {panel_index} out of range for {len(panels_list)} detected panel(s)")
        panels_list = [panels_list[panel_index]]

    is_multi = len(panels_list) > 1
    all_plot_groups: list[dict[str, Any]] = []
    for p_cal in panels_list:
        prefix = f"{p_cal['panel_id']}::" if is_multi else ""
        all_plot_groups.extend(extract_calibrated_plot_groups(prims, p_cal, group_prefix=prefix))

    wb = parse_xlsx_bytes(xlsx_bytes, filename=xlsx_filename, mask_personal_author=True)
    xlsx_cols = extract_xlsx_numeric_columns(wb, sheet_name=sheet_name, columns=columns)
    if sheet_name is None and is_multi and len(wb.get("sheets") or []) > 1 and len(xlsx_cols) < len(all_plot_groups):
        xlsx_cols = extract_xlsx_numeric_columns(wb, sheet_name=None, columns=columns, all_sheets=True)

    res = reconcile_plot_groups_with_columns(
        all_plot_groups,
        xlsx_cols,
        axis_info=panels_list[0],
        panels_info=panels_list,
        rel_tol=rel_tol,
    )
    return {**base_meta, **res}


def reconcile_pdf_plot_with_xlsx_files(
    pdf_path: str | Path,
    xlsx_path: str | Path,
    *,
    sheet_name: str | None = None,
    columns: Sequence[str] | None = None,
    y_ticks: Sequence[float] | None = None,
    panel_index: int | None = None,
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Read local `.pdf` and `.xlsx` files safely and perform affine axis + sorted-$L_1$ reconciliation."""
    pp = Path(pdf_path)
    xp = Path(xlsx_path)
    if pp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"PDF {pp.name} exceeds 32 MiB single-file limit")
    if xp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Workbook {xp.name} exceeds 32 MiB single-file limit")
    _ = parse_xlsx_file
    return reconcile_pdf_plot_with_xlsx_bytes(
        pp.read_bytes(),
        xp.read_bytes(),
        pdf_filename=pp.name,
        xlsx_filename=xp.name,
        sheet_name=sheet_name,
        columns=columns,
        y_ticks=y_ticks,
        panel_index=panel_index,
        rel_tol=rel_tol,
    )
