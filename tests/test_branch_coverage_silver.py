# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Targeted branch-coverage & edge-case tests enforcing OpenSSF Silver >=92% line / >=85% branch."""

from __future__ import annotations

import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.duplicate_blocks import (
    STATUS_BENIGN_MONOTONIC_GRID,
    STATUS_INFO_COHORT_REPLOT,
    STATUS_TIER2_TRIAGE,
    classify_duplicate_block,
    is_monotonic_axis_grid,
    scan_duplicate_blocks,
)
from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    _constructive_sprite_hillclimb,
    _exact_q_parity_interval,
    _nearest_disp_for_sum,
    _solve_bounded_exact_dfs,
    check_grim,
    check_grim_grimmer_sprite,
    check_grimmer,
    check_sprite_feasibility,
    parse_summary_table_text,
)
from truthlens_openaudit.lint import lint_source_path, render_lint_markdown
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    auto_align_and_diff_workbooks,
    infer_decimals_from_numfmt_code,
    inspect_pdf_bytes,
    parse_xlsx_bytes,
    parse_xlsx_file,
    validate_ooxml_zip_safety,
)
from truthlens_openaudit.post_correction import VERDICT_BLOCKED, VERDICT_READY, _eval_simple_formula, run_post_correction_check
from truthlens_openaudit.t0_snapshot import (
    _der_len,
    create_t0_snapshot,
    create_t0_snapshot_from_bytes,
    diff_t0_snapshots,
)

from tests.test_openaudit_core import build_xlsx_bytes


class TestSilverBranchCoverage(unittest.TestCase):
    def test_duplicate_blocks_full_scanner_all_branches(self) -> None:
        # Geometric progression, non-monotonic rejection, short sequence (<3), axis-header monotonic
        self.assertFalse(is_monotonic_axis_grid([1.0, 2.0]))
        self.assertFalse(is_monotonic_axis_grid([1.0, 3.0, 2.0]))
        self.assertTrue(is_monotonic_axis_grid([1.0, 2.0, 4.0, 8.0]))
        self.assertTrue(is_monotonic_axis_grid([0.0, 0.5, 2.5, 10.0], hdr_a="Time (h)"))
        self.assertFalse(is_monotonic_axis_grid([0.0, 0.5, 2.5, 10.0], hdr_a="Alpha", hdr_b="Beta"))

        # Empty headers & empty values edge cases
        c_empty = classify_duplicate_block(
            sheet_a="Fig 1", header_a="", sheet_b="Fig 2", header_b="",
            raw_values=["12.34567", "19.87654", "15.43219"],
            float_values=[12.34567, 19.87654, 15.43219],
            start_idx_a=1, start_idx_b=1,
        )
        self.assertEqual(c_empty["status"], STATUS_TIER2_TRIAGE)

        # Full workbook scan exercising multi-sheet maximal run extension (>3), all 5 benign classes & max_findings cap
        raw = build_xlsx_bytes(
            [
                (
                    "Fig 1",
                    1,
                    [
                        [("str", "Voltage (mV)", None, 0), ("str", "WT", None, 0), ("str", "DrugA", None, 0), ("str", "p", None, 0), ("str", "padj", None, 0)],
                        [("num", "-100", None, 0), ("num", "12.34567", None, 0), ("num", "41.82731", None, 0), ("num", "0.01234", None, 0), ("num", "0.01234", None, 0)],
                        [("num", "-80", None, 0), ("num", "8.91234", None, 0), ("num", "39.14628", None, 0), ("num", "0.02345", None, 0), ("num", "0.02345", None, 0)],
                        [("num", "-60", None, 0), ("num", "15.67891", None, 0), ("num", "48.39204", None, 0), ("num", "0.03456", None, 0), ("num", "0.03456", None, 0)],
                        [("num", "-40", None, 0), ("num", "7.23456", None, 0), ("num", "37.61845", None, 0), ("num", "0.04567", None, 0), ("num", "0.04567", None, 0)],
                        [("num", "-20", None, 0), ("num", "19.45678", None, 0), ("num", "52.91823", None, 0), ("num", "0.05678", None, 0), ("num", "0.05678", None, 0)],
                        [("num", "0", None, 0), ("num", "14.12345", None, 0), ("num", "61.47291", None, 0), ("num", "0.06789", None, 0), ("num", "0.06789", None, 0)],
                    ],
                ),
                (
                    "ED Fig 2",
                    2,
                    [
                        [("str", "Voltage (mV)", None, 0), ("str", "WT-Female", None, 0), ("str", "PlaceboZ", None, 0)],
                        [("num", "-100", None, 0), ("num", "12.34567", None, 0), ("num", "41.82731", None, 0)],
                        [("num", "-80", None, 0), ("num", "8.91234", None, 0), ("num", "39.14628", None, 0)],
                        [("num", "-60", None, 0), ("num", "15.67891", None, 0), ("num", "48.39204", None, 0)],
                        [("num", "-40", None, 0), ("num", "7.23456", None, 0), ("num", "37.61845", None, 0)],
                        [("num", "-20", None, 0), ("num", "19.45678", None, 0), ("num", "52.91823", None, 0)],
                        [("num", "0", None, 0), ("num", "14.12345", None, 0), ("num", "61.47291", None, 0)],
                    ],
                ),
                ("EmptySheet", 3, []),
            ]
        )
        wb = parse_xlsx_bytes(raw, filename="dup.xlsx")
        res = scan_duplicate_blocks([wb])
        self.assertEqual(res["tier1_auto_alerts"], 0)
        self.assertGreaterEqual(res["suppressed_benign_count"], 2)
        self.assertGreaterEqual(res["info_shared_cohort_replot_count"], 1)
        self.assertGreaterEqual(res["tier2_manual_triage_count"], 1)

        # Verify max_findings cap branch
        capped = scan_duplicate_blocks([wb], max_findings=1)
        self.assertEqual(capped["total_candidate_blocks"], 1)

    def test_grim_grimmer_sprite_dfs_hillclimb_and_table_branches(self) -> None:
        # 1. Exact DFS infeasibility inside [Q_min, Q_max] with valid parity: n=3, S=9, L=1, U=5, Q=31!
        sp_dfs_inf = check_sprite_feasibility(n=3, target_sum=9, target_sum_sq=31, scale_min=1, scale_max=5)
        self.assertFalse(sp_dfs_inf["feasible"])
        self.assertTrue(sp_dfs_inf["exact_proof"])
        self.assertEqual(sp_dfs_inf["status"], "INFEASIBLE_EXACT")

        # 2. DFS budget truncation + constructive hillclimb fallback!
        # Construct large N=25 vector on [1, 5] where max_nodes=1 forces DFS truncation -> hillclimb succeeds!
        xs = [1] * 10 + [3] * 5 + [5] * 10
        s_t = sum(xs)
        q_t = sum(x * x for x in xs)
        sp_hc = check_sprite_feasibility(n=25, target_sum=s_t, target_sum_sq=q_t, scale_min=1, scale_max=5, max_nodes=1)
        self.assertTrue(sp_hc["feasible"])
        self.assertEqual(len(sp_hc["witness_vector"]), 25)
        self.assertIsNotNone(_constructive_sprite_hillclimb(25, s_t, q_t, 1, 5))
        # Direct constructive hillclimb exact-match at start (uniform vector)
        self.assertEqual(_constructive_sprite_hillclimb(4, 8, 16, 1, 5), [2, 2, 2, 2])
        # Direct DFS truncated when hillclimb also cannot solve (impossible parity/gap with max_nodes=1 on larger infeasible Q)
        ok_d, w_d, exact_d, _nodes = _solve_bounded_exact_dfs(10, 30, 102, 1, 5, max_nodes=1)
        self.assertFalse(ok_d)
        self.assertIsNone(w_d)
        self.assertFalse(exact_d)

        # 3. Direct helper edge cases: denom <= 0, k > 1 scaled witness, negative mean, zero SD
        from decimal import Decimal

        self.assertIsNone(_exact_q_parity_interval(n=1, k=1, s_int=1, target_disp=Decimal("0"), d_disp=2, dispersion_kind="SD", ddof=1, rounding_mode="ROUND_HALF_UP"))
        self.assertEqual(_nearest_disp_for_sum(n=1, k=1, s_int=1, target_disp=Decimal("0"), d_disp=2, dispersion_kind="SD", ddof=1), (None, None))
        sp_k2 = check_sprite_feasibility(n=4, target_sum=16, target_sum_sq=64, scale_min=1, scale_max=5, items_per_scale=2)
        self.assertTrue(sp_k2["feasible"])
        self.assertEqual(sp_k2["witness_vector"], [2.0, 2.0, 2.0, 2.0])

        # Negative mean GRIM & zero SD GRIMMER
        self.assertEqual(check_grim("-1.50", 4)["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(check_grimmer("3.00", "0.00", 5)["status"], GRIM_STATUS_CONSISTENT)
        # SPRITE exact-infeasible across all GRIMMER pairs -> promotes overall status to GRANULARITY_MISMATCH
        # mean=3.00, n=3, SD=1.00 -> S=9, Q=29 ([2,3,4], SD=1.00) is feasible on [1,5] but INFEASIBLE on [3,5]!
        # Wait: on [3,5] with S=9, only [3,3,3] (Q=27, SD=0) is possible!
        res_tight = check_grim_grimmer_sprite(mean="3.00", n=3, dispersion="1.00", scale_min=3, scale_max=5)
        self.assertEqual(res_tight["grimmer"]["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(res_tight["sprite"]["status"], "INFEASIBLE_EXACT")
        self.assertEqual(res_tight["status"], GRIM_STATUS_MISMATCH)

        # Rounding-dependent GRIM only (no dispersion) & SPRITE budget-limited via tiny max_total_nodes
        res_rd = check_grim_grimmer_sprite(mean="0.12", n=8)
        self.assertEqual(res_rd["status"], GRIM_STATUS_ROUNDING_DEPENDENT)
        res_node_cap = check_grim_grimmer_sprite(
            mean="3.00", n=15, dispersion="1.15", scale_min=1, scale_max=5, max_total_nodes=1
        )
        self.assertIn(res_node_cap["sprite"]["status"], {"FEASIBLE", GRIM_STATUS_INCONCLUSIVE_BUDGET})

        # Table text parser edge cases: empty text, single line, semicolon, Mean (SD), Mean +/- SEM, unparseable row
        self.assertEqual(parse_summary_table_text(""), [])
        self.assertEqual(parse_summary_table_text("HeaderOnly"), [])
        rows_semi = parse_summary_table_text("Label,Mean (SD),N\nG1,3.00 (1.58),5\nG2,not_combined,5\nG3,,5\n")
        self.assertGreaterEqual(len(rows_semi), 1)
        rows_sem = parse_summary_table_text("Group,Mean,SEM,N\nA,3.00,0.71,5\n")
        self.assertEqual(rows_sem[0]["dispersion_kind"], "SEM")

    def test_lint_ooxml_post_correction_t0_cli_mcp_remaining_branches(self) -> None:
        # 1. _der_len multi-byte (>=128) & T0 snapshot enable_tsa=True mocked + size limit
        self.assertEqual(_der_len(200), bytes([0x81, 200]))
        with mock.patch("urllib.request.urlopen", side_effect=OSError("net_down")):
            snap_tsa = create_t0_snapshot_from_bytes([("a.pdf", b"%PDF-1.7\n%%EOF\n")], enable_tsa=True)
            self.assertEqual(snap_tsa["rfc3161"]["status"], "LOCAL_CLOCK_FALLBACK")

        # T0 diff REMOVED_COLUMN + identical files
        b_2col = build_xlsx_bytes([("S1", 1, [[("num", "1", None, 0), ("num", "2", None, 0)]])])
        b_1col = build_xlsx_bytes([("S1", 1, [[("num", "1", None, 0)]])])
        d_rem = diff_t0_snapshots(
            create_t0_snapshot_from_bytes([("f.xlsx", b_2col)]),
            create_t0_snapshot_from_bytes([("f.xlsx", b_1col)]),
        )
        self.assertEqual(d_rem["modified_columns"][0]["change_kind"], "REMOVED_COLUMN")

        # 2. OOXML corrupted deflate stream caught as SourceSecurityError (fuzzer regression!)
        valid_b = build_xlsx_bytes([("S1", 1, [[("num", "1", None, 0)]])])
        # Corrupt compressed bytes inside the zip payload while keeping central directory headers parseable or bad zip
        corrupted = bytearray(valid_b)
        corrupted[40] ^= 0xFF
        with self.assertRaises(SourceSecurityError):
            parse_xlsx_bytes(bytes(corrupted))

        # 3. OOXML oversized byte guards & numFmt edge cases & exact-match cross-sheet pair
        with self.assertRaises(SourceSecurityError):
            validate_ooxml_zip_safety(b"x" * (MAX_UPLOAD_FILE_BYTES + 1))
        with self.assertRaises(SourceSecurityError):
            inspect_pdf_bytes(b"x" * (MAX_UPLOAD_FILE_BYTES + 1))
        self.assertIsNone(infer_decimals_from_numfmt_code(""))
        self.assertIsNone(infer_decimals_from_numfmt_code("abc"))
        self.assertEqual(infer_decimals_from_numfmt_code("0."), 0)
        wb_exact_a = parse_xlsx_bytes(valid_b, filename="a.xlsx")
        wb_exact_b = parse_xlsx_bytes(valid_b, filename="b.xlsx")
        al = auto_align_and_diff_workbooks([wb_exact_a, wb_exact_b])
        self.assertEqual(al["cross_sheet_exact_pairs"], 1)

        # 4. post_correction formula evaluator edge cases (empty, unknown fn, empty range, div by 0, Mean mismatch)
        self.assertIsNone(_eval_simple_formula("", {}))
        self.assertIsNone(_eval_simple_formula("VLOOKUP(A1,B1:C2,2,0)", {}))
        self.assertIsNone(_eval_simple_formula("SUM(A1:A3)", {}))
        self.assertIsNone(_eval_simple_formula("A1/B1", {(1, 1): {"is_num": True, "val": 10.0}, (1, 2): {"is_num": True, "val": 0.0}}))
        self.assertIsNone(_eval_simple_formula("A1+B1", {}))

        # 5. lint_source_path with combined Mean ± SD in xlsx, SEM in xlsx, list JSON, single-object JSON, non-dict JSON
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            x_comb = root / "comb.xlsx"
            x_comb.write_bytes(
                build_xlsx_bytes(
                    [
                        (
                            "Combined",
                            1,
                            [
                                [("str", "Group", None, 0), ("str", "Mean ± SD", None, 0), ("str", "N", None, 0)],
                                [("str", "A", None, 0), ("str", "3.00 ± 1.58", None, 0), ("num", "5", None, 0)],
                                [("str", "B", None, 0), ("str", "3.00", None, 0), ("num", "5", None, 0)],
                            ],
                        ),
                        (
                            "WithSEM",
                            2,
                            [
                                [("str", "Mean", None, 0), ("str", "SEM", None, 0), ("str", "N", None, 0)],
                                [("num", "3", None, 1), ("num", "0.71", None, 1), ("num", "5", None, 0)],
                            ],
                        ),
                        ("Blank", 3, []),
                    ]
                )
            )
            rep_x = lint_source_path(x_comb, mask_personal_author=True, post_correction_check=True)
            self.assertEqual(rep_x["summary"]["granularity_checked"], 3)
            self.assertEqual(rep_x["post_correction_check"]["verdict"], VERDICT_READY)
            self.assertIn("通过", render_lint_markdown(rep_x, lang="zh"))

            j_list = root / "list.json"
            j_list.write_text(json.dumps([{"mean": "3.00", "sd": "1.58", "n": 5}, "skip_me"]), encoding="utf-8")
            self.assertEqual(lint_source_path(j_list)["summary"]["granularity_checked"], 1)

            j_single = root / "single.json"
            j_single.write_text(json.dumps({"mean": "3.00", "n": 5}), encoding="utf-8")
            self.assertEqual(lint_source_path(j_single)["summary"]["granularity_checked"], 1)

            j_other = root / "scalar.json"
            j_other.write_text(json.dumps(42), encoding="utf-8")
            rep_empty = lint_source_path(j_other)
            self.assertEqual(rep_empty["summary"]["granularity_checked"], 0)
            self.assertIn("Epistemic Boundary", render_lint_markdown(rep_empty, lang="en"))
            self.assertIn("客观认知边界", render_lint_markdown(rep_empty, lang="zh"))

            # 6. CLI `mcp` subcommand + `python -m truthlens_openaudit` + MCP single SEM tool
            fake_in = io.StringIO('{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"check_grim_grimmer_sprite","arguments":{"mean":"3.00","sem":"0.71","n":5}}}\n')
            fake_out = io.StringIO()
            with mock.patch("sys.stdin", fake_in), mock.patch("sys.stdout", fake_out):
                self.assertEqual(cli_main(["mcp"]), 0)
            self.assertIn("CONSISTENT", fake_out.getvalue())

            # Exercise __main__.py cleanly
            with mock.patch.object(sys, "argv", ["openaudit"]), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    runpy.run_module("truthlens_openaudit", run_name="__main__")
                self.assertEqual(cm.exception.code, 0)

            # MCP batch with non-dict entry skipped & single sd path
            r_batch = handle_jsonrpc_request(
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "check_grim_grimmer_sprite", "arguments": {"entries": ["bad", {"mean": "3.00", "sd": "1.58", "n": 5}]}}}
            )
            self.assertFalse(r_batch["result"]["isError"])

            # parse_xlsx_file size limit check via mock stat
            with mock.patch.object(Path, "stat") as m_st:
                m_st.return_value.st_mode = 0o100644
                m_st.return_value.st_size = MAX_UPLOAD_FILE_BYTES + 1
                with self.assertRaises(SourceSecurityError):
                    parse_xlsx_file(x_comb)
                with self.assertRaises(SourceSecurityError):
                    create_t0_snapshot(x_comb)


if __name__ == "__main__":
    unittest.main()
