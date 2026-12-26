#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Dual-Mode Continuous Fuzzing Harness (`tests/fuzz_parsers.py`).

Supports:
  1. Native Google Atheris / ClusterFuzzLite coverage-guided libFuzzer execution.
  2. Zero-dependency deterministic & structure-aware mutation fuzzing (`--stdlib`).
"""

from __future__ import annotations

import argparse
import io
import json
import pathlib
import random
import sys
import zipfile
import zlib
import xml.etree.ElementTree as ET

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from truthlens_openaudit.clinical_verify import verify_clinical_trial_summary  # noqa: E402
from truthlens_openaudit.curve_reuse import _extract_pdf_curves  # noqa: E402
from truthlens_openaudit.duplicate_blocks import scan_duplicate_blocks  # noqa: E402
from truthlens_openaudit.grim import (  # noqa: E402
    check_grim_grimmer_sprite,
    parse_strict_int,
    parse_summary_table_text,
)
from truthlens_openaudit.mcp_server import handle_jsonrpc_request  # noqa: E402
from truthlens_openaudit.ooxml import (  # noqa: E402
    SourceSecurityError,
    infer_decimals_from_numfmt_code,
    inspect_pdf_bytes,
    parse_xlsx_bytes,
    safe_parse_xml_bytes,
)
from truthlens_openaudit.post_correction import run_post_correction_check  # noqa: E402
from truthlens_openaudit.plot_reconcile import extract_pdf_plot_primitives  # noqa: E402
from truthlens_openaudit.plot_selfcheck import check_pdf_bar_dot_self_consistency  # noqa: E402
from truthlens_openaudit.prism_lint import audit_prism_bytes  # noqa: E402
from truthlens_openaudit.sem_verify import verify_sem_text  # noqa: E402
from truthlens_openaudit.stat_verify import scan_text_stat_triplets, verify_stat_triplet  # noqa: E402
from truthlens_openaudit.t0_snapshot import (  # noqa: E402
    create_t0_snapshot_from_bytes,
    verify_rfc3161_response,
)
from truthlens_openaudit.table_reconcile import reconcile_table_texts  # noqa: E402
from truthlens_openaudit.trace_header import inspect_trace_header_bytes  # noqa: E402
from truthlens_openaudit.watch_ledger import (  # noqa: E402
    diff_watch_ledgers,
    init_watch_ledger_from_bytes,
)


def _seed_corpus() -> list[bytes]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>3.14</v></c></row></sheetData></worksheet>',
        )
    return [
        buf.getvalue(),
        b"%PDF-1.7\n1 0 obj << /Subtype /Image >> endobj\n%%EOF\n",
        b"Group,Mean,SD,N\nA,3.00,1.58,5\nB,2.50,0.50,10.9\n",
        b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><workbook/>',
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo><r/>'.encode("utf-16"),
        b"\x30\x0e\x30\x03\x02\x01\x00\x30\x07\x04\x05\x30\x03\x02\x01\x01",
        b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}',
        b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00"><Table><YColumn><Subcolumn><d Excluded="1">1.2</d></Subcolumn></YColumn></Table></GraphPadPrismFile>',
        b"ABF2\x00\x09\x00\x02" + b"\x00" * 512,
        b"FCS3.1         58       110       111       126         0         0/$TOT/2/$PAR/1/$MODE/L/$DATATYPE/F/$P1B/32/12345678",
        b"t(24) = 2.20, p = 0.038; F(2, 45) = 4.12, p = .023",
        b"%PDF-1.7\n1 0 obj << >>\nstream\nq 50 50 m 50 150 l S 50 50 m 180 50 l S 46 50 m 50 50 l S 46 150 m 50 150 l S BT 1 0 0 1 25 50 Tm (0) Tj 1 0 0 1 25 150 Tm (100) Tj ET Q\nendstream\nendobj\n%%EOF\n",
        b"| Model | MMLU | GSM8K |\n|---|---|---|\n| **M1** | 78.4 | 82.0 |\n",
        (
            b"%PDF-1.5\n10 0 obj << /Filter /FlateDecode >>\nstream\n"
            + zlib.compress(b"q /Fm0 Do Q")
            + b"\nendstream\nendobj\n20 0 obj << /Subtype /Form /Filter /FlateDecode >>\nstream\n"
            + zlib.compress(b"10 10 m 80 90 l S")
            + b"\nendstream\nendobj\n30 0 obj << /Type /ObjStm /N 2 /First 10 /Filter /FlateDecode >>\nstream\n"
            + zlib.compress(b"3 0 5 45  << /Type /Page /Contents 10 0 R /Resources 5 0 R >><< /XObject << /Fm0 20 0 R >> >>")
            + b"\nendstream\nendobj\n31 0 obj << /Type /XRef /Size 6 /W [1 2 1] /DecodeParms << /Predictor 12 /Columns 4 >> /Filter /FlateDecode >>\nstream\n"
            + zlib.compress(b"\x02\x00\x00\x00\x00\x02\x02\x00\x1e\x00\x02\x00\x00\x00\x00")
            + b"\nendstream\nendobj\n%%EOF\n"
        ),
        b'{"protocolSection":{"identificationModule":{"nctId":"NCT0001"}},"resultsSection":{"baselineCharacteristicsModule":{"groups":[{"id":"BG0","title":"ArmA"}],"denoms":[{"units":"Participants","counts":[{"groupId":"BG0","value":"20"}]}],"measures":[{"title":"Sex: Female, Male","paramType":"COUNT_OF_PARTICIPANTS","unitOfMeasure":"Participants","classes":[{"categories":[{"title":"Female","measurements":[{"groupId":"BG0","value":"11"}]},{"title":"Male","measurements":[{"groupId":"BG0","value":"9"}]}]}]}]}}}',
    ]


def fuzz_one_bytes(data: bytes) -> None:
    """Exercise all untrusted-input parsers on arbitrary byte streams without unhandled crashes."""
    # 1. OOXML parser + D3 duplicate scan + post-correction + T0 snapshot
    try:
        wb = parse_xlsx_bytes(data, filename="fuzz.xlsx")
        scan_duplicate_blocks([wb])
        run_post_correction_check([wb])
        create_t0_snapshot_from_bytes([("fuzz.xlsx", data)])
    except (SourceSecurityError, ET.ParseError, ValueError, KeyError, zipfile.BadZipFile):
        pass

    # 2. Safe XML parser
    try:
        safe_parse_xml_bytes(data, member_name="fuzz.xml")
    except (SourceSecurityError, ET.ParseError):
        pass

    # 3. PDF container fingerprinter, vector plot selfcheck, Prism, & ABF/FCS trace headers
    try:
        inspect_pdf_bytes(data, filename="fuzz.pdf")
    except SourceSecurityError:
        pass

    try:
        check_pdf_bar_dot_self_consistency(data, filename="fuzz.pdf")
    except SourceSecurityError:
        pass

    try:
        extract_pdf_plot_primitives(data)
        _extract_pdf_curves(data, "fuzz.pdf", min_vertices=8, min_quad_residual=0.028)
    except SourceSecurityError:
        pass

    try:
        led = init_watch_ledger_from_bytes([("fuzz.csv", data)])
        diff_watch_ledgers(led, led)
    except (SourceSecurityError, ValueError):
        pass

    try:
        audit_prism_bytes(data, filename="fuzz.pzfx")
    except (SourceSecurityError, ET.ParseError, ValueError):
        pass

    inspect_trace_header_bytes(data, filename="fuzz.abf")

    tsr_res = verify_rfc3161_response(data, "aa" * 32, verify_signature_with_openssl=False)
    if tsr_res.get("verified") is not False:
        raise AssertionError("verify_rfc3161_response must never claim verified=True without OpenSSL")

    # 4. UTF-8 text parsers: numFmt, CSV summary table, strict int, GRIM/GRIMMER, JSON-RPC MCP
    txt = data[:1024].decode("utf-8", errors="ignore")
    infer_decimals_from_numfmt_code(txt[:64])
    parse_summary_table_text(txt)
    reconcile_table_texts(txt, txt)
    try:
        verify_clinical_trial_summary(text=txt)
    except (SourceSecurityError, ValueError, json.JSONDecodeError):
        pass
    scan_text_stat_triplets(txt)
    verify_sem_text(txt)
    verify_stat_triplet("t", txt[:12], txt[12:24], df1="10")
    try:
        parse_strict_int(txt[:24], min_val=1, max_val=100_000)
    except ValueError:
        pass

    if len(data) >= 4:
        n_val = (data[0] % 30) + 2
        mean_val = f"{(data[1] % 500) / 100:.2f}"
        sd_val = f"{(data[2] % 200) / 100:.2f}"
        res = check_grim_grimmer_sprite(mean=mean_val, n=n_val, dispersion=sd_val, scale_min=0, scale_max=5)
        if not isinstance(res.get("status"), str):
            raise AssertionError("GRIM/GRIMMER/SPRITE returned non-string status")

    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            handle_jsonrpc_request(obj)
    except (json.JSONDecodeError, ValueError):
        pass


def run_stdlib_campaign(iterations: int, seed: int = 20261208) -> int:
    rng = random.Random(seed)  # nosec B311
    corpus = _seed_corpus()
    for i in range(iterations):
        base = bytearray(corpus[i % len(corpus)])
        op = i % 5
        if op == 0 and base:
            for _ in range(rng.randint(1, 6)):
                pos = rng.randrange(len(base))
                base[pos] ^= rng.randint(1, 255)
        elif op == 1 and len(base) > 4:
            cut = rng.randrange(1, len(base))
            base = base[:cut]
        elif op == 2:
            base.extend(rng.randbytes(rng.randint(1, 64)))
        elif op == 3:
            base = bytearray(rng.randbytes(rng.randint(0, 128)))
        fuzz_one_bytes(bytes(base))
    print(f"FUZZ_STDLIB_OK iterations={iterations} seed={seed}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="TruthLens OpenAudit continuous fuzzing harness")
    ap.add_argument("--stdlib", action="store_true", help="Run zero-dependency deterministic mutation campaign")
    ap.add_argument("--iterations", type=int, default=2500)
    ap.add_argument("--seed", type=int, default=20261208)
    args, unknown = ap.parse_known_args()

    if args.stdlib:
        return run_stdlib_campaign(args.iterations, args.seed)

    import atheris  # type: ignore[import-not-found]

    atheris.Setup([sys.argv[0], *unknown], fuzz_one_bytes)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
