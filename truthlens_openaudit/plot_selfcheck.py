# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Single-panel vector bar+dot+errorbar intra-plot geometric self-consistency (`plot_selfcheck`).

Pure Python >= 3.10 standard library (`zlib`, `re`, `statistics`) only:
  - Bounded streaming decompression of PDF `/FlateDecode` content streams (<= 16 MiB/stream).
  - Full 2D affine Current Transformation Matrix stack (`q`, `Q`, `cm`) and page `/Rotate` support.
  - Strict scope discipline: if active non-trivial clipping paths (`W` / `W*`) or nested XObjects
    obscure vector primitives, returns `INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY` (zero false alarms).
  - Verifies dimensionless intra-plot arithmetic self-consistency on single-panel `Bar + Dot + ErrorBar`
    charts: checks whether the plotted individual data-point markers' geometric mean matches the bar
    height and whether their dispersion matches the plotted error-bar half-length under ANY standard
    convention (`SEM`, sample `SD [N-1]`, population `SD [N]`, or `95% CI`).
"""

from __future__ import annotations

import math
import re
import statistics
import zlib
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import MAX_UPLOAD_FILE_BYTES, SourceSecurityError, sha256_bytes

PLOT_STATUS_CONSISTENT = "CONSISTENT_GEOMETRY"
PLOT_STATUS_MISMATCH = "GEOMETRIC_BAR_DOT_MISMATCH"
PLOT_STATUS_INCONCLUSIVE_COMPLEX = "INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY"
PLOT_STATUS_INCONCLUSIVE_NO_PLOT = "INCONCLUSIVE_NO_ELIGIBLE_BAR_DOT_PANEL"

MAX_PDF_STREAM_DECOMP_BYTES = 16 * 1024 * 1024
MAX_PDF_CUMULATIVE_DECOMP_BYTES = 64 * 1024 * 1024
MAX_PDF_STREAMS = 4_096

_PDF_ROTATE_RE = re.compile(rb"/Rotate\s+(-?\d+)")
_PDF_STREAM_RE = re.compile(rb"(\<\<.*?\>\>)\s*stream(?:\r\n|\n)(.*?)(?:\r\n|\n)?endstream", re.DOTALL)
_TOKEN_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|/[A-Za-z0-9_.-]+|[A-Za-z*']+")

PLOT_ALT_EXPLANATIONS_EN: tuple[str, ...] = (
    "Logarithmic, square-root, or broken/discontinuous y-axes nonlinearly transform physical coordinates relative to linear Euclidean distances.",
    "Exact overplotting (two identical replicate values stacked at the exact same marker coordinate without horizontal jitter) reduces visible marker count relative to spreadsheet N.",
    "Bars may represent geometric means or medians with interquartile-range (IQR) whiskers rather than arithmetic mean +/- SEM/SD.",
    "Stroke line-width, marker anchor offsets, or post-export Illustrator alignment nudges can introduce ~1–2% visual coordinate shifts.",
)

# Critical two-tailed 95% t-multipliers for small n (df = n - 1 = 1..30)
_T95_CRIT: dict[int, float] = {
    1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
    6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
    11: 2.2010, 12: 2.1788, 13: 2.1604, 14: 2.1448, 15: 2.1314,
    16: 2.1199, 17: 2.1098, 18: 2.1009, 19: 2.0930, 20: 2.0860,
}


def _mat_mul(m1: tuple[float, ...], m2: tuple[float, ...]) -> tuple[float, ...]:
    """Multiply two 2D PDF affine matrices [a, b, c, d, e, f] (m1 applied before m2)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _apply_ctm(ctm: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = ctm
    return (a * x + c * y + e, b * x + d * y + f)


def _rotate_point(x: float, y: float, rotate_deg: int) -> tuple[float, float]:
    r = rotate_deg % 360
    if r == 90:
        return (y, -x)
    if r == 180:
        return (-x, -y)
    if r == 270:
        return (-y, x)
    return (x, y)


def verify_bar_dot_errorbar_groups(
    groups: list[dict[str, Any]],
    *,
    rel_tol: float = 0.035,
) -> dict[str, Any]:
    """Verify geometric self-consistency across pre-extracted or synthetic bar+dot+errorbar groups.

    Each group dict specifies:
      - `label`: str
      - `bar_height`: float (signed or non-negative height from baseline y0)
      - `dot_heights`: list[float] (n >= 3 individual dot heights from baseline y0)
      - `errorbar_half_span`: float | None (optional plotted upper/symmetric error-bar length from bar top)
    """
    if not groups:
        return {
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "groups_checked": 0,
            "mismatches": [],
            "groups": [],
            "observed_facts": "No eligible bar+dot groups supplied.",
            "mathematical_tests": "Skipped (0 groups).",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    scale_span = max(
        [abs(float(g.get("bar_height", 0.0))) for g in groups]
        + [abs(float(v)) for g in groups for v in (g.get("dot_heights") or [])]
        + [1.0]
    )
    abs_tol = max(1e-6, rel_tol * scale_span)

    group_reports: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []

    for idx, g in enumerate(groups, 1):
        lbl = str(g.get("label") or f"Bar_{idx}")
        bar_h = float(g.get("bar_height", 0.0))
        dots = [float(v) for v in (g.get("dot_heights") or [])]
        err_span = g.get("errorbar_half_span")
        err_h = float(err_span) if err_span is not None else None
        if len(dots) < 3:
            continue

        n = len(dots)
        dot_mean = sum(dots) / n
        dot_median = statistics.median(dots)
        sd_sample = statistics.stdev(dots)
        sd_pop = statistics.pstdev(dots)
        sem = sd_sample / math.sqrt(n)
        t_mult = _T95_CRIT.get(n - 1, 1.96)
        ci95_t = t_mult * sem
        ci95_z = 1.96 * sem

        mean_diff = abs(bar_h - dot_mean)
        median_ok = abs(bar_h - dot_median) <= abs_tol
        mean_ok = mean_diff <= abs_tol

        matched_err_kind = "NOT_PLOTTED"
        err_ok = True
        if err_h is not None and err_h >= 0.0:
            candidates = [
                ("SEM", sem),
                ("SD_SAMPLE", sd_sample),
                ("SD_POP", sd_pop),
                ("CI95_T", ci95_t),
                ("CI95_Z", ci95_z),
            ]
            best_name, best_val = min(candidates, key=lambda kv: abs(err_h - kv[1]))
            if abs(err_h - best_val) <= max(abs_tol, rel_tol * max(best_val, err_h)):
                matched_err_kind = best_name
                err_ok = True
            else:
                matched_err_kind = "MISMATCH_ALL_CONVENTIONS"
                err_ok = False

        grp_ok = (mean_ok or median_ok) and err_ok
        rec = {
            "label": lbl,
            "n_dots": n,
            "plotted_bar_height": round(bar_h, 6),
            "dot_mean": round(dot_mean, 6),
            "dot_median": round(dot_median, 6),
            "dot_sem": round(sem, 6),
            "dot_sd_sample": round(sd_sample, 6),
            "plotted_errorbar": None if err_h is None else round(err_h, 6),
            "matched_errorbar_convention": matched_err_kind,
            "bar_matches_mean": mean_ok,
            "bar_matches_median": median_ok,
            "consistent": grp_ok,
        }
        group_reports.append(rec)
        if not grp_ok:
            mismatches.append(rec)

    if not group_reports:
        status = PLOT_STATUS_INCONCLUSIVE_NO_PLOT
    elif mismatches:
        status = PLOT_STATUS_MISMATCH
    else:
        status = PLOT_STATUS_CONSISTENT

    return {
        "status": status,
        "groups_checked": len(group_reports),
        "mismatch_count": len(mismatches),
        "groups": group_reports,
        "mismatches": mismatches,
        "observed_facts": (
            f"Evaluated {len(group_reports)} bar+dot groups (tolerance={rel_tol * 100:.1f}% of full scale): "
            f"{len(mismatches)} geometric discrepancies observed."
        ),
        "mathematical_tests": (
            "Compared bar height against dot mean & median, and error-bar half-length against "
            "SEM, SD(N-1), SD(N), and 95% CI (t & normal)."
        ),
        "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
    }


def _decompress_pdf_flate_limited(comp_bytes: bytes, limit: int = MAX_PDF_STREAM_DECOMP_BYTES) -> bytes:
    decomp = zlib.decompressobj()
    out = decomp.decompress(comp_bytes, limit + 1)
    if len(out) > limit or decomp.unconsumed_tail:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte decompression safety cap")
    out += decomp.flush(limit + 1 - len(out))
    if len(out) > limit:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte decompression safety cap")
    return out


def extract_pdf_vector_primitives(pdf_bytes: bytes) -> dict[str, Any]:
    """Extract transformed rectangles, line segments, and small closed marker centroids from PDF streams."""
    if len(pdf_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("PDF exceeds 32 MiB upload limit")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SourceSecurityError("Input is not a valid %PDF- document")

    m_rot = _PDF_ROTATE_RE.search(pdf_bytes[:65536])
    rotate_deg = int(m_rot.group(1)) if m_rot else 0

    rects: list[tuple[float, float, float, float]] = []  # (x_min, y_min, width, height)
    segments: list[tuple[float, float, float, float]] = []  # (x1, y1, x2, y2)
    markers: list[tuple[float, float]] = []  # small closed-subpath centroids
    has_clipping = False
    has_nested_xobject = False
    streams_parsed = 0
    total_decomp_bytes = 0

    for idx, m_st in enumerate(_PDF_STREAM_RE.finditer(pdf_bytes), 1):
        if idx > MAX_PDF_STREAMS:
            raise SourceSecurityError(f"PDF stream count exceeds {MAX_PDF_STREAMS} limit")
        hdr, body = m_st.group(1), m_st.group(2)
        if b"/Subtype" in hdr and (b"/Image" in hdr or b"/XML" in hdr or b"/Type1C" in hdr or b"/CIDFontType0C" in hdr):
            continue
        if b"/Length1" in hdr or b"/Length2" in hdr:  # Embedded TrueType/Type1 font streams
            continue
        if b"/FlateDecode" in hdr:
            if b"/ASCII85Decode" in hdr or b"/LZWDecode" in hdr or b"/DCTDecode" in hdr:
                continue
            try:
                rem = MAX_PDF_CUMULATIVE_DECOMP_BYTES - total_decomp_bytes
                if rem <= 0:
                    raise SourceSecurityError("Cumulative PDF stream decompression exceeded 64 MiB safety cap")
                content = _decompress_pdf_flate_limited(body.strip(b"\r\n"), min(MAX_PDF_STREAM_DECOMP_BYTES, rem))
                total_decomp_bytes += len(content)
            except zlib.error:
                continue
        elif b"/Filter" not in hdr:
            if len(body) > MAX_PDF_STREAM_DECOMP_BYTES:
                raise SourceSecurityError("Uncompressed PDF stream exceeds 16 MiB cap")
            total_decomp_bytes += len(body)
            if total_decomp_bytes > MAX_PDF_CUMULATIVE_DECOMP_BYTES:
                raise SourceSecurityError("Cumulative PDF stream size exceeded 64 MiB safety cap")
            content = body
        else:
            continue

        streams_parsed += 1
        txt = content.decode("latin-1", errors="ignore")
        tokens = _TOKEN_RE.findall(txt)
        ctm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        ctm_stack: list[tuple[float, ...]] = []
        num_stack: list[float] = []
        subpath_pts: list[tuple[float, float]] = []
        pending_rects: list[tuple[float, float, float, float]] = []
        pending_segs: list[tuple[float, float, float, float]] = []
        clip_next = False

        for tok in tokens:
            fc = tok[0]
            if fc in "+-.0123456789":
                try:
                    num_stack.append(float(tok))
                    if len(num_stack) > 64:
                        num_stack = num_stack[-16:]
                    continue
                except ValueError:
                    pass
            if tok.startswith("/"):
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
                m_new = tuple(num_stack[-6:])
                ctm = _mat_mul(m_new, ctm)
                num_stack.clear()
            elif tok == "Do":
                has_nested_xobject = True
                num_stack.clear()
            elif tok in ("W", "W*"):
                has_clipping = True
                clip_next = True
                num_stack.clear()
            elif tok == "m" and len(num_stack) >= 2:
                px, py = _apply_ctm(ctm, num_stack[-2], num_stack[-1])
                px, py = _rotate_point(px, py, rotate_deg)
                subpath_pts = [(px, py)]
                num_stack.clear()
            elif tok == "l" and len(num_stack) >= 2 and subpath_pts:
                px, py = _apply_ctm(ctm, num_stack[-2], num_stack[-1])
                px, py = _rotate_point(px, py, rotate_deg)
                x0, y0 = subpath_pts[-1]
                pending_segs.append((x0, y0, px, py))
                subpath_pts.append((px, py))
                num_stack.clear()
            elif tok == "c" and len(num_stack) >= 6 and subpath_pts:
                px, py = _apply_ctm(ctm, num_stack[-2], num_stack[-1])
                px, py = _rotate_point(px, py, rotate_deg)
                subpath_pts.append((px, py))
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
                if tok != "n" and not clip_next:
                    for r_item in pending_rects:
                        w, h = r_item[2], r_item[3]
                        if 0.8 <= w <= 12.0 and 0.8 <= h <= 12.0 and abs(w - h) <= 3.0:
                            markers.append((r_item[0] + 0.5 * w, r_item[1] + 0.5 * h))
                        elif w > 4.0 and h > 4.0:
                            rects.append(r_item)
                    if len(subpath_pts) >= 3 and tok in ("s", "f", "F", "f*", "B", "B*", "b", "b*"):
                        xs = [p[0] for p in subpath_pts]
                        ys = [p[1] for p in subpath_pts]
                        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
                        if 0.8 <= bw <= 14.0 and 0.8 <= bh <= 14.0:
                            markers.append((0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))))
                    else:
                        segments.extend(pending_segs)
                pending_rects.clear()
                pending_segs.clear()
                subpath_pts.clear()
                clip_next = False
                num_stack.clear()
            else:
                num_stack.clear()

    return {
        "streams_parsed": streams_parsed,
        "rotate_deg": rotate_deg,
        "has_clipping": has_clipping,
        "has_nested_xobject": has_nested_xobject,
        "rects": rects,
        "segments": segments,
        "markers": markers,
    }


def check_pdf_bar_dot_self_consistency(pdf_bytes: bytes, *, filename: str = "", rel_tol: float = 0.035) -> dict[str, Any]:
    """Run single-panel Bar + Dot + ErrorBar geometric self-consistency check on a vector PDF."""
    prims = extract_pdf_vector_primitives(pdf_bytes)
    if prims["has_clipping"] or prims["has_nested_xobject"]:
        return {
            "filename": filename,
            "sha256": sha256_bytes(pdf_bytes),
            "status": PLOT_STATUS_INCONCLUSIVE_COMPLEX,
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": (
                f"Detected complex vector topology (has_clipping={prims['has_clipping']}, "
                f"has_nested_xobject={prims['has_nested_xobject']}); abstaining from automatic Tier-1 geometry pairing."
            ),
            "mathematical_tests": "Abstained per zero-false-positive clipping/XObject safety boundary.",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    rects = prims["rects"]
    markers = prims["markers"]
    segments = prims["segments"]
    if len(rects) < 2 or len(markers) < 6:
        return {
            "filename": filename,
            "sha256": sha256_bytes(pdf_bytes),
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": f"Found {len(rects)} candidate bars and {len(markers)} candidate markers (below single-panel threshold).",
            "mathematical_tests": "Skipped (requires >=2 bars sharing a baseline and >=6 dot markers).",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    # Group bars sharing a common baseline y0 (within 1.5 pt)
    by_base: dict[int, list[tuple[float, float, float, float]]] = {}
    for r in rects:
        key = round(r[1] / 1.5)
        by_base.setdefault(key, []).append(r)
    best_bars = sorted(max(by_base.values(), key=len), key=lambda r: r[0])
    if len(best_bars) < 2:
        return {
            "filename": filename,
            "sha256": sha256_bytes(pdf_bytes),
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": "Candidate rectangles do not share a common horizontal baseline.",
            "mathematical_tests": "Skipped.",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    y0 = sum(b[1] for b in best_bars) / len(best_bars)
    groups: list[dict[str, Any]] = []
    for idx, (bx, by, bw, bh) in enumerate(best_bars, 1):
        x_lo, x_hi = bx - 0.15 * bw, bx + 1.15 * bw
        x_mid = bx + 0.5 * bw
        bar_top = by + bh
        dot_hs = [my - y0 for (mx, my) in markers if x_lo <= mx <= x_hi and my >= y0 - 2.0]
        if len(dot_hs) < 3:
            continue
        # Vertical error-bar stem near bar center
        err_cands: list[float] = []
        for x1, y1, x2, y2 in segments:
            if abs(x1 - x2) <= 1.5 and abs(0.5 * (x1 + x2) - x_mid) <= 0.25 * bw:
                seg_lo, seg_hi = min(y1, y2), max(y1, y2)
                if seg_hi > bar_top + 0.5 and abs(seg_lo - bar_top) <= 2.5:
                    err_cands.append(seg_hi - bar_top)
                elif seg_lo < bar_top - 0.5 and seg_hi > bar_top + 0.5 and abs(0.5 * (seg_lo + seg_hi) - bar_top) <= 2.5:
                    err_cands.append(0.5 * (seg_hi - seg_lo))
        err_half = max(err_cands) if err_cands else None
        groups.append(
            {
                "label": f"Bar_{idx}",
                "bar_height": bar_top - y0,
                "dot_heights": dot_hs,
                "errorbar_half_span": err_half,
            }
        )

    res = verify_bar_dot_errorbar_groups(groups, rel_tol=rel_tol)
    res["filename"] = filename
    res["sha256"] = sha256_bytes(pdf_bytes)
    return res


def check_pdf_bar_dot_file(path: str | Path, *, rel_tol: float = 0.035) -> dict[str, Any]:
    p = Path(path)
    if p.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("PDF exceeds 32 MiB upload limit")
    return check_pdf_bar_dot_self_consistency(p.read_bytes(), filename=p.name, rel_tol=rel_tol)
