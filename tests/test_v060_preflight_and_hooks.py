# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Regression, security, MultiQC & hook integration suite for `openaudit preflight` (`v0.6.0`)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

from truthlens_openaudit import (
    PREFLIGHT_SCHEMA,
    PREFLIGHT_STATUS_DISCREPANCY,
    PREFLIGHT_STATUS_PASS,
    SourceSecurityError,
    generate_reference_stream,
    run_preflight,
)
from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request

REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(argv: list[str], env_overrides: dict[str, str] | None = None) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    patch_ctx = mock.patch.dict(os.environ, env_overrides or {}, clear=False)
    with patch_ctx, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = cli_main(argv)
        except SystemExit as exc:
            rc = int(exc.code) if isinstance(exc.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


def _make_simple_xlsx(
    headers: list[str],
    rows: list[list[str]],
    *,
    sheet_name: str = "Sheet1",
    raw_cell_overrides: dict[tuple[int, int], str] | None = None,
) -> bytes:
    all_rows = [headers] + rows
    rows_xml: list[str] = []
    for r_idx, row in enumerate(all_rows):
        r_num = r_idx + 1
        cells_xml: list[str] = []
        for c_idx, val in enumerate(row):
            ref = f"{chr(ord('A') + c_idx)}{r_num}"
            if raw_cell_overrides and (r_idx, c_idx) in raw_cell_overrides:
                cells_xml.append(raw_cell_overrides[(r_idx, c_idx)].format(ref=ref))
                continue
            if val == "":
                continue
            if r_idx > 0 and re.match(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$", val):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                esc = val.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{esc}</t></is></c>')
        rows_xml.append(f'<row r="{r_num}">{"".join(cells_xml)}</row>')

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
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


class TestV060PreflightAndHooks(unittest.TestCase):
    def test_clean_lab_directory_receipts_multiqc_and_idempotency_exit_0(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oa_preflight_clean_") as td:
            lab = Path(td) / "clean_study"
            lab.mkdir()

            # 1. Clean .xlsx with valid cached SUM formula & clean GRIM row
            xlsx_clean = _make_simple_xlsx(
                ["Group", "N", "Mean", "SD"],
                [["Arm_A", "10", "3.40", "1.07"], ["Arm_B", "10", "2.80", "0.92"], ["Total_N", "20", "", ""]],
                raw_cell_overrides={(3, 1): '<c r="{ref}"><f>SUM(B2:B3)</f><v>20</v></c>'},
            )
            (lab / "supp_table1.xlsx").write_bytes(xlsx_clean)

            # 2. Clean .csv SEM summary envelope
            (lab / "cfa_summary.csv").write_text(
                "Construct,Items,CR,AVE\nEngagement,4,0.84,0.57\n",
                encoding="utf-8",
            )

            # 3. Clean JATS .xml with <sup>-8</sup> exponent & upward BH-FDR exemption
            (lab / "manuscript.xml").write_text(
                "<article><body>"
                "<p>Lead GWAS signal was z = 5.60, P = 2.1 × 10<sup>−8</sup>.</p>"
                "<p>Post-hoc tests were Benjamini-Hochberg FDR adjusted across 6 endpoints; t(28) = 2.50, p = 0.049.</p>"
                "</body></article>",
                encoding="utf-8",
            )

            # 4. Clean LaTeX .tex with escaped \% and LaTeX % comment containing dummy numbers
            (lab / "results.tex").write_text(
                "Primary contrast reached $t(28) = 2.05$, $p = 0.050$ with responder rate $14/50$ ($28.0\\%$). "
                "% Draft comment ignored: F(2, 20) = 0.10, p = 0.001\n"
                "\\begin{tabular}{lrrr}\n"
                "\\toprule\n"
                "Group & N & Mean & SD \\\\\n"
                "\\midrule\n"
                "Control & 10 & 3.40 & 1.07 \\\\\n"
                "\\bottomrule\n"
                "\\end{tabular}\n",
                encoding="utf-8",
            )

            # 5. Ignored .git & .venv directories (even containing symlinks or broken files) + binary .png
            (lab / ".git").mkdir()
            (lab / ".git" / "dirty.csv").write_text("Arm,N,Percent\nBad,50,31.3%\n", encoding="utf-8")
            (lab / ".venv").mkdir()
            outside_dummy = Path(td) / "outside_venv_target.txt"
            outside_dummy.write_text("ok", encoding="utf-8")
            (lab / ".venv" / "py_link.txt").symlink_to(outside_dummy)
            (lab / "figure1.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

            md_receipt_in_dir = lab / "PREFLIGHT_RECEIPT.md"
            json_receipt = Path(td) / "receipt.json"
            mqc_json = Path(td) / "openaudit_preflight_mqc.json"

            rc, stdout_txt, stderr_txt = _run_cli(
                [
                    "preflight",
                    str(lab),
                    "--report-md",
                    str(md_receipt_in_dir),
                    "--json-out",
                    str(json_receipt),
                    "--multiqc-json",
                    str(mqc_json),
                ]
            )
            self.assertEqual(rc, 0, f"Expected exit 0 on clean lab dir: {stdout_txt}\n{stderr_txt}")
            self.assertTrue(md_receipt_in_dir.is_file() and json_receipt.is_file() and mqc_json.is_file())

            doc = json.loads(json_receipt.read_text(encoding="utf-8"))
            self.assertEqual(doc["schema"], PREFLIGHT_SCHEMA)
            self.assertEqual(doc["status"], PREFLIGHT_STATUS_PASS)
            self.assertEqual(doc["discrepancy_count"], 0)
            self.assertEqual(doc["files_scanned"], 4)
            self.assertGreaterEqual(doc["consistent_count"], 4)
            self.assertGreaterEqual(doc["benign_exempt_count"], 1)
            for inv_item in doc["files_inventory"]:
                self.assertEqual(len(inv_item["sha256"]), 64)

            # Verify MultiQC Custom Content *_mqc.json structure
            mqc_doc = json.loads(mqc_json.read_text(encoding="utf-8"))
            self.assertEqual(mqc_doc["id"], "openaudit_preflight")
            self.assertEqual(mqc_doc["plot_type"], "table")
            self.assertEqual(len(mqc_doc["data"]), 4)
            for row_v in mqc_doc["data"].values():
                self.assertEqual(row_v["status"], "PASS")

            # Verify neutral Markdown receipt has zero accusatory language & re-running inside dir is idempotent
            md_txt = md_receipt_in_dir.read_text(encoding="utf-8")
            self.assertIn("0 Bytes Uploaded", md_txt)
            for banned in ("fraud", "fabrication", "falsification", "misconduct", "p-hacking", "cheating"):
                self.assertNotIn(banned, md_txt.lower())

            rc_idem, _, _ = _run_cli(["preflight", str(lab), "--report-md", str(md_receipt_in_dir)])
            self.assertEqual(rc_idem, 0)

    def test_undeclared_mt19937_seed42_exit_1_vs_disclosed_simulation_and_plot_jitter_exit_0(self) -> None:
        mt_s42 = [f"{v:.8f}" for v in generate_reference_stream("numpy_mt19937", "rand", 42, 16)]

        with tempfile.TemporaryDirectory(prefix="oa_preflight_rng_") as td:
            base = Path(td)

            # A. Undeclared seed=42 placeholder column in .csv (even when unrelated manuscript mentions MD simulation!)
            undisc_dir = base / "undeclared_lab"
            undisc_dir.mkdir()
            (undisc_dir / "manuscript.md").write_text(
                "We performed molecular dynamics simulation of receptor docking prior to wet-lab ELISA.",
                encoding="utf-8",
            )
            (undisc_dir / "wetlab_elisa.csv").write_text(
                "Sample_ID,OD450_Reading\n" + "\n".join(f"S{i + 1},{v}" for i, v in enumerate(mt_s42)) + "\n",
                encoding="utf-8",
            )
            rc_bad_csv, out_bad_csv, _ = _run_cli(["preflight", str(undisc_dir), "--json"])
            self.assertEqual(rc_bad_csv, 1)
            doc_bad = json.loads(out_bad_csv)
            self.assertEqual(doc_bad["status"], PREFLIGHT_STATUS_DISCREPANCY)
            self.assertTrue(any(f["check_type"] == "UNDECLARED_PRNG_PLACEHOLDER" for f in doc_bad["findings"]))

            # B. Undeclared seed=42 embedded inside a Markdown pipe table -> exit 1
            md_rng = base / "binding_assay_table.md"
            md_rng.write_text(
                "| Replicate | Binding_Score |\n|---|---|\n"
                + "\n".join(f"| R{i + 1} | {v} |" for i, v in enumerate(mt_s42))
                + "\n",
                encoding="utf-8",
            )
            rc_bad_md, _, _ = _run_cli(["preflight", str(md_rng)])
            self.assertEqual(rc_bad_md, 1)

            # C. Disclosed Monte Carlo simulation via CSV header comment -> BENIGN_EXEMPT (exit 0)
            sim_csv = base / "power_table.csv"
            sim_csv.write_text(
                "# Monte Carlo synthetic power simulation (random seed = 42)\n"
                "Run,Simulated_Power\n" + "\n".join(f"{i + 1},{v}" for i, v in enumerate(mt_s42)) + "\n",
                encoding="utf-8",
            )
            rc_sim_comment, out_sim_c, _ = _run_cli(["preflight", str(sim_csv), "--json"])
            self.assertEqual(rc_sim_comment, 0)
            self.assertGreaterEqual(json.loads(out_sim_c)["benign_exempt_count"], 1)

            # D. Disclosed simulation via sibling manuscript explicitly naming the file -> BENIGN_EXEMPT (exit 0)
            sib_dir = base / "sibling_disclosed"
            sib_dir.mkdir()
            (sib_dir / "bench_data.csv").write_text(
                "Trial,Value\n" + "\n".join(f"{i + 1},{v}" for i, v in enumerate(mt_s42)) + "\n",
                encoding="utf-8",
            )
            (sib_dir / "README.md").write_text(
                "File bench_data.csv stores synthetic Monte Carlo validation draws generated with random seed 42.",
                encoding="utf-8",
            )
            rc_sib, _, _ = _run_cli(["preflight", str(sib_dir)])
            self.assertEqual(rc_sib, 0)

            # E. Orthogonal 2D Plot Jitter (.xlsx) -> BENIGN_EXEMPT (exit 0)
            r_jit = generate_reference_stream("r_mt19937", "runif", 123, 14)
            jitter_xlsx = _make_simple_xlsx(
                ["Group1_X", "Cytokine_pg_mL"],
                [[f"{1.0 + (u - 0.5) * 0.30:.6f}", f"{18.25 + idx * 1.41:.3f}"] for idx, u in enumerate(r_jit)],
            )
            jit_p = base / "strip_plot_source.xlsx"
            jit_p.write_bytes(jitter_xlsx)
            rc_jit, out_jit, _ = _run_cli(["preflight", str(jit_p), "--json"])
            self.assertEqual(rc_jit, 0)
            self.assertGreaterEqual(json.loads(out_jit)["benign_exempt_count"], 1)

    def test_xlsx_formula_errors_stat_triplets_grim_and_sem_discrepancies_exit_1(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oa_preflight_disc_") as td:
            base = Path(td)

            # 1. .xlsx with #DIV/0! error token & uncached formula
            err_xlsx = _make_simple_xlsx(
                ["A", "B", "Ratio", "UncachedSum"],
                [["10", "0", "ERR", ""]],
                raw_cell_overrides={
                    (1, 2): '<c r="{ref}" t="e"><f>A2/B2</f><v>#DIV/0!</v></c>',
                    (1, 3): '<c r="{ref}"><f>SUM(A2:B2)</f></c>',
                },
            )
            p_err_xlsx = base / "broken_formulas.xlsx"
            p_err_xlsx.write_bytes(err_xlsx)
            rc_x, out_x, _ = _run_cli(["preflight", str(p_err_xlsx), "--json"])
            self.assertEqual(rc_x, 1)
            ctypes_x = {f["check_type"] for f in json.loads(out_x)["findings"]}
            self.assertIn("OOXML_FORMULA_ERROR_TOKEN", ctypes_x)
            self.assertIn("OOXML_FORMULA_CACHE_DESYNC", ctypes_x)

            # 2. Prose downward-impossible p=0.04 inside BH-FDR paragraph (B6 monotonicity) -> exit 1
            p_stat = base / "bad_stat.md"
            p_stat.write_text(
                "All post-hoc p-values were BH-FDR adjusted. Omnibus effect was F(1, 17) = 0.78, p = 0.04.\n",
                encoding="utf-8",
            )
            rc_s, _, _ = _run_cli(["preflight", str(p_stat)])
            self.assertEqual(rc_s, 1)

            # 3. GRIM mismatch (including Row-1 title-banner .xlsx!) + SEM discrepancy + Clopper-Pearson mismatch -> exit 1
            p_grim = base / "bad_grim.csv"
            p_grim.write_text("Group,N,Mean,SD\nArm1,12,3.45,0.91\n", encoding="utf-8")
            self.assertEqual(_run_cli(["preflight", str(p_grim)])[0], 1)

            banner_grim_xlsx = _make_simple_xlsx(
                ["Supplementary Table S2. Likert Outcomes", "", "", ""],
                [["Group", "N", "Mean", "SD"], ["Arm_Banner", "12.00", "3.45", "0.91"]],
            )
            p_banner_xlsx = base / "banner_grim.xlsx"
            p_banner_xlsx.write_bytes(banner_grim_xlsx)
            self.assertEqual(_run_cli(["preflight", str(p_banner_xlsx)])[0], 1)

            p_sem = base / "bad_sem.csv"
            p_sem.write_text("Construct,Items,CR,AVE\nOverclaimed,4,0.92,0.39\n", encoding="utf-8")
            self.assertEqual(_run_cli(["preflight", str(p_sem)])[0], 1)

            p_cp = base / "bad_trial.html"
            p_cp.write_text(
                "<table><tr><th>Visit</th><th>Analyzed N</th><th>Responder %</th><th>95% CI Low</th><th>95% CI High</th></tr>"
                "<tr><td>W42</td><td>57</td><td>78.0%</td><td>65.3</td><td>87.7</td></tr></table>",
                encoding="utf-8",
            )
            self.assertEqual(_run_cli(["preflight", str(p_cp)])[0], 1)

    def test_multi_file_pass_filenames_pre_commit_compact_and_mcp_tool(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oa_preflight_hook_") as td:
            base = Path(td)
            f1 = base / "ok1.md"
            f2 = base / "ok2.csv"
            f3 = base / "bad3.txt"
            f1.write_text("Clean test: t(28) = 2.05, p = 0.050.\n", encoding="utf-8")
            f2.write_text("Group,N,Mean,SD\nControl,10,3.40,1.07\n", encoding="utf-8")
            f3.write_text("Inconsistent test: F(3, 32) = 1.613, p < 0.001.\n", encoding="utf-8")

            # Python 3.15 argparse --help format string check
            rc_h, out_h, _ = _run_cli(["preflight", "--help"])
            self.assertEqual(rc_h, 0)
            self.assertIn("--multiqc-json", out_h)

            # Multi-file pass_filenames under PRE_COMMIT=1 -> compact output
            rc_ok, out_ok, _ = _run_cli(["preflight", str(f1), str(f2)], env_overrides={"PRE_COMMIT": "1"})
            self.assertEqual(rc_ok, 0)
            self.assertTrue(out_ok.startswith("[openaudit-preflight] PASS"))

            rc_fail, out_fail, _ = _run_cli(
                ["preflight", str(f1), str(f2), str(f3)],
                env_overrides={"PRE_COMMIT": "1"},
            )
            self.assertEqual(rc_fail, 1)
            self.assertIn("[openaudit-preflight] ACTION_NEEDED", out_fail)
            self.assertIn("[DISCREPANCY] STAT_TRIPLET", out_fail)

            # MCP 21st tool `run_preflight`
            mqc_mcp = base / "mcp_mqc.json"
            mcp_resp = handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "tools/call",
                    "params": {
                        "name": "run_preflight",
                        "arguments": {
                            "paths": [str(f1), str(f2)],
                            "multiqc_json_path": str(mqc_mcp),
                        },
                    },
                }
            )
            assert mcp_resp is not None
            self.assertFalse(mcp_resp["result"]["isError"])
            mcp_doc = json.loads(mcp_resp["result"]["content"][0]["text"])
            self.assertEqual(mcp_doc["status"], PREFLIGHT_STATUS_PASS)
            self.assertEqual(mcp_doc["files_scanned"], 2)
            self.assertTrue(mqc_mcp.is_file())

    def test_security_symlink_escape_xxe_and_max_files_budget(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oa_preflight_sec_") as td:
            base = Path(td)
            outside = base / "outside_secret.csv"
            outside.write_text("Group,N,Mean\nSecret,12,3.45\n", encoding="utf-8")

            # 1. Direct symlink target -> exit 2 (SourceSecurityError)
            direct_sym = base / "sym_direct.csv"
            direct_sym.symlink_to(outside)
            with self.assertRaises(SourceSecurityError):
                run_preflight(direct_sym)
            self.assertEqual(_run_cli(["preflight", str(direct_sym)])[0], 2)

            # 2. Symlink file planted inside a scanned directory -> exit 2
            proj = base / "proj_file_sym"
            proj.mkdir()
            (proj / "clean.md").write_text("t(28) = 2.05, p = 0.050.\n", encoding="utf-8")
            (proj / "escape.csv").symlink_to(outside)
            self.assertEqual(_run_cli(["preflight", str(proj)])[0], 2)

            # 3. Symlink subdirectory planted inside a scanned directory -> exit 2
            outside_dir = base / "outside_dir"
            outside_dir.mkdir()
            (outside_dir / "a.md").write_text("ok", encoding="utf-8")
            proj_dir_sym = base / "proj_dir_sym"
            proj_dir_sym.mkdir()
            (proj_dir_sym / "sub_escape").symlink_to(outside_dir)
            self.assertEqual(_run_cli(["preflight", str(proj_dir_sym)])[0], 2)

            # 4. Symlink output path (--report-md) -> exit 2 without overwriting target
            clean_dir = base / "clean_only"
            clean_dir.mkdir()
            (clean_dir / "ok.md").write_text("t(28) = 2.05, p = 0.050.\n", encoding="utf-8")
            out_sym = base / "receipt_sym.md"
            out_sym.symlink_to(outside)
            self.assertEqual(_run_cli(["preflight", str(clean_dir), "--report-md", str(out_sym)])[0], 2)
            self.assertIn("Secret,12,3.45", outside.read_text(encoding="utf-8"))

            # 5. JATS XML XXE <!ENTITY -> exit 2
            xxe_xml = base / "evil.xml"
            xxe_xml.write_text('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "1">]><a>&x;</a>', encoding="utf-8")
            self.assertEqual(_run_cli(["preflight", str(xxe_xml)])[0], 2)

            # 6. --max-files budget exceeded -> exit 3 (ENGINE_LIMIT)
            many_dir = base / "many"
            many_dir.mkdir()
            for i in range(4):
                (many_dir / f"f{i}.md").write_text("ok\n", encoding="utf-8")
            self.assertEqual(_run_cli(["preflight", str(many_dir), "--max-files", "2"])[0], 3)

    def test_pre_commit_hooks_yaml_ci_workflow_and_jupyter_3line_templates(self) -> None:
        # 1. Validate .pre-commit-hooks.yaml
        hooks_path = REPO_ROOT / ".pre-commit-hooks.yaml"
        self.assertTrue(hooks_path.is_file())
        hooks_txt = hooks_path.read_text(encoding="utf-8")
        self.assertIn("id: openaudit-preflight", hooks_txt)
        self.assertIn("entry: openaudit preflight", hooks_txt)
        self.assertIn("language: python", hooks_txt)

        files_m = re.search(r"^\s*files:\s*(.+)$", hooks_txt, flags=re.MULTILINE)
        self.assertIsNotNone(files_m)
        hook_pat = re.compile(files_m.group(1).strip())  # type: ignore[union-attr]
        for valid_name in ("supp.xlsx", "table.csv", "data.tsv", "ms.xml", "ms.jats", "tbl.html", "paper.md", "ms.tex"):
            self.assertIsNotNone(hook_pat.search(valid_name), f"Hook pattern missed {valid_name}")
        for skipped_name in ("script.py", "figure.png", "reads.bam", "archive.zip"):
            self.assertIsNone(hook_pat.search(skipped_name), f"Hook pattern falsely matched {skipped_name}")

        # 2. Validate zero-egress GitHub Actions workflow template
        wf_path = REPO_ROOT / "examples" / "lab_preflight" / "github_actions_pre_submission.yml"
        self.assertTrue(wf_path.is_file())
        wf_txt = wf_path.read_text(encoding="utf-8")
        self.assertRegex(wf_txt, r"permissions:\s*\n\s*contents:\s*read")
        self.assertIn("openaudit preflight", wf_txt)
        self.assertNotIn("curl ", wf_txt)
        self.assertNotIn("upload-artifact", wf_txt)

        # 3. Validate root composite action.yml (zero shell-interpolated inputs.* & zero external actions) + conda recipe
        action_path = REPO_ROOT / "action.yml"
        self.assertTrue(action_path.is_file())
        action_txt = action_path.read_text(encoding="utf-8")
        self.assertIn("using: 'composite'", action_txt)
        self.assertIn('"preflight"', action_txt)
        self.assertIn("--multiqc-json", action_txt)
        # Ensure run: block never directly interpolates ${{ inputs.* }} (script-injection prevention)
        run_block = action_txt.split("run: |", 1)[1]
        self.assertNotIn("${{ inputs.", run_block)
        action_script = "\n".join(ln[8:] if ln.startswith("        ") else ln for ln in run_block.splitlines())

        conda_path = REPO_ROOT / "examples" / "lab_preflight" / "conda_forge_meta.yaml"
        self.assertTrue(conda_path.is_file())
        conda_txt = conda_path.read_text(encoding="utf-8")
        self.assertIn("noarch: python", conda_txt)
        self.assertIn("openaudit preflight --help", conda_txt)
        self.assertIn("license: MIT", conda_txt)

        # Execute composite action.yml bash block end-to-end against clean and discrepancy directories
        import subprocess
        import sys

        py3_dir = str(Path(sys.executable).parent)
        with tempfile.TemporaryDirectory(prefix="oa_action_") as td_act:
            act_base = Path(td_act)
            ok_act_dir = act_base / "ok_repo"
            ok_act_dir.mkdir()
            (ok_act_dir / "ms.md").write_text("Consistent result: t(28) = 2.05, p = 0.050.\n", encoding="utf-8")
            gh_out = act_base / "gh_output.txt"
            gh_sum = act_base / "gh_summary.md"
            gh_out.write_text("", encoding="utf-8")
            gh_sum.write_text("", encoding="utf-8")

            act_env = dict(os.environ)
            act_env.update(
                {
                    "PATH": f"{py3_dir}:{act_env.get('PATH', '')}",
                    "GITHUB_ACTION_PATH": str(REPO_ROOT),
                    "RUNNER_TEMP": str(act_base),
                    "GITHUB_OUTPUT": str(gh_out),
                    "GITHUB_STEP_SUMMARY": str(gh_sum),
                    "INPUT_TARGET": str(ok_act_dir),
                    "INPUT_MODE": "preflight",
                    "INPUT_CONTEXT": "",
                    "INPUT_POST_CHECK": "true",
                    "INPUT_MASK_AUTHOR": "true",
                    "INPUT_LANG": "en",
                    "INPUT_FAIL_BLOCKED": "true",
                }
            )
            p_act_ok = subprocess.run(["bash", "-c", action_script], env=act_env, capture_output=True, text=True)
            self.assertEqual(p_act_ok.returncode, 0, f"action.yml clean run failed: {p_act_ok.stderr}")
            self.assertIn("verdict=PREFLIGHT_PASS", gh_out.read_text(encoding="utf-8"))
            self.assertIn("OpenAudit Pre-Submission Self-Check Receipt", gh_sum.read_text(encoding="utf-8"))

            bad_act_dir = act_base / "bad_repo"
            bad_act_dir.mkdir()
            (bad_act_dir / "ms.md").write_text("Discrepant result: F(3, 32) = 1.613, p < 0.001.\n", encoding="utf-8")
            act_env["INPUT_TARGET"] = str(bad_act_dir)
            p_act_bad = subprocess.run(["bash", "-c", action_script], env=act_env, capture_output=True, text=True)
            self.assertEqual(p_act_bad.returncode, 1)

        # 4. Validate CLI reference documentation
        cli_ref = REPO_ROOT / "docs" / "CLI_REFERENCE.md"
        self.assertTrue(cli_ref.is_file())
        self.assertIn("openaudit preflight", cli_ref.read_text(encoding="utf-8"))

        # 4. Execute examples/lab_preflight/jupyter_precheck_3lines.py end-to-end
        jup_path = REPO_ROOT / "examples" / "lab_preflight" / "jupyter_precheck_3lines.py"
        self.assertTrue(jup_path.is_file())
        spec = importlib.util.spec_from_file_location("jupyter_precheck_3lines", jup_path)
        assert spec is not None and spec.loader is not None
        mod: Any = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory(prefix="oa_jup_") as td:
            ok_d = Path(td) / "nb_ok"
            ok_d.mkdir()
            (ok_d / "notes.md").write_text("Primary result: t(28) = 2.05, p = 0.050.\n", encoding="utf-8")
            rec = mod.run_notebook_preflight(ok_d)
            self.assertEqual(rec["discrepancy_count"], 0)
            self.assertTrue((ok_d / "PREFLIGHT_RECEIPT.md").is_file())

            bad_d = Path(td) / "nb_bad"
            bad_d.mkdir()
            (bad_d / "notes.md").write_text("Broken p-value: F(3, 32) = 1.613, p < 0.001.\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                mod.run_notebook_preflight(bad_d)

    def test_r1_audit_bug01_to_bug05_regressions(self) -> None:
        """Regression suite covering Studio-04 R1 PREFLIGHT-BUG-01 through PREFLIGHT-BUG-05."""
        mt_s42 = [f"{v:.8f}" for v in generate_reference_stream("numpy_mt19937", "rand", 42, 16)]

        with tempfile.TemporaryDirectory(prefix="oa_preflight_r1_") as td:
            base = Path(td)

            # PREFLIGHT-BUG-01A: `openaudit preflight --json ms.md table1.csv` must NOT consume or overwrite ms.md!
            ms_p = base / "manuscript.md"
            tb_p = base / "table1.csv"
            orig_ms = "Results claim F(3, 32) = 1.613, p < 0.001.\n"
            ms_p.write_text(orig_ms, encoding="utf-8")
            tb_p.write_text("Group,N,Mean,SD\nControl,10,3.40,1.07\n", encoding="utf-8")
            rc_b1a, out_b1a, _ = _run_cli(["preflight", "--json", str(ms_p), str(tb_p)])
            self.assertEqual(rc_b1a, 1)
            self.assertEqual(ms_p.read_text(encoding="utf-8"), orig_ms)
            self.assertEqual(json.loads(out_b1a)["files_scanned"], 2)

            # PREFLIGHT-BUG-01B: `--report-md ms.md` or overwriting an existing non-receipt file -> exit 2!
            rc_b1b, _, _ = _run_cli(["preflight", str(ms_p), "--report-md", str(ms_p)])
            self.assertEqual(rc_b1b, 2)
            self.assertEqual(ms_p.read_text(encoding="utf-8"), orig_ms)

            precious = base / "precious_notes.md"
            precious.write_text("# Important Lab Notebook\nDo not overwrite!\n", encoding="utf-8")
            rc_b1c, _, _ = _run_cli(["preflight", str(tb_p), "--report-md", str(precious)])
            self.assertEqual(rc_b1c, 2)
            self.assertIn("Do not overwrite!", precious.read_text(encoding="utf-8"))

            # PREFLIGHT-BUG-02: Existing ancestor symlink directory escape on output AND single-file input -> exit 2!
            outside_vault = base / "outside_vault"
            outside_vault.mkdir()
            vault_file = outside_vault / "vault.md"
            vault_file.write_text("UNTOUCHED_VAULT\n", encoding="utf-8")
            work_dir = base / "work"
            work_dir.mkdir()
            (work_dir / "sym_escape").symlink_to(outside_vault)

            rc_b2_out, _, _ = _run_cli(
                ["preflight", str(tb_p), "--report-md", str(work_dir / "sym_escape" / "vault.md")]
            )
            self.assertEqual(rc_b2_out, 2)
            self.assertEqual(vault_file.read_text(encoding="utf-8"), "UNTOUCHED_VAULT\n")

            rc_b2_new, _, _ = _run_cli(
                ["preflight", str(tb_p), "--report-md", str(work_dir / "sym_escape" / "new_escape.md")]
            )
            self.assertEqual(rc_b2_new, 2)
            self.assertFalse((outside_vault / "new_escape.md").exists())

            rc_b2_in, _, _ = _run_cli(["preflight", str(work_dir / "sym_escape" / "vault.md")])
            self.assertEqual(rc_b2_in, 2)

            # PREFLIGHT-BUG-03: Oncology Complete Response `CR (%)` & `CR` headers must NOT skip Clopper-Pearson / GRIM!
            onc_html = base / "oncology_cr.html"
            onc_html.write_text(
                "<table><tr><th>Arm</th><th>Analyzed N</th><th>CR (%)</th><th>95% CI Low</th><th>95% CI High</th></tr>"
                "<tr><td>Combo</td><td>57</td><td>78.0%</td><td>65.3</td><td>87.7</td></tr></table>",
                encoding="utf-8",
            )
            rc_b3a, out_b3a, _ = _run_cli(["preflight", str(onc_html), "--json"])
            self.assertEqual(rc_b3a, 1)
            self.assertIn("CLINICAL_CLOPPER_PEARSON_CI", {f["check_type"] for f in json.loads(out_b3a)["findings"]})

            onc_md = base / "grim_with_cr_col.md"
            onc_md.write_text("| Group | N | Mean | CR |\n|---|---|---|---|\n| ArmA | 3 | 0.50 | 2 |\n", encoding="utf-8")
            self.assertEqual(_run_cli(["preflight", str(onc_md)])[0], 1)

            # PREFLIGHT-BUG-04A: Generic stem `data.csv` with undeclared seed=42 must NOT match word "data" in MD prose!
            b4_dir = base / "bug04_generic_stem"
            b4_dir.mkdir()
            (b4_dir / "manuscript.md").write_text(
                "We ran a molecular dynamics simulation of receptor docking; wet-lab ELISA data were collected in triplicate.\n",
                encoding="utf-8",
            )
            (b4_dir / "data.csv").write_text(
                "Sample,OD450\n" + "\n".join(f"S{i + 1},{v}" for i, v in enumerate(mt_s42)) + "\n",
                encoding="utf-8",
            )
            rc_b4a, out_b4a, _ = _run_cli(["preflight", str(b4_dir), "--json"])
            self.assertEqual(rc_b4a, 1)
            self.assertTrue(any(f["check_type"] == "UNDECLARED_PRNG_PLACEHOLDER" for f in json.loads(out_b4a)["findings"]))

            # PREFLIGHT-BUG-04B: Mentioning "simulation" in Introduction of a single .md must NOT exempt Results table!
            b4_single_md = base / "intro_sim_results_wetlab.md"
            b4_single_md.write_text(
                "# Introduction\n\nPrior work used molecular dynamics simulation of folding.\n\n"
                + ("Background literature review sentence. " * 25)
                + "\n\n# Wet-Lab Results\n\n| Rep | Assay_Value |\n|---|---|\n"
                + "\n".join(f"| R{i + 1} | {v} |" for i, v in enumerate(mt_s42))
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(_run_cli(["preflight", str(b4_single_md)])[0], 1)

            # PREFLIGHT-BUG-05: Same-basename multi-file `exp_a/data.csv` (FAIL) + `exp_b/data.csv` (PASS) in MultiQC
            exp_a = base / "exp_a"
            exp_b = base / "exp_b"
            exp_a.mkdir()
            exp_b.mkdir()
            (exp_a / "data.csv").write_text("Group,N,Mean,SD\nBadArm,12,3.45,0.91\n", encoding="utf-8")
            (exp_b / "data.csv").write_text("Group,N,Mean,SD\nOkArm,10,3.40,1.07\n", encoding="utf-8")
            mqc_b5 = base / "bug05_mqc.json"
            rc_b5, _, _ = _run_cli(
                ["preflight", str(exp_a / "data.csv"), str(exp_b / "data.csv"), "--multiqc-json", str(mqc_b5)]
            )
            self.assertEqual(rc_b5, 1)
            mqc_b5_doc = json.loads(mqc_b5.read_text(encoding="utf-8"))
            self.assertEqual(len(mqc_b5_doc["data"]), 2)
            statuses_b5 = {row["status"] for row in mqc_b5_doc["data"].values()}
            self.assertEqual(statuses_b5, {"ACTION_NEEDED", "PASS"})


if __name__ == "__main__":
    unittest.main()
