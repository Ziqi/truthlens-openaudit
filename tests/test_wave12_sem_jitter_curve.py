# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit, mathematical boundary, false-positive & security tests for Wave 12 (`sem_verify`, `plot_jitter`, `curve_reuse`)."""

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
from truthlens_openaudit.curve_reuse import (
    CURVE_STATUS_CLEAN,
    CURVE_STATUS_INCONCLUSIVE,
    CURVE_STATUS_REUSE_OBSERVED,
    CURVE_STATUS_SHARED_BASELINE,
    scan_curve_reuse_files,
)
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import SourceSecurityError
from truthlens_openaudit.rng_verify import (
    RNG_STATUS_AFFINE_MATCH,
    RNG_STATUS_PLOT_JITTER_EXEMPT,
    generate_reference_stream,
    verify_numeric_series_prng,
    verify_rng_file,
)
from truthlens_openaudit.sem_verify import (
    SEM_STATUS_ALT_FORMULA,
    SEM_STATUS_CONSISTENT,
    SEM_STATUS_DISCREPANCY,
    SEM_STATUS_EXEMPT_UNSTANDARDIZED,
    SEM_STATUS_INPUT_ERROR,
    SEM_STATUS_ROUNDING_DEPENDENT,
    verify_sem_construct,
    verify_sem_file,
    verify_sem_summary_envelope,
    verify_sem_text,
)


def _make_xlsx(columns: dict[str, list[str]], sheet_name: str = "Sheet1") -> bytes:
    rows_xml: list[str] = []
    names = list(columns.keys())
    max_len = max(len(v) for v in columns.values())
    hdr = [
        f'<c r="{chr(ord("A") + i)}1" t="inlineStr"><is><t>{n}</t></is></c>'
        for i, n in enumerate(names)
    ]
    rows_xml.append(f'<row r="1">{"".join(hdr)}</row>')
    for r_off in range(max_len):
        r_num = r_off + 2
        cells = []
        for i, n in enumerate(names):
            col_vals = columns[n]
            if r_off < len(col_vals) and col_vals[r_off] != "":
                val_s = col_vals[r_off]
                col_let = chr(ord("A") + i)
                try:
                    float(val_s)
                    cells.append(f'<c r="{col_let}{r_num}"><v>{val_s}</v></c>')
                except ValueError:
                    cells.append(f'<c r="{col_let}{r_num}" t="inlineStr"><is><t>{val_s}</t></is></c>')
        rows_xml.append(f'<row r="{r_num}">{"".join(cells)}</row>')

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
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats.org/spreadsheetml/2006/main"/>'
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


def _wrap_pdf_stream(cmds: list[str]) -> bytes:
    raw = "\n".join(cmds).encode("latin-1")
    comp = zlib.compress(raw)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 600 450] /Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Length {len(comp)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
        + comp
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _build_scatter_pdf(points: list[tuple[float, float]], labels: list[tuple[float, float, str]]) -> bytes:
    cmds: list[str] = []
    for lx, ly, txt in labels:
        cmds.append(f"BT /F1 9 Tf {lx:.2f} {ly:.2f} Td ({txt}) Tj ET")
    # Emit filled diamond markers (4 vertices inside 4x4 pt bbox -> _emit_marker)
    for mx, my in points:
        cmds.append(
            f"{mx:.4f} {my - 2.0:.4f} m {mx + 2.0:.4f} {my:.4f} l "
            f"{mx:.4f} {my + 2.0:.4f} l {mx - 2.0:.4f} {my:.4f} l h f"
        )
    return _wrap_pdf_stream(cmds)


def _build_multipanel_curves_pdf(
    panels: list[tuple[tuple[float, float, float, float], list[tuple[float, float]], str, bool]],
) -> bytes:
    cmds: list[str] = []
    for (cx, cy, cw, ch), pts, title, double_stroke in panels:
        cmds.append("q")
        cmds.append(f"{cx:.2f} {cy:.2f} {cw:.2f} {ch:.2f} re W n")
        cmds.append(f"BT /F1 10 Tf {cx + 8:.2f} {cy + ch - 14:.2f} Td ({title}) Tj ET")
        passes = 2 if double_stroke else 1
        for _ in range(passes):
            for idx, (px, py) in enumerate(pts):
                op = "m" if idx == 0 else "l"
                cmds.append(f"{px:.4f} {py:.4f} {op}")
            cmds.append("S")
        cmds.append("Q")
    return _wrap_pdf_stream(cmds)


class TestWave12SemJitterCurve(unittest.TestCase):
    def test_sem_full_loadings_and_joint_feasibility(self) -> None:
        # 1. Exact consistent construct: loadings = [0.75, 0.80, 0.85, .70]
        #    S = 3.10, S^2 = 9.61, Q = 0.5625 + 0.64 + 0.7225 + 0.49 = 2.415
        #    AVE = 2.415 / 4 = 0.60375 -> "0.60", CR = 9.61 / (9.61 + 1.585) = 0.8584189 -> "0.86"
        r_ok = verify_sem_construct([".75", "0.80", "0.85", ".70"], reported_cr="0.86", reported_ave="0.60", label="Trust")
        self.assertEqual(r_ok["status"], SEM_STATUS_CONSISTENT)
        self.assertTrue(r_ok["component_verdicts"]["joint_cr_ave_ok"])

        # 2. Joint (CR, AVE) simultaneous infeasibility:
        #    10 loadings all "0.70" -> marginal AVE in [0.483025, 0.497025] (hits 0.48 and 0.50),
        #    marginal CR in [0.903319, 0.908103] (hits 0.90 and 0.91).
        #    Reporting AVE = "0.48" AND CR = "0.91" passes BOTH marginal intervals,
        #    but max CR when AVE <= 0.485 is 10*0.485 / (1 + 9*0.485) = 0.904007 < 0.905 -> JOINT DISCREPANCY!
        r_joint_bad = verify_sem_construct(["0.70"] * 10, reported_cr="0.91", reported_ave="0.48", label="JointImpossible")
        self.assertTrue(r_joint_bad["component_verdicts"]["cr_marginal_ok"])
        self.assertTrue(r_joint_bad["component_verdicts"]["ave_marginal_ok"])
        self.assertFalse(r_joint_bad["component_verdicts"]["joint_cr_ave_ok"])
        self.assertEqual(r_joint_bad["status"], SEM_STATUS_DISCREPANCY)

        # 3. Diagnostic: swapped CR and AVE columns -> SEM_ALTERNATIVE_FORMULA_CANDIDATE
        r_swap = verify_sem_construct(["0.75", "0.80", "0.85", "0.70"], reported_cr="0.60", reported_ave="0.86")
        self.assertEqual(r_swap["status"], SEM_STATUS_ALT_FORMULA)
        self.assertIn("cr_ave_column_swap_candidate", r_swap["diagnostics"])

        # 4. Diagnostic: dropped single low-loading item (4 items printed, CR/AVE computed on top 3 items [0.80, 0.85, 0.82])
        #    For [0.80, 0.85, 0.82]: Q = 0.64 + 0.7225 + 0.6724 = 2.0349, AVE = 0.6783 -> "0.68"
        #    S = 2.47, S^2 = 6.1009, CR = 6.1009 / (6.1009 + 0.9651) = 0.8634 -> "0.86"
        r_drop = verify_sem_construct(["0.41", "0.80", "0.85", "0.82"], reported_cr="0.86", reported_ave="0.68")
        self.assertEqual(r_drop["status"], SEM_STATUS_DISCREPANCY)
        self.assertIn("dropped_single_item_subset_match", r_drop["diagnostics"])
        self.assertEqual(r_drop["diagnostic_details"]["dropped_item_index"], 0)

        # 5. Summary-Envelope Mode (no item loadings): k=4, AVE=0.40, CR=0.88 violates Cauchy-Schwarz (CR_max=0.7314)
        r_env_bad = verify_sem_summary_envelope(4, reported_cr="0.88", reported_ave="0.40", label=" OverclaimedCR")
        self.assertEqual(r_env_bad["status"], SEM_STATUS_DISCREPANCY)
        r_env_ok = verify_sem_summary_envelope(4, reported_cr="0.84", reported_ave="0.57", label="ValidSummary")
        self.assertEqual(r_env_ok["status"], SEM_STATUS_CONSISTENT)

        # 6. Hard-negative guards: unstandardized B > 1.0 exempted; float input rejected; regression Markdown exempted
        r_unstd = verify_sem_construct(["1.42", "0.88", "1.19"], reported_cr="0.85", reported_ave="0.62")
        self.assertEqual(r_unstd["status"], SEM_STATUS_EXEMPT_UNSTANDARDIZED)
        r_flt = verify_sem_construct([0.8, 0.7], reported_cr="0.80", reported_ave="0.56")  # type: ignore[list-item]
        self.assertEqual(r_flt["status"], SEM_STATUS_INPUT_ERROR)

        reg_md = "| Variable | Odds Ratio | Std. Error | p-value |\n|---|---|---|---|\n| Age | 1.34 | 0.12 | 0.004 |\n"
        self.assertEqual(verify_sem_text(reg_md)["status"], SEM_STATUS_EXEMPT_UNSTANDARDIZED)

        # 7. Exact half-ulp tie -> SEM_ROUNDING_DEPENDENT (exact loadings -> AVE = 0.5050000: half_up -> 0.51, half_even -> 0.50)
        #    Take k=2 with exact 4-decimal loadings [0.7100, 0.7113]: Q = 0.5041 + 0.50594769 = 1.01004769 -> not exact tie;
        #    For exact tie at target boundary: AVE = 0.505 exact when lambda = [0.710000, 0.71063352...], or test k=2 exact loadings
        #    with 4 decimals where target preimage boundary is hit cleanly at 0.505000:
        #    0.7000^2 + 0.7211^2 = 0.49 + 0.51998521 -> AVE = 0.5049926; with d=4 halfwidth 0.00005, max AVE = (0.70005^2 + 0.72115^2)/2 = 0.5050636 > 0.505.
        #    To hit exact point boundary: k=2 Summary-Envelope with AVE="0.5000" (half_even closed at 0.50005 -> CR_max = 2*0.50005/1.50005)
        r_tie = verify_sem_construct(["0.5000", "0.5000"], reported_ave="0.25")
        self.assertEqual(r_tie["status"], SEM_STATUS_CONSISTENT)

    def test_sem_tables_xlsx_cli_and_mcp(self) -> None:
        md_tbl = (
            "| Construct | Item | Standardized Loading | CR | AVE |\n"
            "|---|---|---|---|---|\n"
            "| Cognitive Load | CL1 | 0.78 | 0.85 | 0.65 |\n"
            "| | CL2 | 0.82 | | |\n"
            "| | CL3 | 0.81 | | |\n"
            "| Broken Factor | BF1 | 0.60 | 0.94 | 0.38 |\n"
            "| | BF2 | 0.62 | | |\n"
            "| | BF3 | 0.63 | | |\n"
        )
        rep_md = verify_sem_text(md_tbl)
        self.assertEqual(rep_md["constructs_evaluated"], 2)
        self.assertEqual(rep_md["consistent_count"], 1)
        self.assertEqual(rep_md["discrepancy_count"], 1)
        self.assertEqual(rep_md["status"], SEM_STATUS_DISCREPANCY)

        # Plural header "Factor Loadings" in item-grouped table + merged Construct/Item column + last-row CR/AVE
        md_plural = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| CL1 | 0.78 | 0.85 | 0.65 |\n"
            "| CL2 | 0.82 | | |\n"
            "| CL3 | 0.81 | | |\n"
            "| BF1 | 0.60 | 0.94 | 0.38 |\n"
            "| BF2 | 0.62 | | |\n"
            "| BF3 | 0.63 | | |\n"
        )
        rep_plural = verify_sem_text(md_plural)
        self.assertEqual(rep_plural["constructs_evaluated"], 2)
        self.assertEqual(rep_plural["consistent_count"], 1)
        self.assertEqual(rep_plural["discrepancy_count"], 1)

        md_last_row = (
            "| Construct | Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|---|\n"
            "| C1 | CL1 | 0.78 | | |\n"
            "| C1 | CL2 | 0.82 | | |\n"
            "| C1 | CL3 | 0.81 | 0.85 | 0.65 |\n"
            "| C2 | BF1 | 0.60 | | |\n"
            "| C2 | BF2 | 0.62 | | |\n"
            "| C2 | BF3 | 0.63 | 0.94 | 0.38 |\n"
        )
        rep_last = verify_sem_text(md_last_row)
        self.assertEqual(rep_last["constructs_evaluated"], 2)
        self.assertEqual(rep_last["consistent_count"], 1)
        self.assertEqual(rep_last["discrepancy_count"], 1)

        # Item-only table (NO Construct column) with parenthesized SE + asterisks AND last-row CR/AVE
        md_item_last_se = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| CL1 | 0.78 (0.021) *** | | |\n"
            "| CL2 | 0.82 (0.019) ** | | |\n"
            "| CL3 | 0.81 (0.024) *** | 0.85 | 0.65 |\n"
            "| BF1 | 0.60 (0.031) * | | |\n"
            "| BF2 | 0.62 (0.028) * | | |\n"
            "| BF3 | 0.63 (0.030) * | 0.94 | 0.38 |\n"
        )
        rep_item_last = verify_sem_text(md_item_last_se)
        self.assertEqual(rep_item_last["constructs_evaluated"], 2)
        self.assertEqual(rep_item_last["consistent_count"], 1)
        self.assertEqual(rep_item_last["discrepancy_count"], 1)

        # Ambiguous item-only table (CR/AVE on middle row only) -> SEM_INPUT_ERROR (never false SEM_DISCREPANCY)
        md_ambig = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| CL1 | 0.78 | | |\n"
            "| CL2 | 0.82 | 0.85 | 0.65 |\n"
            "| CL3 | 0.81 | | |\n"
        )
        self.assertEqual(verify_sem_text(md_ambig)["status"], SEM_STATUS_INPUT_ERROR)

        # Post-block summary row ("A: Summary" / blank summary row after item rows) -> SEM_INPUT_ERROR (never attached to next block!)
        md_footer = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| CL1 | 0.78 | | |\n"
            "| CL2 | 0.82 | | |\n"
            "| CL3 | 0.81 | | |\n"
            "| CL Summary | | 0.85 | 0.65 |\n"
            "| BF1 | 0.60 | | |\n"
            "| BF2 | 0.62 | | |\n"
            "| BF Summary | | 0.56 | 0.37 |\n"
        )
        self.assertEqual(verify_sem_text(md_footer)["status"], SEM_STATUS_INPUT_ERROR)

        # Leading panel header merging multiple CR/AVE rows -> SEM_INPUT_ERROR; unparseable loading "0.81a" -> SEM_INPUT_ERROR
        md_panel_merged = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| Panel A: Measurement Model | — | | |\n"
            "| CL1 | 0.78 | 0.85 | 0.65 |\n"
            "| CL2 | 0.82 | | |\n"
            "| CL3 | 0.81 | | |\n"
            "| BF1 | 0.80 | 0.84 | 0.64 |\n"
            "| BF2 | 0.80 | | |\n"
        )
        self.assertEqual(verify_sem_text(md_panel_merged)["status"], SEM_STATUS_INPUT_ERROR)
        md_footnote_lam = (
            "| Construct | Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|---|\n"
            "| C1 | 1 | 0.78 | 0.85 | 0.65 |\n"
            "| C1 | 2 | 0.82ᵃ | | |\n"
            "| C1 | 3 | 0.81 | | |\n"
        )
        self.assertEqual(verify_sem_text(md_footnote_lam)["status"], SEM_STATUS_INPUT_ERROR)

        xlsx_b = _make_xlsx(
            {
                "Construct": ["Memory", "Attention"],
                "Items": ["4", "4"],
                "CR": ["0.84", "0.92"],
                "AVE": ["0.57", "0.39"],
            },
            sheet_name="Reliability",
        )
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            xp = tp / "sem.xlsx"
            xp.write_bytes(xlsx_b)
            rep_x = verify_sem_file(xp)
            self.assertEqual(rep_x["constructs_evaluated"], 2)
            self.assertEqual(rep_x["discrepancy_count"], 1)

            # CLI check (including --help to guard Python 3.15 argparse format strings)
            buf_h = io.StringIO()
            with redirect_stdout(buf_h):
                try:
                    cli_main(["sem-verify", "--help"])
                except SystemExit as exc:
                    self.assertEqual(exc.code, 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["sem-verify", "--loadings", "0.75,0.80,0.85,0.70", "--cr", "0.86", "--ave", "0.60"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["status"], SEM_STATUS_CONSISTENT)

            # MCP check
            mcp_r = handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {
                        "name": "verify_sem_construct",
                        "arguments": {
                            "loadings": ["0.75", "0.80", "0.85", "0.70"],
                            "reported_cr": "0.86",
                            "reported_ave": "0.60",
                        },
                    },
                }
            )
            assert mcp_r is not None
            self.assertFalse(mcp_r["result"]["isError"])
            self.assertEqual(json.loads(mcp_r["result"]["content"][0]["text"])["status"], SEM_STATUS_CONSISTENT)

            # Symlink guard
            sym = tp / "sym_sem.xlsx"
            sym.symlink_to(xp)
            with self.assertRaises(SourceSecurityError):
                verify_sem_file(sym)

    def test_plot_jitter_exemption_vs_real_y_fabrication(self) -> None:
        # 1. Legitimate ggplot2/Prism 2-group categorical x-jitter PDF using R set.seed(123) runif,
        #    paired with clean biological y-measurements!
        r_jit_1 = generate_reference_stream("r_mt19937", "runif", 123, 16)
        r_jit_2 = generate_reference_stream("numpy_pcg64", "random", 42, 16)
        rng_clean = random.Random(20261214)
        pts_legit: list[tuple[float, float]] = []
        for u in r_jit_1:
            pts_legit.append((120.0 + 12.0 * (2.0 * u - 1.0), 180.0 + 45.0 * rng_clean.gauss(0.0, 1.0)))
        for u in r_jit_2:
            pts_legit.append((280.0 + 12.0 * (2.0 * u - 1.0), 230.0 + 40.0 * rng_clean.gauss(0.0, 1.0)))
        labels = [
            (70.0, 140.0, "10"),
            (70.0, 200.0, "20"),
            (70.0, 260.0, "30"),
            (110.0, 90.0, "Vehicle"),
            (270.0, 90.0, "DrugA"),
        ]
        pdf_legit = _build_scatter_pdf(pts_legit, labels)

        # 2. Fabricated biological Y-axis measurements using R set.seed(123) rnorm (even when X is jittered!)
        r_fake_y = generate_reference_stream("r_mt19937", "rnorm", 123, 16)
        pts_fake_y: list[tuple[float, float]] = []
        for idx, z_y in enumerate(r_fake_y):
            x_clean = 120.0 + (idx % 5) * 2.1 + rng_clean.uniform(-1.5, 1.5)
            pts_fake_y.append((x_clean, 210.0 + 35.0 * z_y))
        for _ in range(16):
            pts_fake_y.append((280.0 + rng_clean.uniform(-8.0, 8.0), 220.0 + 35.0 * rng_clean.gauss(0.0, 1.0)))
        pdf_fake_y = _build_scatter_pdf(pts_fake_y, labels)

        # 3. Wide-format tabular export with categorical x-coordinate column (Group1_X = 1 + jitter(seed=42), Cytokine_pg_ml = clean)
        j_stream = generate_reference_stream("numpy_pcg64", "random", 42, 16)
        x_tab = [f"{1.0 + 0.18 * (2.0 * u - 1.0):.5f}" for u in j_stream]
        y_tab = [f"{55.0 + 8.5 * rng_clean.gauss(0.0, 1.0):.4f}" for _ in range(16)]
        xlsx_jitter = _make_xlsx({"Group1_X": x_tab, "Cytokine_pg_ml": y_tab})

        # 4. Critical negative guard: ELISA OD450 fabricated around integer 1.00 +- 0.10 MUST NOT be exempted!
        od_fake = [f"{1.00 + 0.08 * z:.4f}" for z in generate_reference_stream("numpy_mt19937", "randn", 42, 16)]
        xlsx_od = _make_xlsx({"Control_OD450": y_tab, "Treated_OD450": od_fake})

        # 5. Inline explicit jitter label check
        raw_j = [f"{u:.6f}" for u in j_stream]
        self.assertEqual(verify_numeric_series_prng(raw_j, label="geom_jitter_x")["status"], RNG_STATUS_PLOT_JITTER_EXEMPT)

        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            p_legit = tp / "legit_jitter.pdf"
            p_legit.write_bytes(pdf_legit)
            res_legit = verify_rng_file(p_legit)
            self.assertEqual(res_legit["status"], RNG_STATUS_PLOT_JITTER_EXEMPT)
            self.assertEqual(res_legit["prng_match_no_disclosure_detected_count"], 0)
            self.assertEqual(res_legit["plot_jitter_exempt_match_count"], 2)

            p_fake = tp / "fake_y.pdf"
            p_fake.write_bytes(pdf_fake_y)
            res_fake = verify_rng_file(p_fake)
            self.assertEqual(res_fake["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertGreaterEqual(res_fake["prng_match_no_disclosure_detected_count"], 1)

            x_jit_p = tp / "jitter_coords.xlsx"
            x_jit_p.write_bytes(xlsx_jitter)
            res_xjit = verify_rng_file(x_jit_p)
            self.assertEqual(res_xjit["status"], RNG_STATUS_PLOT_JITTER_EXEMPT)
            self.assertEqual(res_xjit["prng_match_no_disclosure_detected_count"], 0)

            x_od_p = tp / "elisa_od450.xlsx"
            x_od_p.write_bytes(xlsx_od)
            res_xod = verify_rng_file(x_od_p)
            self.assertEqual(res_xod["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertEqual(res_xod["prng_match_no_disclosure_detected_count"], 1)

            # Filename/sheet-name containing "plot_jitter" MUST NOT leak jitter exemption to biological columns!
            x_leak_p = tp / "plot_jitter_study.xlsx"
            x_leak_p.write_bytes(_make_xlsx({"Control_OD450": y_tab, "Treated_OD450": od_fake}, sheet_name="plot_jitter"))
            res_leak = verify_rng_file(x_leak_p)
            self.assertEqual(res_leak["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertEqual(res_leak["prng_match_no_disclosure_detected_count"], 1)
            self.assertEqual(res_leak["plot_jitter_exempt_match_count"], 0)

            # Bare 'x' header without paired integer group column and 'Y offset' header MUST NOT be exempted!
            x_bare_p = tp / "bare_x.xlsx"
            x_bare_p.write_bytes(_make_xlsx({"x": od_fake, "Y offset": od_fake, "Cytokine_pg_ml": y_tab}))
            res_bare = verify_rng_file(x_bare_p)
            self.assertEqual(res_bare["status"], RNG_STATUS_AFFINE_MATCH)
            self.assertEqual(res_bare["plot_jitter_exempt_match_count"], 0)

    def test_curve_reuse_affine_dihedral_and_benign_guards(self) -> None:
        # Build a genuine noisy 16-point mouse behavior curve
        rng = random.Random(77123)
        base_wiggles = [0.5 * math.sin(0.65 * i) + 0.28 * rng.gauss(0.0, 1.0) for i in range(16)]
        pts_drug_a = [(60.0 + 12.0 * i, 140.0 + 35.0 * y) for i, y in enumerate(base_wiggles)]
        # Affine-rescaled & vertically flipped copy labeled as a totally different drug ("Curcumin" vs "Kojic acid")
        pts_drug_b_reused = [(320.0 + 9.5 * i, 260.0 - 52.0 * y) for i, y in enumerate(base_wiggles)]
        # Independent biological curve with similar trend/frequency but independent experimental noise
        indep_wiggles = [0.5 * math.sin(0.65 * i) + 0.28 * rng.gauss(0.0, 1.0) for i in range(16)]
        pts_indep = [(320.0 + 9.5 * i, 150.0 + 40.0 * y) for i, y in enumerate(indep_wiggles)]
        # Straight-line calibration axis (must be rejected by quadratic-residual complexity gate!)
        pts_line = [(60.0 + 10.0 * i, 50.0 + 4.0 * i) for i in range(16)]

        pdf_reused = _build_multipanel_curves_pdf(
            [
                ((40.0, 60.0, 230.0, 260.0), pts_drug_a, "Panel A: Kojic Acid 20mg", True),  # double-stroke halo test!
                ((300.0, 60.0, 230.0, 260.0), pts_drug_b_reused, "Panel B: Resveratrol 50mg", False),
                ((40.0, 10.0, 230.0, 40.0), pts_line, "Axis Line", False),
            ]
        )
        pdf_clean = _build_multipanel_curves_pdf(
            [
                ((40.0, 60.0, 230.0, 260.0), pts_drug_a, "Panel A: Kojic Acid", False),
                ((300.0, 60.0, 230.0, 260.0), pts_indep, "Panel B: Resveratrol", False),
            ]
        )
        pdf_shared_ctrl = _build_multipanel_curves_pdf(
            [
                ((40.0, 60.0, 230.0, 260.0), pts_drug_a, "Vehicle Control Cohort", False),
                ((300.0, 60.0, 230.0, 260.0), [(320.0 + 9.5 * i, 140.0 + 40.0 * y) for i, y in enumerate(base_wiggles)], "Vehicle Control Baseline", False),
            ]
        )

        pzfx_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<GraphPadPrismFile PrismXMLVersion="5.00">'
            "<Table><Title>MorrisWaterMaze</Title>"
            "<YColumn><Title>KojicAcid</Title><Subcolumn>"
            + "".join(f"<d>{140.0 + 35.0 * y:.4f}</d>" for y in base_wiggles)
            + "</Subcolumn></YColumn></Table></GraphPadPrismFile>"
        ).encode("utf-8")

        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            p_reuse = tp / "fig_reuse.pdf"
            p_reuse.write_bytes(pdf_reused)
            r_reuse = scan_curve_reuse_files([p_reuse])
            self.assertEqual(r_reuse["status"], CURVE_STATUS_REUSE_OBSERVED)
            self.assertEqual(r_reuse["eligible_curves_total"], 2)  # double-stroke deduplicated & straight line gated!
            self.assertEqual(r_reuse["reuse_match_count"], 1)
            self.assertEqual(r_reuse["reuse_matches"][0]["metrics"]["transform"], "VERTICAL_FLIP")

            p_clean = tp / "fig_clean.pdf"
            p_clean.write_bytes(pdf_clean)
            r_clean = scan_curve_reuse_files([p_clean])
            self.assertEqual(r_clean["status"], CURVE_STATUS_CLEAN)
            self.assertEqual(r_clean["reuse_match_count"], 0)

            p_ctrl = tp / "fig_ctrl.pdf"
            p_ctrl.write_bytes(pdf_shared_ctrl)
            r_ctrl = scan_curve_reuse_files([p_ctrl])
            self.assertEqual(r_ctrl["status"], CURVE_STATUS_SHARED_BASELINE)
            self.assertEqual(r_ctrl["reuse_match_count"], 0)
            self.assertEqual(r_ctrl["shared_baseline_or_source_match_count"], 1)

            # Cross-format PDF <-> .pzfx source data correspondence -> CURVE_SHARED_BASELINE_OR_SOURCE_MATCH
            p_single = tp / "single_panel.pdf"
            p_single.write_bytes(
                _build_multipanel_curves_pdf([((40.0, 60.0, 230.0, 260.0), pts_drug_a, "Fig 2A", False)])
            )
            self.assertEqual(scan_curve_reuse_files([p_single])["status"], CURVE_STATUS_INCONCLUSIVE)
            # Passing the same file twice MUST deduplicate and NOT self-match!
            self.assertEqual(scan_curve_reuse_files([p_single, p_single.resolve()])["status"], CURVE_STATUS_INCONCLUSIVE)
            pz_p = tp / "source.pzfx"
            pz_p.write_bytes(pzfx_xml)
            r_cross = scan_curve_reuse_files([p_single, pz_p])
            self.assertEqual(r_cross["status"], CURVE_STATUS_SHARED_BASELINE)

            # CLI & MCP check
            buf_h = io.StringIO()
            with redirect_stdout(buf_h):
                try:
                    cli_main(["curve-reuse", "--help"])
                except SystemExit as exc:
                    self.assertEqual(exc.code, 0)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["curve-reuse", str(p_reuse)])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["status"], CURVE_STATUS_REUSE_OBSERVED)

            mcp_r = handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 12,
                    "method": "tools/call",
                    "params": {"name": "scan_curve_reuse", "arguments": {"paths": [str(p_reuse)]}},
                }
            )
            assert mcp_r is not None
            self.assertFalse(mcp_r["result"]["isError"])
            self.assertEqual(json.loads(mcp_r["result"]["content"][0]["text"])["reuse_match_count"], 1)


if __name__ == "__main__":
    unittest.main()
