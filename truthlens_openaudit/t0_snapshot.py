# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""T0 Read-Only Zero-Copyright Fingerprint Snapshotter & In-Place Replacement Differ.

Captures cryptographic structural fingerprints (file size, SHA-256, worksheet dimensions,
and per-column SHA-256 digests of canonical numeric vectors) WITHOUT retaining any raw
copyrighted table values. Supports optional RFC 3161 TSA timestamping strictly over HTTPS
(TLS >= 1.2) with full ASN.1 DER PKIStatus + MessageImprint verification and honest separation
between imprint-matched responses (`RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED`) and cryptographically
chain-verified responses (`VERIFIED_RFC3161` via `openssl ts -verify`).
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import shutil
import ssl
import subprocess  # nosec B404 - fixed argv invocation for optional local openssl ts -verify only
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    canonical_num_str,
    idx_to_col,
    inspect_pdf_bytes,
    parse_xlsx_bytes,
    sha256_bytes,
)

DEFAULT_TSA_URL = "https://timestamp.digicert.com"
_OID_SHA256_BYTES = bytes([0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x02, 0x01])
_SYSTEM_CA_CANDIDATES: tuple[str, ...] = (
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
)


def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    chunks: list[int] = []
    val = n
    while val:
        chunks.append(val & 0xFF)
        val >>= 8
    chunks.reverse()
    return bytes([0x80 | len(chunks)]) + bytes(chunks)


def _der_tlv(tag: int, value: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(value)) + value


def _parse_der_tlv(data: bytes, offset: int = 0) -> tuple[int, bytes, int]:
    """Parse one strict ASN.1 DER TLV starting at `offset`. Returns (tag, value_bytes, next_offset)."""
    if offset >= len(data):
        raise ValueError("Truncated DER element")
    tag = data[offset]
    idx = offset + 1
    if idx >= len(data):
        raise ValueError("Truncated DER length")
    first_len = data[idx]
    idx += 1
    if first_len < 0x80:
        length = first_len
    elif first_len == 0x80:
        raise ValueError("Indefinite length forbidden in DER")
    else:
        num_bytes = first_len & 0x7F
        if num_bytes > 4 or idx + num_bytes > len(data):
            raise ValueError("Invalid DER length octets")
        length = int.from_bytes(data[idx : idx + num_bytes], "big")
        idx += num_bytes
    end = idx + length
    if end > len(data):
        raise ValueError("DER element length exceeds buffer")
    return tag, data[idx:end], end


def _parse_der_children(content: bytes) -> list[tuple[int, bytes]]:
    out: list[tuple[int, bytes]] = []
    pos = 0
    while pos < len(content):
        tag, val, pos = _parse_der_tlv(content, pos)
        out.append((tag, val))
    return out


def _contains_matching_message_imprint(node_tag: int, node_val: bytes, expected_digest: bytes, depth: int = 0) -> bool:
    """Recursively walk ASN.1 DER nodes (including OCTET STRING TSTInfo containers) for exact SHA-256 MessageImprint."""
    if depth > 24:
        return False

    if node_tag == 0x30:  # SEQUENCE
        try:
            children = _parse_der_children(node_val)
        except ValueError:
            return False
        # Check if this SEQUENCE is MessageImprint ::= SEQUENCE { hashAlgorithm AlgorithmIdentifier, hashedMessage OCTET STRING }
        if len(children) == 2 and children[0][0] == 0x30 and children[1][0] == 0x04 and len(children[1][1]) == 32:
            try:
                alg_children = _parse_der_children(children[0][1])
            except ValueError:
                alg_children = []
            if (
                alg_children
                and len(alg_children) <= 2
                and alg_children[0][0] == 0x06
                and alg_children[0][1] == _OID_SHA256_BYTES
                and (len(alg_children) == 1 or alg_children[1] == (0x05, b""))
            ):
                if children[1][1] == expected_digest:
                    return True
        for c_tag, c_val in children:
            if _contains_matching_message_imprint(c_tag, c_val, expected_digest, depth + 1):
                return True
        return False

    # Constructed tags (SET 0x31, context-specific [0] 0xA0..0xBF)
    if node_tag & 0x20:
        try:
            children = _parse_der_children(node_val)
        except ValueError:
            return False
        return any(_contains_matching_message_imprint(ct, cv, expected_digest, depth + 1) for ct, cv in children)

    # Encapsulated DER inside OCTET STRING (e.g., CMS SignedData eContent holding TSTInfo SEQUENCE)
    if node_tag == 0x04 and len(node_val) >= 4 and node_val[0] == 0x30:
        try:
            inner_tag, inner_val, inner_end = _parse_der_tlv(node_val, 0)
        except ValueError:
            return False
        if inner_end == len(node_val):
            return _contains_matching_message_imprint(inner_tag, inner_val, expected_digest, depth + 1)

    return False


def build_rfc3161_tsq(digest_sha256: bytes, *, nonce_bytes: bytes | None = None) -> bytes:
    """Build a minimal valid RFC 3161 TimeStampReq (ASN.1 DER) for SHA-256 using stdlib only."""
    if len(digest_sha256) != 32:
        raise ValueError("SHA-256 digest must be exactly 32 bytes")
    oid_sha256 = _der_tlv(0x06, _OID_SHA256_BYTES)
    alg_id = _der_tlv(0x30, oid_sha256 + _der_tlv(0x05, b""))
    msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_sha256))
    version = _der_tlv(0x02, b"\x01")
    nb = nonce_bytes if nonce_bytes is not None else os.urandom(8)
    if nb[0] & 0x80:
        nb = b"\x00" + nb
    nonce = _der_tlv(0x02, nb)
    cert_req = _der_tlv(0x01, b"\xff")
    return _der_tlv(0x30, version + msg_imprint + nonce + cert_req)


def _verify_rfc3161_openssl(
    tsq_bytes: bytes,
    tsr_bytes: bytes,
    *,
    ca_file: str | None = None,
) -> bool:
    """Attempt full cryptographic X.509 certificate-chain verification via local `openssl ts -verify`."""
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        return False
    ca_path = ca_file or next((c for c in _SYSTEM_CA_CANDIDATES if Path(c).is_file()), None)
    if not ca_path or not Path(ca_path).is_file():
        return False

    with tempfile.TemporaryDirectory(prefix="openaudit_tsa_") as td:
        td_p = Path(td)
        tsq_p = td_p / "req.tsq"
        tsr_p = td_p / "resp.tsr"
        tsq_p.write_bytes(tsq_bytes)
        tsr_p.write_bytes(tsr_bytes)
        try:
            proc = subprocess.run(  # nosec B603
                [openssl_bin, "ts", "-verify", "-in", str(tsr_p), "-queryfile", str(tsq_p), "-CAfile", str(ca_path)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return proc.returncode == 0 and "Verification: OK" in combined


def verify_rfc3161_response(
    tsr_bytes: bytes,
    expected_sha256_hex: str,
    *,
    tsq_bytes: bytes | None = None,
    verify_signature_with_openssl: bool = True,
    ca_file: str | None = None,
) -> dict[str, Any]:
    """Strictly parse RFC 3161 TimeStampResp ASN.1 DER (PKIStatus + SHA-256 MessageImprint) & optional OpenSSL chain verify.

    Never claims `VERIFIED_RFC3161` without full cryptographic certificate-chain verification (`openssl ts -verify` == OK).
    """
    expected_digest = bytes.fromhex(expected_sha256_hex)
    if len(expected_digest) != 32:
        raise ValueError("Expected SHA-256 hex digest must decode to 32 bytes")

    if len(tsr_bytes) < 16 or tsr_bytes[0] != 0x30:
        return {
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "pki_status": None,
            "status": "TSA_INVALID_RESPONSE",
            "tsr_bytes_len": len(tsr_bytes),
            "tsr_sha256": sha256_bytes(tsr_bytes) if tsr_bytes else "",
        }

    try:
        top_tag, top_val, top_end = _parse_der_tlv(tsr_bytes, 0)
        if top_tag != 0x30 or top_end != len(tsr_bytes):
            raise ValueError("Outer TimeStampResp SEQUENCE framing invalid")
        top_children = _parse_der_children(top_val)
        if len(top_children) < 2 or top_children[0][0] != 0x30 or top_children[1][0] != 0x30:
            raise ValueError("Missing PKIStatusInfo or timeStampToken SEQUENCE")
        status_children = _parse_der_children(top_children[0][1])
        if not status_children or status_children[0][0] != 0x02 or not status_children[0][1]:
            raise ValueError("Missing PKIStatus INTEGER")
        pki_status = int.from_bytes(status_children[0][1], "big", signed=True)
    except ValueError:
        return {
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "pki_status": None,
            "status": "TSA_INVALID_RESPONSE",
            "tsr_bytes_len": len(tsr_bytes),
            "tsr_sha256": sha256_bytes(tsr_bytes),
        }

    if pki_status not in (0, 1):
        return {
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "pki_status": pki_status,
            "status": "TSA_INVALID_RESPONSE",
            "tsr_bytes_len": len(tsr_bytes),
            "tsr_sha256": sha256_bytes(tsr_bytes),
        }

    token_tag, token_val = top_children[1]
    imprint_ok = _contains_matching_message_imprint(token_tag, token_val, expected_digest)
    if not imprint_ok:
        return {
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "pki_status": pki_status,
            "status": "TSA_INVALID_RESPONSE",
            "tsr_bytes_len": len(tsr_bytes),
            "tsr_sha256": sha256_bytes(tsr_bytes),
        }

    sig_verified = False
    if verify_signature_with_openssl and tsq_bytes is not None:
        sig_verified = _verify_rfc3161_openssl(tsq_bytes, tsr_bytes, ca_file=ca_file)

    return {
        "verified": sig_verified,
        "imprint_matched": True,
        "cryptographic_signature_verified": sig_verified,
        "pki_status": pki_status,
        "status": "VERIFIED_RFC3161" if sig_verified else "RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED",
        "tsr_bytes_len": len(tsr_bytes),
        "tsr_sha256": sha256_bytes(tsr_bytes),
    }


def _build_tls_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def request_rfc3161_timestamp(
    manifest_sha256_hex: str,
    *,
    tsa_url: str = DEFAULT_TSA_URL,
    timeout: float = 10.0,
    ca_file: str | None = None,
) -> dict[str, Any]:
    """Submit RFC 3161 TimeStampReq strictly over HTTPS (TLS >= 1.2) with graceful offline degradation."""
    if not tsa_url.startswith("https://"):
        raise ValueError("TSA URL must use https:// (plaintext http:// is rejected)")
    digest_bytes = bytes.fromhex(manifest_sha256_hex)
    tsq = build_rfc3161_tsq(digest_bytes)
    req = urllib.request.Request(
        tsa_url,
        data=tsq,
        headers={
            "Content-Type": "application/timestamp-query",
            "User-Agent": "truthlens-openaudit/0.4.1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_build_tls_context()) as resp:  # nosec B310
            tsr = resp.read(256 * 1024)
        ver = verify_rfc3161_response(
            tsr,
            manifest_sha256_hex,
            tsq_bytes=tsq,
            verify_signature_with_openssl=True,
            ca_file=ca_file,
        )
        return {"requested": True, "tsa_url": tsa_url, **ver}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "requested": True,
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "status": "LOCAL_CLOCK_FALLBACK",
            "tsa_url": tsa_url,
            "error": str(exc)[:200],
        }


def _fingerprint_xlsx_bytes(raw_bytes: bytes, *, filename: str) -> dict[str, Any]:
    wb = parse_xlsx_bytes(raw_bytes, filename=filename, mask_personal_author=True)
    sheet_fps: list[dict[str, Any]] = []

    for sh in wb.get("sheets") or []:
        cells = sh.get("cells") or {}
        max_r = int(sh.get("max_r") or 0)
        max_c = int(sh.get("max_c") or 0)

        col_fps: list[dict[str, Any]] = []
        sheet_hasher = hashlib.sha256()

        for c in range(1, max_c + 1):
            col_letter = idx_to_col(c)
            header_parts: list[str] = []
            vec_tokens: list[str] = []
            first_num = False
            for r in range(1, max_r + 1):
                cell = cells.get((r, c))
                if not cell:
                    continue
                if cell.get("is_num") and cell.get("raw_v") is not None:
                    first_num = True
                    tok = f"{r}:{canonical_num_str(str(cell['raw_v']))}"
                    vec_tokens.append(tok)
                    sheet_hasher.update((f"{col_letter}{tok}\n").encode("utf-8"))
                elif not first_num and cell.get("val") is not None:
                    txt = str(cell["val"]).strip()
                    if txt:
                        header_parts.append(txt)

            if not vec_tokens:
                continue
            hdr_joined = " / ".join(header_parts[-2:])
            col_digest = hashlib.sha256("\n".join(vec_tokens).encode("utf-8")).hexdigest()
            col_fps.append(
                {
                    "col_letter": col_letter,
                    "header_sha256": sha256_bytes(hdr_joined.encode("utf-8")) if hdr_joined else "",
                    "numeric_count": len(vec_tokens),
                    "vector_sha256": col_digest,
                }
            )

        sheet_fps.append(
            {
                "sheet": sh["sheet"],
                "sheet_id": sh["sheet_id"],
                "state": sh["state"],
                "max_r": max_r,
                "max_c": max_c,
                "numeric_cells": sh["numeric_cells"],
                "formula_cells": sh["formula_cells"],
                "sheet_vector_sha256": sheet_hasher.hexdigest(),
                "columns": col_fps,
            }
        )

    return {
        "filename": filename,
        "file_type": "xlsx",
        "size_bytes": wb["size_bytes"],
        "sha256": wb["sha256"],
        "sheet_count": wb["sheet_count"],
        "sheet_ids": wb["sheet_ids"],
        "has_calc_chain": wb["has_calc_chain"],
        "numeric_cells": wb["numeric_cells"],
        "formula_cells": wb["formula_cells"],
        "sheets": sheet_fps,
    }


def _fingerprint_single_bytes(raw_bytes: bytes, *, filename: str) -> dict[str, Any]:
    suf = Path(filename).suffix.lower()
    if suf == ".xlsx":
        return _fingerprint_xlsx_bytes(raw_bytes, filename=filename)
    if suf == ".pdf":
        pdf_meta = inspect_pdf_bytes(raw_bytes, filename=filename)
        return {
            "filename": filename,
            "file_type": "pdf",
            "size_bytes": pdf_meta["size_bytes"],
            "sha256": pdf_meta["sha256"],
            "eof_count": pdf_meta["eof_count"],
            "image_object_count": pdf_meta["image_object_count"],
        }
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(
            f"File {filename} exceeds single-file limit ({MAX_UPLOAD_FILE_BYTES // (1024 * 1024)} MiB)"
        )
    return {
        "filename": filename,
        "file_type": suf.lstrip(".") or "binary",
        "size_bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
    }


def create_t0_snapshot_from_bytes(
    artifacts: list[tuple[str, bytes]],
    *,
    source_doi: str = "",
    source_url: str = "",
    enable_tsa: bool = False,
    tsa_url: str = DEFAULT_TSA_URL,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Build a zero-copyright T0 structural fingerprint snapshot from in-memory (filename, bytes) pairs."""
    if not artifacts:
        raise ValueError("At least one artifact is required to build a T0 snapshot")
    file_fps = [_fingerprint_single_bytes(blob, filename=fname) for fname, blob in sorted(artifacts, key=lambda x: x[0])]

    manifest_core = {
        "source_doi": source_doi.strip(),
        "source_url": source_url.strip(),
        "files": file_fps,
    }
    manifest_canon = json.dumps(manifest_core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    manifest_sha256 = sha256_bytes(manifest_canon)

    if enable_tsa:
        tsa_receipt = request_rfc3161_timestamp(manifest_sha256, tsa_url=tsa_url, timeout=timeout)
    else:
        tsa_receipt = {
            "requested": False,
            "verified": False,
            "imprint_matched": False,
            "cryptographic_signature_verified": False,
            "status": "LOCAL_CLOCK_ONLY",
            "tsa_url": "",
        }

    now_utc = _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema_version": "openaudit.t0_snapshot.v1",
        "zero_copyright_retention": True,
        "created_at_utc": now_utc,
        "source_doi": source_doi.strip(),
        "source_url": source_url.strip(),
        "manifest_sha256": manifest_sha256,
        "rfc3161": tsa_receipt,
        "files": file_fps,
    }


def create_t0_snapshot(
    target: str | Path,
    *,
    source_doi: str = "",
    source_url: str = "",
    enable_tsa: bool = False,
    tsa_url: str = DEFAULT_TSA_URL,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Create a zero-copyright T0 structural snapshot for a local .xlsx/.pdf/dir or public https:// URL."""
    target_str = str(target).strip()
    if target_str.startswith("https://"):
        req = urllib.request.Request(target_str, headers={"User-Agent": "truthlens-openaudit/0.4.1"})
        with urllib.request.urlopen(req, timeout=timeout, context=_build_tls_context()) as resp:  # nosec B310
            blob = resp.read(MAX_UPLOAD_FILE_BYTES + 1)
            if len(blob) > MAX_UPLOAD_FILE_BYTES:
                raise SourceSecurityError("Remote download exceeds 32 MiB safety limit")
        fname = Path(target_str.split("?", 1)[0]).name or "remote_artifact.bin"
        return create_t0_snapshot_from_bytes(
            [(fname, blob)],
            source_doi=source_doi,
            source_url=source_url or target_str,
            enable_tsa=enable_tsa,
            tsa_url=tsa_url,
            timeout=timeout,
        )

    p = Path(target_str).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"Snapshot target does not exist: {p}")

    artifacts: list[tuple[str, bytes]] = []
    if p.is_dir():
        for child in sorted(p.iterdir()):
            if not child.is_symlink() and child.is_file() and child.suffix.lower() in {".xlsx", ".pdf"}:
                if child.stat().st_size > MAX_UPLOAD_FILE_BYTES:
                    raise SourceSecurityError(f"File {child.name} exceeds 32 MiB safety limit")
                artifacts.append((child.name, child.read_bytes()))
    else:
        if p.stat().st_size > MAX_UPLOAD_FILE_BYTES:
            raise SourceSecurityError(f"File {p.name} exceeds 32 MiB safety limit")
        artifacts.append((p.name, p.read_bytes()))

    if not artifacts:
        raise ValueError(f"No supported .xlsx or .pdf files found in {p}")

    return create_t0_snapshot_from_bytes(
        artifacts,
        source_doi=source_doi,
        source_url=source_url,
        enable_tsa=enable_tsa,
        tsa_url=tsa_url,
        timeout=timeout,
    )


def diff_t0_snapshots(t0_snapshot: dict[str, Any], current_snapshot: dict[str, Any]) -> dict[str, Any]:
    """Compare a baseline T0 snapshot against a current snapshot to pinpoint in-place replacements."""
    t0_files = {f["filename"]: f for f in (t0_snapshot.get("files") or [])}
    cur_files = {f["filename"]: f for f in (current_snapshot.get("files") or [])}

    pairs: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = []
    if len(t0_files) == 1 and len(cur_files) == 1 and set(t0_files.keys()) != set(cur_files.keys()):
        t0_only = next(iter(t0_files.values()))
        cur_only = next(iter(cur_files.values()))
        pairs.append((f"{t0_only['filename']} -> {cur_only['filename']}", t0_only, cur_only))
    else:
        for fname in sorted(set(t0_files.keys()) | set(cur_files.keys())):
            pairs.append((fname, t0_files.get(fname), cur_files.get(fname)))

    file_diffs: list[dict[str, Any]] = []
    modified_columns_flat: list[dict[str, Any]] = []
    any_change = False

    for label, f0, f1 in pairs:
        if f0 is None and f1 is not None:
            any_change = True
            file_diffs.append({"file": label, "change_kind": "ADDED_FILE", "current_sha256": f1["sha256"]})
            continue
        if f1 is None and f0 is not None:
            any_change = True
            file_diffs.append({"file": label, "change_kind": "REMOVED_FILE", "t0_sha256": f0["sha256"]})
            continue
        if f0 is None or f1 is None:
            continue
        sha_changed = f0["sha256"] != f1["sha256"]
        if sha_changed:
            any_change = True

        entry: dict[str, Any] = {
            "file": label,
            "file_type": f1.get("file_type", f0.get("file_type")),
            "file_sha256_changed": sha_changed,
            "t0_sha256": f0["sha256"],
            "current_sha256": f1["sha256"],
            "size_delta_bytes": int(f1.get("size_bytes", 0)) - int(f0.get("size_bytes", 0)),
            "added_sheets": [],
            "removed_sheets": [],
            "modified_sheets": [],
            "modified_columns": [],
        }

        if f0.get("file_type") == "xlsx" and f1.get("file_type") == "xlsx":
            s0_map = {s["sheet"]: s for s in (f0.get("sheets") or [])}
            s1_map = {s["sheet"]: s for s in (f1.get("sheets") or [])}
            entry["added_sheets"] = sorted(set(s1_map.keys()) - set(s0_map.keys()))
            entry["removed_sheets"] = sorted(set(s0_map.keys()) - set(s1_map.keys()))

            for sname in sorted(set(s0_map.keys()) & set(s1_map.keys())):
                sh0, sh1 = s0_map[sname], s1_map[sname]
                c0_map = {c["col_letter"]: c for c in (sh0.get("columns") or [])}
                c1_map = {c["col_letter"]: c for c in (sh1.get("columns") or [])}
                sheet_col_changes: list[dict[str, Any]] = []
                for col_l in sorted(set(c0_map.keys()) | set(c1_map.keys())):
                    cc0, cc1 = c0_map.get(col_l), c1_map.get(col_l)
                    if cc0 is None and cc1 is not None:
                        sheet_col_changes.append(
                            {
                                "file": label,
                                "sheet": sname,
                                "col_letter": col_l,
                                "change_kind": "ADDED_COLUMN",
                                "t0_count": 0,
                                "current_count": cc1["numeric_count"],
                                "t0_vector_sha256": "",
                                "current_vector_sha256": cc1["vector_sha256"],
                            }
                        )
                    elif cc1 is None and cc0 is not None:
                        sheet_col_changes.append(
                            {
                                "file": label,
                                "sheet": sname,
                                "col_letter": col_l,
                                "change_kind": "REMOVED_COLUMN",
                                "t0_count": cc0["numeric_count"],
                                "current_count": 0,
                                "t0_vector_sha256": cc0["vector_sha256"],
                                "current_vector_sha256": "",
                            }
                        )
                    elif cc0 is not None and cc1 is not None and cc0["vector_sha256"] != cc1["vector_sha256"]:
                        sheet_col_changes.append(
                            {
                                "file": label,
                                "sheet": sname,
                                "col_letter": col_l,
                                "change_kind": "VALUES_MODIFIED",
                                "t0_count": cc0["numeric_count"],
                                "current_count": cc1["numeric_count"],
                                "t0_vector_sha256": cc0["vector_sha256"],
                                "current_vector_sha256": cc1["vector_sha256"],
                            }
                        )

                if sheet_col_changes or sh0.get("sheet_vector_sha256") != sh1.get("sheet_vector_sha256"):
                    any_change = True
                    entry["modified_sheets"].append(sname)
                    entry["modified_columns"].extend(sheet_col_changes)
                    modified_columns_flat.extend(sheet_col_changes)

            if entry["added_sheets"] or entry["removed_sheets"]:
                any_change = True

        file_diffs.append(entry)

    return {
        "schema_version": "openaudit.t0_diff.v1",
        "status": "IN_PLACE_MODIFICATION_DETECTED" if any_change else "IDENTICAL",
        "t0_manifest_sha256": str(t0_snapshot.get("manifest_sha256") or ""),
        "current_manifest_sha256": str(current_snapshot.get("manifest_sha256") or ""),
        "modified_columns_count": len(modified_columns_flat),
        "modified_columns": modified_columns_flat,
        "file_diffs": file_diffs,
    }


def diff_t0_snapshot(t0_json_or_dict: Path | str | dict[str, Any], current_target: Path | str) -> dict[str, Any]:
    """Load a T0 snapshot JSON (or dict), fingerprint current_target, and report exact sheet/column changes."""
    if isinstance(t0_json_or_dict, dict):
        t0 = t0_json_or_dict
    else:
        t0 = json.loads(Path(t0_json_or_dict).read_text(encoding="utf-8"))
    current_snap = create_t0_snapshot(current_target)
    return diff_t0_snapshots(t0, current_snap)
