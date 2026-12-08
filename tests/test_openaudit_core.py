# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Comprehensive core unit tests covering all modules of truthlens_openaudit."""

from __future__ import annotations

import contextlib
import io
import json
import math
import tempfile
import unittest
import urllib.error
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

from truthlens_openaudit import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_INPUT_ERROR,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    STATUS_BENIGN_LOW_CARDINALITY,
    STATUS_BENIGN_MONOTONIC_GRID,
    STATUS_BENIGN_PVAL_PADJ,
    STATUS_BENIGN_SHARED_T0,
    STATUS_INFO_COHORT_REPLOT,
    STATUS_TIER2_TRIAGE,
    VERDICT_BLOCKED,
    VERDICT_READY,
    __version__,
    build_rfc3161_tsq,
    check_grim,
    check_grim_grimmer_sprite,
    check_grimmer,
    check_sprite_feasibility,
    classify_duplicate_block,
    create_t0_snapshot,
    create_t0_snapshot_from_bytes,
    diff_t0_snapshot,
    diff_t0_snapshots,
    lint_source_path,
    parse_strict_int,
    parse_summary_table_text,
    parse_xlsx_bytes,
    parse_xlsx_file,
    render_lint_markdown,
    run_post_correction_check,
    scan_duplicate_blocks,
)
from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request, main as mcp_main
from truthlens_openaudit.ooxml import (
    auto_align_and_diff_workbooks,
    canonical_num_str,
    col_to_idx,
    idx_to_col,
    infer_decimals_from_numfmt_code,
    inspect_pdf_bytes,
    is_percentage_numfmt_code,
    mask_person_name,
)
from truthlens_openaudit.t0_snapshot import (
    _OID_SHA256_BYTES,
    _der_tlv,
    request_rfc3161_timestamp,
    verify_rfc3161_response,
)


def _build_synthetic_der_tsr(
    digest_bytes: bytes,
    *,
    pki_status: int = 0,
    include_token: bool = True,
    encapsulate_cms: bool = True,
    padding_len: int = 0,
) -> bytes:
    """Build a syntactically valid RFC 3161 TimeStampResp ASN.1 DER blob for unit testing."""
    status_info = _der_tlv(0x30, _der_tlv(0x02, bytes([pki_status])))
    if not include_token:
        return _der_tlv(0x30, status_info)

    alg_id = _der_tlv(0x30, _der_tlv(0x06, _OID_SHA256_BYTES) + _der_tlv(0x05, b""))
    msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_bytes))
    tst_info_body = _der_tlv(0x02, b"\x01") + msg_imprint
    if padding_len > 0:
        tst_info_body += _der_tlv(0x04, b"\x42" * padding_len)
    tst_info = _der_tlv(0x30, tst_info_body)

    if encapsulate_cms:
        # CMS ContentInfo -> [0] SignedData -> encapContentInfo -> [0] OCTET STRING(TSTInfo)
        encap = _der_tlv(
            0x30,
            _der_tlv(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x09\x10\x01\x04")
            + _der_tlv(0xA0, _der_tlv(0x04, tst_info)),
        )
        signed_data = _der_tlv(0x30, _der_tlv(0x02, b"\x03") + _der_tlv(0x31, alg_id) + encap)
        token = _der_tlv(
            0x30,
            _der_tlv(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02") + _der_tlv(0xA0, signed_data),
        )
    else:
        token = tst_info
    return _der_tlv(0x30, status_info + token)


def build_xlsx_bytes(
    sheets: list[tuple[str, int, list[list[tuple[str, str, str | None, int | None]]]]],
    *,
    creator: str = "Alice Researcher",
    last_modified_by: str = "Bob Reviewer",
    include_calc_chain: bool = False,
    shared_strings: list[str] | None = None,
    custom_numfmt: str = "0.00",
    bad_styles: bool = False,
    bad_core: bool = False,
    bad_sst: bool = False,
) -> bytes:
    """Create a synthetic OOXML .xlsx byte buffer supporting shared strings, formulas, errors, and styles."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        wb_sheets = []
        rels = []
        for idx, (sname, sid, rows) in enumerate(sheets, start=1):
            wb_sheets.append(f'<sheet name="{sname}" sheetId="{sid}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
            )
            row_xml = []
            for r_i, row in enumerate(rows, start=1):
                c_xml = []
                for c_i, (kind, v_str, f_str, s_idx) in enumerate(row, start=1):
                    col = idx_to_col(c_i)
                    ref = f"{col}{r_i}"
                    s_attr = f' s="{s_idx}"' if s_idx is not None else ""
                    if kind == "str":
                        c_xml.append(f'<c r="{ref}" t="inlineStr"{s_attr}><is><t>{v_str}</t></is></c>')
                    elif kind == "s":
                        c_xml.append(f'<c r="{ref}" t="s"{s_attr}><v>{v_str}</v></c>')
                    elif kind == "tstr":
                        c_xml.append(f'<c r="{ref}" t="str"{s_attr}><v>{v_str}</v></c>')
                    elif kind == "b":
                        c_xml.append(f'<c r="{ref}" t="b"{s_attr}><v>{v_str}</v></c>')
                    elif kind == "err":
                        f_part = f"<f>{f_str}</f>" if f_str else ""
                        c_xml.append(f'<c r="{ref}" t="e"{s_attr}>{f_part}<v>{v_str}</v></c>')
                    elif kind == "fnum":
                        v_part = f"<v>{v_str}</v>" if v_str != "" else ""
                        c_xml.append(f'<c r="{ref}"{s_attr}><f>{f_str or ""}</f>{v_part}</c>')
                    else:
                        c_xml.append(f'<c r="{ref}"{s_attr}><v>{v_str}</v></c>')
                row_xml.append(f'<row r="{r_i}">{"".join(c_xml)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{idx}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>",
            )

        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{''.join(wb_sheets)}</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(rels)}</Relationships>",
        )
        if bad_styles:
            zf.writestr("xl/styles.xml", "<broken")
        else:
            zf.writestr(
                "xl/styles.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<numFmts count="2"><numFmt numFmtId="164" formatCode="{custom_numfmt}"/><numFmt numFmtId="bad" formatCode="0"/></numFmts>'
                '<cellXfs count="3">'
                '<xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="2"/>'
                "</cellXfs></styleSheet>",
            )
        if bad_core:
            zf.writestr("docProps/core.xml", "<broken")
        else:
            zf.writestr(
                "docProps/core.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                f"<dc:creator>{creator}</dc:creator>"
                f"<cp:lastModifiedBy>{last_modified_by}</cp:lastModifiedBy>"
                "</cp:coreProperties>",
            )
        if bad_sst:
            zf.writestr("xl/sharedStrings.xml", "<broken")
        elif shared_strings:
            sis = "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{sis}</sst>',
            )
        if include_calc_chain:
            zf.writestr("xl/calcChain.xml", "<calcChain/>")
    return buf.getvalue()


class TestOpenAuditCore(unittest.TestCase):
    def test_version_and_ooxml_helpers(self) -> None:
        self.assertEqual(__version__, "0.2.0")
        self.assertEqual(col_to_idx("AA"), 27)
        self.assertEqual(idx_to_col(27), "AA")
        with self.assertRaises(ValueError):
            idx_to_col(0)
        self.assertEqual(mask_person_name(""), "")
        self.assertEqual(mask_person_name("Z"), "*")
        self.assertEqual(mask_person_name("Alice"), "A****")
        self.assertEqual(mask_person_name("Alice Bob"), "A**** B**")
        self.assertEqual(canonical_num_str("0.0"), "0")
        self.assertEqual(canonical_num_str("12.000000000000"), "12")
        self.assertEqual(canonical_num_str("1e-05"), "0.00001")
        self.assertEqual(infer_decimals_from_numfmt_code("General"), None)
        self.assertEqual(infer_decimals_from_numfmt_code("0.000"), 3)
        self.assertEqual(infer_decimals_from_numfmt_code("0"), 0)
        self.assertEqual(infer_decimals_from_numfmt_code("yyyy-mm-dd"), None)

    def test_ooxml_parsing_shared_strings_bool_errors_and_alignment(self) -> None:
        raw1 = build_xlsx_bytes(
            [
                (
                    "Sheet1",
                    1,
                    [
                        [("s", "0", None, 0), ("tstr", "ok", None, 0), ("b", "1", None, 0), ("err", "#DIV/0!", "1/0", 0)],
                        [("s", "1", None, 0), ("num", "1.25", None, 1), ("num", "2.50", None, 2), ("tstr", "#N/A", None, 0)],
                    ],
                ),
                ("Sheet3", 3, [[("num", "10", None, 0)]]),
            ],
            shared_strings=["Header", "#REF!"],
            include_calc_chain=True,
        )
        wb1 = parse_xlsx_bytes(raw1, filename="a.xlsx", mask_personal_author=True)
        self.assertEqual(wb1["sheet_id_gaps"], [2])
        self.assertTrue(wb1["has_calc_chain"])
        self.assertTrue(wb1["creator"].startswith("A*"))
        self.assertGreaterEqual(wb1["error_cells_count"], 3)

        # Malformed non-critical sub-XMLs degrade cleanly without crashing
        raw_bad_aux = build_xlsx_bytes(
            [("Sheet1", 1, [[("str", "H1", None, 0), ("str", "H2", None, 0)], [("str", "x", None, 0), ("num", "9.99", None, 0)]])],
            bad_styles=True,
            bad_core=True,
            bad_sst=True,
        )
        wb2 = parse_xlsx_bytes(raw_bad_aux, filename="b.xlsx")
        diff = auto_align_and_diff_workbooks([wb1, wb2])
        self.assertGreaterEqual(diff["diff_cells_count"], 1)

        # PDF inspection
        pdf_meta = inspect_pdf_bytes(b"%PDF-1.7\n/Subtype /Image\n%%EOF\n%%EOF\n", filename="doc.pdf")
        self.assertTrue(pdf_meta["is_pdf_header"])
        self.assertEqual(pdf_meta["eof_count"], 2)
        self.assertEqual(pdf_meta["image_object_count"], 1)

    def test_grim_grimmer_sprite_edge_cases(self) -> None:
        # Decimal/float/string inputs & rounding modes
        self.assertEqual(parse_strict_int(Decimal("5"), min_val=1), 5)
        self.assertEqual(parse_strict_int(5.0, min_val=1), 5)
        self.assertEqual(check_grim(Decimal("3.45"), 20)["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(check_grim(3.43, 20, decimals=2)["status"], GRIM_STATUS_MISMATCH)
        self.assertEqual(check_grim("0.12", 8)["status"], GRIM_STATUS_ROUNDING_DEPENDENT)

        # GRIMMER population-only ddof=0 & SEM & GRIM-infeasible shortcut
        gm_fail_grim = check_grimmer("3.43", "1.00", 20)
        self.assertEqual(gm_fail_grim["status"], GRIM_STATUS_MISMATCH)
        self.assertEqual(gm_fail_grim["checked_sums_count"], 0)

        # Population SD (ddof=0) only feasible case: [1, 1, 2, 2, 4] -> mean=2.00, pop SD=sqrt(1.2)=1.10 (no ddof=1 Q yields 1.10!)
        gm_d0 = check_grimmer("2.00", "1.10", 5)
        self.assertTrue(gm_d0["pop_ddof0_half_up_ok"])
        self.assertFalse(gm_d0["sample_ddof1_half_up_ok"])
        self.assertEqual(gm_d0["status"], GRIM_STATUS_ROUNDING_DEPENDENT)

        # SPRITE direct exact feasibility, OOB sum, OOB Q, and DFS exhaustion
        sp_ok = check_sprite_feasibility(n=5, target_sum=15, target_sum_sq=55, scale_min=1, scale_max=5)
        self.assertTrue(sp_ok["feasible"])
        sp_oob_s = check_sprite_feasibility(n=5, target_sum=30, target_sum_sq=200, scale_min=1, scale_max=5)
        self.assertFalse(sp_oob_s["feasible"])
        self.assertTrue(sp_oob_s["exact_proof"])
        sp_oob_q = check_sprite_feasibility(n=5, target_sum=15, target_sum_sq=999, scale_min=1, scale_max=5)
        self.assertFalse(sp_oob_q["feasible"])
        self.assertTrue(sp_oob_q["exact_proof"])

        # Unified GRIM+GRIMMER+SPRITE domain truncation & sprite-with-infeasible-grimmer
        n_prime = 53
        sd_p = f"{math.sqrt((n_prime * 1380 - 270 * 270) / (n_prime * (n_prime - 1))):.6f}"
        dom = check_grim_grimmer_sprite(mean="5", n=n_prime, dispersion=sd_p, scale_min=1, scale_max=9, max_enumerated_sums=4)
        self.assertEqual(dom["status"], GRIM_STATUS_INCONCLUSIVE_DOMAIN)
        self.assertEqual(dom["sprite"]["status"], GRIM_STATUS_INCONCLUSIVE_BUDGET)

        infeas = check_grim_grimmer_sprite(mean="3.43", n=20, dispersion="1.00", scale_min=1, scale_max=5)
        self.assertEqual(infeas["status"], GRIM_STATUS_MISMATCH)
        self.assertEqual(infeas["sprite"]["status"], "INFEASIBLE_EXACT")

        # Table parsing: TSV, SEM, Mean (SD), Mean +/- SD, Likert k, bounds
        tsv = "Label\tMean ± SEM\tN\tk\tmin\tmax\nG1\t3.00 ± 0.71\t5\t1\t1\t5\n"
        parsed = parse_summary_table_text(tsv)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["dispersion_kind"], "SEM")

    def test_d3_benign_suppression_and_tier2_triage(self) -> None:
        # All 5 benign categories + Tier-2 + Observed same-cohort
        c1 = classify_duplicate_block(
            sheet_a="S1", header_a="p", sheet_b="S1", header_b="padj",
            raw_values=["0.01234", "0.04567", "0.08912"], float_values=[0.01234, 0.04567, 0.08912],
            start_idx_a=0, start_idx_b=0,
        )
        self.assertEqual(c1["status"], STATUS_BENIGN_PVAL_PADJ)

        c2 = classify_duplicate_block(
            sheet_a="S1", header_a="V", sheet_b="S2", header_b="mV",
            raw_values=["-120", "-100", "-80", "-60"], float_values=[-120.0, -100.0, -80.0, -60.0],
            start_idx_a=0, start_idx_b=0,
        )
        self.assertEqual(c2["status"], STATUS_BENIGN_MONOTONIC_GRID)

        c3 = classify_duplicate_block(
            sheet_a="S1", header_a="Alpha", sheet_b="S1", header_b="Beta",
            raw_values=["1.04123", "0.97214", "1.02891"], float_values=[1.04123, 0.97214, 1.02891],
            start_idx_a=0, start_idx_b=0, row_labels_a=["t=0", "t=1", "t=2"], row_labels_b=["t=0", "t=1", "t=2"],
        )
        self.assertEqual(c3["status"], STATUS_BENIGN_SHARED_T0)

        c4 = classify_duplicate_block(
            sheet_a="S1", header_a="KM_A", sheet_b="S1", header_b="KM_B",
            raw_values=["1.0", "1.0", "0.8", "0.8", "0.8", "0.6"], float_values=[1.0, 1.0, 0.8, 0.8, 0.8, 0.6],
            start_idx_a=1, start_idx_b=1,
        )
        self.assertEqual(c4["status"], STATUS_BENIGN_LOW_CARDINALITY)

        c5 = classify_duplicate_block(
            sheet_a="Fig 1a", header_a="Con A", sheet_b="ED Fig 2", header_b="Con A-Female",
            raw_values=["14.2819", "18.9274", "11.3948", "16.8271", "12.9184", "15.4628"],
            float_values=[14.2819, 18.9274, 11.3948, 16.8271, 12.9184, 15.4628],
            start_idx_a=1, start_idx_b=1,
        )
        self.assertEqual(c5["status"], STATUS_INFO_COHORT_REPLOT)

        c_t2 = classify_duplicate_block(
            sheet_a="Fig 1", header_a="DrugX", sheet_b="Fig 2", header_b="PlaceboZ",
            raw_values=["14.28192", "18.92741", "11.39482"],
            float_values=[14.28192, 18.92741, 11.39482],
            start_idx_a=2, start_idx_b=2,
        )
        self.assertEqual(c_t2["status"], STATUS_TIER2_TRIAGE)

        c_obs = classify_duplicate_block(
            sheet_a="Fig 1", header_a="WT", sheet_b="Fig 2", header_b="WT",
            raw_values=["14.28192", "18.92741", "11.39482"],
            float_values=[14.28192, 18.92741, 11.39482],
            start_idx_a=2, start_idx_b=2,
        )
        self.assertEqual(c_obs["tier"], "OBSERVED")

        with self.assertRaises(ValueError):
            scan_duplicate_blocks([], min_run_length=2)

    def test_post_correction_all_formula_ops_and_summary_sd(self) -> None:
        raw = build_xlsx_bytes(
            [
                (
                    "Audit",
                    1,
                    [
                        [("str", "Label", None, 0), ("str", "X", None, 0), ("str", "Y", None, 0), ("str", "Ops", None, 0)],
                        [("str", "R1", None, 0), ("num", "10", None, 0), ("num", "2", None, 0), ("fnum", "12", "B2+C2", 0)],
                        [("str", "R2", None, 0), ("num", "20", None, 0), ("num", "4", None, 0), ("fnum", "16", "B3-C3", 0)],
                        [("str", "R3", None, 0), ("num", "30", None, 0), ("num", "5", None, 0), ("fnum", "150", "B4*C4", 0)],
                        [("str", "R4", None, 0), ("num", "40", None, 0), ("num", "8", None, 0), ("fnum", "5", "B5/C5", 0)],
                        [("str", "SD", None, 0), ("fnum", "12.909944", "STDEV.S(B2:B5)", 0), ("fnum", "2.165064", "STDEVP(C2:C5)", 0), ("fnum", "", "SUM(B2:B5)", 0)],
                        [("str", "Stats", None, 0), ("fnum", "4", "COUNT(B2:B5)", 0), ("fnum", "2", "MIN(C2:C5)", 0), ("fnum", "8", "MAX(C2:C5)", 0)],
                    ],
                ),
                (
                    "BadSummary",
                    2,
                    [
                        [("str", "Row", None, 0), ("str", "Val", None, 0)],
                        [("str", "R1", None, 0), ("num", "10.00", None, 1)],
                        [("str", "R2", None, 0), ("num", "20.00", None, 1)],
                        [("str", "R3", None, 0), ("num", "30.00", None, 1)],
                        [("str", "Mean", None, 0), ("num", "20.00", None, 1)],
                        [("str", "SD", None, 0), ("num", "99.00", None, 1)],  # bad SD!
                    ],
                ),
            ]
        )
        wb = parse_xlsx_bytes(raw, filename="ops.xlsx")
        pc = run_post_correction_check([wb], granularity_checks=[{"label": "x", "status": GRIM_STATUS_MISMATCH}])
        self.assertEqual(pc["verdict"], VERDICT_BLOCKED)
        self.assertEqual(pc["formula_cache_desync_count"], 1)  # missing cached <v> on SUM(B2:B5)
        self.assertEqual(pc["summary_arithmetic_mismatch_count"], 1)  # bad SD 99.00
        self.assertEqual(pc["granularity_mismatch_count"], 1)

    def test_t0_snapshot_tsa_mock_and_diff_all_cases(self) -> None:
        # RFC 3161 DER builder & strict HTTPS URL validation
        with self.assertRaises(ValueError):
            build_rfc3161_tsq(b"short")
        with self.assertRaises(ValueError):
            request_rfc3161_timestamp("00" * 32, tsa_url="http://timestamp.digicert.com")
        with self.assertRaises(ValueError):
            request_rfc3161_timestamp("00" * 32, tsa_url="ftp://invalid")

        # Mocked online TSA responses (fake bytes vs valid DER imprint vs OpenSSL chain-verified vs offline)
        class _FakeResp:
            def __init__(self, payload: bytes) -> None:
                self._p = payload

            def read(self, _n: int = -1) -> bytes:
                return self._p

            def __enter__(self) -> _FakeResp:
                return self

            def __exit__(self, *_a: object) -> None:
                return None

        digest_hex = "aa" * 32
        digest_bytes = bytes.fromhex(digest_hex)

        # 1. Fake 0x30 + zeros MUST be rejected as TSA_INVALID_RESPONSE
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b"\x30" + b"\x00" * 40)):
            r_fake = request_rfc3161_timestamp(digest_hex)
            self.assertFalse(r_fake["verified"])
            self.assertFalse(r_fake["imprint_matched"])
            self.assertEqual(r_fake["status"], "TSA_INVALID_RESPONSE")

        # 2. Valid ASN.1 DER TimeStampResp (PKIStatus=0 + exact MessageImprint) WITHOUT OpenSSL chain verification
        valid_der = _build_synthetic_der_tsr(digest_bytes, pki_status=0, encapsulate_cms=True)
        with (
            mock.patch("urllib.request.urlopen", return_value=_FakeResp(valid_der)),
            mock.patch("truthlens_openaudit.t0_snapshot._verify_rfc3161_openssl", return_value=False),
        ):
            r_imprint = request_rfc3161_timestamp(digest_hex)
            self.assertFalse(r_imprint["verified"])
            self.assertTrue(r_imprint["imprint_matched"])
            self.assertFalse(r_imprint["cryptographic_signature_verified"])
            self.assertEqual(r_imprint["status"], "RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED")

        # 3. Valid ASN.1 DER + OpenSSL X.509 signature chain verification OK -> VERIFIED_RFC3161
        with (
            mock.patch("urllib.request.urlopen", return_value=_FakeResp(valid_der)),
            mock.patch("truthlens_openaudit.t0_snapshot._verify_rfc3161_openssl", return_value=True),
        ):
            r_ok = request_rfc3161_timestamp(digest_hex)
            self.assertTrue(r_ok["verified"])
            self.assertTrue(r_ok["imprint_matched"])
            self.assertTrue(r_ok["cryptographic_signature_verified"])
            self.assertEqual(r_ok["status"], "VERIFIED_RFC3161")

        # 4. PKIStatus=2 (rejection) and mismatched MessageImprint MUST be rejected
        rej_der = _build_synthetic_der_tsr(digest_bytes, pki_status=2)
        v_rej = verify_rfc3161_response(rej_der, digest_hex, verify_signature_with_openssl=False)
        self.assertEqual(v_rej["status"], "TSA_INVALID_RESPONSE")
        self.assertEqual(v_rej["pki_status"], 2)

        wrong_der = _build_synthetic_der_tsr(bytes.fromhex("bb" * 32), pki_status=0)
        v_wrong = verify_rfc3161_response(wrong_der, digest_hex, verify_signature_with_openssl=False)
        self.assertEqual(v_wrong["status"], "TSA_INVALID_RESPONSE")
        self.assertFalse(v_wrong["imprint_matched"])

        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            r_off = request_rfc3161_timestamp(digest_hex)
            self.assertFalse(r_off["verified"])
            self.assertEqual(r_off["status"], "LOCAL_CLOCK_FALLBACK")

        # Added/removed sheets, added/removed columns, renamed single file, PDF & binary snapshots
        b0 = build_xlsx_bytes(
            [
                ("S1", 1, [[("str", "A", None, 0), ("str", "B", None, 0)], [("num", "1.1", None, 0), ("num", "2.2", None, 0)]]),
                ("OldSheet", 2, [[("num", "3.3", None, 0)]]),
            ]
        )
        b1 = build_xlsx_bytes(
            [
                ("S1", 1, [[("str", "A", None, 0), ("str", "C", None, 0), ("str", "D", None, 0)], [("num", "1.1", None, 0), ("num", "9.9", None, 0), ("num", "4.4", None, 0)]]),
                ("NewSheet", 3, [[("num", "5.5", None, 0)]]),
            ]
        )
        s0 = create_t0_snapshot_from_bytes([("v1.xlsx", b0)])
        s1 = create_t0_snapshot_from_bytes([("v2.xlsx", b1)])
        diff = diff_t0_snapshots(s0, s1)
        self.assertEqual(diff["status"], "IN_PLACE_MODIFICATION_DETECTED")
        self.assertEqual(diff["file_diffs"][0]["added_sheets"], ["NewSheet"])
        self.assertEqual(diff["file_diffs"][0]["removed_sheets"], ["OldSheet"])
        self.assertGreaterEqual(diff["modified_columns_count"], 2)

        # Multi-file added/removed files + PDF/binary
        sm0 = create_t0_snapshot_from_bytes([("a.pdf", b"%PDF-1.7\n%%EOF\n"), ("old.txt", b"hello")])
        sm1 = create_t0_snapshot_from_bytes([("a.pdf", b"%PDF-1.7\n%%EOF\n"), ("new.txt", b"world")])
        dm = diff_t0_snapshots(sm0, sm1)
        self.assertEqual(dm["status"], "IN_PLACE_MODIFICATION_DETECTED")

        # Remote https:// URL snapshot (mocked urlopen)
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b"%PDF-1.7\n%%EOF\n")):
            snap_remote = create_t0_snapshot("https://example.org/paper.pdf", source_doi="10.1000/test")
            self.assertEqual(snap_remote["files"][0]["file_type"], "pdf")

    def test_lint_cli_and_mcp_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            xlsx_p = root / "summary.xlsx"
            xlsx_p.write_bytes(
                build_xlsx_bytes(
                    [
                        (
                            "Table1",
                            1,
                            [
                                [("str", "Group", None, 0), ("str", "M", None, 0), ("str", "SD", None, 0), ("str", "N", None, 0)],
                                [("str", "G1", None, 0), ("num", "3", None, 1), ("num", "1.58", None, 1), ("num", "5", None, 0)],
                                [("str", "G2", None, 0), ("num", "3", None, 1), ("num", "1.5", None, 1), ("num", "5", None, 0)],
                                [("str", "Bad", None, 0), ("num", "3", None, 1), ("num", "1.58", None, 1), ("num", "10.9", None, 0)],
                            ],
                        )
                    ]
                )
            )
            csv_p = root / "tbl.csv"
            csv_p.write_text("Group,Mean ± SD,N\nA,3.00 ± 1.58,5\n", encoding="utf-8")
            json_p = root / "items.json"
            json_p.write_text(
                json.dumps({"records": [{"label": "r1", "mean": "0.12", "n": 8}, {"label": "r2", "mean": "3.00", "sem": "0.71", "n": 5}]}),
                encoding="utf-8",
            )

            # Directory lint with post_correction_check + Markdown EN & ZH
            rep_dir = lint_source_path(root, post_correction_check=True)
            self.assertEqual(rep_dir["summary"]["workbook_count"], 1)
            self.assertEqual(rep_dir["summary"]["granularity_checked"], 6)
            self.assertEqual(rep_dir["summary"]["granularity_input_errors"], 1)
            md_en = render_lint_markdown(rep_dir, lang="en")
            md_zh = render_lint_markdown(rep_dir, lang="zh")
            self.assertIn("Post-Correction Gate", md_en)
            self.assertIn("返修/勘误终检结论", md_zh)

            # Single file lint (.csv, .json) + CLI subcommands
            self.assertEqual(lint_source_path(csv_p)["summary"]["granularity_checked"], 1)
            self.assertEqual(lint_source_path(json_p)["summary"]["granularity_checked"], 2)

            json_out = root / "out.json"
            md_out = root / "out.md"
            t0_out = root / "t0.json"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(cli_main([]), 0)
                self.assertEqual(
                    cli_main(["lint", str(xlsx_p), "--format", "both", "--lang", "zh", "--post-correction-check", "--json-out", str(json_out), "--md-out", str(md_out)]),
                    0,
                )
                self.assertEqual(cli_main(["lint", str(csv_p), "--format", "json"]), 0)
                self.assertEqual(cli_main(["lint", str(json_p), "--format", "markdown", "--lang", "en"]), 0)
                self.assertEqual(cli_main(["grim", "3.00", "5", "--sd", "1.58", "--min", "1", "--max", "5"]), 0)
                self.assertEqual(cli_main(["grim", "3.00", "5", "--sem", "0.71"]), 0)
                self.assertEqual(cli_main(["duplicates", str(xlsx_p)]), 0)
                self.assertEqual(cli_main(["snapshot-t0", str(xlsx_p), "--doi", "10.1000/x", "-o", str(t0_out)]), 0)
                self.assertEqual(cli_main(["diff-snapshot", str(t0_out), str(xlsx_p)]), 0)
            self.assertTrue(json_out.is_file() and md_out.is_file() and t0_out.is_file())

            # MCP server JSON-RPC 2.0 tests (all 5 tools + initialize + notification + error paths)
            self.assertIsNone(handle_jsonrpc_request({"jsonrpc": "2.0", "method": "notifications/initialized"}))
            r_init = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(r_init["result"]["serverInfo"]["version"], "0.2.0")
            r_list = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            self.assertEqual(len(r_list["result"]["tools"]), 5)

            for tool_name, targs in [
                ("check_grim_grimmer_sprite", {"mean": "3.00", "sd": "1.58", "n": 5}),
                ("check_grim_grimmer_sprite", {"records": [{"mean": "3.00", "sem": "0.71", "n": 5}, {"mean": "1.00", "n": "10.9"}]}),
                ("lint_source_data", {"path": str(xlsx_p), "post_correction_check": True}),
                ("scan_duplicate_blocks", {"paths": [str(xlsx_p)]}),
                ("create_t0_snapshot", {"target": str(xlsx_p), "source_doi": "10.1000/x"}),
                ("diff_t0_snapshot", {"t0_snapshot_path": str(t0_out), "current_path": str(xlsx_p)}),
            ]:
                rc = handle_jsonrpc_request(
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": tool_name, "arguments": targs}}
                )
                self.assertFalse(rc["result"]["isError"], f"MCP tool {tool_name} failed: {rc}")

            r_bad_tool = handle_jsonrpc_request(
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}}
            )
            self.assertTrue(r_bad_tool["result"]["isError"])
            r_bad_method = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 5, "method": "unknown/method"})
            self.assertEqual(r_bad_method["error"]["code"], -32601)

            # Exercise stdio loop in mcp_main
            fake_in = io.StringIO('\n{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n{invalid_json}\n')
            fake_out = io.StringIO()
            with mock.patch("sys.stdin", fake_in), mock.patch("sys.stdout", fake_out):
                self.assertEqual(mcp_main(), 0)
            lines = [json.loads(ln) for ln in fake_out.getvalue().strip().splitlines()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[1]["error"]["code"], -32700)

            # Parse file wrapper & snapshot directory wrapper
            self.assertEqual(parse_xlsx_file(xlsx_p)["sheet_count"], 1)
            snap_dir = create_t0_snapshot(root)
            self.assertEqual(len(snap_dir["files"]), 1)
            self.assertEqual(diff_t0_snapshot(t0_out, xlsx_p)["status"], "IDENTICAL")


if __name__ == "__main__":
    unittest.main()
