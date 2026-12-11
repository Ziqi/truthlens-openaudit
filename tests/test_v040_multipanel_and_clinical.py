# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit and branch-coverage tests for v0.4.0rc1: multi-panel W/W* + Form XObject PDFs and clinical_verify."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.clinical_verify import (
    CLINICAL_STATUS_CONSISTENT,
    CLINICAL_STATUS_DISCREPANCY,
    CLINICAL_STATUS_INCONCLUSIVE,
    check_percentage_lattice,
    check_percentage_partition_closure,
    check_subgroup_closure,
    clopper_pearson_95_ci,
    evaluate_clinical_scale_grim,
    is_composite_multi_item_scale,
    is_continuous_percentage_measure,
    is_derived_or_imputed_percentage_endpoint,
    solve_clopper_pearson_candidates,
    verify_clinical_ctgov_json,
    verify_clinical_table_text,
    verify_clinical_trial_summary,
)
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import SourceSecurityError, parse_xlsx_bytes
from truthlens_openaudit.post_correction import VERDICT_READY, run_post_correction_check
from truthlens_openaudit.prism_lint import PRISM_STATUS_CLEAN, audit_prism_bytes
from truthlens_openaudit.plot_reconcile import (
    RECONCILE_STATUS_CONSISTENT,
    RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
    RECONCILE_STATUS_MISMATCH,
    reconcile_pdf_plot_with_xlsx_bytes,
    reconcile_pdf_plot_with_xlsx_files,
)
from truthlens_openaudit.plot_selfcheck import (
    PLOT_STATUS_CONSISTENT,
    PLOT_STATUS_INCONCLUSIVE_COMPLEX,
    PLOT_STATUS_MISMATCH,
    check_pdf_bar_dot_self_consistency,
)


def _make_xlsx_multi(sheets: list[tuple[str, list[list[tuple[str, str]]]]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        wb_sheets: list[str] = []
        rels: list[str] = []
        for idx, (sname, rows) in enumerate(sheets, start=1):
            wb_sheets.append(f'<sheet name="{sname}" sheetId="{idx}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
            )
            r_xml: list[str] = []
            for r_i, row in enumerate(rows, start=1):
                c_xml: list[str] = []
                for c_i, (kind, v_s) in enumerate(row, start=1):
                    col = chr(64 + c_i)
                    if kind == "str":
                        c_xml.append(f'<c r="{col}{r_i}" t="inlineStr"><is><t>{v_s}</t></is></c>')
                    else:
                        c_xml.append(f'<c r="{col}{r_i}"><v>{v_s}</v></c>')
                r_xml.append(f'<row r="{r_i}">{"".join(c_xml)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{idx}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(r_xml)}</sheetData></worksheet>",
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
    return buf.getvalue()


def _assemble_pdf_objects(objects: list[tuple[int, bytes, bytes | None]]) -> bytes:
    """Assemble PDF indirect objects `(obj_num, dict_bytes, optional_raw_stream_bytes)`."""
    chunks = [b"%PDF-1.7\n"]
    for onum, dbytes, sbytes in objects:
        if sbytes is None:
            chunks.append(f"{onum} 0 obj\n".encode("ascii") + dbytes + b"\nendobj\n")
        else:
            comp = zlib.compress(sbytes)
            hdr = dbytes.rstrip()
            if hdr.endswith(b">>"):
                hdr = hdr[:-2] + f" /Length {len(comp)} /Filter /FlateDecode >>".encode("ascii")
            chunks.append(
                f"{onum} 0 obj\n".encode("ascii") + hdr + b"\nstream\n" + comp + b"\nendstream\nendobj\n"
            )
    chunks.append(b"%%EOF\n")
    return b"".join(chunks)


class TestV040MultipanelAndClinical(unittest.TestCase):
    def test_multipanel_clip_bbox_and_nested_form_xobjects_selfcheck_and_reconcile(self) -> None:
        # Build a 2-panel Springer-style composite PDF:
        # - Object 2: indirect /Resources mapping /ImWestern (Image), /PanelA (Form), /PanelB (Form)
        # - PanelA (linear 0..40, wrapped in W clip + background canvas rect + out-of-clip outlier noise)
        # - PanelB (log10 10^0..10^2, wrapped in 4-segment `m l l l h W* n` clip + nested child Form /DotsB)
        panel_a_ops = "\n".join(
            [
                "q",
                "0 0 200 160 re W S",  # outer frame stroked AND active W clip
                "5 5 190 150 re f",  # wide white background canvas rect -> automatically filtered!
                "999 999 4 4 re f",  # out-of-clip marker -> clipped away!
                "40 20 m 40 100 l S",
                "40 20 m 180 20 l S",
                "36 20 m 40 20 l S BT /F1 8 Tf 1 0 0 1 15 20 Tm (0) Tj ET",
                "36 60 m 40 60 l S BT /F1 8 Tf 1 0 0 1 15 60 Tm (20) Tj ET",
                "36 100 m 40 100 l S BT /F1 8 Tf 1 0 0 1 15 100 Tm (40) Tj ET",
                # Group 1: values [10, 20, 30] -> mean=20 (y_pdf = 20 + 2*v -> 40, 60, 80; bar_h=40, top=60)
                "65 20 24 40 re f",
                "77 40 m 77 80 l S",  # SD = 10 -> +/- 20 pdf units
                "75 38 4 4 re f 75 58 4 4 re f 75 78 4 4 re f",
                # Group 2: values [20, 30, 40] -> mean=30 (y_pdf = 60, 80, 100; bar_h=60, top=80)
                "125 20 24 60 re f",
                "137 60 m 137 100 l S",
                "135 58 4 4 re f 135 78 4 4 re f 135 98 4 4 re f",
                "Q",
            ]
        ).encode("ascii")

        dots_b_ops = "\n".join(
            [
                # Scatter log10 series: [1, 10, 100] -> y_pdf = 20 + 50 * log10(v) -> 20, 70, 120
                "80 18 4 4 re f 80 68 4 4 re f 80 118 4 4 re f",
                # Second log10 series: [10, 10, 100] -> y_pdf = 70, 70, 120
                "140 68 4 4 re f 144 68 4 4 re f 140 118 4 4 re f",
            ]
        ).encode("ascii")

        panel_b_ops = "\n".join(
            [
                "q",
                "0 0 m 200 0 l 200 160 l 0 160 l h W* n",  # 4-segment orthogonal W* clip!
                "40 20 m 40 120 l S",
                "40 20 m 180 20 l S",
                "36 20 m 40 20 l S BT /F1 8 Tf 1 0 0 1 12 20 Tm (10^0) Tj ET",
                "36 70 m 40 70 l S BT /F1 8 Tf 1 0 0 1 12 70 Tm (10^1) Tj ET",
                "36 120 m 40 120 l S BT /F1 8 Tf 1 0 0 1 12 120 Tm (10^2) Tj ET",
                "/DotsB Do",
                "Q",
            ]
        ).encode("ascii")

        page_ops = "\n".join(
            [
                "q 1 0 0 1 10 300 cm /ImWestern Do Q",
                "q 1 0 0 1 20 40 cm /PanelA Do Q",
                "q 1 0 0 1 260 40 cm /PanelB Do Q",
            ]
        ).encode("ascii")

        pdf_mp = _assemble_pdf_objects(
            [
                (1, b"<< /Type /Page /Resources 2 0 R /Contents 3 0 R >>", None),
                (2, b"<< /XObject << /ImWestern 4 0 R /PanelA 5 0 R /PanelB 6 0 R >> >>", None),
                (3, b"<< >>", page_ops),
                (4, b"<< /Subtype /Image /Width 10 /Height 10 >>", b"rawimagebytes"),
                (5, b"<< /Subtype /Form /BBox [0 0 200 160] /Matrix [1 0 0 1 0 0] >>", panel_a_ops),
                (
                    6,
                    b"<< /Subtype /Form /BBox [0 0 200 160] /Matrix [1 0 0 1 0 0] /Resources << /XObject << /DotsB 7 0 R >> >> >>",
                    panel_b_ops,
                ),
                (7, b"<< /Subtype /Form /BBox [0 0 200 160] >>", dots_b_ops),
            ]
        )

        # 1. Self-check succeeds on Panel A (bar+dot+errorbar) while ignoring raster /ImWestern
        sc_res = check_pdf_bar_dot_self_consistency(pdf_mp, filename="fig_multi.pdf")
        self.assertEqual(sc_res["status"], PLOT_STATUS_CONSISTENT)
        self.assertEqual(sc_res["panel_count"], 1)
        self.assertEqual(sc_res["form_xobjects_expanded"], 3)

        # 2. Multi-sheet .xlsx reconciliation across BOTH Panel A (linear) and Panel B (log10)
        wb_mp = _make_xlsx_multi(
            [
                (
                    "Fig2a_Linear",
                    [
                        [("str", "Ctrl_A"), ("str", "Drug_A")],
                        [("num", "10"), ("num", "20")],
                        [("num", "20"), ("num", "30")],
                        [("num", "30"), ("num", "40")],
                    ],
                ),
                (
                    "Fig2b_Log",
                    [
                        [("str", "Low_B"), ("str", "High_B")],
                        [("num", "1"), ("num", "10")],
                        [("num", "10"), ("num", "10")],
                        [("num", "100"), ("num", "100")],
                    ],
                ),
            ]
        )
        rec_mp = reconcile_pdf_plot_with_xlsx_bytes(pdf_mp, wb_mp)
        self.assertEqual(rec_mp["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(rec_mp["panel_count"], 2)
        self.assertEqual(rec_mp["paired_count"], 4)
        self.assertEqual([p["scale"] for p in rec_mp["panels"]], ["linear", "log10"])

        # Corrupt Panel B in multi-panel reconciliation -> PLOT_XLSX_DISCREPANCY
        wb_mp_bad = _make_xlsx_multi(
            [
                ("Fig2a_Linear", [[("str", "Ctrl_A"), ("str", "Drug_A")], [("num", "10"), ("num", "20")], [("num", "20"), ("num", "30")], [("num", "30"), ("num", "40")]]),
                ("Fig2b_Log", [[("str", "Low_B"), ("str", "High_B")], [("num", "1"), ("num", "1")], [("num", "1"), ("num", "1")], [("num", "1"), ("num", "1")]]),
            ]
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_mp, wb_mp_bad)["status"], RECONCILE_STATUS_MISMATCH)

        # Single-panel selection via panel_index=1 against sheet Fig2b_Log
        rec_p1 = reconcile_pdf_plot_with_xlsx_bytes(pdf_mp, wb_mp, sheet_name="Fig2b_Log", panel_index=1)
        self.assertEqual(rec_p1["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(rec_p1["panel_count"], 1)
        self.assertEqual(rec_p1["axis_calibration"]["scale"], "log10")
        with self.assertRaises(ValueError):
            reconcile_pdf_plot_with_xlsx_bytes(pdf_mp, wb_mp, panel_index=5)

        # 3. Unclipped side-by-side 2-panel bar+dot PDF (split by dividing vertical spine!)
        side_ops = "\n".join(
            [
                # Panel 1 at x=40..160 (bars mean=20 & 40)
                "40 10 m 40 110 l S 40 10 m 160 10 l S",
                "60 10 20 20 re f 68 18 4 4 re f 68 28 4 4 re f 68 38 4 4 re f",  # wait: y0=10 -> top=30 (bar_h=20), dots at y=20,30,40 -> dot_hs=[10,20,30], mean=20!
                "110 10 20 40 re f 118 38 4 4 re f 118 48 4 4 re f 118 58 4 4 re f",  # bar_h=40, dot_hs=[30,40,50], mean=40!
                # Panel 2 at x=220..340 (dividing vertical spine at x=220!)
                "220 10 m 220 110 l S 220 10 m 340 10 l S",
                "240 10 20 30 re f 248 28 4 4 re f 248 38 4 4 re f 248 48 4 4 re f",
                "290 10 20 50 re f 298 48 4 4 re f 298 58 4 4 re f 298 68 4 4 re f",
            ]
        ).encode("ascii")
        pdf_side = _assemble_pdf_objects([(1, b"<< >>", side_ops)])
        sc_side = check_pdf_bar_dot_self_consistency(pdf_side)
        self.assertEqual(sc_side["status"], PLOT_STATUS_CONSISTENT)
        self.assertEqual(sc_side["panel_count"], 2)
        self.assertEqual(sc_side["groups_checked"], 4)

        # Corrupt one bar in Panel 2 -> MISMATCH pinpointed to Panel_2::Bar_2
        pdf_side_bad = _assemble_pdf_objects([(1, b"<< >>", side_ops.replace(b"290 10 20 50 re f", b"290 10 20 85 re f"))])
        sc_side_bad = check_pdf_bar_dot_self_consistency(pdf_side_bad)
        self.assertEqual(sc_side_bad["status"], PLOT_STATUS_MISMATCH)
        self.assertEqual(sc_side_bad["mismatches"][0]["label"], "Panel_2::Bar_2")

    def test_form_xobject_depth_8_limit_cycle_and_bezier_artistic_abstention(self) -> None:
        wb = _make_xlsx_multi([("S1", [[("str", "A")], [("num", "10")], [("num", "20")], [("num", "30")]])])
        leaf_ops = (
            b"40 20 m 40 100 l S 40 20 m 140 20 l S "
            b"36 20 m 40 20 l S BT 1 0 0 1 15 20 Tm (0) Tj ET "
            b"36 80 m 40 80 l S BT 1 0 0 1 15 80 Tm (30) Tj ET "
            b"80 20 20 40 re f 88 38 4 4 re f 88 58 4 4 re f 88 78 4 4 re f"
        )

        # 1. Exact depth = 8 chain (Page -> F1 -> F2 -> ... -> F8) -> SUCCEEDS!
        objs_d8: list[tuple[int, bytes, bytes | None]] = [(1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do")]
        for d in range(1, 8):
            objs_d8.append(
                (
                    d + 1,
                    f"<< /Subtype /Form /Matrix [1 0 0 1 0 0] /Resources << /XObject << /F{d + 1} {d + 2} 0 R >> >> >>".encode("ascii"),
                    f"/F{d + 1} Do".encode("ascii"),
                )
            )
        objs_d8.append((9, b"<< /Subtype /Form /Matrix [1 0 0 1 0 0] >>", leaf_ops))
        pdf_d8 = _assemble_pdf_objects(objs_d8)
        res_d8 = reconcile_pdf_plot_with_xlsx_bytes(pdf_d8, wb)
        self.assertEqual(res_d8["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(res_d8["form_xobjects_expanded"], 8)

        # 2. Depth = 9 chain (exceeds <= 8 cap) -> ABSTAINS with INCONCLUSIVE_COMPLEX_VECTOR_TOPOLOGY!
        objs_d9: list[tuple[int, bytes, bytes | None]] = [(1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do")]
        for d in range(1, 9):
            objs_d9.append(
                (
                    d + 1,
                    f"<< /Subtype /Form /Matrix [1 0 0 1 0 0] /Resources << /XObject << /F{d + 1} {d + 2} 0 R >> >> >>".encode("ascii"),
                    f"/F{d + 1} Do".encode("ascii"),
                )
            )
        objs_d9.append((10, b"<< /Subtype /Form >>", leaf_ops))
        pdf_d9 = _assemble_pdf_objects(objs_d9)
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_d9, wb)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_d9)["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)

        # 3. Cyclic Form XObject (/F1 -> /F2 -> /F1) -> ABSTAINS without infinite recursion!
        pdf_cycle = _assemble_pdf_objects(
            [
                (1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do"),
                (2, b"<< /Subtype /Form /Resources << /XObject << /F2 3 0 R >> >> >>", b"/F2 Do"),
                (3, b"<< /Subtype /Form /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do"),
            ]
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_cycle, wb)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)

        # 4. Skewed non-orthogonal Form /Matrix -> ABSTAINS!
        pdf_skew = _assemble_pdf_objects(
            [
                (1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do"),
                (2, b"<< /Subtype /Form /Matrix [0.7 0.7 -0.7 0.7 0 0] >>", leaf_ops),
            ]
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_skew, wb)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)

        # 5. Arbitrary macroscopic Bezier curves (artistic illustration & violin contour) -> 0% false positives!
        pdf_art = _assemble_pdf_objects(
            [(1, b"<< >>", b"20 20 m 80 180 160 10 240 160 c 280 90 300 40 v 260 10 200 20 y S")]
        )
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_art)["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_art, wb)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)

        pdf_violin = _assemble_pdf_objects(
            [(1, b"<< >>", leaf_ops + b" 70 20 m 50 50 50 80 80 100 c 110 80 110 50 70 20 c f")]
        )
        self.assertEqual(check_pdf_bar_dot_self_consistency(pdf_violin)["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_violin, wb)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)

    def test_clinical_verify_ctgov_v2_json_and_tables_all_operators(self) -> None:
        # 1. Unit-level checks on percentage lattice, continuous filter, subgroup closure & scale GRIM
        self.assertEqual(check_percentage_lattice("34.4", 64)["status"], "CONSISTENT")
        self.assertEqual(check_percentage_lattice("35.0", 64)["status"], "PERCENTAGE_LATTICE_MISMATCH")
        self.assertEqual(check_percentage_lattice("12", 8)["status"], "ROUNDING_DEPENDENT")  # 1/8 = 12.5% -> 12 (EVEN) vs 13 (UP)
        self.assertEqual(check_percentage_lattice("12", 8, count_k=1)["status"], "ROUNDING_DEPENDENT")
        self.assertEqual(check_percentage_lattice("50.0", 10, count_k=5)["status"], "CONSISTENT")
        self.assertEqual(check_percentage_lattice("55.0", 10, count_k=5)["status"], "PERCENTAGE_LATTICE_MISMATCH")
        self.assertEqual(check_percentage_lattice("50.0", 10, count_k=12)["status"], "PERCENTAGE_LATTICE_MISMATCH")
        self.assertEqual(check_percentage_lattice("45.2", 500_000)["status"], "UNINFORMATIVE")
        self.assertFalse(check_percentage_lattice("45.2", 500_000)["informative"])
        self.assertEqual(check_percentage_lattice("105.0", 20)["status"], "PERCENTAGE_OUT_OF_RANGE")
        self.assertEqual(check_percentage_lattice("bad", 20)["status"], "INPUT_ERROR")

        self.assertTrue(is_continuous_percentage_measure("Left Ventricular Ejection Fraction (LVEF)", unit="%"))
        self.assertTrue(is_continuous_percentage_measure("Change", param_type="MEAN", unit="%"))
        self.assertFalse(is_continuous_percentage_measure("Objective Response Rate", param_type="NUMBER", unit="%"))

        self.assertTrue(is_composite_multi_item_scale("SF-36 Physical Functioning Score"))
        self.assertTrue(is_composite_multi_item_scale("Prorated 27/30 item cognitive score"))
        self.assertTrue(is_composite_multi_item_scale("12-item domain mean", description="subscale average"))
        self.assertEqual(check_subgroup_closure([54, 46], 100)["status"], "CONSISTENT")
        self.assertEqual(check_subgroup_closure([54, 45], 100)["status"], "SUBGROUP_CLOSURE_MISMATCH")
        self.assertEqual(check_percentage_partition_closure(["33.3", "33.3", "33.3"])["status"], "CONSISTENT")
        self.assertEqual(check_percentage_partition_closure(["50.0", "45.0"])["status"], "SUBGROUP_PCT_SUM_MISMATCH")

        sc_ex = evaluate_clinical_scale_grim("3.43", 20, title="WOMAC Composite Subscale")
        self.assertTrue(sc_ex["exempt"])
        sc_mis = evaluate_clinical_scale_grim("3.45", 10, title="NRS Pain Score (0-10)")
        self.assertFalse(sc_mis["consistent"])
        self.assertIn(2, sc_mis["composite_scale_candidate_k"])

        # 2. Full ClinicalTrials.gov v2 study JSON (consistent study + multi-study bundle)
        ctgov_ok = {
            "protocolSection": {"identificationModule": {"nctId": "NCT09990001"}},
            "resultsSection": {
                "participantFlowModule": {
                    "groups": [
                        {"id": "FG0", "title": "Placebo"},
                        {"id": "FG1", "title": "Active"},
                        {"id": "FG2", "title": "Total"},
                    ],
                    "periods": [
                        {
                            "milestones": [
                                {
                                    "type": "STARTED",
                                    "achievements": [
                                        {"groupId": "FG0", "numSubjects": "64"},
                                        {"groupId": "FG1", "numSubjects": "64"},
                                        {"groupId": "FG2", "numSubjects": "128"},
                                    ],
                                }
                            ]
                        }
                    ],
                },
                "baselineCharacteristicsModule": {
                    "groups": [
                        {"id": "BG0", "title": "Placebo"},
                        {"id": "BG1", "title": "Active"},
                        {"id": "BG2", "title": "Total"},
                    ],
                    "denoms": [
                        {
                            "units": "Participants",
                            "counts": [
                                {"groupId": "BG0", "value": "64"},
                                {"groupId": "BG1", "value": "64"},
                                {"groupId": "BG2", "value": "128"},
                            ],
                        }
                    ],
                    "measures": [
                        {
                            "title": "Sex: Female, Male",
                            "paramType": "COUNT_OF_PARTICIPANTS",
                            "unitOfMeasure": "Participants",
                            "classes": [
                                {
                                    "categories": [
                                        {
                                            "title": "Female",
                                            "measurements": [
                                                {"groupId": "BG0", "value": "34"},
                                                {"groupId": "BG1", "value": "36"},
                                                {"groupId": "BG2", "value": "70"},
                                            ],
                                        },
                                        {
                                            "title": "Male",
                                            "measurements": [
                                                {"groupId": "BG0", "value": "30"},
                                                {"groupId": "BG1", "value": "28"},
                                                {"groupId": "BG2", "value": "58"},
                                            ],
                                        },
                                    ]
                                }
                            ],
                        },
                        {
                            "title": "Baseline HbA1c",
                            "paramType": "MEAN",
                            "dispersionType": "STANDARD_DEVIATION",
                            "unitOfMeasure": "%",
                            "classes": [
                                {
                                    "categories": [
                                        {
                                            "measurements": [
                                                {"groupId": "BG0", "value": "8.13", "spread": "0.92"},
                                                {"groupId": "BG1", "value": "8.07", "spread": "0.88"},
                                            ]
                                        }
                                    ]
                                }
                            ],
                        },
                    ],
                },
                "outcomeMeasuresModule": {
                    "outcomeMeasures": [
                        {
                            "title": "ACR20 Responder Rate",
                            "paramType": "NUMBER",
                            "unitOfMeasure": "percentage of participants",
                            "groups": [{"id": "OG0", "title": "Placebo"}, {"id": "OG1", "title": "Active"}],
                            "denoms": [
                                {"units": "Participants", "counts": [{"groupId": "OG0", "value": "64"}, {"groupId": "OG1", "value": "64"}]}
                            ],
                            "classes": [
                                {
                                    "categories": [
                                        {
                                            "measurements": [
                                                {"groupId": "OG0", "value": "25.0"},  # 16/64
                                                {"groupId": "OG1", "value": "53.1"},  # 34/64 = 53.125%
                                            ]
                                        }
                                    ]
                                }
                            ],
                        },
                        {
                            "title": "NRS Pain Score (0-10 integer)",
                            "paramType": "MEAN",
                            "dispersionType": "STANDARD_DEVIATION",
                            "unitOfMeasure": "scores on a scale",
                            "groups": [{"id": "OG0", "title": "Placebo"}],
                            "denoms": [{"units": "Participants", "counts": [{"groupId": "OG0", "value": "5"}]}],
                            "classes": [{"categories": [{"measurements": [{"groupId": "OG0", "value": "3.00", "spread": "1.58"}]}]}],
                        },
                        {
                            "title": "SF-36 Physical Component Summary Score",
                            "paramType": "MEAN",
                            "dispersionType": "STANDARD_DEVIATION",
                            "unitOfMeasure": "scores on a scale",
                            "groups": [{"id": "OG0", "title": "Placebo"}],
                            "denoms": [{"units": "Participants", "counts": [{"groupId": "OG0", "value": "5"}]}],
                            "classes": [{"categories": [{"measurements": [{"groupId": "OG0", "value": "44.17", "spread": "7.12"}]}]}],
                        },
                    ]
                },
                "adverseEventsModule": {
                    "eventGroups": [
                        {"id": "EG0", "title": "Active", "seriousNumAffected": 3, "seriousNumAtRisk": 64, "otherNumAffected": 11, "otherNumAtRisk": 64}
                    ]
                },
            },
        }
        r_ct = verify_clinical_ctgov_json({"studies": [ctgov_ok]})
        self.assertEqual(r_ct["status"], CLINICAL_STATUS_CONSISTENT)
        self.assertEqual(r_ct["percentage_lattice_consistent"], 2)
        self.assertEqual(r_ct["filtered_continuous_pct_count"], 2)
        self.assertEqual(r_ct["exempt_composite_scale_count"], 1)
        self.assertEqual(r_ct["scale_grim_consistent"], 1)
        self.assertGreaterEqual(r_ct["subgroup_closure_consistent"], 6)

        # Inject discrepancies into CT.gov JSON (bad pct 35.0 on N=64, bad Sex sum, AE > atRisk)
        ctgov_bad = json.loads(json.dumps(ctgov_ok))
        ctgov_bad["resultsSection"]["outcomeMeasuresModule"]["outcomeMeasures"][0]["classes"][0]["categories"][0]["measurements"][0]["value"] = "35.0"
        ctgov_bad["resultsSection"]["baselineCharacteristicsModule"]["measures"][0]["classes"][0]["categories"][0]["measurements"][0]["value"] = "39"
        ctgov_bad["resultsSection"]["adverseEventsModule"]["eventGroups"][0]["seriousNumAffected"] = 70
        r_ct_bad = verify_clinical_ctgov_json([ctgov_bad])
        self.assertEqual(r_ct_bad["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertGreaterEqual(r_ct_bad["discrepancy_count"], 3)

        # 3. Clinical trial Markdown & CSV Table 1 / Outcome summary verification
        md_clin = "\n".join(
            [
                "| Characteristic | Placebo (N=20) | Drug X (N=20) | Total (N=40) |",
                "| :--- | :---: | :---: | :---: |",
                "| Sex, n (%) | | | |",
                "| Female | 11 (55.0%) | 12 (60.0%) | 23 (57.5%) |",
                "| Male | 9 (45.0%) | 8 (40.0%) | 17 (42.5%) |",
                "| Primary Responder (%) | 25.0% | 65.0% | 45.0% |",
                "| Mean LVEF (%), mean ± SD | 58.3 ± 4.1 | 59.1 ± 3.9 | 58.7 ± 4.0 |",
                "| NRS Pain Score, mean (SD) | 3.20 (1.11) | 1.80 (0.95) | 2.50 (1.20) |",
                "| EORTC QLQ-C30 Composite Score, mean ± SD | 68.13 ± 9.20 | 74.29 ± 8.40 | 71.21 ± 8.90 |",
            ]
        )
        r_md = verify_clinical_table_text(md_clin)
        self.assertEqual(r_md["status"], CLINICAL_STATUS_CONSISTENT)
        self.assertEqual(r_md["filtered_continuous_pct_count"], 3)
        self.assertEqual(r_md["exempt_composite_scale_count"], 3)

        md_clin_bad = md_clin.replace("25.0%", "27.0%").replace("9 (45.0%)", "7 (35.0%)").replace("3.20 (1.11)", "3.23 (1.11)")
        r_md_bad = verify_clinical_table_text(md_clin_bad)
        self.assertEqual(r_md_bad["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertGreaterEqual(r_md_bad["discrepancy_count"], 3)

        self.assertEqual(verify_clinical_table_text("ColA\n1\n")["status"], CLINICAL_STATUS_INCONCLUSIVE)
        with self.assertRaises(SourceSecurityError):
            verify_clinical_table_text("a\x00b")
        with self.assertRaises(ValueError):
            verify_clinical_trial_summary()

        # 4. CLI `clinical-verify` (#14) and MCP `verify_clinical_trial_summary` (#13)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            j_path = root / "study.json"
            c_path = root / "table1.csv"
            pdf_p = root / "mp.pdf"
            xlsx_p = root / "mp.xlsx"
            j_path.write_text(json.dumps(ctgov_ok), encoding="utf-8")
            c_path.write_text(
                "Endpoint,ArmA,ArmB\nParticipants,10,10\nSex: Female,60.0%,50.0%\nSex: Male,40.0%,50.0%\n",
                encoding="utf-8",
            )
            pdf_p.write_bytes(
                _assemble_pdf_objects(
                    [
                        (
                            1,
                            b"<< >>",
                            b"40 20 m 40 100 l S 40 20 m 140 20 l S "
                            b"36 20 m 40 20 l S BT 1 0 0 1 15 20 Tm (0) Tj ET "
                            b"36 80 m 40 80 l S BT 1 0 0 1 15 80 Tm (30) Tj ET "
                            b"80 20 20 40 re f 88 38 4 4 re f 88 58 4 4 re f 88 78 4 4 re f",
                        )
                    ]
                )
            )
            xlsx_p.write_bytes(_make_xlsx_multi([("S1", [[("str", "A")], [("num", "10")], [("num", "20")], [("num", "30")]])]))

            self.assertEqual(reconcile_pdf_plot_with_xlsx_files(pdf_p, xlsx_p, panel_index=0)["status"], RECONCILE_STATUS_CONSISTENT)
            self.assertEqual(verify_clinical_trial_summary(j_path)["status"], CLINICAL_STATUS_CONSISTENT)
            self.assertEqual(verify_clinical_trial_summary(c_path)["status"], CLINICAL_STATUS_CONSISTENT)
            self.assertEqual(verify_clinical_trial_summary(ctgov_ok)["status"], CLINICAL_STATUS_CONSISTENT)
            self.assertEqual(verify_clinical_trial_summary(text=json.dumps(ctgov_ok))["status"], CLINICAL_STATUS_CONSISTENT)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(cli_main(["clinical-verify", str(j_path)]), 0)
                self.assertEqual(cli_main(["clinical-verify", "--text", md_clin, "--format", "markdown"]), 0)
                self.assertEqual(cli_main(["clinical-verify"]), 2)
                self.assertEqual(cli_main(["plot-reconcile", str(pdf_p), str(xlsx_p), "--panel-index", "0"]), 0)

            for args_mcp in [
                {"path": str(j_path)},
                {"payload": ctgov_ok},
                {"text": md_clin, "format": "markdown"},
            ]:
                resp = handle_jsonrpc_request(
                    {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "verify_clinical_trial_summary", "arguments": args_mcp}}
                )
                self.assertFalse(resp["result"]["isError"], resp)

            err_mcp = handle_jsonrpc_request(
                {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "verify_clinical_trial_summary", "arguments": {}}}
            )
            self.assertTrue(err_mcp["result"]["isError"])

    def test_oac005_four_calibration_guards_and_clopper_pearson_solver(self) -> None:
        self.assertTrue(is_derived_or_imputed_percentage_endpoint("Week 24 Responder Rate (Multiple Imputation)"))
        self.assertTrue(is_derived_or_imputed_percentage_endpoint("12-Month Progression-Free Survival (Kaplan-Meier)"))
        self.assertTrue(is_derived_or_imputed_percentage_endpoint("Diagnostic PPV and Specificity"))

        lo_46_59, hi_46_59 = clopper_pearson_95_ci(46, 59)
        self.assertAlmostEqual(lo_46_59, 65.27, places=1)
        self.assertAlmostEqual(hi_46_59, 87.71, places=1)
        self.assertEqual(clopper_pearson_95_ci(0, 10)[0], 0.0)
        self.assertEqual(clopper_pearson_95_ci(10, 10)[1], 100.0)
        with self.assertRaises(ValueError):
            clopper_pearson_95_ci(-1, 10)

        cands = solve_clopper_pearson_candidates("78.0", "65.3", "87.7", reported_n=57)
        self.assertTrue(any(c["k"] == 46 and c["n"] == 59 for c in cands))

        ct_nct = {
            "protocolSection": {"identificationModule": {"nctId": "NCT05620823"}},
            "resultsSection": {
                "outcomeMeasuresModule": {
                    "outcomeMeasures": [
                        {
                            "title": "HiSCR50 Response by Visit",
                            "paramType": "NUMBER",
                            "unitOfMeasure": "percentage of participants",
                            "groups": [{"id": "OG0", "title": "Povorcitinib"}],
                            "denoms": [{"units": "Participants", "counts": [{"groupId": "OG0", "value": "100"}]}],
                            "classes": [
                                {
                                    "title": "Week 36",
                                    "denoms": [{"units": "Analyzed", "counts": [{"groupId": "OG0", "value": "59"}]}],
                                    "categories": [
                                        {
                                            "measurements": [
                                                {"groupId": "OG0", "value": "78.0", "lowerLimit": "65.3", "upperLimit": "87.7"}
                                            ]
                                        }
                                    ],
                                },
                                {
                                    "title": "Week 42",
                                    "denoms": [{"units": "Analyzed", "counts": [{"groupId": "OG0", "value": "57"}]}],
                                    "categories": [
                                        {
                                            "measurements": [
                                                {"groupId": "OG0", "value": "78.0", "lowerLimit": "65.3", "upperLimit": "87.7"}
                                            ]
                                        }
                                    ],
                                },
                                {
                                    "title": "Week 52 (Multiple Imputation)",
                                    "denoms": [{"units": "Analyzed", "counts": [{"groupId": "OG0", "value": "57"}]}],
                                    "categories": [{"measurements": [{"groupId": "OG0", "value": "78.4"}]}],
                                },
                            ],
                        }
                    ]
                }
            },
        }
        r_nct = verify_clinical_ctgov_json(ct_nct)
        self.assertEqual(r_nct["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertEqual(r_nct["percentage_lattice_checked"], 2)
        self.assertEqual(r_nct["percentage_lattice_consistent"], 1)
        self.assertEqual(r_nct["exempt_derived_pct_count"], 1)
        self.assertEqual(r_nct["discrepancy_count"], 1)
        self.assertEqual(r_nct["discrepancies"][0]["clopper_pearson_exact_candidates"][0]["k"], 46)
        self.assertEqual(r_nct["discrepancies"][0]["clopper_pearson_exact_candidates"][0]["n"], 59)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1"><c r="A1" t="inlineStr"><is><t>R1</t></is></c><c r="B1"><v>12.1</v></c><c r="C1"><f>1+1</f><v>2</v></c><c r="D1"><v>0.1653</v></c></row>'
                '<row r="2"><c r="A2" t="inlineStr"><is><t>R2</t></is></c><c r="B2"><v>12.3</v></c><c r="C2"><f>2+2</f><v>4</v></c><c r="D2"><v>0.3252</v></c></row>'
                '<row r="3"><c r="A3" t="inlineStr"><is><t>R3</t></is></c><c r="B3"><v>12.6</v></c><c r="C3"><f>3+3</f><v>6</v></c><c r="D3"><v>0.4762</v></c></row>'
                '<row r="4"><c r="A4" t="inlineStr"><is><t>Mean</t></is></c><c r="B4"><v>12.300000000000001</v></c><c r="C4"><v>4.0</v></c><c r="D4"><v>0.3252</v></c></row>'
                '<row r="6"><c r="C6" t="inlineStr"><is><t>Subtable2_Constants</t></is></c></row>'
                '<row r="7"><c r="C7"><v>100</v></c></row>'
                '<row r="8"><c r="C8"><v>200</v></c></row>'
                '<row r="10"><c r="C10"><f>10+10</f><v>20</v></c></row>'
                '<row r="11"><c r="C11"><f>20+20</f><v>40</v></c></row>'
                '<row r="12"><c r="C12"><f>30+30</f><v>60</v></c></row>'
                "</sheetData></worksheet>",
            )
        wb_stack = parse_xlsx_bytes(buf.getvalue(), filename="stacked.xlsx")
        gate_ok = run_post_correction_check([wb_stack])
        self.assertEqual(gate_ok["verdict"], VERDICT_READY)
        self.assertEqual(gate_ok["hardcoded_breaks_count"], 0)
        self.assertEqual(gate_ok["summary_arithmetic_mismatch_count"], 0)

        pzfx_empty_excl = (
            b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00">'
            b"<Table><Title>T1</Title><YColumn><Title>A</Title><Subcolumn>"
            b'<d>1.0</d><d>2.0</d><d>3.0</d><d Excluded="1"></d><d Excluded="1">   </d>'
            b"</Subcolumn></YColumn></Table></GraphPadPrismFile>"
        )
        r_pz_clean = audit_prism_bytes(pzfx_empty_excl, filename="blank_excl.pzfx")
        self.assertEqual(r_pz_clean["status"], PRISM_STATUS_CLEAN)
        self.assertEqual(r_pz_clean["summary"]["excluded_points_total"], 0)

    def test_clinical_and_plot_remaining_branches(self) -> None:
        from truthlens_openaudit.clinical_verify import (
            _extract_group_denoms,
            _parse_pos_int,
            is_discrete_clinical_scale,
        )
        from truthlens_openaudit.plot_selfcheck import _parse_float_tuple, _quantize_clip_tag

        # 1. Helper edge branches in clinical_verify & plot_selfcheck
        self.assertIsNone(_parse_pos_int(True))
        self.assertIsNone(_parse_pos_int("not_digits"))
        self.assertTrue(is_continuous_percentage_measure("Mean score", unit="%", has_spread=True))
        self.assertFalse(is_discrete_clinical_scale("Serum Glucose", unit="mg/dL"))
        self.assertEqual(solve_clopper_pearson_candidates("bad", "10", "20", reported_n=20), [])
        self.assertEqual(check_percentage_partition_closure(["50.0"])["status"], "SKIPPED")
        self.assertEqual(check_percentage_partition_closure(["50.0", "bad"])["status"], "INPUT_ERROR")
        self.assertEqual(
            _extract_group_denoms([{"units": "Cycles", "counts": [{"groupId": "G1", "value": "15"}]}]),
            {"G1": 15},
        )
        self.assertEqual(verify_clinical_ctgov_json("not_a_dict")["status"], CLINICAL_STATUS_INCONCLUSIVE)  # type: ignore[arg-type]

        self.assertIsNone(_quantize_clip_tag((0.0, 0.0, 600.0, 800.0)))
        self.assertEqual(_quantize_clip_tag((10.0, 10.0, 5.0, 5.0)), (10.0, 10.0, 5.0, 5.0))
        self.assertIsNone(_parse_float_tuple(b"1 2", 6))
        self.assertIsNone(_parse_float_tuple(b"a b c d e f", 6))
        self.assertIsNone(_parse_float_tuple(b"nan 0 0 0 0 0", 6))

        # 2. CT.gov JSON mismatch branches: flow arm sum, denom arm sum, count arm sum, pct partition sum, scale GRIM
        ct_edges = {
            "nctId": "NCT07770001",
            "resultsSection": {
                "participantFlowModule": {
                    "groups": [{"id": "F0", "title": "A"}, {"id": "F1", "title": "B"}, {"id": "F2", "title": "Total"}],
                    "periods": [
                        {
                            "milestones": [
                                {
                                    "type": "STARTED",
                                    "achievements": [
                                        {"groupId": "F0", "numSubjects": "10"},
                                        {"groupId": "F1", "numSubjects": "10"},
                                        {"groupId": "F2", "numSubjects": "25"},
                                    ],
                                }
                            ]
                        }
                    ],
                },
                "baselineCharacteristicsModule": {
                    "groups": [{"id": "B0", "title": "A"}, {"id": "B1", "title": "B"}, {"id": "B2", "title": "Total"}],
                    "denoms": [
                        {
                            "units": "Participants",
                            "counts": [
                                {"groupId": "B0", "value": "10"},
                                {"groupId": "B1", "value": "10"},
                                {"groupId": "B2", "value": "22"},
                            ],
                        }
                    ],
                    "measures": [
                        {
                            "title": "Gender",
                            "paramType": "NUMBER",
                            "unitOfMeasure": "%",
                            "classes": [
                                {
                                    "categories": [
                                        {"title": "Female", "measurements": [{"groupId": "B0", "value": "60.0"}, {"groupId": "B1", "value": "50.0"}]},
                                        {"title": "Male", "measurements": [{"groupId": "B0", "value": "40.0"}, {"groupId": "B1", "value": "30.0"}]},
                                    ]
                                }
                            ],
                        },
                        {
                            "title": "Sex Counts",
                            "paramType": "COUNT_OF_PARTICIPANTS",
                            "unitOfMeasure": "Participants",
                            "classes": [
                                {
                                    "categories": [
                                        {
                                            "title": "Female",
                                            "measurements": [
                                                {"groupId": "B0", "value": "6"},
                                                {"groupId": "B1", "value": "5"},
                                                {"groupId": "B2", "value": "14"},
                                            ],
                                        },
                                        {
                                            "title": "Male",
                                            "measurements": [
                                                {"groupId": "B0", "value": "4"},
                                                {"groupId": "B1", "value": "5"},
                                                {"groupId": "B2", "value": "8"},
                                            ],
                                        },
                                    ]
                                }
                            ],
                        },
                        {
                            "title": "mRS Disability Score",
                            "paramType": "MEAN",
                            "dispersionType": "STANDARD_ERROR",
                            "unitOfMeasure": "scores on a scale",
                            "classes": [{"categories": [{"measurements": [{"groupId": "B0", "value": "2.33", "spread": "0.40"}]}]}],
                        },
                    ],
                },
            },
        }
        r_ce = verify_clinical_ctgov_json(ct_edges)
        self.assertEqual(r_ce["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertGreaterEqual(r_ce["discrepancy_count"], 4)

        # 3. Clinical table plain integer demographic counts, plain scalar scale means, derived KM %, & pct sum mismatch
        tsv_tbl = "\n".join(
            [
                "Metric\tArm1\tArm2\tTotal",
                "Randomized\t10\t10\t21",
                "Sex: Female\t6\t5\t12",
                "Sex: Male\t4\t5\t9",
                "Ethnicity: GroupA\t50.0%\t60.0%\t55.0%",
                "Ethnicity: GroupB\t30.0%\t40.0%\t45.0%",
                "12-Month Progression-Free Survival (%)\t72.4%\t81.3%\t76.8%",
                "NRS Pain Score, mean\t3.00\t3.45\t3.20",
                "SF-36 Composite Score, mean\t48.12\t51.34\t49.73",
            ]
        )
        r_tsv = verify_clinical_table_text(tsv_tbl, fmt="tsv")
        self.assertEqual(r_tsv["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertGreaterEqual(r_tsv["exempt_derived_pct_count"], 3)
        self.assertGreaterEqual(r_tsv["exempt_composite_scale_count"], 3)

        # 4. File format wrappers & error branches in verify_clinical_trial_summary + clip clamping in plot_selfcheck
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv_p = root / "clin.tsv"
            md_p = root / "clin.md"
            nul_p = root / "nul.csv"
            badj_p = root / "scalar.json"
            tsv_p.write_text(tsv_tbl, encoding="utf-8")
            md_p.write_text("| Metric | Arm (N=10) |\n|---|---|\n| Responder (%) | 50.0% |\n", encoding="utf-8")
            nul_p.write_bytes(b"A,B\x00\n1,2\n")
            badj_p.write_text("12345", encoding="utf-8")

            self.assertEqual(verify_clinical_trial_summary(tsv_p)["status"], CLINICAL_STATUS_DISCREPANCY)
            self.assertEqual(verify_clinical_trial_summary(md_p)["status"], CLINICAL_STATUS_CONSISTENT)
            with self.assertRaises(SourceSecurityError):
                verify_clinical_trial_summary(nul_p)
            with self.assertRaises(ValueError):
                verify_clinical_trial_summary(badj_p)
            with self.assertRaises(ValueError):
                verify_clinical_trial_summary(text="12345", fmt="json")

        # Bare stream without `1 0 obj` + out-of-clip segments/rects/markers clamped cleanly
        bare_pdf = (
            b"%PDF-1.7\n<< >>\nstream\n"
            b"q 0 0 600 800 re W n 10 10 200 150 re W n "
            b"500 500 20 20 re f 500 10 m 500 90 l S 10 500 m 90 500 l S "
            b"5 50 m 250 50 l S 50 5 m 50 250 l S "
            b"40 20 20 40 re f 48 38 4 4 re f 48 58 4 4 re f 48 78 4 4 re f "
            b"90 20 20 40 re f 98 38 4 4 re f 98 58 4 4 re f 98 78 4 4 re f Q\n"
            b"endstream\n%%EOF\n"
        )
        self.assertEqual(check_pdf_bar_dot_self_consistency(bare_pdf)["status"], PLOT_STATUS_CONSISTENT)

        # 5. Acyclic Form XObject DAG expansion DoS guard (<= 512 expansions) + literal \n / row-label N=500 CLI check
        dag_objs: list[tuple[int, bytes, bytes | None]] = [
            (1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do " * 10),
            (2, b"<< /Subtype /Form /Resources << /XObject << /F2 3 0 R >> >> >>", b"/F2 Do " * 10),
            (3, b"<< /Subtype /Form /Resources << /XObject << /F3 4 0 R >> >> >>", b"/F3 Do " * 10),
            (4, b"<< /Subtype /Form >>", b"40 20 20 40 re f"),
        ]
        dag_pdf = _assemble_pdf_objects(dag_objs)
        dag_res = check_pdf_bar_dot_self_consistency(dag_pdf)
        self.assertEqual(dag_res["status"], PLOT_STATUS_INCONCLUSIVE_COMPLEX)

        inline_esc = "| Benchmark | Score |\\n|---|---|\\n| SWE-Verified (N=500) | 24.5% |"
        esc_res = verify_clinical_trial_summary(text=inline_esc)
        self.assertEqual(esc_res["status"], CLINICAL_STATUS_DISCREPANCY)
        self.assertEqual(esc_res["percentage_lattice_checked"], 1)


if __name__ == "__main__":
    unittest.main()
