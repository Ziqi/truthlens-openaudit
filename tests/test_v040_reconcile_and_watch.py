# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit and branch-coverage tests for v0.4.0-alpha modules: plot_reconcile, watch_ledger, table_reconcile."""

from __future__ import annotations

import contextlib
import io
import json
import math
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import SourceSecurityError
from truthlens_openaudit.plot_reconcile import (
    RECONCILE_STATUS_CONSISTENT,
    RECONCILE_STATUS_INCONCLUSIVE_AXIS,
    RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
    RECONCILE_STATUS_MISMATCH,
    _decompress_flate_stream_32m,
    _ols_fit,
    _optimal_bipartite_assignment,
    _parse_tick_number,
    _unescape_pdf_string,
    calibrate_orthogonal_y_axis,
    extract_pdf_plot_primitives,
    reconcile_pdf_plot_with_xlsx_bytes,
    reconcile_pdf_plot_with_xlsx_files,
    reconcile_plot_groups_with_columns,
)
from truthlens_openaudit.t0_snapshot import _OID_SHA256_BYTES, _der_tlv
from truthlens_openaudit.table_reconcile import (
    TABLE_STATUS_CONSISTENT,
    TABLE_STATUS_DISCREPANCY,
    TABLE_STATUS_NO_OVERLAP,
    TABLE_STATUS_ROUNDING_DEPENDENT,
    check_dual_rounding_interval_pair,
    parse_grid_from_text,
    reconcile_table_files,
    reconcile_table_texts,
)
from truthlens_openaudit.watch_ledger import (
    WATCH_STATUS_IDENTICAL,
    WATCH_STATUS_METADATA_ONLY,
    WATCH_STATUS_REPLACED,
    build_ledger_rfc3161_tsq,
    diff_watch_ledgers,
    init_watch_ledger,
    init_watch_ledger_from_bytes,
    merkle_root_sha256,
    validate_zero_copyright_ledger,
    verify_watch_ledger,
)


def _make_xlsx_bytes(
    sheets: list[tuple[str, list[list[tuple[str, str, int | None]]]]],
    *,
    creator: str = "LabUser",
    modified: str = "2026-12-09T00:00:00Z",
    custom_fmt: str = "0.00",
) -> bytes:
    """Build deterministic minimal OOXML workbook bytes.

    Each cell tuple: (kind: 'str' | 'num', value_str, style_idx_or_None).
    style_idx: 0 -> General, 1 -> custom_fmt, 2 -> built-in 0.00% (numFmtId=10).
    """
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
                for c_i, (kind, v_s, s_idx) in enumerate(row, start=1):
                    if v_s == "":
                        continue
                    col = chr(64 + c_i)
                    s_attr = f' s="{s_idx}"' if s_idx is not None else ""
                    if kind == "str":
                        c_xml.append(f'<c r="{col}{r_i}" t="inlineStr"{s_attr}><is><t>{v_s}</t></is></c>')
                    else:
                        c_xml.append(f'<c r="{col}{r_i}"{s_attr}><v>{v_s}</v></c>')
                r_xml.append(f'<row r="{r_i}">{"".join(c_xml)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{idx}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(r_xml)}</sheetData></worksheet>",
            )
        zf.writestr(
            "docProps/core.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">'
            f"<dc:creator>{creator}</dc:creator><dcterms:modified>{modified}</dcterms:modified></cp:coreProperties>",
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
        zf.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<numFmts count="1"><numFmt numFmtId="164" formatCode="{custom_fmt}"/></numFmts>'
            '<cellXfs count="3">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0"/>'
            '<xf numFmtId="10" fontId="0" fillId="0" borderId="0"/>'
            "</cellXfs></styleSheet>",
        )
    return buf.getvalue()


def _build_calibrated_plot_pdf(
    *,
    groups: list[tuple[float, float | None, list[float], float | None]],
    ticks: list[tuple[float, str]],
    y_pdf_origin: float = 50.0,
    y_pdf_scale: float = 2.0,
    log10_mode: bool = False,
    with_clip: bool = False,
    with_xobject: bool = False,
    use_outer_frame: bool = False,
    flate: bool = True,
) -> bytes:
    """Construct a synthetic single-panel PDF with CTM, orthogonal axes, ticks, text labels, bars, dots & errorbars."""

    def _to_pdf_y(phys_v: float) -> float:
        lv = math.log10(phys_v) if log10_mode else phys_v
        return y_pdf_origin + y_pdf_scale * lv

    ops = ["q", "1 0 0 1 20 10 cm"]
    if with_clip:
        ops.append("0 0 400 400 re W n")
    if with_xobject:
        ops.append("/Fm1 Do")

    y_min_pdf = min(_to_pdf_y(tv) for tv, _ in ticks)
    y_max_pdf = max(_to_pdf_y(tv) for tv, _ in ticks)
    if use_outer_frame:
        ops.append(f"60 {y_min_pdf:.4f} 240 {y_max_pdf - y_min_pdf:.4f} re S")
    else:
        ops.append(f"60 {y_min_pdf:.4f} m 60 {y_max_pdf:.4f} l S")
        ops.append(f"60 {y_min_pdf:.4f} m 300 {y_min_pdf:.4f} l S")

    for tv, t_label in ticks:
        ty = _to_pdf_y(tv)
        ops.append(f"55 {ty:.4f} m 60 {ty:.4f} l S")
        if t_label:
            ops.append(f"BT /F1 9 Tf 1 0 0 1 30 {ty:.4f} Tm ({t_label}) Tj ET")

    for x_mid, bar_val, dot_vals, err_val in groups:
        if bar_val is not None:
            b_top = _to_pdf_y(bar_val)
            ops.append(f"{x_mid - 14.0:.4f} {y_min_pdf:.4f} 28 {b_top - y_min_pdf:.4f} re f")
            if err_val is not None:
                e_hi = _to_pdf_y(bar_val + err_val)
                e_lo = _to_pdf_y(max(1e-6, bar_val - err_val)) if log10_mode else _to_pdf_y(bar_val - err_val)
                ops.append(f"{x_mid:.4f} {e_lo:.4f} m {x_mid:.4f} {e_hi:.4f} l S")
        else:
            if err_val is not None and dot_vals:
                m_v = sum(dot_vals) / len(dot_vals)
                e_hi = _to_pdf_y(m_v + err_val)
                e_lo = _to_pdf_y(m_v - err_val)
                ops.append(f"{x_mid:.4f} {e_lo:.4f} m {x_mid:.4f} {e_hi:.4f} l S")

        for idx, dv in enumerate(dot_vals):
            # Apply realistic horizontal jitter (-3, 0, +3 pt)
            jitter = ((idx % 3) - 1) * 3.0
            dy = _to_pdf_y(dv)
            ops.append(f"{x_mid + jitter - 2.0:.4f} {dy - 2.0:.4f} 4 4 re f")

    ops.append("Q")
    raw_stream = "\n".join(ops).encode("latin-1")
    if flate:
        comp = zlib.compress(raw_stream)
        return (
            b"%PDF-1.7\n1 0 obj\n<< /Length "
            + str(len(comp)).encode("ascii")
            + b" /Filter /FlateDecode >>\nstream\n"
            + comp
            + b"\nendstream\nendobj\n%%EOF\n"
        )
    return (
        b"%PDF-1.7\n1 0 obj\n<< /Length "
        + str(len(raw_stream)).encode("ascii")
        + b" >>\nstream\n"
        + raw_stream
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _build_synthetic_tsr(digest_hex: str) -> bytes:
    alg_id = _der_tlv(0x30, _der_tlv(0x06, _OID_SHA256_BYTES) + _der_tlv(0x05, b""))
    imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, bytes.fromhex(digest_hex)))
    tst_info = _der_tlv(0x30, _der_tlv(0x02, b"\x01") + imprint)
    token = _der_tlv(0x30, _der_tlv(0x04, tst_info))
    status_info = _der_tlv(0x30, _der_tlv(0x02, b"\x00"))
    return _der_tlv(0x30, status_info + token)


class TestV040ReconcileAndWatch(unittest.TestCase):
    def test_plot_reconcile_linear_log10_overplot_and_guards(self) -> None:
        self.assertEqual(_unescape_pdf_string(r"(a\(b\)\\c\n\r\t\x)"), "a(b)\\c\n\r\tx")
        self.assertEqual(_parse_tick_number("10^2"), (100.0, True))
        self.assertEqual(_parse_tick_number("10⁻²"), (0.01, True))
        self.assertEqual(_parse_tick_number("1,250.5"), (1250.5, False))
        self.assertEqual(_parse_tick_number(""), (None, False))
        self.assertEqual(_parse_tick_number("not_a_num"), (None, False))
        self.assertEqual(_ols_fit([5.0, 5.0], [1.0, 2.0])[2], 0.0)
        self.assertEqual(_ols_fit([1.0, 2.0], [3.0, 3.0])[2], 0.0)

        # 1. Linear bar + jittered dots + SEM errorbars with shuffled column order (exact sorted-L1 pairing)
        g_ctrl = [10.0, 14.0, 18.0, 22.0]  # mean=16, sd=5.163978, sem=2.581989
        g_drug = [40.0, 44.0, 48.0, 52.0]  # mean=46, sd=5.163978, sem=2.581989
        sem_v = math.sqrt(80.0 / 3.0) / 2.0
        xlsx_b = _make_xlsx_bytes(
            [
                (
                    "Fig2a",
                    [
                        [("str", "ID", None), ("str", "Drug", None), ("str", "Ctrl", None)],
                        [("num", "1", None), ("num", "52.0", 1), ("num", "18.0", 1)],
                        [("num", "2", None), ("num", "40.0", 1), ("num", "10.0", 1)],
                        [("num", "3", None), ("num", "48.0", 1), ("num", "22.0", 1)],
                        [("num", "4", None), ("num", "44.0", 1), ("num", "14.0", 1)],
                    ],
                )
            ]
        )
        pdf_lin = _build_calibrated_plot_pdf(
            groups=[(110.0, 16.0, g_ctrl, sem_v), (210.0, 46.0, g_drug, sem_v)],
            ticks=[(0.0, "0"), (20.0, "20"), (40.0, "40"), (60.0, "60")],
            use_outer_frame=True,
        )
        res_lin = reconcile_pdf_plot_with_xlsx_bytes(pdf_lin, xlsx_b, sheet_name="Fig2a")
        self.assertEqual(res_lin["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(res_lin["axis_calibration"]["scale"], "linear")
        self.assertEqual(res_lin["paired_count"], 2)
        self.assertTrue(all(k in res_lin for k in ("observed_facts", "mathematical_baseline_tests", "benign_explanations")))
        self.assertEqual(res_lin["paired_groups"][0]["xlsx_header"], "Ctrl")
        self.assertEqual(res_lin["paired_groups"][1]["xlsx_header"], "Drug")

        # 2. Discrepancy when PDF bar/dot shifted away from .xlsx values
        pdf_bad = _build_calibrated_plot_pdf(
            groups=[(110.0, 29.0, [25.0, 28.0, 30.0, 33.0], sem_v), (210.0, 46.0, g_drug, 19.0)],
            ticks=[(0.0, "0"), (20.0, "20"), (40.0, "40"), (60.0, "60")],
        )
        res_bad = reconcile_pdf_plot_with_xlsx_bytes(pdf_bad, xlsx_b, sheet_name="Fig2a")
        self.assertEqual(res_bad["status"], RECONCILE_STATUS_MISMATCH)
        self.assertEqual(res_bad["discrepancy_count"], 2)

        # 3. 10^k Logarithmic y-axis calibration + scatter-only jittered groups (no bars)
        log_a = [1.0, 10.0, 100.0]
        log_b = [10.0, 100.0, 1000.0]
        xlsx_log = _make_xlsx_bytes(
            [
                (
                    "LogSheet",
                    [
                        [("str", "Low", None), ("str", "High", None)],
                        [("num", "1", None), ("num", "10", None)],
                        [("num", "10", None), ("num", "100", None)],
                        [("num", "100", None), ("num", "1000", None)],
                    ],
                )
            ]
        )
        pdf_log = _build_calibrated_plot_pdf(
            groups=[(110.0, None, log_a, None), (220.0, None, log_b, None)],
            ticks=[(1.0, "10^0"), (10.0, "10^1"), (100.0, "10^2"), (1000.0, "10^3")],
            y_pdf_origin=40.0,
            y_pdf_scale=45.0,
            log10_mode=True,
            flate=False,
        )
        res_log = reconcile_pdf_plot_with_xlsx_bytes(pdf_log, xlsx_log)
        self.assertEqual(res_log["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(res_log["axis_calibration"]["scale"], "log10")

        # 4. Exact overplotting compatibility vs omitted outlier discrepancy
        xlsx_over = _make_xlsx_bytes(
            [
                (
                    "S1",
                    [
                        [("str", "A", None)],
                        [("num", "10.0", None)],
                        [("num", "10.0", None)],
                        [("num", "20.0", None)],
                        [("num", "30.0", None)],
                    ],
                )
            ]
        )
        pdf_over = _build_calibrated_plot_pdf(
            groups=[(120.0, 17.5, [10.0, 20.0, 30.0], None)],
            ticks=[(0.0, ""), (20.0, ""), (40.0, "")],
        )
        res_over = reconcile_pdf_plot_with_xlsx_bytes(pdf_over, xlsx_over, y_ticks=[0.0, 20.0, 40.0])
        self.assertEqual(res_over["status"], RECONCILE_STATUS_CONSISTENT)
        self.assertEqual(res_over["paired_groups"][0]["marker_count_note"], "OVERPLOTTING_COMPATIBLE")

        # Endpoint-only y_ticks=[min, max] & mismatched y_ticks count
        res_endp = reconcile_pdf_plot_with_xlsx_bytes(pdf_over, xlsx_over, y_ticks=[0.0, 40.0])
        self.assertEqual(res_endp["status"], RECONCILE_STATUS_CONSISTENT)
        res_bad_yt = reconcile_pdf_plot_with_xlsx_bytes(pdf_over, xlsx_over, y_ticks=[0.0, 10.0, 20.0, 30.0, 40.0])
        self.assertEqual(res_bad_yt["status"], RECONCILE_STATUS_INCONCLUSIVE_AXIS)

        # Omitted outlier & extra marker cases
        xlsx_outlier = _make_xlsx_bytes(
            [("S1", [[("str", "A", None)], [("num", "10.0", None)], [("num", "20.0", None)], [("num", "30.0", None)], [("num", "39.0", None)]])]
        )
        res_omitted = reconcile_pdf_plot_with_xlsx_bytes(pdf_over, xlsx_outlier, y_ticks=[0.0, 20.0, 40.0])
        self.assertEqual(res_omitted["status"], RECONCILE_STATUS_MISMATCH)

        pdf_extra = _build_calibrated_plot_pdf(
            groups=[(120.0, 17.5, [10.0, 15.0, 20.0, 25.0, 30.0], None)],
            ticks=[(0.0, "0"), (20.0, "20"), (40.0, "40")],
        )
        res_extra = reconcile_pdf_plot_with_xlsx_bytes(pdf_extra, xlsx_over)
        self.assertEqual(res_extra["status"], RECONCILE_STATUS_MISMATCH)
        self.assertEqual(res_extra["paired_groups"][0]["marker_count_note"], "EXTRA_MARKERS_IN_PLOT")

        # 5. Rectangular W clip supported vs non-rect Bezier clip, unresolved Form XObject, unlabeled multi-panel, broken axis
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(
                _build_calibrated_plot_pdf(groups=[(110.0, 16.0, g_ctrl, None)], ticks=[(0.0, "0"), (40.0, "40")], with_clip=True),
                xlsx_b,
            )["status"],
            RECONCILE_STATUS_CONSISTENT,
        )
        bez_clip_pdf = (
            b"%PDF-1.7\n1 0 obj << >>\nstream\n"
            b"q 0 0 m 50 180 150 180 200 0 c W n 50 50 m 50 150 l S 50 50 m 160 50 l S Q\n"
            b"endstream\nendobj\n%%EOF\n"
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(bez_clip_pdf, xlsx_b)["status"], RECONCILE_STATUS_INCONCLUSIVE_COMPLEX)
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(
                _build_calibrated_plot_pdf(groups=[(110.0, 16.0, g_ctrl, None)], ticks=[(0.0, "0"), (40.0, "40")], with_xobject=True),
                xlsx_b,
            )["status"],
            RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
        )

        # Multi-panel composite PDF without tick labels -> INCONCLUSIVE_AXIS_CALIBRATION
        mp_ops = (
            b"%PDF-1.7\n1 0 obj << >>\nstream\n"
            b"50 50 m 50 150 l S 50 50 m 160 50 l S 46 50 m 50 50 l S 46 150 m 50 150 l S "
            b"80 50 20 40 re f "
            b"250 50 m 250 150 l S 250 50 m 360 50 l S 246 50 m 250 50 l S 246 150 m 250 150 l S "
            b"280 50 20 60 re f\nendstream\nendobj\n%%EOF\n"
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(mp_ops, xlsx_b)["status"], RECONCILE_STATUS_INCONCLUSIVE_AXIS)

        # Broken axis (equidistant ticks labeled 0, 10, 500) -> INCONCLUSIVE_AXIS_CALIBRATION
        pdf_broken = _build_calibrated_plot_pdf(
            groups=[(110.0, 16.0, g_ctrl, None)],
            ticks=[(0.0, "0"), (20.0, "10"), (40.0, "500")],
        )
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(pdf_broken, xlsx_b)["status"], RECONCILE_STATUS_INCONCLUSIVE_AXIS)

        # Exercise TJ array, Td/TD, Bezier c, closed polygon marker, >14 greedy assignment, and security caps
        poly_pdf = (
            b"%PDF-1.7\n1 0 obj << /Subtype /Image >>\nstream\nignored\nendstream\nendobj\n"
            b"2 0 obj << /Length1 10 >>\nstream\nfont\nendstream\nendobj\n"
            b"3 0 obj << >>\nstream\n"
            b"50 50 m 50 150 l S 50 50 m 180 50 l S 46 50 m 50 50 l S 46 150 m 50 150 l S "
            b"BT 30 50 Td [(0)] TJ 0 100 TD [(10) -10 (0)] TJ ET "
            b"90 80 m 94 80 l 94 84 l 90 84 l f "
            b"90 90 m 92 94 94 94 94 90 c 90 90 l s\nendstream\nendobj\n%%EOF\n"
        )
        p_ext = extract_pdf_plot_primitives(poly_pdf)
        self.assertEqual(len(p_ext["markers"]), 2)
        self.assertEqual(calibrate_orthogonal_y_axis(p_ext)["scale"], "linear")

        with self.assertRaises(SourceSecurityError):
            extract_pdf_plot_primitives(b"NOT_PDF")
        with self.assertRaises(SourceSecurityError):
            _decompress_flate_stream_32m(zlib.compress(b"A" * 2048), limit=256)

        self.assertEqual(len(_optimal_bipartite_assignment([[float(abs(r - c)) for c in range(16)] for r in range(3)])), 3)
        self.assertEqual(len(_optimal_bipartite_assignment([[1.0, 2.0], [2.0, 1.0], [3.0, 3.0]])), 2)
        self.assertEqual(reconcile_plot_groups_with_columns([], [], axis_info={})["status"], RECONCILE_STATUS_INCONCLUSIVE_AXIS)

    def test_watch_ledger_zero_copyright_merkle_and_fast_diff(self) -> None:
        self.assertEqual(len(merkle_root_sha256([])), 64)
        wb_t0 = _make_xlsx_bytes(
            [
                (
                    "Fig1a",
                    [
                        [("str", "Group", None), ("str", "Val1", None), ("str", "Val2", None), ("str", "Val3", None), ("str", "Keep", None), ("str", "Val5", None)],
                        [("str", "WT", None), ("num", "1.25", 1), ("num", "2.50", 1), ("num", "3.75", 1), ("num", "9.00", 1), ("num", "4.10", 1)],
                        [("str", "KO", None), ("num", "1.30", 1), ("num", "2.60", 1), ("num", "3.80", 1), ("num", "9.10", 1), ("num", "4.20", 1)],
                    ],
                ),
                ("UnchangedSheet", [[("str", "X", None)], [("num", "42", None)]]),
            ],
            modified="2026-12-01T00:00:00Z",
        )
        csv_t0 = b"Sample,Dose,Response\nS1,10,0.85\nS2,20,0.92\n"
        tsv_t0 = b"1.0\t2.0\n3.0\t4.0\n"
        pdf_t0 = b"%PDF-1.7\n1 0 obj << /Subtype /Image >> endobj\n%%EOF\n"

        led = init_watch_ledger_from_bytes(
            [("suppl.xlsx", wb_t0), ("cohort.csv", csv_t0), ("matrix.tsv", tsv_t0), ("fig.pdf", pdf_t0), ("empty.csv", b""), ("raw.bin", b"\x01\x02")],
            source_doi="10.1038/test",
        )
        self.assertFalse(led["contains_raw_cell_values"])
        self.assertFalse(led["contains_raw_text_headers"])
        serialized_led = json.dumps(led)
        self.assertNotIn("Val1", serialized_led)
        self.assertNotIn("0.85", serialized_led)
        self.assertNotIn("3.75", serialized_led)

        tsq = build_ledger_rfc3161_tsq(led, nonce_bytes=b"\x01" * 8)
        self.assertGreater(len(tsq), 32)
        led_1_pre = init_watch_ledger_from_bytes([("cohort.csv", csv_t0)])
        tsr = _build_synthetic_tsr(led_1_pre["ledger_merkle_root"])
        led_with_tsr = init_watch_ledger_from_bytes([("cohort.csv", csv_t0)], tsr_bytes=tsr)
        self.assertTrue(led_with_tsr["rfc3161_tsr"]["imprint_matched"])

        # Identical check
        d_same = diff_watch_ledgers(led, led)
        self.assertEqual(d_same["status"], WATCH_STATUS_IDENTICAL)
        self.assertLess(d_same["diff_elapsed_ms"], 50.0)

        # Container repackaged (modified timestamp changed, cell vectors identical!)
        wb_repacked = _make_xlsx_bytes(
            [
                (
                    "Fig1a",
                    [
                        [("str", "Group", None), ("str", "Val1", None), ("str", "Val2", None), ("str", "Val3", None), ("str", "Keep", None), ("str", "Val5", None)],
                        [("str", "WT", None), ("num", "1.25", 1), ("num", "2.50", 1), ("num", "3.75", 1), ("num", "9.00", 1), ("num", "4.10", 1)],
                        [("str", "KO", None), ("num", "1.30", 1), ("num", "2.60", 1), ("num", "3.80", 1), ("num", "9.10", 1), ("num", "4.20", 1)],
                    ],
                ),
                ("UnchangedSheet", [[("str", "X", None)], [("num", "42", None)]]),
            ],
            modified="2026-12-09T12:00:00Z",
        )
        led_repack = init_watch_ledger_from_bytes(
            [("suppl.xlsx", wb_repacked), ("cohort.csv", csv_t0), ("matrix.tsv", tsv_t0), ("fig.pdf", pdf_t0), ("empty.csv", b""), ("raw.bin", b"\x01\x02")]
        )
        d_repack = diff_watch_ledgers(led, led_repack)
        self.assertEqual(d_repack["status"], WATCH_STATUS_METADATA_ONLY)

        # Silent in-place replacement on columns B, C, D and F -> contiguous intervals ["B:D", "F:F"]
        wb_mod = _make_xlsx_bytes(
            [
                (
                    "Fig1a",
                    [
                        [("str", "Group", None), ("str", "Val1", None), ("str", "Val2", None), ("str", "Val3", None), ("str", "Keep", None), ("str", "Val5_Renamed", None)],
                        [("str", "WT", None), ("num", "9.99", 1), ("num", "8.88", 1), ("num", "7.77", 1), ("num", "9.00", 1), ("num", "4.10", 1)],
                        [("str", "KO", None), ("num", "1.30", 1), ("num", "2.60", 1), ("num", "3.80", 1), ("num", "9.10", 1), ("num", "4.20", 1)],
                    ],
                ),
                ("AddedSheet", [[("str", "Z", None)], [("num", "1", None)]]),
            ]
        )
        led_mod = init_watch_ledger_from_bytes(
            [("suppl.xlsx", wb_mod), ("cohort.csv", b"Sample,Dose,Response,NewCol\nS1,10,0.99,1\nS2,20,0.92,2\n"), ("added.tsv", tsv_t0), ("raw.bin", b"\x09\x09")]
        )
        d_mod = diff_watch_ledgers(led, led_mod)
        self.assertEqual(d_mod["status"], WATCH_STATUS_REPLACED)
        self.assertIn("suppl.xlsx::Fig1a!B:D", d_mod["silent_replacement_ranges"])
        self.assertIn("suppl.xlsx::Fig1a!F:F", d_mod["silent_replacement_ranges"])
        self.assertIn("suppl.xlsx::AddedSheet![ADDED_SHEET]", d_mod["silent_replacement_ranges"])
        self.assertIn("suppl.xlsx::UnchangedSheet![REMOVED_SHEET]", d_mod["silent_replacement_ranges"])

        # Zero-copyright tampering rejection
        with self.assertRaises(ValueError):
            validate_zero_copyright_ledger({"contains_raw_cell_values": True, "contains_raw_text_headers": False})
        with self.assertRaises(ValueError):
            validate_zero_copyright_ledger(
                {
                    "contains_raw_cell_values": False,
                    "contains_raw_text_headers": False,
                    "files": [{"sheets": [{"columns": [{"raw_values": [1, 2]}]}]}],
                }
            )
        with self.assertRaises(ValueError):
            init_watch_ledger_from_bytes([])

    def test_table_reconcile_cross_precision_and_transpose(self) -> None:
        # 1. Prompt canonical vector: 78.4 [78.35..78.45] vs 78.38 [78.375..78.385] -> CONSISTENT_WITHIN_ROUNDING_INTERVAL
        c_ok = check_dual_rounding_interval_pair("78.4", "78.38")
        self.assertEqual(c_ok["status"], TABLE_STATUS_CONSISTENT)
        self.assertFalse(c_ok["exact_match"])
        self.assertEqual(c_ok["intersection_interval"], ["78.375", "78.385"])

        # Boundary tie: 78.4 [78.35..78.45] vs 78.5 [78.45..78.55] -> singleton [78.45, 78.45] requires differing rounding rules
        c_tie = check_dual_rounding_interval_pair("78.4", "78.5")
        self.assertEqual(c_tie["status"], TABLE_STATUS_ROUNDING_DEPENDENT)
        self.assertTrue(c_tie["boundary_tie"])
        self.assertEqual(check_dual_rounding_interval_pair("12", "13")["status"], TABLE_STATUS_DISCREPANCY)

        # Strictly disjoint: 78.4 [78.35..78.45] vs 78.31 [78.305..78.315] -> CROSS_TABLE_INTERVAL_DISCREPANCY
        c_bad = check_dual_rounding_interval_pair("78.4", "78.31")
        self.assertEqual(c_bad["status"], TABLE_STATUS_DISCREPANCY)
        self.assertTrue(c_bad["stale_appendix_cell_candidate"])
        self.assertEqual(c_bad["interval_gap"], "0.035")

        # Dispersion `mean ± sd` support & non-numeric skip
        self.assertEqual(check_dual_rounding_interval_pair("78.4 ± 1.2", "78.38 +/- 1.18")["status"], TABLE_STATUS_CONSISTENT)
        self.assertEqual(check_dual_rounding_interval_pair("78.4 ± 1.2", "78.38 +/- 1.45")["status"], TABLE_STATUS_DISCREPANCY)
        self.assertFalse(check_dual_rounding_interval_pair("N/A", "78.4")["comparable"])

        # 2. Markdown Main Table <-> Transposed CSV Appendix Table
        md_main = (
            "| Model | MMLU (%) | HumanEval | GSM8K |\n"
            "| :--- | :---: | :---: | :---: |\n"
            "| **Model-Alpha** | **78.4** | \\textbf{81.1}† | 90.2 |\n"
            "| `Model-Beta` | 72.0 | 65.2 | 84.5 |\n"
        )
        csv_app_transposed = (
            "Benchmark,Model-Alpha,Model-Beta,Model-Gamma\n"
            "MMLU,78.38,72.04,60.12\n"
            "HumanEval,81.10,65.24,50.00\n"
            "GSM8K,90.16,84.50,70.00\n"
        )
        r_trans = reconcile_table_texts(md_main, csv_app_transposed)
        self.assertEqual(r_trans["status"], TABLE_STATUS_CONSISTENT)
        self.assertTrue(r_trans["appendix_transposed"])
        self.assertEqual(r_trans["aligned_numeric_cells"], 6)
        self.assertEqual(r_trans["cross_precision_compatible_count"], 6)

        # Stale appendix cell detection
        csv_app_stale = csv_app_transposed.replace("90.16", "88.92")
        r_stale = reconcile_table_texts(md_main, csv_app_stale)
        self.assertEqual(r_stale["status"], TABLE_STATUS_DISCREPANCY)
        self.assertEqual(r_stale["discrepancy_count"], 1)
        self.assertEqual(r_stale["discrepancies"][0]["row_key"], "Model-Alpha")
        self.assertEqual(r_stale["discrepancies"][0]["col_key"], "GSM8K")

        # No overlap & out-of-range table_index
        self.assertEqual(reconcile_table_texts("A,B\nX,1\n", "C,D\nY,2\n")["status"], TABLE_STATUS_NO_OVERLAP)
        with self.assertRaises(ValueError):
            parse_grid_from_text(md_main, fmt="markdown", table_index=3)

    def test_cli_and_mcp_v040_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            xlsx_p = root / "source.xlsx"
            pdf_p = root / "fig.pdf"
            main_md_p = root / "main.md"
            app_xlsx_p = root / "appendix.xlsx"
            ledger_p = root / "t0_ledger.json"
            tsr_p = root / "stamp.tsr"

            xlsx_p.write_bytes(
                _make_xlsx_bytes(
                    [
                        (
                            "Data",
                            [
                                [("str", "Ctrl", None), ("str", "Treat", None)],
                                [("num", "10", None), ("num", "20", None)],
                                [("num", "12", None), ("num", "22", None)],
                                [("num", "14", None), ("num", "24", None)],
                            ],
                        )
                    ]
                )
            )
            pdf_p.write_bytes(
                _build_calibrated_plot_pdf(
                    groups=[(100.0, 12.0, [10.0, 12.0, 14.0], 2.0), (200.0, 22.0, [20.0, 22.0, 24.0], 2.0)],
                    ticks=[(0.0, "0"), (15.0, "15"), (30.0, "30")],
                )
            )
            main_md_p.write_text("| Arm | Rate |\n|---|---|\n| ArmA | 78.4% |\n", encoding="utf-8")
            # Store 0.7838 with style_idx=2 (built-in 0.00% percentage format -> 78.38!)
            app_xlsx_p.write_bytes(
                _make_xlsx_bytes([("Clinical", [[("str", "Arm", None), ("str", "Rate (%)", None)], [("str", "ArmA", None), ("num", "0.7838", 2)]])])
            )

            # Direct file wrappers
            self.assertEqual(reconcile_pdf_plot_with_xlsx_files(pdf_p, xlsx_p)["status"], RECONCILE_STATUS_CONSISTENT)
            self.assertEqual(reconcile_table_files(main_md_p, app_xlsx_p, appendix_sheet="Clinical")["status"], TABLE_STATUS_CONSISTENT)
            self.assertGreaterEqual(init_watch_ledger(xlsx_p)["file_count"], 1)

            # CLI subcommands: plot-reconcile, watch-ledger init/verify, table-reconcile
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(cli_main(["plot-reconcile", str(pdf_p), str(xlsx_p), "--sheet", "Data"]), 0)
                self.assertEqual(cli_main(["watch-ledger", "init", str(root), "-o", str(ledger_p), "--doi", "10.5281/x"]), 0)
                self.assertEqual(cli_main(["watch-ledger"]), 2)
                self.assertEqual(cli_main(["table-reconcile", str(main_md_p), str(app_xlsx_p), "--appendix-sheet", "Clinical"]), 0)

            led_loaded = json.loads(ledger_p.read_text(encoding="utf-8"))
            tsr_p.write_bytes(_build_synthetic_tsr(led_loaded["ledger_merkle_root"]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_main(["watch-ledger", "verify", str(ledger_p), str(root), "--tsr", str(tsr_p)]), 0)

            ver_fast = verify_watch_ledger(ledger_p, root, tsr_path=tsr_p)
            self.assertEqual(ver_fast["status"], WATCH_STATUS_IDENTICAL)
            self.assertTrue(ver_fast["rfc3161_tsr_verification"]["imprint_matched"])

            # MCP server JSON-RPC 2.0 tests for all 3 new tools + error branches
            for tool_name, targs in [
                ("reconcile_pdf_plot_xlsx", {"pdf_path": str(pdf_p), "xlsx_path": str(xlsx_p), "sheet_name": "Data"}),
                ("watch_ledger", {"action": "init", "targets": [str(xlsx_p)], "source_doi": "10.1/a"}),
                ("watch_ledger", {"action": "verify", "ledger_path": str(ledger_p), "targets": [str(root)]}),
                ("watch_ledger", {"action": "verify", "ledger": led_loaded, "targets": [str(root)]}),
                ("reconcile_tables", {"main_path": str(main_md_p), "appendix_path": str(app_xlsx_p), "appendix_sheet": "Clinical"}),
                ("reconcile_tables", {"main_text": "M,S\nA,78.4\n", "appendix_text": "M\tS\nA\t78.38\n"}),
            ]:
                resp = handle_jsonrpc_request(
                    {"jsonrpc": "2.0", "id": 20, "method": "tools/call", "params": {"name": tool_name, "arguments": targs}}
                )
                self.assertFalse(resp["result"]["isError"], f"MCP {tool_name} failed: {resp}")

            for bad_name, bad_args in [
                ("watch_ledger", {"action": "verify", "targets": [str(xlsx_p)]}),
                ("watch_ledger", {"action": "bad_act", "targets": [str(xlsx_p)]}),
                ("reconcile_tables", {"main_text": "only_one"}),
            ]:
                err_r = handle_jsonrpc_request(
                    {"jsonrpc": "2.0", "id": 21, "method": "tools/call", "params": {"name": bad_name, "arguments": bad_args}}
                )
                self.assertTrue(err_r["result"]["isError"])

    def test_v040_remaining_edge_branches(self) -> None:
        from truthlens_openaudit.plot_reconcile import extract_xlsx_numeric_columns
        from truthlens_openaudit.ooxml import parse_xlsx_bytes
        from truthlens_openaudit.table_reconcile import _transpose_grid, parse_grid_from_xlsx_bytes
        from truthlens_openaudit.watch_ledger import _try_parse_finite_float, fingerprint_artifact_for_ledger

        # 1. table_reconcile edge branches
        self.assertEqual(_transpose_grid([]), [])
        self.assertEqual(parse_grid_from_text("no pipes here", fmt="markdown"), [])
        md_unframed = "```text\n| ignored | block |\n```\nModel | Score\n--- | ---\n\\textbf{\\underline{M1}} | 78.4% ± 1.2%\nM1 | 99.9\n\nSecond | Col\n--- | ---\nA | 1.0\n"
        g_m0 = parse_grid_from_text(md_unframed, fmt="auto", table_index=0)
        self.assertEqual(len(g_m0), 3)
        r_disp_pct = check_dual_rounding_interval_pair("78.4% ± 1.2%", "78.38% ± 1.19%")
        self.assertEqual(r_disp_pct["status"], TABLE_STATUS_CONSISTENT)
        self.assertEqual(reconcile_table_texts("OnlyHeader,B\n", "OnlyHeader,B\n")["status"], TABLE_STATUS_NO_OVERLAP)

        wb_styles = _make_xlsx_bytes(
            [
                (
                    "S1",
                    [
                        [("str", "Model", None), ("str", "", None), ("str", "Score", None)],
                        [("str", "Alpha", None), ("str", "", None), ("num", "78.38", 0)],
                    ],
                )
            ]
        )
        g_xl = parse_grid_from_xlsx_bytes(wb_styles, sheet_name="S1")
        self.assertEqual(g_xl[1][2], "78.38")
        with self.assertRaises(ValueError):
            parse_grid_from_xlsx_bytes(wb_styles, sheet_name="Missing")

        # 2. watch_ledger edge branches
        self.assertIsNone(_try_parse_finite_float("nan"))
        self.assertIsNone(_try_parse_finite_float("inf"))
        fp_lat = fingerprint_artifact_for_ledger(b"ColA,ColB\n\xe9,1.5\n", rel_path="lat.csv")
        self.assertEqual(fp_lat["sheet_count"], 1)
        with self.assertRaises(SourceSecurityError):
            fingerprint_artifact_for_ledger(b"a\x00b", rel_path="nul.csv")

        led_s1 = init_watch_ledger_from_bytes([("old_name.csv", b"A,B,C\n1,2,3\n")])
        led_s2 = init_watch_ledger_from_bytes([("new_name.csv", b"A,B\n1,2\n")])
        d_ren = diff_watch_ledgers(led_s1, led_s2)
        self.assertEqual(d_ren["status"], WATCH_STATUS_REPLACED)
        self.assertIn("old_name.csv -> new_name.csv::table!C:C", d_ren["silent_replacement_ranges"])

        with tempfile.TemporaryDirectory() as td:
            empty_d = Path(td) / "empty"
            empty_d.mkdir()
            with self.assertRaises(ValueError):
                init_watch_ledger(empty_d)
            with self.assertRaises(FileNotFoundError):
                init_watch_ledger(Path(td) / "does_not_exist.xlsx")

        # 3. plot_reconcile edge branches: collinear spine merge, T-bar errorbar, scatter errorbar, 2-pt log10, bad zlib
        wb_parsed = parse_xlsx_bytes(
            _make_xlsx_bytes([("Main", [[("str", "Ctrl", None), ("str", "Alt", None)], [("num", "10", None), ("num", "20", None)], [("num", "20", None), ("num", "30", None)], [("num", "30", None), ("num", "40", None)]])])
        )
        self.assertEqual(len(extract_xlsx_numeric_columns(wb_parsed, columns=["Ctrl"])), 1)
        with self.assertRaises(ValueError):
            extract_xlsx_numeric_columns(wb_parsed, sheet_name="NoSheet")

        # Collinear vertical segments + upper-only T-bar + corrupted Flate stream ignored + scatter errorbar
        bad_flate = b"1 0 obj << /Filter /FlateDecode >>\nstream\nnot_valid_zlib\nendstream\nendobj\n"
        no_axis_pdf = b"%PDF-1.7\n" + bad_flate + b"2 0 obj << >>\nstream\n10 10 5 5 re f\nendstream\nendobj\n%%EOF\n"
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(no_axis_pdf, wb_styles)["status"],
            RECONCILE_STATUS_INCONCLUSIVE_AXIS,
        )
        no_ticks_pdf = b"%PDF-1.7\n1 0 obj << >>\nstream\n50 20 m 50 80 l S 50 78 m 50 140 l S 50 20 m 180 20 l S\nendstream\nendobj\n%%EOF\n"
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(no_ticks_pdf, wb_styles)["status"],
            RECONCILE_STATUS_INCONCLUSIVE_AXIS,
        )
        unlabeled_ticks_pdf = (
            b"%PDF-1.7\n1 0 obj << >>\nstream\n"
            b"50 20 m 50 140 l S 50 20 m 180 20 l S 46 20 m 50 20 l S 46 140 m 50 140 l S\n"
            b"endstream\nendobj\n%%EOF\n"
        )
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(unlabeled_ticks_pdf, wb_styles)["status"],
            RECONCILE_STATUS_INCONCLUSIVE_AXIS,
        )
        # 2-tick log10 (1 .. 1000) + broken 3-tick log10 (10^0, 10^1, 10^9) + scatter with vertical errorbar
        scatter_err_pdf = _build_calibrated_plot_pdf(
            groups=[(110.0, None, [10.0, 20.0, 30.0], 10.0)],
            ticks=[(0.0, "0"), (40.0, "40")],
        )
        wb_sc = _make_xlsx_bytes([("Main", [[("str", "Ctrl", None)], [("num", "10", None)], [("num", "20", None)], [("num", "30", None)]])])
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(scatter_err_pdf, wb_sc)["status"], RECONCILE_STATUS_CONSISTENT)

        log2_pdf = _build_calibrated_plot_pdf(
            groups=[(110.0, None, [1.0, 10.0, 1000.0], None)],
            ticks=[(1.0, "1"), (1000.0, "1000")],
            y_pdf_scale=30.0,
            log10_mode=True,
        )
        wb_l2 = _make_xlsx_bytes([("L", [[("str", "C", None)], [("num", "1", None)], [("num", "10", None)], [("num", "1000", None)]])])
        self.assertEqual(reconcile_pdf_plot_with_xlsx_bytes(log2_pdf, wb_l2)["axis_calibration"]["scale"], "log10")

        broken_log_pdf = (
            b"%PDF-1.7\n1 0 obj << >>\nstream\n"
            b"50 20 m 50 140 l S 50 20 m 160 20 l S "
            b"46 20 m 50 20 l S BT 1 0 0 1 20 20 Tm (10^0) Tj ET "
            b"46 80 m 50 80 l S BT 1 0 0 1 20 80 Tm (10^1) Tj ET "
            b"46 140 m 50 140 l S BT 1 0 0 1 20 140 Tm (10^9) Tj ET\n"
            b"endstream\nendobj\n%%EOF\n"
        )
        self.assertEqual(
            reconcile_pdf_plot_with_xlsx_bytes(broken_log_pdf, wb_l2)["status"],
            RECONCILE_STATUS_INCONCLUSIVE_AXIS,
        )


if __name__ == "__main__":
    unittest.main()
