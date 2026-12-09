# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Read-only instrument binary header verifier (`trace_header`) for Axon `.abf` and Flow Cytometry `.fcs`.

Pure Python >= 3.10 standard library (`struct`) only. Zero third-party dependencies:
  1. Axon Binary Format `.abf` (`ABF ` v1.x and `ABF2` v2.x): verifies magic signature,
     acquisition mode, ADC channel count, sample interval, bytes-per-sample (`int16` vs `float32`),
     data section block offset, and file byte-size vs declared sample count consistency.
  2. Flow Cytometry Standard `.fcs` (`FCS2.0` / `FCS3.0` / `FCS3.1` / `FCS3.2`): parses the
     58-byte ASCII offset header, delimiter-escaped `TEXT` segment (`$TOT`, `$PAR`, `$MODE`,
     `$DATATYPE`, `$BYTEORD`, `$PnB`, large-file `$BEGINDATA`/`$ENDDATA`), and verifies exact
     `DATA` byte-span closure against `$TOT * bytes_per_event`.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import MAX_UPLOAD_FILE_BYTES, sha256_bytes

TRACE_STATUS_CONSISTENT = "CONSISTENT_HEADER"
TRACE_STATUS_MISMATCH = "HEADER_SIZE_OR_OFFSET_MISMATCH"
TRACE_STATUS_CORRUPT = "TRUNCATED_OR_CORRUPT_HEADER"
TRACE_STATUS_UNSUPPORTED = "UNSUPPORTED_TRACE_FORMAT"

TRACE_ALT_EXPLANATIONS_EN: tuple[str, ...] = (
    "Header-only exports or truncated network downloads commonly produce file sizes smaller than the declared DATA section span.",
    "In FCS 3.0/3.1 files exceeding 99,999,999 bytes, fixed 8-byte ASCII HEADER offsets are set to 0 and superseded by $BEGINDATA/$ENDDATA keywords in the TEXT segment.",
    "Variable-width or bit-packed FCS modes ($MODE != 'L' or non-byte-multiple $PnB) and synch-array episodic ABF recordings carry legitimate trailer/metadata blocks beyond raw sample bytes.",
)


def _inspect_abf1_header(raw_bytes: bytes, *, total_file_size: int, filename: str) -> dict[str, Any]:
    if len(raw_bytes) < 512:
        return {
            "format": "abf_v1",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": f"ABF v1 header requires >= 512 bytes, got {len(raw_bytes)}",
        }
    file_ver = struct.unpack_from("<f", raw_bytes, 4)[0]
    op_mode = struct.unpack_from("<h", raw_bytes, 8)[0]
    actual_acq_len = struct.unpack_from("<i", raw_bytes, 10)[0]
    actual_episodes = struct.unpack_from("<i", raw_bytes, 16)[0]
    data_sec_ptr = struct.unpack_from("<i", raw_bytes, 40)[0]
    data_format = struct.unpack_from("<h", raw_bytes, 100)[0]
    adc_channels = struct.unpack_from("<h", raw_bytes, 120)[0]
    sample_interval_us = struct.unpack_from("<f", raw_bytes, 122)[0]

    issues: list[str] = []
    if not math.isfinite(file_ver) or file_ver <= 0.0 or file_ver > 10.0:
        issues.append(f"Implausible ABF v1 version float: {file_ver}")
    if adc_channels <= 0 or adc_channels > 64:
        issues.append(f"Invalid ADC channel count: {adc_channels}")
    if not math.isfinite(sample_interval_us) or sample_interval_us <= 0.0:
        issues.append(f"Non-positive ADC sample interval (us): {sample_interval_us}")
    if data_format not in (0, 1):
        issues.append(f"Unknown nDataFormat code: {data_format} (expected 0=int16 or 1=float32)")
    if actual_acq_len < 0 or data_sec_ptr <= 0:
        issues.append(f"Negative/zero data pointer or sample length (ptr={data_sec_ptr}, samples={actual_acq_len})")

    bytes_per_sample = 2 if data_format == 0 else 4
    expected_min_bytes = max(0, data_sec_ptr) * 512 + max(0, actual_acq_len) * bytes_per_sample
    if total_file_size < expected_min_bytes:
        issues.append(
            f"File byte size ({total_file_size}) is smaller than declared data section end ({expected_min_bytes})"
        )

    status = TRACE_STATUS_CONSISTENT if not issues else TRACE_STATUS_MISMATCH
    return {
        "format": "abf_v1",
        "filename": filename,
        "sha256_prefix_header": sha256_bytes(raw_bytes[:2048]),
        "status": status,
        "header": {
            "version": round(float(file_ver), 4) if math.isfinite(file_ver) else None,
            "operation_mode": op_mode,
            "adc_channels": adc_channels,
            "sample_interval_us": round(float(sample_interval_us), 4) if math.isfinite(sample_interval_us) else None,
            "sample_dtype": "int16" if data_format == 0 else ("float32" if data_format == 1 else f"code_{data_format}"),
            "actual_samples": actual_acq_len,
            "actual_episodes": actual_episodes,
            "data_offset_bytes": data_sec_ptr * 512,
            "expected_min_file_bytes": expected_min_bytes,
            "actual_file_bytes": total_file_size,
        },
        "issues": issues,
        "observed_facts": (
            f"ABF v1 header ({adc_channels} ch, dt={sample_interval_us:.3g} us, samples={actual_acq_len}): "
            f"actual_file_bytes={total_file_size}, expected_min_bytes={expected_min_bytes}."
        ),
        "mathematical_tests": (
            f"Checked data_offset ({data_sec_ptr}*512) + actual_samples ({actual_acq_len}) * {bytes_per_sample}B <= {total_file_size}B."
        ),
        "alternative_explanations": list(TRACE_ALT_EXPLANATIONS_EN),
    }


def _inspect_abf2_header(raw_bytes: bytes, *, total_file_size: int, filename: str) -> dict[str, Any]:
    if len(raw_bytes) < 512:
        return {
            "format": "abf_v2",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": f"ABF2 header requires >= 512 bytes, got {len(raw_bytes)}",
        }
    v_b = struct.unpack_from("<4B", raw_bytes, 4)
    ver_str = f"{v_b[3]}.{v_b[2]}.{v_b[1]}.{v_b[0]}"
    actual_episodes = struct.unpack_from("<I", raw_bytes, 12)[0]
    start_date_ymd = struct.unpack_from("<I", raw_bytes, 16)[0]
    start_time_ms = struct.unpack_from("<I", raw_bytes, 20)[0]
    data_format = struct.unpack_from("<H", raw_bytes, 30)[0]

    # SectionMap entries: <IIq (uBlockIndex, uBytes, llNumEntries)
    proto_blk, proto_bytes, _ = struct.unpack_from("<IIq", raw_bytes, 76)
    adc_blk, adc_bytes, adc_entries = struct.unpack_from("<IIq", raw_bytes, 92)
    data_blk, data_item_bytes, data_entries = struct.unpack_from("<IIq", raw_bytes, 236)

    issues: list[str] = []
    if adc_entries <= 0 or adc_entries > 128:
        issues.append(f"Invalid ABF2 ADCSection channel count: {adc_entries}")
    if data_format not in (0, 1):
        issues.append(f"Unknown ABF2 nDataFormat: {data_format}")
    expected_bps = 2 if data_format == 0 else 4
    eff_bps = int(data_item_bytes) if data_item_bytes in (2, 4, 8) else expected_bps
    if data_item_bytes not in (0, expected_bps):
        issues.append(f"DataSection uBytes ({data_item_bytes}) disagrees with nDataFormat bytes ({expected_bps})")
    if data_entries < 0 or (data_entries > 0 and data_blk == 0):
        issues.append(f"Invalid DataSection map (block={data_blk}, entries={data_entries})")

    data_offset = int(data_blk) * 512
    expected_min_bytes = data_offset + max(0, int(data_entries)) * eff_bps
    if total_file_size < expected_min_bytes:
        issues.append(
            f"File byte size ({total_file_size}) is smaller than ABF2 DataSection span ({expected_min_bytes})"
        )

    status = TRACE_STATUS_CONSISTENT if not issues else TRACE_STATUS_MISMATCH
    return {
        "format": "abf_v2",
        "filename": filename,
        "sha256_prefix_header": sha256_bytes(raw_bytes[:2048]),
        "status": status,
        "header": {
            "version": ver_str,
            "start_date_yyyymmdd": start_date_ymd,
            "start_time_ms": start_time_ms,
            "adc_channels": int(adc_entries),
            "sample_dtype": "int16" if data_format == 0 else ("float32" if data_format == 1 else f"code_{data_format}"),
            "actual_samples": int(data_entries),
            "actual_episodes": int(actual_episodes),
            "protocol_block": int(proto_blk),
            "protocol_bytes": int(proto_bytes),
            "adc_section_block": int(adc_blk),
            "adc_section_entry_bytes": int(adc_bytes),
            "data_offset_bytes": data_offset,
            "expected_min_file_bytes": expected_min_bytes,
            "actual_file_bytes": total_file_size,
        },
        "issues": issues,
        "observed_facts": (
            f"ABF2 v{ver_str} header ({adc_entries} ch, date={start_date_ymd}, samples={data_entries}): "
            f"actual_file_bytes={total_file_size}, expected_min_bytes={expected_min_bytes}."
        ),
        "mathematical_tests": (
            f"Verified SectionMap DataSection offset ({data_blk}*512) + {data_entries} * {eff_bps}B <= {total_file_size}B."
        ),
        "alternative_explanations": list(TRACE_ALT_EXPLANATIONS_EN),
    }


def _parse_fcs_text_segment(seg_bytes: bytes) -> dict[str, str]:
    """Parse FCS delimiter-encoded TEXT segment with ISAC double-delimiter escaping."""
    text = seg_bytes.decode("latin-1", errors="replace")
    if len(text) < 2:
        raise ValueError("Empty FCS TEXT segment")
    delim = text[0]
    body = text[1:]
    tokens: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == delim:
            if i + 1 < n and body[i + 1] == delim:
                cur.append(delim)
                i += 2
                continue
            tokens.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(ch)
            i += 1
    if cur and "".join(cur).strip():
        tokens.append("".join(cur))
    kv: dict[str, str] = {}
    for idx in range(0, len(tokens) - 1, 2):
        k = tokens[idx].strip().upper()
        v = tokens[idx + 1].strip()
        if k:
            kv[k] = v
    return kv


def _inspect_fcs_header(raw_bytes: bytes, *, total_file_size: int, filename: str) -> dict[str, Any]:
    if len(raw_bytes) < 58:
        return {
            "format": "fcs",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": f"FCS HEADER requires >= 58 bytes, got {len(raw_bytes)}",
        }
    magic = raw_bytes[:6].decode("ascii", errors="replace")
    try:
        text_start = int(raw_bytes[10:18].decode("ascii").strip() or "0")
        text_end = int(raw_bytes[18:26].decode("ascii").strip() or "0")
        data_start = int(raw_bytes[26:34].decode("ascii").strip() or "0")
        data_end = int(raw_bytes[34:42].decode("ascii").strip() or "0")
    except ValueError as exc:
        return {
            "format": "fcs",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": f"Non-integer ASCII offset in FCS 58-byte HEADER: {exc}",
        }

    if text_start < 58 or text_end <= text_start or text_end >= len(raw_bytes):
        return {
            "format": "fcs",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": f"FCS TEXT offsets [{text_start}, {text_end}] out of bounds for read buffer ({len(raw_bytes)}B)",
        }

    try:
        kv = _parse_fcs_text_segment(raw_bytes[text_start : text_end + 1])
    except ValueError as exc:
        return {"format": "fcs", "filename": filename, "status": TRACE_STATUS_CORRUPT, "error": str(exc)}

    eff_d_start = data_start if data_start > 0 else int(kv.get("$BEGINDATA", "0").strip() or "0")
    eff_d_end = data_end if data_end > 0 else int(kv.get("$ENDDATA", "0").strip() or "0")

    issues: list[str] = []
    tot_events = int(kv.get("$TOT", "-1").strip() or "-1") if kv.get("$TOT", "").strip().isdigit() else -1
    par_count = int(kv.get("$PAR", "-1").strip() or "-1") if kv.get("$PAR", "").strip().isdigit() else -1
    mode = kv.get("$MODE", "L").upper()
    dtype = kv.get("$DATATYPE", "").upper()
    byteord = kv.get("$BYTEORD", "")

    if tot_events < 0 or par_count <= 0:
        issues.append(f"Missing or invalid $TOT ({kv.get('$TOT')!r}) or $PAR ({kv.get('$PAR')!r})")
    if byteord and byteord not in {"1,2,3,4", "4,3,2,1", "1,2", "2,1"}:
        issues.append(f"Non-standard $BYTEORD specification: {byteord!r}")
    if eff_d_start <= 0 or eff_d_end < eff_d_start or eff_d_end >= total_file_size:
        if not (tot_events == 0 and eff_d_start == 0 and eff_d_end == 0):
            issues.append(
                f"DATA segment byte offsets [{eff_d_start}, {eff_d_end}] exceed or disagree with file size ({total_file_size})"
            )

    bits_per_event = 0
    all_byte_aligned = True
    if par_count > 0:
        for p_idx in range(1, par_count + 1):
            b_str = kv.get(f"$P{p_idx}B", "").strip()
            if not b_str.isdigit() or int(b_str) <= 0:
                all_byte_aligned = False
                issues.append(f"Missing or non-integer $P{p_idx}B bit width: {b_str!r}")
            else:
                bw = int(b_str)
                bits_per_event += bw
                if bw % 8 != 0:
                    all_byte_aligned = False

    expected_data_bytes: int | None = None
    actual_data_bytes = (eff_d_end - eff_d_start + 1) if (eff_d_end >= eff_d_start > 0) else 0
    if mode == "L" and dtype in {"I", "F", "D"} and tot_events >= 0 and par_count > 0 and all_byte_aligned:
        expected_data_bytes = tot_events * (bits_per_event // 8)
        if actual_data_bytes != expected_data_bytes:
            issues.append(
                f"List-mode DATA span ({actual_data_bytes}B) != $TOT ({tot_events}) * event_bytes ({bits_per_event // 8}B) = {expected_data_bytes}B"
            )

    status = TRACE_STATUS_CONSISTENT if not issues else TRACE_STATUS_MISMATCH
    return {
        "format": "fcs",
        "filename": filename,
        "fcs_version": magic,
        "sha256_prefix_header": sha256_bytes(raw_bytes[: min(len(raw_bytes), 4096)]),
        "status": status,
        "header": {
            "text_start": text_start,
            "text_end": text_end,
            "data_start": eff_d_start,
            "data_end": eff_d_end,
            "tot_events": tot_events,
            "parameters": par_count,
            "mode": mode,
            "datatype": dtype,
            "byteord": byteord,
            "expected_data_bytes": expected_data_bytes,
            "actual_data_bytes": actual_data_bytes,
            "actual_file_bytes": total_file_size,
        },
        "issues": issues,
        "observed_facts": (
            f"{magic} header ($TOT={tot_events}, $PAR={par_count}, $DATATYPE={dtype}, $BYTEORD={byteord}): "
            f"DATA=[{eff_d_start}..{eff_d_end}] ({actual_data_bytes}B) inside {total_file_size}B file."
        ),
        "mathematical_tests": (
            f"Checked $TOT ({tot_events}) * sum($PnB)/8 ({bits_per_event // 8}B) == {expected_data_bytes}B vs DATA span {actual_data_bytes}B."
        ),
        "alternative_explanations": list(TRACE_ALT_EXPLANATIONS_EN),
    }


def inspect_trace_header_bytes(
    raw_bytes: bytes,
    *,
    total_file_size: int | None = None,
    filename: str = "",
) -> dict[str, Any]:
    """Inspect an Axon `.abf` (v1/v2) or Flow Cytometry `.fcs` (2.0–3.2) header buffer."""
    fsize = len(raw_bytes) if total_file_size is None else int(total_file_size)
    if len(raw_bytes) < 4:
        return {
            "format": "unknown",
            "filename": filename,
            "status": TRACE_STATUS_CORRUPT,
            "error": "File shorter than 4-byte magic signature",
        }
    if raw_bytes.startswith(b"ABF "):
        return _inspect_abf1_header(raw_bytes, total_file_size=fsize, filename=filename)
    if raw_bytes.startswith(b"ABF2"):
        return _inspect_abf2_header(raw_bytes, total_file_size=fsize, filename=filename)
    if raw_bytes[:6] in {b"FCS2.0", b"FCS3.0", b"FCS3.1", b"FCS3.2"}:
        return _inspect_fcs_header(raw_bytes, total_file_size=fsize, filename=filename)
    return {
        "format": "unknown",
        "filename": filename,
        "status": TRACE_STATUS_UNSUPPORTED,
        "error": f"Unrecognized instrument header magic: {raw_bytes[:6]!r}",
    }


def inspect_trace_header_file(path: str | Path, *, max_header_read_bytes: int = 2 * 1024 * 1024) -> dict[str, Any]:
    """Read only the bounded leading header slice (default <=2 MiB) plus exact stat().st_size."""
    p = Path(path)
    st_size = p.stat().st_size
    if st_size > MAX_UPLOAD_FILE_BYTES * 16:  # Allow inspecting headers of recordings up to 512 MiB safely
        raise ValueError("Recording file exceeds 512 MiB inspection bound")
    with p.open("rb") as fh:
        head = fh.read(max_header_read_bytes)
    return inspect_trace_header_bytes(head, total_file_size=st_size, filename=p.name)
