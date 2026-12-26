# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Cross-container Python <-> Browser JS Golden parity, security & CSP air-gap suite for Observatory v4.0 Dropzone.

Verifies 38 Golden vectors across:
  1. Real DEFLATE-compressed `.xlsx` OOXML workbooks (12 vectors: ZIP Central Directory + native Web
     `DecompressionStream("deflate-raw")`, `sharedStrings.xml` `<rPh>` phonetic strip, self-closing `<row/>`,
     `xl/styles.xml` `numFmt` decimal & percentage formatting, `<f>`/`<v>` formula cache & `#DIV/0!` / `#NAME?` errors);
  2. `.csv` and `.tsv` RFC 4180 tables (8 vectors: SEM summary envelopes, OR hard-negative exemption, `B1..B4` guards);
  3. `JATS .xml` and `.html` documents (9 vectors: `rowspan`/`colspan` 2D flattening, self-closing `<td/>`,
     `<sup>` scientific exponent preservation, `B6` BH-FDR paragraph guard, `F(1,1)` & European `df2`, Clopper-Pearson CI);
  4. Pasted Markdown & statistical prose (9 vectors: `t`, `chi2`, `r`, `z`, item-only last-row SEM with SE/asterisks,
     and swapped CR/AVE diagnostic exemption);
plus strict `CSP connect-src 'none'`, zero `.innerHTML`, zero commercial/grant strings, XXE & ZIP-bomb rejection,
and 3-part epistemically neutral Markdown/JSON checklist export verification.
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any

from truthlens_openaudit.clinical_verify import (
    check_percentage_lattice,
    is_continuous_percentage_measure,
    solve_clopper_pearson_candidates,
)
from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_POPULATION_SD_ONLY,
    check_grim_grimmer_sprite,
)
from truthlens_openaudit.lint import _inspect_formula_cache, lint_source_path
from truthlens_openaudit.observatory_v4 import (
    VERDICT_BENIGN_EXEMPT,
    classify_record_with_benign_guards,
    evaluate_neuro_symbolic_tuple_v1,
    has_non_arithmetic_estimator_context,
    has_stat_df_notation_exemption,
)
from truthlens_openaudit.ooxml import SourceSecurityError, parse_xlsx_bytes
from truthlens_openaudit.rng_verify import RNG_STATUS_PLOT_JITTER_EXEMPT, verify_rng_file
from truthlens_openaudit.sem_verify import (
    SEM_STATUS_ALT_FORMULA,
    SEM_STATUS_CONSISTENT,
    SEM_STATUS_DISCREPANCY,
    SEM_STATUS_EXEMPT_UNSTANDARDIZED,
    verify_sem_construct,
    verify_sem_file,
    verify_sem_summary_envelope,
    verify_sem_text,
)
from truthlens_openaudit.stat_verify import verify_stat_triplet

REPO_ROOT = Path(__file__).resolve().parents[1]
OBSERVATORY_V4_HTML = REPO_ROOT / "docs" / "observatory_v4.html"


def _resolve_node_bin() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if Path(candidate).is_file():
            return candidate
    return None


def _build_ooxml_xlsx(
    headers: list[str],
    rows: list[list[Any]],
    *,
    sheet_name: str = "Summary",
    use_shared_strings: bool = True,
    inject_phonetic_rph: bool = False,
    inject_empty_self_closing_row: bool = False,
    styles_xml: str | None = None,
    raw_cell_overrides: dict[tuple[int, int], str] | None = None,
) -> bytes:
    """Build a valid DEFLATE-compressed OOXML `.xlsx` archive in memory using Python stdlib `zipfile`."""
    sst: list[str] = []
    sst_idx_map: dict[str, int] = {}

    def _intern_sst(val: str) -> int:
        if val not in sst_idx_map:
            sst_idx_map[val] = len(sst)
            sst.append(val)
        return sst_idx_map[val]

    def _xml_esc(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    all_rows = [headers] + rows
    rows_xml: list[str] = []
    r_cursor = 1
    for r_idx, row in enumerate(all_rows):
        if r_idx == 1 and inject_empty_self_closing_row:
            rows_xml.append(f'<row r="{r_cursor}" spans="1:{len(headers)}" ht="15"/>')
            r_cursor += 1
        cells_xml: list[str] = []
        for c_idx, cell in enumerate(row):
            col_let = chr(ord("A") + c_idx)
            ref = f"{col_let}{r_cursor}"
            if raw_cell_overrides and (r_idx, c_idx) in raw_cell_overrides:
                cells_xml.append(raw_cell_overrides[(r_idx, c_idx)].format(ref=ref))
                continue
            s_val = "" if cell is None else str(cell)
            if s_val == "":
                continue
            is_num = False
            if r_idx > 0 and isinstance(cell, (int, float)) and not isinstance(cell, bool):
                is_num = True
            elif r_idx > 0 and re.match(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$", s_val):
                is_num = True

            if is_num:
                cells_xml.append(f'<c r="{ref}"><v>{s_val}</v></c>')
            elif use_shared_strings:
                idx_s = _intern_sst(s_val)
                cells_xml.append(f'<c r="{ref}" t="s"><v>{idx_s}</v></c>')
            else:
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{_xml_esc(s_val)}</t></is></c>')
        rows_xml.append(f'<row r="{r_cursor}">{"".join(cells_xml)}</row>')
        r_cursor += 1

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(rows_xml)}</sheetData></worksheet>"
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{_xml_esc(sheet_name)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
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
        if use_shared_strings and sst:
            si_nodes: list[str] = []
            for idx_s, text_s in enumerate(sst):
                rph = '<rPh sb="0" eb="2"><t>PHONETIC_NOISE</t></rPh>' if (inject_phonetic_rph and idx_s == 0) else ""
                si_nodes.append(f"<si><t>{_xml_esc(text_s)}</t>{rph}</si>")
            sst_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                f'count="{len(sst)}" uniqueCount="{len(sst)}">{"".join(si_nodes)}</sst>'
            )
            zf.writestr("xl/sharedStrings.xml", sst_xml)
        if styles_xml is not None:
            zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _dominant_verdict(verdicts: list[str]) -> str:
    if "DISCREPANCY" in verdicts:
        return "DISCREPANCY"
    if "BENIGN_EXEMPT" in verdicts:
        return "BENIGN_EXEMPT"
    if "CONSISTENT" in verdicts:
        return "CONSISTENT"
    return "NONE"


class TestV4ZeroUploadDropzoneParity(unittest.TestCase):
    def test_csp_airgap_zero_external_deps_and_neutral_checklist_export(self) -> None:
        self.assertTrue(OBSERVATORY_V4_HTML.is_file(), "docs/observatory_v4.html must exist")
        html = OBSERVATORY_V4_HTML.read_text(encoding="utf-8")

        # 1. Hard CSP connect-src 'none' air-gap lock + Blob worker support
        csp_match = re.search(
            r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"',
            html,
            flags=re.IGNORECASE,
        )
        self.assertIsNotNone(csp_match, "Missing static Content-Security-Policy <meta> tag")
        csp = csp_match.group(1)  # type: ignore[union-attr]
        for directive in (
            "default-src 'none'",
            "connect-src 'none'",
            "worker-src blob:",
            "form-action 'none'",
            "base-uri 'none'",
        ):
            self.assertIn(directive, csp)
        # W3C CSP3: frame-ancestors is invalid inside <meta> and must not pollute console
        self.assertNotIn("frame-ancestors", csp)

        # 2. Prominent Zero-Upload technical self-proof badge
        self.assertIn("100% Local Browser Memory", html)
        self.assertIn("0 Bytes Uploaded", html)
        self.assertIn("CSP Network-Locked", html)

        # 3. Zero external CDNs, zero .innerHTML XSS sinks, zero commercial links / Tabler assets / home-dir leaks
        self.assertEqual(
            re.findall(r'<(?:script|link|img|iframe)\b[^>]+(?:src|href)\s*=\s*["\']https?://', html, flags=re.I),
            [],
        )
        self.assertEqual(re.findall(r"\.innerHTML\b", html), [])
        home_pat = "/" + "Users/[A-Za-z0-9_.-]+"
        self.assertEqual(re.findall(home_pat, html), [])
        low_html = html.lower()
        for banned_tok in (
            ".".join(("xcore", "bot")),
            "".join(("study", "check")),
            "tabler-illustrations",
            "apexcharts",
            "cdn.jsdelivr",
            "unpkg.com",
            "cdnjs.cloudflare",
        ):
            self.assertNotIn(banned_tok, low_html, f"Cleanroom violation: found '{banned_tok}' in observatory_v4.html")

    def test_38_cross_container_python_js_golden_parity_vectors(self) -> None:
        node_bin = _resolve_node_bin()
        if not node_bin:
            self.skipTest("Node.js binary not installed")

        cases: list[dict[str, Any]] = []

        def add_case(case_id: str, file_name: str, payload: bytes | str, py_verdict: str) -> None:
            if isinstance(payload, bytes):
                cases.append(
                    {
                        "id": case_id,
                        "fileName": file_name,
                        "b64": base64.b64encode(payload).decode("ascii"),
                        "py_verdict": py_verdict,
                    }
                )
            else:
                cases.append(
                    {
                        "id": case_id,
                        "fileName": file_name,
                        "text": payload,
                        "py_verdict": py_verdict,
                    }
                )

        # =====================================================================
        # CATEGORY A: 12 Real DEFLATE-Compressed `.xlsx` OOXML Workbooks
        # =====================================================================

        # 01. Clean discrete GRIM/GRIMMER with sharedStrings <rPh> phonetic noise & self-closing <row/>
        xlsx_01 = _build_ooxml_xlsx(
            ["Group", "N", "Mean", "SD"],
            [["Arm_Clean", "10", "3.40", "1.07"]],
            inject_phonetic_rph=True,
            inject_empty_self_closing_row=True,
        )
        py_01 = check_grim_grimmer_sprite(mean="3.40", n="10", dispersion="1.07")
        self.assertEqual(py_01["status"], GRIM_STATUS_CONSISTENT)
        add_case("XLSX-01-GRIM-CLEAN-RPH", "table01.xlsx", xlsx_01, "CONSISTENT")

        # 02. GRIM/GRIMMER integer impossibility
        xlsx_02 = _build_ooxml_xlsx(["Group", "N", "Mean", "SD"], [["Arm_Bad", "12", "3.45", "0.91"]])
        py_02 = check_grim_grimmer_sprite(mean="3.45", n="12", dispersion="0.91")
        self.assertEqual(py_02["status"], GRIM_STATUS_MISMATCH)
        add_case("XLSX-02-GRIM-MISMATCH", "table02.xlsx", xlsx_02, "DISCREPANCY")

        # 03. xl/styles.xml numFmtId="2" (0.00) restoring stripped trailing zero (<v>3.4</v> at N=12 -> "3.40" -> 12*3.40=40.8 mismatch!)
        styles_2dec = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="2" applyNumberFormat="1"/></cellXfs>'
            "</styleSheet>"
        )
        xlsx_03 = _build_ooxml_xlsx(
            ["Group", "N", "Mean"],
            [["Styled_2Dec", "12", "3.4"]],
            styles_xml=styles_2dec,
            raw_cell_overrides={(1, 2): '<c r="{ref}" s="1"><v>3.4</v></c>'},
        )
        with tempfile.TemporaryDirectory() as td:
            p03 = Path(td) / "styled03.xlsx"
            p03.write_bytes(xlsx_03)
            py_lint_03 = lint_source_path(p03)
            self.assertEqual(py_lint_03["summary"]["granularity_mismatch"], 1)
        add_case("XLSX-03-STYLES-NUMFMT-2DEC", "table03.xlsx", xlsx_03, "DISCREPANCY")

        # 04. Population-SD denominator N vs N-1 (N=2, Mean=3.0, SD=2.0 -> POPULATION_SD_ONLY -> BENIGN_EXEMPT B2)
        xlsx_04 = _build_ooxml_xlsx(["Group", "N", "Mean", "SD"], [["Arm_PopSD", "2", "3.0", "2.0"]])
        py_04 = check_grim_grimmer_sprite(mean="3.0", n="2", dispersion="2.0")
        self.assertEqual(py_04["status"], GRIM_STATUS_POPULATION_SD_ONLY)
        add_case("XLSX-04-POPULATION-SD-EXEMPT", "table04.xlsx", xlsx_04, "BENIGN_EXEMPT")

        # 05. Median (IQR) non-arithmetic estimator row -> BENIGN_EXEMPT B7
        xlsx_05 = _build_ooxml_xlsx(["Group", "N", "Mean", "SD"], [["Median (IQR) VAS", "12", "3.45", "0.80"]])
        self.assertTrue(has_non_arithmetic_estimator_context("Median (IQR) VAS")[0])
        add_case("XLSX-05-MEDIAN-IQR-B7", "table05.xlsx", xlsx_05, "BENIGN_EXEMPT")

        # 06. Residual cached formula error <c t="e"><f>A2/B2</f><v>#DIV/0!</v></c>
        xlsx_06 = _build_ooxml_xlsx(
            ["A", "B", "Ratio"],
            [["10", "0", "ERR"]],
            raw_cell_overrides={(1, 2): '<c r="{ref}" t="e"><f>A2/B2</f><v>#DIV/0!</v></c>'},
        )
        self.assertEqual(parse_xlsx_bytes(xlsx_06)["error_cells_count"], 1)
        add_case("XLSX-06-FORMULA-DIV0-ERROR", "table06.xlsx", xlsx_06, "DISCREPANCY")

        # 07. Residual #NAME? error stored via sharedStrings (t="s")
        xlsx_07 = _build_ooxml_xlsx(["Metric", "Output"], [["XLOOKUP_Result", "#NAME?"]])
        self.assertEqual(parse_xlsx_bytes(xlsx_07)["error_cells_count"], 1)
        add_case("XLSX-07-SHAREDSTRING-NAME-ERROR", "table07.xlsx", xlsx_07, "DISCREPANCY")

        # 08. Uncached formula <c><f>SUM(A2:B2)</f></c> without <v> cache
        xlsx_08 = _build_ooxml_xlsx(
            ["X", "Y", "Total"],
            [["4", "6", ""]],
            raw_cell_overrides={(1, 2): '<c r="{ref}"><f>SUM(A2:B2)</f></c>'},
        )
        self.assertEqual(_inspect_formula_cache(parse_xlsx_bytes(xlsx_08))["formula_without_cached_v"], 1)
        add_case("XLSX-08-UNCACHED-FORMULA", "table08.xlsx", xlsx_08, "DISCREPANCY")

        # 09. CFA SEM full loadings consistent (.xlsx)
        xlsx_09 = _build_ooxml_xlsx(
            ["Construct", "Item", "Loading", "CR", "AVE"],
            [
                ["Trust", "T1", "0.80", "0.896", "0.684"],
                ["Trust", "T2", "0.85", "", ""],
                ["Trust", "T3", "0.90", "", ""],
                ["Trust", "T4", "0.75", "", ""],
            ],
        )
        with tempfile.TemporaryDirectory() as td:
            p09 = Path(td) / "sem09.xlsx"
            p09.write_bytes(xlsx_09)
            self.assertEqual(verify_sem_file(p09)["status"], SEM_STATUS_CONSISTENT)
        add_case("XLSX-09-SEM-CONSISTENT", "table09.xlsx", xlsx_09, "CONSISTENT")

        # 10. CFA SEM full loadings discrepancy (.xlsx — SHOW-27 Knowledge vector)
        xlsx_10 = _build_ooxml_xlsx(
            ["Construct", "Item", "Loading", "CR", "AVE"],
            [
                ["Knowledge", "K1", "0.78", "0.79", "0.50"],
                ["Knowledge", "K2", "0.53", "", ""],
                ["Knowledge", "K3", "0.79", "", ""],
                ["Knowledge", "K4", "0.56", "", ""],
            ],
        )
        with tempfile.TemporaryDirectory() as td:
            p10 = Path(td) / "sem10.xlsx"
            p10.write_bytes(xlsx_10)
            self.assertEqual(verify_sem_file(p10)["status"], SEM_STATUS_DISCREPANCY)
        add_case("XLSX-10-SEM-DISCREPANCY", "table10.xlsx", xlsx_10, "DISCREPANCY")

        # 11. 2D Plot Jitter horizontal micro-offset column alongside continuous measurement (.xlsx -> B5 BENIGN_EXEMPT)
        from truthlens_openaudit.rng_verify import generate_reference_stream

        jit_stream = generate_reference_stream("r_mt19937", "runif", 123, 14)
        jitter_rows = [
            [f"{1.0 + (u - 0.5) * 0.30:.6f}", f"{24.15 + idx * 1.37:.3f}"]
            for idx, u in enumerate(jit_stream)
        ]
        xlsx_11 = _build_ooxml_xlsx(["Group1_X", "Cytokine_pg_mL"], jitter_rows)
        with tempfile.TemporaryDirectory() as td:
            p11 = Path(td) / "jitter11.xlsx"
            p11.write_bytes(xlsx_11)
            self.assertEqual(verify_rng_file(p11)["status"], RNG_STATUS_PLOT_JITTER_EXEMPT)
        add_case("XLSX-11-PLOT-JITTER-B5", "table11.xlsx", xlsx_11, "BENIGN_EXEMPT")

        # 12. Explicit ratio cell 14/50 (31.0%) discrepancy (.xlsx)
        xlsx_12 = _build_ooxml_xlsx(["Endpoint", "Arm_A"], [["Response", "14/50 (31.0%)"]])
        self.assertEqual(check_percentage_lattice("31.0", 50)["status"], "PERCENTAGE_LATTICE_MISMATCH")
        add_case("XLSX-12-EXPLICIT-RATIO-MISMATCH", "table12.xlsx", xlsx_12, "DISCREPANCY")

        # =====================================================================
        # CATEGORY B: 8 `.csv` & `.tsv` Delimited Tables
        # =====================================================================

        # 13. RFC 4180 quoted CSV SEM summary envelope consistent
        csv_13 = '"Construct, Name",Items,CR,AVE\n"Cognitive Engagement, Scale",4,0.84,0.57\n'
        self.assertEqual(verify_sem_summary_envelope(4, reported_cr="0.84", reported_ave="0.57")["status"], SEM_STATUS_CONSISTENT)
        add_case("CSV-13-SEM-ENVELOPE-OK", "sem13.csv", csv_13, "CONSISTENT")

        # 14. CSV SEM summary envelope Cauchy-Schwarz impossibility
        csv_14 = "Construct,Items,CR,AVE\nOverclaimedFactor,4,0.88,0.40\n"
        self.assertEqual(verify_sem_summary_envelope(4, reported_cr="0.88", reported_ave="0.40")["status"], SEM_STATUS_DISCREPANCY)
        add_case("CSV-14-SEM-ENVELOPE-BAD", "sem14.csv", csv_14, "DISCREPANCY")

        # 15. Unstandardized Odds Ratio CSV hard-negative exemption
        csv_15 = "Variable,Odds Ratio,Std. Est\nAge_per_10y,1.42,1.18\n"
        self.assertEqual(verify_sem_text(csv_15, fmt="csv")["status"], SEM_STATUS_EXEMPT_UNSTANDARDIZED)
        add_case("CSV-15-UNSTD-OR-EXEMPT", "reg15.csv", csv_15, "BENIGN_EXEMPT")

        # 16. Continuous clinical percentage HbA1c (%) -> B4 BENIGN_EXEMPT
        csv_16 = "Outcome,N,Percent\nMean HbA1c (%) at Week 24,48,7.3%\n"
        self.assertTrue(is_continuous_percentage_measure("Mean HbA1c (%) at Week 24"))
        add_case("CSV-16-HBA1C-CONTINUOUS-B4", "clin16.csv", csv_16, "BENIGN_EXEMPT")

        # 17. Disclosed attrition N +- 1 responder percentage (16/49 = 32.653% -> 32.7% under header N=50) -> B2 BENIGN_EXEMPT
        csv_17 = "Endpoint,N,Responder Rate\nWeek 12 Response (1 dropout excluded),50,32.7%\n"
        py_b2 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "header_n": 50, "reported_pct": "32.7%", "disclosed_dropout_max": 1}
        )
        self.assertEqual(py_b2["verdict"], VERDICT_BENIGN_EXEMPT)
        add_case("CSV-17-DISCLOSED-ATTRITION-B2", "clin17.csv", csv_17, "BENIGN_EXEMPT")

        # 18. AI benchmark multi-seed avg@R (SWE-bench Verified N=500, avg@4 runs: 490/2000 = 24.5%) -> B3 BENIGN_EXEMPT
        csv_18 = "Benchmark,N,Pass@1 Rate\nSWE-bench Verified avg@4 seeds,500,24.5%\n"
        py_b3 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "avg_at_r_runs": 4, "benchmark_items_n": 500, "reported_score": "24.5%"}
        )
        self.assertEqual(py_b3["verdict"], VERDICT_BENIGN_EXEMPT)
        add_case("CSV-18-BENCHMARK-AVGR-B3", "bench18.csv", csv_18, "BENIGN_EXEMPT")

        # 19. Two-step decimal rounding percentage (128/164 = 78.04878% -> 78.05% -> 78.1%) -> B1 BENIGN_EXEMPT
        csv_19 = "Cohort,N,Percent\nCohort_TwoStep,164,78.1%\n"
        py_19 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "primary_value": "78.05", "secondary_value": "78.1"}
        )
        self.assertEqual(py_19["verdict"], VERDICT_BENIGN_EXEMPT)
        add_case("CSV-19-TWO-STEP-ROUNDING-B1", "pct19.csv", csv_19, "BENIGN_EXEMPT")

        # 20. TSV percentage lattice mismatch (N=50, 31.3% -> 15/50=30.0%, 16/50=32.0%) -> DISCREPANCY
        tsv_20 = "Arm\tN\tResponder %\nPlacebo\t50\t31.3%\n"
        self.assertEqual(check_percentage_lattice("31.3", 50)["status"], "PERCENTAGE_LATTICE_MISMATCH")
        add_case("TSV-20-PCT-MISMATCH", "pct20.tsv", tsv_20, "DISCREPANCY")

        # =====================================================================
        # CATEGORY C: 9 `JATS .xml` & `.html` Documents
        # =====================================================================

        # 21. JATS <table-wrap> with rowspan="3" merged construct cell + last-row CR/AVE -> CONSISTENT
        jats_21 = (
            "<article><body><table-wrap><caption><p>Table 1. CFA Loadings</p></caption>"
            "<table><thead><tr><th>Construct</th><th>Item</th><th>Factor Loading</th><th>CR</th><th>AVE</th></tr></thead>"
            "<tbody>"
            '<tr><td rowspan="3">Engagement</td><td>E1</td><td>0.78</td><td/><td/></tr>'
            "<tr><td>E2</td><td>0.82</td><td/><td/></tr>"
            "<tr><td>E3</td><td>0.81</td><td>0.85</td><td>0.65</td></tr>"
            "</tbody></table></table-wrap></body></article>"
        )
        self.assertEqual(
            verify_sem_construct(["0.78", "0.82", "0.81"], reported_cr="0.85", reported_ave="0.65")["status"],
            SEM_STATUS_CONSISTENT,
        )
        add_case("JATS-21-ROWSPAN-LASTROW-SEM-OK", "ms21.xml", jats_21, "CONSISTENT")

        # 22. JATS <table-wrap> with self-closing <td/> and combined "Mean ± SD" cell -> DISCREPANCY
        jats_22 = (
            "<article><body><table-wrap><caption><p>Table 2. Single-Item Likert</p></caption>"
            "<table><tr><th>Arm</th><th>Notes</th><th>N</th><th>Mean ± SD</th></tr>"
            "<tr><td>Active</td><td/><td>12</td><td>3.45 ± 0.91</td></tr>"
            "</table></table-wrap></body></article>"
        )
        self.assertEqual(check_grim_grimmer_sprite(mean="3.45", n="12", dispersion="0.91")["status"], GRIM_STATUS_MISMATCH)
        add_case("JATS-22-SELFCLOSING-TD-COMBINED-GRIM", "ms22.xml", jats_22, "DISCREPANCY")

        # 23. JATS <p> with <sup>-8</sup> scientific notation exponent preservation -> CONSISTENT
        jats_23 = "<article><body><p>Lead variant association was z = 5.60, P = 2.1 × 10<sup>−8</sup>.</p></body></article>"
        self.assertEqual(verify_stat_triplet("z", "5.60", "2.1e-8")["status"], "CONSISTENT")
        add_case("JATS-23-SUP-EXPONENT-GWAS-OK", "ms23.xml", jats_23, "CONSISTENT")

        # 24. JATS <p> omnibus F(19, 52) = 0.57, p < 0.01 (SHOW-02 vector) -> DISCREPANCY
        jats_24 = "<article><body><p>Interaction effect was significant, F(19, 52) = 0.57, p &lt; 0.01.</p></body></article>"
        self.assertEqual(verify_stat_triplet("F", "0.57", "0.01", df1="19", df2="52", p_operator="<")["status"], "STAT_P_MISMATCH")
        add_case("JATS-24-F-TRIPLET-DISCREPANCY", "ms24.xml", jats_24, "DISCREPANCY")

        # 25. JATS <p> paragraph-scoped Benjamini-Hochberg FDR adjusted p-value -> B6 BENIGN_EXEMPT
        jats_25 = (
            "<article><body><p>All post-hoc p-values were Benjamini-Hochberg FDR adjusted across 6 tests. "
            "Treatment exceeded Control, t(28) = 2.50, p = 0.049.</p></body></article>"
        )
        raw_25 = b"All post-hoc p-values were Benjamini-Hochberg FDR adjusted across 6 tests. Treatment exceeded Control, t(28) = 2.50, p = 0.049."
        q_25 = "t(28) = 2.50, p = 0.049"
        i_25 = raw_25.index(q_25.encode("utf-8"))
        py_25 = evaluate_neuro_symbolic_tuple_v1(
            raw_25,
            {
                "kind": "STAT_TRIPLET",
                "byte_start": i_25,
                "byte_end": i_25 + len(q_25),
                "exact_quote": q_25,
                "values_raw": ["28", "2.50", "0.049"],
                "fields": {"stat_type": "t", "df1": "28", "stat": "2.50", "p": "0.049", "p_operator": "="},
            },
        )
        self.assertEqual(py_25["verdict"], VERDICT_BENIGN_EXEMPT)
        add_case("JATS-25-BHFDR-ADJUSTED-P-B6", "ms25.xml", jats_25, "BENIGN_EXEMPT")

        # 26. JATS <p> 2x2 factorial shorthand F(1, 1) = 6.42, p = 0.01 -> B7 BENIGN_EXEMPT
        jats_26 = "<article><body><p>Two-way ANOVA Genotype main effect: F(1, 1) = 6.42, p = 0.01.</p></body></article>"
        self.assertTrue(has_stat_df_notation_exemption("f", "6.42", "0.01", df1="1", df2="1")[0])
        add_case("JATS-26-F11-SHORTHAND-EXEMPT", "ms26.xml", jats_26, "BENIGN_EXEMPT")

        # 27. JATS <p> European thousands-separator df2: F(4, 2.454) = 3.86, p = 0.004 -> B7 BENIGN_EXEMPT
        jats_27 = "<article><body><p>Large-cohort mixed ANOVA: F(4, 2.454) = 3.86, p = 0.004.</p></body></article>"
        self.assertTrue(has_stat_df_notation_exemption("f", "3.86", "0.004", df1="4", df2="2.454")[0])
        add_case("JATS-27-EURO-THOUSANDS-DF2-EXEMPT", "ms27.xml", jats_27, "BENIGN_EXEMPT")

        # 28. HTML clinical responder table Clopper-Pearson 95% CI mismatch (N=57, 78.0%, [65.3, 87.7] — SHOW-05)
        html_28 = (
            "<!DOCTYPE html><html><body><table>"
            "<tr><th>Timepoint</th><th>Analyzed N</th><th>Responder %</th><th>95% CI Low</th><th>95% CI High</th></tr>"
            "<tr><td>Week 42</td><td>57</td><td>78.0%</td><td>65.3</td><td>87.7</td></tr>"
            "</table></body></html>"
        )
        py_cp_28 = solve_clopper_pearson_candidates("78.0", "65.3", "87.7", reported_n=57)
        self.assertFalse(any(c["n"] == 57 for c in py_cp_28))
        add_case("HTML-28-CLOPPER-PEARSON-MISMATCH", "trial28.html", html_28, "DISCREPANCY")

        # 29. HTML clinical responder table Clopper-Pearson 95% CI consistent (N=59, 78.0%, [65.3, 87.7])
        html_29 = (
            "<!DOCTYPE html><html><body><table>"
            "<tr><th>Timepoint</th><th>Analyzed N</th><th>Responder %</th><th>95% CI Low</th><th>95% CI High</th></tr>"
            "<tr><td>Week 36</td><td>59</td><td>78.0%</td><td>65.3</td><td>87.7</td></tr>"
            "</table></body></html>"
        )
        py_cp_29 = solve_clopper_pearson_candidates("78.0", "65.3", "87.7", reported_n=59)
        self.assertTrue(any(c["n"] == 59 for c in py_cp_29))
        add_case("HTML-29-CLOPPER-PEARSON-OK", "trial29.html", html_29, "CONSISTENT")

        # =====================================================================
        # CATEGORY D: 9 Pasted Markdown & Statistical Prose Vectors
        # =====================================================================

        # 30. Student t consistent
        self.assertEqual(verify_stat_triplet("t", "2.05", "0.050", df1="28")["status"], "CONSISTENT")
        add_case("TEXT-30-T-OK", "p30.txt", "Primary contrast was significant, t(28) = 2.05, p = 0.050.", "CONSISTENT")

        # 31. Student t discrepancy
        self.assertEqual(verify_stat_triplet("t", "1.185", "0.024", df1="383")["status"], "STAT_P_MISMATCH")
        add_case("TEXT-31-T-BAD", "p31.txt", "Regression slope differed, t(383) = 1.185, p = 0.024.", "DISCREPANCY")

        # 32. Chi-square consistent
        self.assertEqual(verify_stat_triplet("chi2", "9.49", "0.050", df1="4")["status"], "CONSISTENT")
        add_case("TEXT-32-CHI2-OK", "p32.txt", "Contingency test yielded chi2(4) = 9.49, p = 0.050.", "CONSISTENT")

        # 33. Chi-square discrepancy
        self.assertEqual(verify_stat_triplet("chi2", "1.20", "0.010", df1="2")["status"], "STAT_P_MISMATCH")
        add_case("TEXT-33-CHI2-BAD", "p33.txt", "Goodness of fit showed χ²(2) = 1.20, p = 0.010.", "DISCREPANCY")

        # 34. Pearson r(df) consistent
        self.assertEqual(verify_stat_triplet("r", "0.45", "0.010", df1="30")["status"], "CONSISTENT")
        add_case("TEXT-34-PEARSON-R-OK", "p34.txt", "Bivariate correlation was positive, r(30) = 0.45, p = 0.010.", "CONSISTENT")

        # 35. Pearson r(df) discrepancy
        self.assertEqual(verify_stat_triplet("r", "0.12", "0.005", df1="30")["status"], "STAT_P_MISMATCH")
        add_case("TEXT-35-PEARSON-R-BAD", "p35.txt", "Bivariate correlation was claimed significant, r(30) = 0.12, p = 0.005.", "DISCREPANCY")

        # 36. Standard normal z consistent
        self.assertEqual(verify_stat_triplet("z", "1.96", "0.050")["status"], "CONSISTENT")
        add_case("TEXT-36-Z-OK", "p36.txt", "Mann-Whitney test gave z = 1.96, p = 0.050.", "CONSISTENT")

        # 37. Markdown pipe table item-only last-row CR/AVE with parenthesized SE & asterisks -> DISCREPANCY
        md_37 = (
            "| Item | Factor Loadings | CR | AVE |\n"
            "|---|---|---|---|\n"
            "| BF1 | 0.60 (0.031) * | | |\n"
            "| BF2 | 0.62 (0.028) * | | |\n"
            "| BF3 | 0.63 (0.030) * | 0.94 | 0.38 |\n"
        )
        self.assertEqual(verify_sem_text(md_37)["status"], SEM_STATUS_DISCREPANCY)
        add_case("MD-37-SEM-ITEM-LASTROW-SE-BAD", "p37.md", md_37, "DISCREPANCY")

        # 38. Markdown pipe table swapped CR & AVE columns -> SEM_ALTERNATIVE_FORMULA_CANDIDATE (BENIGN_EXEMPT)
        md_38 = (
            "| Construct | Item | Standardized Loading | CR | AVE |\n"
            "|---|---|---|---|---|\n"
            "| SwappedCols | S1 | 0.75 | 0.60 | 0.86 |\n"
            "| SwappedCols | S2 | 0.80 | | |\n"
            "| SwappedCols | S3 | 0.85 | | |\n"
            "| SwappedCols | S4 | 0.70 | | |\n"
        )
        self.assertEqual(verify_sem_text(md_38)["status"], SEM_STATUS_ALT_FORMULA)
        add_case("MD-38-SEM-SWAPPED-COLS-EXEMPT", "p38.md", md_38, "BENIGN_EXEMPT")

        # 39. V4DZ-BUG-01 B6 monotonicity guard: downward-impossible p=0.04 on F(1, 17)=0.78 (p_raw=0.390)
        #     inside a BH-FDR paragraph MUST return DISCREPANCY (never BENIGN_EXEMPT), while upward p=0.049 on
        #     t(28)=2.50 (p_raw=0.0185) in a BH-FDR paragraph returns BENIGN_EXEMPT (Vector #25 above).
        prose_39 = (
            "All post-hoc p-values were Benjamini-Hochberg FDR adjusted across 6 tests. "
            "Omnibus RM-ANOVA claimed significant effect: F(1, 17) = 0.78, p = 0.04."
        )
        raw_39 = prose_39.encode("utf-8")
        q_39 = "F(1, 17) = 0.78, p = 0.04"
        i_39 = raw_39.index(q_39.encode("utf-8"))
        py_39 = evaluate_neuro_symbolic_tuple_v1(
            raw_39,
            {
                "kind": "STAT_TRIPLET",
                "byte_start": i_39,
                "byte_end": i_39 + len(q_39),
                "exact_quote": q_39,
                "values_raw": ["1", "17", "0.78", "0.04"],
                "fields": {"stat_type": "F", "df1": "1", "df2": "17", "stat": "0.78", "p": "0.04", "p_operator": "="},
            },
        )
        self.assertEqual(py_39["verdict"], "TIER1_MUTUALLY_EXCLUSIVE_DISCREPANCY")
        add_case("TEXT-39-B6-DOWNWARD-IMPOSSIBLE-DISCREPANCY", "p39.txt", prose_39, "DISCREPANCY")

        # 40. Built-in UI Demo Sample exact end-to-end verification (2 DISCREPANCY + 3 BENIGN_EXEMPT + 2 CONSISTENT)
        demo_40 = "\n".join(
            [
                "Results Self-Check Sample (100% Local Browser Memory):",
                "",
                "1. Omnibus RM-ANOVA claimed significant effect: F(1, 17) = 0.78, p = 0.04 (recomputes to p = 0.390 > 0.05).",
                "",
                "2. Benjamini-Hochberg FDR adjusted comparison: All post-hoc tests were BH-FDR adjusted; t(28) = 2.50, p = 0.049.",
                "",
                "3. Clean control test: F(4, 40) = 0.7839, p = 0.5424.",
                "",
                "| Group | N | Mean | SD |",
                "|---|---|---|---|",
                "| Arm_Clean_Scale | 10 | 3.40 | 1.07 |",
                "| Arm_PopSD_Exempt | 2 | 3.0 | 2.0 |",
                "| Arm_GRIM_Mismatch | 12 | 3.45 | 0.91 |",
                "| Median (IQR) Pain | 12 | 3.45 | 0.80 |",
            ]
        )
        add_case("MD-40-BUILTIN-DEMO-SAMPLE", "demo_selfcheck.md", demo_40, "DISCREPANCY")

        self.assertEqual(len(cases), 40)

        # Execute all 40 vectors through docs/observatory_v4.html's OpenAuditDropzoneEngine in Node.js
        node_driver = r"""
const fs = require('fs');
globalThis.__OA_HEADLESS_TEST__ = true;
const htmlPath = process.argv[2];
const casesJsonPath = process.argv[3];
const html = fs.readFileSync(htmlPath, 'utf8');
const m = html.match(/<script id="openaudit-core-engine">([\s\S]*?)<\/script>/);
if (!m) throw new Error("openaudit-core-engine script block not found");
eval(m[1]);

const cases = JSON.parse(fs.readFileSync(casesJsonPath, 'utf8'));
function dominantVerdict(findings) {
  const vs = findings.map(f => f.verdict);
  if (vs.includes("DISCREPANCY")) return "DISCREPANCY";
  if (vs.includes("BENIGN_EXEMPT")) return "BENIGN_EXEMPT";
  if (vs.includes("CONSISTENT")) return "CONSISTENT";
  return "NONE";
}

(async () => {
  const mismatches = [];
  const checklistSamples = [];
  for (const c of cases) {
    const inp = { fileName: c.fileName };
    if (c.b64) inp.bytes = new Uint8Array(Buffer.from(c.b64, 'base64'));
    else inp.text = c.text;
    const rep = await globalThis.OpenAuditDropzoneEngine.auditDocumentBytesOrTextAsync(inp);
    const jsVerdict = dominantVerdict(rep.findings);
    if (jsVerdict !== c.py_verdict || rep.egress_bytes !== 0 || rep.air_gapped_zero_upload !== true) {
      mismatches.push({
        id: c.id,
        expected_py: c.py_verdict,
        actual_js: jsVerdict,
        findings: rep.findings
      });
    }
    if (c.id === "TEXT-39-B6-DOWNWARD-IMPOSSIBLE-DISCREPANCY") {
      if (!rep.findings[0] || rep.findings[0].alpha_005_crossed !== true) {
        mismatches.push({ id: c.id, reason: "alpha_005_crossed must be true", findings: rep.findings });
      }
    }
    if (c.id === "MD-40-BUILTIN-DEMO-SAMPLE") {
      const vc = rep.verdict_counts;
      if (vc.DISCREPANCY !== 2 || vc.BENIGN_EXEMPT !== 3 || vc.CONSISTENT !== 2) {
        mismatches.push({ id: c.id, reason: "demo verdict_counts mismatch", vc, findings: rep.findings });
      }
    }
    const md = globalThis.OpenAuditDropzoneEngine.buildNeutralMarkdownChecklist(rep);
    checklistSamples.push({ id: c.id, md });
  }
  console.log(JSON.stringify({
    total_tested: cases.length,
    mismatch_count: mismatches.length,
    mismatches,
    checklist_samples: checklistSamples
  }));
})();
"""
        with tempfile.TemporaryDirectory(prefix="oa_v4_dropzone_parity_") as td:
            cases_p = Path(td) / "cases.json"
            driver_p = Path(td) / "driver.js"
            cases_p.write_text(json.dumps(cases), encoding="utf-8")
            driver_p.write_text(node_driver, encoding="utf-8")
            proc = subprocess.run(
                [node_bin, str(driver_p), str(OBSERVATORY_V4_HTML), str(cases_p)],
                capture_output=True,
                text=True,
                check=True,
            )
            out = json.loads(proc.stdout)

        self.assertEqual(out["total_tested"], 40)
        self.assertEqual(out["mismatch_count"], 0, f"Python <-> JS Dropzone mismatches: {out['mismatches']}")

        # Verify every generated Markdown checklist obeys 3-part epistemic neutrality & zero accusatory/commercial terms
        banned_accusatory = (
            "fraud",
            "fabrication",
            "falsification",
            "misconduct",
            "p-hacking",
            "dishonest",
            "cheating",
            ".".join(("xcore", "bot")),
            "".join(("study", "check")),
        )
        for sample in out["checklist_samples"]:
            md_txt = sample["md"]
            self.assertIn("1. Observed Facts", md_txt)
            self.assertIn("2. Closed-Interval Mathematical Check", md_txt)
            self.assertIn("3. Candidate Benign Technical Explanations", md_txt)
            self.assertIn("0 Bytes Uploaded", md_txt)
            low_md = md_txt.lower()
            for bw in banned_accusatory:
                self.assertNotIn(bw, low_md, f"Banned word '{bw}' in exported checklist for {sample['id']}")

    def test_security_xxe_doctype_and_zip_bomb_rejection_parity(self) -> None:
        node_bin = _resolve_node_bin()
        if not node_bin:
            self.skipTest("Node.js binary not installed")

        # 1. XXE <!ENTITY in .xlsx xl/sharedStrings.xml
        xxe_xlsx_buf = io.BytesIO()
        with zipfile.ZipFile(xxe_xlsx_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0"?><!DOCTYPE sst [<!ENTITY xxe "boom">]><sst><si><t>&xxe;</t></si></sst>',
            )
            zf.writestr("xl/workbook.xml", "<workbook><sheets/></workbook>")
            zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
            zf.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData/></worksheet>")
        xxe_xlsx_bytes = xxe_xlsx_buf.getvalue()

        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(xxe_xlsx_bytes)

        # 2. High-compression-ratio (>100:1) DEFLATE bomb in .xlsx worksheet
        bomb_buf = io.BytesIO()
        huge_xml = "<worksheet><sheetData>" + ("<row r='1'><c r='A1'><v>0</v></c></row>" * 8000) + "</sheetData></worksheet>"
        with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/workbook.xml", "<workbook><sheets><sheet name='S1' sheetId='1' r:id='rId1'/></sheets></workbook>")
            zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships><Relationship Id='rId1' Target='worksheets/sheet1.xml'/></Relationships>")
            zf.writestr("xl/worksheets/sheet1.xml", huge_xml)
        bomb_xlsx_bytes = bomb_buf.getvalue()

        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(bomb_xlsx_bytes)

        # 3. V4DZ-BUG-02: Out-of-bounds ECMA-376 column (<c r="ZZZZZZZZ1">), row (<c r="A99999999">), and sheetId
        def _minimal_xlsx_with_sheet(sheet_xml_str: str, sheet_id: str = "1") -> bytes:
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(
                    "xl/workbook.xml",
                    f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    f'<sheets><sheet name="S1" sheetId="{sheet_id}" r:id="rId1"/></sheets></workbook>',
                )
                zf.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                    'Target="worksheets/sheet1.xml"/></Relationships>',
                )
                zf.writestr("xl/worksheets/sheet1.xml", sheet_xml_str)
            return b.getvalue()

        oob_col_xlsx = _minimal_xlsx_with_sheet(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="ZZZZZZZZ1"><v>1</v></c></row></sheetData></worksheet>'
        )
        oob_row_xlsx = _minimal_xlsx_with_sheet(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A99999999"><v>1</v></c></row></sheetData></worksheet>'
        )
        oob_sid_xlsx = _minimal_xlsx_with_sheet(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
            sheet_id="2000000000",
        )
        for bad_b in (oob_col_xlsx, oob_row_xlsx, oob_sid_xlsx):
            with self.assertRaises(SourceSecurityError):
                parse_xlsx_bytes(bad_b)

        # 4. Verify JS Dropzone Engine ALSO rejects XXE, >100:1 ratio bomb, ZZZZZZZZ1 column DoS, and A99999999 row DoS
        sec_driver = r"""
const fs = require('fs');
globalThis.__OA_HEADLESS_TEST__ = true;
const html = fs.readFileSync(process.argv[2], 'utf8');
eval(html.match(/<script id="openaudit-core-engine">([\s\S]*?)<\/script>/)[1]);
const payloads = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

(async () => {
  const results = [];
  for (const p of payloads) {
    let rejected = false;
    let msg = "";
    try {
      const inp = { fileName: p.fileName };
      if (p.b64) inp.bytes = new Uint8Array(Buffer.from(p.b64, 'base64'));
      else inp.text = p.text;
      await globalThis.OpenAuditDropzoneEngine.auditDocumentBytesOrTextAsync(inp);
    } catch (err) {
      rejected = true;
      msg = String(err && err.message ? err.message : err);
    }
    results.push({ id: p.id, rejected, msg });
  }
  console.log(JSON.stringify(results));
})();
"""
        sec_payloads = [
            {"id": "XXE_XLSX", "fileName": "evil.xlsx", "b64": base64.b64encode(xxe_xlsx_bytes).decode("ascii")},
            {"id": "RATIO_BOMB_XLSX", "fileName": "bomb.xlsx", "b64": base64.b64encode(bomb_xlsx_bytes).decode("ascii")},
            {"id": "XXE_JATS_XML", "fileName": "evil.xml", "text": '<?xml version="1.0"?><!DOCTYPE article [<!ENTITY a "x">]><article>&a;</article>'},
            {"id": "OOB_COL_ZZZZZZZZ1_XLSX", "fileName": "oob_col.xlsx", "b64": base64.b64encode(oob_col_xlsx).decode("ascii")},
            {"id": "OOB_ROW_99999999_XLSX", "fileName": "oob_row.xlsx", "b64": base64.b64encode(oob_row_xlsx).decode("ascii")},
        ]
        with tempfile.TemporaryDirectory(prefix="oa_v4_sec_") as td:
            pp = Path(td) / "sec.json"
            dp = Path(td) / "sec_driver.js"
            pp.write_text(json.dumps(sec_payloads), encoding="utf-8")
            dp.write_text(sec_driver, encoding="utf-8")
            proc = subprocess.run(
                [node_bin, str(dp), str(OBSERVATORY_V4_HTML), str(pp)],
                capture_output=True,
                text=True,
                check=True,
            )
            res_list = json.loads(proc.stdout)

        for item in res_list:
            self.assertTrue(item["rejected"], f"Expected JS security rejection for {item['id']}, got {item}")


if __name__ == "__main__":
    unittest.main()
