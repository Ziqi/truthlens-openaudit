# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic $0-GPU pure-stdlib vector-curve & series affine fingerprint detector (`curve_reuse`).

100% Python >= 3.10 standard library (`csv`, `io`, `json`, `math`, `os`, `re`, `stat`, `zipfile`, `pathlib`) only.

Extracts multi-vertex experimental trajectories (`n >= 8` distinct abscissas) from:
  - Vector `.pdf` figures (CTM-transformed, clip-segmented polylines via `parse_pdf_vector_scene`)
  - GraphPad Prism `.pzfx` XML and `.prism` ZIP containers
  - `.xlsx`, `.csv`, `.tsv`, and `.json` tabular series

Normalizes each eligible non-trivial trajectory (passing a quadratic-residual & slope-reversal complexity gate
that suppresses axes, frames, straight lines, and noiseless monotone curves) onto an `M = 64` abscissa-resampled
`[0, 1]^2` affine-invariant signature and evaluates pairwise matches across dihedral symmetries (`IDENTITY`,
`VERTICAL_FLIP`, `HORIZONTAL_MIRROR`, `ROTATE_180`) using point-wise `RMSE`, `L_inf` max deviation, raw Pearson `r`,
and first-difference wiggle correlation `diff_pearson_r`.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import stat
import zipfile
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    _safe_zip_read,
    idx_to_col,
    parse_xlsx_bytes,
    safe_parse_xml_bytes,
    sha256_bytes,
    validate_ooxml_zip_safety,
)
from truthlens_openaudit.plot_selfcheck import ClipBox, parse_pdf_vector_scene

CURVE_STATUS_CLEAN = "NO_UNEXPLAINED_CURVE_REUSE"
CURVE_STATUS_REUSE_OBSERVED = "CURVE_AFFINE_REUSE_OBSERVED"
CURVE_STATUS_SHARED_BASELINE = "CURVE_SHARED_BASELINE_OR_SOURCE_MATCH"
CURVE_STATUS_INCONCLUSIVE = "INCONCLUSIVE_NO_ELIGIBLE_CURVES"

RESAMPLE_GRID_POINTS = 64
DEFAULT_MIN_VERTICES = 8
DEFAULT_RMSE_TOL = 0.012
DEFAULT_MAX_DEV_TOL = 0.030
DEFAULT_MIN_PEARSON_R = 0.998
DEFAULT_MIN_DIFF_R = 0.975
DEFAULT_MIN_QUAD_RESIDUAL = 0.028
MAX_FILES_IN_SCAN = 256
MAX_TOTAL_CURVES = 400

_SHARED_CONTROL_RE = re.compile(
    r"\b(?:control|ctrl|vehicle|veh|sham|wt|wild[\s_-]*type|baseline|blank|reference|untreated|pbs|dmso)\b",
    re.IGNORECASE,
)

CURVE_REUSE_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Shared control or vehicle baseline cohort intentionally replotted across adjacent sub-panels (e.g., Panel A 'Vehicle vs Drug A' and Panel B 'Vehicle vs Drug B') for visual comparison.",
    "Magnified zoom-in inset, unit-converted dual-axis representation (e.g., transmittance vs absorbance `1 - T`), or main-text vs Supplementary Information reproduction of the same experiment.",
    "Cross-container figure-to-source-data correspondence when comparing a vector PDF figure directly against its underlying .xlsx, .pzfx, or .csv data table.",
    "Theoretical reference spectrum, calibration standard curve, or shared public benchmark trajectory plotted across comparison panels.",
)

_SUPPORTED_SUFFIXES = {".pdf", ".pzfx", ".prism", ".xlsx", ".csv", ".tsv", ".json"}
_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _read_regular_file_bounded(path: Path, max_bytes: int = MAX_UPLOAD_FILE_BYTES) -> bytes:
    if path.is_symlink():
        raise SourceSecurityError(f"Symlink target rejected: {path}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise SourceSecurityError(f"Unable to open regular non-symlink file {path}: {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SourceSecurityError(f"Target must be a regular non-symlink file: {path}")
        if st.st_size > max_bytes:
            raise SourceSecurityError(f"File exceeds {max_bytes} byte limit: {path.name}")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise SourceSecurityError(f"File exceeds {max_bytes} byte limit: {path.name}")
        return b"".join(chunks)
    finally:
        os.close(fd)


def _solve_3x3(mat: list[list[float]], rhs: list[float]) -> tuple[float, float, float] | None:
    """Exact 3x3 Gaussian elimination with partial pivoting."""
    a = [row[:] + [rhs[i]] for i, row in enumerate(mat)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-15:
            return None
        a[col], a[piv] = a[piv], a[col]
        div = a[col][col]
        for j in range(col, 4):
            a[col][j] /= div
        for r in range(3):
            if r != col:
                fac = a[r][col]
                for j in range(col, 4):
                    a[r][j] -= fac * a[col][j]
    return a[0][3], a[1][3], a[2][3]


def _quadratic_residual_and_turns(sig: Sequence[float]) -> tuple[float, int]:
    """Compute RMS residual from best-fit quadratic `c0 + c1*u + c2*u^2` and interior slope-turn count."""
    m = len(sig)
    us = [j / (m - 1) for j in range(m)]
    s0 = float(m)
    s1 = sum(us)
    s2 = sum(u * u for u in us)
    s3 = sum(u**3 for u in us)
    s4 = sum(u**4 for u in us)
    t0 = sum(sig)
    t1 = sum(u * y for u, y in zip(us, sig, strict=True))
    t2 = sum((u * u) * y for u, y in zip(us, sig, strict=True))
    coeffs = _solve_3x3([[s0, s1, s2], [s1, s2, s3], [s2, s3, s4]], [t0, t1, t2])
    if coeffs is None:
        quad_rmse = 0.0
    else:
        c0, c1, c2 = coeffs
        quad_rmse = math.sqrt(
            sum((y - (c0 + c1 * u + c2 * u * u)) ** 2 for u, y in zip(us, sig, strict=True)) / m
        )

    # Count non-trivial slope sign reversals (ignoring micro-steps < 0.004 of full normalized y-span)
    signs: list[int] = []
    for j in range(m - 1):
        dy = sig[j + 1] - sig[j]
        if dy > 0.004:
            sg = 1
        elif dy < -0.004:
            sg = -1
        else:
            continue
        if not signs or signs[-1] != sg:
            signs.append(sg)
    n_turns = max(0, len(signs) - 1)
    return quad_rmse, n_turns


def _pearson_corr(a: Sequence[float], b: Sequence[float]) -> float:
    n = len(a)
    if n < 2:
        return 0.0
    ma = sum(a) / n
    mb = sum(b) / n
    daa = sum((x - ma) ** 2 for x in a)
    dbb = sum((y - mb) ** 2 for y in b)
    if daa <= 1e-18 or dbb <= 1e-18:
        return 0.0
    dab = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    return max(-1.0, min(1.0, dab / math.sqrt(daa * dbb)))


def build_curve_fingerprint(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    source_file: str,
    container_format: str,
    curve_id: str,
    context_label: str = "",
    bbox: tuple[float, float, float, float] | None = None,
    min_vertices: int = DEFAULT_MIN_VERTICES,
    min_quad_residual: float = DEFAULT_MIN_QUAD_RESIDUAL,
) -> dict[str, Any] | None:
    """Normalize a 1D/2D functional curve `y(x)` onto `M = 64` grid points in `[0, 1]^2` if sufficiently complex."""
    if len(xs) != len(ys) or len(xs) < min_vertices:
        return None
    pts = [
        (float(x), float(y))
        for x, y in zip(xs, ys, strict=True)
        if math.isfinite(x) and math.isfinite(y) and abs(x) <= 1e120 and abs(y) <= 1e120
    ]
    if len(pts) < min_vertices:
        return None

    # Ensure oriented left-to-right if strictly decreasing in x
    dxs_raw = [pts[i + 1][0] - pts[i][0] for i in range(len(pts) - 1)]
    x_span_raw = max(p[0] for p in pts) - min(p[0] for p in pts)
    if x_span_raw <= 1e-12:
        return None
    tol_back = 1e-4 * x_span_raw
    if all(dx <= tol_back for dx in dxs_raw):
        pts = list(reversed(pts))
        dxs_raw = [pts[i + 1][0] - pts[i][0] for i in range(len(pts) - 1)]
    if not all(dx >= -tol_back for dx in dxs_raw):
        # Non-functional self-overlapping path (e.g. closed box frame or scatter polygon)
        return None

    # Deduplicate near-identical consecutive x-coordinates by averaging y
    dedup: list[tuple[float, float]] = []
    merge_tol = 1e-6 * x_span_raw
    for px, py in pts:
        if dedup and abs(px - dedup[-1][0]) <= merge_tol:
            dedup[-1] = (dedup[-1][0], 0.5 * (dedup[-1][1] + py))
        elif dedup and px < dedup[-1][0]:
            dedup.append((dedup[-1][0] + merge_tol, py))
        else:
            dedup.append((px, py))

    if len(dedup) < min_vertices:
        return None

    x0, x1 = dedup[0][0], dedup[-1][0]
    x_span = x1 - x0
    ys_d = [p[1] for p in dedup]
    y0, y1 = min(ys_d), max(ys_d)
    y_span = y1 - y0
    if x_span <= 1e-12 or y_span <= 1e-12:
        return None

    us = [(p[0] - x0) / x_span for p in dedup]
    vs = [(p[1] - y0) / y_span for p in dedup]

    # Piecewise-linear resample onto M = 64 uniform grid points in [0, 1]
    m = RESAMPLE_GRID_POINTS
    sig: list[float] = []
    seg_idx = 0
    n_d = len(us)
    for j in range(m):
        target_u = j / (m - 1)
        while seg_idx + 1 < n_d - 1 and us[seg_idx + 1] < target_u:
            seg_idx += 1
        u_a, u_b = us[seg_idx], us[seg_idx + 1]
        v_a, v_b = vs[seg_idx], vs[seg_idx + 1]
        if u_b - u_a <= 1e-15:
            sig.append(v_a)
        else:
            alpha = max(0.0, min(1.0, (target_u - u_a) / (u_b - u_a)))
            sig.append(v_a + alpha * (v_b - v_a))

    # Re-normalize resampled signature to exact [0, 1]
    s_min, s_max = min(sig), max(sig)
    if s_max - s_min <= 1e-9:
        return None
    sig = [(v - s_min) / (s_max - s_min) for v in sig]

    quad_rmse, n_turns = _quadratic_residual_and_turns(sig)
    if quad_rmse < min_quad_residual or n_turns < 2:
        return None

    eff_bbox = bbox if bbox is not None else (x0, y0, x1, y1)
    return {
        "source_file": source_file,
        "container_format": container_format,
        "curve_id": curve_id,
        "context_label": context_label.strip(),
        "vertex_count": len(dedup),
        "raw_x_range": [round(x0, 6), round(x1, 6)],
        "raw_y_range": [round(y0, 6), round(y1, 6)],
        "bbox": [round(v, 3) for v in eff_bbox],
        "quad_residual_rmse": round(quad_rmse, 6),
        "slope_turns": n_turns,
        "signature": sig,
    }


def _extract_pdf_curves(
    raw_bytes: bytes,
    filename: str,
    *,
    min_vertices: int,
    min_quad_residual: float,
) -> list[dict[str, Any]]:
    scene = parse_pdf_vector_scene(raw_bytes, decompose_stroked_frames=True)
    segs = scene.get("tagged_segments", [])
    texts = scene.get("tagged_texts", [])

    chains: list[tuple[list[tuple[float, float]], ClipBox | None]] = []
    for x1, y1, x2, y2, clip_tag in segs:
        if (
            chains
            and chains[-1][1] == clip_tag
            and math.hypot(x1 - chains[-1][0][-1][0], y1 - chains[-1][0][-1][1]) <= 0.15
        ):
            chains[-1][0].append((x2, y2))
        else:
            chains.append(([(x1, y1), (x2, y2)], clip_tag))

    curves: list[dict[str, Any]] = []
    panel_curve_counts: dict[Any, int] = {}

    for idx, (pts, clip_tag) in enumerate(chains, start=1):
        if len(pts) < min_vertices:
            continue
        # Skip closed polygons (e.g. panel border boxes or legend frames)
        if math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) <= 0.75:
            continue
        xs_p = [p[0] for p in pts]
        ys_p = [p[1] for p in pts]
        bx0, bx1 = min(xs_p), max(xs_p)
        by0, by1 = min(ys_p), max(ys_p)
        if (bx1 - bx0) < 10.0 or (by1 - by0) < 8.0:
            continue

        # Gather nearby panel text labels (inside same clip region or within 35 pt of curve bbox)
        near_labels: list[str] = []
        for lx, ly, ltxt, lclip in texts:
            if not ltxt or _NUM_RE.match(ltxt.strip()):
                continue
            if (clip_tag is not None and lclip == clip_tag) or (
                bx0 - 35.0 <= lx <= bx1 + 35.0 and by0 - 35.0 <= ly <= by1 + 45.0
            ):
                if ltxt not in near_labels:
                    near_labels.append(ltxt)
                if len(near_labels) >= 8:
                    break

        fp = build_curve_fingerprint(
            xs_p,
            ys_p,
            source_file=filename,
            container_format="pdf_vector",
            curve_id=f"PDF_Curve_{idx}[n={len(pts)}]",
            context_label=" | ".join(near_labels)[:240],
            bbox=(bx0, by0, bx1, by1),
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )
        if fp is not None:
            # Deduplicate double-stroked halo+foreground paths ONLY when BOTH bbox (<=2.5pt) AND identity signature (RMSE<=0.003) match
            is_double_stroke = False
            sig_new = fp["signature"]
            m_pts = len(sig_new)
            for prev_c in curves:
                ob = prev_c["bbox"]
                if (
                    abs(bx0 - ob[0]) <= 2.5
                    and abs(by0 - ob[1]) <= 2.5
                    and abs(bx1 - ob[2]) <= 2.5
                    and abs(by1 - ob[3]) <= 2.5
                ):
                    id_rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(sig_new, prev_c["signature"], strict=True)) / m_pts)
                    if id_rmse <= 0.003:
                        is_double_stroke = True
                        break
            if is_double_stroke:
                continue
            fp["_clip_tag"] = clip_tag
            panel_curve_counts[clip_tag] = panel_curve_counts.get(clip_tag, 0) + 1
            curves.append(fp)

    for c_item in curves:
        ct = c_item.pop("_clip_tag", None)
        c_item["panel_curve_multiplicity"] = panel_curve_counts.get(ct, 1)
    return curves


def _local_xml_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _extract_pzfx_curves(
    raw_bytes: bytes,
    filename: str,
    *,
    min_vertices: int,
    min_quad_residual: float,
) -> list[dict[str, Any]]:
    root = safe_parse_xml_bytes(raw_bytes, member_name=filename)
    curves: list[dict[str, Any]] = []
    for tbl_idx, tbl in enumerate(e for e in root if _local_xml_tag(e.tag) in {"Table", "HugeTable"}):
        t_el = next((c for c in tbl if _local_xml_tag(c.tag) == "Title"), None)
        tbl_title = t_el.text.strip() if (t_el is not None and t_el.text) else f"Table_{tbl_idx + 1}"

        # Optional XColumn
        x_vals: list[float] = []
        x_col = next((c for c in tbl if _local_xml_tag(c.tag) == "XColumn"), None)
        if x_col is not None:
            sc_x = next((sc for sc in x_col if _local_xml_tag(sc.tag) == "Subcolumn"), None)
            if sc_x is not None:
                for d_el in (d for d in sc_x if _local_xml_tag(d.tag) == "d"):
                    try:
                        x_vals.append(float((d_el.text or "").strip().rstrip("*")))
                    except ValueError:
                        x_vals.append(float("nan"))

        for col_idx, ycol in enumerate((c for c in tbl if _local_xml_tag(c.tag) in {"YColumn", "Column"}), start=1):
            ct_el = next((c for c in ycol if _local_xml_tag(c.tag) == "Title"), None)
            col_title = ct_el.text.strip() if (ct_el is not None and ct_el.text) else f"Y{col_idx}"
            subcols = [sc for sc in ycol if _local_xml_tag(sc.tag) == "Subcolumn"]
            row_replicates: list[list[float]] = []
            for sc_idx, sc in enumerate(subcols, start=1):
                ys_sc: list[float] = []
                xs_sc: list[float] = []
                for r_i, d_el in enumerate(d for d in sc if _local_xml_tag(d.tag) == "d"):
                    if str(d_el.attrib.get("Excluded") or "").strip().lower() in {"1", "true", "yes"}:
                        continue
                    s_txt = (d_el.text or "").strip().rstrip("*")
                    if not s_txt:
                        continue
                    try:
                        yv = float(s_txt)
                    except ValueError:
                        continue
                    if not math.isfinite(yv):
                        continue
                    xv = x_vals[r_i] if (r_i < len(x_vals) and math.isfinite(x_vals[r_i])) else float(r_i)
                    xs_sc.append(xv)
                    ys_sc.append(yv)
                    while len(row_replicates) <= r_i:
                        row_replicates.append([])
                    row_replicates[r_i].append(yv)
                fp = build_curve_fingerprint(
                    xs_sc,
                    ys_sc,
                    source_file=filename,
                    container_format="pzfx_xml",
                    curve_id=f"{tbl_title}::{col_title}::Sub{sc_idx}",
                    context_label=f"{tbl_title} | {col_title}",
                    min_vertices=min_vertices,
                    min_quad_residual=min_quad_residual,
                )
                if fp is not None:
                    curves.append(fp)

            # Also fingerprint the group-mean trajectory across replicate subcolumns (what Prism actually plots!)
            if len(subcols) >= 2 and len(row_replicates) >= min_vertices:
                xs_m: list[float] = []
                ys_m: list[float] = []
                for r_i, reps in enumerate(row_replicates):
                    if reps:
                        xv = x_vals[r_i] if (r_i < len(x_vals) and math.isfinite(x_vals[r_i])) else float(r_i)
                        xs_m.append(xv)
                        ys_m.append(sum(reps) / len(reps))
                fp_m = build_curve_fingerprint(
                    xs_m,
                    ys_m,
                    source_file=filename,
                    container_format="pzfx_xml",
                    curve_id=f"{tbl_title}::{col_title}::GroupMean",
                    context_label=f"{tbl_title} | {col_title} (mean)",
                    min_vertices=min_vertices,
                    min_quad_residual=min_quad_residual,
                )
                if fp_m is not None:
                    curves.append(fp_m)
    return curves


def _extract_tabular_curves_from_columns(
    col_headers: Sequence[str],
    col_series: Sequence[list[float]],
    *,
    source_file: str,
    container_format: str,
    sheet_prefix: str = "",
    min_vertices: int,
    min_quad_residual: float,
) -> list[dict[str, Any]]:
    if not col_series:
        return []
    # Check if column 0 is a monotonic shared X-axis (time/wavelength/dose)
    x_axis_col: list[float] | None = None
    if len(col_series[0]) >= min_vertices:
        c0 = col_series[0]
        d0 = [c0[i + 1] - c0[i] for i in range(len(c0) - 1)]
        h0 = col_headers[0].lower() if col_headers else ""
        if all(d > 0 for d in d0) and (
            re.search(r"\b(?:time|day|hour|min|sec|wavelength|wavenumber|freq|dose|conc|age|x|step)\b", h0)
            or len(col_series) >= 2
        ):
            x_axis_col = c0

    curves: list[dict[str, Any]] = []
    start_c = 1 if (x_axis_col is not None and len(col_series) >= 2) else 0
    for c_i in range(start_c, len(col_series)):
        ys = col_series[c_i]
        if len(ys) < min_vertices:
            continue
        xs = x_axis_col[: len(ys)] if (x_axis_col is not None and len(x_axis_col) >= len(ys)) else [float(i) for i in range(len(ys))]
        hdr = col_headers[c_i] if c_i < len(col_headers) else f"Col_{c_i + 1}"
        cid = f"{sheet_prefix}{hdr}" if sheet_prefix else hdr
        fp = build_curve_fingerprint(
            xs,
            ys,
            source_file=source_file,
            container_format=container_format,
            curve_id=cid,
            context_label=f"{sheet_prefix}{hdr}".strip(":"),
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )
        if fp is not None:
            curves.append(fp)
    return curves


def extract_curves_from_file(
    target_path: str | Path,
    *,
    min_vertices: int = DEFAULT_MIN_VERTICES,
    min_quad_residual: float = DEFAULT_MIN_QUAD_RESIDUAL,
) -> tuple[str, list[dict[str, Any]]]:
    """Extract normalized curve fingerprints from `.pdf`, `.pzfx`, `.prism`, `.xlsx`, `.csv`/`.tsv`, or `.json`."""
    p = Path(target_path)
    raw_bytes = _read_regular_file_bounded(p, MAX_UPLOAD_FILE_BYTES)
    digest = sha256_bytes(raw_bytes)
    suffix = p.suffix.lower()

    if suffix == ".pdf":
        return digest, _extract_pdf_curves(
            raw_bytes,
            p.name,
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )

    if suffix == ".pzfx":
        return digest, _extract_pzfx_curves(
            raw_bytes,
            p.name,
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )

    if suffix == ".prism":
        validate_ooxml_zip_safety(raw_bytes)
        budget = {"total_bytes": 0}
        curves_p: list[dict[str, Any]] = []
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            for member in sorted(zf.namelist()):
                if member.lower().endswith(".csv") and "data/" in member.lower():
                    csv_bytes = _safe_zip_read(zf, member, budget=budget)
                    txt = csv_bytes.decode("utf-8-sig", errors="replace").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
                    try:
                        rows = [r for r in csv.reader(io.StringIO(txt)) if any(c.strip() for c in r)]
                    except csv.Error as exc:
                        raise SourceSecurityError(f"Malformed CSV in {p.name}::{member}: {exc}") from exc
                    if not rows:
                        continue
                    n_c = min(max(len(r) for r in rows), 64)
                    hdrs = [f"Col_{i + 1}" for i in range(n_c)]
                    cols: list[list[float]] = [[] for _ in range(n_c)]
                    for r in rows[:2000]:
                        for c_i in range(min(len(r), n_c)):
                            s_v = r[c_i].strip().rstrip("*")
                            if s_v and _NUM_RE.match(s_v):
                                fv = float(s_v)
                                if math.isfinite(fv):
                                    cols[c_i].append(fv)
                    curves_p.extend(
                        _extract_tabular_curves_from_columns(
                            hdrs,
                            cols,
                            source_file=p.name,
                            container_format="prism_zip",
                            sheet_prefix=f"{Path(member).stem}::",
                            min_vertices=min_vertices,
                            min_quad_residual=min_quad_residual,
                        )
                    )
        return digest, curves_p

    if suffix == ".xlsx":
        wb = parse_xlsx_bytes(raw_bytes, filename=p.name)
        curves_x: list[dict[str, Any]] = []
        for sh in wb.get("sheets", []):
            sname = str(sh.get("sheet") or "Sheet")
            cells = sh.get("cells") or {}
            max_r = min(int(sh.get("max_r") or 0), 2000)
            max_c = min(int(sh.get("max_c") or 0), 120)
            hdrs_x: list[str] = []
            cols_x: list[list[float]] = []
            for c_i in range(1, max_c + 1):
                c_let = idx_to_col(c_i)
                h_parts = []
                for hr in range(1, min(max_r, 3) + 1):
                    hc = cells.get((hr, c_i))
                    if hc and not hc.get("is_num") and hc.get("val"):
                        h_parts.append(str(hc["val"]).strip())
                hdrs_x.append(f"{c_let} ({' '.join(h_parts)})" if h_parts else c_let)
                vals_c: list[float] = []
                for r_i in range(1, max_r + 1):
                    cell = cells.get((r_i, c_i))
                    if cell and cell.get("is_num") and cell.get("val") is not None:
                        try:
                            fv = float(cell["val"])
                            if math.isfinite(fv):
                                vals_c.append(fv)
                        except (ValueError, OverflowError):
                            pass
                cols_x.append(vals_c)
            curves_x.extend(
                _extract_tabular_curves_from_columns(
                    hdrs_x,
                    cols_x,
                    source_file=p.name,
                    container_format="xlsx",
                    sheet_prefix=f"{sname}!",
                    min_vertices=min_vertices,
                    min_quad_residual=min_quad_residual,
                )
            )
        return digest, curves_x

    if suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        txt = raw_bytes.decode("utf-8-sig", errors="replace").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
        try:
            rows = [r for r in csv.reader(io.StringIO(txt), delimiter=delim) if any(c.strip() for c in r)]
        except csv.Error as exc:
            raise SourceSecurityError(f"Malformed CSV/TSV in {p.name}: {exc}") from exc
        if not rows:
            return digest, []
        max_c = min(max(len(r) for r in rows), 120)
        first_has_hdr = any(c.strip() and not _NUM_RE.match(c.strip()) for c in rows[0][:max_c])
        hdrs_c = [
            (rows[0][i].strip() if (first_has_hdr and i < len(rows[0]) and rows[0][i].strip()) else f"Col_{i + 1}")
            for i in range(max_c)
        ]
        start_r = 1 if first_has_hdr else 0
        cols_c: list[list[float]] = [[] for _ in range(max_c)]
        for r in rows[start_r:2000]:
            for c_i in range(min(len(r), max_c)):
                tok = r[c_i].strip()
                if tok and _NUM_RE.match(tok):
                    fv = float(tok)
                    if math.isfinite(fv):
                        cols_c[c_i].append(fv)
        return digest, _extract_tabular_curves_from_columns(
            hdrs_c,
            cols_c,
            source_file=p.name,
            container_format=suffix.lstrip("."),
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )

    if suffix == ".json":
        try:
            doc = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise SourceSecurityError(f"Malformed JSON in {p.name}: {exc}") from exc
        curves_j: list[dict[str, Any]] = []
        if isinstance(doc, dict):
            for k, v in doc.items():
                if isinstance(v, list) and len(v) >= min_vertices and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
                    try:
                        ys_j = [float(x) for x in v]
                    except (ValueError, OverflowError, TypeError):
                        continue
                    fp = build_curve_fingerprint(
                        [float(i) for i in range(len(ys_j))],
                        ys_j,
                        source_file=p.name,
                        container_format="json",
                        curve_id=str(k),
                        context_label=str(k),
                        min_vertices=min_vertices,
                        min_quad_residual=min_quad_residual,
                    )
                    if fp is not None:
                        curves_j.append(fp)
                elif (
                    isinstance(v, dict)
                    and isinstance(v.get("x"), list)
                    and isinstance(v.get("y"), list)
                    and all(isinstance(px, (int, float)) and not isinstance(px, bool) for px in v["x"])
                    and all(isinstance(py, (int, float)) and not isinstance(py, bool) for py in v["y"])
                ):
                    try:
                        xs_j = [float(x) for x in v["x"]]
                        ys_j2 = [float(y) for y in v["y"]]
                    except (ValueError, OverflowError, TypeError):
                        continue
                    fp = build_curve_fingerprint(
                        xs_j,
                        ys_j2,
                        source_file=p.name,
                        container_format="json",
                        curve_id=str(k),
                        context_label=str(v.get("label") or k),
                        min_vertices=min_vertices,
                        min_quad_residual=min_quad_residual,
                    )
                    if fp is not None:
                        curves_j.append(fp)
        return digest, curves_j

    raise SourceSecurityError(f"Unsupported file format for curve-reuse: {suffix}")


def _compare_two_fingerprints(
    a: dict[str, Any],
    b: dict[str, Any],
    *,
    rmse_tol: float,
    max_dev_tol: float,
    min_pearson_r: float,
    min_diff_r: float,
    allow_reflections: bool,
) -> dict[str, Any] | None:
    sig_a: list[float] = a["signature"]
    sig_b: list[float] = b["signature"]
    m = len(sig_a)
    diff_a = [sig_a[j + 1] - sig_a[j] for j in range(m - 1)]

    transforms: list[tuple[str, int, int, list[float]]] = [("IDENTITY", 1, 1, sig_b)]
    if allow_reflections:
        transforms.extend(
            [
                ("VERTICAL_FLIP", 1, -1, [1.0 - v for v in sig_b]),
                ("HORIZONTAL_MIRROR", -1, 1, list(reversed(sig_b))),
                ("ROTATE_180", -1, -1, [1.0 - v for v in reversed(sig_b)]),
            ]
        )

    best: dict[str, Any] | None = None
    for t_name, sx_sign, sy_sign, cand_b in transforms:
        sq_sum = 0.0
        max_dev = 0.0
        for ya, yb in zip(sig_a, cand_b, strict=True):
            d = abs(ya - yb)
            if d > max_dev:
                max_dev = d
            sq_sum += d * d
        if max_dev > max_dev_tol:
            continue
        rmse = math.sqrt(sq_sum / m)
        if rmse > rmse_tol:
            continue
        r_val = _pearson_corr(sig_a, cand_b)
        if r_val < min_pearson_r:
            continue
        diff_b = [cand_b[j + 1] - cand_b[j] for j in range(m - 1)]
        diff_r = _pearson_corr(diff_a, diff_b)
        if diff_r < min_diff_r:
            continue

        # Recover approximate raw affine transform x_B = scale_x * x_A + offset_x, y_B = scale_y * y_A + offset_y
        xa0, xa1 = a["raw_x_range"]
        xb0, xb1 = b["raw_x_range"]
        ya0, ya1 = a["raw_y_range"]
        yb0, yb1 = b["raw_y_range"]
        scale_x = sx_sign * ((xb1 - xb0) / max(1e-12, (xa1 - xa0)))
        offset_x = (xb0 - scale_x * xa0) if sx_sign > 0 else (xb1 - scale_x * xa0)
        scale_y = sy_sign * ((yb1 - yb0) / max(1e-12, (ya1 - ya0)))
        offset_y = (yb0 - scale_y * ya0) if sy_sign > 0 else (yb1 - scale_y * ya0)

        cand = {
            "transform": t_name,
            "rmse": round(rmse, 6),
            "max_abs_dev": round(max_dev, 6),
            "pearson_r": round(r_val, 6),
            "diff_pearson_r": round(diff_r, 6),
            "affine_map_a_to_b": {
                "scale_x": round(scale_x, 6),
                "offset_x": round(offset_x, 6),
                "scale_y": round(scale_y, 6),
                "offset_y": round(offset_y, 6),
            },
        }
        if best is None or cand["rmse"] < best["rmse"]:
            best = cand
    return best


def scan_curve_reuse_files(
    targets: Sequence[str | Path],
    *,
    min_vertices: int = DEFAULT_MIN_VERTICES,
    rmse_tol: float = DEFAULT_RMSE_TOL,
    max_dev_tol: float = DEFAULT_MAX_DEV_TOL,
    min_pearson_r: float = DEFAULT_MIN_PEARSON_R,
    min_diff_r: float = DEFAULT_MIN_DIFF_R,
    min_quad_residual: float = DEFAULT_MIN_QUAD_RESIDUAL,
    allow_reflections: bool = True,
) -> dict[str, Any]:
    """Scan one or more `.pdf/.pzfx/.prism/.xlsx/.csv/.tsv/.json` files (or directories) for affine curve reuse."""
    if min_vertices < 6 or min_vertices > 2000:
        raise ValueError("min_vertices must lie in [6, 2000]")
    if not (0.0 < rmse_tol <= 0.10) or not (0.0 < max_dev_tol <= 0.25):
        raise ValueError("rmse_tol must lie in (0, 0.10] and max_dev_tol in (0, 0.25]")

    resolved_files: list[Path] = []
    seen_file_keys: set[tuple[int, int]] = set()
    seen_resolved_paths: set[Path] = set()
    files_dropped = 0

    def _try_register_file(cand: Path) -> None:
        nonlocal files_dropped
        if cand.is_symlink():
            return
        try:
            st = os.lstat(cand)
        except OSError:
            return
        if not stat.S_ISREG(st.st_mode):
            return
        fkey = (st.st_dev, st.st_ino)
        rpath = cand.resolve(strict=False)
        if fkey in seen_file_keys or rpath in seen_resolved_paths:
            return
        if len(resolved_files) >= MAX_FILES_IN_SCAN:
            files_dropped += 1
            return
        seen_file_keys.add(fkey)
        seen_resolved_paths.add(rpath)
        resolved_files.append(cand)

    for t in targets:
        p = Path(t)
        if p.is_symlink():
            raise SourceSecurityError(f"Symlink target rejected: {p}")
        if p.is_dir():
            for root_s, dirnames, filenames in os.walk(p, topdown=True, followlinks=False):
                root_p = Path(root_s)
                # Prune symlinked subdirectories explicitly across all Python 3.10+ versions
                dirnames[:] = sorted(d for d in dirnames if not (root_p / d).is_symlink())
                for fn in sorted(filenames):
                    child = root_p / fn
                    if child.suffix.lower() in _SUPPORTED_SUFFIXES:
                        _try_register_file(child)
        else:
            if not p.exists():
                raise SourceSecurityError(f"Target file does not exist: {p}")
            _try_register_file(p)

    if not resolved_files:
        raise SourceSecurityError("No eligible files found for curve-reuse scan.")

    file_summaries: list[dict[str, Any]] = []
    all_curves: list[dict[str, Any]] = []
    seen_digests: set[str] = set()
    duplicate_files_skipped = 0
    curves_dropped = 0

    for fp in resolved_files:
        digest, extracted = extract_curves_from_file(
            fp,
            min_vertices=min_vertices,
            min_quad_residual=min_quad_residual,
        )
        if digest in seen_digests:
            duplicate_files_skipped += 1
            continue
        seen_digests.add(digest)
        room = max(0, MAX_TOTAL_CURVES - len(all_curves))
        kept = extracted[:room]
        curves_dropped += max(0, len(extracted) - len(kept))
        all_curves.extend(kept)
        file_summaries.append(
            {
                "file": fp.name,
                "sha256": digest,
                "eligible_curves_extracted": len(kept),
                "eligible_curves_dropped": max(0, len(extracted) - len(kept)),
            }
        )

    if len(all_curves) < 2:
        inc_reason = "cap_truncated" if (files_dropped > 0 or curves_dropped > 0) else "fewer_than_2_eligible_curves"
        return {
            "status": CURVE_STATUS_INCONCLUSIVE,
            "inconclusive_reason": inc_reason,
            "files_scanned": len(file_summaries),
            "duplicate_files_skipped": duplicate_files_skipped,
            "files_dropped": files_dropped,
            "eligible_curves_total": len(all_curves),
            "curves_dropped": curves_dropped,
            "reuse_match_count": 0,
            "shared_baseline_or_source_match_count": 0,
            "absence_of_match_does_not_imply_authenticity": True,
            "files": file_summaries,
            "reuse_matches": [],
            "shared_baseline_or_source_matches": [],
            "epistemic_three_part_note": {
                "observed_facts": f"Extracted {len(all_curves)} complexity-eligible curve(s) across {len(file_summaries)} unique file(s); at least 2 curves are required for pairwise comparison.",
                "mathematical_tests": f"64-point affine-normalized [0, 1]^2 signature with quadratic-residual gate >= {min_quad_residual}.",
                "benign_explanations": list(CURVE_REUSE_BENIGN_EXPLANATIONS),
            },
        }

    reuse_matches: list[dict[str, Any]] = []
    shared_or_source_matches: list[dict[str, Any]] = []

    n_c = len(all_curves)
    for i in range(n_c):
        ca = all_curves[i]
        for j in range(i + 1, n_c):
            cb = all_curves[j]
            # Skip ONLY comparing a Prism Subcolumn directly against its own derived ::GroupMean in the exact same column
            if (
                ca["source_file"] == cb["source_file"]
                and ca["container_format"] == "pzfx_xml"
                and ca["curve_id"].rsplit("::", 1)[0] == cb["curve_id"].rsplit("::", 1)[0]
                and (ca["curve_id"].endswith("::GroupMean") or cb["curve_id"].endswith("::GroupMean"))
            ):
                continue

            cmp_res = _compare_two_fingerprints(
                ca,
                cb,
                rmse_tol=rmse_tol,
                max_dev_tol=max_dev_tol,
                min_pearson_r=min_pearson_r,
                min_diff_r=min_diff_r,
                allow_reflections=allow_reflections,
            )
            if cmp_res is None:
                continue

            is_cross_format_source = (
                ca["container_format"] == "pdf_vector" and cb["container_format"] != "pdf_vector"
            ) or (cb["container_format"] == "pdf_vector" and ca["container_format"] != "pdf_vector")

            # Prevent a shared "Vehicle/Control" legend inside a multi-curve PDF panel from masking copied drug curves!
            a_ctrl = bool(_SHARED_CONTROL_RE.search(f"{ca['curve_id']} {ca['context_label']}")) and (
                ca["container_format"] != "pdf_vector" or int(ca.get("panel_curve_multiplicity", 1)) == 1
            )
            b_ctrl = bool(_SHARED_CONTROL_RE.search(f"{cb['curve_id']} {cb['context_label']}")) and (
                cb["container_format"] != "pdf_vector" or int(cb.get("panel_curve_multiplicity", 1)) == 1
            )
            both_control_labeled = a_ctrl and b_ctrl

            classification = (
                CURVE_STATUS_SHARED_BASELINE
                if (is_cross_format_source or both_control_labeled)
                else CURVE_STATUS_REUSE_OBSERVED
            )

            pair_entry = {
                "classification": classification,
                "cross_file": ca["source_file"] != cb["source_file"],
                "curve_a": {
                    "file": ca["source_file"],
                    "format": ca["container_format"],
                    "curve_id": ca["curve_id"],
                    "context_label": ca["context_label"],
                    "vertex_count": ca["vertex_count"],
                    "bbox": ca["bbox"],
                    "quad_residual_rmse": ca["quad_residual_rmse"],
                    "slope_turns": ca["slope_turns"],
                },
                "curve_b": {
                    "file": cb["source_file"],
                    "format": cb["container_format"],
                    "curve_id": cb["curve_id"],
                    "context_label": cb["context_label"],
                    "vertex_count": cb["vertex_count"],
                    "bbox": cb["bbox"],
                    "quad_residual_rmse": cb["quad_residual_rmse"],
                    "slope_turns": cb["slope_turns"],
                },
                "metrics": cmp_res,
                "epistemic_three_part_note": {
                    "observed_facts": (
                        f"Trajectory '{ca['source_file']}::{ca['curve_id']}' (n={ca['vertex_count']}) and "
                        f"'{cb['source_file']}::{cb['curve_id']}' (n={cb['vertex_count']}) match under "
                        f"{cmp_res['transform']} affine normalization with RMSE={cmp_res['rmse']:.5f}, "
                        f"max_abs_dev={cmp_res['max_abs_dev']:.5f}, Pearson r={cmp_res['pearson_r']:.6f}, "
                        f"and first-difference wiggle r={cmp_res['diff_pearson_r']:.6f}."
                    ),
                    "mathematical_tests": (
                        f"64-point abscissa-resampled [0, 1]^2 affine fingerprint with quadratic-residual gate "
                        f">= {min_quad_residual}, RMSE <= {rmse_tol}, L_inf <= {max_dev_tol}, and first-difference "
                        f"correlation >= {min_diff_r}."
                    ),
                    "benign_explanations": list(CURVE_REUSE_BENIGN_EXPLANATIONS),
                },
            }

            if classification == CURVE_STATUS_SHARED_BASELINE:
                shared_or_source_matches.append(pair_entry)
            else:
                reuse_matches.append(pair_entry)

    inconclusive_reason: str | None = None
    if reuse_matches:
        top_status = CURVE_STATUS_REUSE_OBSERVED
    elif files_dropped > 0 or curves_dropped > 0:
        top_status = CURVE_STATUS_INCONCLUSIVE
        inconclusive_reason = "cap_truncated"
    elif shared_or_source_matches:
        top_status = CURVE_STATUS_SHARED_BASELINE
    else:
        top_status = CURVE_STATUS_CLEAN

    public_curves = [
        {k: v for k, v in c.items() if k != "signature"}
        for c in all_curves[:200]
    ]

    return {
        "status": top_status,
        "inconclusive_reason": inconclusive_reason,
        "files_scanned": len(file_summaries),
        "duplicate_files_skipped": duplicate_files_skipped,
        "files_dropped": files_dropped,
        "eligible_curves_total": len(all_curves),
        "curves_dropped": curves_dropped,
        "pairwise_comparisons": (n_c * (n_c - 1)) // 2,
        "reuse_match_count": len(reuse_matches),
        "shared_baseline_or_source_match_count": len(shared_or_source_matches),
        "absence_of_match_does_not_imply_authenticity": True,
        "files": file_summaries,
        "reuse_matches": reuse_matches,
        "shared_baseline_or_source_matches": shared_or_source_matches,
        "curves_preview": public_curves,
        "epistemic_three_part_note": {
            "observed_facts": (
                f"Evaluated {len(all_curves)} complexity-eligible curves across {len(file_summaries)} file(s) "
                f"({(n_c * (n_c - 1)) // 2} pairs): observed {len(reuse_matches)} unexplained affine-equivalent "
                f"pair(s) and {len(shared_or_source_matches)} shared-baseline/source-correspondence pair(s)."
            ),
            "mathematical_tests": (
                f"64-point abscissa-resampled [0, 1]^2 affine signature across dihedral symmetries with "
                f"quadratic-residual gate >= {min_quad_residual}, RMSE <= {rmse_tol}, L_inf <= {max_dev_tol}, "
                f"and first-difference correlation >= {min_diff_r}."
            ),
            "benign_explanations": list(CURVE_REUSE_BENIGN_EXPLANATIONS),
        },
    }
