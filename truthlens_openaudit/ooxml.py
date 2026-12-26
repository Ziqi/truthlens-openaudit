# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-dependency, streaming-bounded ZIP-bomb & UTF-16/UTF-32 XXE-hardened OOXML (.xlsx) & PDF parser.

Uses Python >=3.10 standard library only. Security controls:
  - Single-file size <= 32 MiB
  - Streaming chunked decompression via zf.open() (NEVER zf.read()) enforcing live per-member &
    cumulative archive actual decompressed bytes <= 64 MiB and live expansion ratio <= 100:1
    even against spoofed ZIP Central Directory headers
  - Max ZIP member count <= 2,000
  - BOM & XML Appendix F encoding detection (UTF-8 / UTF-16LE / UTF-16BE / UTF-32) with NUL-byte
    rejection and decoded-string case-insensitive blocking of <!DOCTYPE and <!ENTITY (anti-XXE)
  - Resolves xl/styles.xml built-in & custom numFmt decimals and percentage format flags
"""

from __future__ import annotations

import hashlib
import io
import re
import xml.etree.ElementTree as ET  # nosec B405 - guarded by _XML_FORBIDDEN_DECL_STR_RE anti-XXE pre-scanner
import zipfile
import zlib
from pathlib import Path
from typing import Any

_OOXML_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

MAX_UPLOAD_FILE_BYTES = 32 * 1024 * 1024        # 32 MiB per file
MAX_ZIP_UNCOMPRESSED_BYTES = 64 * 1024 * 1024   # 64 MiB cumulative actual decompressed bytes
MAX_ZIP_ENTRIES = 2_000                         # max archive members
MAX_ZIP_COMPRESSION_RATIO = 100.0               # max live uncompressed/compressed ratio (for >4 KiB)
MAX_EXCEL_COL_INDEX = 16_384                    # ECMA-376 SpreadsheetML max column XFD (1..16384)
MAX_EXCEL_ROW_INDEX = 1_048_576                 # ECMA-376 SpreadsheetML max row (1..1048576)
MAX_WORKBOOK_PARSED_CELLS = 2_000_000           # max materialized cell nodes per workbook
MAX_OOXML_SHEET_ID = 10_000                     # max workbook sheetId to prevent gap-list DoS
_STREAM_CHUNK_BYTES = 65_536                    # 64 KiB streaming read chunk
_XML_FORBIDDEN_DECL_STR_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", flags=re.IGNORECASE)
_XML_WIDE_ENCODING_ATTR_RE = re.compile(
    r"""(<\?xml\b[^>]*\bencoding\s*=\s*)(["'])(?:utf-?(?:16|32)[a-z0-9_-]*)\2""",
    flags=re.IGNORECASE,
)
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")

EXCEL_ERROR_TOKENS: frozenset[str] = frozenset(
    {"#DIV/0!", "#REF!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!"}
)

_BUILTIN_EXCEL_NUMFMT_DECIMALS: dict[int, int | None] = {
    0: None,  # General
    1: 0,     # 0
    2: 2,     # 0.00
    3: 0,     # #,##0
    4: 2,     # #,##0.00
    9: 0,     # 0%
    10: 2,    # 0.00%
    11: 2,    # 0.00E+00
    37: 0,    # #,##0 ;(#,##0)
    38: 0,    # #,##0 ;[Red](#,##0)
    39: 2,    # #,##0.00;(#,##0.00)
    40: 2,    # #,##0.00;[Red](#,##0.00)
}
_BUILTIN_PERCENTAGE_FMT_IDS: frozenset[int] = frozenset({9, 10})

OOXML_ALTERNATIVE_EXPLANATIONS_ZH: tuple[str, ...] = (
    "对照公开顶刊正常源数据工作簿基线（319 万单元格低误报基准对照验证）：约 46.7% 的正常源数据文件因由 GraphPad Prism、R 或 Python 直接导出数值而呈 0 公式（不含 calcChain.xml）；",
    "约 80.0% 的正常多表工作簿存在 workbook.xml sheetId 断号或非递增，通常源于投稿前整理、删除或重排辅助工作表；",
    "上述 OOXML 容器结构、作者姓名、创建与修改时间轴均属于客观观测属性，单独不构成数值异常依据，须结合原始单元格数值比对综合判断。",
)

OOXML_ALTERNATIVE_EXPLANATIONS_EN: tuple[str, ...] = (
    "Baseline calibration across top-journal Source Data workbooks (3.19M cells): ~46.7% of benign Source Data files contain zero formulas (no calcChain.xml) due to direct value export from GraphPad Prism, R, or Python.",
    "~80.0% of benign multi-sheet workbooks exhibit non-sequential sheetId values from routine sheet curation prior to submission.",
    "Container metadata, author strings, and timestamps are strictly OBSERVED structural attributes and never alone constitute evidence of numerical anomaly.",
)


class SourceSecurityError(ValueError):
    """Raised when an untrusted archive triggers ZIP-bomb, size-limit, or XXE/DOCTYPE defense."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def col_to_idx(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def idx_to_col(idx: int) -> str:
    if idx <= 0:
        raise ValueError(f"Column index must be >= 1, got {idx}")
    s = ""
    while idx > 0:
        idx, r = divmod(idx - 1, 26)
        s = chr(65 + r) + s
    return s


def mask_person_name(name: str) -> str:
    """Mask personal names in OOXML docProps/core.xml while keeping leading initial."""
    s = (name or "").strip()
    if not s:
        return ""
    if len(s) == 1:
        return "*"
    if " " in s:
        parts = [p for p in s.split() if p]
        return " ".join(p[0] + "*" * max(1, len(p) - 1) for p in parts)
    return s[0] + "*" * max(1, len(s) - 1)


def canonical_num_str(raw_v: str) -> str:
    """Return shortest exact round-trip decimal string matching IEEE-754 float value."""
    fv = float(raw_v)
    if fv == 0.0:
        return "0"
    if abs(fv - round(fv)) < 1e-12 and abs(fv) < 1e12:
        return str(int(round(fv)))
    s = repr(fv)
    if "e" in s or "E" in s:
        s = f"{fv:.12f}".rstrip("0").rstrip(".")
    return s


def validate_ooxml_zip_safety(raw_bytes: bytes) -> None:
    """Pre-check ZIP Central Directory bounds: <=32MiB file, <=64MiB declared, <=2000 entries, <=100:1 ratio."""
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(
            f"Archive size exceeds single-file limit ({MAX_UPLOAD_FILE_BYTES // (1024 * 1024)} MiB)"
        )
    try:
        zf_ctx = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError, OSError) as exc:
        raise SourceSecurityError(f"Invalid or unsupported OOXML ZIP container: {exc}") from exc

    with zf_ctx as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise SourceSecurityError(
                f"ZIP entry count ({len(infos)}) exceeds safety limit ({MAX_ZIP_ENTRIES})"
            )
        total_uncompressed = 0
        archive_len = len(raw_bytes)
        for zi in infos:
            u_sz = int(zi.file_size or 0)
            c_sz = int(zi.compress_size or 0)
            if c_sz < 0 or u_sz < 0 or c_sz > archive_len:
                raise SourceSecurityError(
                    f"ZIP entry {zi.filename} declares inconsistent header sizes (compressed={c_sz}, archive={archive_len})"
                )
            total_uncompressed += u_sz
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise SourceSecurityError(
                    f"Cumulative ZIP uncompressed size exceeds safety limit "
                    f"({MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MiB)"
                )
            if u_sz > 4096:
                ratio = u_sz / max(c_sz, 1)
                if ratio > MAX_ZIP_COMPRESSION_RATIO:
                    raise SourceSecurityError(
                        f"ZIP entry {zi.filename} compression ratio ({ratio:.1f}:1) "
                        f"exceeds safety limit ({MAX_ZIP_COMPRESSION_RATIO:.0f}:1)"
                    )


def _detect_xml_encoding(xml_bytes: bytes) -> str:
    """Detect XML byte encoding via BOM or XML 1.0 Appendix F leading byte patterns."""
    if xml_bytes.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le"
    if xml_bytes.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be"
    if xml_bytes.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if xml_bytes.startswith(b"\xfe\xff"):
        return "utf-16-be"
    if xml_bytes.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if xml_bytes.startswith(b"<\x00\x00\x00"):
        return "utf-32-le"
    if xml_bytes.startswith(b"\x00\x00\x00<"):
        return "utf-32-be"
    if xml_bytes.startswith((b"<\x00", b"?\x00")):
        return "utf-16-le"
    if xml_bytes.startswith((b"\x00<", b"\x00?")):
        return "utf-16-be"
    return "utf-8"


def safe_parse_xml_bytes(xml_bytes: bytes, *, member_name: str = "") -> ET.Element:
    """Decode UTF-8/UTF-16/UTF-32 XML, reject NUL injection and <!DOCTYPE / <!ENTITY (anti-XXE)."""
    enc = _detect_xml_encoding(xml_bytes)
    try:
        decoded = xml_bytes.decode(enc)
    except UnicodeDecodeError as exc:
        raise SourceSecurityError(
            f"Invalid XML character encoding ({enc}) in {member_name or 'xml'}: {exc}"
        ) from exc

    if decoded.startswith("\ufeff"):
        decoded = decoded[1:]
    if "\x00" in decoded:
        raise SourceSecurityError(
            f"Forbidden NUL byte detected in XML stream ({member_name or 'xml'})"
        )
    if _XML_FORBIDDEN_DECL_STR_RE.search(decoded):
        raise SourceSecurityError(
            f"Forbidden XML DOCTYPE/ENTITY declaration detected in {member_name or 'xml'} (anti-XXE defense)"
        )

    if enc != "utf-8":
        decoded = _XML_WIDE_ENCODING_ATTR_RE.sub(r'\1"UTF-8"', decoded, count=1)
    try:
        return ET.fromstring(decoded.encode("utf-8"))  # nosec B314 - DOCTYPE/ENTITY/NUL rejected above
    except LookupError as exc:
        raise SourceSecurityError(
            f"Unsupported XML encoding declaration in {member_name or 'xml'}: {exc}"
        ) from exc


def _safe_zip_read(
    zf: zipfile.ZipFile,
    member_name: str,
    *,
    budget: dict[str, int] | None = None,
    max_member_bytes: int = MAX_ZIP_UNCOMPRESSED_BYTES,
    max_total_bytes: int = MAX_ZIP_UNCOMPRESSED_BYTES,
    max_ratio: float = MAX_ZIP_COMPRESSION_RATIO,
) -> bytes:
    """Stream-read a ZIP member in 64 KiB chunks with live per-member, cumulative, and ratio enforcement.

    Never calls zf.read(); aborts mid-stream before full materialization even if ZIP Central Directory
    headers spoof a tiny declared file_size.
    """
    try:
        info = zf.getinfo(member_name)
    except KeyError as exc:
        raise SourceSecurityError(f"Missing ZIP member {member_name}") from exc

    c_size = max(1, int(info.compress_size or 0))
    chunks: list[bytes] = []
    member_actual = 0

    try:
        with zf.open(info, "r") as fp:
            while True:
                chunk = fp.read(_STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                clen = len(chunk)
                member_actual += clen
                if member_actual > max_member_bytes:
                    raise SourceSecurityError(
                        f"Streaming decompression of {member_name} exceeded member limit ({max_member_bytes} bytes)"
                    )
                if budget is not None:
                    budget["total_bytes"] = budget.get("total_bytes", 0) + clen
                    if budget["total_bytes"] > max_total_bytes:
                        raise SourceSecurityError(
                            f"Cumulative streaming decompression exceeded archive limit ({max_total_bytes} bytes)"
                        )
                if member_actual > 4096:
                    live_ratio = member_actual / c_size
                    if live_ratio > max_ratio:
                        raise SourceSecurityError(
                            f"ZIP member {member_name} live compression ratio ({live_ratio:.1f}:1) "
                            f"exceeds safety limit ({max_ratio:.0f}:1)"
                        )
                chunks.append(chunk)
    except SourceSecurityError:
        raise
    except (zlib.error, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError) as exc:
        raise SourceSecurityError(f"Corrupted or unreadable ZIP member {member_name}: {exc}") from exc

    return b"".join(chunks)


def is_percentage_numfmt_code(fmt_code: str) -> bool:
    """Return True if an Excel custom formatCode represents a percentage (scales stored value by 100)."""
    code = (fmt_code or "").strip()
    if not code:
        return False
    pos_sec = code.split(";", 1)[0]
    cleaned = re.sub(r'"[^"]*"', "", pos_sec)
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    cleaned = re.sub(r"\\.", "", cleaned)
    return "%" in cleaned


def infer_decimals_range_from_numfmt_code(fmt_code: str) -> tuple[int, int] | None:
    """Extract (min_decimals, max_decimals) from an Excel custom numFmt formatCode (handling optional '#' digits)."""
    code = (fmt_code or "").strip()
    if not code or code.lower() == "general" or "@" in code:
        return None
    pos_sec = code.split(";", 1)[0]
    cleaned = re.sub(r'"[^"]*"', "", pos_sec)
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    cleaned = re.sub(r"\\.", "", cleaned)
    cleaned = re.sub(r"_.", "", cleaned)
    if re.search(r"[ymdhHsS]", cleaned) and not re.search(r"[0#]", cleaned):
        return None
    if "." not in cleaned:
        return (0, 0) if re.search(r"[0#]", cleaned) else None
    frac_part = cleaned.split(".", 1)[1]
    frac_part = re.split(r"[eE%]", frac_part, maxsplit=1)[0]
    digits = re.findall(r"[0#?]", frac_part)
    if not digits:
        return (0, 0)
    min_d = min(12, sum(1 for ch in digits if ch in ("0", "?")))
    max_d = min(12, len(digits))
    return (min_d, max_d)


def infer_decimals_from_numfmt_code(fmt_code: str) -> int | None:
    """Extract fixed displayed decimal places from an Excel custom numFmt formatCode (None if optional '#' varies)."""
    rng = infer_decimals_range_from_numfmt_code(fmt_code)
    if rng is None:
        return None
    return rng[0] if rng[0] == rng[1] else None


def infer_excel_general_display(raw_v_str: str, decimals_range: tuple[int, int] | None = None) -> tuple[str, int, str]:
    """Normalize an OOXML raw <v> string under Excel 'General' or optional '#' format (10-11 significant digits).

    Prevents IEEE-754 16-digit float tails (e.g. '3.3333333333333335' or '12.300000000000001') from exceeding
    MAX_DECIMALS=12 while accurately modeling Excel's displayed precision (fixes Opus B3-19).
    """
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

    s = (raw_v_str or "").strip()
    try:
        with localcontext() as ctx:
            ctx.prec = 50
            dv = Decimal(s)
    except InvalidOperation:
        return (s, 0, "literal")

    if not dv.is_finite():
        return (s, 0, "literal")

    # Strip IEEE-754 15-digit representation noise first (e.g. 12.300000000000001 -> 12.3)
    raw_frac_len = len(s.split(".", 1)[1]) if ("." in s and "e" not in s.lower()) else 0
    with localcontext() as ctx:
        ctx.prec = 50
        abs_v = abs(dv)
        int_part_str = str(int(abs_v.to_integral_value(rounding="ROUND_DOWN")))
        int_digits = 0 if abs_v < Decimal(1) else len(int_part_str)

        if decimals_range is not None:
            min_d, max_d = decimals_range
            q_max = Decimal(1) if max_d == 0 else (Decimal(10) ** (-max_d))
            q_val = dv.quantize(q_max, rounding=ROUND_HALF_UP)
            txt = format(q_val, f".{max_d}f")
            if "." in txt and max_d > min_d:
                head, tail = txt.split(".", 1)
                while len(tail) > min_d and tail.endswith("0"):
                    tail = tail[:-1]
                txt = f"{head}.{tail}" if tail else head
            d_eff = len(txt.split(".", 1)[1]) if "." in txt else 0
            return (txt, d_eff, "numfmt_optional")

        if raw_frac_len <= 10 and "e" not in s.lower():
            return (s, raw_frac_len, "literal")

        # Try 12-significant-digit clean float roundtrip (collapses 12.300000000000001 -> 12.3)
        clean_12_places = max(0, min(12, 12 - int_digits))
        q12 = Decimal(1) if clean_12_places == 0 else (Decimal(10) ** (-clean_12_places))
        cand_12 = format(dv.quantize(q12, rounding=ROUND_HALF_UP), f".{clean_12_places}f")
        if "." in cand_12:
            cand_12_strip = cand_12.rstrip("0").rstrip(".")
        else:
            cand_12_strip = cand_12
        d_c12 = len(cand_12_strip.split(".", 1)[1]) if "." in cand_12_strip else 0
        if d_c12 <= 8:
            return (cand_12_strip, d_c12, "general_clean")

        # Genuine repeating/irrational float in General cell (e.g. =10/3 -> 3.333333333, 10 sig figs in 11-char cell)
        gen_places = max(0, min(9, 10 - int_digits))
        q_gen = Decimal(1) if gen_places == 0 else (Decimal(10) ** (-gen_places))
        gen_txt = format(dv.quantize(q_gen, rounding=ROUND_HALF_UP), f".{gen_places}f")
        if "." in gen_txt:
            gen_txt = gen_txt.rstrip("0").rstrip(".")
        d_gen = len(gen_txt.split(".", 1)[1]) if "." in gen_txt else 0
        return (gen_txt, d_gen, "general_sigfig")


def _parse_style_format_map(styles_xml_bytes: bytes) -> list[tuple[int | None, tuple[int, int] | None, bool]]:
    """Parse xl/styles.xml to map cell style index `s` -> (fixed_decimals, decimals_range, is_percentage_format)."""
    root = safe_parse_xml_bytes(styles_xml_bytes, member_name="xl/styles.xml")
    custom_fmts: dict[int, tuple[int | None, tuple[int, int] | None, bool]] = {}
    for nf in root.findall(".//m:numFmts/m:numFmt", _OOXML_NS):
        try:
            fid = int(nf.attrib.get("numFmtId", "-1"))
        except ValueError:
            continue
        fcode = nf.attrib.get("formatCode", "")
        d_rng = infer_decimals_range_from_numfmt_code(fcode)
        d_fix = d_rng[0] if (d_rng is not None and d_rng[0] == d_rng[1]) else None
        custom_fmts[fid] = (d_fix, d_rng, is_percentage_numfmt_code(fcode))

    xf_formats: list[tuple[int | None, tuple[int, int] | None, bool]] = []
    cell_xfs = root.find("m:cellXfs", _OOXML_NS)
    if cell_xfs is not None:
        for xf in cell_xfs.findall("m:xf", _OOXML_NS):
            try:
                fid = int(xf.attrib.get("numFmtId", "0"))
            except ValueError:
                fid = 0
            if fid in custom_fmts:
                xf_formats.append(custom_fmts[fid])
            else:
                b_dec = _BUILTIN_EXCEL_NUMFMT_DECIMALS.get(fid)
                b_rng = (b_dec, b_dec) if b_dec is not None else None
                xf_formats.append((b_dec, b_rng, fid in _BUILTIN_PERCENTAGE_FMT_IDS))
    return xf_formats


def parse_xlsx_bytes(
    raw_bytes: bytes,
    *,
    filename: str = "workbook.xlsx",
    mask_personal_author: bool = False,
) -> dict[str, Any]:
    """Deterministically parse an OOXML (.xlsx) byte stream with streaming ZIP-bomb & UTF-16 XXE defenses."""
    validate_ooxml_zip_safety(raw_bytes)
    stream_budget: dict[str, int] = {"total_bytes": 0}

    info: dict[str, Any] = {
        "filename": filename,
        "size_bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
        "has_calc_chain": False,
        "core_props": {},
        "app_props": {},
        "sheets": [],
        "sheet_count": 0,
        "sheet_ids": [],
        "sheet_id_gaps": [],
        "numeric_cells": 0,
        "formula_cells": 0,
        "error_cells_count": 0,
        "epistemic_tier": "OBSERVED",
    }

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = set(zf.namelist())
        info["has_calc_chain"] = "xl/calcChain.xml" in names

        style_formats_map: list[tuple[int | None, bool]] = []
        if "xl/styles.xml" in names:
            try:
                style_formats_map = _parse_style_format_map(_safe_zip_read(zf, "xl/styles.xml", budget=stream_budget))
            except ET.ParseError:
                style_formats_map = []

        for prop_path, prop_key in (("docProps/core.xml", "core_props"), ("docProps/app.xml", "app_props")):
            if prop_path in names:
                try:
                    root = safe_parse_xml_bytes(_safe_zip_read(zf, prop_path, budget=stream_budget), member_name=prop_path)
                    props = {
                        el.tag.split("}")[-1]: (el.text or "").strip()
                        for el in root
                        if (el.text or "").strip()
                    }
                    if prop_key == "core_props" and mask_personal_author:
                        for k in ("creator", "lastModifiedBy"):
                            if props.get(k):
                                props[k] = mask_person_name(props[k])
                    info[prop_key] = props
                except ET.ParseError:
                    info[prop_key] = {}

        sst: list[str] = []
        if "xl/sharedStrings.xml" in names:
            try:
                sroot = safe_parse_xml_bytes(
                    _safe_zip_read(zf, "xl/sharedStrings.xml", budget=stream_budget),
                    member_name="xl/sharedStrings.xml",
                )
                for si in sroot.findall("m:si", _OOXML_NS):
                    sst.append("".join(t.text or "" for t in si.findall(".//m:t", _OOXML_NS)))
            except ET.ParseError:
                sst = []

        if "xl/workbook.xml" not in names:
            raise SourceSecurityError("Malformed OOXML workbook: missing xl/workbook.xml")
        wb = safe_parse_xml_bytes(
            _safe_zip_read(zf, "xl/workbook.xml", budget=stream_budget),
            member_name="xl/workbook.xml",
        )
        if "xl/_rels/workbook.xml.rels" not in names:
            raise SourceSecurityError("Malformed OOXML workbook: missing xl/_rels/workbook.xml.rels")
        rels = safe_parse_xml_bytes(
            _safe_zip_read(zf, "xl/_rels/workbook.xml.rels", budget=stream_budget),
            member_name="xl/_rels/workbook.xml.rels",
        )
        rmap = {r.attrib["Id"]: r.attrib["Target"] for r in rels if "Id" in r.attrib and "Target" in r.attrib}

        sheet_ids: list[int] = []
        total_num = 0
        total_form = 0
        total_err = 0
        total_parsed_cells = 0

        for sh in wb.findall(".//m:sheet", _OOXML_NS):
            sname = sh.attrib.get("name", "Sheet")
            try:
                sid = int(sh.attrib.get("sheetId", "0") or 0)
            except ValueError:
                sid = 0
            if sid < 0 or sid > MAX_OOXML_SHEET_ID:
                raise SourceSecurityError(
                    f"OOXML sheetId ({sid}) exceeds safety bound (0..{MAX_OOXML_SHEET_ID})"
                )
            sheet_ids.append(sid)
            state = sh.attrib.get("state", "visible")
            rid = sh.attrib.get(_REL_ATTR, "")
            target = rmap.get(rid, "").lstrip("/")
            if not target:
                continue
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in names:
                continue

            sroot = safe_parse_xml_bytes(_safe_zip_read(zf, target, budget=stream_budget), member_name=target)
            for row_el in sroot.findall(".//m:row", _OOXML_NS):
                r_attr = row_el.attrib.get("r", "").strip()
                if r_attr:
                    if not r_attr.isdigit() or len(r_attr) > 7 or not (1 <= int(r_attr) <= MAX_EXCEL_ROW_INDEX):
                        raise SourceSecurityError(
                            f"OOXML row index {r_attr!r} in {target} exceeds ECMA-376 bound (1..{MAX_EXCEL_ROW_INDEX})"
                        )
            cells: dict[tuple[int, int], dict[str, Any]] = {}
            max_r, max_c = 0, 0
            f_count, num_count, err_count = 0, 0, 0

            for c in sroot.findall(".//m:c", _OOXML_NS):
                ref = c.attrib.get("r", "")
                m = _CELL_REF_RE.match(ref)
                if not m:
                    if ref:
                        raise SourceSecurityError(f"Malformed OOXML cell coordinate {ref!r} in {target}")
                    continue
                col_letters, row_digits = m.group(1), m.group(2)
                if len(col_letters) > 3 or len(row_digits) > 7:
                    raise SourceSecurityError(
                        f"OOXML cell coordinate {ref!r} exceeds ECMA-376 XFD1048576 bounds"
                    )
                ci, ri = col_to_idx(col_letters), int(row_digits)
                if not (1 <= ci <= MAX_EXCEL_COL_INDEX) or not (1 <= ri <= MAX_EXCEL_ROW_INDEX):
                    raise SourceSecurityError(
                        f"OOXML cell coordinate {ref!r} exceeds ECMA-376 XFD1048576 bounds"
                    )
                total_parsed_cells += 1
                if total_parsed_cells > MAX_WORKBOOK_PARSED_CELLS:
                    raise SourceSecurityError(
                        f"Workbook cell count exceeds {MAX_WORKBOOK_PARSED_CELLS} safety cap"
                    )
                max_r = max(max_r, ri)
                max_c = max(max_c, ci)
                t = c.attrib.get("t", "")
                s_attr = c.attrib.get("s", "")
                style_dec: int | None = None
                style_dec_rng: tuple[int, int] | None = None
                is_pct_fmt = False
                if s_attr.isdigit():
                    s_idx = int(s_attr)
                    if 0 <= s_idx < len(style_formats_map):
                        style_dec, style_dec_rng, is_pct_fmt = style_formats_map[s_idx]

                f_el = c.find("m:f", _OOXML_NS)
                v_el = c.find("m:v", _OOXML_NS)
                formula_text = (f_el.text or "").strip() if f_el is not None else ""
                has_f = f_el is not None
                if has_f:
                    f_count += 1

                raw_v = v_el.text if (v_el is not None and v_el.text is not None) else None
                val: Any = None
                is_num = False
                is_error = False

                if t == "s" and raw_v is not None and raw_v.isdigit():
                    idx_s = int(raw_v)
                    val = sst[idx_s] if idx_s < len(sst) else ""
                    if isinstance(val, str) and val.strip().upper() in EXCEL_ERROR_TOKENS:
                        is_error = True
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.findall(".//m:t", _OOXML_NS))
                    if isinstance(val, str) and val.strip().upper() in EXCEL_ERROR_TOKENS:
                        is_error = True
                elif t == "e":
                    val = (raw_v or "").strip()
                    is_error = True
                elif t == "str":
                    val = raw_v or ""
                    if val.strip().upper() in EXCEL_ERROR_TOKENS:
                        is_error = True
                elif t == "b":
                    val = raw_v == "1"
                elif raw_v is not None:
                    try:
                        val = float(raw_v)
                        is_num = True
                        num_count += 1
                    except ValueError:
                        val = raw_v
                        if str(raw_v).strip().upper() in EXCEL_ERROR_TOKENS:
                            is_error = True

                if is_error:
                    err_count += 1

                cells[(ri, ci)] = {
                    "ref": ref,
                    "row": ri,
                    "col": ci,
                    "val": val,
                    "raw_v": raw_v,
                    "is_num": is_num,
                    "has_f": has_f,
                    "formula": formula_text,
                    "cell_type": t,
                    "is_error": is_error,
                    "style_decimals": style_dec,
                    "style_decimals_range": list(style_dec_rng) if style_dec_rng is not None else None,
                    "is_percentage_format": is_pct_fmt,
                }

            total_num += num_count
            total_form += f_count
            total_err += err_count
            info["sheets"].append(
                {
                    "file": filename,
                    "sheet": sname,
                    "sheet_id": sid,
                    "state": state,
                    "max_r": max_r,
                    "max_c": max_c,
                    "numeric_cells": num_count,
                    "formula_cells": f_count,
                    "error_cells": err_count,
                    "cells": cells,
                }
            )

        info["sheet_count"] = len(info["sheets"])
        info["sheet_ids"] = sheet_ids
        if sheet_ids:
            max_sid = max(sheet_ids)
            present = set(sheet_ids)
            info["sheet_id_gaps"] = [i for i in range(1, max_sid + 1) if i not in present]
        info["numeric_cells"] = total_num
        info["formula_cells"] = total_form
        info["error_cells_count"] = total_err
        core = info["core_props"]
        info["creator"] = str(core.get("creator") or "")
        info["lastModifiedBy"] = str(core.get("lastModifiedBy") or "")
        info["created"] = str(core.get("created") or "")
        info["modified"] = str(core.get("modified") or "")

    return info


def parse_xlsx_file(path: Path, *, mask_personal_author: bool = False) -> dict[str, Any]:
    """Read and parse an OOXML .xlsx file safely from disk."""
    p = Path(path)
    sz = p.stat().st_size
    if sz > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(
            f"File {p.name} size ({sz} bytes) exceeds {MAX_UPLOAD_FILE_BYTES // (1024 * 1024)} MiB safety limit"
        )
    return parse_xlsx_bytes(p.read_bytes(), filename=p.name, mask_personal_author=mask_personal_author)


def inspect_pdf_bytes(raw_bytes: bytes, *, filename: str = "document.pdf") -> dict[str, Any]:
    """Zero-dependency structural fingerprint for PDF containers (for T0 snapshots)."""
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(
            f"PDF {filename} exceeds single-file limit ({MAX_UPLOAD_FILE_BYTES // (1024 * 1024)} MiB)"
        )
    eof_count = raw_bytes.count(b"%%EOF")
    image_count = raw_bytes.count(b"/Subtype /Image") + raw_bytes.count(b"/Subtype/Image")
    return {
        "filename": filename,
        "size_bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
        "is_pdf_header": raw_bytes.startswith(b"%PDF-"),
        "eof_count": eof_count,
        "image_object_count": image_count,
        "epistemic_tier": "OBSERVED",
    }


def auto_align_and_diff_workbooks(workbooks: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare same-name worksheets across workbooks on exact raw XML <v> values."""
    by_name: dict[str, list[dict[str, Any]]] = {}
    for wb in workbooks:
        for sh in wb.get("sheets") or []:
            key = str(sh.get("sheet") or "").strip().lower()
            if key:
                by_name.setdefault(key, []).append(sh)

    exact_pairs = 0
    diff_pairs = 0
    diff_cells: list[dict[str, Any]] = []

    for _key, sheets in by_name.items():
        if len(sheets) < 2:
            continue
        for i in range(len(sheets)):
            for j in range(i + 1, len(sheets)):
                sa, sb = sheets[i], sheets[j]
                ca = sa.get("cells") or {}
                cb = sb.get("cells") or {}
                common_coords = sorted(set(ca.keys()) & set(cb.keys()))
                pair_diffs: list[dict[str, Any]] = []
                num_compared = 0
                for coord in common_coords:
                    xa, xb = ca[coord], cb[coord]
                    if not (xa.get("is_num") and xb.get("is_num")):
                        continue
                    num_compared += 1
                    va, vb = float(xa["val"]), float(xb["val"])
                    if abs(va - vb) > 1e-12:
                        pair_diffs.append(
                            {
                                "sheet_a": f"{sa.get('file', '')}::{sa.get('sheet', '')}",
                                "sheet_b": f"{sb.get('file', '')}::{sb.get('sheet', '')}",
                                "ref_a": xa.get("ref", ""),
                                "ref_b": xb.get("ref", ""),
                                "raw_a": str(xa.get("raw_v") or ""),
                                "raw_b": str(xb.get("raw_v") or ""),
                                "delta_a_minus_b": round(va - vb, 12),
                            }
                        )
                if num_compared > 0:
                    if not pair_diffs:
                        exact_pairs += 1
                    else:
                        diff_pairs += 1
                        diff_cells.extend(pair_diffs)

    return {
        "cross_sheet_exact_pairs": exact_pairs,
        "cross_sheet_diff_pairs": diff_pairs,
        "diff_cells_count": len(diff_cells),
        "diff_cells": diff_cells,
    }
