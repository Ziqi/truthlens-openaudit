# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Zero-copyright `T0` silent in-place replacement watch ledger (`watch_ledger`).

Pure Python >= 3.10 standard library (`hashlib`, `csv`, `json`, `time`) only:
  - Batch `init` and `verify` across `.xlsx`, `.csv`, `.tsv`, and `.pdf` manifests or directories.
  - Hard zero-copyright invariants: `contains_raw_cell_values = False` and `contains_raw_text_headers = False`.
  - Domain-separated SHA-256 Merkle trees over column vectors -> worksheets -> workbooks -> ledger root.
  - Optional offline `RFC 3161` `.tsr` TimeStampResp digest & imprint verification.
  - Sub-millisecond (`< 1 ms`) hierarchical short-circuit diffing that pinpoints exact modified worksheets
    and contiguous column intervals (e.g. `Fig1a!B:D`), while distinguishing benign container repacking
    (`CONTAINER_REPACKED_DATA_IDENTICAL`) from value-level modifications (`SILENT_IN_PLACE_REPLACEMENT`).
"""

from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import json
import time
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    canonical_num_str,
    col_to_idx,
    idx_to_col,
    inspect_pdf_bytes,
    parse_xlsx_bytes,
    sha256_bytes,
)
from truthlens_openaudit.t0_snapshot import build_rfc3161_tsq, verify_rfc3161_response

WATCH_STATUS_IDENTICAL = "IDENTICAL_T0_LEDGER"
WATCH_STATUS_METADATA_ONLY = "CONTAINER_REPACKED_DATA_IDENTICAL"
WATCH_STATUS_REPLACED = "SILENT_IN_PLACE_REPLACEMENT"

SUPPORTED_LEDGER_SUFFIXES: frozenset[str] = frozenset({".xlsx", ".csv", ".tsv", ".pdf"})

WATCH_LEDGER_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Publisher production workflows or automated archive mirrors may re-save OOXML ZIP containers or update docProps timestamps without modifying underlying cell vectors (reported as CONTAINER_REPACKED_DATA_IDENTICAL).",
    "Authors may submit formal post-publication Author Corrections or Corrigenda where the publisher overwrites supplementary filenames in place rather than versioning attachment URLs.",
    "Formatting-only CSV/TSV normalizations (such as trailing newline or UTF-8 BOM stripping) alter raw file SHA-256 digests while preserving canonical column Merkle roots.",
)


def merkle_root_sha256(leaves: Sequence[str]) -> str:
    """Compute a deterministic RFC-6962-style domain-separated binary SHA-256 Merkle root."""
    if not leaves:
        return hashlib.sha256(b"\x00openaudit.empty_merkle_tree").hexdigest()
    level = [hashlib.sha256(b"\x00" + item.encode("utf-8")).digest() for item in leaves]
    while len(level) > 1:
        nxt: list[bytes] = []
        i = 0
        n = len(level)
        while i < n:
            if i + 1 < n:
                nxt.append(hashlib.sha256(b"\x01" + level[i] + level[i + 1]).digest())
                i += 2
            else:
                nxt.append(level[i])
                i += 1
        level = nxt
    return level[0].hex()


def _column_leaf_token(col_rec: dict[str, Any]) -> str:
    return (
        f"{col_rec['col_letter']}:{col_rec['header_sha256']}:"
        f"{col_rec['cell_count']}:{col_rec['numeric_count']}:{col_rec['vector_sha256']}"
    )


def _format_contiguous_col_intervals(col_letters: Sequence[str]) -> list[str]:
    """Compress a collection of column letters (e.g. `['B', 'C', 'D', 'G']`) into intervals (`['B:D', 'G:G']`)."""
    idxs = sorted({col_to_idx(c) for c in col_letters if c})
    if not idxs:
        return []
    ranges: list[str] = []
    start = prev = idxs[0]
    for cur in idxs[1:]:
        if cur == prev + 1:
            prev = cur
        else:
            ranges.append(f"{idx_to_col(start)}:{idx_to_col(prev)}")
            start = prev = cur
    ranges.append(f"{idx_to_col(start)}:{idx_to_col(prev)}")
    return ranges


def _fingerprint_xlsx_for_ledger(raw_bytes: bytes, *, rel_path: str) -> dict[str, Any]:
    wb = parse_xlsx_bytes(raw_bytes, filename=rel_path, mask_personal_author=True)
    sheet_entries: list[dict[str, Any]] = []

    for s_idx, sh in enumerate(wb.get("sheets") or [], 1):
        cells = sh.get("cells") or {}
        max_r = int(sh.get("max_r") or 0)
        max_c = int(sh.get("max_c") or 0)
        col_entries: list[dict[str, Any]] = []

        for c in range(1, max_c + 1):
            col_l = idx_to_col(c)
            header_parts: list[str] = []
            vec_tokens: list[str] = []
            num_cnt = 0
            data_started = False

            for r in range(1, max_r + 1):
                cell = cells.get((r, c))
                if not cell:
                    continue
                if cell.get("is_num") and cell.get("raw_v") is not None:
                    data_started = True
                    num_cnt += 1
                    vec_tokens.append(f"{r}:n:{canonical_num_str(str(cell['raw_v']))}")
                elif cell.get("val") is not None:
                    txt = str(cell["val"]).strip()
                    if not txt:
                        continue
                    if not data_started and r <= 3:
                        header_parts.append(txt)
                    else:
                        data_started = True
                        cat_hash = sha256_bytes(txt.encode("utf-8"))[:24]
                        vec_tokens.append(f"{r}:s:{cat_hash}")

            if not vec_tokens and not header_parts:
                continue
            hdr_joined = " / ".join(header_parts[-2:])
            hdr_sha = sha256_bytes(hdr_joined.encode("utf-8")) if hdr_joined else ""
            vec_sha = sha256_bytes("\n".join(vec_tokens).encode("utf-8"))
            c_rec: dict[str, Any] = {
                "col_index": c,
                "col_letter": col_l,
                "header_sha256": hdr_sha,
                "cell_count": len(vec_tokens),
                "numeric_count": num_cnt,
                "vector_sha256": vec_sha,
            }
            c_rec["column_leaf_sha256"] = sha256_bytes(_column_leaf_token(c_rec).encode("utf-8"))
            col_entries.append(c_rec)

        sheet_root = merkle_root_sha256([c["column_leaf_sha256"] for c in col_entries])
        sname = str(sh.get("sheet") or f"Sheet{s_idx}")
        sheet_entries.append(
            {
                "sheet_index": s_idx,
                "sheet": sname,
                "sheet_name_sha256": sha256_bytes(sname.encode("utf-8")),
                "column_count": len(col_entries),
                "sheet_merkle_root": sheet_root,
                "columns": col_entries,
            }
        )

    file_root = merkle_root_sha256([f"{s['sheet']}:{s['sheet_merkle_root']}" for s in sheet_entries])
    return {
        "rel_path": rel_path,
        "file_type": "xlsx",
        "size_bytes": len(raw_bytes),
        "sha256": wb["sha256"],
        "sheet_count": len(sheet_entries),
        "file_merkle_root": file_root,
        "sheets": sheet_entries,
    }


def _try_parse_finite_float(token: str) -> float | None:
    try:
        v = float(token)
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _fingerprint_delimited_bytes(raw_bytes: bytes, *, rel_path: str, delimiter: str) -> dict[str, Any]:
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Delimited file {rel_path} exceeds 32 MiB single-file limit")
    if b"\x00" in raw_bytes:
        raise SourceSecurityError(f"Forbidden NUL byte in delimited file {rel_path}")
    file_sha = sha256_bytes(raw_bytes)
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise SourceSecurityError(f"Malformed delimited syntax in {rel_path}: {exc}") from exc
    if not rows:
        empty_root = merkle_root_sha256([])
        return {
            "rel_path": rel_path,
            "file_type": "tsv" if delimiter == "\t" else "csv",
            "size_bytes": len(raw_bytes),
            "sha256": file_sha,
            "sheet_count": 1,
            "file_merkle_root": empty_root,
            "sheets": [
                {
                    "sheet_index": 1,
                    "sheet": "table",
                    "sheet_name_sha256": sha256_bytes(b"table"),
                    "column_count": 0,
                    "sheet_merkle_root": empty_root,
                    "columns": [],
                }
            ],
        }

    max_c = max(len(r) for r in rows)
    first_row = rows[0]
    has_header = any(c.strip() and _try_parse_finite_float(c.strip()) is None for c in first_row)
    data_rows = rows[1:] if has_header else rows

    col_entries: list[dict[str, Any]] = []
    for c_idx in range(1, max_c + 1):
        col_l = idx_to_col(c_idx)
        hdr_txt = first_row[c_idx - 1].strip() if (has_header and c_idx - 1 < len(first_row)) else ""
        hdr_sha = sha256_bytes(hdr_txt.encode("utf-8")) if hdr_txt else ""
        vec_tokens: list[str] = []
        num_cnt = 0
        for r_idx, row in enumerate(data_rows, start=2 if has_header else 1):
            raw_cell = row[c_idx - 1].strip() if c_idx - 1 < len(row) else ""
            if not raw_cell:
                continue
            fv = _try_parse_finite_float(raw_cell)
            if fv is not None:
                num_cnt += 1
                vec_tokens.append(f"{r_idx}:n:{canonical_num_str(raw_cell)}")
            else:
                vec_tokens.append(f"{r_idx}:s:{sha256_bytes(raw_cell.encode('utf-8'))[:24]}")

        if not vec_tokens and not hdr_sha:
            continue
        vec_sha = sha256_bytes("\n".join(vec_tokens).encode("utf-8"))
        c_rec = {
            "col_index": c_idx,
            "col_letter": col_l,
            "header_sha256": hdr_sha,
            "cell_count": len(vec_tokens),
            "numeric_count": num_cnt,
            "vector_sha256": vec_sha,
        }
        c_rec["column_leaf_sha256"] = sha256_bytes(_column_leaf_token(c_rec).encode("utf-8"))
        col_entries.append(c_rec)

    sheet_root = merkle_root_sha256([c["column_leaf_sha256"] for c in col_entries])
    sheet_obj = {
        "sheet_index": 1,
        "sheet": "table",
        "sheet_name_sha256": sha256_bytes(b"table"),
        "column_count": len(col_entries),
        "sheet_merkle_root": sheet_root,
        "columns": col_entries,
    }
    file_root = merkle_root_sha256([f"table:{sheet_root}"])
    return {
        "rel_path": rel_path,
        "file_type": "tsv" if delimiter == "\t" else "csv",
        "size_bytes": len(raw_bytes),
        "sha256": file_sha,
        "sheet_count": 1,
        "file_merkle_root": file_root,
        "sheets": [sheet_obj],
    }


def fingerprint_artifact_for_ledger(raw_bytes: bytes, *, rel_path: str) -> dict[str, Any]:
    """Fingerprint one `.xlsx`, `.csv`, `.tsv`, or `.pdf` byte stream with zero raw cell/header retention."""
    suf = Path(rel_path).suffix.lower()
    if suf == ".xlsx":
        return _fingerprint_xlsx_for_ledger(raw_bytes, rel_path=rel_path)
    if suf == ".csv":
        return _fingerprint_delimited_bytes(raw_bytes, rel_path=rel_path, delimiter=",")
    if suf == ".tsv":
        return _fingerprint_delimited_bytes(raw_bytes, rel_path=rel_path, delimiter="\t")
    if suf == ".pdf":
        meta = inspect_pdf_bytes(raw_bytes, filename=rel_path)
        pdf_root = merkle_root_sha256([f"pdf:{meta['sha256']}:{meta['eof_count']}:{meta['image_object_count']}"])
        return {
            "rel_path": rel_path,
            "file_type": "pdf",
            "size_bytes": meta["size_bytes"],
            "sha256": meta["sha256"],
            "sheet_count": 0,
            "eof_count": meta["eof_count"],
            "image_object_count": meta["image_object_count"],
            "file_merkle_root": pdf_root,
            "sheets": [],
        }
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Artifact {rel_path} exceeds 32 MiB single-file limit")
    b_sha = sha256_bytes(raw_bytes)
    return {
        "rel_path": rel_path,
        "file_type": suf.lstrip(".") or "binary",
        "size_bytes": len(raw_bytes),
        "sha256": b_sha,
        "sheet_count": 0,
        "file_merkle_root": merkle_root_sha256([f"bin:{b_sha}"]),
        "sheets": [],
    }


def validate_zero_copyright_ledger(ledger: dict[str, Any]) -> None:
    """Enforce zero-copyright invariants (`contains_raw_cell_values=False`, `contains_raw_text_headers=False`)."""
    if ledger.get("contains_raw_cell_values") is not False or ledger.get("contains_raw_text_headers") is not False:
        raise ValueError(
            "Zero-copyright ledger invariant violated: contains_raw_cell_values and contains_raw_text_headers must both be False"
        )
    forbidden_col_keys = {"values", "raw_values", "cells", "header", "header_text", "raw_header"}
    for f_entry in ledger.get("files") or []:
        for sh in f_entry.get("sheets") or []:
            for col in sh.get("columns") or []:
                leaked = forbidden_col_keys & set(col.keys())
                if leaked:
                    raise ValueError(f"Zero-copyright ledger invariant violated: forbidden raw keys {sorted(leaked)}")


def build_ledger_rfc3161_tsq(ledger: dict[str, Any], *, nonce_bytes: bytes | None = None) -> bytes:
    """Build an offline RFC 3161 TimeStampReq (`.tsq`) binding `ledger_merkle_root`."""
    validate_zero_copyright_ledger(ledger)
    root_hex = str(ledger.get("ledger_merkle_root") or "")
    return build_rfc3161_tsq(bytes.fromhex(root_hex), nonce_bytes=nonce_bytes)


def init_watch_ledger_from_bytes(
    artifacts: Sequence[tuple[str, bytes]],
    *,
    source_doi: str = "",
    tsr_bytes: bytes | None = None,
    tsq_bytes: bytes | None = None,
    verify_signature_with_openssl: bool = False,
) -> dict[str, Any]:
    """Initialize a zero-copyright `T0` watch ledger from `(rel_path, bytes)` items."""
    if not artifacts:
        raise ValueError("At least one artifact is required to initialize a watch ledger")

    files_fp = [
        fingerprint_artifact_for_ledger(blob, rel_path=rel)
        for rel, blob in sorted(artifacts, key=lambda pair: pair[0])
    ]
    ledger_root = merkle_root_sha256(
        [f"{f['rel_path']}:{f['sha256']}:{f['file_merkle_root']}" for f in files_fp]
    )

    if tsr_bytes is not None:
        tsa_info = verify_rfc3161_response(
            tsr_bytes,
            ledger_root,
            tsq_bytes=tsq_bytes,
            verify_signature_with_openssl=verify_signature_with_openssl,
        )
        rfc3161_block: dict[str, Any] = {"present": True, **tsa_info}
    else:
        rfc3161_block = {
            "present": False,
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "status": "NO_OFFLINE_TSR_ATTACHED",
            "tsr_bytes_len": 0,
            "tsr_sha256": "",
        }

    now_utc = _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ledger: dict[str, Any] = {
        "schema_version": "openaudit.watch_ledger.v1",
        "zero_copyright_retention": True,
        "contains_raw_cell_values": False,
        "contains_raw_text_headers": False,
        "created_at_utc": now_utc,
        "source_doi": source_doi.strip(),
        "file_count": len(files_fp),
        "ledger_merkle_root": ledger_root,
        "rfc3161_tsr": rfc3161_block,
        "files": files_fp,
    }
    validate_zero_copyright_ledger(ledger)
    return ledger


def _collect_local_targets(targets: Sequence[str | Path]) -> list[tuple[str, Path]]:
    collected: list[tuple[str, Path]] = []
    for t in targets:
        p = Path(t).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"Watch ledger target does not exist: {p}")
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and not child.is_symlink() and child.suffix.lower() in SUPPORTED_LEDGER_SUFFIXES:
                    rel = child.relative_to(p).as_posix()
                    collected.append((rel, child))
        else:
            collected.append((p.name, p))
    if not collected:
        raise ValueError("No supported (.xlsx, .csv, .tsv, .pdf) files found in target paths")
    # Deduplicate by rel_path deterministically
    seen: dict[str, Path] = {}
    for rel, fp in sorted(collected, key=lambda x: x[0]):
        seen[rel] = fp
    return sorted(seen.items(), key=lambda x: x[0])


def init_watch_ledger(
    targets: Sequence[str | Path] | str | Path,
    *,
    source_doi: str = "",
    tsr_path: str | Path | None = None,
    tsq_path: str | Path | None = None,
) -> dict[str, Any]:
    """Initialize a zero-copyright `T0` watch ledger from local files, manifests, or directories."""
    t_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    file_items = _collect_local_targets(t_list)
    blobs: list[tuple[str, bytes]] = []
    for rel, fp in file_items:
        if fp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
            raise SourceSecurityError(f"File {fp.name} exceeds 32 MiB single-file safety limit")
        blobs.append((rel, fp.read_bytes()))

    tsr_b = Path(tsr_path).read_bytes() if tsr_path is not None else None
    tsq_b = Path(tsq_path).read_bytes() if tsq_path is not None else None
    return init_watch_ledger_from_bytes(
        blobs,
        source_doi=source_doi,
        tsr_bytes=tsr_b,
        tsq_bytes=tsq_b,
        verify_signature_with_openssl=(tsq_b is not None),
    )


def diff_watch_ledgers(baseline_ledger: dict[str, Any], current_ledger: dict[str, Any]) -> dict[str, Any]:
    """Sub-millisecond (`< 1 ms`) hierarchical Merkle comparison pinpointing modified sheets & column intervals."""
    t_start = time.perf_counter()
    validate_zero_copyright_ledger(baseline_ledger)
    validate_zero_copyright_ledger(current_ledger)

    b_map = {f["rel_path"]: f for f in (baseline_ledger.get("files") or [])}
    c_map = {f["rel_path"]: f for f in (current_ledger.get("files") or [])}

    pairs: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = []
    if len(b_map) == 1 and len(c_map) == 1 and set(b_map.keys()) != set(c_map.keys()):
        b_only = next(iter(b_map.values()))
        c_only = next(iter(c_map.values()))
        pairs.append((f"{b_only['rel_path']} -> {c_only['rel_path']}", b_only, c_only))
    else:
        for rel in sorted(set(b_map.keys()) | set(c_map.keys())):
            pairs.append((rel, b_map.get(rel), c_map.get(rel)))

    file_reports: list[dict[str, Any]] = []
    silent_replacement_ranges: list[str] = []
    any_data_change = False
    any_container_change = False

    for label, f0, f1 in pairs:
        if f0 is None and f1 is not None:
            any_data_change = True
            file_reports.append(
                {
                    "file": label,
                    "change_kind": "ADDED_FILE",
                    "current_sha256": f1["sha256"],
                    "modified_sheets": [],
                    "modified_column_intervals": {},
                }
            )
            silent_replacement_ranges.append(f"{label}::[ADDED_FILE]")
            continue
        if f1 is None and f0 is not None:
            any_data_change = True
            file_reports.append(
                {
                    "file": label,
                    "change_kind": "REMOVED_FILE",
                    "t0_sha256": f0["sha256"],
                    "modified_sheets": [],
                    "modified_column_intervals": {},
                }
            )
            silent_replacement_ranges.append(f"{label}::[REMOVED_FILE]")
            continue

        if f0 is None or f1 is None:
            continue
        # Fast O(1) SHA-256 short-circuit
        if f0["sha256"] == f1["sha256"] and f0["file_merkle_root"] == f1["file_merkle_root"]:
            file_reports.append(
                {
                    "file": label,
                    "change_kind": "IDENTICAL",
                    "t0_sha256": f0["sha256"],
                    "current_sha256": f1["sha256"],
                    "modified_sheets": [],
                    "modified_column_intervals": {},
                }
            )
            continue

        any_container_change = True
        if f0["file_merkle_root"] == f1["file_merkle_root"]:
            file_reports.append(
                {
                    "file": label,
                    "change_kind": "CONTAINER_REPACKED_DATA_IDENTICAL",
                    "t0_sha256": f0["sha256"],
                    "current_sha256": f1["sha256"],
                    "modified_sheets": [],
                    "modified_column_intervals": {},
                }
            )
            continue

        any_data_change = True
        s0_map = {s["sheet"]: s for s in (f0.get("sheets") or [])}
        s1_map = {s["sheet"]: s for s in (f1.get("sheets") or [])}
        added_sheets = sorted(set(s1_map.keys()) - set(s0_map.keys()))
        removed_sheets = sorted(set(s0_map.keys()) - set(s1_map.keys()))
        mod_sheets: list[str] = []
        sheet_intervals: dict[str, list[str]] = {}
        column_diffs: list[dict[str, Any]] = []

        for s_add in added_sheets:
            silent_replacement_ranges.append(f"{label}::{s_add}![ADDED_SHEET]")
        for s_rem in removed_sheets:
            silent_replacement_ranges.append(f"{label}::{s_rem}![REMOVED_SHEET]")

        for sname in sorted(set(s0_map.keys()) & set(s1_map.keys())):
            sh0, sh1 = s0_map[sname], s1_map[sname]
            if sh0["sheet_merkle_root"] == sh1["sheet_merkle_root"]:
                continue
            mod_sheets.append(sname)
            c0_map = {c["col_letter"]: c for c in (sh0.get("columns") or [])}
            c1_map = {c["col_letter"]: c for c in (sh1.get("columns") or [])}
            touched_cols: list[str] = []

            for col_l in sorted(set(c0_map.keys()) | set(c1_map.keys()), key=col_to_idx):
                cc0, cc1 = c0_map.get(col_l), c1_map.get(col_l)
                if cc0 is None and cc1 is not None:
                    touched_cols.append(col_l)
                    column_diffs.append({"sheet": sname, "col_letter": col_l, "change_kind": "ADDED_COLUMN"})
                elif cc1 is None and cc0 is not None:
                    touched_cols.append(col_l)
                    column_diffs.append({"sheet": sname, "col_letter": col_l, "change_kind": "REMOVED_COLUMN"})
                elif cc0 is not None and cc1 is not None and cc0["column_leaf_sha256"] != cc1["column_leaf_sha256"]:
                    touched_cols.append(col_l)
                    kind = (
                        "VALUES_MODIFIED"
                        if cc0["vector_sha256"] != cc1["vector_sha256"]
                        else "HEADER_MODIFIED_VALUES_IDENTICAL"
                    )
                    column_diffs.append(
                        {
                            "sheet": sname,
                            "col_letter": col_l,
                            "change_kind": kind,
                            "t0_vector_sha256": cc0["vector_sha256"],
                            "current_vector_sha256": cc1["vector_sha256"],
                        }
                    )

            intervals = _format_contiguous_col_intervals(touched_cols)
            sheet_intervals[sname] = intervals
            for iv in intervals:
                silent_replacement_ranges.append(f"{label}::{sname}!{iv}")

        if not f0.get("sheets") and not f1.get("sheets"):
            silent_replacement_ranges.append(f"{label}::[BINARY_CONTENT_MODIFIED]")

        file_reports.append(
            {
                "file": label,
                "change_kind": "SILENT_IN_PLACE_REPLACEMENT",
                "t0_sha256": f0["sha256"],
                "current_sha256": f1["sha256"],
                "added_sheets": added_sheets,
                "removed_sheets": removed_sheets,
                "modified_sheets": mod_sheets,
                "modified_column_intervals": sheet_intervals,
                "column_diffs": column_diffs,
            }
        )

    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 4)
    if any_data_change:
        status = WATCH_STATUS_REPLACED
    elif any_container_change:
        status = WATCH_STATUS_METADATA_ONLY
    else:
        status = WATCH_STATUS_IDENTICAL

    return {
        "schema_version": "openaudit.watch_verify.v1",
        "contains_raw_cell_values": False,
        "contains_raw_text_headers": False,
        "status": status,
        "t0_ledger_merkle_root": baseline_ledger["ledger_merkle_root"],
        "current_ledger_merkle_root": current_ledger["ledger_merkle_root"],
        "diff_elapsed_ms": elapsed_ms,
        "silent_replacement_count": len(silent_replacement_ranges),
        "silent_replacement_ranges": silent_replacement_ranges,
        "files": file_reports,
        "observed_facts": (
            f"Verified {len(pairs)} tracked artifact(s) against T0 Merkle ledger in {elapsed_ms:.3f} ms: "
            f"status={status}, {len(silent_replacement_ranges)} modified sheet/column interval(s) pinpointed."
        ),
        "mathematical_baseline_tests": (
            "Domain-separated RFC-6962 binary SHA-256 Merkle tree diff across file -> worksheet -> canonical column "
            "digests with zero raw cell value or text header retention."
        ),
        "benign_explanations": list(WATCH_LEDGER_BENIGN_EXPLANATIONS),
    }


def verify_watch_ledger(
    ledger_or_path: dict[str, Any] | str | Path,
    targets: Sequence[str | Path] | str | Path,
    *,
    tsr_path: str | Path | None = None,
) -> dict[str, Any]:
    """Verify local artifacts against a `T0` watch ledger JSON/dict using fast SHA-256 pre-screening."""
    if isinstance(ledger_or_path, dict):
        baseline = ledger_or_path
    else:
        baseline = json.loads(Path(ledger_or_path).read_text(encoding="utf-8"))
    validate_zero_copyright_ledger(baseline)

    t_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    file_items = _collect_local_targets(t_list)
    b_by_rel = {f["rel_path"]: f for f in (baseline.get("files") or [])}

    cur_files: list[dict[str, Any]] = []
    for rel, fp in file_items:
        if fp.stat().st_size > MAX_UPLOAD_FILE_BYTES:
            raise SourceSecurityError(f"File {fp.name} exceeds 32 MiB single-file safety limit")
        raw = fp.read_bytes()
        fast_sha = sha256_bytes(raw)
        b_hit = b_by_rel.get(rel)
        if b_hit is not None and b_hit.get("sha256") == fast_sha:
            # Byte-identical fast path (< 0.1 ms): skip XML/CSV parsing completely
            cur_files.append(b_hit)
        else:
            cur_files.append(fingerprint_artifact_for_ledger(raw, rel_path=rel))

    cur_root = merkle_root_sha256(
        [f"{f['rel_path']}:{f['sha256']}:{f['file_merkle_root']}" for f in cur_files]
    )
    current_ledger = {
        "schema_version": "openaudit.watch_ledger.v1",
        "zero_copyright_retention": True,
        "contains_raw_cell_values": False,
        "contains_raw_text_headers": False,
        "ledger_merkle_root": cur_root,
        "files": cur_files,
    }
    res = diff_watch_ledgers(baseline, current_ledger)
    if tsr_path is not None:
        tsr_b = Path(tsr_path).read_bytes()
        res["rfc3161_tsr_verification"] = verify_rfc3161_response(
            tsr_b,
            str(baseline["ledger_merkle_root"]),
            verify_signature_with_openssl=False,
        )
    return res
