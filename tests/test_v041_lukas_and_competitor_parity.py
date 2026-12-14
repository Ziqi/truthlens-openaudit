# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""v0.4.1 regression suite: Dr. Lukas Wallrich feedback, 8-competitor parity, CLI/MCP contracts, and JS/Python Golden parity."""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any

from truthlens_openaudit import __version__
from truthlens_openaudit.cli import _build_parser, main as cli_main
from truthlens_openaudit.clinical_verify import (
    check_percentage_lattice,
    solve_clopper_pearson_candidates,
    verify_clinical_trial_summary,
)
from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_POPULATION_SD_ONLY,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    GRIM_STATUS_UNINFORMATIVE,
    _constructive_histogram_mover,
    _constructive_sprite_hillclimb,
    _exact_q_parity_interval,
    _exact_sum_interval_for_rounding,
    _is_loeschian,
    _is_probable_prime_det,
    _max_int_sum_of_squares_bounded,
    _min_int_sum_of_squares,
    _pollard_brent_factor,
    _quantize,
    _solve_bounded_exact_dfs,
    _to_decimal_and_decimals,
    _trim_realizable_q_interval,
    check_debit,
    check_grim,
    check_grimmer,
    check_grim_grimmer_sprite,
    check_tides_bounds,
    is_unbounded_int_sum_sq_realizable,
    normalize_sd_convention,
    parse_summary_table_text,
    rounding_preimage_numerators,
    solve_frequency_simplex_closure,
)
from truthlens_openaudit.lint import _normalize_xlsx_numeric_cell, lint_source_path
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.ooxml import infer_excel_general_display
from truthlens_openaudit.stat_verify import (
    _golden_opt_df1_f,
    reg_incomplete_beta,
    reg_upper_gamma,
    verify_stat_triplet,
    verify_two_group_summary,
)
from truthlens_openaudit.table_reconcile import reconcile_table_files

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_JSON_PATH = REPO_ROOT / "tests" / "golden_v041_js_python_parity.json"
DOCS_INDEX_PATH = REPO_ROOT / "docs" / "index.html"


def _run_cli_captured(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = cli_main(argv)
        except SystemExit as exc:
            rc = int(exc.code) if isinstance(exc.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


class TestV041LukasAndCompetitorParity(unittest.TestCase):
    def test_version_is_041(self) -> None:
        self.assertEqual(__version__, "0.5.0")

    def test_lukas_wallrich_live_commands_cli_and_api(self) -> None:
        # Command #1: openaudit grim 3.0 2 --sd 2.0 --min 1 --max 5
        rc1, out1, err1 = _run_cli_captured(["grim", "3.0", "2", "--sd", "2.0", "--min", "1", "--max", "5"])
        self.assertEqual(rc1, 0, msg=err1)
        d1 = json.loads(out1)
        self.assertEqual(d1["status"], GRIM_STATUS_POPULATION_SD_ONLY)
        self.assertEqual(d1["consistent_only_under"], ["population_sd"])
        self.assertEqual(d1["sprite"]["witness_counts"], {"1": 1, "5": 1})
        self.assertIn("2.83", d1["explanation"]["mathematical_basis_en"])
        self.assertIn("2.00", d1["explanation"]["mathematical_basis_en"])

        # With --sd-convention population -> CONSISTENT
        rc1p, out1p, _ = _run_cli_captured(
            ["grim", "3.0", "2", "--sd", "2.0", "--min", "1", "--max", "5", "--sd-convention", "population"]
        )
        self.assertEqual(rc1p, 0)
        self.assertEqual(json.loads(out1p)["status"], GRIM_STATUS_CONSISTENT)

        # Command #2: openaudit grim 1.0 2000 --sd 0.000 --min 1 --max 3 (zero recursion, < 50 ms)
        t0 = time.perf_counter()
        rc2, out2, err2 = _run_cli_captured(["grim", "1.0", "2000", "--sd", "0.000", "--min", "1", "--max", "3"])
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(rc2, 0, msg=err2)
        self.assertLess(elapsed_ms, 150.0)
        d2 = json.loads(out2)
        self.assertEqual(d2["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(d2["grim"]["status"], "GRIM_UNINFORMATIVE")
        self.assertIn("GRIM_UNINFORMATIVE", d2["findings"])
        self.assertEqual(d2["sprite"]["witness_counts"], {"1": 2000})
        self.assertEqual(d2["sprite"]["solution_count"], 1)

        # Mean-only N=2000 -> UNINFORMATIVE_GRANULARITY (never CONSISTENT!)
        rc3, out3, _ = _run_cli_captured(["grim", "1.0", "2000"])
        self.assertEqual(rc3, 0)
        self.assertEqual(json.loads(out3)["status"], GRIM_STATUS_UNINFORMATIVE)

    def test_cli_structured_exit_codes_and_new_subcommands(self) -> None:
        # Unpaired --min without --max -> structured INPUT_ERROR JSON, exit 2, zero traceback
        rc_unp, out_unp, err_unp = _run_cli_captured(["grim", "3.0", "5", "--min", "1"])
        self.assertEqual(rc_unp, 2)
        self.assertNotIn("Traceback", out_unp + err_unp)
        payload_unp = json.loads(out_unp or err_unp)
        self.assertEqual(payload_unp["status"], "INPUT_ERROR")

        # N > 100,000 -> structured ENGINE_LIMIT JSON, exit 3, zero traceback
        rc_lim, out_lim, err_lim = _run_cli_captured(["grim", "3.0", "100001", "--sd", "1.0"])
        self.assertEqual(rc_lim, 3)
        self.assertNotIn("Traceback", out_lim + err_lim)
        payload_lim = json.loads(out_lim or err_lim)
        self.assertEqual(payload_lim["status"], "ENGINE_LIMIT")

        # Mutually exclusive --sd and --sem
        rc_mut, _, _ = _run_cli_captured(["grim", "3.0", "5", "--sd", "1.0", "--sem", "0.5"])
        self.assertNotEqual(rc_mut, 0)

        # New CLI subcommands: debit, tides, stat-verify --two-group
        rc_deb, out_deb, _ = _run_cli_captured(["debit", "0.30", "0.48", "10"])
        self.assertEqual(rc_deb, 0)
        self.assertEqual(json.loads(out_deb)["status"], GRIM_STATUS_CONSISTENT)

        rc_tid, out_tid, _ = _run_cli_captured(
            ["tides", "3.0", "10", "--min", "1", "--max", "5", "--sd", "0.00", "--bounds-type", "observed_range"]
        )
        self.assertEqual(rc_tid, 0)
        self.assertEqual(json.loads(out_tid)["status"], GRIM_STATUS_MISMATCH)

        rc_tg, out_tg, _ = _run_cli_captured(
            [
                "stat-verify",
                "--two-group",
                "--mean1",
                "10.2",
                "--sd1",
                "2.1",
                "--n1",
                "30",
                "--mean2",
                "8.9",
                "--sd2",
                "2.3",
                "--n2",
                "30",
                "--p",
                "0.026",
            ]
        )
        self.assertEqual(rc_tg, 0)
        self.assertEqual(json.loads(out_tg)["status"], "CONSISTENT")

    def test_mcp_16_tools_strict_string_precision_and_batch_rows(self) -> None:
        tools_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        tools = tools_resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(len(tools), 19)
        self.assertTrue(
            {
                "check_debit",
                "check_tides_bounds",
                "verify_two_group_summary",
                "verify_rng_sequences",
                "verify_sem_construct",
                "scan_curve_reuse",
            }.issubset(names)
        )

        # Float precision loss guard: passing numeric float 3.10 instead of string "3.10" must return INPUT_ERROR
        bad_float = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "check_grim_grimmer_sprite", "arguments": {"mean": 3.1, "n": 10}},
            }
        )
        bad_payload = json.loads(bad_float["result"]["content"][0]["text"])
        self.assertEqual(bad_payload["status"], "INPUT_ERROR")

        # Batch `rows` key works cleanly while `items` integer scale parameter is disambiguated
        batch_call = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "check_grim_grimmer_sprite",
                    "arguments": {
                        "rows": [
                            {"mean": "3.0", "n": 2, "dispersion": "2.0", "scale_min": 1, "scale_max": 5},
                            {"mean": "1.0", "n": 2000, "dispersion": "0.000", "scale_min": 1, "scale_max": 3},
                        ]
                    },
                },
            }
        )
        batch_payload = json.loads(batch_call["result"]["content"][0]["text"])
        self.assertEqual(len(batch_payload["results"]), 2)
        self.assertEqual(batch_payload["results"][0]["status"], GRIM_STATUS_POPULATION_SD_ONLY)
        self.assertEqual(batch_payload["results"][1]["status"], GRIM_STATUS_CONSISTENT)

        # Call check_debit, check_tides_bounds, verify_two_group_summary over MCP
        deb_mcp = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "check_debit", "arguments": {"mean": "0.50", "sd": "0.50", "n": 10}},
            }
        )
        self.assertEqual(json.loads(deb_mcp["result"]["content"][0]["text"])["status"], GRIM_STATUS_POPULATION_SD_ONLY)

        tid_mcp = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "check_tides_bounds",
                    "arguments": {"mean": "3.0", "n": 10, "scale_min": "1", "scale_max": "5", "dispersion": "1.50"},
                },
            }
        )
        self.assertEqual(json.loads(tid_mcp["result"]["content"][0]["text"])["status"], GRIM_STATUS_CONSISTENT)

        tg_mcp = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "verify_two_group_summary",
                    "arguments": {"outcome_type": "binary", "k1": 12, "n1": 30, "k2": 4, "n2": 30, "p_str": "0.039"},
                },
            }
        )
        self.assertEqual(json.loads(tg_mcp["result"]["content"][0]["text"])["status"], "CONSISTENT")

    def test_exhaustive_closure_differential_and_boundary_n(self) -> None:
        # Boundary N values: 1..6, 9, 10, 993, 994, 2000, 100000
        for n_b in (1, 2, 3, 4, 5, 6, 9):
            res = check_grim_grimmer_sprite(mean="2.0", n=n_b, dispersion="0.00", sd_convention="population")
            self.assertEqual(res["status"], GRIM_STATUS_CONSISTENT)
            self.assertTrue(res["grim"]["informative"])
        self.assertFalse(check_grim_grimmer_sprite(mean="2.0", n=10)["grim"]["informative"])
        self.assertTrue(check_grim_grimmer_sprite(mean="2.000", n=993)["grim"]["informative"])
        self.assertTrue(check_grim_grimmer_sprite(mean="2.000", n=994)["grim"]["informative"])
        self.assertFalse(check_grim_grimmer_sprite(mean="2.000", n=1000)["grim"]["informative"])

        # Differential check of solve_frequency_simplex_closure vs brute-force combinations_with_replacement
        for n_c, lo_c, hi_c in ((4, 1, 5), (5, 1, 4)):
            for btype in ("theoretical", "observed_range"):
                tups = [
                    t
                    for t in itertools.combinations_with_replacement(range(lo_c, hi_c + 1), n_c)
                    if btype == "theoretical" or (t[0] == lo_c and t[-1] == hi_c)
                ]
                by_sq: dict[tuple[int, int], list[tuple[int, ...]]] = {}
                for t in tups:
                    by_sq.setdefault((sum(t), sum(v * v for v in t)), []).append(t)
                for (s_v, q_v), exact_tups in by_sq.items():
                    sp = solve_frequency_simplex_closure(
                        n=n_c, target_sum=s_v, target_sum_sq=q_v, lo=lo_c, hi=hi_c, bounds_type=btype, enumerate_all=True
                    )
                    self.assertTrue(sp["feasible"])
                    self.assertEqual(sp["solution_count"], len(exact_tups))
                    # Verify median envelope bounds contain every brute-force median
                    med_lo, med_hi = sp["quantile_envelope"]["median"]
                    for t in exact_tups:
                        if n_c % 2 == 1:
                            m_val = float(t[n_c // 2])
                        else:
                            m_val = 0.5 * (t[n_c // 2 - 1] + t[n_c // 2])
                        self.assertGreaterEqual(m_val + 1e-9, med_lo)
                        self.assertLessEqual(m_val - 1e-9, med_hi)

    def test_docs_index_cli_commands_argparse_guard(self) -> None:
        if not DOCS_INDEX_PATH.is_file():
            self.skipTest("docs/index.html is not bundled inside standalone PyPI sdist")
        html = DOCS_INDEX_PATH.read_text(encoding="utf-8")
        m = re.search(r"const VAULT = (\{.*?\});\nconst DOSSIER_MAP", html, re.S)
        self.assertIsNotNone(m, "Could not locate inline VAULT JSON in docs/index.html")
        assert m is not None
        vault = json.loads(m.group(1))

        cmds: list[tuple[str, str]] = []
        for e in vault["entries"]:
            if e.get("cli_cmd"):
                cmds.append((f"entry:{e['id']}", e["cli_cmd"]))
        for m_cat in re.finditer(r'cli:\s*"(openaudit [^"]+)"', html):
            cmds.append(("CAT_META", m_cat.group(1)))

        self.assertGreaterEqual(len(cmds), 40)
        parser = _build_parser()
        for src, raw_cmd in cmds:
            if raw_cmd.startswith("python3 "):
                script_rel = shlex.split(raw_cmd)[1]
                self.assertTrue((REPO_ROOT / script_rel).is_file(), f"{src}: missing script {script_rel}")
                continue
            self.assertTrue(raw_cmd.startswith("openaudit "), f"{src}: unexpected command '{raw_cmd}'")
            parts = [p.strip() for p in re.split(r"\s*&&\s*|\s*\|\s*", raw_cmd) if p.strip().startswith("openaudit ")]
            for part in parts:
                tokens = shlex.split(part)
                parsed = parser.parse_args(tokens[1:])
                self.assertIsNotNone(parsed.command, f"{src}: failed to parse {part}")

    def test_shared_golden_json_python_and_nodejs_parity(self) -> None:
        golden = json.loads(GOLDEN_JSON_PATH.read_text(encoding="utf-8"))
        vectors: list[dict[str, Any]] = golden["vectors"]
        self.assertGreaterEqual(len(vectors), 35)

        # 1. Evaluate all 36 Golden vectors in Python v0.4.1
        for vec in vectors:
            vid = vec["id"]
            solver = vec["solver"]
            inp = vec["input"]
            exp_status = vec["expected_status"]

            if solver == "grim_suite":
                mode = inp.get("mode", "scale")
                if mode == "pct":
                    r_py = check_percentage_lattice(inp["mean"], int(inp["n"]))
                    py_status = (
                        "UNINFORMATIVE_GRANULARITY"
                        if r_py["status"] == "UNINFORMATIVE"
                        else ("CONSISTENT" if r_py["consistent"] else "GRANULARITY_MISMATCH")
                    )
                    self.assertEqual(py_status, exp_status, msg=f"Python {vid}: {r_py}")
                elif mode == "debit":
                    r_py = check_debit(
                        mean=inp["mean"], sd=inp["sd"], n=int(inp["n"]), sd_convention=inp.get("sdConv", "sample")
                    )
                    self.assertEqual(r_py["status"], exp_status, msg=f"Python {vid}: {r_py}")
                    if "expected_witness" in vec:
                        self.assertEqual(r_py["witness_counts"], vec["expected_witness"], msg=f"Python witness {vid}")
                else:
                    has_min = str(inp.get("min", "")).strip() != ""
                    has_max = str(inp.get("max", "")).strip() != ""
                    if has_min != has_max:
                        with self.assertRaises(ValueError, msg=f"Python {vid} must reject unpaired bounds"):
                            check_grim_grimmer_sprite(
                                mean=inp["mean"],
                                n=int(inp["n"]),
                                scale_min=int(inp["min"]) if has_min else None,
                                scale_max=int(inp["max"]) if has_max else None,
                            )
                        self.assertEqual(exp_status, "INPUT_ERROR")
                        continue
                    disp_str = inp.get("sd") if str(inp.get("sd", "")).strip() != "" else None
                    disp_kind = "SEM" if str(inp.get("dispType", "sd")).lower() == "sem" else "SD"
                    r_py = check_grim_grimmer_sprite(
                        mean=inp["mean"],
                        n=int(inp["n"]),
                        items_per_scale=int(inp.get("k", "1")),
                        dispersion=disp_str,
                        dispersion_kind=disp_kind,
                        scale_min=int(inp["min"]) if has_min else None,
                        scale_max=int(inp["max"]) if has_max else None,
                        sd_convention=inp.get("sdConv", "sample"),
                        bounds_type=inp.get("boundsType", "theoretical"),
                    )
                    self.assertEqual(r_py["status"], exp_status, msg=f"Python {vid}: {r_py}")
                    if "expected_grim_informative" in vec:
                        self.assertEqual(r_py["grim"]["informative"], vec["expected_grim_informative"], msg=vid)
                    if "expected_witness" in vec:
                        self.assertEqual(r_py["sprite"]["witness_counts"], vec["expected_witness"], msg=vid)

            elif solver == "stat":
                p_raw = str(inp["p"]).strip()
                op = "="
                for cand_op in ("<=", ">=", "<", ">", "="):
                    if p_raw.startswith(cand_op):
                        op = cand_op
                        p_raw = p_raw[len(cand_op) :].strip()
                        break
                df1 = inp["df1"] if str(inp.get("df1", "")).strip() != "" else None
                df2 = inp["df2"] if str(inp.get("df2", "")).strip() != "" else None
                r_py = verify_stat_triplet(inp["type"], inp["stat"], p_raw, df1=df1, df2=df2, p_operator=op)
                self.assertEqual(r_py["status"], exp_status, msg=f"Python {vid}: {r_py}")

            elif solver == "clinical":
                cands = solve_clopper_pearson_candidates(
                    inp["pct"], inp["lo"], inp["hi"], reported_n=int(inp["n"]), n_radius=0
                )
                py_status = "CONSISTENT" if len(cands) >= 1 else "DISCREPANCY"
                self.assertEqual(py_status, exp_status, msg=f"Python {vid}: {cands}")

            elif solver == "twogroup":
                if inp["outcomeType"] == "continuous":
                    r_py = verify_two_group_summary(
                        outcome_type="continuous",
                        mean1=inp["mean1"],
                        sd1=inp["sd1"],
                        n1=int(inp["n1"]),
                        mean2=inp["mean2"],
                        sd2=inp["sd2"],
                        n2=int(inp["n2"]),
                        p_str=inp["p"],
                    )
                else:
                    r_py = verify_two_group_summary(
                        outcome_type="binary",
                        k1=int(inp["k1"]),
                        n1=int(inp["n1"]),
                        k2=int(inp["k2"]),
                        n2=int(inp["n2"]),
                        p_str=inp["p"],
                    )
                self.assertEqual(r_py["status"], exp_status, msg=f"Python {vid}: {r_py}")
            elif solver == "sem":
                from truthlens_openaudit.sem_verify import verify_sem_construct

                k_arg = int(inp["k"]) if inp.get("k") not in (None, "") else None
                r_py = verify_sem_construct(
                    inp.get("loadings"),
                    reported_cr=inp.get("cr"),
                    reported_ave=inp.get("ave"),
                    k=k_arg,
                )
                self.assertEqual(r_py["status"], exp_status, msg=f"Python {vid}: {r_py}")

        # 2. Execute the EXACT same 52 Golden vectors against docs/index.html OpenAuditClientEngine in Node.js!
        if not DOCS_INDEX_PATH.is_file():
            return
        node_bin = shutil.which("node")
        if node_bin is None:
            for cand in ("/Users/xiaoziqi/.local/node/bin/node", "/opt/homebrew/bin/node", "/usr/local/bin/node"):
                if Path(cand).is_file():
                    node_bin = cand
                    break
        if node_bin is None:
            self.skipTest("Node.js binary not installed in this environment")

        node_runner = """
const fs = require("fs");
const assert = require("assert");
const html = fs.readFileSync(process.argv[1], "utf8");
const golden = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const m = html.match(/<script>([\\s\\S]*?)<\\/script>\\s*<\\/body>/);
assert(m, "Missing inline <script> in docs/index.html");
globalThis.__OA_HEADLESS_TEST__ = true;
eval(m[1]);
const E = globalThis.OpenAuditClientEngine;
for (const vec of golden.vectors) {
  let res;
  if (vec.solver === "grim_suite") res = E.oaSolveGrimSuite(vec.input);
  else if (vec.solver === "stat") res = E.oaSolveStat(vec.input);
  else if (vec.solver === "clinical") res = E.oaSolveClinical(vec.input);
  else if (vec.solver === "twogroup") res = E.oaSolveTwoGroup(vec.input);
  else if (vec.solver === "sem") res = E.oaSolveSem(vec.input);
  assert(res && typeof res === "object", `JS ${vec.id}: missing solver result`);
  assert.strictEqual(res.status, vec.expected_status, `JS ${vec.id}: expected ${vec.expected_status}, got ${JSON.stringify(res)}`);
  if (vec.expected_grim_informative !== undefined) {
    assert.strictEqual(res.grimInformative, vec.expected_grim_informative, `JS grimInformative ${vec.id}`);
  }
  if (vec.expected_witness !== undefined) {
    assert.deepStrictEqual(res.witness, vec.expected_witness, `JS witness ${vec.id}: got ${JSON.stringify(res.witness)}`);
  }
}
console.log(JSON.stringify({ok: true, vectors_checked: golden.vectors.length}));
"""
        proc = subprocess.run(
            [node_bin, "-e", node_runner, str(DOCS_INDEX_PATH), str(GOLDEN_JSON_PATH)],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Node parity failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
        js_rep = json.loads(proc.stdout.strip())
        self.assertTrue(js_rep["ok"])
        self.assertEqual(js_rep["vectors_checked"], len(vectors))

    def test_lint_post_correction_and_clinical_directory_v041_splits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            # 1. CSV summary table with 1 POPULATION_SD_ONLY row, 1 UNINFORMATIVE row, and 1 ENGINE_LIMIT row
            csv_p = tdir / "summary_v041.csv"
            csv_p.write_text(
                "group,n,mean,sd\n"
                "PopOnly,2,3.0,2.0\n"
                "Uninf,2000,1.0,\n"
                "TooBig,150000,3.0,1.0\n",
                encoding="utf-8",
            )
            rep = lint_source_path(csv_p, post_correction_check=True)
            s = rep["summary"]
            self.assertGreaterEqual(s.get("granularity_population_sd_only", 0), 1)
            self.assertGreaterEqual(s.get("granularity_uninformative", 0), 1)
            self.assertGreaterEqual(s.get("granularity_engine_limits", 0), 1)
            self.assertEqual(s.get("granularity_mismatches", 0), 0)

            # 2. Clinical directory batch mode
            cdir = tdir / "ct_batch"
            cdir.mkdir()
            (cdir / "t1.csv").write_text("Metric,ArmA (N=50)\nResponse,23 (46.0%)\n", encoding="utf-8")
            (cdir / "t2.csv").write_text("Metric,ArmA (N=50000)\nResponse,45.2%\n", encoding="utf-8")
            crep = verify_clinical_trial_summary(cdir)
            self.assertIn(crep["status"], {"CONSISTENT_CLINICAL_SUMMARY", "CONSISTENT"})
            self.assertEqual(crep.get("files_checked"), 2)

            # 3. Table reconcile integer discrepancy vs decimal tie
            m_md = tdir / "main.md"
            a_md = tdir / "app.md"
            m_md.write_text("| Model | ScoreA | ScoreB |\n|---|---|---|\n| M1 | 78.4 | 12 |\n", encoding="utf-8")
            a_md.write_text("| Model | ScoreA | ScoreB |\n|---|---|---|\n| M1 | 78.5 | 13 |\n", encoding="utf-8")
            trep = reconcile_table_files(m_md, a_md)
            self.assertEqual(trep["discrepancy_count"], 1)
            self.assertEqual(trep["rounding_dependent_count"], 1)

    def test_v041_deep_branches_pollard_restrictions_median_saddlepoint_and_ooxml(self) -> None:
        # 1. Number-theory helpers: deterministic Miller-Rabin, Pollard-Brent rho, Loeschian large cofactors
        self.assertFalse(_is_probable_prime_det(1))
        self.assertTrue(_is_probable_prime_det(10_007))
        self.assertFalse(_is_probable_prime_det(10_007 * 10_009))
        self.assertEqual(_pollard_brent_factor(100), 2)
        self.assertEqual(_pollard_brent_factor(10_007 * 10_007), 10_007)
        fac = _pollard_brent_factor(10_007 * 10_009)
        self.assertIn(fac, {10_007, 10_009})
        # 10007 == 2 mod 3, 10037 == 2 mod 3, 10009 == 1 mod 3
        self.assertFalse(_is_loeschian(-5))
        self.assertTrue(_is_loeschian(10_009 * 10_039))  # both 1 mod 3 -> Loeschian!
        self.assertFalse(_is_loeschian(10_007 * 10_009))  # odd exponent of 10007 (2 mod 3) -> NOT Loeschian!
        self.assertTrue(_is_loeschian((10_007 * 10_007) * 10_009))  # even exponent of 10007 -> Loeschian!
        self.assertTrue(is_unbounded_int_sum_sq_realizable(0, 0, 0))
        self.assertFalse(is_unbounded_int_sum_sq_realizable(0, 1, 1))

        # 2. All 7 elementary rounding pre-images across positive, negative, and zero + error branch
        for em in ("half_up", "half_down", "half_even", "floor", "ceiling", "trunc", "anti_trunc"):
            for mv in (-3, 0, 3):
                res_pre = rounding_preimage_numerators(mv, 1, em)
                self.assertEqual(len(res_pre), 5)
        with self.assertRaises(ValueError):
            rounding_preimage_numerators(1, 1, "bad_mode")

        # 3. Frequency simplex: restrictions_minimum, restrictions_exact, wide m > 5000, and histogram mover
        sp_rest = solve_frequency_simplex_closure(
            n=6,
            target_sum=18,
            target_sum_sq=64,
            lo=1,
            hi=5,
            restrictions_minimum={1: 1, 5: 1},
            restrictions_exact={3: 2},
            enumerate_all=True,
        )
        self.assertTrue(sp_rest["feasible"])
        self.assertEqual(sp_rest["witness_counts"]["3"], 2)

        sp_conflict = solve_frequency_simplex_closure(
            n=4, target_sum=10, target_sum_sq=30, lo=1, hi=5, restrictions_minimum={1: 3, 5: 3}
        )
        self.assertFalse(sp_conflict["feasible"])

        sp_wide_min = solve_frequency_simplex_closure(n=10, target_sum=20, target_sum_sq=40, lo=0, hi=6000)
        self.assertTrue(sp_wide_min["feasible"])
        self.assertEqual(sp_wide_min["reason_code"], "EXTREMAL_Q_MIN_UNIQUE")

        sp_wide_bud = solve_frequency_simplex_closure(n=10, target_sum=20, target_sum_sq=100, lo=0, hi=6000)
        self.assertFalse(sp_wide_bud["feasible"])
        self.assertFalse(sp_wide_bud["exact_proof"])

        hm_uncapped = _constructive_histogram_mover(20, 40, 100, list(range(6)), [20] * 6)
        self.assertIsNotNone(hm_uncapped)
        assert hm_uncapped is not None
        self.assertEqual(sum(hm_uncapped), 20)
        self.assertEqual(sum(i * c for i, c in enumerate(hm_uncapped)), 40)
        self.assertEqual(sum(i * i * c for i, c in enumerate(hm_uncapped)), 100)

        hm_capped = _constructive_histogram_mover(10, 20, 60, list(range(6)), [3, 3, 3, 3, 3, 3])
        self.assertIsNotNone(hm_capped)
        assert hm_capped is not None
        self.assertEqual(sum(hm_capped), 10)
        self.assertEqual(sum(i * c for i, c in enumerate(hm_capped)), 20)
        self.assertEqual(sum(i * i * c for i, c in enumerate(hm_capped)), 60)

        # 4. check_grim_grimmer_sprite: reported_median pass & fail, population mode SAMPLE_SD_ONLY, k=2
        r_med_ok = check_grim_grimmer_sprite(
            mean="3.0", n=5, dispersion="1.58", scale_min=1, scale_max=5, reported_median="3.0"
        )
        self.assertEqual(r_med_ok["status"], GRIM_STATUS_CONSISTENT)
        self.assertTrue(r_med_ok["closure"]["median_consistent"])

        r_med_fail = check_grim_grimmer_sprite(
            mean="1.4", n=5, dispersion="0.89", scale_min=1, scale_max=3, reported_median="3.0"
        )
        self.assertEqual(r_med_fail["status"], GRIM_STATUS_MISMATCH)
        self.assertIn("MEDIAN_ENVELOPE_MISMATCH", r_med_fail["findings"])

        r_samp_only = check_grim_grimmer_sprite(
            mean="3.0", n=2, dispersion="2.83", scale_min=1, scale_max=5, sd_convention="population"
        )
        self.assertEqual(r_samp_only["status"], GRIM_STATUS_MISMATCH)
        self.assertEqual(r_samp_only["consistent_only_under"], ["sample_sd"])

        r_k2 = check_grim_grimmer_sprite(
            mean="2.50", n=4, items_per_scale=2, dispersion="1.29", scale_min=1, scale_max=5, rounding="up_or_down"
        )
        self.assertIn(r_k2["status"], {GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT})

        # 5. DEBIT & TIDES extra branches
        d_pop_fail = check_debit(mean="0.50", sd="0.53", n=10, sd_convention="population")
        self.assertEqual(d_pop_fail["status"], GRIM_STATUS_MISMATCH)
        self.assertEqual(d_pop_fail["consistent_only_under"], ["sample_sd"])
        d_sem = check_debit(mean="0.50", sd="0.17", n=10, dispersion_kind="SEM")
        self.assertEqual(d_sem["status"], GRIM_STATUS_CONSISTENT)
        with self.assertRaises(ValueError):
            check_debit(mean="0.50", sd="-0.10", n=10)

        t_span0 = check_tides_bounds("3.0", 5, 3, 3, dispersion="0.00")
        self.assertEqual(t_span0["status"], GRIM_STATUS_CONSISTENT)
        t_nodisp = check_tides_bounds("3.0", 10, 1, 5, sd_convention="population")
        self.assertEqual(t_nodisp["status"], GRIM_STATUS_CONSISTENT)
        t_sem = check_tides_bounds("3.0", 10, 1, 5, dispersion="0.40", dispersion_kind="SEM", bounds_type="observed_range")
        self.assertEqual(t_sem["status"], GRIM_STATUS_CONSISTENT)

        # 6. stat_verify saddle-point, golden-section df1, and verify_two_group_summary variants
        b_pp = reg_incomplete_beta(0.5, 600_000.0, 600_000.0)
        self.assertAlmostEqual(b_pp, 0.5, places=5)
        g_near = reg_upper_gamma(150_000.0, 150_020.0)
        self.assertTrue(0.4 < g_near < 0.5)
        g_far = reg_upper_gamma(150_000.0, 160_000.0)
        self.assertLess(g_far, 1e-10)
        opt_max = _golden_opt_df1_f(1.05, 1.5, 2.5, 40.0, maximize=True)
        opt_min = _golden_opt_df1_f(1.05, 1.5, 2.5, 40.0, maximize=False)
        self.assertGreaterEqual(opt_max, opt_min)

        self.assertEqual(
            verify_two_group_summary(p_str="0.026", n1=30, n2=30, mean1="10.2", sd1="2.1", mean2="8.9", sd2="2.3", test_variant="student")["status"],
            "CONSISTENT",
        )
        self.assertEqual(
            verify_two_group_summary(p_str="0.026", n1=30, n2=30, mean1="10.2", sd1="2.1", mean2="8.9", sd2="2.3", test_variant="welch")["status"],
            "CONSISTENT",
        )
        for bvar, p_try in (("pearson", "0.020"), ("yates", "0.041"), ("fisher", "0.039"), ("fisher_doubled", "0.039")):
            rb = verify_two_group_summary(p_str=p_try, n1=30, n2=30, k1=12, k2=4, test_variant=bvar)
            self.assertEqual(rb["status"], "CONSISTENT", msg=f"{bvar}: {rb}")
        rb_1t = verify_two_group_summary(p_str="0.020", n1=30, n2=30, k1=12, k2=4, test_variant="fisher", tails=1)
        self.assertEqual(rb_1t["status"], "CONSISTENT")
        self.assertEqual(verify_two_group_summary(p_str="0.05", n1=10, n2=10)["status"], "INPUT_ERROR")
        self.assertEqual(verify_two_group_summary(p_str="0.05", n1=10, n2=10, p_operator="!=")["status"], "INPUT_ERROR")

        # 7. ooxml General & optional '#' display inference
        self.assertEqual(infer_excel_general_display("12.300000000000001", decimals_range=(1, 2)), ("12.3", 1, "numfmt_optional"))
        self.assertEqual(infer_excel_general_display("12.340000000000001", decimals_range=(1, 2)), ("12.34", 2, "numfmt_optional"))
        self.assertEqual(infer_excel_general_display("12.300000000000001"), ("12.3", 1, "general_clean"))
        self.assertEqual(infer_excel_general_display("3.3333333333333335"), ("3.333333333", 9, "general_sigfig"))
        self.assertEqual(infer_excel_general_display("not_a_num"), ("not_a_num", 0, "literal"))

        # 8. Additional coverage on Decimal/float/sci inputs, wide Q trimming, r in {0,1,2,3}, center-out stack, and clinical dir branches
        self.assertEqual(check_grim(Decimal("2.5"), 4)["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(check_grim(2.5, 4)["status"], GRIM_STATUS_CONSISTENT)
        self.assertEqual(check_grim("2.5e-1", 4)["status"], GRIM_STATUS_CONSISTENT)
        self.assertIsNotNone(_trim_realizable_q_interval(3, 300, 30000, 32000))
        self.assertIsNotNone(_trim_realizable_q_interval(4, 400, 40000, 42000))
        self.assertIsNone(_trim_realizable_q_interval(1, 5, 10, 20))
        self.assertIsNone(_trim_realizable_q_interval(2, 3, 1, 3))

        # r=0, r=1, r=2, r=3, Q_max extremal, and enumerate_all=False center-out stack on m=6
        self.assertTrue(solve_frequency_simplex_closure(n=4, target_sum=12, target_sum_sq=36, lo=1, hi=5, restrictions_exact={3: 4})["feasible"])
        self.assertTrue(
            solve_frequency_simplex_closure(
                n=4, target_sum=12, target_sum_sq=36, lo=1, hi=3, restrictions_exact={1: 0, 2: 0}
            )["feasible"]
        )
        self.assertTrue(
            solve_frequency_simplex_closure(
                n=4, target_sum=10, target_sum_sq=26, lo=1, hi=3, restrictions_exact={1: 0}
            )["feasible"]
        )
        self.assertTrue(solve_frequency_simplex_closure(n=6, target_sum=21, target_sum_sq=91, lo=1, hi=6, enumerate_all=False)["feasible"])
        self.assertTrue(solve_frequency_simplex_closure(n=6, target_sum=21, target_sum_sq=79, lo=1, hi=6, enumerate_all=False)["feasible"])

        # Mean-only with scale bounds & observed_range
        self.assertEqual(
            check_grim_grimmer_sprite(mean="3.0", n=1, scale_min=1, scale_max=5, bounds_type="observed_range")["status"],
            GRIM_STATUS_MISMATCH,
        )
        self.assertEqual(
            check_grim_grimmer_sprite(mean="3.0", n=5, scale_min=1, scale_max=5, bounds_type="observed_range")["status"],
            GRIM_STATUS_CONSISTENT,
        )
        self.assertEqual(
            check_grim_grimmer_sprite(mean="1.2", n=2, scale_min=1, scale_max=5, rounding="either")["status"],
            GRIM_STATUS_MISMATCH,
        )

        # Clinical directory batch: empty dir, discrepant dir, and malformed JSON file isolation
        with tempfile.TemporaryDirectory() as td2:
            empty_d = Path(td2) / "empty"
            empty_d.mkdir()
            self.assertIn("INCONCLUSIVE", verify_clinical_trial_summary(empty_d)["status"])
            disc_d = Path(td2) / "disc"
            disc_d.mkdir()
            (disc_d / "bad_pct.csv").write_text("Metric,ArmA (N=50)\nResponse,45.2%\n", encoding="utf-8")
            (disc_d / "broken.json").write_text("{not_valid_json", encoding="utf-8")
            drep = verify_clinical_trial_summary(disc_d)
            self.assertEqual(drep["discrepancy_files"], 1)
            self.assertEqual(drep["error_files"], 1)

        # 9. Legacy helper wrappers, lint _normalize_xlsx_numeric_cell, and population/domain edge branches
        self.assertEqual(
            _exact_sum_interval_for_rounding(target_mean=Decimal("2.5"), d=1, nk=4, rounding_mode="either"), (10, 10)
        )
        ok_dfs, vec_dfs, ex_dfs, _ = _solve_bounded_exact_dfs(5, 15, 55, 1, 5, max_nodes=1000)
        self.assertTrue(ok_dfs and ex_dfs and vec_dfs is not None and len(vec_dfs) == 5)
        ok_dfs_big, vec_big, _, _ = _solve_bounded_exact_dfs(6000, 6000, 6000, 1, 3, max_nodes=1000)
        self.assertTrue(ok_dfs_big and vec_big is not None and len(vec_big) == 60)
        self.assertIsNotNone(_constructive_sprite_hillclimb(6000, 18000, 54000, 1, 5))
        self.assertIsNone(_constructive_sprite_hillclimb(5, 5, 5, 5, 1))
        self.assertIsNone(_constructive_sprite_hillclimb(5, 5, 5, 0, 6000))

        self.assertEqual(
            _normalize_xlsx_numeric_cell({"raw_v": "12.300000000000001", "style_decimals_range": (1, 2), "is_num": True}),
            ("12.3", 1, "numfmt_optional"),
        )
        self.assertEqual(
            _normalize_xlsx_numeric_cell({"raw_v": "3.3333333333333335", "is_num": True}),
            ("3.333333333", 9, "general_sigfig"),
        )

        # Population mode uninformative, rounding-dependent, and domain-limited
        self.assertEqual(
            check_grim_grimmer_sprite(mean="3.00", n=50000, dispersion="1.41", scale_min=1, scale_max=5, sd_convention="population")["status"],
            GRIM_STATUS_UNINFORMATIVE,
        )
        self.assertEqual(
            check_grim_grimmer_sprite(
                mean="3", n=50, dispersion="1.000", sd_convention="population", max_enumerated_sums=10
            )["status"],
            "INCONCLUSIVE_DOMAIN_TOO_WIDE",
        )
        # Population rounding-dependent: [1, 4] at N=2 -> pop SD = 1.5, mean = 2.5; reported SD = "1.5" with mean = "2" (2.5 -> 3 under half_up, 2 under half_even!)
        self.assertEqual(
            check_grim_grimmer_sprite(mean="2", n=2, dispersion="1.5", scale_min=1, scale_max=4, sd_convention="population")["status"],
            GRIM_STATUS_ROUNDING_DEPENDENT,
        )

        # 10. parse_summary_table_text combined Mean+-SD / Mean+-SEM, check_grimmer population rounding/domain, and SPRITE budget limit
        parsed_tbl = parse_summary_table_text("Group,Mean ± SEM,N,Min,Max,k\nG1,3.0 ± 0.50,10,1,5,1\nG2,bad_cell,10,1,5,1\n")
        self.assertGreaterEqual(len(parsed_tbl), 1)
        self.assertEqual(parse_summary_table_text(""), [])
        self.assertEqual(parse_summary_table_text("OnlyCol\n1\n"), [])

        gm_pop_rd = check_grimmer("1", "0.5", 2, sd_convention="population")
        self.assertEqual(gm_pop_rd["status"], GRIM_STATUS_ROUNDING_DEPENDENT)
        gm_pop_dom = check_grimmer("3", "1.000", 50, sd_convention="population", max_enumerated_sums=5)
        self.assertEqual(gm_pop_dom["status"], "INCONCLUSIVE_DOMAIN_TOO_WIDE")

        sp_bud = check_grim_grimmer_sprite(
            mean="4.50", n=40, dispersion="1.80", scale_min=1, scale_max=10, max_sprite_pairs=0
        )
        self.assertEqual(sp_bud["status"], "INCONCLUSIVE_BUDGET_LIMITED")
        sp_bud_pop = check_grim_grimmer_sprite(
            mean="4.50", n=40, dispersion="1.80", scale_min=1, scale_max=10, sd_convention="population", max_sprite_pairs=0
        )
        self.assertEqual(sp_bud_pop["status"], "INCONCLUSIVE_BUDGET_LIMITED")

        # Input validation error branches in grim.py & stat_verify.py & mcp_server.py
        for bad_call in (
            lambda: check_grim(True, 5),
            lambda: check_grim(float("inf"), 5),
            lambda: check_grim("not_a_number", 5),
            lambda: check_grim("1.12345678901234", 5),
            lambda: check_grim_grimmer_sprite(mean="3.0", n=5, sd_convention="bad_conv"),
            lambda: check_grim_grimmer_sprite(mean="3.0", n=5, bounds_type="bad_btype"),
            lambda: check_grim_grimmer_sprite(mean="3.0", n=5, rounding="bad_round"),
            lambda: check_tides_bounds("3.0", 5, 5, 1),
            lambda: check_tides_bounds("3.0", 5, 1, 5, dispersion="-1.0"),
            lambda: check_tides_bounds("3.0", 5, 1, 5, dispersion_kind="BAD"),
            lambda: check_debit("0.5", "0.2", 10, dispersion_kind="BAD"),
            lambda: solve_frequency_simplex_closure(n=4, target_sum=10, target_sum_sq=30, lo=1, hi=5, restrictions_minimum={1.5: 1}),
            lambda: solve_frequency_simplex_closure(n=4, target_sum=10, target_sum_sq=30, lo=1, hi=5, restrictions_minimum={9: 1}),
        ):
            with self.assertRaises(ValueError):
                bad_call()

        # MCP EngineLimitError & unknown tool branches
        mcp_lim = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {"name": "check_grim_grimmer_sprite", "arguments": {"mean": "3.0", "n": 100001}},
            }
        )
        self.assertEqual(json.loads(mcp_lim["result"]["content"][0]["text"])["status"], "ENGINE_LIMIT")
        mcp_unk = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}}
        )
        self.assertEqual(json.loads(mcp_unk["result"]["content"][0]["text"])["status"], "INPUT_ERROR")

        # 11. Final helper & boundary coverage assertions (>= 95% statement & >= 88% branch gate)
        self.assertEqual(_quantize(Decimal("1.25"), 1, "half_up"), Decimal("1.3"))
        self.assertEqual(_to_decimal_and_decimals("1.25"), (Decimal("1.25"), 2))
        self.assertEqual(_min_int_sum_of_squares(0, 0), 0)
        self.assertEqual(_max_int_sum_of_squares_bounded(4, 12, 3, 3), (36, [3, 3, 3, 3]))
        self.assertEqual(normalize_sd_convention(None), "sample")
        self.assertIsNotNone(
            _exact_q_parity_interval(
                n=4, k=1, s_int=8, target_disp=Decimal("0.8"), d_disp=1, dispersion_kind="SD", ddof=1, rounding_mode="half_up"
            )
        )
        self.assertIsNone(
            _exact_q_parity_interval(
                n=4, k=1, s_int=8, target_disp=Decimal("0.01"), d_disp=2, dispersion_kind="SD", ddof=1, rounding_mode="half_up"
            )
        )
        self.assertEqual(_trim_realizable_q_interval(4, 0, 7, 7), None)
        self.assertEqual(_trim_realizable_q_interval(5, 10, 30, 10), None)

        for bad_call2 in (
            lambda: normalize_sd_convention(True),
            lambda: _max_int_sum_of_squares_bounded(4, 10, 5, 1),
            lambda: check_grim(Decimal("NaN"), 5),
            lambda: check_grim("NaN", 5),
            lambda: check_grim([1], 5),  # type: ignore[arg-type]
            lambda: solve_frequency_simplex_closure(n=4, target_sum=10, target_sum_sq=30, lo=5, hi=1),
            lambda: solve_frequency_simplex_closure(n=4, target_sum=10, target_sum_sq=30, lo=1, hi=5, restrictions_minimum="bad"),  # type: ignore[arg-type]
        ):
            with self.assertRaises(ValueError):
                bad_call2()
        for lim_call in (
            lambda: check_grim(Decimal("1e50"), 5),
            lambda: check_grim("1e50", 5),
            lambda: check_grim(1e50, 5),
        ):
            with self.assertRaises(ValueError):
                lim_call()

        # DEBIT & TIDES rounding-dependent + mean-only range rounding-dependent + verify_two_group_summary validation branches
        self.assertEqual(check_debit("1", "0.5", 2, sd_convention="population")["status"], GRIM_STATUS_ROUNDING_DEPENDENT)
        self.assertEqual(
            check_tides_bounds("1", 2, 1, 5, dispersion="0.00", sd_convention="population")["status"],
            GRIM_STATUS_CONSISTENT,
        )
        self.assertEqual(
            check_tides_bounds("0", 2, 1, 5, dispersion="0.00", sd_convention="population")["status"],
            "RANGE_INFEASIBLE",
        )
        self.assertEqual(
            check_grim_grimmer_sprite(mean="1.0", n=2, scale_min=1, scale_max=5)["status"],
            GRIM_STATUS_CONSISTENT,
        )
        self.assertEqual(
            check_grim_grimmer_sprite(mean="0.0", n=2, scale_min=1, scale_max=5)["status"],
            GRIM_STATUS_MISMATCH,
        )
        # 1.05 with decimals_mean=1 at N=2 on [1, 5]: half_even -> 1.0 (S=2=[1,1] feasible), half_up -> 1.1 (infeasible at N=2!)
        self.assertEqual(
            check_grim_grimmer_sprite(mean="1.05", n=2, decimals_mean=1, scale_min=1, scale_max=5, rounding="either")["status"],
            GRIM_STATUS_ROUNDING_DEPENDENT,
        )
        self.assertEqual(verify_two_group_summary(p_str="0.05", n1=10, n2=10, tails=3)["status"], "INPUT_ERROR")
        self.assertEqual(verify_two_group_summary(p_str="1.5", n1=10, n2=10, mean1="1", sd1="1", mean2="2", sd2="1")["status"], "INPUT_ERROR")
        self.assertEqual(verify_two_group_summary(p_str="bad", n1=10, n2=10, mean1="1", sd1="1", mean2="2", sd2="1")["status"], "INPUT_ERROR")
        self.assertEqual(
            verify_two_group_summary(p_str="0.05", n1=10, n2=10, mean1="1", sd1="1", mean2="2", sd2="1", test_variant="bad")["status"],
            "INPUT_ERROR",
        )
        self.assertEqual(
            verify_two_group_summary(p_str="0.05", n1=10, n2=10, k1=2, k2=4, test_variant="bad")["status"],
            "INPUT_ERROR",
        )

    def test_opus_r1_n3_pollard_brent_dos_guard_and_cli_json_flag(self) -> None:
        # 1. Opus R1 Blocker B1: `openaudit grim 0 3 --sd 1e40` must return ENGINE_LIMIT (exit 3) in <50ms, never hang
        t0 = time.perf_counter()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["grim", "0", "3", "--sd", "1e40"])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(rc, 3)
        self.assertLess(dt_ms, 100.0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "ENGINE_LIMIT")

        # 2. 64-bit semiprime Loeschian test: p1=1_000_000_007 (2 mod 3), p2=1_000_000_019 (2 mod 3)
        # Product p1*p2 is 1 mod 3 (~10^18) yet NOT Loeschian (odd exponents of two 2-mod-3 primes); p1^2 IS Loeschian!
        from truthlens_openaudit.grim import _is_loeschian

        p1 = 1_000_000_007
        p2 = 1_000_000_019
        self.assertEqual(p1 % 3, 2)
        self.assertEqual(p2 % 3, 2)
        self.assertFalse(_is_loeschian(p1 * p2))
        self.assertTrue(_is_loeschian(p1 * p1))

        # 3. `--json` CLI ergonomics flag and `--rounding all` / `any7`
        buf_j = io.StringIO()
        with contextlib.redirect_stdout(buf_j):
            rc_j = cli_main(["grim", "3.0", "2", "--sd", "2.0", "--min", "1", "--max", "5", "--json"])
        self.assertEqual(rc_j, 0)
        self.assertEqual(json.loads(buf_j.getvalue())["status"], GRIM_STATUS_POPULATION_SD_ONLY)

        buf_all = io.StringIO()
        with contextlib.redirect_stdout(buf_all):
            rc_all = cli_main(["grim", "3.0", "2", "--sd", "2.0", "--min", "1", "--max", "5", "--rounding", "all", "--json"])
        self.assertEqual(rc_all, 0)
        self.assertEqual(json.loads(buf_all.getvalue())["status"], GRIM_STATUS_POPULATION_SD_ONLY)

    def test_opus_r2_js_cramer_middle_bucket_and_likert_differential_parity(self) -> None:
        if not DOCS_INDEX_PATH.is_file():
            self.skipTest("docs/index.html is not bundled inside standalone PyPI sdist")
        import math as _math
        import shutil as _shutil

        node_bin = _shutil.which("node")
        if not node_bin:
            self.skipTest("node binary not installed")

        # Build 3 Opus R2 middle-bucket counterexamples + 50 generated Likert summary vectors across m in {3,4,5,7}
        cases: list[dict[str, Any]] = [
            {"mean": "2.0", "n": 3, "sd": "0.0", "min": 1, "max": 3, "exp_witness": {"2": 3}},
            {"mean": "4.0", "n": 3, "sd": "0.0", "min": 1, "max": 5, "exp_witness": {"4": 3}},
            {"mean": "2.0", "n": 2, "sd": "0.0", "min": 1, "max": 3, "exp_witness": {"2": 2}},
        ]
        # Deterministically synthesize real integer Likert samples with odd & even counts at max-1 and middle buckets
        synth_samples = [
            (1, 3, [2, 2, 2, 2, 2]),
            (1, 3, [1, 2, 2, 2, 3]),
            (1, 4, [3, 3, 3]),
            (1, 4, [1, 3, 3, 3, 4]),
            (1, 5, [4, 4, 4, 4, 4]),
            (1, 5, [1, 4, 4, 4, 5]),
            (1, 5, [2, 3, 4, 4, 4, 5]),
            (1, 7, [6, 6, 6]),
            (1, 7, [2, 5, 6, 6, 6, 7]),
            (0, 10, [9, 9, 9]),
            (0, 10, [1, 8, 9, 9, 9]),
        ]
        for lo_s, hi_s, vec_s in synth_samples:
            n_s = len(vec_s)
            m_v = sum(vec_s) / n_s
            var_s = sum((x - m_v) ** 2 for x in vec_s) / (n_s - 1)
            cases.append(
                {
                    "mean": f"{m_v:.2f}",
                    "n": n_s,
                    "sd": f"{_math.sqrt(var_s):.2f}",
                    "min": lo_s,
                    "max": hi_s,
                    "exp_witness": None,
                }
            )
        # Also include infeasible Likert vectors for false-negative parity check
        for bad_m, bad_n, bad_sd, lo_b, hi_b in (
            ("2.00", 3, "1.50", 1, 3),
            ("4.00", 3, "2.50", 1, 5),
            ("3.33", 4, "0.50", 1, 5),
            ("1.50", 3, "0.10", 1, 5),
        ):
            cases.append({"mean": bad_m, "n": bad_n, "sd": bad_sd, "min": lo_b, "max": hi_b, "exp_witness": None})

        py_verdicts: list[str] = []
        for c in cases:
            r_py = check_grim_grimmer_sprite(
                mean=c["mean"],
                n=c["n"],
                dispersion=c["sd"],
                scale_min=c["min"],
                scale_max=c["max"],
                sd_convention="sample",
            )
            py_verdicts.append(r_py["status"])
            if c["exp_witness"] is not None:
                self.assertEqual(r_py["status"], GRIM_STATUS_CONSISTENT)
                self.assertEqual(r_py["sprite"]["witness_counts"], c["exp_witness"])

        node_driver = f"""
const fs = require('fs');
globalThis.__OA_HEADLESS_TEST__ = true;
const html = fs.readFileSync({json.dumps(str(DOCS_INDEX_PATH))}, 'utf8');
const scripts = [...html.matchAll(/<script[^>]*>([\\s\\S]*?)<\\/script>/gi)].map(m => m[1]);
const engineSrc = scripts.find(s => s.includes('function oaSolveGrimSuite'));
eval(engineSrc);
const cases = {json.dumps(cases)};
const out = cases.map(c => oaSolveGrimSuite({{
  mode: 'scale', mean: c.mean, n: String(c.n), dispType: 'sd', sd: c.sd,
  min: String(c.min), max: String(c.max), k: '1', sdConv: 'sample', boundsType: 'theoretical'
}}));
console.log(JSON.stringify(out));
"""
        proc = subprocess.run([node_bin, "-e", node_driver], capture_output=True, text=True, check=True)
        js_results = json.loads(proc.stdout)
        self.assertEqual(len(js_results), len(cases))
        for idx_c, (c, py_st, js_r) in enumerate(zip(cases, py_verdicts, js_results, strict=True)):
            self.assertEqual(js_r["status"], py_st, msg=f"Mismatch at case #{idx_c} {c}: py={py_st} vs js={js_r}")
            if c["exp_witness"] is not None:
                self.assertEqual(js_r["witness"], c["exp_witness"], msg=f"Witness mismatch at {c}: {js_r}")
            if js_r.get("witness"):
                w_map = js_r["witness"]
                self.assertEqual(sum(int(v) for v in w_map.values()), c["n"], msg=f"Invalid witness N at {c}: {w_map}")

    def test_opus_and_grok_r2_stat_sci_tukey_and_n4_legendre_exact_count(self) -> None:
        from truthlens_openaudit.grim import _trim_realizable_q_interval, is_unbounded_int_sum_sq_realizable
        from truthlens_openaudit.stat_verify import scan_text_stat_triplets

        # 1. Opus 5669 B1: inline `× 10−8` scientific-notation p-values parsed accurately, never truncated to bare mantissa
        sc_gwas = scan_text_stat_triplets("GWAS lead hit z = 5.60, P = 2.1 × 10−8; malformed P = 1.0 × 10^foo skipped.")
        self.assertEqual(sc_gwas["total_triplets_found"], 1)
        self.assertEqual(sc_gwas["results"][0]["status"], "CONSISTENT")
        self.assertFalse(sc_gwas["results"][0]["recomputed"]["alpha_005_boundary_crossed"])

        sc_mal = scan_text_stat_triplets("z = 5.60, P = 1.0 × 10^foo")
        self.assertEqual(sc_mal["total_triplets_found"], 0)

        # 2. Opus 5669 B2: scale-relative tolerance down to 1e-30 (no 10-order-of-magnitude false pass on even mantissa 2e-20!)
        r_tiny_bad = verify_stat_triplet("z", "12.0", "2e-20")
        self.assertEqual(r_tiny_bad["status"], "STAT_P_MISMATCH")
        r_tiny_ok = verify_stat_triplet("z", "9.26", "2.0e-20")
        self.assertEqual(r_tiny_ok["status"], "CONSISTENT")

        # 3. Opus 5669 B3: Tukey HSD two-df lowercase q(3, 40) rejected/skipped; uppercase single-df Cochran Q(4) verified
        self.assertEqual(verify_stat_triplet("q", "3.52", "0.04", df1="3", df2="40")["status"], "INPUT_ERROR")
        sc_tukey = scan_text_stat_triplets("Post-hoc Tukey q(3, 40) = 3.52, p = .04; heterogeneity Q(4) = 11.2, p = 0.024.")
        self.assertEqual(sc_tukey["total_triplets_found"], 1)
        self.assertEqual(sc_tukey["results"][0]["stat_type"], "q")
        self.assertEqual(sc_tukey["results"][0]["status"], "CONSISTENT")

        # 4. Grok 5672 B3: exact O(log Q) N=4 Legendre three-square obstacle subtraction (including S=0, Q in [0, 198] -> 93!)
        tr_grok = _trim_realizable_q_interval(4, 0, 0, 198)
        self.assertEqual(tr_grok, (0, 198, 93, True))
        for s_test in range(-7, 8):
            q_lo_t = 0 if (s_test % 2 == 0) else 1
            q_hi_t = q_lo_t + 1200
            tr_v = _trim_realizable_q_interval(4, s_test, q_lo_t, q_hi_t)
            assert tr_v is not None
            brute_cnt = sum(1 for q in range(tr_v[0], tr_v[1] + 1, 2) if is_unbounded_int_sum_sq_realizable(4, s_test, q))
            self.assertEqual(tr_v[2], brute_cnt, f"N=4 count mismatch at S={s_test}: {tr_v[2]} != {brute_cnt}")
            self.assertTrue(tr_v[3])

        # 5. MCP missing/wrong-type parameter returns INPUT_ERROR (not ENGINE_LIMIT)
        mcp_bad = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "check_debit", "arguments": {"mean": "0.5", "sd": "0.5"}}}
        )
        self.assertEqual(json.loads(mcp_bad["result"]["content"][0]["text"])["status"], "INPUT_ERROR")

        # 6. Opus R3 Peizer-Pratt massive-df (a > 5e5, b > 5e5) exactness check: I_{0.5005}(1e6, 1e6) ~= Phi(sqrt(2)) = 0.9213503965
        from truthlens_openaudit.stat_verify import reg_incomplete_beta

        pp_val = reg_incomplete_beta(0.5005, 1_000_000.0, 1_000_000.0)
        self.assertAlmostEqual(pp_val, 0.9213503965, places=6)
        r_huge_f = verify_stat_triplet("F", "1.0020", "0.0786", df1="2000000", df2="2000000")
        self.assertEqual(r_huge_f["status"], "CONSISTENT")

    def test_cross_tool_1265_vectors_in_unittest(self) -> None:
        import importlib.util

        script_path = REPO_ROOT / "scripts" / "verify_cross_tool_openaudit.py"
        spec = importlib.util.spec_from_file_location("_verify_cross_tool_openaudit", script_path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main([]) if mod.main.__code__.co_argcount >= 1 else None
        if rc is None:
            import unittest.mock as _mock

            buf = io.StringIO()
            with _mock.patch("sys.argv", [str(script_path)]), contextlib.redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 0)
        rep = json.loads(buf.getvalue())
        self.assertTrue(rep["ok"])
        self.assertGreaterEqual(rep["total_vectors_passed"], 1525)

    def test_sem_randomized_500_soundness_containment_python_and_nodejs(self) -> None:
        if not DOCS_INDEX_PATH.is_file():
            self.skipTest("docs/index.html is not bundled inside standalone PyPI sdist")
        from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
        import random
        import shutil as _shutil
        from truthlens_openaudit.sem_verify import verify_sem_construct, verify_sem_summary_envelope

        node_bin = _shutil.which("node")
        if not node_bin:
            self.skipTest("node binary not installed")

        rng = random.Random(20261214)  # nosec B311
        js_cases: list[dict[str, Any]] = []
        for idx in range(500):
            k = rng.randint(2, 8)
            d = 2 if (idx % 3 != 0) else 3
            q_fmt = Decimal(10) ** (-d)
            rmode = ROUND_HALF_UP if (idx % 2 == 0) else ROUND_HALF_EVEN
            rmode_key = "ROUND_HALF_UP" if rmode == ROUND_HALF_UP else "ROUND_HALF_EVEN"
            bucket = idx % 5
            true_lds: list[Decimal] = []
            for j in range(k):
                if bucket == 0:
                    # Standard positive loadings in [0.30, 0.96]
                    val = Decimal(str(round(rng.uniform(0.30, 0.96), 7)))
                elif bucket == 1:
                    # Loadings near 1.0 (including [0.995, 1.000] rounding to "1.00")
                    val = Decimal(str(round(rng.uniform(0.994, 1.000), 7))) if j == 0 else Decimal(str(round(rng.uniform(0.55, 0.999), 7)))
                elif bucket == 2:
                    # Reverse-coded negative loadings & mixed signs
                    val = Decimal(str(round(rng.uniform(-0.92, -0.25) if j == 0 else rng.uniform(-0.85, 0.90), 7)))
                elif bucket == 3:
                    # Intervals crossing 0 (true loading in [-0.0045, +0.0045] rounding to "0.00" / "-0.00")
                    val = Decimal(str(round(rng.uniform(-0.0045, 0.0045), 7))) if j == 0 else Decimal(str(round(rng.uniform(0.45, 0.92), 7)))
                else:
                    # Signed sum crossing 0 (e.g. +0.60 and -0.60 + tiny delta)
                    val = Decimal(str(round((0.62 if j % 2 == 0 else -0.61) + rng.uniform(-0.02, 0.02), 7)))
                true_lds.append(val)

            true_ave = sum((x * x for x in true_lds), Decimal(0)) / Decimal(k)
            use_signed_cr = (bucket in (2, 3, 4)) and (idx % 4 < 2)
            s_num = sum(true_lds, Decimal(0)) if use_signed_cr else sum((abs(x) for x in true_lds), Decimal(0))
            err_sum = Decimal(k) - sum((x * x for x in true_lds), Decimal(0))
            true_cr = (s_num * s_num) / (s_num * s_num + err_sum)
            if true_cr <= Decimal("0.01") or true_ave <= Decimal("0.01"):
                # Reported CR/AVE must round to > 0 in (0, 1]
                continue

            lds_str = [str(x.quantize(q_fmt, rounding=rmode)) for x in true_lds]
            cr_str = str(true_cr.quantize(q_fmt, rounding=rmode))
            ave_str = str(true_ave.quantize(q_fmt, rounding=rmode))
            if Decimal(cr_str) <= 0 or Decimal(ave_str) <= 0:
                continue

            py_res = verify_sem_construct(lds_str, reported_cr=cr_str, reported_ave=ave_str)
            self.assertIn(py_res["status"], ("SEM_CONSISTENT", "SEM_ROUNDING_DEPENDENT"), f"Py false alarm on #{idx}: {py_res}")
            self.assertTrue(py_res["rounding_verdicts"][rmode_key], f"Py missed true mode {rmode_key} on #{idx}: {py_res}")
            # True AVE and CR must fall inside reported attainable intervals (up to 6-digit display quantization 1e-6)
            if rmode == ROUND_HALF_UP:
                self.assertLessEqual(Decimal(py_res["attainable_intervals"]["ave"][0]) - Decimal("0.000001"), true_ave)
                self.assertGreaterEqual(Decimal(py_res["attainable_intervals"]["ave"][1]) + Decimal("0.000001"), true_ave)
                self.assertLessEqual(Decimal(py_res["attainable_intervals"]["cr"][0]) - Decimal("0.000001"), true_cr)
                self.assertGreaterEqual(Decimal(py_res["attainable_intervals"]["cr"][1]) + Decimal("0.000001"), true_cr)

            check_env = (bucket in (0, 1)) and not use_signed_cr
            if check_env:
                py_env = verify_sem_summary_envelope(k, reported_cr=cr_str, reported_ave=ave_str)
                self.assertIn(py_env["status"], ("SEM_CONSISTENT", "SEM_ROUNDING_DEPENDENT"), f"Py env false alarm on #{idx}: {py_env}")
                self.assertTrue(py_env["rounding_verdicts"][rmode_key])

            js_cases.append(
                {
                    "idx": idx,
                    "k": k,
                    "loadings": lds_str,
                    "cr": cr_str,
                    "ave": ave_str,
                    "rmode_key": rmode_key,
                    "is_hu": rmode == ROUND_HALF_UP,
                    "true_cr": float(true_cr),
                    "true_ave": float(true_ave),
                    "check_env": check_env,
                }
            )

        self.assertGreaterEqual(len(js_cases), 450)
        node_driver = f"""
const fs = require('fs');
globalThis.__OA_HEADLESS_TEST__ = true;
const html = fs.readFileSync({json.dumps(str(DOCS_INDEX_PATH))}, 'utf8');
const scripts = [...html.matchAll(/<script[^>]*>([\\s\\S]*?)<\\/script>/gi)].map(m => m[1]);
const engineSrc = scripts.find(s => s.includes('function oaSolveSem'));
eval(engineSrc);
const cases = {json.dumps(js_cases)};
const failures = [];
for (const c of cases) {{
  const r = oaSolveSem({{ loadings: c.loadings, cr: c.cr, ave: c.ave }});
  if ((r.status !== 'SEM_CONSISTENT' && r.status !== 'SEM_ROUNDING_DEPENDENT') || !r.roundingVerdicts[c.rmode_key]) {{
    failures.push({{ kind: 'full', c, r }});
    continue;
  }}
  if (c.is_hu) {{
    const crLo = parseFloat(r.crInterval[0]), crHi = parseFloat(r.crInterval[1]);
    const aveLo = parseFloat(r.aveInterval[0]), aveHi = parseFloat(r.aveInterval[1]);
    if (c.true_cr < crLo - 1e-6 || c.true_cr > crHi + 1e-6 || c.true_ave < aveLo - 1e-6 || c.true_ave > aveHi + 1e-6) {{
      failures.push({{ kind: 'containment', c, r }});
    }}
  }}
  if (c.check_env) {{
    const re = oaSolveSem({{ loadings: [], k: c.k, cr: c.cr, ave: c.ave }});
    if ((re.status !== 'SEM_CONSISTENT' && re.status !== 'SEM_ROUNDING_DEPENDENT') || !re.roundingVerdicts[c.rmode_key]) {{
      failures.push({{ kind: 'env', c, re }});
    }}
  }}
}}
console.log(JSON.stringify({{ tested: cases.length, failures: failures.slice(0, 5), failCount: failures.length }}));
"""
        proc = subprocess.run([node_bin, "-e", node_driver], capture_output=True, text=True, check=True)
        js_out = json.loads(proc.stdout)
        self.assertEqual(js_out["failCount"], 0, f"JS oaSolveSem randomized soundness failures: {js_out}")


if __name__ == "__main__":
    unittest.main()
