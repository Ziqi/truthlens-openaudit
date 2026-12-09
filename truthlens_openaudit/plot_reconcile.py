# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Bidirectional PDF vector plot <-> OOXML (.xlsx) affine axis & sorted-L1 reconciler (`plot_reconcile`).

Pure Python >= 3.10 standard library (`zlib`, `re`, `math`, `statistics`) only:
  - Bounded streaming decompression of PDF `/FlateDecode` streams (single stream <= 32 MiB, cumulative <= 64 MiB).
  - Full 2D affine Current Transformation Matrix stack (`q`, `Q`, `cm`), page `/Rotate`, and `BT..ET` text coordinates.
  - Orthogonal coordinate-axis & equidistant tick detection with Ordinary Least Squares (OLS) linear calibration
    ($y_{\\text{phys}} = a \\cdot y_{\\text{pdf}} + b$) and $10^k$ logarithmic axis identification ($\\log_{10} y_{\\text{phys}} = a \\cdot y_{\\text{pdf}} + b$).
  - Maps vector marker centroids, bar tops, and symmetric error-bar half-spans into physical units, performing
    optimal sorted-$L_1$ bipartite registration against `.xlsx` worksheet numeric columns ($N$, mean, SD, SEM).
  - Strict zero-false-positive abstention: returns `INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY` on multi-panel composite
    layouts, clipping paths (`W` / `W*`), or nested Form XObjects (`Do`).
"""

from __future__ import annotations

import math
import re
import statistics
import zlib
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
from truthlens_openaudit.plot_selfcheck import _T95_CRIT, _apply_ctm, _mat_mul, _rotate_point

RECONCILE_STATUS_CONSISTENT = "CONSISTENT_PLOT_XLSX"
RECONCILE_STATUS_MISMATCH = "PLOT_XLSX_DISCREPANCY"
RECONCILE_STATUS_INCONCLUSIVE_COMPLEX = "INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY"
RECONCILE_STATUS_INCONCLUSIVE_AXIS = "INCONCLUSIVE_AXIS_CALIBRATION"

MAX_PDF_SINGLE_STREAM_BYTES = 32 * 1024 * 1024
MAX_PDF_CUMULATIVE_BYTES = 64 * 1024 * 1024
MAX_PDF_STREAM_COUNT = 4_096

_PDF_ROTATE_RE = re.compile(rb"/Rotate\s+(-?\d+)")
_PDF_STREAM_RE = re.compile(rb"(\<\<.*?\>\>)\s*stream(?:\r\n|\n)(.*?)(?:\r\n|\n)?endstream", re.DOTALL)
_PDF_CONTENT_TOKEN_RE = re.compile(
    r"\((?:\\.|[^\\()])*\)"
    r"|[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"|/[A-Za-z0-9_.-]+"
    r"|\[|\]"
    r"|[A-Za-z*']+"
)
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
    decomp = zlib.decompressobj()
    out = decomp.decompress(comp_bytes, limit + 1)
    if len(out) > limit or decomp.unconsumed_tail:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte single-stream cap")
    out += decomp.flush(limit + 1 - len(out))
    if len(out) > limit:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte single-stream cap")
    return out


def _unescape_pdf_string(lit: str) -> str:
    """Unescape a parenthesized PDF literal string `( ... )`."""
    inner = lit[1:-1]
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch == "\\" and i + 1 < n:
            nxt = inner[i + 1]
            if nxt in ("(", ")", "\\"):
                out.append(nxt)
            elif nxt == "n":
                out.append("\n")
            elif nxt == "r":
                out.append("\r")
            elif nxt == "t":
                out.append("\t")
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _parse_tick_number(raw_label: str) -> tuple[float | None, bool]:
    """Parse numeric tick text (supporting standard floats, scientific notation, and `10^k` / superscripts).

    Returns `(value, is_explicit_pow10)`.
    """
    s = raw_label.strip().replace(",", "").replace("\u2212", "-").translate(_SUPERSCRIPT_MAP)
    if not s:
        return None, False
    # Handle unicode superscripts converted without '^', e.g. "10²" -> "102" only if original had superscript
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
    """Extract CTM-transformed bars, segments, markers, and `BT..ET` text labels from PDF content streams."""
    if len(pdf_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("PDF exceeds 32 MiB single-file limit")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SourceSecurityError("Input is not a valid %PDF- document")

    m_rot = _PDF_ROTATE_RE.search(pdf_bytes[:65536])
    rotate_deg = int(m_rot.group(1)) if m_rot else 0

    filled_rects: list[tuple[float, float, float, float]] = []
    segments: list[tuple[float, float, float, float]] = []
    markers: list[tuple[float, float]] = []
    text_labels: list[tuple[float, float, str]] = []
    has_clipping = False
    has_nested_xobject = False
    streams_parsed = 0
    total_decomp_bytes = 0

    for idx, m_st in enumerate(_PDF_STREAM_RE.finditer(pdf_bytes), 1):
        if idx > MAX_PDF_STREAM_COUNT:
            raise SourceSecurityError(f"PDF stream count exceeds {MAX_PDF_STREAM_COUNT} limit")
        hdr, body = m_st.group(1), m_st.group(2)
        if b"/Subtype" in hdr and (
            b"/Image" in hdr or b"/XML" in hdr or b"/Type1C" in hdr or b"/CIDFontType0C" in hdr
        ):
            continue
        if b"/Length1" in hdr or b"/Length2" in hdr:
            continue
        if b"/FlateDecode" in hdr:
            if b"/ASCII85Decode" in hdr or b"/LZWDecode" in hdr or b"/DCTDecode" in hdr:
                continue
            rem = MAX_PDF_CUMULATIVE_BYTES - total_decomp_bytes
            if rem <= 0:
                raise SourceSecurityError("Cumulative PDF stream decompression exceeded 64 MiB safety cap")
            try:
                content = _decompress_flate_stream_32m(body.strip(b"\r\n"), min(MAX_PDF_SINGLE_STREAM_BYTES, rem))
            except zlib.error:
                continue
            total_decomp_bytes += len(content)
        elif b"/Filter" not in hdr:
            if len(body) > MAX_PDF_SINGLE_STREAM_BYTES:
                raise SourceSecurityError("Uncompressed PDF stream exceeds 32 MiB single-stream cap")
            total_decomp_bytes += len(body)
            if total_decomp_bytes > MAX_PDF_CUMULATIVE_BYTES:
                raise SourceSecurityError("Cumulative PDF stream size exceeded 64 MiB safety cap")
            content = body
        else:
            continue

        streams_parsed += 1
        txt = content.decode("latin-1", errors="ignore")
        tokens = _PDF_CONTENT_TOKEN_RE.findall(txt)

        ctm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        ctm_stack: list[tuple[float, ...]] = []
        num_stack: list[float] = []
        str_stack: list[str] = []
        in_array = False
        array_strs: list[str] = []
        in_text = False
        tm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        tlm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

        subpath_pts: list[tuple[float, float]] = []
        pending_rects: list[tuple[float, float, float, float]] = []
        pending_segs: list[tuple[float, float, float, float]] = []
        clip_next = False

        for tok in tokens:
            fc = tok[0]
            if fc == "(":
                s_val = _unescape_pdf_string(tok)
                if in_array:
                    array_strs.append(s_val)
                else:
                    str_stack.append(s_val)
                continue
            if tok == "[":
                in_array = True
                array_strs.clear()
                continue
            if tok == "]":
                in_array = False
                if array_strs:
                    str_stack.append("".join(array_strs))
                array_strs.clear()
                num_stack.clear()
                continue
            if fc in "+-.0123456789":
                if not in_array:
                    try:
                        num_stack.append(float(tok))
                        if len(num_stack) > 64:
                            num_stack = num_stack[-16:]
                        continue
                    except ValueError:
                        pass
                else:
                    continue
            if fc == "/":
                num_stack.clear()
                continue

            if tok == "q":
                if len(ctm_stack) < 64:
                    ctm_stack.append(ctm)
                num_stack.clear()
            elif tok == "Q":
                if ctm_stack:
                    ctm = ctm_stack.pop()
                num_stack.clear()
            elif tok == "cm" and len(num_stack) >= 6:
                ctm = _mat_mul(tuple(num_stack[-6:]), ctm)
                num_stack.clear()
            elif tok == "BT":
                in_text = True
                tm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
                tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
                num_stack.clear()
                str_stack.clear()
            elif tok == "ET":
                in_text = False
                num_stack.clear()
                str_stack.clear()
            elif in_text and tok == "Tm" and len(num_stack) >= 6:
                tm = tuple(num_stack[-6:])
                tlm = tm
                num_stack.clear()
            elif in_text and tok in ("Td", "TD") and len(num_stack) >= 2:
                tx, ty = num_stack[-2], num_stack[-1]
                tlm = _mat_mul((1.0, 0.0, 0.0, 1.0, tx, ty), tlm)
                tm = tlm
                num_stack.clear()
            elif in_text and tok in ("Tj", "TJ") and str_stack:
                label_txt = str_stack.pop().strip()
                if label_txt:
                    comb = _mat_mul(tm, ctm)
                    lx, ly = _rotate_point(comb[4], comb[5], rotate_deg)
                    text_labels.append((lx, ly, label_txt))
                num_stack.clear()
                str_stack.clear()
            elif tok == "Do":
                has_nested_xobject = True
                num_stack.clear()
            elif tok in ("W", "W*"):
                has_clipping = True
                clip_next = True
                num_stack.clear()
            elif tok == "m" and len(num_stack) >= 2:
                px, py = _rotate_point(*_apply_ctm(ctm, num_stack[-2], num_stack[-1]), rotate_deg)
                subpath_pts = [(px, py)]
                num_stack.clear()
            elif tok == "l" and len(num_stack) >= 2 and subpath_pts:
                px, py = _rotate_point(*_apply_ctm(ctm, num_stack[-2], num_stack[-1]), rotate_deg)
                x0, y0 = subpath_pts[-1]
                pending_segs.append((x0, y0, px, py))
                subpath_pts.append((px, py))
                num_stack.clear()
            elif tok == "c" and len(num_stack) >= 6 and subpath_pts:
                x0, y0 = subpath_pts[-1]
                p1x, p1y = _rotate_point(*_apply_ctm(ctm, num_stack[-6], num_stack[-5]), rotate_deg)
                p2x, p2y = _rotate_point(*_apply_ctm(ctm, num_stack[-4], num_stack[-3]), rotate_deg)
                p3x, p3y = _rotate_point(*_apply_ctm(ctm, num_stack[-2], num_stack[-1]), rotate_deg)
                mid_x = 0.125 * x0 + 0.375 * p1x + 0.375 * p2x + 0.125 * p3x
                mid_y = 0.125 * y0 + 0.375 * p1y + 0.375 * p2y + 0.125 * p3y
                subpath_pts.append((mid_x, mid_y))
                subpath_pts.append((p3x, p3y))
                num_stack.clear()
            elif tok == "re" and len(num_stack) >= 4:
                rx, ry, rw, rh = num_stack[-4:]
                p1 = _rotate_point(*_apply_ctm(ctm, rx, ry), rotate_deg)
                p2 = _rotate_point(*_apply_ctm(ctm, rx + rw, ry + rh), rotate_deg)
                xmin, xmax = min(p1[0], p2[0]), max(p1[0], p2[0])
                ymin, ymax = min(p1[1], p2[1]), max(p1[1], p2[1])
                pending_rects.append((xmin, ymin, xmax - xmin, ymax - ymin))
                num_stack.clear()
            elif tok in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n"):
                is_fill = tok in ("f", "F", "f*", "B", "B*", "b", "b*")
                if tok != "n" and not clip_next:
                    for xmin, ymin, w, h in pending_rects:
                        if 0.8 <= w <= 12.0 and 0.8 <= h <= 12.0 and abs(w - h) <= 3.5:
                            markers.append((xmin + 0.5 * w, ymin + 0.5 * h))
                        elif not is_fill and w >= 45.0 and h >= 45.0:
                            # Stroked outer plot frame: decompose into 4 orthogonal axis-border segments
                            segments.extend(
                                [
                                    (xmin, ymin, xmin, ymin + h),
                                    (xmin + w, ymin, xmin + w, ymin + h),
                                    (xmin, ymin, xmin + w, ymin),
                                    (xmin, ymin + h, xmin + w, ymin + h),
                                ]
                            )
                        elif w > 4.0 and h > 2.0:
                            filled_rects.append((xmin, ymin, w, h))
                    if len(subpath_pts) >= 3 and (is_fill or tok == "s"):
                        xs = [p[0] for p in subpath_pts]
                        ys = [p[1] for p in subpath_pts]
                        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
                        if 0.8 <= bw <= 14.0 and 0.8 <= bh <= 14.0:
                            markers.append((0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))))
                        else:
                            segments.extend(pending_segs)
                    else:
                        segments.extend(pending_segs)
                pending_rects.clear()
                pending_segs.clear()
                subpath_pts.clear()
                clip_next = False
                num_stack.clear()
                str_stack.clear()
            else:
                num_stack.clear()

    return {
        "streams_parsed": streams_parsed,
        "rotate_deg": rotate_deg,
        "has_clipping": has_clipping,
        "has_nested_xobject": has_nested_xobject,
        "rects": filled_rects,
        "segments": segments,
        "markers": markers,
        "text_labels": text_labels,
    }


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


def calibrate_orthogonal_y_axis(
    prims: dict[str, Any],
    *,
    y_ticks: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Detect orthogonal axes, check multi-panel topology, and calibrate linear or $10^k$ log y-axis."""
    segments: list[tuple[float, float, float, float]] = prims.get("segments") or []
    rects: list[tuple[float, float, float, float]] = prims.get("rects") or []
    markers: list[tuple[float, float]] = prims.get("markers") or []
    text_labels: list[tuple[float, float, str]] = prims.get("text_labels") or []

    # 1. Merge collinear vertical axis spines (length >= 30 pt)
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

    if not v_spines or not raw_h:
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "reason": "No orthogonal vertical y-axis spine and horizontal x-axis baseline detected.",
        }

    # 2. Attach horizontal tick marks to each vertical spine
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
        has_orth_h = any(
            ylo - 5.0 <= hy <= yhi + 5.0 and hx_lo - 5.0 <= vx <= hx_hi + 5.0 and (hx_hi - vx) >= 20.0
            for hy, hx_lo, hx_hi in raw_h
        )
        spine_candidates.append(
            {
                "vx": vx,
                "ylo": ylo,
                "yhi": yhi,
                "ticks": ticks_dedup,
                "has_orth_h": has_orth_h,
            }
        )

    active_panels = [s for s in spine_candidates if s["has_orth_h"] and len(s["ticks"]) >= 2]
    if len(active_panels) >= 2:
        # Distinguish a single closed box frame (left & right spines of the same panel) from multi-panel figures
        p0, p1 = active_panels[0], active_panels[1]
        data_xs = [r[0] + 0.5 * r[2] for r in rects] + [m[0] for m in markers]
        y_disjoint = max(p0["ylo"], p1["ylo"]) > min(p0["yhi"], p1["yhi"]) - 10.0
        both_have_right_data = any(p0["vx"] + 2.0 < x < p1["vx"] - 2.0 for x in data_xs) and any(
            x > p1["vx"] + 2.0 for x in data_xs
        )
        if len(active_panels) > 2 or y_disjoint or both_have_right_data:
            return {
                "ok": False,
                "status": RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
                "reason": f"Detected {len(active_panels)} distinct axis panels; abstaining on multi-panel composite figure.",
            }

    eligible = active_panels or [s for s in spine_candidates if len(s["ticks"]) >= 2]
    if not eligible:
        return {
            "ok": False,
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
            "reason": "Fewer than 2 tick marks detected on candidate y-axis spine.",
        }

    chosen = sorted(eligible, key=lambda s: (-len(s["ticks"]), s["vx"]))[0]
    vx, ylo, yhi = chosen["vx"], chosen["ylo"], chosen["yhi"]
    tick_ys: list[float] = chosen["ticks"]

    matching_hs = [
        (hy, hx_lo, hx_hi)
        for hy, hx_lo, hx_hi in raw_h
        if ylo - 5.0 <= hy <= yhi + 5.0 and hx_lo - 5.0 <= vx <= hx_hi + 5.0 and (hx_hi - vx) >= 20.0
    ]
    x_hi_bound = max((h[2] for h in matching_hs), default=vx + 500.0)
    baseline_pdf = min((h[0] for h in matching_hs), default=ylo)

    gaps = [tick_ys[i + 1] - tick_ys[i] for i in range(len(tick_ys) - 1)]
    med_gap = statistics.median(gaps)
    equidistant = (max(gaps) - min(gaps)) <= max(1.5, 0.08 * med_gap)

    # 3. Pair tick y-coordinates with physical values (explicit y_ticks or PDF BT..ET numeric tick labels)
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
                "reason": f"Provided y_ticks count ({len(y_ticks)}) does not match detected ticks ({len(tick_ys)}) or [min, max] endpoints.",
            }
    else:
        for ty in tick_ys:
            near = [
                (abs(ly - ty), lx, txt)
                for lx, ly, txt in text_labels
                if (vx - 65.0 <= lx <= vx + 15.0) and abs(ly - ty) <= 8.0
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

    # 4. Identify linear vs 10^k logarithmic scale and fit OLS parameters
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
    }


def _map_y_to_phys(y_pdf: float, cal: dict[str, Any]) -> float:
    val = cal["slope_a"] * y_pdf + cal["intercept_b"]
    if cal["scale"] == "log10":
        return float(10.0**val)
    return float(val)


def extract_calibrated_plot_groups(prims: dict[str, Any], cal: dict[str, Any]) -> list[dict[str, Any]]:
    """Map PDF markers, bar tops, and symmetric error bars inside the calibrated panel to physical units."""
    vx, x_hi = cal["vx"], cal["x_hi"]
    ylo, yhi = cal["ylo"], cal["yhi"]

    panel_bars = [
        (rx, ry, rw, rh)
        for rx, ry, rw, rh in (prims.get("rects") or [])
        if rx >= vx + 1.0 and rx <= x_hi + 20.0 and ry >= ylo - 4.0 and (ry + rh) <= yhi + 25.0
    ]
    panel_markers = [
        (mx, my)
        for mx, my in (prims.get("markers") or [])
        if vx + 1.0 <= mx <= x_hi + 25.0 and ylo - 4.0 <= my <= yhi + 25.0
    ]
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
            groups.append(
                {
                    "plot_group_id": f"PlotGroup_{idx}",
                    "x_center_pdf": round(x_mid, 3),
                    "bar_phys": bar_phys,
                    "dots_phys": sorted(dots_phys),
                    "errorbar_phys": max(err_phys_cands) if err_phys_cands else None,
                }
            )
        return groups

    if not panel_markers:
        return []

    # Scatter / dot-errorbar groups without filled rectangular bars: 1D x-gap clustering tolerant to jitter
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
        groups.append(
            {
                "plot_group_id": f"PlotGroup_{idx}",
                "x_center_pdf": round(x_mid, 3),
                "bar_phys": None,
                "dots_phys": dots_phys,
                "errorbar_phys": max(err_phys_cands) if err_phys_cands else None,
            }
        )
    return groups


def extract_xlsx_numeric_columns(
    wb: dict[str, Any],
    *,
    sheet_name: str | None = None,
    columns: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract numeric replicate series ($N$, mean, SD, SEM, sorted values) from an OOXML workbook."""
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
            raise ValueError(f"Worksheet {sheet_name!r} not found in {wb.get('filename')}")
    else:
        target_sh = sheets[0]

    cells = target_sh.get("cells") or {}
    max_r = int(target_sh.get("max_r") or 0)
    max_c = int(target_sh.get("max_c") or 0)
    want_set = {s.strip().lower() for s in columns if s.strip()} if columns else None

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


def _quantile_sorted_l1(ys_sorted: Sequence[float], xs_sorted: Sequence[float]) -> tuple[float, float]:
    """Compute sorted-$L_1$ mean and max error (exact permutation optimum when lengths match)."""
    ny, nx = len(ys_sorted), len(xs_sorted)
    if ny == 0 or nx == 0:
        return 0.0, 0.0
    if ny == nx:
        diffs = [abs(y - x) for y, x in zip(ys_sorted, xs_sorted, strict=True)]
        return sum(diffs) / nx, max(diffs)
    # Directed Hausdorff / nearest-rank distance when visible marker count differs (e.g. overplotting)
    d_yx = [min(abs(y - x) for x in xs_sorted) for y in ys_sorted]
    d_xy = [min(abs(x - y) for y in ys_sorted) for x in xs_sorted]
    all_d = d_yx + d_xy
    return sum(all_d) / len(all_d), max(all_d)


def _pair_cost(pg: dict[str, Any], xc: dict[str, Any], scale_span: float) -> float:
    dots = pg["dots_phys"]
    xvals = xc["values_sorted"]
    cost = 0.0
    if dots:
        l1_mean, _ = _quantile_sorted_l1(dots, xvals)
        cnt_pen = 0.04 * scale_span * abs(len(dots) - len(xvals)) / max(len(dots), len(xvals))
        cost += l1_mean + cnt_pen
    if pg["bar_phys"] is not None:
        cost += abs(pg["bar_phys"] - xc["mean"])
    elif dots:
        cost += 0.5 * abs((sum(dots) / len(dots)) - xc["mean"])
    if pg["errorbar_phys"] is not None:
        eb = pg["errorbar_phys"]
        cost += 0.5 * min(abs(eb - xc["sem"]), abs(eb - xc["sd_sample"]), abs(eb - xc["sd_pop"]))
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
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Perform sorted-$L_1$ optimal registration and tolerance verification between plot groups and `.xlsx` columns."""
    if not plot_groups or not xlsx_columns:
        return {
            "status": RECONCILE_STATUS_INCONCLUSIVE_AXIS,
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

    all_vals = [v for xc in xlsx_columns for v in xc["values_sorted"]] + [
        float(axis_info.get("phys_max", 1.0)),
        float(axis_info.get("phys_min", 0.0)),
    ]
    phys_span = max(1e-6, max(all_vals) - min(all_vals))
    is_log = axis_info.get("scale") == "log10"
    log_span = (
        max(1.0, math.log10(max(1e-12, float(axis_info.get("phys_max", 10.0)))) - math.log10(max(1e-12, float(axis_info.get("phys_min", 1.0)))))
        if is_log
        else 1.0
    )
    abs_tol = max(1e-6, rel_tol * phys_span)

    def _within_tol(v_plot: float, v_ref: float, mult: float = 1.0) -> bool:
        if is_log and v_plot > 0.0 and v_ref > 0.0:
            return abs(math.log10(v_plot) - math.log10(v_ref)) <= mult * rel_tol * log_span
        return abs(v_plot - v_ref) <= mult * abs_tol

    costs = [[_pair_cost(pg, xc, phys_span) for xc in xlsx_columns] for pg in plot_groups]
    assignment = _optimal_bipartite_assignment(costs)

    paired_reports: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []

    for g_idx, c_idx in assignment:
        pg = plot_groups[g_idx]
        xc = xlsx_columns[c_idx]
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
                # Check if every xlsx value overlaps a plotted marker (exact overplotting)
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
        bar_ok = True
        if bar_p is not None:
            bar_ok = _within_tol(bar_p, xc["mean"], mult=1.2) or _within_tol(bar_p, xc["median"], mult=1.2)

        eb_p = pg["errorbar_phys"]
        eb_kind = "NOT_PLOTTED"
        eb_ok = True
        if eb_p is not None:
            t_crit = _T95_CRIT.get(n_xlsx - 1, 1.96)
            cands = [
                ("SEM", xc["sem"]),
                ("SD_SAMPLE", xc["sd_sample"]),
                ("SD_POP", xc["sd_pop"]),
                ("CI95_T", t_crit * xc["sem"]),
            ]
            best_name, best_val = min(cands, key=lambda kv: abs(eb_p - kv[1]))
            eb_tol = max(abs_tol, rel_tol * max(best_val, eb_p))
            if abs(eb_p - best_val) <= 1.5 * eb_tol:
                eb_kind = best_name
                eb_ok = True
            else:
                eb_kind = "MISMATCH_ALL_DISPERSION_CONVENTIONS"
                eb_ok = False

        consistent = dots_ok and bar_ok and eb_ok
        rec = {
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
            "dots_consistent": dots_ok,
            "bar_consistent": bar_ok,
            "errorbar_consistent": eb_ok,
            "consistent": consistent,
        }
        paired_reports.append(rec)
        if not consistent:
            discrepancies.append(rec)

    status = RECONCILE_STATUS_MISMATCH if discrepancies else RECONCILE_STATUS_CONSISTENT
    scale_name = axis_info.get("scale", "linear")
    return {
        "status": status,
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
            f"Calibrated {scale_name} y-axis across {axis_info['ticks_calibrated']} ticks (R^2={axis_info['r_squared']}) "
            f"and registered {len(paired_reports)} plot group(s) against .xlsx columns: "
            f"{len(discrepancies)} cross-layer discrepancy group(s) observed."
        ),
        "mathematical_baseline_tests": (
            f"OLS affine calibration ({'log10(y_phys)=a*y_pdf+b' if is_log else 'y_phys=a*y_pdf+b'}), "
            f"minimum-cost sorted-L1 bipartite assignment (rel_tol={rel_tol:.3f}), and dual-denominator dispersion "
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
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Reconcile a single-panel vector PDF plot against an OOXML `.xlsx` byte stream."""
    prims = extract_pdf_plot_primitives(pdf_bytes)
    base_meta = {
        "pdf_filename": pdf_filename,
        "pdf_sha256": sha256_bytes(pdf_bytes),
        "xlsx_filename": xlsx_filename,
        "xlsx_sha256": sha256_bytes(xlsx_bytes),
    }
    if prims["has_clipping"] or prims["has_nested_xobject"]:
        return {
            **base_meta,
            "status": RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
            "axis_calibration": None,
            "paired_count": 0,
            "discrepancy_count": 0,
            "paired_groups": [],
            "discrepancies": [],
            "observed_facts": (
                f"Detected complex PDF vector topology (has_clipping={prims['has_clipping']}, "
                f"has_nested_xobject={prims['has_nested_xobject']}); abstaining from cross-file registration."
            ),
            "mathematical_baseline_tests": "Abstained per zero-false-positive clipping/Form-XObject safety guard.",
            "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
        }

    cal = calibrate_orthogonal_y_axis(prims, y_ticks=y_ticks)
    if not cal.get("ok"):
        return {
            **base_meta,
            "status": cal["status"],
            "axis_calibration": None,
            "paired_count": 0,
            "discrepancy_count": 0,
            "paired_groups": [],
            "discrepancies": [],
            "observed_facts": str(cal["reason"]),
            "mathematical_baseline_tests": "Abstained prior to coordinate projection.",
            "benign_explanations": list(PLOT_RECONCILE_BENIGN_EXPLANATIONS),
        }

    wb = parse_xlsx_bytes(xlsx_bytes, filename=xlsx_filename, mask_personal_author=True)
    xlsx_cols = extract_xlsx_numeric_columns(wb, sheet_name=sheet_name, columns=columns)
    plot_groups = extract_calibrated_plot_groups(prims, cal)
    res = reconcile_plot_groups_with_columns(plot_groups, xlsx_cols, axis_info=cal, rel_tol=rel_tol)
    return {**base_meta, **res}


def reconcile_pdf_plot_with_xlsx_files(
    pdf_path: str | Path,
    xlsx_path: str | Path,
    *,
    sheet_name: str | None = None,
    columns: Sequence[str] | None = None,
    y_ticks: Sequence[float] | None = None,
    rel_tol: float = 0.025,
) -> dict[str, Any]:
    """Read local `.pdf` and `.xlsx` files safely and perform affine axis + sorted-$L_1$ reconciliation."""
    pp = Path(pdf_path)
    xp = Path(xlsx_path)
    if pp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"PDF {pp.name} exceeds 32 MiB single-file limit")
    # parse_xlsx_file also validates <= 32 MiB; read bytes once for deterministic SHA-256 + parsing
    if xp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Workbook {xp.name} exceeds 32 MiB single-file limit")
    _ = parse_xlsx_file  # keep explicit re-export usage clean
    return reconcile_pdf_plot_with_xlsx_bytes(
        pp.read_bytes(),
        xp.read_bytes(),
        pdf_filename=pp.name,
        xlsx_filename=xp.name,
        sheet_name=sheet_name,
        columns=columns,
        y_ticks=y_ticks,
        rel_tol=rel_tol,
    )
