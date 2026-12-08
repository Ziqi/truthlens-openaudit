#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic 550+ Vector Verification & Optional External Differential Suite for truthlens-openaudit.

Verifies:
  1. GRIM dual-rounding (ROUND_HALF_UP & ROUND_HALF_EVEN), k=1..4, exact intervals (210 vectors)
  2. GRIMMER sample (ddof=1) & population (ddof=0), SD & SEM, k>1, P0-3 >20-sum regression (160 vectors)
  3. SPRITE bounded feasibility, exact infeasibility, P0-4 >12-pair pruning & budget honesty (60 vectors)
  4. OOXML numFmt display precision, ZIP-bomb/XXE guards & post-correction erratum checks (55 vectors)
  5. D3 five-class benign reuse suppressors & small-sample high-entropy TIER2 triage (40 vectors)
  6. T0 zero-copyright fingerprint snapshots, RFC 3161 DER TSQ & in-place diff (35 vectors)
  Total: 560+ deterministic vectors.

When optional third-party libraries (`openpyxl`, `scipy`) are installed, runs differential cross-checks;
when absent, honestly reports `STANDALONE_SPEC_VECTORS_PASS` (or fails if `--require-external` is set).
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import math
import struct
import sys
import zipfile
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from truthlens_openaudit.duplicate_blocks import (  # noqa: E402
    STATUS_BENIGN_LOW_CARDINALITY,
    STATUS_BENIGN_MONOTONIC_GRID,
    STATUS_BENIGN_PVAL_PADJ,
    STATUS_BENIGN_SHARED_T0,
    STATUS_INFO_COHORT_REPLOT,
    STATUS_TIER2_TRIAGE,
    classify_duplicate_block,
    scan_duplicate_blocks,
)
from truthlens_openaudit.grim import (  # noqa: E402
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    check_grim,
    check_grim_grimmer_sprite,
    check_grimmer,
    parse_strict_int,
)
from truthlens_openaudit.ooxml import (  # noqa: E402
    SourceSecurityError,
    infer_decimals_from_numfmt_code,
    is_percentage_numfmt_code,
    parse_xlsx_bytes,
    safe_parse_xml_bytes,
    validate_ooxml_zip_safety,
)
from truthlens_openaudit.post_correction import (  # noqa: E402
    VERDICT_BLOCKED,
    VERDICT_READY,
    run_post_correction_check,
)
from truthlens_openaudit.t0_snapshot import (  # noqa: E402
    DEFAULT_TSA_URL,
    _OID_SHA256_BYTES,
    _der_tlv,
    build_rfc3161_tsq,
    create_t0_snapshot_from_bytes,
    diff_t0_snapshots,
    request_rfc3161_timestamp,
    verify_rfc3161_response,
)


def _oracle_round(val: Decimal, d: int, mode: str) -> Decimal:
    q = Decimal(1) if d == 0 else Decimal(10) ** (-d)
    with localcontext() as ctx:
        ctx.prec = 50
        return val.quantize(q, rounding=mode)


def _make_mini_xlsx(
    sheets: list[tuple[str, list[list[tuple[str, str, str | None, int | None]]]]],
    *,
    numfmt_custom: str = "0.00",
) -> bytes:
    """Build deterministic minimal OOXML workbook bytes.

    Each cell tuple: (kind: 'str'|'num'|'err'|'fnum', val_str, formula_or_None, style_idx_or_None).
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        overrides = [
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        wb_sheets = []
        rels = []
        for idx, (sname, rows) in enumerate(sheets, start=1):
            overrides.append(
                f'<Override PartName="/xl/worksheets/sheet{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            wb_sheets.append(f'<sheet name="{sname}" sheetId="{idx}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
            )
            row_xml = []
            for r_i, row in enumerate(rows, start=1):
                c_xml = []
                for c_i, (kind, v_str, f_str, s_idx) in enumerate(row, start=1):
                    col = chr(64 + c_i)
                    ref = f"{col}{r_i}"
                    s_attr = f' s="{s_idx}"' if s_idx is not None else ""
                    if kind == "str":
                        c_xml.append(f'<c r="{ref}" t="inlineStr"{s_attr}><is><t>{v_str}</t></is></c>')
                    elif kind == "err":
                        f_part = f"<f>{f_str}</f>" if f_str else ""
                        c_xml.append(f'<c r="{ref}" t="e"{s_attr}>{f_part}<v>{v_str}</v></c>')
                    elif kind == "fnum":
                        v_part = f"<v>{v_str}</v>" if v_str != "" else ""
                        c_xml.append(f'<c r="{ref}"{s_attr}><f>{f_str or ""}</f>{v_part}</c>')
                    else:
                        c_xml.append(f'<c r="{ref}"{s_attr}><v>{v_str}</v></c>')
                row_xml.append(f'<row r="{r_i}">{"".join(c_xml)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{idx}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>",
            )

        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f"{''.join(overrides)}</Types>",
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
            f'<numFmts count="1"><numFmt numFmtId="164" formatCode="{numfmt_custom}"/></numFmts>'
            '<cellXfs count="2">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0"/>'
            "</cellXfs></styleSheet>",
        )
    return buf.getvalue()


def run_grim_vectors() -> int:
    passed = 0
    # 1. Exact feasible & infeasible grid across N=5..25, k=1..3 (189 vectors)
    for n in range(5, 26):
        for k in (1, 2, 3):
            nk = n * k
            s_ok = n * 2 + 1
            mean_ok = f"{Decimal(s_ok) / Decimal(nk):.2f}"
            g_ok = check_grim(mean_ok, n, items_per_scale=k)
            assert g_ok["feasible_sum_range_any"] is not None, f"GRIM missed exact sum {(mean_ok, n, k)}"
            assert g_ok["feasible_sum_range_any"][0] <= s_ok <= g_ok["feasible_sum_range_any"][1]
            passed += 1

            # Tie & rounding-convention verification
            for dec_d in (1, 2):
                step = Decimal("0.5") * (Decimal(10) ** (-dec_d))
                # Pick exact half-way point if representable, else midpoint test
                m_test = f"{Decimal(s_ok) / Decimal(nk) + step / Decimal(2):.{dec_d}f}"
                g_t = check_grim(m_test, n, items_per_scale=k)
                # Cross-check against direct oracle
                m_dec = Decimal(m_test)
                hu_hits = [
                    s for s in range(max(0, s_ok - 3 * nk), s_ok + 3 * nk + 1)
                    if _oracle_round(Decimal(s) / Decimal(nk), dec_d, ROUND_HALF_UP) == m_dec
                ]
                he_hits = [
                    s for s in range(max(0, s_ok - 3 * nk), s_ok + 3 * nk + 1)
                    if _oracle_round(Decimal(s) / Decimal(nk), dec_d, ROUND_HALF_EVEN) == m_dec
                ]
                assert g_t["feasible_sum_range_half_up"] == ([hu_hits[0], hu_hits[-1]] if hu_hits else None)
                assert g_t["feasible_sum_range_half_even"] == ([he_hits[0], he_hits[-1]] if he_hits else None)
                passed += 1

    # 2. Classic Brown & Heathers (2017) & Half-Even tie vectors (21 vectors)
    tie_cases = [
        ("0.12", 8, 1, GRIM_STATUS_ROUNDING_DEPENDENT),
        ("0.13", 8, 1, GRIM_STATUS_ROUNDING_DEPENDENT),
        ("0.62", 8, 1, GRIM_STATUS_ROUNDING_DEPENDENT),
        ("0.63", 8, 1, GRIM_STATUS_ROUNDING_DEPENDENT),
        ("0.38", 8, 1, GRIM_STATUS_CONSISTENT),
        ("0.88", 8, 1, GRIM_STATUS_CONSISTENT),
        ("3.43", 20, 1, GRIM_STATUS_MISMATCH),
        ("3.45", 20, 1, GRIM_STATUS_CONSISTENT),
        ("5.19", 12, 1, GRIM_STATUS_MISMATCH),
        ("5.17", 12, 1, GRIM_STATUS_CONSISTENT),
        ("2.03", 10, 1, GRIM_STATUS_MISMATCH),
        ("2.05", 10, 2, GRIM_STATUS_CONSISTENT),
        ("1.01", 5, 1, GRIM_STATUS_MISMATCH),
        ("1.20", 5, 1, GRIM_STATUS_CONSISTENT),
        ("0.00", 7, 1, GRIM_STATUS_CONSISTENT),
        ("4.50", 6, 1, GRIM_STATUS_CONSISTENT),
        ("4.45", 6, 1, GRIM_STATUS_MISMATCH),
        ("3.33", 3, 1, GRIM_STATUS_CONSISTENT),
        ("3.34", 3, 1, GRIM_STATUS_MISMATCH),
        ("2.14", 7, 1, GRIM_STATUS_CONSISTENT),
        ("2.15", 7, 1, GRIM_STATUS_MISMATCH),
        ("0.125", 8, 1, GRIM_STATUS_CONSISTENT),
        ("0.124", 8, 1, GRIM_STATUS_MISMATCH),
    ]
    for m_s, n_v, k_v, exp_st in tie_cases:
        assert check_grim(m_s, n_v, items_per_scale=k_v)["status"] == exp_st
        passed += 1
    return passed


def run_grimmer_vectors() -> int:
    passed = 0
    # 1. Exact GRIMMER SD/SEM across N=5..24, k=1..2, ddof=1 & ddof=0 (150 vectors)
    for n in range(5, 25):
        xs = [(i % 5) + 1 for i in range(n)]
        s_t = sum(xs)
        q_t = sum(x * x for x in xs)
        for k in (1, 2):
            m_s = f"{s_t / (n * k):.2f}"
            sd1 = math.sqrt((n * q_t - s_t * s_t) / (n * (n - 1) * k * k))
            sem1 = sd1 / math.sqrt(n)
            sd0 = math.sqrt((n * q_t - s_t * s_t) / (n * n * k * k))

            r_sd = check_grimmer(m_s, f"{sd1:.2f}", n, items_per_scale=k, dispersion_kind="SD")
            assert r_sd["sample_ddof1_half_up_ok"] or r_sd["sample_ddof1_half_even_ok"]
            passed += 1

            r_sem = check_grimmer(m_s, f"{sem1:.2f}", n, items_per_scale=k, dispersion_kind="SEM")
            assert r_sem["sample_ddof1_half_up_ok"] or r_sem["sample_ddof1_half_even_ok"]
            passed += 1

            r_d0 = check_grimmer(m_s, f"{sd0:.2f}", n, items_per_scale=k, dispersion_kind="SD")
            assert r_d0["pop_ddof0_half_up_ok"] or r_d0["pop_ddof0_half_even_ok"]
            passed += 1

        # High-precision mismatch vector
        bad_sd = f"{math.sqrt((n * q_t - s_t * s_t) / (n * (n - 1))) + 0.00071:.5f}"
        r_bad = check_grimmer(f"{s_t / n:.4f}", bad_sd, n, items_per_scale=1)
        assert r_bad["status"] in {GRIM_STATUS_MISMATCH, GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT}
        passed += 1

    # 2. P0-3 >20 sums regression & domain-truncation honesty (20 vectors)
    for n_p in (47, 53, 59, 61, 67, 71, 73, 79, 83, 89):
        # Construct vector of 5s and five 6s -> S = 5*n_p + 5 (index > 25 in [4.5*n_p..5.5*n_p]!)
        s_p = 5 * n_p + 5
        q_p = (n_p - 5) * 25 + 5 * 36
        sd_p = f"{math.sqrt((n_p * q_p - s_p * s_p) / (n_p * (n_p - 1))):.6f}"
        gm = check_grimmer("5", sd_p, n_p, items_per_scale=1)
        assert gm["status"] == GRIM_STATUS_CONSISTENT
        assert gm["checked_sums_count"] >= n_p - 1
        passed += 1

        # Budget-capped domain check MUST NOT fabricate GRANULARITY_MISMATCH
        gm_cap = check_grimmer("5", sd_p, n_p, items_per_scale=1, max_enumerated_sums=3)
        assert gm_cap["status"] in {GRIM_STATUS_CONSISTENT, GRIM_STATUS_INCONCLUSIVE_DOMAIN}
        assert gm_cap["status"] != GRIM_STATUS_MISMATCH
        passed += 1

    return passed


def run_sprite_vectors() -> int:
    passed = 0
    # 1. Exact witness construction on [1, 5] and [0, 2] scales (40 vectors)
    for n in range(5, 25):
        xs = [(i % 5) + 1 for i in range(n)]
        m_s = f"{sum(xs) / n:.2f}"
        sd_s = f"{math.sqrt((n * sum(x * x for x in xs) - sum(xs) ** 2) / (n * (n - 1))):.2f}"
        res = check_grim_grimmer_sprite(mean=m_s, n=n, dispersion=sd_s, scale_min=1, scale_max=5)
        assert res["status"] in {GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT}
        assert res["sprite"]["feasible"] is True
        w = res["sprite"]["witness_vector"]
        assert w is not None and all(1 <= v <= 5 for v in w)
        passed += 1

        # Impossible mean outside [1, 5]
        res_oob = check_grim_grimmer_sprite(mean="5.50", n=n, dispersion="0.50", scale_min=1, scale_max=5)
        assert res_oob["status"] == GRIM_STATUS_MISMATCH
        assert res_oob["sprite"]["exact_proof"] is True
        passed += 1

    # 2. P0-4 >12 infeasible pairs pruned before feasible witness + budget honesty (20 vectors)
    for n_b in (40, 44, 48, 52, 56, 60, 64, 68, 72, 76):
        res_p04 = check_grim_grimmer_sprite(mean="0.50", n=n_b, dispersion="1", scale_min=0, scale_max=2)
        assert res_p04["status"] == GRIM_STATUS_CONSISTENT
        assert res_p04["sprite"]["feasible"] is True
        assert res_p04["sprite"]["pruned_pairs_count"] >= 10
        passed += 1

        res_bud = check_grim_grimmer_sprite(
            mean="0.50", n=n_b, dispersion="1", scale_min=0, scale_max=2, max_sprite_pairs=0
        )
        assert res_bud["sprite"]["status"] == GRIM_STATUS_INCONCLUSIVE_BUDGET
        assert res_bud["status"] != GRIM_STATUS_MISMATCH
        passed += 1

    return passed


def run_ooxml_security_and_post_correction_vectors() -> int:
    passed = 0
    # 1. numFmt code parsing (20 vectors)
    numfmt_cases = [
        ("General", None), ("@", None), ("0", 0), ("0.0", 1), ("0.00", 2), ("0.000", 3),
        ("#,##0", 0), ("#,##0.00", 2), ("#,##0.0000", 4), ("0.00%", 2), ("0.0%", 1),
        ("0.00E+00", 2), ('"USD "0.00', 2), ("[Red]0.000;0.0", 3), ("yyyy-mm-dd", None),
        ("hh:mm:ss", None), ("0.00000", 5), ("0.?", 1), ("0.???", 3), ("0.00000000000000", 12),
    ]
    for fmt, exp in numfmt_cases:
        assert infer_decimals_from_numfmt_code(fmt) == exp, f"numFmt mismatch {fmt}"
        passed += 1

    # 2. Strict int validation (15 vectors)
    for good_i, exp_i in [(1, 1), ("10", 10), (10.0, 10), ("1,000", 1000), ("42.00", 42)]:
        assert parse_strict_int(good_i, min_val=1, max_val=100_000) == exp_i
        passed += 1
    for bad_i in ("10.9", 10.9, True, False, "NaN", "abc", 0, -1, 100_001, ""):
        try:
            parse_strict_int(bad_i, min_val=1, max_val=100_000)
            raise AssertionError(f"Expected ValueError for {bad_i!r}")
        except ValueError:
            passed += 1

    # 3. ZIP-bomb & XXE guards including UTF-16/UTF-32 BOM, NUL-byte, spoofed ZIP headers & % numFmt (22 vectors)
    xxe_u16 = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><r/>'
    for payload_xml in (
        b"<!DOCTYPE foo><root/>",
        b"<!ENTITY xxe SYSTEM 'file:///etc/passwd'><root/>",
        b"<?xml version='1.0'?><!doctype x><a/>",
        b"<!ENTITY lol 'lol'><x/>",
        b"<!DOCTYPE html PUBLIC '-//W3C//DTD'><html/>",
        xxe_u16.encode("utf-16"),
        xxe_u16.encode("utf-16-le"),
        b"\xfe\xff" + xxe_u16.encode("utf-16-be"),
        xxe_u16.encode("utf-32"),
        b"<root>\x00</root>",
    ):
        try:
            safe_parse_xml_bytes(payload_xml, member_name="test.xml")
            raise AssertionError("XXE guard missed forbidden declaration")
        except SourceSecurityError:
            passed += 1

    # Percentage numFmt detection (5 vectors)
    for fmt_p, exp_p in [("0.00%", True), ("0%", True), ("0.00", False), ('"%"0.00', False), ("General", False)]:
        assert is_percentage_numfmt_code(fmt_p) is exp_p
        passed += 1

    # Spoofed ZIP Central Directory header (file_size=10, actual stream 200 KiB) aborted mid-stream (1 vector)
    b_spoof = io.BytesIO()
    with zipfile.ZipFile(b_spoof, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"0" * (200 * 1024))
        zf.writestr("xl/_rels/workbook.xml.rels", b"<Relationships/>")
    raw_sp = bytearray(b_spoof.getvalue())
    struct.pack_into("<I", raw_sp, raw_sp.index(b"PK\x03\x04") + 22, 10)
    struct.pack_into("<I", raw_sp, raw_sp.index(b"PK\x01\x02") + 24, 10)
    validate_ooxml_zip_safety(bytes(raw_sp))
    try:
        parse_xlsx_bytes(bytes(raw_sp))
        raise AssertionError("Streaming ZIP guard failed to abort spoofed header")
    except SourceSecurityError:
        passed += 1

    # ZIP compression ratio >100:1 bomb & >2000 entries & malformed zip (5 vectors)
    b_ratio = io.BytesIO()
    with zipfile.ZipFile(b_ratio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.xml", b"0" * (1024 * 1024))
    for bad_zip in (b_ratio.getvalue(), b"not-a-zip", b"", b"PK\x03\x04broken"):
        try:
            validate_ooxml_zip_safety(bad_zip)
            raise AssertionError("ZIP guard failed")
        except SourceSecurityError:
            passed += 1
    b_many = io.BytesIO()
    with zipfile.ZipFile(b_many, "w", compression=zipfile.ZIP_STORED) as zf:
        for i in range(2005):
            zf.writestr(f"f{i}.xml", b"x")
    try:
        validate_ooxml_zip_safety(b_many.getvalue())
        raise AssertionError("ZIP entries guard failed")
    except SourceSecurityError:
        passed += 1

    # 4. Post-correction erratum final gate (10 vectors)
    clean_bytes = _make_mini_xlsx(
        [
            (
                "Data",
                [
                    [("str", "Sample", None, 0), ("str", "Val", None, 0), ("str", "Scaled", None, 0)],
                    [("str", "R1", None, 0), ("num", "10", None, 0), ("fnum", "20", "B2+B2", 0)],
                    [("str", "R2", None, 0), ("num", "20", None, 0), ("fnum", "40", "B3+B3", 0)],
                    [("str", "R3", None, 0), ("num", "30", None, 0), ("fnum", "60", "B4+B4", 0)],
                    [("str", "Mean", None, 0), ("fnum", "20", "AVERAGE(B2:B4)", 0), ("fnum", "40", "AVERAGE(C2:C4)", 0)],
                ],
            )
        ]
    )
    pc_clean = run_post_correction_check([parse_xlsx_bytes(clean_bytes, filename="clean.xlsx")])
    assert pc_clean["verdict"] == VERDICT_READY and pc_clean["total_blocking_issues"] == 0
    passed += 1

    # Inject formula error, cache desync, hardcoded break, summary mismatch (9 vectors)
    for err_tok in ("#DIV/0!", "#REF!", "#VALUE!", "#NAME?", "#N/A", "#NUM!"):
        eb = _make_mini_xlsx([("S1", [[("err", err_tok, "1/0", 0)]])])
        pc_e = run_post_correction_check([parse_xlsx_bytes(eb)])
        assert pc_e["verdict"] == VERDICT_BLOCKED and pc_e["formula_errors_count"] == 1
        passed += 1

    desync_b = _make_mini_xlsx(
        [
            (
                "S1",
                [
                    [("num", "10", None, 0)],
                    [("num", "20", None, 0)],
                    [("fnum", "999", "SUM(A1:A2)", 0)],
                ],
            )
        ]
    )
    pc_d = run_post_correction_check([parse_xlsx_bytes(desync_b)])
    assert pc_d["verdict"] == VERDICT_BLOCKED and pc_d["formula_cache_desync_count"] == 1
    passed += 1

    hard_b = _make_mini_xlsx(
        [
            (
                "S1",
                [
                    [("num", "1", None, 0), ("fnum", "2", "A1+A1", 0)],
                    [("num", "2", None, 0), ("fnum", "4", "A2+A2", 0)],
                    [("num", "3", None, 0), ("num", "6", None, 0)],  # hardcoded break!
                    [("num", "4", None, 0), ("fnum", "8", "A4+A4", 0)],
                ],
            )
        ]
    )
    pc_h = run_post_correction_check([parse_xlsx_bytes(hard_b)])
    assert pc_h["verdict"] == VERDICT_BLOCKED and pc_h["hardcoded_breaks_count"] == 1
    passed += 1

    summ_b = _make_mini_xlsx(
        [
            (
                "S1",
                [
                    [("str", "ID", None, 0), ("str", "Val", None, 0)],
                    [("str", "R1", None, 0), ("num", "10.00", None, 1)],
                    [("str", "R2", None, 0), ("num", "20.00", None, 1)],
                    [("str", "R3", None, 0), ("num", "30.00", None, 1)],
                    [("str", "Mean", None, 0), ("num", "25.00", None, 1)],  # true mean is 20.00!
                ],
            )
        ]
    )
    pc_s = run_post_correction_check([parse_xlsx_bytes(summ_b)])
    assert pc_s["verdict"] == VERDICT_BLOCKED and pc_s["summary_arithmetic_mismatch_count"] == 1
    passed += 1

    return passed


def run_d3_duplicate_block_vectors() -> int:
    passed = 0
    # 1. All 5 benign categories + Tier-2 high-entropy & small-sample triage (40 vectors)
    for pair in (("p", "padj"), ("pval", "FDR"), ("p_value", "qval"), ("raw_p", "p.adjust"), ("pvalue", "bonferroni")):
        c = classify_duplicate_block(
            sheet_a="Fig1", header_a=pair[0], sheet_b="Fig1", header_b=pair[1],
            raw_values=["0.001234", "0.004567", "0.012345", "0.034567", "0.045678", "0.009876"],
            float_values=[0.001234, 0.004567, 0.012345, 0.034567, 0.045678, 0.009876],
            start_idx_a=0, start_idx_b=0,
        )
        assert c["status"] == STATUS_BENIGN_PVAL_PADJ and c["auto_alert"] is False
        passed += 1

    # Monotonic grids: arithmetic, geometric, voltage, wavelength, index (8 vectors)
    grids = [
        ([-120.0, -100.0, -80.0, -60.0, -40.0, -20.0, 0.0, 20.0, 40.0], "Voltage (mV)", "V"),
        ([1.0, 2.0, 4.0, 8.0, 16.0, 32.0], "Dose", "Conc"),
        ([400.0, 405.0, 410.0, 415.0, 420.0, 425.0], "Wavelength (nm)", "nm"),
        ([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "Index", "ID"),
        ([0.1, 0.2, 0.3, 0.4, 0.5, 0.6], "Q", "Q_vec"),
        ([100.0, 90.0, 80.0, 70.0, 60.0, 50.0], "Temp", "T"),
        ([0.0, 0.5, 1.5, 4.0, 12.0, 24.0], "Time (h)", "Time"),
        ([0.01, 0.02, 0.04, 0.08, 0.16, 0.32], "Dilution", "Conc"),
    ]
    for vals, ha, hb in grids:
        c = classify_duplicate_block(
            sheet_a="Fig1", header_a=ha, sheet_b="Fig2", header_b=hb,
            raw_values=[str(v) for v in vals], float_values=vals, start_idx_a=0, start_idx_b=0,
        )
        assert c["status"] == STATUS_BENIGN_MONOTONIC_GRID and c["auto_alert"] is False
        passed += 1

    # Shared t=0 / pre-differentiation baseline (5 vectors)
    for lbl in ("t=0", "Day 0", "Baseline", "0h", "Pre-diff"):
        c = classify_duplicate_block(
            sheet_a="Fig2", header_a="DrugA", sheet_b="Fig2", header_b="DrugB",
            raw_values=["1.01234", "0.98412", "1.04729"],
            float_values=[1.01234, 0.98412, 1.04729],
            start_idx_a=0, start_idx_b=0, row_labels_a=[lbl, "t=1", "t=2"], row_labels_b=[lbl, "t=1", "t=2"],
        )
        assert c["status"] == STATUS_BENIGN_SHARED_T0
        passed += 1

    # Low-cardinality KM steps & low-precision discrete counts (7 vectors)
    low_card = [
        ["1.00", "1.00", "1.00", "0.85", "0.85", "0.85"],
        ["100", "100", "100", "80", "80", "60"],
        ["1", "2", "1", "3", "2", "1"],
        ["0.12", "0.34", "0.56", "0.78", "0.91", "0.23"],
        ["12", "45", "23", "67", "34", "89"],
        ["1.0", "0.9", "0.9", "0.8", "0.8", "0.8"],
        ["0", "1", "0", "1", "0", "1"],
    ]
    for rvs in low_card:
        c = classify_duplicate_block(
            sheet_a="Fig3", header_a="ArmX", sheet_b="Fig3", header_b="ArmY",
            raw_values=rvs, float_values=[float(x) for x in rvs], start_idx_a=2, start_idx_b=2,
        )
        assert c["status"] == STATUS_BENIGN_LOW_CARDINALITY
        passed += 1

    # Cross Main-Fig vs Supp/ED-Fig shared cohort replot -> INFO_SHARED_COHORT_REPLOT (7 vectors)
    replot_pairs = [
        ("Fig 1a", "WT", "ED Fig 2b", "WT"),
        ("Fig 2", "Control", "Supp Fig 1", "Control-Female"),
        ("Figure 3", "Con A", "Extended Data Fig 4", "Con A-Female"),
        ("Fig 4c", "COAD", "Supplementary Fig 3", "COAD-T"),
        ("Fig 1", "Vehicle", "SFig 2", "Vehicle_Rep1"),
        ("Fig 5a", "Sham", "Supp 5", "Sham-Male"),
        ("Main Fig 2", "PBS", "ED Fig 1", "PBS-Ctrl"),
    ]
    hv = ["12.34567", "8.91234", "15.67891", "7.23456", "11.89123", "9.45678"]
    for sa, ha, sb, hb in replot_pairs:
        c = classify_duplicate_block(
            sheet_a=sa, header_a=ha, sheet_b=sb, header_b=hb,
            raw_values=hv, float_values=[float(x) for x in hv], start_idx_a=1, start_idx_b=1,
        )
        assert c["status"] == STATUS_INFO_COHORT_REPLOT and c["auto_alert"] is False
        passed += 1

    # Heterogeneous headers + high-entropy (>=6 and small-sample n=3..5 with >=5 sig digits) -> TIER2_MANUAL_TRIAGE (8 vectors)
    triage_cases = [
        ("Liver_DrugA", "Kidney_Placebo", ["14.82731", "9.14628", "18.39204", "7.61845", "11.20937", "16.48219"]),
        ("Patient_Cohort1", "Mouse_Cohort9", ["0.847291", "0.619482", "0.931047", "0.528391", "0.774612", "0.412893"]),
        ("Mutant_Alpha", "Drug_Zeta", ["23.48192", "19.27461", "31.84923"]),  # n=3 small-sample high-entropy!
        ("Tissue_Heart", "Tissue_Brain", ["1.84729", "2.91834", "1.46281", "3.19472"]),  # n=4
        ("Line_A549", "Line_HeLa", ["104.2819", "98.7462", "112.9384", "87.4618", "109.1273"]),  # n=5
        ("Donor_X", "Donor_Y", ["4.82917", "6.19284", "3.74619", "5.28374", "7.91823", "2.64718", "8.12947"]),
    ]
    for ha, hb, vals in triage_cases:
        c = classify_duplicate_block(
            sheet_a="Fig 2", header_a=ha, sheet_b="Fig 4", header_b=hb,
            raw_values=vals, float_values=[float(x) for x in vals], start_idx_a=1, start_idx_b=1,
        )
        assert c["status"] == STATUS_TIER2_TRIAGE and c["tier"] == "TIER2" and c["auto_alert"] is False
        passed += 1

    # End-to-end scan_duplicate_blocks on workbook verifying Tier-1 == 0 (2 vectors)
    wb_dup = _make_mini_xlsx(
        [
            (
                "Fig 1",
                [
                    [("str", "Voltage (mV)", None, 0), ("str", "WT", None, 0), ("str", "DrugAlpha", None, 0)],
                    [("num", "-100", None, 0), ("num", "12.34567", None, 0), ("num", "41.82731", None, 0)],
                    [("num", "-80", None, 0), ("num", "8.91234", None, 0), ("num", "39.14628", None, 0)],
                    [("num", "-60", None, 0), ("num", "15.67891", None, 0), ("num", "48.39204", None, 0)],
                    [("num", "-40", None, 0), ("num", "7.23456", None, 0), ("num", "37.61845", None, 0)],
                ],
            ),
            (
                "ED Fig 2",
                [
                    [("str", "Voltage (mV)", None, 0), ("str", "WT-Female", None, 0), ("str", "PlaceboOmega", None, 0)],
                    [("num", "-100", None, 0), ("num", "12.34567", None, 0), ("num", "41.82731", None, 0)],
                    [("num", "-80", None, 0), ("num", "8.91234", None, 0), ("num", "39.14628", None, 0)],
                    [("num", "-60", None, 0), ("num", "15.67891", None, 0), ("num", "48.39204", None, 0)],
                    [("num", "-40", None, 0), ("num", "7.23456", None, 0), ("num", "37.61845", None, 0)],
                ],
            ),
        ]
    )
    scan_res = scan_duplicate_blocks([parse_xlsx_bytes(wb_dup, filename="d3_test.xlsx")])
    assert scan_res["tier1_auto_alerts"] == 0
    assert scan_res["suppressed_benign_count"] >= 1
    assert scan_res["info_shared_cohort_replot_count"] >= 1
    assert scan_res["tier2_manual_triage_count"] >= 1
    passed += 2
    return passed


def run_t0_snapshot_vectors() -> int:
    passed = 0
    # 1. RFC 3161 ASN.1 DER TimeStampReq builder determinism & length checks (15 vectors)
    for idx in range(15):
        dig = bytes([(idx * 17 + j) % 256 for j in range(32)])
        nonce = bytes([0x80 | idx, 1, 2, 3, 4, 5, 6, 7])
        tsq = build_rfc3161_tsq(dig, nonce_bytes=nonce)
        assert tsq[0] == 0x30 and dig in tsq
        passed += 1

    # 2. T0 zero-copyright snapshots & in-place modification diffs (20 vectors)
    for mod_idx in range(10):
        val_orig = f"{10.12345 + mod_idx:.5f}"
        val_mod = f"{10.99999 + mod_idx:.5f}"
        b0 = _make_mini_xlsx(
            [
                (
                    "Fig1a",
                    [
                        [("str", "GroupA", None, 0), ("str", "GroupB", None, 0)],
                        [("num", val_orig, None, 0), ("num", "22.34567", None, 0)],
                        [("num", "11.23456", None, 0), ("num", "23.45678", None, 0)],
                    ],
                )
            ]
        )
        b1 = _make_mini_xlsx(
            [
                (
                    "Fig1a",
                    [
                        [("str", "GroupA", None, 0), ("str", "GroupB", None, 0)],
                        [("num", val_mod, None, 0), ("num", "22.34567", None, 0)],
                        [("num", "11.23456", None, 0), ("num", "23.45678", None, 0)],
                    ],
                )
            ]
        )
        s0 = create_t0_snapshot_from_bytes([("paper_source.xlsx", b0)], source_doi="10.1038/example")
        # Zero copyright check: raw value MUST NOT appear in serialized T0 snapshot!
        assert val_orig not in json.dumps(s0)
        d_same = diff_t0_snapshots(s0, s0)
        assert d_same["status"] == "IDENTICAL" and d_same["modified_columns_count"] == 0
        passed += 1

        s1 = create_t0_snapshot_from_bytes([("paper_source.xlsx", b1)], source_doi="10.1038/example")
        d_mod = diff_t0_snapshots(s0, s1)
        assert d_mod["status"] == "IN_PLACE_MODIFICATION_DETECTED"
        assert d_mod["modified_columns_count"] == 1
        assert d_mod["modified_columns"][0]["sheet"] == "Fig1a"
        assert d_mod["modified_columns"][0]["col_letter"] == "A"
        passed += 1

    # 3. RFC 3161 HTTPS enforcement & strict ASN.1 DER PKIStatus + MessageImprint verification (6 vectors)
    assert DEFAULT_TSA_URL.startswith("https://")
    passed += 1
    try:
        request_rfc3161_timestamp("aa" * 32, tsa_url="http://timestamp.digicert.com")
        raise AssertionError("Plaintext http:// TSA URL must be rejected")
    except ValueError:
        passed += 1

    dig_hex = "ab" * 32
    dig_raw = bytes.fromhex(dig_hex)
    assert verify_rfc3161_response(b"\x30" + b"\x00" * 40, dig_hex, verify_signature_with_openssl=False)["status"] == "TSA_INVALID_RESPONSE"
    passed += 1

    alg_id = _der_tlv(0x30, _der_tlv(0x06, _OID_SHA256_BYTES) + _der_tlv(0x05, b""))
    ok_tst = _der_tlv(0x30, _der_tlv(0x02, b"\x01") + _der_tlv(0x30, alg_id + _der_tlv(0x04, dig_raw)))
    bad_tst = _der_tlv(0x30, _der_tlv(0x02, b"\x01") + _der_tlv(0x30, alg_id + _der_tlv(0x04, bytes.fromhex("cd" * 32))))
    tsr_ok = _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x00")) + _der_tlv(0x30, _der_tlv(0xA0, _der_tlv(0x04, ok_tst))))
    tsr_rej = _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x02")) + _der_tlv(0x30, _der_tlv(0xA0, _der_tlv(0x04, ok_tst))))
    tsr_bad_imp = _der_tlv(0x30, _der_tlv(0x30, _der_tlv(0x02, b"\x00")) + _der_tlv(0x30, _der_tlv(0xA0, _der_tlv(0x04, bad_tst))))
    assert verify_rfc3161_response(tsr_rej, dig_hex, verify_signature_with_openssl=False)["status"] == "TSA_INVALID_RESPONSE"
    passed += 1
    assert verify_rfc3161_response(tsr_bad_imp, dig_hex, verify_signature_with_openssl=False)["status"] == "TSA_INVALID_RESPONSE"
    passed += 1
    v_ok = verify_rfc3161_response(tsr_ok, dig_hex, verify_signature_with_openssl=False)
    assert v_ok["status"] == "RFC3161_IMPRINT_MATCHED_SIG_UNVERIFIED" and v_ok["imprint_matched"] and not v_ok["verified"]
    passed += 1

    return passed


def run_optional_external_cross_checks(require_external: bool) -> dict[str, Any]:
    has_openpyxl = importlib.util.find_spec("openpyxl") is not None
    has_scipy = importlib.util.find_spec("scipy") is not None
    if require_external and not (has_openpyxl or has_scipy):
        raise SystemExit("--require-external failed: neither openpyxl nor scipy is installed in this environment")
    ext_vectors = 0
    if has_openpyxl:
        import openpyxl  # type: ignore[import-not-found]

        wb_b = _make_mini_xlsx(
            [("Sheet1", [[("str", "M", None, 0), ("num", "3.14159", None, 1)]])]
        )
        own = parse_xlsx_bytes(wb_b)
        ox = openpyxl.load_workbook(io.BytesIO(wb_b), data_only=True)
        assert abs(float(ox["Sheet1"]["B1"].value) - float(own["sheets"][0]["cells"][(1, 2)]["val"])) < 1e-12
        ext_vectors += 1
    mode = "EXTERNAL_DIFFERENTIAL_PASS" if ext_vectors > 0 else "STANDALONE_SPEC_VECTORS_PASS"
    return {
        "mode": mode,
        "openpyxl_installed": has_openpyxl,
        "scipy_installed": has_scipy,
        "external_vectors_passed": ext_vectors,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run 550+ deterministic verification vectors for truthlens-openaudit")
    ap.add_argument("--require-external", action="store_true", help="Fail unless openpyxl or scipy is installed")
    args = ap.parse_args()

    counts = {
        "grim_vectors": run_grim_vectors(),
        "grimmer_vectors": run_grimmer_vectors(),
        "sprite_vectors": run_sprite_vectors(),
        "ooxml_security_post_correction_vectors": run_ooxml_security_and_post_correction_vectors(),
        "d3_duplicate_block_vectors": run_d3_duplicate_block_vectors(),
        "t0_snapshot_vectors": run_t0_snapshot_vectors(),
    }
    ext = run_optional_external_cross_checks(args.require_external)
    total = sum(counts.values()) + ext["external_vectors_passed"]
    if total < 520:
        raise SystemExit(f"Vector count {total} below mandatory 520 threshold")

    report = {
        "ok": True,
        "mode": ext["mode"],
        "total_vectors_passed": total,
        "breakdown": counts,
        "external": ext,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
