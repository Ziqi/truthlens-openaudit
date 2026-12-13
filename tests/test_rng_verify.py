# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic KAT parity, Fourier-Motzkin rounding, FWER false-positive & container tests for `rng_verify`."""

from __future__ import annotations

import io
import json
import math
import random
import tempfile
import unittest
import zipfile
import zlib
from contextlib import redirect_stdout
from pathlib import Path

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.rng_verify import (
    RNG_STATUS_AFFINE_MATCH,
    RNG_STATUS_EXACT_MATCH,
    RNG_STATUS_INCONCLUSIVE_SHORT,
    RNG_STATUS_NO_MATCH,
    RNG_STATUS_SIMULATION_EXEMPT,
    generate_reference_stream,
    verify_numeric_series_prng,
    verify_rng_file,
)


def _build_minimal_xlsx(columns: dict[str, list[str]], sheet_name: str = "Data") -> bytes:
    """Construct a valid minimal OOXML `.xlsx` in memory with pure stdlib `zipfile`."""
    rows_xml: list[str] = []
    col_names = list(columns.keys())
    max_len = max(len(v) for v in columns.values())
    # Row 1 headers (inlineStr)
    hdr_cells = []
    for c_idx, name in enumerate(col_names, start=1):
        col_let = chr(ord("A") + c_idx - 1)
        hdr_cells.append(f'<c r="{col_let}1" t="inlineStr"><is><t>{name}</t></is></c>')
    rows_xml.append(f'<row r="1">{"".join(hdr_cells)}</row>')
    for r_offset in range(max_len):
        r_num = r_offset + 2
        row_cells = []
        for c_idx, name in enumerate(col_names, start=1):
            vals = columns[name]
            if r_offset < len(vals):
                col_let = chr(ord("A") + c_idx - 1)
                row_cells.append(f'<c r="{col_let}{r_num}"><v>{vals[r_offset]}</v></c>')
        rows_xml.append(f'<row r="{r_num}">{"".join(row_cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(rows_xml)}</sheetData></worksheet>"
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    ct_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct_xml)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _build_minimal_vector_pdf(ys: list[float], caption: str = "Figure 1 Athlete VO2") -> bytes:
    """Build a minimal valid `%PDF-1.4` containing a FlateDecode vector polyline and caption text."""
    cmds = [f"BT /F1 10 Tf 50 360 Td ({caption}) Tj ET", "1 w"]
    for idx, y in enumerate(ys):
        x = 60.0 + 18.0 * idx
        op = "m" if idx == 0 else "l"
        cmds.append(f"{x:.3f} {y:.3f} {op}")
    cmds.append("S")
    raw_stream = "\n".join(cmds).encode("latin-1")
    comp = zlib.compress(raw_stream)
    pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 500 400] /Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Length {len(comp)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
        + comp
        + b"\nendstream\nendobj\n%%EOF\n"
    )
    return pdf


class TestRngVerify(unittest.TestCase):
    def test_upstream_c_known_answer_vectors(self) -> None:
        # 1. NumPy RandomState(42).randn(15) KAT (including VO2 = 3.58 + 0.25*z Mean+SD == 3.83113)
        np_randn_42 = generate_reference_stream("numpy_mt19937", "randn", 42, 15)
        expected_np42_prefix = [
            0.4967141530112327,
            -0.13826430117118466,
            0.6476885381006925,
            1.5230298564080254,
            -0.23415337472333597,
            -0.23413695694918055,
        ]
        for got, exp in zip(np_randn_42[:6], expected_np42_prefix, strict=True):
            self.assertAlmostEqual(got, exp, places=14)
        vo2 = [3.58 + 0.25 * v for v in np_randn_42]
        mean_vo2 = sum(vo2) / 15.0
        sd_vo2 = math.sqrt(sum((x - mean_vo2) ** 2 for x in vo2) / 14.0)
        self.assertEqual(round(mean_vo2 + sd_vo2, 5), 3.83113)

        # 2. MATLAB rng(0) / rng('default') -> MT19937(5489) KAT
        mat_def = generate_reference_stream("matlab_mt19937", "rand", 0, 5)
        expected_mat = [
            0.8147236863931789,
            0.9057919370756192,
            0.12698681629350606,
            0.9133758561390194,
            0.6323592462254095,
        ]
        for got, exp in zip(mat_def, expected_mat, strict=True):
            self.assertEqual(got, exp)

        # 3. NumPy default_rng(42).random(3) & default_rng(12345).random(2) PCG64 KATs
        pcg_42 = generate_reference_stream("numpy_pcg64", "random", 42, 3)
        self.assertEqual(
            pcg_42,
            [0.7739560485559633, 0.4388784397520523, 0.8585979199113825],
        )
        pcg_12345 = generate_reference_stream("numpy_pcg64", "random", 12345, 2)
        self.assertEqual(pcg_12345, [0.22733602246716966, 0.31675833970975287])

        # 4. R set.seed(1) & set.seed(42) runif and AS241 rnorm KATs
        r_u1 = generate_reference_stream("r_mt19937", "runif", 1, 3)
        for got, exp in zip(r_u1, [0.26550866, 0.37212390, 0.57285336], strict=True):
            self.assertAlmostEqual(got, exp, places=7)
        r_n42 = generate_reference_stream("r_mt19937", "rnorm", 42, 3)
        for got, exp in zip(r_n42, [1.37095845, -0.56469817, 0.36312841], strict=True):
            self.assertAlmostEqual(got, exp, places=7)

    def test_affine_and_rounded_recovery_plus_decoy_null(self) -> None:
        # Affine scaled & rounded to 3 decimal places: x_i = round(3.58 + 0.25 * z_i, 3), n = 18
        z = generate_reference_stream("numpy_mt19937", "randn", 42, 25)
        # Offset by 5 draws (odd offset tests Marsaglia cached variate alignment!)
        series = [f"{3.58 + 0.25 * v:.3f}" for v in z[5:23]]
        res = verify_numeric_series_prng(series, label="VO2_Athletes")
        self.assertEqual(res["status"], RNG_STATUS_AFFINE_MATCH)
        m = res["match"]
        self.assertEqual(m["engine"], "numpy_mt19937")
        self.assertEqual(m["distribution"], "randn")
        self.assertEqual(m["seed"], 42)
        self.assertEqual(m["draw_offset"], 5)
        self.assertLessEqual(m["sigma_interval"][0], 0.25)
        self.assertGreaterEqual(m["sigma_interval"][1], 0.25)
        self.assertLessEqual(m["mu_interval"][0], 3.58)
        self.assertGreaterEqual(m["mu_interval"][1], 3.58)
        self.assertLess(m["log10_p_fwer"], -12.0)

        # Decoy null falsifier on the exact same series MUST return NO_PRNG_MATCH
        res_decoy = verify_numeric_series_prng(series, label="VO2_Athletes", decoy=True)
        self.assertEqual(res_decoy["status"], RNG_STATUS_NO_MATCH)

    def test_exact_identity_and_simulation_exemption(self) -> None:
        raw_mat = [f"{v:.6f}" for v in generate_reference_stream("matlab_mt19937", "rand", 0, 14)]
        res_exact = verify_numeric_series_prng(raw_mat, label="Spectrum_ColB")
        self.assertEqual(res_exact["status"], RNG_STATUS_EXACT_MATCH)
        self.assertEqual(res_exact["match"]["seed"], 0)

        # Same sequence with legitimate simulation disclosure in header/caption -> SIMULATION_DISCLOSED_EXEMPT
        res_exempt = verify_numeric_series_prng(
            raw_mat,
            label="Monte_Carlo_Synthetic_Control",
            context_text="Table S2: Simulated baseline generated with fixed random seed.",
        )
        self.assertEqual(res_exempt["status"], RNG_STATUS_SIMULATION_EXEMPT)
        # Snake_case labels alone (with empty context_text) MUST also match simulation disclosure
        for lbl in ("Simulated_Control", "Monte_Carlo_Synthetic_Control", "synthetic_y"):
            self.assertEqual(verify_numeric_series_prng(raw_mat, label=lbl)["status"], RNG_STATUS_SIMULATION_EXEMPT)

    def test_negative_controls_zero_false_positives(self) -> None:
        # 1. Voltage step ramp (-80, -75, ..., +10)
        ramp = [str(-80 + 5 * i) for i in range(20)]
        self.assertEqual(verify_numeric_series_prng(ramp)["status"], RNG_STATUS_NO_MATCH)

        # 2. Coarse Likert integers (1..5)
        likert = [str((i * 3) % 5 + 1) for i in range(25)]
        self.assertEqual(verify_numeric_series_prng(likert)["status"], RNG_STATUS_INCONCLUSIVE_SHORT)

        # 3. Short series (n = 7)
        short_s = [f"{v:.6f}" for v in generate_reference_stream("numpy_mt19937", "randn", 42, 7)]
        self.assertEqual(verify_numeric_series_prng(short_s)["status"], RNG_STATUS_INCONCLUSIVE_SHORT)

        # 4. 100 independent non-catalog random biological series (seed = 987654321) -> 0 false alerts
        rng = random.Random(987654321)
        for trial in range(100):
            vals = [f"{12.4 + 1.8 * rng.gauss(0.0, 1.0):.3f}" for _ in range(20)]
            out = verify_numeric_series_prng(vals, label=f"bio_{trial}")
            self.assertEqual(out["status"], RNG_STATUS_NO_MATCH)

    def test_security_nonfinite_and_fwer_validation_guards(self) -> None:
        # 1. Invalid fwer_threshold (NaN, Inf, <=0, >1e-6) and max_offset MUST raise ValueError
        for bad_fwer in (float("nan"), float("inf"), 0.0, -1e-12, 0.5):
            with self.assertRaises(ValueError):
                verify_numeric_series_prng(["1.0"] * 15, fwer_threshold=bad_fwer)
        for bad_off in (-1, 5000, True):
            with self.assertRaises(ValueError):
                verify_numeric_series_prng(["1.0"] * 15, max_offset=bad_off)  # type: ignore[arg-type]

        # 2. Overflowing token "1e400" and boolean token must degrade gracefully without crashing
        ovf = verify_numeric_series_prng(["1.1", "2.2", "1e400"] + ["3.3"] * 12)
        self.assertEqual(ovf["status"], RNG_STATUS_INCONCLUSIVE_SHORT)
        b_res = verify_numeric_series_prng([True] * 15)
        self.assertEqual(b_res["status"], RNG_STATUS_INCONCLUSIVE_SHORT)

        # 3. Simulation regex catches 'rnorm( n)' and 'simulate'
        r_sim = [f"{v:.5f}" for v in generate_reference_stream("r_mt19937", "rnorm", 42, 14)]
        ex = verify_numeric_series_prng(r_sim, label="col", context_text="We simulate draws via rnorm( 14 )")
        self.assertEqual(ex["status"], RNG_STATUS_SIMULATION_EXEMPT)

        # 4. Whole-series suffix check (n = 70): 64 matching draws + incompatible suffix MUST return NO_PRNG_MATCH
        z70 = generate_reference_stream("numpy_mt19937", "randn", 42, 70)
        full70 = [f"{3.58 + 0.25 * v:.4f}" for v in z70]
        self.assertEqual(verify_numeric_series_prng(full70)["status"], RNG_STATUS_AFFINE_MATCH)
        corrupted70 = full70[:64] + ["9.9999", "-4.4444", "8.1234", "0.1111", "7.7777", "-2.2222"]
        self.assertEqual(verify_numeric_series_prng(corrupted70)["status"], RNG_STATUS_NO_MATCH)

        # 5. Extreme finite magnitudes (1e200), underscore literals ("1_0.5"), and negative seeds rejected safely
        big_fin = [f"{1e200 + i * 1e198:.3e}" for i in range(15)]
        self.assertEqual(verify_numeric_series_prng(big_fin)["status"], RNG_STATUS_INCONCLUSIVE_SHORT)
        und = verify_numeric_series_prng(["1_0.5"] * 15)
        self.assertEqual(und["status"], RNG_STATUS_INCONCLUSIVE_SHORT)
        with self.assertRaises(ValueError):
            verify_numeric_series_prng(["1.1"] * 15, seeds=(-5,))

        # 6. Sorted PRNG sequence with n = 75 (> 64) MUST still be detected (P1-1 regression)
        z75_sorted = sorted(generate_reference_stream("numpy_mt19937", "randn", 42, 75))
        s75 = [f"{10.0 + 2.0 * v:.5f}" for v in z75_sorted]
        r_s75 = verify_numeric_series_prng(s75, label="Sorted_Curve")
        self.assertEqual(r_s75["status"], RNG_STATUS_AFFINE_MATCH)
        self.assertTrue(r_s75["match"]["sorted_order_statistics"])

        # 7. Virology "Mock-infected" label MUST NOT trigger false simulation exemption
        raw_un = [f"{v:.5f}" for v in generate_reference_stream("numpy_pcg64", "random", 42, 16)]
        r_mock_inf = verify_numeric_series_prng(raw_un, label="Mock_Infected_Group")
        self.assertEqual(r_mock_inf["status"], RNG_STATUS_EXACT_MATCH)

        # 8. Descending sorted series + sorted decoy null + n=1000 whole-series runtime + symlink rejection
        desc24 = [f"{10.0 + 2.0 * v:.5f}" for v in sorted(generate_reference_stream("numpy_mt19937", "randn", 42, 24), reverse=True)]
        self.assertEqual(verify_numeric_series_prng(desc24)["status"], RNG_STATUS_AFFINE_MATCH)
        self.assertEqual(verify_numeric_series_prng(desc24, decoy=True)["status"], RNG_STATUS_NO_MATCH)
        z1000 = [f"{1.5 + 0.4 * v:.5f}" for v in generate_reference_stream("numpy_pcg64", "random", 42, 1000)]
        self.assertEqual(verify_numeric_series_prng(z1000)["status"], RNG_STATUS_AFFINE_MATCH)
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            real_f = tp / "real.json"
            real_f.write_text("[1,2,3]", encoding="utf-8")
            sym_f = tp / "sym.json"
            sym_f.symlink_to(real_f)
            from truthlens_openaudit.ooxml import SourceSecurityError
            with self.assertRaises(SourceSecurityError):
                verify_rng_file(sym_f)

    def test_xlsx_pdf_cli_and_mcp_end_to_end(self) -> None:
        r_vals = [f"{100.0 - 15.0 * v:.4f}" for v in generate_reference_stream("r_mt19937", "rnorm", 123, 16)]
        clean_vals = [f"{math.sin(0.7 * i) * 10.0 + 50.0:.4f}" for i in range(16)]
        xlsx_bytes = _build_minimal_xlsx({"Control_Clean": clean_vals, "Patient_Measure": r_vals})

        z_curve = generate_reference_stream("numpy_pcg64", "random", 2024, 18)
        pdf_ys = [120.0 + 140.0 * v for v in z_curve]
        pdf_bytes = _build_minimal_vector_pdf(pdf_ys)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            xlsx_p = tdir / "supp.xlsx"
            xlsx_p.write_bytes(xlsx_bytes)
            pdf_p = tdir / "fig1.pdf"
            pdf_p.write_bytes(pdf_bytes)

            r_xlsx = verify_rng_file(xlsx_p)
            self.assertEqual(r_xlsx["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertEqual(r_xlsx["prng_match_no_disclosure_detected_count"], 1)
            self.assertEqual(r_xlsx["matches"][0]["match"]["engine"], "r_mt19937")
            self.assertEqual(r_xlsx["matches"][0]["match"]["seed"], 123)

            r_pdf = verify_rng_file(pdf_p)
            self.assertEqual(r_pdf["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertEqual(r_pdf["matches"][0]["match"]["engine"], "numpy_pcg64")
            self.assertEqual(r_pdf["matches"][0]["match"]["seed"], 2024)

            # CLI check
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["rng-verify", str(xlsx_p)])
            self.assertEqual(rc, 0)
            cli_doc = json.loads(buf.getvalue())
            self.assertEqual(cli_doc["prng_match_no_disclosure_detected_count"], 1)

            # MCP check
            mcp_resp = handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "tools/call",
                    "params": {"name": "verify_rng_sequences", "arguments": {"path": str(pdf_p)}},
                }
            )
            self.assertIsNotNone(mcp_resp)
            assert mcp_resp is not None
            self.assertFalse(mcp_resp["result"]["isError"])
            mcp_doc = json.loads(mcp_resp["result"]["content"][0]["text"])
            self.assertEqual(mcp_doc["status"], RNG_STATUS_AFFINE_MATCH)


if __name__ == "__main__":
    unittest.main()
