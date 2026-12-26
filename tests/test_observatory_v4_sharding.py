# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unit, Governance & 100k-to-1M Scale Suite for Observatory v4.0 & Neuro-Symbolic Contract v1."""

from __future__ import annotations

import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from truthlens_openaudit.cli import main as cli_main
from truthlens_openaudit.mcp_server import handle_jsonrpc_request
from truthlens_openaudit.observatory_v4 import (
    BENIGN_GUARD_ADJUSTED_P,
    BENIGN_GUARD_AVG_AT_R,
    BENIGN_GUARD_CONTINUOUS_PCT,
    BENIGN_GUARD_DUAL_DENOMINATOR,
    BENIGN_GUARD_DUAL_ROUNDING,
    BENIGN_GUARD_NON_ARITHMETIC_CTX,
    BENIGN_GUARD_PLOT_JITTER,
    BUCKET_COUNT,
    FIRST_SCREEN_MAX_BYTES,
    VERDICT_BENIGN_EXEMPT,
    VERDICT_CONSISTENT,
    VERDICT_TIER1_DISCREPANCY,
    CompactBloomFilter,
    bucket_id_for_record,
    build_observatory_v4_shards,
    build_rfc6962_inclusion_proof,
    classify_record_with_benign_guards,
    compute_rfc6962_root,
    evaluate_neuro_symbolic_tuple_v1,
    normalize_record_id,
    query_observatory_v4_shard,
    rfc6962_leaf_hash,
    validate_anchored_numeric_tuple_v1,
    validate_zero_copyright_shard_record,
    verify_observatory_v4_wave,
    verify_rfc6962_inclusion_proof,
)


def _sample_clean_record(idx: int) -> dict[str, object]:
    if idx < 45_000:
        rid = f"NCT{10_000_000 + idx:08d}"
        dom = "clinical_ctgov"
        src = "ctgov_v2"
    elif idx < 80_000:
        rid = f"10.1371/journal.pone.{2_000_000 + idx}"
        dom = "biomedical_oa"
        src = "europepmc_jats"
    else:
        rid = f"arXiv:2612.{idx - 70_000:05d}"
        dom = "ai_benchmark"
        src = "zenodo_arxiv"
    return {
        "record_id": rid,
        "domain": dom,
        "source_type": src,
        "scanned_cells": 2000,
        "min_group_n": 24,
        "contains_raw_cell_values": False,
        "verdict": VERDICT_CONSISTENT if idx % 25 != 0 else VERDICT_BENIGN_EXEMPT,
        "epistemic_three_part_note": {
            "observed_facts": "Summary table counts and endpoint intervals match disclosed group sizes.",
            "mathematical_tests": "50-digit closed-interval dual-rounding and dual-denominator verification passed.",
            "benign_explanations": "Consistent with standard workflow rounding conventions.",
        },
    }


class TestObservatoryV4Sharding(unittest.TestCase):
    def test_canonical_id_and_4096_bucket_routing(self) -> None:
        self.assertEqual(normalize_record_id("https://doi.org/10.1038/S41586-026-10661-X"), "doi:10.1038/s41586-026-10661-x")
        self.assertEqual(normalize_record_id("DOI: 10.1038/s41586-026-10661-x"), "doi:10.1038/s41586-026-10661-x")
        self.assertEqual(normalize_record_id("nct04567890"), "nct:NCT04567890")
        self.assertEqual(normalize_record_id("pmc9876543"), "pmc:PMC9876543")
        self.assertEqual(normalize_record_id("arXiv:2504.12345v2"), "arxiv:2504.12345v2")
        b = bucket_id_for_record("https://doi.org/10.1038/s41586-026-10661-x")
        self.assertEqual(len(b), 3)
        self.assertTrue(0 <= int(b, 16) < BUCKET_COUNT)

    def test_zero_copyright_and_small_sample_redlines(self) -> None:
        base = _sample_clean_record(1)
        with self.assertRaises(ValueError):
            validate_zero_copyright_shard_record({**base, "contains_raw_cell_values": True})
        with self.assertRaises(ValueError):
            validate_zero_copyright_shard_record({**base, "raw_cells": [1.2, 3.4]})
        with self.assertRaises(ValueError):
            validate_zero_copyright_shard_record({**base, "min_group_n": 3})
        with self.assertRaises(ValueError):
            validate_zero_copyright_shard_record(
                {
                    **base,
                    "epistemic_three_part_note": {
                        "observed_facts": "Fact only",
                        "mathematical_tests": "Math only",
                        "benign_explanations": "",
                    },
                }
            )

    def test_seven_benign_auto_exemption_guards_and_repro_cmd(self) -> None:
        r_b1 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "primary_value": "0.446", "secondary_value": "0.5"}
        )
        self.assertEqual(r_b1["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_DUAL_ROUNDING, r_b1["exempted_by"])

        r_b2 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "header_n": 50, "reported_pct": "31.9%", "disclosed_dropout_max": 3}
        )
        self.assertEqual(r_b2["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_DUAL_DENOMINATOR, r_b2["exempted_by"])

        r_b3 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "avg_at_r_runs": 8, "benchmark_items_n": 500, "reported_score": "73.13%"}
        )
        self.assertEqual(r_b3["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_AVG_AT_R, r_b3["exempted_by"])

        r_b4 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "measure_label": "Mean HbA1c (%) at Week 24"}
        )
        self.assertEqual(r_b4["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_CONTINUOUS_PCT, r_b4["exempted_by"])

        r_b5 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "rng_status": "PLOT_JITTER_EXEMPT"}
        )
        self.assertEqual(r_b5["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_PLOT_JITTER, r_b5["exempted_by"])

        r_b6 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "raw_pvalue": "0.012", "reported_pvalue": "0.048", "multiple_testing_m": 4}
        )
        self.assertEqual(r_b6["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertIn(BENIGN_GUARD_ADJUSTED_P, r_b6["exempted_by"])

        # B7: Non-simple-arithmetic-mean estimator context (median / IQR / LS-mean / geometric mean / imputed)
        for ctx_phrase in (
            "Values are presented as median (interquartile range)",
            "Geometric mean concentration at Day 14",
            "ANCOVA least-squares mean change from baseline",
            "Survey-weighted % across multiply imputed datasets",
        ):
            r_b7 = classify_record_with_benign_guards(
                {"interval_disjoint": True, "context_window_160c": ctx_phrase}
            )
            self.assertEqual(r_b7["verdict"], VERDICT_BENIGN_EXEMPT)
            self.assertFalse(r_b7["tier1_curated_candidate"])
            self.assertIn(BENIGN_GUARD_NON_ARITHMETIC_CTX, r_b7["exempted_by"])

        # True closed-interval mutually exclusive discrepancy -> escalates to Tier-1 with <0.1s stdlib repro_cli_cmd!
        r_t1 = classify_record_with_benign_guards(
            {"interval_disjoint": True, "tuple_kind": "SUMMARY_MEAN_SD_N", "mean": "3.45", "sd": "0.95", "n": 10}
        )
        self.assertEqual(r_t1["verdict"], VERDICT_TIER1_DISCREPANCY)
        self.assertTrue(r_t1["tier1_curated_candidate"])
        self.assertIn("python3 -m truthlens_openaudit grim", r_t1["repro_cli_cmd"])

    def test_neuro_symbolic_zero_hallucination_contract_v1_three_laws(self) -> None:
        # Multi-byte UTF-8 symbol '±' ensures byte offsets != char offsets!
        text = "In Arm A (N = 10), single-item score was 12.30 ± 0.95. Median (IQR) was 3.45 ± 0.80 (N = 10)."
        raw_b = text.encode("utf-8")

        quote1 = "(N = 10), single-item score was 12.30 ± 0.95"
        b_start1 = raw_b.index(quote1.encode("utf-8"))
        b_end1 = b_start1 + len(quote1.encode("utf-8"))

        # Law ① violation: float64 truncation (12.3 instead of "12.30") or LLM verdict key -> rejected!
        bad_float = validate_anchored_numeric_tuple_v1(
            raw_b,
            {"byte_start": b_start1, "byte_end": b_end1, "exact_quote": quote1, "values_raw": ["10", 12.3, "0.95"]},
        )
        self.assertFalse(bad_float["ok"])
        self.assertEqual(bad_float["error_code"], "VALUES_RAW_NON_STRING_FLOAT_FORBIDDEN")

        bad_verdict = validate_anchored_numeric_tuple_v1(
            raw_b,
            {
                "byte_start": b_start1,
                "byte_end": b_end1,
                "exact_quote": quote1,
                "values_raw": ["10", "12.30", "0.95"],
                "verdict": "INCONSISTENT",
            },
        )
        self.assertFalse(bad_verdict["ok"])
        self.assertEqual(bad_verdict["error_code"], "LLM_VERDICT_FIELD_FORBIDDEN")

        # Law ② violation: trailing zero stripped in string ("12.3" vs "12.30" in quote) -> lexical miss!
        bad_zero_strip = validate_anchored_numeric_tuple_v1(
            raw_b,
            {"byte_start": b_start1, "byte_end": b_end1, "exact_quote": quote1, "values_raw": ["10", "12.3", "0.95"]},
        )
        self.assertFalse(bad_zero_strip["ok"])
        self.assertEqual(bad_zero_strip["error_code"], "VALUES_RAW_LEXICAL_MISS")

        # Law ② + ③ valid execution: "12.30" at N=10 -> 123/10 = 12.30 (CONSISTENT!)
        res_ok = evaluate_neuro_symbolic_tuple_v1(
            raw_b,
            {
                "kind": "SUMMARY_MEAN_SD_N",
                "byte_start": b_start1,
                "byte_end": b_end1,
                "exact_quote": quote1,
                "values_raw": ["10", "12.30", "0.95"],
                "fields": {"n": 10, "mean": "12.30", "sd": "0.95"},
            },
        )
        self.assertTrue(res_ok["accepted"])
        self.assertEqual(res_ok["verdict"], VERDICT_CONSISTENT)

        # Law ② context_window_160c auto-exemption: "3.45" at N=10 inside "Median (IQR)" sentence -> BENIGN_EXEMPT!
        quote2 = "3.45 ± 0.80 (N = 10)"
        b_start2 = raw_b.index(quote2.encode("utf-8"))
        b_end2 = b_start2 + len(quote2.encode("utf-8"))
        res_med = evaluate_neuro_symbolic_tuple_v1(
            raw_b,
            {
                "kind": "SUMMARY_MEAN_SD_N",
                "byte_start": b_start2,
                "byte_end": b_end2,
                "exact_quote": quote2,
                "values_raw": ["3.45", "0.80", "10"],
                "fields": {"n": 10, "mean": "3.45", "sd": "0.80"},
            },
        )
        self.assertTrue(res_med["accepted"])
        self.assertEqual(res_med["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertFalse(res_med["tier1_curated_candidate"])
        self.assertIn(BENIGN_GUARD_NON_ARITHMETIC_CTX, res_med["exempted_by"])

        # Paragraph-level B6 BH-FDR / Benjamini-Hochberg adjusted p-value auto-exemption on STAT_TRIPLET
        fdr_prose = (
            "All post-hoc p-values were Benjamini-Hochberg FDR adjusted across 6 endpoints. "
            "Arm A exceeded Control, t(28) = 2.50, p = 0.049."
        )
        fdr_b = fdr_prose.encode("utf-8")
        q_stat = "t(28) = 2.50, p = 0.049"
        bs_s = fdr_b.index(q_stat.encode("utf-8"))
        be_s = bs_s + len(q_stat.encode("utf-8"))
        res_fdr = evaluate_neuro_symbolic_tuple_v1(
            fdr_b,
            {
                "kind": "STAT_TRIPLET",
                "byte_start": bs_s,
                "byte_end": be_s,
                "exact_quote": q_stat,
                "values_raw": ["28", "2.50", "0.049"],
                "fields": {"stat_type": "t", "df1": "28", "stat": "2.50", "p": "0.049", "p_operator": "="},
            },
        )
        self.assertTrue(res_fdr["accepted"])
        self.assertEqual(res_fdr["verdict"], VERDICT_BENIGN_EXEMPT)
        self.assertFalse(res_fdr["tier1_curated_candidate"])
        self.assertIn(BENIGN_GUARD_ADJUSTED_P, res_fdr["exempted_by"])

        # V4DZ-BUG-01: Downward-impossible p claim (F(1, 17) = 0.78 -> p_raw = 0.390 claiming p = 0.04)
        # inside a BH-FDR paragraph must NEVER trigger B6 exemption!
        bad_fdr_prose = (
            "All post-hoc p-values were Benjamini-Hochberg FDR adjusted. "
            "Omnibus effect was claimed significant, F(1, 17) = 0.78, p = 0.04."
        )
        bad_fdr_b = bad_fdr_prose.encode("utf-8")
        q_bad_fdr = "F(1, 17) = 0.78, p = 0.04"
        bs_bf = bad_fdr_b.index(q_bad_fdr.encode("utf-8"))
        res_bad_fdr = evaluate_neuro_symbolic_tuple_v1(
            bad_fdr_b,
            {
                "kind": "STAT_TRIPLET",
                "byte_start": bs_bf,
                "byte_end": bs_bf + len(q_bad_fdr),
                "exact_quote": q_bad_fdr,
                "values_raw": ["1", "17", "0.78", "0.04"],
                "fields": {"stat_type": "F", "df1": "1", "df2": "17", "stat": "0.78", "p": "0.04", "p_operator": "="},
            },
        )
        self.assertTrue(res_bad_fdr["accepted"])
        self.assertEqual(res_bad_fdr["verdict"], VERDICT_TIER1_DISCREPANCY)
        self.assertEqual(res_bad_fdr["exempted_by"], [])

    def test_dual_mode_raw_json_and_json_gz_shards_and_reviewer_epoch_switch_ui(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        html_txt = (repo_root / "docs" / "observatory_v4.html").read_text(encoding="utf-8")
        self.assertIn("Manuscript Frozen Snapshot: 10,613", html_txt)
        self.assertIn("Observatory v4.0 Rolling Sharded Corpus", html_txt)

        with tempfile.TemporaryDirectory(prefix="openaudit_dual_fmt_") as td:
            out_dir = Path(td) / "dual_repo"
            rows = [_sample_clean_record(i) for i in range(40)]
            summary = build_observatory_v4_shards(rows, out_dir, wave_size=15, shard_format="both")
            self.assertEqual(summary["shard_format"], "both")
            self.assertGreater(summary["total_shard_raw_bytes"], 0)
            self.assertGreater(summary["total_shard_gz_bytes"], 0)
            self.assertTrue(summary["orphan_gh_pages_under_350mb"])

            q_raw = query_observatory_v4_shard(out_dir, "NCT10000005", prefer_raw_json=True)
            self.assertTrue(q_raw["found"] and q_raw["merkle_verified"])
            self.assertEqual(q_raw["shard_encoding"], "json")

            q_gz = query_observatory_v4_shard(out_dir, "NCT10000005", prefer_raw_json=False)
            self.assertTrue(q_gz["found"] and q_gz["merkle_verified"])
            self.assertEqual(q_gz["shard_encoding"], "json.gz")

    def test_governance_zero_grant_keywords_and_repo_source_under_5mb(self) -> None:
        """Enforce Guardrails ③ & ④: 0 lines of external grant codenames, 0 committed shards, and code+docs < 5 MB."""
        repo_root = Path(__file__).resolve().parent.parent
        # Construct external grant tokens via ASCII byte arrays so literal strings never appear in source
        banned_grant_a = bytes([84, 114, 117, 115, 116, 71, 97, 116, 101]).decode("ascii").lower()
        banned_grant_b = bytes([66, 101, 110, 99, 104, 45, 53, 48, 77]).decode("ascii").lower()

        code_and_docs_bytes = 0
        hits: list[str] = []
        committed_shards: list[str] = []
        for p in repo_root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(repo_root)
            if (
                any(
                    part in {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "dist", "build"}
                    for part in rel.parts
                )
                or p.name.startswith(".coverage")
            ):
                continue
            rel_posix = rel.as_posix()
            if rel_posix.startswith("docs/data/v4/shards/") or p.suffix.lower() == ".oapack":
                committed_shards.append(rel_posix)
            # Exclude frozen JOSS/paper1 raster figures (`figures/*.png`) and legacy PDF technical note on main@219f982
            if not rel_posix.startswith("figures/") and p.name != "TruthLens_OpenAudit_Technical_Note_2026_EN.pdf":
                code_and_docs_bytes += p.stat().st_size
            if p.suffix.lower() in {".py", ".md", ".toml", ".html", ".json", ".yml", ".yaml", ".txt"}:
                low = p.read_text(encoding="utf-8", errors="replace").lower()
                if banned_grant_a in low or banned_grant_b in low:
                    hits.append(rel_posix)

        self.assertEqual(hits, [], f"Grant firewall violation in files: {hits}")
        self.assertEqual(committed_shards, [], f"Shards must live on orphan gh-pages, not code branch: {committed_shards}")
        self.assertLess(
            code_and_docs_bytes,
            5 * 1024 * 1024,
            f"Core code + docs tree ({code_and_docs_bytes} B) exceeds 5 MB cap",
        )

    def test_rfc6962_merkle_non_power_of_two_and_tamper_rejection(self) -> None:
        for tree_n in (1, 2, 3, 5, 7, 13, 64, 129):
            leaves = [rfc6962_leaf_hash(f"leaf-{i}".encode("utf-8")) for i in range(tree_n)]
            root = compute_rfc6962_root(leaves)
            for idx in (0, tree_n // 2, tree_n - 1):
                proof = build_rfc6962_inclusion_proof(leaves, idx)
                self.assertTrue(verify_rfc6962_inclusion_proof(leaves[idx].hex(), idx, tree_n, proof, root))
                tampered_leaf = rfc6962_leaf_hash(b"tampered").hex()
                self.assertFalse(verify_rfc6962_inclusion_proof(tampered_leaf, idx, tree_n, proof, root))

    def test_100k_full_sharded_build_and_sub_50ms_query_plus_1m_bloom_budget(self) -> None:
        with tempfile.TemporaryDirectory(prefix="openaudit_v4_100k_") as td:
            out_dir = Path(td) / "v4_100k"
            summary = build_observatory_v4_shards(
                (_sample_clean_record(i) for i in range(100_000)),
                out_dir,
                wave_size=10_000,
                inline_merkle_proofs=True,
                gzip_level=1,
            )
            self.assertEqual(summary["total_records"], 100_000)
            self.assertEqual(summary["total_scanned_cells"], 200_000_000)
            self.assertEqual(summary["wave_count"], 10)
            self.assertEqual(summary["bucket_count"], 4096)
            self.assertTrue(summary["first_screen_under_150kb"])
            self.assertLess(summary["manifest_bytes"], FIRST_SCREEN_MAX_BYTES)

            for wid in ("WAVE-V4-0001", "WAVE-V4-0010"):
                self.assertTrue(verify_observatory_v4_wave(out_dir, wid)["verified"])

            manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
            probe_ids = [
                "NCT10000000",
                "NCT10024999",
                "https://doi.org/10.1371/journal.pone.2055555",
                "arXiv:2612.15000",
            ]
            t_start = time.perf_counter()
            for pid in probe_ids:
                res = query_observatory_v4_shard(out_dir, pid, verify_merkle=True, cached_manifest=manifest)
                self.assertTrue(res["found"] and res["merkle_verified"])
                self.assertLess(res["elapsed_ms"], 50.0)
            self.assertLess(((time.perf_counter() - t_start) * 1000.0) / len(probe_ids), 50.0)

            per_nibble_1m_items = 1_000_000 // 16
            bf_1m_slice = CompactBloomFilter.for_capacity(per_nibble_1m_items, bits_per_item=10, num_hashes=7)
            for j in range(1000):
                bf_1m_slice.add(f"doi:10.1000/million.{j}")
            self.assertLess(24_576 + len(bf_1m_slice.to_gzip_bytes()), FIRST_SCREEN_MAX_BYTES)

    def test_cli_and_mcp_observatory_v4_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory(prefix="openaudit_v4_cli_") as td:
            td_p = Path(td)
            in_jsonl = td_p / "records.jsonl"
            out_repo = td_p / "repo"
            rows = [_sample_clean_record(i) for i in range(25)]
            in_jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_b = cli_main(
                    ["observatory-shard", "build", str(in_jsonl), str(out_repo), "--wave-size", "10", "--shard-format", "both"]
                )
            self.assertEqual(rc_b, 0)
            self.assertEqual(json.loads(buf.getvalue())["total_records"], 25)

            buf_q = io.StringIO()
            with redirect_stdout(buf_q):
                rc_q = cli_main(["observatory-shard", "query", str(out_repo), "NCT10000012", "--prefer-raw-json"])
            self.assertEqual(rc_q, 0)
            q_doc = json.loads(buf_q.getvalue())
            self.assertTrue(q_doc["found"] and q_doc["merkle_verified"])
            self.assertEqual(q_doc["shard_encoding"], "json")

            mcp_tup = handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "tools/call",
                    "params": {
                        "name": "query_observatory_v4",
                        "arguments": {
                            "action": "verify_anchored_tuple",
                            "source_text": "Arm 1 (N = 20): 3.45 +- 1.12",
                            "anchored_tuple": {
                                "kind": "SUMMARY_MEAN_SD_N",
                                "byte_start": 6,
                                "byte_end": 28,
                                "exact_quote": "(N = 20): 3.45 +- 1.12",
                                "values_raw": ["20", "3.45", "1.12"],
                                "fields": {"n": 20, "mean": "3.45", "sd": "1.12"},
                            },
                        },
                    },
                }
            )
            self.assertFalse(mcp_tup["result"]["isError"])
            self.assertEqual(json.loads(mcp_tup["result"]["content"][0]["text"])["verdict"], VERDICT_CONSISTENT)

    def test_wave1_r1_audit_bug01_to_bug04_regressions(self) -> None:
        from truthlens_openaudit.clinical_verify import (
            is_continuous_percentage_measure,
            is_derived_or_imputed_percentage_endpoint,
        )
        from truthlens_openaudit.observatory_v4 import has_non_arithmetic_estimator_context
        from truthlens_openaudit.stat_verify import verify_stat_triplet

        # WAVE1-BUG-01: within-subject ratio mean (% of episodes per participant)
        self.assertTrue(is_continuous_percentage_measure("% of heartburn episodes per participant"))
        self.assertTrue(has_non_arithmetic_estimator_context("Unit: % of heartburn episodes per participant")[0])

        # WAVE1-BUG-02: unhyphenated Progression Free Survival (PFS) & singular Rubin's Rule imputation
        self.assertTrue(is_derived_or_imputed_percentage_endpoint("6-month Progression Free Survival (PFS)"))
        self.assertTrue(is_derived_or_imputed_percentage_endpoint("Estimated 5-year cumulative incidence of LR"))
        self.assertTrue(
            has_non_arithmetic_estimator_context(
                "Missing data were imputed 100 times. Rubin's Rule combined analyses."
            )[0]
        )

        # WAVE1-BUG-04: t(14) printed under F(1, 14) label (PMC12788899) matches p = 0.0394 (< 0.05, non-reversal)
        vt = verify_stat_triplet("t", "2.272", "0.0394", df1="14")
        self.assertEqual(vt["status"], "CONSISTENT")

        # JATS primary-source ANOVA df notation discoveries:
        # 1) 2x2 ANOVA factor-df shorthand F(1, 1) = 6.42, p = 0.01 (PMC12598685) -> BENIGN_EXEMPT
        from truthlens_openaudit.observatory_v4 import evaluate_neuro_symbolic_tuple_v1, has_stat_df_notation_exemption

        self.assertTrue(has_stat_df_notation_exemption("f", "6.42", "0.01", df1="1", df2="1")[0])
        raw_f11 = b"Two-way ANOVA Genotype: F(1, 1) = 6.42, p = 0.01."
        q_f11 = "F(1, 1) = 6.42, p = 0.01"
        s_f11 = raw_f11.index(q_f11.encode("utf-8"))
        res_f11 = evaluate_neuro_symbolic_tuple_v1(
            raw_f11,
            {
                "kind": "STAT_TRIPLET",
                "byte_start": s_f11,
                "byte_end": s_f11 + len(q_f11),
                "exact_quote": q_f11,
                "values_raw": ["1", "6.42", "0.01"],
                "fields": {"stat_type": "f", "df1": "1", "df2": "1", "stat": "6.42", "p": "0.01"},
            },
        )
        self.assertEqual(res_f11["verdict"], VERDICT_BENIGN_EXEMPT)

        # 2) European thousands-separator df2: F(4, 2.454) = 3.86, p = 0.004 (PMC11646958 -> df2=2454, p=0.0039) -> BENIGN_EXEMPT
        self.assertTrue(has_stat_df_notation_exemption("f", "3.86", "0.004", df1="4", df2="2.454")[0])
        # Genuine mismatch even under df2=2454 must NOT be exempted
        self.assertFalse(has_stat_df_notation_exemption("f", "1.02", "0.001", df1="4", df2="2.454")[0])


if __name__ == "__main__":
    unittest.main()
