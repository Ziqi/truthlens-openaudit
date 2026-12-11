# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit tests for v0.3.0 cross-layer modules: stat_verify, prism_lint, post_correction, plot_selfcheck, trace_header."""

from __future__ import annotations

import contextlib
import io
import json
import struct
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import SourceSecurityError, parse_xlsx_bytes
from truthlens_openaudit.plot_selfcheck import (
    PLOT_STATUS_CONSISTENT,
    PLOT_STATUS_INCONCLUSIVE_COMPLEX,
    PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
    PLOT_STATUS_MISMATCH,
    _decompress_pdf_flate_limited,
    check_pdf_bar_dot_file,
    check_pdf_bar_dot_self_consistency,
    extract_pdf_vector_primitives,
    verify_bar_dot_errorbar_groups,
)
from truthlens_openaudit.post_correction import _eval_simple_formula, run_post_correction_check
from truthlens_openaudit.prism_lint import (
    PRISM_STATUS_CLEAN,
    PRISM_STATUS_OBSERVED,
    audit_prism_bytes,
    audit_prism_file,
)
from truthlens_openaudit.stat_verify import (
    STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE,
    STAT_STATUS_CONSISTENT,
    STAT_STATUS_INPUT_ERROR,
    STAT_STATUS_MISMATCH,
    STAT_STATUS_ROUNDING_DEPENDENT,
    compute_exact_pvalue,
    reg_incomplete_beta,
    reg_upper_gamma,
    scan_text_stat_triplets,
    verify_stat_triplet,
)
from truthlens_openaudit.trace_header import (
    TRACE_STATUS_CONSISTENT,
    TRACE_STATUS_CORRUPT,
    TRACE_STATUS_MISMATCH,
    TRACE_STATUS_UNSUPPORTED,
    inspect_trace_header_bytes,
    inspect_trace_header_file,
)


class TestV030CrossLayer(unittest.TestCase):
    def test_stat_verify_core_and_edges(self) -> None:
        self.assertEqual(reg_incomplete_beta(0.0, 2.0, 3.0), 0.0)
        self.assertEqual(reg_incomplete_beta(1.0, 2.0, 3.0), 1.0)
        self.assertEqual(reg_incomplete_beta(1e-300, 5.0, 2.0), 0.0)
        self.assertEqual(reg_incomplete_beta(1.0 - 1e-16, 2.0, 300.0), 1.0)
        self.assertEqual(reg_upper_gamma(2.5, 0.0), 1.0)
        self.assertAlmostEqual(reg_upper_gamma(2.5, 1.2), 0.7914741205943248, places=12)
        self.assertEqual(reg_upper_gamma(50.0, 1e-20), 1.0)
        self.assertLess(reg_upper_gamma(2.5, 80.0), 1e-25)
        self.assertEqual(reg_upper_gamma(2.0, 1000.0), 0.0)

        with self.assertRaises(ValueError):
            reg_incomplete_beta(0.5, -1.0, 2.0)
        with self.assertRaises(ValueError):
            reg_upper_gamma(0.0, 1.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("t", 1.0, df1=10.0, tails=3)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("t", 1.0, df1=0.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("f", 1.0, df1=0.0, df2=10.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("f", -1.0, df1=2.0, df2=10.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("chi2", 1.0, df1=0.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("chi2", -1.0, df1=2.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("r", 0.5, df1=0.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("r", 1.5, df1=10.0)
        with self.assertRaises(ValueError):
            compute_exact_pvalue("unknown", 1.0)

        self.assertEqual(compute_exact_pvalue("t", 0.0, df1=10.0), 1.0)
        self.assertAlmostEqual(compute_exact_pvalue("t", 0.1, df1=100.0), 0.9205425, places=5)
        self.assertEqual(compute_exact_pvalue("f", 0.0, df1=2.0, df2=10.0), 1.0)
        self.assertEqual(compute_exact_pvalue("r", 1.0, df1=10.0), 0.0)
        self.assertAlmostEqual(compute_exact_pvalue("z", 1.96, tails=1), 0.0249979, places=5)

        r_ok = verify_stat_triplet("t", ".85", ".40", df1="30")
        self.assertEqual(r_ok["status"], STAT_STATUS_CONSISTENT)
        r_neg = verify_stat_triplet("t", "-.85", "+.40", df1="24.5")
        self.assertEqual(r_neg["status"], STAT_STATUS_CONSISTENT)
        r_f = verify_stat_triplet("F", "4.12", "0.023", df1="2", df2="45.5")
        self.assertEqual(r_f["status"], STAT_STATUS_CONSISTENT)
        r_chi = verify_stat_triplet("χ2", "3.84", "0.050", df1="1")
        self.assertEqual(r_chi["status"], STAT_STATUS_CONSISTENT)
        r_zero_p = verify_stat_triplet("z", "5.20", "0.000")
        self.assertEqual(r_zero_p["status"], STAT_STATUS_CONSISTENT)
        self.assertEqual(r_zero_p["recomputed"]["zero_p_triage"], "ROUNDING_CONSISTENT_APA_PREFER_LT")
        r_zero_trunc = verify_stat_triplet("z", "3.40", "0.000")
        self.assertEqual(r_zero_trunc["status"], STAT_STATUS_ROUNDING_DEPENDENT)
        self.assertEqual(r_zero_trunc["recomputed"]["zero_p_triage"], "FLOOR_TRUNCATION_ONLY")
        r_one_eq = verify_stat_triplet("t", "2.064", "0.025", df1="24", p_operator="=")
        self.assertEqual(r_one_eq["status"], STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE)
        r_one = verify_stat_triplet("t", "2.20", "0.02", df1="24", p_operator="<=")
        self.assertEqual(r_one["status"], STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE)
        r_lt_ok = verify_stat_triplet("z", "3.10", "0.01", p_operator="<")
        self.assertEqual(r_lt_ok["status"], STAT_STATUS_CONSISTENT)
        r_lt_rnd = verify_stat_triplet("z", "1.96", "0.05", p_operator="<")
        self.assertEqual(r_lt_rnd["status"], STAT_STATUS_ROUNDING_DEPENDENT)
        r_lt_mis = verify_stat_triplet("z", "0.50", "0.05", p_operator="<")
        self.assertEqual(r_lt_mis["status"], STAT_STATUS_MISMATCH)
        r_ge = verify_stat_triplet("z", "0.00", "0.99", p_operator=">=")
        self.assertEqual(r_ge["status"], STAT_STATUS_CONSISTENT)
        r_gt_rnd = verify_stat_triplet("z", "1.96", "0.05", p_operator=">")
        self.assertEqual(r_gt_rnd["status"], STAT_STATUS_ROUNDING_DEPENDENT)
        r_gt_mis = verify_stat_triplet("z", "4.00", "0.05", p_operator=">")
        self.assertEqual(r_gt_mis["status"], STAT_STATUS_MISMATCH)
        r_eq_mis = verify_stat_triplet("chi2", "12.0", "0.50", df1="1")
        self.assertEqual(r_eq_mis["status"], STAT_STATUS_MISMATCH)

        # Input validation error branches
        for bad_args, bad_kw in [
            (("bad", "1.0", "0.5"), {}),
            (("z", True, "0.5"), {}),
            (("z", "abc", "0.5"), {}),
            (("z", "1e9", "0.5"), {}),
            (("f", "-1.0", "0.5"), {"df1": "2", "df2": "10"}),
            (("z", "1.0", "1.5"), {}),
            (("r", "1.2", "0.05"), {"df1": "10"}),
            (("t", "1.0", "0.3"), {}),
            (("t", "1.0", "0.3"), {"df1": "0"}),
            (("f", "1.0", "0.3"), {"df1": "2"}),
            (("f", "1.0", "0.3"), {"df1": "2", "df2": "0"}),
            (("z", "1.0", "0.3"), {"p_operator": "!="}),
            (("z", "1.0", "0.3"), {"tails": 3}),
        ]:
            self.assertEqual(verify_stat_triplet(*bad_args, **bad_kw)["status"], STAT_STATUS_INPUT_ERROR)  # type: ignore[arg-type]

        txt = "ANOVA F(2, 45) = 4.12, p = .023; Pearson r(28) = -.45, p = .013; z = 2.50, p = 0.012."
        sc = scan_text_stat_triplets(txt, max_matches=2)
        self.assertEqual(sc["total_triplets_found"], 2)

    def test_prism_lint_pzfx_and_modern_zip(self) -> None:
        rich_xml = (
            b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00">'
            b'<Created><OriginalVersion Version="8.4.3"/></Created>'
            b"<Info><Author>Alice Researcher</Author><Constant><Name>Experiment Date</Name><Value>2026-12-09</Value></Constant></Info>"
            b"<Table><Title>Curve1</Title>"
            b'<YColumn><Title>Ctrl</Title><Subcolumn><d>1.0</d><d>2.0</d><d>3.0</d><d>bad</d><d></d></Subcolumn></YColumn>'
            b'<YColumn><Title>Treat</Title><Subcolumn><d Excluded="1">9.9</d><d>2.1</d><d>3.1</d></Subcolumn></YColumn>'
            b"</Table>"
            b'<Analysis><Constraint Name="Top" Type="Constant" Value="1.0"/>'
            b'<Constant><Name>Bottom</Name><Value>0.0</Value></Constant></Analysis>'
            b"</GraphPadPrismFile>"
        )
        r_pz = audit_prism_bytes(rich_xml, filename="curve.pzfx", mask_author=True)
        self.assertEqual(r_pz["status"], PRISM_STATUS_OBSERVED)
        self.assertEqual(r_pz["metadata"]["program_version"], "8.4.3")
        self.assertTrue(r_pz["metadata"]["author"].startswith("A"))
        self.assertEqual(r_pz["summary"]["excluded_points_total"], 1)
        self.assertEqual(r_pz["summary"]["fit_constraints_total"], 2)

        clean_xml = (
            b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00">'
            b"<Table><Title>T1</Title><YColumn><Title>A</Title><Subcolumn><d>1</d><d>2</d><d>3</d></Subcolumn></YColumn></Table>"
            b"</GraphPadPrismFile>"
        )
        self.assertEqual(audit_prism_bytes(clean_xml)["status"], PRISM_STATUS_CLEAN)

        with self.assertRaises(SourceSecurityError):
            audit_prism_bytes(b"")
        with self.assertRaises(SourceSecurityError):
            audit_prism_bytes(b"<WrongRoot/>")

        # Modern .prism with CSV *-exclusions, excludedCells JSON, list & dict constraints
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("document.json", json.dumps({"createdBy": {"version": "10.3.0"}, "author": "Lin"}))
            zf.writestr("data/sets/empty.csv", "")
            zf.writestr("data/sets/set1.csv", "Ctrl,Drug\n1.0,2.5*\n1.2,2.1\n1.1,2.3\np<0.05*,ns*\n,\n")
            zf.writestr("sheets/list.json", json.dumps([1, 2, 3]))
            zf.writestr("sheets/t1.json", json.dumps({"title": "Dose", "excludedCells": [{"row": 2, "column": "Y1"}]}))
            zf.writestr(
                "analyses/fit1.json",
                json.dumps({"equation": "4PL", "parameters": {"Top": {"type": "Constant", "value": 100}}}),
            )
            zf.writestr(
                "analyses/fit2.json",
                json.dumps(
                    {
                        "constraints": [
                            "not_a_dict",
                            {"parameter": "Bottom", "type": "Constant", "value": 0},
                            {"parameter": "HillSlope", "type": "None"},
                        ]
                    }
                ),
            )
        rz = audit_prism_bytes(buf.getvalue(), filename="dose.prism", mask_author=True)
        self.assertEqual(rz["status"], PRISM_STATUS_OBSERVED)
        self.assertEqual(rz["summary"]["excluded_points_total"], 2)
        self.assertEqual(rz["summary"]["fit_constraints_total"], 2)

        # Error paths in .prism ZIP
        bad_doc = io.BytesIO()
        with zipfile.ZipFile(bad_doc, "w") as zf:
            zf.writestr("document.json", b"{bad_json")
        with self.assertRaises(SourceSecurityError):
            audit_prism_bytes(bad_doc.getvalue(), filename="bad.prism")

        bad_sheet = io.BytesIO()
        with zipfile.ZipFile(bad_sheet, "w") as zf:
            zf.writestr("sheets/s.json", b"{bad_json")
        with self.assertRaises(SourceSecurityError):
            audit_prism_bytes(bad_sheet.getvalue(), filename="bad2.prism")

        unrec = io.BytesIO()
        with zipfile.ZipFile(unrec, "w") as zf:
            zf.writestr("readme.txt", "nothing")
        with self.assertRaises(SourceSecurityError):
            audit_prism_bytes(unrec.getvalue(), filename="unrec.prism")

        # Hybrid .prism embedding .pzfx
        hbuf = io.BytesIO()
        with zipfile.ZipFile(hbuf, "w") as zf:
            zf.writestr("embedded/project.pzfx", clean_xml)
        rh = audit_prism_bytes(hbuf.getvalue(), filename="hybrid.prism")
        self.assertEqual(rh["format"], "prism_zip_embedded_xml")

    def test_post_correction_compound_formulas_and_cross_sheet(self) -> None:
        cells = {
            (2, 1): {"val": "10.0", "is_num": True},
            (3, 1): {"val": "20.0", "is_num": True},
            (4, 1): {"val": "30.0", "is_num": True},
        }
        other = {
            (2, 2): {"val": "4.0", "is_num": True},
            (3, 2): {"val": "16.0", "is_num": True},
        }
        smap = {"Main": cells, "Raw Sheet": other}
        self.assertAlmostEqual(
            _eval_simple_formula("=STDEV.S(A2:A4)/SQRT(COUNT(A2:A4))", cells, sheet_map=smap) or 0.0,
            10.0 / (3.0**0.5),
            places=6,
        )
        self.assertAlmostEqual(
            _eval_simple_formula("=(MEDIAN(A2:A4) + ABS(-5)) * (+2) - (-1)", cells, sheet_map=smap) or 0.0,
            51.0,
            places=6,
        )
        self.assertAlmostEqual(
            _eval_simple_formula("=SUM('Raw Sheet'!B2:B3) + 'raw sheet'!B2", cells, sheet_map=smap) or 0.0,
            24.0,
            places=6,
        )
        self.assertIsNone(_eval_simple_formula("=SQRT(-4)", cells))
        self.assertIsNone(_eval_simple_formula("=SUM('Missing'!A1:A3)", cells, sheet_map=smap))
        self.assertIsNone(_eval_simple_formula("= 'Missing'!A1", cells, sheet_map=smap))
        self.assertIsNone(_eval_simple_formula("=A2/0", cells))
        self.assertIsNone(_eval_simple_formula("=" + "+".join(["1"] * 20), cells))
        self.assertIsNone(_eval_simple_formula("", cells))

        # End-to-end workbook cross-sheet formula desync check
        xb = io.BytesIO()
        with zipfile.ZipFile(xb, "w") as zf:
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheets><sheet name="Raw Data" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
                '<sheet name="Summary" sheetId="2" r:id="rId2" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1"><c r="A1"><v>10</v></c></row><row r="2"><c r="A2"><v>20</v></c></row><row r="3"><c r="A3"><v>30</v></c></row>'
                "</sheetData></worksheet>",
            )
            zf.writestr(
                "xl/worksheets/sheet2.xml",
                '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1"><c r="A1"><f>STDEV.S(\'Raw Data\'!A1:A3)/SQRT(COUNT(\'Raw Data\'!A1:A3))</f><v>9.99</v></c></row>'
                "</sheetData></worksheet>",
            )
        wb = parse_xlsx_bytes(xb.getvalue(), filename="desync.xlsx")
        gate = run_post_correction_check([wb])
        self.assertGreaterEqual(gate["formula_cache_desync_count"], 1)

    def test_plot_selfcheck_and_rotations(self) -> None:
        self.assertEqual(verify_bar_dot_errorbar_groups([])["status"], PLOT_STATUS_INCONCLUSIVE_NO_PLOT)
        self.assertEqual(
            verify_bar_dot_errorbar_groups([{"label": "TooFew", "bar_height": 5.0, "dot_heights": [5.0, 5.0]}])["status"],
            PLOT_STATUS_INCONCLUSIVE_NO_PLOT,
        )
        # Error-bar mismatch detection
        eb_mis = verify_bar_dot_errorbar_groups(
            [{"label": "G1", "bar_height": 10.0, "dot_heights": [9.0, 10.0, 11.0], "errorbar_half_span": 8.0}]
        )
        self.assertEqual(eb_mis["status"], PLOT_STATUS_MISMATCH)
        eb_ok = verify_bar_dot_errorbar_groups(
            [{"label": "G1", "bar_height": 10.0, "dot_heights": [9.0, 10.0, 11.0], "errorbar_half_span": 1.0}]
        )
        self.assertEqual(eb_ok["status"], PLOT_STATUS_CONSISTENT)

        with self.assertRaises(SourceSecurityError):
            _decompress_pdf_flate_limited(zlib.compress(b"A" * 500), limit=50)
        with self.assertRaises(SourceSecurityError):
            extract_pdf_vector_primitives(b"NOT_A_PDF")

        # PDF with cm transform, /Rotate 180 & 270, Bezier 'c', error-bar stem, font stream skip, and 'W' clip
        ops = [
            "q",
            "1 0 0 1 0 0 cm",
            "20 10 30 40 re f",
            "100 10 30 80 re f",
            "35 50 m 35 60 l S",  # vertical error-bar stem above Bar 1 (top=50, err=10=SD of [40,50,60]? dot_hs=[30,40,50] -> SD=10!)
            "33 38 m 37 38 l 37 42 l 33 42 33 42 33 42 c s",
            "33 48 m 37 48 l 37 52 l 33 52 l s",
            "33 58 m 37 58 l 37 62 l 33 62 l s",
            "113 78 4 4 re f",
            "113 88 4 4 re f",
            "113 98 4 4 re f",
            "Q",
        ]
        comp = zlib.compress("\n".join(ops).encode("ascii"))
        pdf_ok = (
            b"%PDF-1.7\n1 0 obj << /Type /Page /Rotate 0 >> endobj\n"
            b"2 0 obj << /Length1 100 /Filter /FlateDecode >>\nstream\nignoredfont\nendstream\nendobj\n"
            b"3 0 obj << /Subtype /Image /Filter /FlateDecode >>\nstream\nignoredimg\nendstream\nendobj\n"
            b"4 0 obj << /Filter /FlateDecode >>\nstream\ncorrupt_zlib\nendstream\nendobj\n"
            b"5 0 obj << /Length " + str(len(comp)).encode() + b" /Filter /FlateDecode >>\nstream\n"
            + comp + b"\nendstream\nendobj\n%%EOF\n"
        )
        res = check_pdf_bar_dot_self_consistency(pdf_ok)
        self.assertEqual(res["status"], PLOT_STATUS_CONSISTENT)

        for rot in (90, 180, 270):
            pdf_rot = pdf_ok.replace(b"/Rotate 0", f"/Rotate {rot}".encode("ascii"))
            extract_pdf_vector_primitives(pdf_rot)

        # Non-rectangular Bezier clipping path 'W' abstention & Unresolved Nested XObject 'Do' abstention
        comp_clip_rect = zlib.compress(b"q 0 0 100 100 re W n Q")
        pdf_clip_rect = b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >>\nstream\n" + comp_clip_rect + b"\nendstream\nendobj\n%%EOF"
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_clip_rect)["status"], PLOT_STATUS_INCONCLUSIVE_NO_PLOT)

        comp_clip_bez = zlib.compress(b"q 0 0 m 30 90 70 90 100 0 c W n Q")
        pdf_clip_bez = b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >>\nstream\n" + comp_clip_bez + b"\nendstream\nendobj\n%%EOF"
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_clip_bez)["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)

        comp_xobj = zlib.compress(b"q /Fm0 Do Q")
        pdf_xobj = b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >>\nstream\n" + comp_xobj + b"\nendstream\nendobj\n%%EOF"
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_xobj)["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)

        # Unaligned baselines (<2 bars sharing baseline)
        ops_unaligned = [
            "20 10 30 40 re f",
            "100 35 30 80 re f",
            "33 38 4 4 re f", "33 48 4 4 re f", "33 58 4 4 re f",
            "113 78 4 4 re f", "113 88 4 4 re f", "113 98 4 4 re f",
        ]
        pdf_unaligned = b"%PDF-1.7\n1 0 obj << >>\nstream\n" + "\n".join(ops_unaligned).encode("ascii") + b"\nendstream\nendobj\n%%EOF"
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_unaligned)["status"], PLOT_STATUS_INCONCLUSIVE_NO_PLOT)

        # Bad bar height
        ops_bad = list(ops)
        ops_bad[2] = "20 10 30 75 re f"
        comp_bad = zlib.compress("\n".join(ops_bad).encode("ascii"))
        pdf_bad = b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >>\nstream\n" + comp_bad + b"\nendstream\nendobj\n%%EOF"
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_bad)["status"], PLOT_STATUS_MISMATCH)

    def test_trace_header_abf_fcs_cli_and_mcp(self) -> None:
        self.assertEqual(inspect_trace_header_bytes(b"xx")["status"], TRACE_STATUS_CORRUPT)
        self.assertEqual(inspect_trace_header_bytes(b"ABF short")["status"], TRACE_STATUS_CORRUPT)
        self.assertEqual(inspect_trace_header_bytes(b"ABF2short")["status"], TRACE_STATUS_CORRUPT)
        self.assertEqual(inspect_trace_header_bytes(b"FCS3.1short")["status"], TRACE_STATUS_CORRUPT)
        self.assertEqual(inspect_trace_header_bytes(b"RANDOMMAGIC")["status"], TRACE_STATUS_UNSUPPORTED)

        # ABF v1 valid & invalid
        abf1 = bytearray(1024)
        abf1[0:4] = b"ABF "
        struct.pack_into("<f", abf1, 4, 1.83)
        struct.pack_into("<h", abf1, 8, 5)
        struct.pack_into("<i", abf1, 10, 100)
        struct.pack_into("<i", abf1, 16, 1)
        struct.pack_into("<i", abf1, 40, 1)
        struct.pack_into("<h", abf1, 100, 0)
        struct.pack_into("<h", abf1, 120, 2)
        struct.pack_into("<f", abf1, 122, 50.0)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf1), total_file_size=1024)["status"], TRACE_STATUS_CONSISTENT)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf1), total_file_size=600)["status"], TRACE_STATUS_MISMATCH)

        abf1_bad = bytearray(512)
        abf1_bad[0:4] = b"ABF "
        struct.pack_into("<f", abf1_bad, 4, -1.0)
        struct.pack_into("<h", abf1_bad, 100, 9)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf1_bad))["status"], TRACE_STATUS_MISMATCH)

        # ABF v2 valid & invalid
        abf2 = bytearray(1024)
        abf2[0:4] = b"ABF2"
        abf2[4:8] = bytes([0, 9, 0, 2])
        struct.pack_into("<I", abf2, 12, 5)
        struct.pack_into("<I", abf2, 16, 20261209)
        struct.pack_into("<H", abf2, 30, 0)
        struct.pack_into("<IIq", abf2, 76, 1, 512, 1)
        struct.pack_into("<IIq", abf2, 92, 2, 128, 2)
        struct.pack_into("<IIq", abf2, 236, 1, 2, 200)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf2), total_file_size=1024)["status"], TRACE_STATUS_CONSISTENT)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf2), total_file_size=700)["status"], TRACE_STATUS_MISMATCH)

        abf2_bad = bytearray(512)
        abf2_bad[0:4] = b"ABF2"
        struct.pack_into("<H", abf2_bad, 30, 9)
        struct.pack_into("<IIq", abf2_bad, 236, 0, 3, 10)
        self.assertEqual(inspect_trace_header_bytes(bytes(abf2_bad))["status"], TRACE_STATUS_MISMATCH)

        # FCS valid (with escaped delimiter //), corrupt offsets, & mismatching metadata
        txt_seg = b"|$TOT|4|$PAR|1|$MODE|L|$DATATYPE|I|$BYTEORD|1,2|$P1B|16|$NOTE|A||B|$BEGINDATA|200|$ENDDATA|207|"
        t_start = 58
        t_end = t_start + len(txt_seg) - 1
        hdr = f"FCS3.1    {t_start:8d}{t_end:8d}{0:8d}{0:8d}{0:8d}{0:8d}".encode("ascii")
        pad = b" " * (200 - (t_end + 1))
        fcs_bytes = hdr + txt_seg + pad + (b"\x01\x00" * 4)
        self.assertEqual(inspect_trace_header_bytes(fcs_bytes)["status"], TRACE_STATUS_CONSISTENT)
        self.assertEqual(inspect_trace_header_bytes(b"FCS3.1    not_ints" + b" " * 60)["status"], TRACE_STATUS_CORRUPT)
        self.assertEqual(inspect_trace_header_bytes(b"FCS3.1          10      20       0       0       0       0" + b" " * 40)["status"], TRACE_STATUS_CORRUPT)

        bad_fcs_txt = b"|/$TOT|bad|$PAR|1|$BYTEORD|9,9|$P1B|bad|"
        ts2, te2 = 58, 58 + len(bad_fcs_txt) - 1
        hdr2 = f"FCS3.1    {ts2:8d}{te2:8d}{200:8d}{210:8d}{0:8d}{0:8d}".encode("ascii")
        fcs_mis = hdr2 + bad_fcs_txt + b" " * 60
        self.assertEqual(inspect_trace_header_bytes(fcs_mis)["status"], TRACE_STATUS_MISMATCH)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fcs_p = td_p / "sample.fcs"
            fcs_p.write_bytes(fcs_bytes)
            pzfx_p = td_p / "sample.pzfx"
            pzfx_p.write_bytes(
                b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00">'
                b'<Table><YColumn><Subcolumn><d Excluded="1">1.5</d><d>2.0</d><d>2.5</d></Subcolumn></YColumn></Table>'
                b"</GraphPadPrismFile>"
            )
            pdf_p = td_p / "empty.pdf"
            pdf_p.write_bytes(b"%PDF-1.7\n1 0 obj << >>\nstream\nq Q\nendstream\nendobj\n%%EOF")
            txt_p = td_p / "ms.md"
            txt_p.write_text("We observed t(24) = 2.20, p = 0.038.", encoding="utf-8")

            self.assertEqual(inspect_trace_header_file(fcs_p)["status"], TRACE_STATUS_CONSISTENT)
            self.assertEqual(audit_prism_file(pzfx_p, mask_author=True)["status"], PRISM_STATUS_OBSERVED)
            self.assertEqual(check_pdf_bar_dot_file(pdf_p)["status"], PLOT_STATUS_INCONCLUSIVE_NO_PLOT)

            # Exercise CLI commands
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli_main(["stat-verify", "--type", "t", "--stat", "2.20", "--df1", "24", "--p", "0.038"]), 0)
                self.assertEqual(cli_main(["stat-verify", "--scan-file", str(txt_p)]), 0)
                self.assertEqual(cli_main(["stat-verify"]), 2)
                self.assertEqual(cli_main(["prism-lint", str(pzfx_p), "--mask-author"]), 0)
                self.assertEqual(cli_main(["plot-selfcheck", str(pdf_p)]), 0)
                self.assertEqual(cli_main(["trace-header", str(fcs_p)]), 0)

            # Exercise all 4 new MCP tools
            for tname, targs in [
                ("verify_stat_triplet", {"stat_type": "t", "stat": "2.20", "df1": "24", "p": "0.038"}),
                ("verify_stat_triplet", {"text": "F(2, 2) = 19.0, p = 0.050"}),
                ("audit_prism_project", {"path": str(pzfx_p), "mask_author": True}),
                ("check_pdf_bar_dot_geometry", {"groups": [{"label": "G1", "bar_height": 2.0, "dot_heights": [1.0, 2.0, 3.0]}]}),
                ("check_pdf_bar_dot_geometry", {"path": str(pdf_p)}),
                ("inspect_trace_header", {"path": str(fcs_p)}),
            ]:
                resp = handle_jsonrpc_request(
                    {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": tname, "arguments": targs}}
                )
                self.assertFalse(resp["result"]["isError"], f"MCP {tname} failed: {resp}")


if __name__ == "__main__":
    unittest.main()
