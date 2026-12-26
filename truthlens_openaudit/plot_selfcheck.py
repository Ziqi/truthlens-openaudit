# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Multi-panel vector bar+dot+errorbar geometric self-consistency (`plot_selfcheck`).

Pure Python >= 3.10 standard library (`zlib`, `re`, `math`, `statistics`) only:
  - Bounded streaming decompression of PDF `/FlateDecode` content streams (single <= 32 MiB, cumulative <= 64 MiB).
  - Full 2D affine Current Transformation Matrix stack (`q`, `Q`, `cm`) and page `/Rotate` support.
  - Rectangular `W` / `W*` clipping-path bounding-box (`Clip BBox`) tracking and automatic multi-panel
    spatial segmentation (`Panel Segmentation`).
  - Recursive `/XObject /Form` (`Do`) CTM matrix-stack expansion with cycle detection and strict
    recursion depth guard (`<= 8`).
  - Strict zero-false-positive abstention: returns `INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY` on arbitrary
    non-rectangular Bezier clipping masks, macroscopic Bezier curves (e.g., violin contours, smooth
    splines, or freeform illustrations), unresolvable XObjects, or cyclic / depth > 8 Form XObjects.
  - Verifies dimensionless intra-plot arithmetic self-consistency per panel on `Bar + Dot + ErrorBar`
    charts across `SEM`, sample `SD [N-1]`, population `SD [N]`, and `95% CI` (`t` and normal).
"""

from __future__ import annotations

import math
import re
import statistics
import zlib
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import MAX_UPLOAD_FILE_BYTES, SourceSecurityError, sha256_bytes
from truthlens_openaudit.stat_verify import reg_incomplete_beta

PLOT_STATUS_CONSISTENT = "CONSISTENT_GEOMETRY"
PLOT_STATUS_MISMATCH = "GEOMETRIC_BAR_DOT_MISMATCH"
PLOT_STATUS_INCONCLUSIVE_COMPLEX = "INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY"
PLOT_STATUS_INCONCLUSIVE_NO_PLOT = "INCONCLUSIVE_NO_ELIGIBLE_BAR_DOT_PANEL"

MAX_PDF_STREAM_DECOMP_BYTES = 32 * 1024 * 1024
MAX_PDF_CUMULATIVE_DECOMP_BYTES = 64 * 1024 * 1024
MAX_PDF_STREAMS = 4_096
MAX_OBJSTM_STREAMS = 1_024
MAX_OBJSTM_OBJECTS_PER_STREAM = 8_192
MAX_OBJSTM_TOTAL_OBJECTS = 65_536
MAX_XREF_ENTRIES = 262_144
MAX_FORM_XOBJECT_DEPTH = 8
MAX_FORM_XOBJECT_EXPANSIONS = 512
MAX_TOTAL_FORM_XOBJECT_EXPANSIONS = 16_384
MAX_SCENE_PRIMITIVES = 100_000
MAX_BG_FILTER_RECTS = 2_000

_PDF_ROTATE_RE = re.compile(rb"/Rotate\s+(-?\d{1,9})\b")
_PDF_STREAM_KW_RE = re.compile(rb"stream(?:\r\n|\n)")
_PDF_OBJ_HEADER_RE = re.compile(rb"\b(\d{1,10})\s+(\d{1,6})\s+obj\b")
_PDF_END_OBJ_RE = re.compile(rb"\bendobj\b")
_PDF_DIRECT_LEN_RE = re.compile(rb"/Length\s+(\d{1,12})\b(?!\s+\d+\s+R\b)")
_PDF_SUBTYPE_IGNORE_RE = re.compile(rb"/Subtype\s*/(?:XML|Type1C|CIDFontType0C|OpenType)\b")
_PDF_SUBTYPE_IMAGE_RE = re.compile(rb"/Subtype\s*/Image\b")
_PDF_SUBTYPE_FORM_RE = re.compile(rb"/Subtype\s*/Form\b")
_PDF_TYPE_METADATA_RE = re.compile(rb"/Type\s*/Metadata\b")
_PDF_TYPE_OBJSTM_RE = re.compile(rb"/Type\s*/ObjStm\b")
_PDF_TYPE_XREF_RE = re.compile(rb"/Type\s*/XRef\b")
_PDF_TYPE_PAGE_RE = re.compile(rb"/Type\s*/Page\b(?![A-Za-z])")
_PDF_OBJSTM_N_RE = re.compile(rb"/N\s+(\d{1,10})\b")
_PDF_OBJSTM_FIRST_RE = re.compile(rb"/First\s+(\d{1,12})\b")
_PDF_XREF_W_RE = re.compile(rb"/W\s*\[\s*(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})\s*\]")
_PDF_XREF_INDEX_RE = re.compile(rb"/Index\s*\[\s*([0-9\s]+?)\s*\]")
_PDF_XREF_SIZE_RE = re.compile(rb"/Size\s+(\d{1,10})\b")
_PDF_DECODEPARMS_RE = re.compile(rb"/DecodeParms\s*<<(.*?)>>", re.DOTALL)
_PDF_PREDICTOR_RE = re.compile(rb"/Predictor\s+(\d{1,4})\b")
_PDF_COLUMNS_RE = re.compile(rb"/Columns\s+(\d{1,10})\b")
_PDF_COLORS_RE = re.compile(rb"/Colors\s+(\d{1,6})\b")
_PDF_BPC_RE = re.compile(rb"/BitsPerComponent\s+(\d{1,4})\b")
_PDF_MATRIX_RE = re.compile(rb"/Matrix\s*\[\s*([^\]]+)\]")
_PDF_MATRIX_REF_RE = re.compile(rb"/Matrix\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_BBOX_RE = re.compile(rb"/BBox\s*\[\s*([^\]]+)\]")
_PDF_BBOX_REF_RE = re.compile(rb"/BBox\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_RES_REF_RE = re.compile(rb"/Resources\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_PARENT_REF_RE = re.compile(rb"/Parent\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_XOBJECT_DICT_RE = re.compile(rb"/XObject\s*<<(.*?)>>", re.DOTALL)
_PDF_XOBJECT_REF_RE = re.compile(rb"/XObject\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_CONTENTS_ARR_RE = re.compile(rb"/Contents\s*\[([^\]]+)\]", re.DOTALL)
_PDF_CONTENTS_REF_RE = re.compile(rb"/Contents\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_OBJ_REF_RE = re.compile(rb"\b(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_NAME_REF_RE = re.compile(rb"/([A-Za-z0-9_.-]+)\s+(\d{1,10})\s+(\d{1,6})\s+R\b")
_PDF_COMMENT_RE = re.compile(rb"%[^\r\n]*")

_SCENE_TOKEN_RE = re.compile(
    r"\((?:\\.|[^\\()])*\)"
    r"|[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"|/[A-Za-z0-9_.-]+"
    r"|\[|\]"
    r"|[A-Za-z*']+"
)

PLOT_ALT_EXPLANATIONS_EN: tuple[str, ...] = (
    "Logarithmic, square-root, or broken/discontinuous y-axes nonlinearly transform physical coordinates relative to linear Euclidean distances.",
    "Exact overplotting (two identical replicate values stacked at the exact same marker coordinate without horizontal jitter) reduces visible marker count relative to spreadsheet N.",
    "Bars may represent geometric means or medians with interquartile-range (IQR) whiskers rather than arithmetic mean +/- SEM/SD.",
    "Stroke line-width, marker anchor offsets, or post-export Illustrator alignment nudges can introduce ~1–2% visual coordinate shifts.",
)

# Cache of exact two-tailed 95% Student t multipliers for arbitrary df >= 1 (eliminates df=21 5.8% cliff!)
_T95_CRIT: dict[int, float] = {
    1: 12.7062047364, 2: 4.3026527299, 3: 3.1824463053, 4: 2.7764451052, 5: 2.5705818366,
    6: 2.4469118511, 7: 2.3646242516, 8: 2.3060041352, 9: 2.2621571628, 10: 2.2281388520,
    11: 2.2009851601, 12: 2.1788128297, 13: 2.1603686565, 14: 2.1447866879, 15: 2.1314495455,
    16: 2.1199052992, 17: 2.1098155778, 18: 2.1009220402, 19: 2.0930240544, 20: 2.0859634473,
}


def exact_t95_critical(df: int | float) -> float:
    """Compute exact two-tailed t_{0.975, df} for ANY df >= 1 via reg_incomplete_beta bisection."""
    if df < 1:
        return 12.7062047364
    if isinstance(df, int) and df in _T95_CRIT:
        return _T95_CRIT[df]
    df_f = float(df)
    if df_f > 1.0e7:
        return 1.959963984540054
    a_half = 0.5 * df_f
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if reg_incomplete_beta(mid, a_half, 0.5) < 0.05:
            lo = mid
        else:
            hi = mid
    x_star = max(1.0e-300, 0.5 * (lo + hi))
    t_val = math.sqrt(df_f * (1.0 - x_star) / x_star)
    if isinstance(df, int) and len(_T95_CRIT) < 2048:
        _T95_CRIT[df] = t_val
    return t_val

ClipBox = tuple[float, float, float, float]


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


def _is_orthogonal_ctm(ctm: tuple[float, ...]) -> bool:
    """Return True iff CTM is axis-preserving (pure scale/translation or 90-degree rotation)."""
    a, b, c, d, _, _ = ctm
    return (abs(b) <= 1e-5 and abs(c) <= 1e-5) or (abs(a) <= 1e-5 and abs(d) <= 1e-5)


def _rotate_point(x: float, y: float, rotate_deg: int) -> tuple[float, float]:
    r = rotate_deg % 360
    if r == 90:
        return (y, -x)
    if r == 180:
        return (-x, -y)
    if r == 270:
        return (-y, x)
    return (x, y)


def _unescape_pdf_literal(lit: str) -> str:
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


def _intersect_clip(c1: ClipBox | None, c2: ClipBox) -> ClipBox:
    if c1 is None:
        return c2
    return (max(c1[0], c2[0]), max(c1[1], c2[1]), min(c1[2], c2[2]), min(c1[3], c2[3]))


def _quantize_clip_tag(clip: ClipBox | None) -> ClipBox | None:
    if clip is None:
        return None
    w = clip[2] - clip[0]
    h = clip[3] - clip[1]
    if w <= 0.0 or h <= 0.0:
        return clip
    # Treat full-page outer clip masks (>= 480 pt wide and >= 480 pt tall) as page-level (None)
    if w >= 480.0 and h >= 480.0:
        return None
    return (
        round(clip[0] / 2.0) * 2.0,
        round(clip[1] / 2.0) * 2.0,
        round(clip[2] / 2.0) * 2.0,
        round(clip[3] / 2.0) * 2.0,
    )


def _bboxes_overlap(a: ClipBox, b: ClipBox, margin: float = 0.0) -> bool:
    return not (
        a[2] < b[0] - margin
        or a[0] > b[2] + margin
        or a[3] < b[1] - margin
        or a[1] > b[3] + margin
    )


def _decompress_pdf_flate_limited(comp_bytes: bytes, limit: int = MAX_PDF_STREAM_DECOMP_BYTES) -> bytes:
    decomp = zlib.decompressobj()
    out = decomp.decompress(comp_bytes, limit + 1)
    if len(out) > limit or decomp.unconsumed_tail:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte decompression safety cap")
    out += decomp.flush(limit + 1 - len(out))
    if len(out) > limit:
        raise SourceSecurityError(f"PDF FlateDecode stream exceeded {limit} byte decompression safety cap")
    return out


def _parse_float_tuple(raw: bytes, expected_len: int) -> tuple[float, ...] | None:
    parts = raw.decode("latin-1", errors="ignore").split()
    if len(parts) != expected_len:
        return None
    try:
        vals = tuple(float(p) for p in parts)
    except ValueError:
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    return vals


def _extract_xobject_refs(blob: bytes) -> dict[str, tuple[int, int]]:
    refs: dict[str, tuple[int, int]] = {}
    for m_xd in _PDF_XOBJECT_DICT_RE.finditer(blob):
        for m_ref in _PDF_NAME_REF_RE.finditer(m_xd.group(1)):
            name = "/" + m_ref.group(1).decode("latin-1", errors="ignore")
            refs[name] = (int(m_ref.group(2)), int(m_ref.group(3)))
    return refs


def _filter_background_canvas_rects(
    rects: list[tuple[float, float, float, float, ClipBox | None]],
) -> list[tuple[float, float, float, float, ClipBox | None]]:
    """Remove wide axes/panel background canvas rectangles that horizontally enclose >=2 narrower bars."""
    if len(rects) < 3 or len(rects) > MAX_BG_FILTER_RECTS:
        return rects
    kept: list[tuple[float, float, float, float, ClipBox | None]] = []
    for idx, r in enumerate(rects):
        rx, ry, rw, rh, _ = r
        if rw >= 60.0 and rh >= 40.0:
            enclosed = sum(
                1
                for j, o in enumerate(rects)
                if j != idx
                and o[2] < 0.55 * rw
                and rx - 1.5 <= o[0]
                and (o[0] + o[2]) <= (rx + rw + 1.5)
                and ry - 2.0 <= o[1] <= (ry + rh + 2.0)
            )
            if enclosed >= 2:
                continue
        kept.append(r)
    return kept


def _apply_pdf_stream_predictor(raw: bytes, hdr: bytes) -> bytes:
    """Undo ISO 32000-1 §7.4.4.4 `/DecodeParms` TIFF (`2`) or PNG (`10..15`) scanline predictors."""
    m_dp = _PDF_DECODEPARMS_RE.search(hdr)
    if m_dp is None:
        return raw
    dp = m_dp.group(1)
    m_pred = _PDF_PREDICTOR_RE.search(dp)
    if m_pred is None:
        return raw
    predictor = int(m_pred.group(1))
    if predictor <= 1:
        return raw

    m_col = _PDF_COLUMNS_RE.search(dp)
    columns = int(m_col.group(1)) if m_col else 1
    m_clr = _PDF_COLORS_RE.search(dp)
    colors = int(m_clr.group(1)) if m_clr else 1
    m_bpc = _PDF_BPC_RE.search(dp)
    bpc = int(m_bpc.group(1)) if m_bpc else 8
    if not (1 <= columns <= 65536 and 1 <= colors <= 16 and bpc in (1, 2, 4, 8, 16)):
        return raw

    bpp = max(1, (colors * bpc + 7) // 8)
    row_len = (columns * colors * bpc + 7) // 8
    if row_len <= 0:
        return raw

    if predictor == 2:
        if bpc != 8 or len(raw) < row_len:
            return raw
        out = bytearray(raw)
        n_rows = len(out) // row_len
        for r in range(n_rows):
            base = r * row_len
            for i in range(bpp, row_len):
                out[base + i] = (out[base + i] + out[base + i - bpp]) & 0xFF
        return bytes(out)

    if 10 <= predictor <= 15:
        stride = 1 + row_len
        if len(raw) < stride:
            return raw
        n_rows = len(raw) // stride
        out_rows = bytearray(n_rows * row_len)
        prev = bytearray(row_len)
        for r in range(n_rows):
            src_off = r * stride
            ftype = raw[src_off]
            cur = bytearray(raw[src_off + 1 : src_off + stride])
            if ftype == 1:  # PNG Sub
                for i in range(bpp, row_len):
                    cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
            elif ftype == 2:  # PNG Up
                for i in range(row_len):
                    cur[i] = (cur[i] + prev[i]) & 0xFF
            elif ftype == 3:  # PNG Average
                for i in range(row_len):
                    a = cur[i - bpp] if i >= bpp else 0
                    cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 0xFF
            elif ftype == 4:  # PNG Paeth
                for i in range(row_len):
                    a = cur[i - bpp] if i >= bpp else 0
                    b = prev[i]
                    c = prev[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa = abs(p - a)
                    pb = abs(p - b)
                    pc = abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    cur[i] = (cur[i] + pr) & 0xFF
            dst_off = r * row_len
            out_rows[dst_off : dst_off + row_len] = cur
            prev = cur
        return bytes(out_rows)

    return raw


def _decode_pdf_stream_payload(
    hdr: bytes,
    body: bytes,
    *,
    single_stream_limit: int,
    remaining_budget: int,
) -> bytes | None:
    """Decompress a single `/FlateDecode` or uncompressed PDF stream safely without corrupting `0x0a`/`0x0d` Adler-32."""
    if b"/FlateDecode" in hdr:
        if b"/ASCII85Decode" in hdr or b"/LZWDecode" in hdr or b"/DCTDecode" in hdr:
            return None
        if remaining_budget <= 0:
            raise SourceSecurityError("Cumulative PDF stream decompression exceeded 64 MiB safety cap")
        cap = min(single_stream_limit, remaining_budget)
        try:
            dec = _decompress_pdf_flate_limited(body, cap)
        except zlib.error:
            stripped = body.strip(b"\r\n")
            if stripped == body:
                return None
            try:
                dec = _decompress_pdf_flate_limited(stripped, cap)
            except zlib.error:
                return None
        return _apply_pdf_stream_predictor(dec, hdr)

    if b"/Filter" not in hdr:
        if len(body) > single_stream_limit:
            raise SourceSecurityError(f"Uncompressed PDF stream exceeds {single_stream_limit} byte cap")
        if len(body) > remaining_budget:
            raise SourceSecurityError("Cumulative PDF stream size exceeded 64 MiB safety cap")
        return body

    return None


def parse_pdf_xref_stream_entries(hdr: bytes, decoded: bytes) -> dict[int, tuple[int, int, int]]:
    """Decode ISO 32000-1 §7.5.8 `/Type /XRef` cross-reference stream entries `obj_num -> (type, field2, field3)`."""
    m_w = _PDF_XREF_W_RE.search(hdr)
    if m_w is None:
        return {}
    w1, w2, w3 = int(m_w.group(1)), int(m_w.group(2)), int(m_w.group(3))
    entry_size = w1 + w2 + w3
    if entry_size <= 0 or w1 > 8 or w2 > 8 or w3 > 8:
        return {}

    m_size = _PDF_XREF_SIZE_RE.search(hdr)
    total_size = int(m_size.group(1)) if m_size else (len(decoded) // entry_size)
    m_idx = _PDF_XREF_INDEX_RE.search(hdr)
    subsections: list[tuple[int, int]] = []
    if m_idx is not None:
        raw_idx_toks = m_idx.group(1).split()
        if any((not t.isdigit()) or len(t) > 12 for t in raw_idx_toks):
            return {}
        idx_parts = [int(t) for t in raw_idx_toks]
        if len(idx_parts) >= 2 and len(idx_parts) % 2 == 0:
            for i in range(0, len(idx_parts), 2):
                subsections.append((idx_parts[i], idx_parts[i + 1]))
    if not subsections:
        subsections = [(0, max(0, total_size))]

    if sum(cnt for _, cnt in subsections) > MAX_XREF_ENTRIES:
        raise SourceSecurityError(f"PDF XRef stream entry count exceeds {MAX_XREF_ENTRIES} safety cap")

    entries: dict[int, tuple[int, int, int]] = {}
    cursor = 0
    n_len = len(decoded)
    for start_obj, count in subsections:
        for k in range(count):
            if cursor + entry_size > n_len:
                return entries
            etype = int.from_bytes(decoded[cursor : cursor + w1], "big") if w1 > 0 else 1
            f2 = int.from_bytes(decoded[cursor + w1 : cursor + w1 + w2], "big") if w2 > 0 else 0
            f3 = int.from_bytes(decoded[cursor + w1 + w2 : cursor + entry_size], "big") if w3 > 0 else 0
            if etype in (0, 1, 2):
                entries[start_obj + k] = (etype, f2, f3)
            cursor += entry_size
    return entries


def unpack_pdf_object_stream_bytes(hdr: bytes, decoded: bytes) -> list[tuple[int, int, bytes]]:
    """Unpack ISO 32000-1 §7.5.7 `/Type /ObjStm` compressed objects into `[(obj_num, index_in_stm, obj_bytes), ...]`."""
    m_n = _PDF_OBJSTM_N_RE.search(hdr)
    m_first = _PDF_OBJSTM_FIRST_RE.search(hdr)
    if m_n is None or m_first is None:
        return []
    n_objs = int(m_n.group(1))
    first_off = int(m_first.group(1))
    if n_objs <= 0 or first_off < 0 or first_off > len(decoded):
        return []
    if n_objs > MAX_OBJSTM_OBJECTS_PER_STREAM:
        raise SourceSecurityError(
            f"PDF /ObjStm object count ({n_objs}) exceeds {MAX_OBJSTM_OBJECTS_PER_STREAM} per-stream safety cap"
        )

    prolog = _PDF_COMMENT_RE.sub(b" ", decoded[:first_off])
    toks = prolog.split()
    if len(toks) < 2 * n_objs:
        return []

    indexed_pairs: list[tuple[int, int, int]] = []  # (rel_offset, index_in_stm, obj_num)
    payload_len = len(decoded) - first_off
    for idx_i in range(n_objs):
        t_onum, t_roff = toks[2 * idx_i], toks[2 * idx_i + 1]
        if len(t_onum) > 12 or len(t_roff) > 12:
            return []
        try:
            onum = int(t_onum)
            roff = int(t_roff)
        except ValueError:
            return []
        if onum <= 0 or roff < 0 or roff > payload_len:
            return []
        indexed_pairs.append((roff, idx_i, onum))

    if not indexed_pairs:
        return []
    indexed_pairs.sort(key=lambda item: (item[0], item[1]))

    unpacked: list[tuple[int, int, bytes]] = []
    n_valid = len(indexed_pairs)
    for k, (roff, idx_i, onum) in enumerate(indexed_pairs):
        abs_start = first_off + roff
        abs_end = (first_off + indexed_pairs[k + 1][0]) if (k + 1 < n_valid) else len(decoded)
        if abs_end >= abs_start:
            unpacked.append((onum, idx_i, decoded[abs_start:abs_end]))
    unpacked.sort(key=lambda item: item[1])
    return unpacked


def parse_pdf_vector_scene(
    pdf_bytes: bytes,
    *,
    single_stream_limit: int = MAX_PDF_STREAM_DECOMP_BYTES,
    decompose_stroked_frames: bool = True,
) -> dict[str, Any]:
    """Parse PDF content streams (incl. PDF 1.5+ `/ObjStm` & `/XRef`), `W/W*` clips, and recursive `/Form` `Do` (`<= 8`)."""
    if len(pdf_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("PDF exceeds 32 MiB single-file limit")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SourceSecurityError("Input is not a valid %PDF- document")

    # 1. Locate all stream..endstream spans sequentially, honoring direct `/Length` to avoid binary `endstream` / `0x0d` traps
    stream_records: list[tuple[tuple[int, int] | None, bytes, int, int, bytes]] = []
    pos = 0
    prev_boundary = 0
    n_bytes = len(pdf_bytes)
    while pos < n_bytes:
        m_kw = _PDF_STREAM_KW_RE.search(pdf_bytes, pos)
        if m_kw is None:
            break
        kw_pos = m_kw.start()
        if kw_pos >= 3 and pdf_bytes[kw_pos - 3 : kw_pos] == b"end":
            pos = m_kw.end()
            continue
        data_start = m_kw.end()

        prefix_slice = pdf_bytes[max(prev_boundary, kw_pos - 65536) : kw_pos]
        obj_matches = list(_PDF_OBJ_HEADER_RE.finditer(prefix_slice))
        if obj_matches:
            last_om = obj_matches[-1]
            s_oid: tuple[int, int] | None = (int(last_om.group(1)), int(last_om.group(2)))
            s_hdr = prefix_slice[last_om.end() :]
        else:
            s_oid = None
            s_hdr = prefix_slice

        end_idx = -1
        data_end = -1
        m_len = _PDF_DIRECT_LEN_RE.search(s_hdr)
        if m_len is not None:
            decl_len = int(m_len.group(1))
            cand = data_start + decl_len
            if 0 <= decl_len <= n_bytes and cand <= n_bytes:
                tail = pdf_bytes[cand : cand + 16]
                for pfx in (b"endstream", b"\nendstream", b"\r\nendstream", b"\rendstream"):
                    if tail.startswith(pfx):
                        data_end = cand
                        end_idx = cand + len(pfx) - 9
                        break

        if end_idx == -1:
            end_idx = pdf_bytes.find(b"endstream", data_start)
            if end_idx == -1:
                break
            data_end = end_idx
            if data_end > data_start and pdf_bytes[data_end - 1 : data_end] == b"\n":
                data_end -= 1
                if data_end > data_start and pdf_bytes[data_end - 1 : data_end] == b"\r":
                    data_end -= 1
            elif data_end > data_start and pdf_bytes[data_end - 1 : data_end] == b"\r":
                data_end -= 1

        if len(stream_records) + 1 > MAX_PDF_STREAMS:
            raise SourceSecurityError(f"PDF stream count exceeds {MAX_PDF_STREAMS} limit")
        stream_records.append((s_oid, s_hdr, data_start, data_end, pdf_bytes[data_start:data_end]))
        prev_boundary = end_idx + 9
        pos = end_idx + 9

    # Build a header-only view with binary stream payloads blanked out for safe metadata/XObject indexing
    if stream_records:
        chunks: list[bytes] = []
        last_i = 0
        for _, _, ds, de, _ in stream_records:
            chunks.append(pdf_bytes[last_i:ds])
            chunks.append(b" ")
            last_i = de
        chunks.append(pdf_bytes[last_i:])
        header_only_pdf = b"".join(chunks)
    else:
        header_only_pdf = pdf_bytes

    m_rot = _PDF_ROTATE_RE.search(header_only_pdf[:131072])
    rotate_deg = int(m_rot.group(1)) if m_rot else 0

    # 2. Index top-level indirect object headers, then decode PDF 1.5+ `/Type /XRef` & `/Type /ObjStm` streams
    obj_headers: dict[tuple[int, int], bytes] = {}
    for m_obj in _PDF_OBJ_HEADER_RE.finditer(header_only_pdf):
        o_num, o_gen = int(m_obj.group(1)), int(m_obj.group(2))
        m_end = _PDF_END_OBJ_RE.search(header_only_pdf, m_obj.end())
        o_body = header_only_pdf[m_obj.end() : (m_end.start() if m_end else min(len(header_only_pdf), m_obj.end() + 65536))]
        obj_headers[(o_num, o_gen)] = o_body

    total_decomp_bytes = 0
    xref_streams_parsed = 0
    xref_entries: dict[int, tuple[int, int, int]] = {}
    objstm_streams_unpacked = 0
    objstm_objects_unpacked = 0

    for _s_oid, s_hdr, _, _, s_body in stream_records:
        if _PDF_TYPE_XREF_RE.search(s_hdr):
            rem = MAX_PDF_CUMULATIVE_DECOMP_BYTES - total_decomp_bytes
            dec_xref = _decode_pdf_stream_payload(
                s_hdr, s_body, single_stream_limit=single_stream_limit, remaining_budget=rem
            )
            if dec_xref is not None:
                total_decomp_bytes += len(dec_xref)
                xref_streams_parsed += 1
                xref_entries.update(parse_pdf_xref_stream_entries(s_hdr, dec_xref))

    for s_oid, s_hdr, _, _, s_body in stream_records:
        if _PDF_TYPE_OBJSTM_RE.search(s_hdr):
            if s_oid is not None and s_oid[0] in xref_entries and xref_entries[s_oid[0]][0] == 0:
                continue
            if objstm_streams_unpacked + 1 > MAX_OBJSTM_STREAMS:
                raise SourceSecurityError(f"PDF /ObjStm count exceeds {MAX_OBJSTM_STREAMS} safety cap")
            rem = MAX_PDF_CUMULATIVE_DECOMP_BYTES - total_decomp_bytes
            dec_ostm = _decode_pdf_stream_payload(
                s_hdr, s_body, single_stream_limit=single_stream_limit, remaining_budget=rem
            )
            if dec_ostm is None:
                continue
            total_decomp_bytes += len(dec_ostm)
            objstm_streams_unpacked += 1
            for u_num, u_idx, u_body in unpack_pdf_object_stream_bytes(s_hdr, dec_ostm):
                if objstm_objects_unpacked + 1 > MAX_OBJSTM_TOTAL_OBJECTS:
                    raise SourceSecurityError(
                        f"Cumulative unpacked PDF /ObjStm objects exceed {MAX_OBJSTM_TOTAL_OBJECTS} safety cap"
                    )
                xr = xref_entries.get(u_num)
                if xr is not None:
                    if xr[0] == 0:
                        continue
                    if xr[0] == 1 and (u_num, xr[2]) in obj_headers:
                        continue
                    if xr[0] == 2 and ((s_oid is not None and xr[1] != s_oid[0]) or xr[2] != u_idx):
                        continue
                obj_headers[(u_num, 0)] = u_body
                objstm_objects_unpacked += 1

    if rotate_deg == 0 and objstm_objects_unpacked > 0:
        for o_body in obj_headers.values():
            m_pr = _PDF_ROTATE_RE.search(o_body)
            if m_pr:
                rotate_deg = int(m_pr.group(1))
                break

    # 2b. Resolve inline & indirect `/XObject`, `/Resources`, `/Parent` inheritance, and `/Page -> /Contents` bindings
    obj_xobjects: dict[tuple[int, int], dict[str, tuple[int, int]]] = {}
    obj_res_ptr: dict[tuple[int, int], tuple[int, int]] = {}
    obj_parent_ptr: dict[tuple[int, int], tuple[int, int]] = {}
    global_xobjects: dict[str, tuple[int, int]] = {}

    def _resolve_xobject_map_from_blob(blob: bytes) -> dict[str, tuple[int, int]]:
        x_map = _extract_xobject_refs(blob)
        for m_xr in _PDF_XOBJECT_REF_RE.finditer(blob):
            xdict_oid = (int(m_xr.group(1)), int(m_xr.group(2)))
            xdict_body = obj_headers.get(xdict_oid)
            if xdict_body is not None:
                for m_ref in _PDF_NAME_REF_RE.finditer(xdict_body):
                    name = "/" + m_ref.group(1).decode("latin-1", errors="ignore")
                    x_map[name] = (int(m_ref.group(2)), int(m_ref.group(3)))
        return x_map

    for oid_k, o_body in obj_headers.items():
        if oid_k[0] in xref_entries and xref_entries[oid_k[0]][0] == 0:
            continue
        x_map = _resolve_xobject_map_from_blob(o_body)
        if x_map:
            obj_xobjects[oid_k] = x_map
            for k_name, target_ref in x_map.items():
                global_xobjects.setdefault(k_name, target_ref)
        m_rp = _PDF_RES_REF_RE.search(o_body)
        if m_rp:
            obj_res_ptr[oid_k] = (int(m_rp.group(1)), int(m_rp.group(2)))
        m_pp = _PDF_PARENT_REF_RE.search(o_body)
        if m_pp:
            obj_parent_ptr[oid_k] = (int(m_pp.group(1)), int(m_pp.group(2)))

    # Resolve indirect `/Resources N G R` pointers
    for oid_k, rptr in obj_res_ptr.items():
        if rptr in obj_xobjects:
            merged = dict(obj_xobjects[rptr])
            merged.update(obj_xobjects.get(oid_k, {}))
            obj_xobjects[oid_k] = merged

    # Propagate inherited `/Pages -> /Page` `/Resources` down `/Parent` chains (cycle-guarded `<= 8` hops)
    for oid_k in list(obj_parent_ptr):
        chain_anc: list[tuple[int, int]] = []
        cur_p = obj_parent_ptr.get(oid_k)
        seen_p = {oid_k}
        while cur_p is not None and cur_p not in seen_p and len(chain_anc) < 8:
            seen_p.add(cur_p)
            chain_anc.append(cur_p)
            cur_p = obj_parent_ptr.get(cur_p)
        inh_map: dict[str, tuple[int, int]] = {}
        for anc in reversed(chain_anc):
            if anc in obj_xobjects:
                inh_map.update(obj_xobjects[anc])
        if inh_map:
            inh_map.update(obj_xobjects.get(oid_k, {}))
            obj_xobjects[oid_k] = inh_map

    # Bind each `/Type /Page` object's `/Contents` stream(s) to that page's resolved `/XObject` map
    stream_oids = {rec[0] for rec in stream_records if rec[0] is not None}
    content_stream_xobjects: dict[tuple[int, int], dict[str, tuple[int, int]]] = {}
    for oid_k, o_body in obj_headers.items():
        if oid_k[0] in xref_entries and xref_entries[oid_k[0]][0] == 0:
            continue
        if not _PDF_TYPE_PAGE_RE.search(o_body):
            continue
        page_xmap = obj_xobjects.get(oid_k)
        if not page_xmap:
            continue
        c_refs: list[tuple[int, int]] = []
        m_carr = _PDF_CONTENTS_ARR_RE.search(o_body)
        if m_carr is not None:
            for m_cr in _PDF_OBJ_REF_RE.finditer(m_carr.group(1)):
                c_refs.append((int(m_cr.group(1)), int(m_cr.group(2))))
        else:
            m_csingle = _PDF_CONTENTS_REF_RE.search(o_body)
            if m_csingle is not None:
                c_cand = (int(m_csingle.group(1)), int(m_csingle.group(2)))
                if c_cand not in stream_oids and c_cand in obj_headers:
                    for m_cr in _PDF_OBJ_REF_RE.finditer(obj_headers[c_cand]):
                        c_refs.append((int(m_cr.group(1)), int(m_cr.group(2))))
                else:
                    c_refs.append(c_cand)
        for c_oid in c_refs:
            merged_cx = dict(content_stream_xobjects.get(c_oid, {}))
            merged_cx.update(page_xmap)
            content_stream_xobjects[c_oid] = merged_cx

    # 3. Classify & decompress streams into Page streams, Form XObjects, and Image XObjects
    image_xobjects: set[tuple[int, int]] = set()
    form_xobjects: dict[tuple[int, int], dict[str, Any]] = {}
    page_streams: list[tuple[tuple[int, int] | None, bytes, dict[str, tuple[int, int]]]] = []
    streams_parsed = 0

    def _resolve_array_floats(hdr_blob: bytes, inline_re: re.Pattern[bytes], ref_re: re.Pattern[bytes], n_vals: int) -> tuple[float, ...] | None:
        m_in = inline_re.search(hdr_blob)
        if m_in is not None:
            return _parse_float_tuple(m_in.group(1), n_vals)
        m_rf = ref_re.search(hdr_blob)
        if m_rf is not None:
            arr_body = obj_headers.get((int(m_rf.group(1)), int(m_rf.group(2))))
            if arr_body is not None:
                m_br = re.search(rb"\[\s*([^\]]+)\]", arr_body)
                if m_br is not None:
                    return _parse_float_tuple(m_br.group(1), n_vals)
        return None

    for oid, hdr, _, _, body in stream_records:
        if oid is not None and oid[0] in xref_entries and xref_entries[oid[0]][0] == 0:
            continue
        if _PDF_SUBTYPE_IMAGE_RE.search(hdr):
            if oid is not None:
                image_xobjects.add(oid)
            continue
        if (
            _PDF_SUBTYPE_IGNORE_RE.search(hdr)
            or _PDF_TYPE_METADATA_RE.search(hdr)
            or _PDF_TYPE_XREF_RE.search(hdr)
            or _PDF_TYPE_OBJSTM_RE.search(hdr)
            or b"/Length1" in hdr
            or b"/Length2" in hdr
        ):
            continue

        rem = MAX_PDF_CUMULATIVE_DECOMP_BYTES - total_decomp_bytes
        content = _decode_pdf_stream_payload(
            hdr, body, single_stream_limit=single_stream_limit, remaining_budget=rem
        )
        if content is None:
            continue
        total_decomp_bytes += len(content)
        streams_parsed += 1

        local_xmap = dict(global_xobjects)
        if oid is not None and oid in content_stream_xobjects:
            local_xmap.update(content_stream_xobjects[oid])
        if oid is not None and oid in obj_xobjects:
            local_xmap.update(obj_xobjects[oid])
        local_xmap.update(_resolve_xobject_map_from_blob(hdr))

        if _PDF_SUBTYPE_FORM_RE.search(hdr) and oid is not None:
            mat = _resolve_array_floats(hdr, _PDF_MATRIX_RE, _PDF_MATRIX_REF_RE, 6)
            bbox = _resolve_array_floats(hdr, _PDF_BBOX_RE, _PDF_BBOX_REF_RE, 4)
            form_xobjects[oid] = {
                "obj_id": oid,
                "content": content,
                "tokens": None,
                "matrix": mat if mat is not None else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
                "bbox": bbox,
                "xobjects": local_xmap,
            }
        else:
            page_streams.append((oid, content, local_xmap))

    # 4. Execute Page streams with recursive Form XObject expansion (`depth <= 8`) & `W/W*` rectangular clipping
    tagged_rects: list[tuple[float, float, float, float, ClipBox | None]] = []
    tagged_segments: list[tuple[float, float, float, float, ClipBox | None]] = []
    tagged_markers: list[tuple[float, float, ClipBox | None]] = []
    tagged_texts: list[tuple[float, float, str, ClipBox | None]] = []
    large_bezier_bboxes: list[ClipBox] = []
    clip_regions: list[ClipBox] = []

    state: dict[str, Any] = {
        "has_clipping": False,
        "has_nested_xobject": False,
        "has_nonrect_clip": False,
        "has_unresolvable_xobject": False,
        "xobject_cycle_detected": False,
        "xobject_depth_exceeded": False,
        "form_xobjects_expanded": 0,
        "page_form_xobjects_expanded": 0,
        "max_xobject_depth": 0,
    }

    def _emit_rect(xmin: float, ymin: float, w: float, h: float, active_clip: ClipBox | None, is_fill: bool) -> None:
        if active_clip is not None:
            cx0, cy0, cx1, cy1 = active_clip
            nx0, ny0 = max(xmin, cx0), max(ymin, cy0)
            nx1, ny1 = min(xmin + w, cx1), min(ymin + h, cy1)
            if nx1 - nx0 <= 0.6 or ny1 - ny0 <= 0.6:
                return
            xmin, ymin, w, h = nx0, ny0, nx1 - nx0, ny1 - ny0

        ctag = _quantize_clip_tag(active_clip)
        if 0.8 <= w <= 12.0 and 0.8 <= h <= 12.0 and abs(w - h) <= 3.5:
            tagged_markers.append((xmin + 0.5 * w, ymin + 0.5 * h, ctag))
        elif decompose_stroked_frames and not is_fill and w >= 45.0 and h >= 45.0:
            tagged_segments.extend(
                [
                    (xmin, ymin, xmin, ymin + h, ctag),
                    (xmin + w, ymin, xmin + w, ymin + h, ctag),
                    (xmin, ymin, xmin + w, ymin, ctag),
                    (xmin, ymin + h, xmin + w, ymin + h, ctag),
                ]
            )
        elif w > 4.0 and h > 2.0:
            tagged_rects.append((xmin, ymin, w, h, ctag))

    def _emit_segment(x1: float, y1: float, x2: float, y2: float, active_clip: ClipBox | None) -> None:
        if active_clip is not None:
            cx0, cy0, cx1, cy1 = active_clip
            tol = 1.8
            if max(x1, x2) < cx0 - tol or min(x1, x2) > cx1 + tol:
                return
            if max(y1, y2) < cy0 - tol or min(y1, y2) > cy1 + tol:
                return
            if abs(x1 - x2) <= 1.2:
                y1 = max(cy0 - tol, min(cy1 + tol, y1))
                y2 = max(cy0 - tol, min(cy1 + tol, y2))
            elif abs(y1 - y2) <= 1.2:
                x1 = max(cx0 - tol, min(cx1 + tol, x1))
                x2 = max(cx0 - tol, min(cx1 + tol, x2))
            if math.hypot(x2 - x1, y2 - y1) < 0.8:
                return
        tagged_segments.append((x1, y1, x2, y2, _quantize_clip_tag(active_clip)))

    def _emit_marker(mx: float, my: float, active_clip: ClipBox | None) -> None:
        if active_clip is not None:
            cx0, cy0, cx1, cy1 = active_clip
            if not (cx0 - 1.8 <= mx <= cx1 + 1.8 and cy0 - 1.8 <= my <= cy1 + 1.8):
                return
        tagged_markers.append((mx, my, _quantize_clip_tag(active_clip)))

    def _run_stream(
        stream_bytes: bytes,
        initial_ctm: tuple[float, ...],
        initial_clip: ClipBox | None,
        xmap: dict[str, tuple[int, int]],
        depth: int,
        active_chain: frozenset[tuple[int, int]],
        pre_tokens: list[str] | None = None,
    ) -> None:
        if pre_tokens is not None:
            tokens = pre_tokens
        else:
            txt = stream_bytes.decode("latin-1", errors="ignore")
            tokens = _SCENE_TOKEN_RE.findall(txt)

        ctm = initial_ctm
        active_clip = initial_clip
        gstate_stack: list[tuple[tuple[float, ...], ClipBox | None]] = []

        num_stack: list[float] = []
        str_stack: list[str] = []
        pending_name: str | None = None
        in_array = False
        array_strs: list[str] = []

        in_text = False
        tm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        tlm: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

        subpath_pts: list[tuple[float, float]] = []
        pending_rects: list[tuple[float, float, float, float]] = []
        pending_segs: list[tuple[float, float, float, float]] = []
        path_has_bezier = False
        path_non_orthogonal_re = False
        clip_pending = False

        for tok in tokens:
            if (len(tagged_rects) + len(tagged_segments) + len(tagged_markers) + len(tagged_texts)) >= MAX_SCENE_PRIMITIVES:
                state["has_unresolvable_xobject"] = True
                return
            fc = tok[0]
            if fc == "(":
                s_val = _unescape_pdf_literal(tok)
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
                pending_name = tok
                num_stack.clear()
                continue

            if tok == "q":
                if len(gstate_stack) < 64:
                    gstate_stack.append((ctm, active_clip))
                num_stack.clear()
            elif tok == "Q":
                if gstate_stack:
                    ctm, active_clip = gstate_stack.pop()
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
            elif in_text and tok in ("Tj", "TJ", "'", '"') and str_stack:
                label_txt = str_stack.pop().strip()
                if label_txt:
                    comb = _mat_mul(tm, ctm)
                    lx, ly = _rotate_point(comb[4], comb[5], rotate_deg)
                    if active_clip is None or (
                        active_clip[0] - 8.0 <= lx <= active_clip[2] + 8.0
                        and active_clip[1] - 8.0 <= ly <= active_clip[3] + 8.0
                    ):
                        tagged_texts.append((lx, ly, label_txt, _quantize_clip_tag(active_clip)))
                num_stack.clear()
                str_stack.clear()
            elif tok == "Do":
                state["has_nested_xobject"] = True
                x_name = pending_name
                pending_name = None
                num_stack.clear()
                target_oid = xmap.get(x_name or "")
                if target_oid is not None and target_oid in image_xobjects:
                    # Raster image XObject (e.g. Western blot subpanel): does not obscure vector axes/bars
                    continue
                if target_oid is None or target_oid not in form_xobjects:
                    state["has_unresolvable_xobject"] = True
                    continue
                if target_oid in active_chain:
                    state["xobject_cycle_detected"] = True
                    state["has_unresolvable_xobject"] = True
                    continue
                if depth + 1 > MAX_FORM_XOBJECT_DEPTH:
                    state["xobject_depth_exceeded"] = True
                    state["has_unresolvable_xobject"] = True
                    continue
                if (
                    state["page_form_xobjects_expanded"] >= MAX_FORM_XOBJECT_EXPANSIONS
                    or state["form_xobjects_expanded"] >= MAX_TOTAL_FORM_XOBJECT_EXPANSIONS
                ):
                    state["xobject_depth_exceeded"] = True
                    state["has_unresolvable_xobject"] = True
                    continue

                fobj = form_xobjects[target_oid]
                child_ctm = _mat_mul(fobj["matrix"], ctm)
                if not _is_orthogonal_ctm(child_ctm):
                    state["has_unresolvable_xobject"] = True
                    continue
                child_clip = active_clip
                if fobj["bbox"] is not None:
                    bx0, by0, bx1, by1 = fobj["bbox"]
                    c1 = _rotate_point(*_apply_ctm(child_ctm, bx0, by0), rotate_deg)
                    c2 = _rotate_point(*_apply_ctm(child_ctm, bx1, by1), rotate_deg)
                    f_clip: ClipBox = (min(c1[0], c2[0]), min(c1[1], c2[1]), max(c1[0], c2[0]), max(c1[1], c2[1]))
                    child_clip = _intersect_clip(active_clip, f_clip)
                    q_fc = _quantize_clip_tag(child_clip)
                    if q_fc is not None and q_fc not in clip_regions:
                        clip_regions.append(q_fc)

                state["form_xobjects_expanded"] += 1
                state["page_form_xobjects_expanded"] += 1
                state["max_xobject_depth"] = max(state["max_xobject_depth"], depth + 1)
                if fobj["tokens"] is None:
                    fobj["tokens"] = _SCENE_TOKEN_RE.findall(fobj["content"].decode("latin-1", errors="ignore"))
                _run_stream(
                    fobj["content"],
                    child_ctm,
                    child_clip,
                    fobj["xobjects"],
                    depth + 1,
                    active_chain | {target_oid},
                    fobj["tokens"],
                )
            elif tok in ("W", "W*"):
                state["has_clipping"] = True
                clip_pending = True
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
            elif tok == "h" and len(subpath_pts) >= 2:
                x0, y0 = subpath_pts[-1]
                xf, yf = subpath_pts[0]
                if math.hypot(xf - x0, yf - y0) > 1e-6:
                    pending_segs.append((x0, y0, xf, yf))
                    subpath_pts.append((xf, yf))
                num_stack.clear()
            elif tok == "c" and len(num_stack) >= 6 and subpath_pts:
                path_has_bezier = True
                x0, y0 = subpath_pts[-1]
                p1x, p1y = _rotate_point(*_apply_ctm(ctm, num_stack[-6], num_stack[-5]), rotate_deg)
                p2x, p2y = _rotate_point(*_apply_ctm(ctm, num_stack[-4], num_stack[-3]), rotate_deg)
                p3x, p3y = _rotate_point(*_apply_ctm(ctm, num_stack[-2], num_stack[-1]), rotate_deg)
                mid_x = 0.125 * x0 + 0.375 * p1x + 0.375 * p2x + 0.125 * p3x
                mid_y = 0.125 * y0 + 0.375 * p1y + 0.375 * p2y + 0.125 * p3y
                subpath_pts.extend([(p1x, p1y), (p2x, p2y), (mid_x, mid_y), (p3x, p3y)])
                num_stack.clear()
            elif tok in ("v", "y") and len(num_stack) >= 4 and subpath_pts:
                path_has_bezier = True
                p1x, p1y = _rotate_point(*_apply_ctm(ctm, num_stack[-4], num_stack[-3]), rotate_deg)
                p3x, p3y = _rotate_point(*_apply_ctm(ctm, num_stack[-2], num_stack[-1]), rotate_deg)
                subpath_pts.extend([(p1x, p1y), (p3x, p3y)])
                num_stack.clear()
            elif tok == "re" and len(num_stack) >= 4:
                rx, ry, rw, rh = num_stack[-4:]
                if not _is_orthogonal_ctm(ctm):
                    path_non_orthogonal_re = True
                p1 = _rotate_point(*_apply_ctm(ctm, rx, ry), rotate_deg)
                p2 = _rotate_point(*_apply_ctm(ctm, rx + rw, ry + rh), rotate_deg)
                xmin, xmax = min(p1[0], p2[0]), max(p1[0], p2[0])
                ymin, ymax = min(p1[1], p2[1]), max(p1[1], p2[1])
                pending_rects.append((xmin, ymin, xmax - xmin, ymax - ymin))
                num_stack.clear()
            elif tok in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n"):
                is_fill = tok in ("f", "F", "f*", "B", "B*", "b", "b*")
                if clip_pending:
                    new_clip: ClipBox | None = None
                    if (
                        len(pending_rects) == 1
                        and not pending_segs
                        and not path_has_bezier
                        and not path_non_orthogonal_re
                    ):
                        r0 = pending_rects[0]
                        if r0[2] > 0.5 and r0[3] > 0.5:
                            new_clip = (r0[0], r0[1], r0[0] + r0[2], r0[1] + r0[3])
                    elif (
                        not pending_rects
                        and not path_has_bezier
                        and 3 <= len(pending_segs) <= 5
                        and all(abs(s[2] - s[0]) <= 0.6 or abs(s[3] - s[1]) <= 0.6 for s in pending_segs)
                    ):
                        xs_c = [s[0] for s in pending_segs] + [s[2] for s in pending_segs]
                        ys_c = [s[1] for s in pending_segs] + [s[3] for s in pending_segs]
                        if (max(xs_c) - min(xs_c)) > 0.5 and (max(ys_c) - min(ys_c)) > 0.5:
                            new_clip = (min(xs_c), min(ys_c), max(xs_c), max(ys_c))

                    if new_clip is None:
                        state["has_nonrect_clip"] = True
                    else:
                        # If `re W S` stroked a border frame, preserve its 4 border segments before updating clip
                        if tok in ("S", "s") and decompose_stroked_frames:
                            for xmin, ymin, w, h in pending_rects:
                                if w >= 45.0 and h >= 45.0:
                                    _emit_rect(xmin, ymin, w, h, active_clip, False)
                        active_clip = _intersect_clip(active_clip, new_clip)
                        q_nc = _quantize_clip_tag(active_clip)
                        if q_nc is not None and q_nc not in clip_regions:
                            clip_regions.append(q_nc)
                elif tok != "n":
                    for xmin, ymin, w, h in pending_rects:
                        _emit_rect(xmin, ymin, w, h, active_clip, is_fill)

                    if subpath_pts:
                        xs = [p[0] for p in subpath_pts]
                        ys = [p[1] for p in subpath_pts]
                        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
                        if path_has_bezier and max(bw, bh) > 16.0:
                            bz_box: ClipBox = (min(xs), min(ys), max(xs), max(ys))
                            if active_clip is not None:
                                bz_box = _intersect_clip(active_clip, bz_box)
                            if (bz_box[2] - bz_box[0]) > 16.0 or (bz_box[3] - bz_box[1]) > 16.0:
                                large_bezier_bboxes.append(bz_box)
                        elif len(subpath_pts) >= 3 and (is_fill or tok == "s") and 0.8 <= bw <= 14.0 and 0.8 <= bh <= 14.0:
                            _emit_marker(0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)), active_clip)
                        elif not path_has_bezier:
                            for s_item in pending_segs:
                                _emit_segment(s_item[0], s_item[1], s_item[2], s_item[3], active_clip)
                    else:
                        for s_item in pending_segs:
                            _emit_segment(s_item[0], s_item[1], s_item[2], s_item[3], active_clip)

                pending_rects.clear()
                pending_segs.clear()
                subpath_pts.clear()
                path_has_bezier = False
                path_non_orthogonal_re = False
                clip_pending = False
                num_stack.clear()
                str_stack.clear()
            else:
                num_stack.clear()

    for page_oid, p_content, p_xmap in page_streams:
        state["page_form_xobjects_expanded"] = 0
        init_chain = frozenset({page_oid}) if page_oid is not None else frozenset()
        _run_stream(p_content, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), None, p_xmap, 0, init_chain)

    filtered_rects = _filter_background_canvas_rects(tagged_rects)
    return {
        "streams_parsed": streams_parsed,
        "objstm_streams_unpacked": objstm_streams_unpacked,
        "objstm_objects_unpacked": objstm_objects_unpacked,
        "xref_streams_parsed": xref_streams_parsed,
        "xref_entries_decoded": len(xref_entries),
        "rotate_deg": rotate_deg,
        "has_clipping": state["has_clipping"],
        "has_nested_xobject": state["has_nested_xobject"],
        "has_nonrect_clip": state["has_nonrect_clip"],
        "has_unresolvable_xobject": state["has_unresolvable_xobject"],
        "xobject_cycle_detected": state["xobject_cycle_detected"],
        "xobject_depth_exceeded": state["xobject_depth_exceeded"],
        "form_xobjects_expanded": state["form_xobjects_expanded"],
        "max_xobject_depth": state["max_xobject_depth"],
        "clip_regions": clip_regions,
        "large_bezier_bboxes": large_bezier_bboxes,
        "tagged_rects": filtered_rects,
        "tagged_segments": tagged_segments,
        "tagged_markers": tagged_markers,
        "tagged_texts": tagged_texts,
        "rects": [(r[0], r[1], r[2], r[3]) for r in filtered_rects],
        "segments": [(s[0], s[1], s[2], s[3]) for s in tagged_segments],
        "markers": [(m[0], m[1]) for m in tagged_markers],
        "text_labels": [(t[0], t[1], t[2]) for t in tagged_texts],
    }


def extract_pdf_vector_primitives(pdf_bytes: bytes) -> dict[str, Any]:
    """Extract CTM-transformed, clip-aware rectangles, line segments, and marker centroids from PDF streams."""
    return parse_pdf_vector_scene(pdf_bytes, single_stream_limit=MAX_PDF_STREAM_DECOMP_BYTES, decompose_stroked_frames=True)


def verify_bar_dot_errorbar_groups(
    groups: list[dict[str, Any]],
    *,
    rel_tol: float = 0.035,
) -> dict[str, Any]:
    """Verify geometric self-consistency across pre-extracted or synthetic bar+dot+errorbar groups."""
    if not groups:
        return {
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "groups_checked": 0,
            "mismatch_count": 0,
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
    parametric_err_sets: list[set[str]] = []

    for idx, g in enumerate(groups, 1):
        lbl = str(g.get("label") or f"Bar_{idx}")
        bar_h = float(g.get("bar_height", 0.0))
        dots = [float(v) for v in (g.get("dot_heights") or [])]
        err_span = g.get("errorbar_half_span")
        err_h = float(err_span) if err_span is not None else None
        if len(dots) < 3:
            continue

        n = len(dots)
        s_dots = sorted(dots)
        dot_mean = sum(dots) / n
        dot_median = statistics.median(s_dots)
        q25 = s_dots[(n - 1) // 4]
        q75 = s_dots[((n - 1) * 3) // 4]
        iqr_half = 0.5 * (q75 - q25)
        sd_sample = statistics.stdev(dots)
        sd_pop = statistics.pstdev(dots)
        sem = sd_sample / math.sqrt(n)
        t_mult = exact_t95_critical(n - 1)
        ci95_t = t_mult * sem
        ci95_z = 1.959963984540054 * sem

        mean_diff = abs(bar_h - dot_mean)
        median_ok = abs(bar_h - dot_median) <= abs_tol
        mean_ok = mean_diff <= abs_tol

        matched_err_kind = "NOT_PLOTTED"
        compatible_err_kinds: list[str] = []
        err_ok = True
        if err_h is not None and err_h >= 0.0:
            if mean_ok:
                candidates = [
                    ("SEM", sem),
                    ("SD_SAMPLE", sd_sample),
                    ("SD_POP", sd_pop),
                    ("CI95_T", ci95_t),
                    ("CI95_Z", ci95_z),
                ]
                compatible_err_kinds = [
                    cname for cname, cval in candidates if abs(err_h - cval) <= max(abs_tol, rel_tol * max(cval, err_h))
                ]
                if compatible_err_kinds:
                    best_name, _ = min(
                        ((cn, cv) for cn, cv in candidates if cn in compatible_err_kinds),
                        key=lambda kv: abs(err_h - kv[1]),
                    )
                    matched_err_kind = best_name
                    err_ok = True
                    parametric_err_sets.append(set(compatible_err_kinds))
                else:
                    matched_err_kind = "MISMATCH_ALL_CONVENTIONS"
                    err_ok = False
            elif median_ok:
                # Reject cross-system bar=median + parametric SEM/SD mix-and-match; allow only non-parametric IQR whisker
                if abs(err_h - iqr_half) <= max(abs_tol, rel_tol * max(iqr_half, err_h)):
                    matched_err_kind = "IQR_HALF"
                    compatible_err_kinds = ["IQR_HALF"]
                    err_ok = True
                else:
                    matched_err_kind = "CROSS_SYSTEM_MEDIAN_PARAMETRIC_ERRORBAR"
                    err_ok = False
            else:
                matched_err_kind = "BAR_MISMATCH"
                err_ok = False

        grp_ok = (mean_ok or (median_ok and err_h is None) or (median_ok and matched_err_kind == "IQR_HALF")) and err_ok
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
            "compatible_errorbar_conventions": compatible_err_kinds,
            "bar_matches_mean": mean_ok,
            "bar_matches_median": median_ok,
            "consistent": grp_ok,
        }
        group_reports.append(rec)
        if not grp_ok:
            mismatches.append(rec)

    # Anti-Convention-Shopping: all parametric bars in the same figure must share at least one common error-bar convention
    common_conventions: list[str] | None = None
    convention_shopping_detected = False
    if len(parametric_err_sets) >= 2 and not mismatches:
        common_set = set.intersection(*parametric_err_sets)
        common_conventions = sorted(common_set)
        if not common_set:
            convention_shopping_detected = True
            for rec in group_reports:
                if rec["compatible_errorbar_conventions"]:
                    rec["consistent"] = False
                    rec["convention_inconsistency"] = "INTRA_PLOT_ERRORBAR_CONVENTION_SHOPPING"
                    mismatches.append(rec)
    elif len(parametric_err_sets) == 1:
        common_conventions = sorted(parametric_err_sets[0])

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
        "common_errorbar_conventions": common_conventions,
        "convention_shopping_detected": convention_shopping_detected,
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


def _segment_bar_clusters(
    tagged_rects: list[tuple[float, float, float, float, ClipBox | None]],
    tagged_segments: list[tuple[float, float, float, float, ClipBox | None]],
) -> list[tuple[ClipBox | None, list[tuple[float, float, float, float]]]]:
    """Partition candidate bars into independent subplot panels by Clip BBox, baseline y0, and vertical spines."""
    by_clip_and_base: dict[tuple[ClipBox | None, int], list[tuple[float, float, float, float]]] = {}
    for rx, ry, rw, rh, ctag in tagged_rects:
        by_clip_and_base.setdefault((ctag, round(ry / 1.5)), []).append((rx, ry, rw, rh))

    # Collect vertical axis spines (dy >= 30 pt) for splitting unclipped side-by-side panels sharing y0
    v_spines: list[tuple[float, float, float]] = []
    for x1, y1, x2, y2, _ in tagged_segments:
        if abs(x2 - x1) <= 1.2 and abs(y2 - y1) >= 30.0:
            v_spines.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))

    panels: list[tuple[ClipBox | None, list[tuple[float, float, float, float]]]] = []
    for (ctag, _), bars in by_clip_and_base.items():
        if len(bars) < 2:
            continue
        bars_s = sorted(bars, key=lambda b: b[0])
        if ctag is not None:
            panels.append((ctag, bars_s))
            continue

        # Split unclipped horizontal bar sequences if a vertical axis spine separates adjacent subplots
        cur = [bars_s[0]]
        for nxt in bars_s[1:]:
            prev = cur[-1]
            gap_lo = prev[0] + prev[2] + 1.5
            gap_hi = nxt[0] - 1.5
            base_y = 0.5 * (prev[1] + nxt[1])
            has_dividing_spine = gap_hi > gap_lo and any(
                gap_lo <= vx <= gap_hi and vlo - 8.0 <= base_y <= vhi + 8.0 for vx, vlo, vhi in v_spines
            )
            if has_dividing_spine:
                if len(cur) >= 2:
                    panels.append((None, cur))
                cur = [nxt]
            else:
                cur.append(nxt)
        if len(cur) >= 2:
            panels.append((None, cur))

    # Order panels top-to-bottom (descending baseline y), then left-to-right (ascending x)
    panels.sort(key=lambda item: (-round(item[1][0][1] / 10.0), item[1][0][0]))
    return panels


def check_pdf_bar_dot_self_consistency(pdf_bytes: bytes, *, filename: str = "", rel_tol: float = 0.035) -> dict[str, Any]:
    """Run single- or multi-panel Bar + Dot + ErrorBar geometric self-consistency check on a vector PDF."""
    prims = extract_pdf_vector_primitives(pdf_bytes)
    doc_sha = sha256_bytes(pdf_bytes)

    if prims["has_nonrect_clip"] or prims["has_unresolvable_xobject"]:
        return {
            "filename": filename,
            "sha256": doc_sha,
            "status": PLOT_STATUS_INCONCLUSIVE_COMPLEX,
            "panel_count": 0,
            "panels": [],
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": (
                f"Detected non-rectangular clipping or unresolvable/cyclic XObject topology "
                f"(has_nonrect_clip={prims['has_nonrect_clip']}, "
                f"has_unresolvable_xobject={prims['has_unresolvable_xobject']}, "
                f"xobject_cycle={prims['xobject_cycle_detected']}, "
                f"xobject_depth_exceeded={prims['xobject_depth_exceeded']}); abstaining from automatic Tier-1 geometry pairing."
            ),
            "mathematical_tests": "Abstained per zero-false-positive Bezier-clip / XObject recursion safety boundary.",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    tagged_rects = prims["tagged_rects"]
    tagged_markers = prims["tagged_markers"]
    tagged_segments = prims["tagged_segments"]
    large_beziers = prims["large_bezier_bboxes"]

    if len(tagged_rects) < 2 or len(tagged_markers) < 6:
        if large_beziers:
            return {
                "filename": filename,
                "sha256": doc_sha,
                "status": PLOT_STATUS_INCONCLUSIVE_COMPLEX,
                "panel_count": 0,
                "panels": [],
                "groups_checked": 0,
                "mismatch_count": 0,
                "groups": [],
                "mismatches": [],
                "observed_facts": (
                    f"Detected {len(large_beziers)} macroscopic Bezier curve primitive(s) without eligible discrete "
                    "bar+dot panels; abstaining on smooth-curve / artistic vector topology."
                ),
                "mathematical_tests": "Abstained per zero-false-positive macroscopic Bezier curve safety guard.",
                "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
            }
        return {
            "filename": filename,
            "sha256": doc_sha,
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "panel_count": 0,
            "panels": [],
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": (
                f"Found {len(tagged_rects)} candidate bars and {len(tagged_markers)} candidate markers "
                "(below panel threshold)."
            ),
            "mathematical_tests": "Skipped (requires >=2 bars sharing a baseline and >=6 dot markers).",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    candidate_panels = _segment_bar_clusters(tagged_rects, tagged_segments)
    if not candidate_panels:
        return {
            "filename": filename,
            "sha256": doc_sha,
            "status": PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
            "panel_count": 0,
            "panels": [],
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": "Candidate rectangles do not share a common horizontal baseline within any panel.",
            "mathematical_tests": "Skipped.",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    evaluated_panels: list[dict[str, Any]] = []
    complex_panel_abstained = 0

    for ctag, panel_bars in candidate_panels:
        y0 = sum(b[1] for b in panel_bars) / len(panel_bars)
        px_lo = min(b[0] for b in panel_bars) - 10.0
        px_hi = max(b[0] + b[2] for b in panel_bars) + 10.0
        py_hi = max(b[1] + b[3] for b in panel_bars) + 30.0
        panel_box: ClipBox = ctag if ctag is not None else (px_lo, y0 - 5.0, px_hi, py_hi)

        if any(_bboxes_overlap(panel_box, bz) for bz in large_beziers):
            complex_panel_abstained += 1
            continue

        p_markers = [
            (mx, my)
            for mx, my, m_ctag in tagged_markers
            if (ctag is None or m_ctag == ctag or m_ctag is None)
            and panel_box[0] - 5.0 <= mx <= panel_box[2] + 5.0
            and panel_box[1] - 4.0 <= my <= panel_box[3] + 25.0
        ]
        p_segs = [
            (x1, y1, x2, y2)
            for x1, y1, x2, y2, s_ctag in tagged_segments
            if (ctag is None or s_ctag == ctag or s_ctag is None)
        ]

        raw_groups: list[dict[str, Any]] = []
        for b_idx, (bx, by, bw, bh) in enumerate(panel_bars, 1):
            x_lo, x_hi = bx - 0.15 * bw, bx + 1.15 * bw
            x_mid = bx + 0.5 * bw
            bar_top = by + bh
            dot_hs = [my - y0 for (mx, my) in p_markers if x_lo <= mx <= x_hi and my >= y0 - 2.0]
            if len(dot_hs) < 3:
                continue
            err_cands: list[float] = []
            for x1, y1, x2, y2 in p_segs:
                if abs(x1 - x2) <= 1.5 and abs(0.5 * (x1 + x2) - x_mid) <= 0.25 * bw:
                    seg_lo, seg_hi = min(y1, y2), max(y1, y2)
                    if seg_hi > bar_top + 0.5 and abs(seg_lo - bar_top) <= 2.5:
                        err_cands.append(seg_hi - bar_top)
                    elif seg_lo < bar_top - 0.5 and seg_hi > bar_top + 0.5 and abs(0.5 * (seg_lo + seg_hi) - bar_top) <= 2.5:
                        err_cands.append(0.5 * (seg_hi - seg_lo))
            raw_groups.append(
                {
                    "label": f"Bar_{b_idx}",
                    "bar_height": bar_top - y0,
                    "dot_heights": dot_hs,
                    "errorbar_half_span": max(err_cands) if err_cands else None,
                }
            )

        if raw_groups:
            p_res = verify_bar_dot_errorbar_groups(raw_groups, rel_tol=rel_tol)
            if p_res["groups_checked"] > 0:
                evaluated_panels.append({"clip_bbox": ctag, "result": p_res})

    if not evaluated_panels:
        st = PLOT_STATUS_INCONCLUSIVE_COMPLEX if (complex_panel_abstained > 0 or large_beziers) else PLOT_STATUS_INCONCLUSIVE_NO_PLOT
        return {
            "filename": filename,
            "sha256": doc_sha,
            "status": st,
            "panel_count": 0,
            "panels": [],
            "groups_checked": 0,
            "mismatch_count": 0,
            "groups": [],
            "mismatches": [],
            "observed_facts": (
                "Candidate panels contained macroscopic Bezier curves; abstaining from Tier-1 bar+dot check."
                if st == PLOT_STATUS_INCONCLUSIVE_COMPLEX
                else "No panel contained >=1 bar with >=3 aligned dot markers."
            ),
            "mathematical_tests": "Skipped.",
            "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
        }

    multi = len(evaluated_panels) > 1
    all_groups: list[dict[str, Any]] = []
    all_mismatches: list[dict[str, Any]] = []
    panel_summaries: list[dict[str, Any]] = []

    for p_idx, item in enumerate(evaluated_panels, 1):
        pid = f"Panel_{p_idx}"
        pres = item["result"]
        p_grps: list[dict[str, Any]] = []
        p_mis: list[dict[str, Any]] = []
        for g in pres["groups"]:
            g_copy = dict(g)
            if multi:
                g_copy["label"] = f"{pid}::{g['label']}"
            g_copy["panel_id"] = pid
            p_grps.append(g_copy)
            all_groups.append(g_copy)
            if not g_copy["consistent"]:
                p_mis.append(g_copy)
                all_mismatches.append(g_copy)
        panel_summaries.append(
            {
                "panel_id": pid,
                "clip_bbox": list(item["clip_bbox"]) if item["clip_bbox"] is not None else None,
                "status": pres["status"],
                "groups_checked": len(p_grps),
                "mismatch_count": len(p_mis),
                "groups": p_grps,
            }
        )

    final_status = PLOT_STATUS_MISMATCH if all_mismatches else PLOT_STATUS_CONSISTENT
    return {
        "filename": filename,
        "sha256": doc_sha,
        "status": final_status,
        "panel_count": len(panel_summaries),
        "panels": panel_summaries,
        "clip_regions_detected": len(prims["clip_regions"]),
        "form_xobjects_expanded": prims["form_xobjects_expanded"],
        "groups_checked": len(all_groups),
        "mismatch_count": len(all_mismatches),
        "groups": all_groups,
        "mismatches": all_mismatches,
        "observed_facts": (
            f"Evaluated {len(all_groups)} bar+dot group(s) across {len(panel_summaries)} segmented panel(s) "
            f"(clip_regions={len(prims['clip_regions'])}, form_xobjects={prims['form_xobjects_expanded']}, "
            f"tolerance={rel_tol * 100:.1f}%): {len(all_mismatches)} geometric discrepancies observed."
        ),
        "mathematical_tests": (
            "Per-panel W/W* clip-bbox segmentation, recursive Form XObject CTM unrolling (depth <= 8), "
            "and intra-panel bar height vs dot mean/median and error-bar vs SEM, SD(N-1), SD(N), and 95% CI."
        ),
        "alternative_explanations": list(PLOT_ALT_EXPLANATIONS_EN),
    }


def check_pdf_bar_dot_file(path: str | Path, *, rel_tol: float = 0.035) -> dict[str, Any]:
    p = Path(path)
    if p.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("PDF exceeds 32 MiB upload limit")
    return check_pdf_bar_dot_self_consistency(p.read_bytes(), filename=p.name, rel_tol=rel_tol)
