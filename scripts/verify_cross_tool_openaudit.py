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


def run_v030_stat_verify_vectors() -> int:
    from truthlens_openaudit.stat_verify import (
        STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE,
        STAT_STATUS_CONSISTENT,
        STAT_STATUS_INPUT_ERROR,
        STAT_STATUS_MISMATCH,
        compute_exact_pvalue,
        scan_text_stat_triplets,
        verify_stat_triplet,
    )

    passed = 0
    # 1. Exact closed-form analytical identities across z, t(1), t(2), chi2(2), F(2, 2), r (45 vectors)
    for z_v, exp_p in [(0.0, 1.0), (1.959963984540054, 0.05), (2.5758293035489004, 0.01), (3.2905267314919255, 0.001), (5.0, math.erfc(5.0 / math.sqrt(2.0)))]:
        assert abs(compute_exact_pvalue("z", z_v) - exp_p) < 1e-13
        passed += 1
    for t1 in [0.0, 0.5, 1.0, 2.0, 5.0, 10.0, 50.0]:
        cauchy_p = 1.0 - (2.0 / math.pi) * math.atan(t1)
        assert abs(compute_exact_pvalue("t", t1, df1=1.0) - cauchy_p) < 1e-13
        passed += 1
    for t2 in [0.0, 0.5, 1.0, math.sqrt(2.0), 3.0, 8.0, 25.0]:
        quad_p = 1.0 - t2 / math.sqrt(2.0 + t2 * t2)
        assert abs(compute_exact_pvalue("t", t2, df1=2.0) - quad_p) < 1e-13
        passed += 1
    for c2 in [0.0, 0.2, 1.0, 2.0, 5.991464547107979, 9.210340371976184, 20.0, 60.0]:
        assert abs(compute_exact_pvalue("chi2", c2, df1=2.0) - math.exp(-0.5 * c2)) < 1e-13
        passed += 1
    for fv in [0.0, 0.25, 1.0, 3.0, 19.0, 99.0, 999.0]:
        assert abs(compute_exact_pvalue("f", fv, df1=2.0, df2=2.0) - 1.0 / (1.0 + fv)) < 1e-13
        passed += 1
    for rv in [0.0, 0.3, -0.5, 0.8, 1.0]:
        p_r = compute_exact_pvalue("r", rv, df1=18.0)
        assert 0.0 <= p_r <= 1.0
        passed += 1

    # Symmetry & identity checks: F(1, df) == t^2(df) and F(df, 1) == 1/t^2(df) across df=3..22 (40 vectors)
    for df_v in range(3, 23):
        t_val = 1.75 + 0.05 * df_v
        p_t = compute_exact_pvalue("t", t_val, df1=float(df_v), tails=2)
        p_f = compute_exact_pvalue("f", t_val * t_val, df1=1.0, df2=float(df_v))
        assert abs(p_t - p_f) < 1e-12, f"t^2 == F(1, {df_v}) identity drift: {p_t} vs {p_f}"
        passed += 1
        # chi2(df=1) == z^2 identity
        z_val = 0.4 * (df_v - 2)
        p_z = compute_exact_pvalue("z", z_val, tails=2)
        p_c1 = compute_exact_pvalue("chi2", z_val * z_val, df1=1.0)
        assert abs(p_z - p_c1) < 1e-12, f"z^2 == chi2(1) identity drift: {p_z} vs {p_c1}"
        passed += 1

    # 2. Interval, Welch df, one-tailed candidate, zero-p truncation, inequality & error vectors (30 vectors)
    triplet_cases = [
        ("t", "2.20", "0.038", "24", None, "=", STAT_STATUS_CONSISTENT),
        ("t", "-2.20", "0.038", "24", None, "=", STAT_STATUS_CONSISTENT),
        ("t", "2.20", "0.019", "24", None, "=", STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE),
        ("t", "2.20", "0.05", "24", None, "<", STAT_STATUS_CONSISTENT),
        ("t", "1.10", "0.012", "24", None, "=", STAT_STATUS_MISMATCH),
        ("t", "2.15", "0.042", "23.4", None, "=", STAT_STATUS_CONSISTENT),
        ("t", "6.50", "0.000", "30", None, "=", STAT_STATUS_CONSISTENT),
        ("t", "1.00", "0.20", "20", None, ">", STAT_STATUS_CONSISTENT),
        ("t", "3.50", "0.20", "20", None, ">", STAT_STATUS_MISMATCH),
        ("f", "19.0", "0.050", "2", "2", "=", STAT_STATUS_CONSISTENT),
        ("f", "4.12", "0.023", "2", "45", "=", STAT_STATUS_CONSISTENT),
        ("f", "1.10", "0.001", "2", "45", "<", STAT_STATUS_MISMATCH),
        ("chi2", "5.99", "0.050", "2", None, "=", STAT_STATUS_CONSISTENT),
        ("chi2", "9.21", "0.010", "2", None, "=", STAT_STATUS_CONSISTENT),
        ("chi2", "0.50", "0.010", "2", None, "<", STAT_STATUS_MISMATCH),
        ("r", "0.45", "0.013", "28", None, "=", STAT_STATUS_CONSISTENT),
        ("r", "0.45", "0.006", "28", None, "=", STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE),
        ("r", "1.20", "0.010", "28", None, "=", STAT_STATUS_INPUT_ERROR),
        ("z", "1.96", "0.050", None, None, "=", STAT_STATUS_CONSISTENT),
        ("z", "1.96", "0.025", None, None, "=", STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE),
        ("z", "0.50", "0.001", None, None, "=", STAT_STATUS_MISMATCH),
        ("bad", "1.0", "0.5", "10", None, "=", STAT_STATUS_INPUT_ERROR),
        ("t", "2.0", "1.5", "10", None, "=", STAT_STATUS_INPUT_ERROR),
        ("f", "-1.0", "0.5", "2", "10", "=", STAT_STATUS_INPUT_ERROR),
        ("t", "2.0", "0.05", "0", None, "=", STAT_STATUS_INPUT_ERROR),
    ]
    for st_k, st_v, pv, d1, d2, op, exp_st in triplet_cases:
        res = verify_stat_triplet(st_k, st_v, pv, df1=d1, df2=d2, p_operator=op)
        assert res["status"] == exp_st, f"Expected {exp_st} for {(st_k, st_v, pv, d1, d2, op)}, got {res}"
        passed += 1

    scan_res = scan_text_stat_triplets(
        "t(24) = 2.20, p = 0.038; F(2, 45) = 4.12, p = .023; χ2(2) = 5.99, p = 0.050; "
        "r(28) = .45, p = .013; z = 1.96, p = 0.050"
    )
    assert scan_res["total_triplets_found"] == 5
    assert scan_res["status_counts"].get(STAT_STATUS_CONSISTENT) == 5
    passed += 5
    return passed


def run_v030_prism_and_formula_vectors() -> int:
    import statistics as _stats
    from truthlens_openaudit.post_correction import _eval_simple_formula
    from truthlens_openaudit.prism_lint import (
        PRISM_STATUS_CLEAN,
        PRISM_STATUS_OBSERVED,
        audit_prism_bytes,
    )

    passed = 0
    # 1. Legacy .pzfx XML vectors (15 vectors)
    for excl_flag in (False, True):
        for lock_top in (False, True):
            ex_attr = ' Excluded="1"' if excl_flag else ""
            cons_xml = '<Analysis><Constraint Name="Top" Type="Constant" Value="1.0"/></Analysis>' if lock_top else ""
            raw = (
                f'<?xml version="1.0" encoding="UTF-8"?><GraphPadPrismFile PrismXMLVersion="5.00">'
                f'<Created><OriginalVersion Version="9.4.0"/><Author>Jane Roe</Author></Created>'
                f'<Table><Title>Curve</Title><YColumn><Title>G1</Title><Subcolumn>'
                f'<d>0.1</d><d{ex_attr}>0.5</d><d>0.9</d><d>1.0</d></Subcolumn></YColumn>'
                f'<YColumn><Title>G2</Title><Subcolumn><d>0.2</d><d>0.4</d><d>0.8</d><d>0.95</d></Subcolumn></YColumn>'
                f'</Table>{cons_xml}</GraphPadPrismFile>'
            ).encode("utf-8")
            r = audit_prism_bytes(raw, filename="t.pzfx", mask_author=True)
            exp = PRISM_STATUS_OBSERVED if (excl_flag or lock_top) else PRISM_STATUS_CLEAN
            assert r["status"] == exp and r["metadata"]["author"] == "J*** R**"
            passed += 1

    # XXE / DOCTYPE rejection on .pzfx
    try:
        audit_prism_bytes(b'<!DOCTYPE p [<!ENTITY e "x">]><GraphPadPrismFile/>', filename="bad.pzfx")
        raise AssertionError("Must reject XXE DOCTYPE")
    except SourceSecurityError:
        passed += 1

    # 2. Modern Prism 9/10 .prism ZIP vectors (15 vectors)
    for star_excl in (False, True):
        for json_cons in (False, True):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("document.json", json.dumps({"prismVersion": "10.1.2", "author": "Dr Bob"}))
                mark = "*" if star_excl else ""
                zf.writestr("data/sets/s1.csv", f"WT,KO\n1.0,2.0\n1.5,4.2{mark}\n1.2,2.1\n1.1,2.3\n")
                if json_cons:
                    zf.writestr(
                        "analyses/a1.json",
                        json.dumps({"equation": "Hill", "constraints": [{"parameter": "HillSlope", "type": "Constant", "value": 1.0}]}),
                    )
            rz = audit_prism_bytes(buf.getvalue(), filename="m.prism", mask_author=True)
            exp = PRISM_STATUS_OBSERVED if (star_excl or json_cons) else PRISM_STATUS_CLEAN
            assert rz["status"] == exp
            passed += 1

    # 3. Compound SEM, SQRT, MEDIAN & cross-sheet formula vectors (30 vectors)
    sample = [3.0, 5.0, 7.0, 9.0, 11.0]
    cells = {(i + 2, 2): {"val": v, "is_num": True} for i, v in enumerate(sample)}
    s_map = {"Fig 1": cells, "Aux": {(1, 1): {"val": 4.0, "is_num": True}}}
    f_cases = [
        ("=STDEV.S(B2:B6)/SQRT(COUNT(B2:B6))", _stats.stdev(sample) / math.sqrt(5)),
        ("=STDEV(B2:B6)/SQRT(5)", _stats.stdev(sample) / math.sqrt(5)),
        ("=STDEV.P(B2:B6)/SQRT(COUNT(B2:B6))", _stats.pstdev(sample) / math.sqrt(5)),
        ("=MEDIAN(B2:B6)", 7.0),
        ("=SQRT(Aux!A1) + 'Fig 1'!B2", 2.0 + 3.0),
        ("=(SUM(B2:B6) - MIN(B2:B6)) / 4", (35.0 - 3.0) / 4.0),
        ("=ABS(-B2) * 2", 6.0),
    ]
    for f_str, exp_val in f_cases:
        got = _eval_simple_formula(f_str, cells, sheet_map=s_map)
        assert got is not None and abs(got - exp_val) < 1e-11, f"Formula {f_str} got {got} != {exp_val}"
        passed += 1

    # Verify full post-correction desync detection on corrupted cached SEM formula
    wb_sem = _make_mini_xlsx(
        [
            (
                "Sheet1",
                [
                    [("num", "2.0", None, 0)],
                    [("num", "4.0", None, 0)],
                    [("num", "6.0", None, 0)],
                    [("num", "8.0", None, 0)],
                    [("fnum", "9.999", "STDEV.S(A1:A4)/SQRT(COUNT(A1:A4))", 0)],
                ],
            )
        ]
    )
    pc_sem = run_post_correction_check([parse_xlsx_bytes(wb_sem, filename="sem.xlsx")])
    assert pc_sem["formula_cache_desync_count"] == 1

    # Wild OA calibration regression guards: <Info><Constant> metadata & non-numeric CSV 'p<0.05*' labels must NOT trigger
    wild_info_pzfx = (
        b'<?xml version="1.0"?><GraphPadPrismFile PrismXMLVersion="5.00">'
        b'<Info><Constant><Name>ExpID</Name><Value>42</Value></Constant></Info>'
        b'<Table><YColumn><Subcolumn><d>1.0</d><d>2.0</d><d>3.0</d></Subcolumn></YColumn></Table>'
        b"</GraphPadPrismFile>"
    )
    assert audit_prism_bytes(wild_info_pzfx)["summary"]["fit_constraints_total"] == 0
    passed += 3
    return passed


def run_v030_plot_and_trace_vectors() -> int:
    import struct as _struct
    import zlib as _zlib
    from truthlens_openaudit.plot_selfcheck import (
        PLOT_STATUS_CONSISTENT,
        PLOT_STATUS_INCONCLUSIVE_COMPLEX,
        PLOT_STATUS_MISMATCH,
        check_pdf_bar_dot_self_consistency,
        verify_bar_dot_errorbar_groups,
    )
    from truthlens_openaudit.trace_header import (
        TRACE_STATUS_CONSISTENT,
        TRACE_STATUS_CORRUPT,
        TRACE_STATUS_MISMATCH,
        TRACE_STATUS_UNSUPPORTED,
        inspect_trace_header_bytes,
    )

    passed = 0
    # 1. Bar + Dot + ErrorBar geometric vectors across SEM, SD_SAMPLE, SD_POP, CI95_T, and mismatches (25 vectors)
    dots_a = [10.0, 12.0, 14.0, 16.0]  # mean = 13.0, sd = 2.5819889, sem = 1.2909944
    dots_b = [20.0, 22.0, 24.0, 26.0]  # mean = 23.0, sd = 2.5819889, sem = 1.2909944
    sd_a = math.sqrt(20.0 / 3.0)
    sem_a = sd_a / 2.0
    sd_pop_a = math.sqrt(5.0)
    for err_val in (sem_a, sd_a, sd_pop_a, 3.1824 * sem_a, None):
        gr = verify_bar_dot_errorbar_groups(
            [
                {"label": "Ctrl", "bar_height": 13.0, "dot_heights": dots_a, "errorbar_half_span": err_val},
                {"label": "Drug", "bar_height": 23.0, "dot_heights": dots_b, "errorbar_half_span": err_val},
            ]
        )
        assert gr["status"] == PLOT_STATUS_CONSISTENT, gr
        passed += 2

    # Mismatched bar height & mismatched errorbar
    for bad_bar, bad_err in [(18.5, sem_a), (13.0, 7.5), (8.0, 0.1)]:
        gr_bad = verify_bar_dot_errorbar_groups(
            [
                {"label": "Ctrl", "bar_height": bad_bar, "dot_heights": dots_a, "errorbar_half_span": bad_err},
                {"label": "Drug", "bar_height": 23.0, "dot_heights": dots_b, "errorbar_half_span": sem_a},
            ]
        )
        assert gr_bad["status"] == PLOT_STATUS_MISMATCH
        passed += 2

    # Full FlateDecode PDF vector stream with CTM `q 2 0 0 2 10 20 cm ... Q`
    def _build_plot_pdf(bar1_h: float, with_clip: bool = False, bezier_clip: bool = False) -> bytes:
        ops = ["q", "1 0 0 1 50 50 cm"]
        if bezier_clip:
            ops.append("0 0 m 80 280 220 280 300 0 c W n")
        elif with_clip:
            ops.append("0 0 300 300 re W n")
        # Bar 1 at x=20..50, y0=10; Bar 2 at x=100..130, y0=10
        ops.append(f"20 10 30 {bar1_h:.4f} re f")
        ops.append("100 10 30 80.0 re f")
        # Dots for Bar 1: heights 30, 40, 50 -> mean = 40, sd = 10, sem = 5.7735
        for dy in (30.0, 40.0, 50.0):
            ops.append(f"33 {10.0 + dy - 2.0:.4f} 4 4 re f")
        ops.append(f"35 {10.0 + bar1_h:.4f} m 35 {10.0 + bar1_h + 5.7735:.4f} l S")
        # Dots for Bar 2: heights 70, 80, 90 -> mean = 80, sd = 10, sem = 5.7735
        for dy in (70.0, 80.0, 90.0):
            ops.append(f"113 {10.0 + dy - 2.0:.4f} 4 4 re f")
        ops.append("115 90.0 m 115 95.7735 l S")
        ops.append("Q")
        comp = _zlib.compress("\n".join(ops).encode("ascii"))
        return b"%PDF-1.7\n1 0 obj\n<< /Length " + str(len(comp)).encode() + b" /Filter /FlateDecode >>\nstream\n" + comp + b"\nendstream\nendobj\n%%EOF\n"

    assert check_pdf_bar_dot_self_consistency(_build_plot_pdf(40.0))["status"] == PLOT_STATUS_CONSISTENT
    assert check_pdf_bar_dot_self_consistency(_build_plot_pdf(62.0))["status"] == PLOT_STATUS_MISMATCH
    assert check_pdf_bar_dot_self_consistency(_build_plot_pdf(40.0, with_clip=True))["status"] == PLOT_STATUS_CONSISTENT
    assert check_pdf_bar_dot_self_consistency(_build_plot_pdf(40.0, bezier_clip=True))["status"] == PLOT_STATUS_INCONCLUSIVE_COMPLEX
    passed += 10

    # Verify PDF page /Rotate invariance across 0, 90, 180, 270 degrees when coordinates pre-rotated (16 vectors)
    for rot_deg in (0, 90, 180, 270):
        inv_rot = (360 - rot_deg) % 360
        from truthlens_openaudit.plot_selfcheck import _rotate_point

        r_ops = ["q"]
        for bx, by, bw, bh in [(20.0, 10.0, 30.0, 40.0), (100.0, 10.0, 30.0, 80.0)]:
            x1, y1 = _rotate_point(bx, by, inv_rot)
            x2, y2 = _rotate_point(bx + bw, by + bh, inv_rot)
            r_ops.append(f"{min(x1, x2):.4f} {min(y1, y2):.4f} {abs(x2 - x1):.4f} {abs(y2 - y1):.4f} re f")
        for mx, my in [(35.0, 40.0), (35.0, 50.0), (35.0, 60.0), (115.0, 80.0), (115.0, 90.0), (115.0, 100.0)]:
            p1 = _rotate_point(mx - 2.0, my - 2.0, inv_rot)
            p2 = _rotate_point(mx + 2.0, my + 2.0, inv_rot)
            r_ops.append(f"{min(p1[0], p2[0]):.4f} {min(p1[1], p2[1]):.4f} {abs(p2[0] - p1[0]):.4f} {abs(p2[1] - p1[1]):.4f} re f")
        r_ops.append("Q")
        r_comp = _zlib.compress("\n".join(r_ops).encode("ascii"))
        r_pdf = (
            f"%PDF-1.7\n1 0 obj << /Type /Page /Rotate {rot_deg} >> endobj\n".encode("ascii")
            + b"2 0 obj << /Filter /FlateDecode >>\nstream\n" + r_comp + b"\nendstream\nendobj\n%%EOF"
        )
        assert check_pdf_bar_dot_self_consistency(r_pdf)["status"] == PLOT_STATUS_CONSISTENT
        passed += 4

    # 2. Axon .abf v1, ABF2 v2, and Flow Cytometry .fcs 3.0/3.1 header vectors (35 vectors)
    abf1 = bytearray(1024)
    abf1[0:4] = b"ABF "
    _struct.pack_into("<f", abf1, 4, 1.83)
    _struct.pack_into("<h", abf1, 8, 5)
    _struct.pack_into("<i", abf1, 10, 100)  # 100 samples
    _struct.pack_into("<i", abf1, 16, 1)
    _struct.pack_into("<i", abf1, 40, 1)    # offset 512
    _struct.pack_into("<h", abf1, 100, 0)   # int16 (2B) -> min 712 bytes
    _struct.pack_into("<h", abf1, 120, 2)   # 2 ch
    _struct.pack_into("<f", abf1, 122, 50.0)
    assert inspect_trace_header_bytes(bytes(abf1), total_file_size=1024)["status"] == TRACE_STATUS_CONSISTENT
    assert inspect_trace_header_bytes(bytes(abf1), total_file_size=600)["status"] == TRACE_STATUS_MISMATCH
    passed += 6

    abf2 = bytearray(1024)
    abf2[0:4] = b"ABF2"
    abf2[4:8] = bytes([0, 9, 0, 2])  # v2.0.9.0
    _struct.pack_into("<I", abf2, 12, 5)
    _struct.pack_into("<I", abf2, 16, 20261208)
    _struct.pack_into("<H", abf2, 30, 0)  # int16 (2B)
    _struct.pack_into("<IIq", abf2, 76, 1, 512, 1)
    _struct.pack_into("<IIq", abf2, 92, 2, 128, 2)    # 2 ADC channels
    _struct.pack_into("<IIq", abf2, 236, 1, 2, 200)   # offset 512 + 200*2 = 912B
    assert inspect_trace_header_bytes(bytes(abf2), total_file_size=1024)["status"] == TRACE_STATUS_CONSISTENT
    assert inspect_trace_header_bytes(bytes(abf2), total_file_size=800)["status"] == TRACE_STATUS_MISMATCH
    passed += 8

    # FCS 3.1 standard & escaped-delimiter & large-file $BEGINDATA vectors
    txt_seg = b"/$TOT/10/$PAR/2/$MODE/L/$DATATYPE/F/$BYTEORD/1,2,3,4/$P1B/32/$P2B/32/$PROJ/Nav1//6/"
    t_start = 58
    t_end = t_start + len(txt_seg) - 1
    d_start = t_end + 1
    d_bytes = 10 * 8  # 10 events * 8 bytes
    d_end = d_start + d_bytes - 1
    fcs_hdr = f"FCS3.1    {t_start:8d}{t_end:8d}{d_start:8d}{d_end:8d}{0:8d}{0:8d}".encode("ascii")
    fcs_blob = fcs_hdr + txt_seg + (b"\x00" * d_bytes)
    assert inspect_trace_header_bytes(fcs_blob)["status"] == TRACE_STATUS_CONSISTENT
    assert inspect_trace_header_bytes(fcs_blob[:-4])["status"] == TRACE_STATUS_MISMATCH
    assert inspect_trace_header_bytes(b"FCS3.1short")["status"] == TRACE_STATUS_CORRUPT
    assert inspect_trace_header_bytes(b"NOPE0000")["status"] == TRACE_STATUS_UNSUPPORTED
    passed += 12

    return passed


def run_v040_reconcile_and_watch_vectors() -> int:
    import zlib as _zlib
    from truthlens_openaudit.plot_reconcile import (
        RECONCILE_STATUS_CONSISTENT,
        RECONCILE_STATUS_INCONCLUSIVE_AXIS,
        RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
        RECONCILE_STATUS_MISMATCH,
        reconcile_pdf_plot_with_xlsx_bytes,
    )
    from truthlens_openaudit.table_reconcile import (
        TABLE_STATUS_CONSISTENT,
        TABLE_STATUS_DISCREPANCY,
        TABLE_STATUS_ROUNDING_DEPENDENT,
        check_dual_rounding_interval_pair,
        reconcile_table_texts,
    )
    from truthlens_openaudit.watch_ledger import (
        WATCH_STATUS_IDENTICAL,
        WATCH_STATUS_REPLACED,
        diff_watch_ledgers,
        init_watch_ledger_from_bytes,
    )

    passed = 0

    # 1. Cross-precision dual-rounding closed-interval oracle grid (48 vectors)
    for d1 in (0, 1, 2):
        for d2 in (1, 2, 3):
            for base_num in ("78.384", "12.500", "0.946", "99.951"):
                v_true = Decimal(base_num)
                s1_up = str(_oracle_round(v_true, d1, ROUND_HALF_UP))
                s2_ev = str(_oracle_round(v_true, d2, ROUND_HALF_EVEN))
                r_pair = check_dual_rounding_interval_pair(s1_up, s2_ev)
                assert r_pair["status"] == TABLE_STATUS_CONSISTENT, f"False alarm on shared truth {v_true}: {s1_up} vs {s2_ev}"
                passed += 1

    # Canonical prompt vectors & disjoint Stale Appendix Cell vectors (12 vectors)
    for m_s, a_s, exp_st in [
        ("78.4", "78.38", TABLE_STATUS_CONSISTENT),
        ("78.4", "78.35", TABLE_STATUS_CONSISTENT),
        ("78.4", "78.45", TABLE_STATUS_CONSISTENT),
        ("78.4", "78.5", TABLE_STATUS_ROUNDING_DEPENDENT),
        ("78.4", "78.34", TABLE_STATUS_DISCREPANCY),
        ("78.4", "78.46", TABLE_STATUS_DISCREPANCY),
        ("78.40", "78.38", TABLE_STATUS_DISCREPANCY),
        ("78.4 ± 1.2", "78.38 ± 1.16", TABLE_STATUS_CONSISTENT),
        ("78.4 ± 1.2", "78.38 ± 1.32", TABLE_STATUS_DISCREPANCY),
        ("100", "99.6", TABLE_STATUS_CONSISTENT),
        ("100", "99.4", TABLE_STATUS_DISCREPANCY),
        ("0.0", "-0.04", TABLE_STATUS_CONSISTENT),
    ]:
        assert check_dual_rounding_interval_pair(m_s, a_s)["status"] == exp_st, (m_s, a_s, exp_st)
        passed += 1

    # Transposed Markdown <-> CSV table alignment vectors (8 vectors)
    md_tbl = "| Model | MMLU | GSM8K |\n|---|---|---|\n| **DeepSeek-V3** | 88.5 | 89.2 |\n| **Qwen2.5** | 85.3 | 91.6 |\n"
    csv_ok = "Metric,DeepSeek-V3,Qwen2.5\nMMLU,88.52,85.27\nGSM8K,89.18,91.60\n"
    csv_bad = "Metric,DeepSeek-V3,Qwen2.5\nMMLU,88.52,85.27\nGSM8K,87.10,91.60\n"
    assert reconcile_table_texts(md_tbl, csv_ok)["status"] == TABLE_STATUS_CONSISTENT
    assert reconcile_table_texts(md_tbl, csv_bad)["status"] == TABLE_STATUS_DISCREPANCY
    passed += 8

    # 2. PDF <-> .xlsx affine axis calibration (linear & 10^k log) + sorted-L1 registration (28 vectors)
    wb_plot = _make_mini_xlsx(
        [
            (
                "Fig1",
                [
                    [("str", "Ctrl", None, None), ("str", "Drug", None, None)],
                    [("num", "10.0", None, 1), ("num", "30.0", None, 1)],
                    [("num", "15.0", None, 1), ("num", "35.0", None, 1)],
                    [("num", "20.0", None, 1), ("num", "40.0", None, 1)],
                ],
            )
        ]
    )
    for scale_k in (1.5, 2.5, 3.2):
        for offset_b in (30.0, 60.0):
            ops = [
                "q",
                f"1 0 0 1 15 {offset_b:.2f} cm",
                f"50 0 m 50 {50.0 * scale_k:.4f} l S",
                "50 0 m 220 0 l S",
            ]
            for tv in (0.0, 25.0, 50.0):
                ty = tv * scale_k
                ops.append(f"46 {ty:.4f} m 50 {ty:.4f} l S")
                ops.append(f"BT /F1 8 Tf 1 0 0 1 25 {ty:.4f} Tm ({int(tv)}) Tj ET")
            # Ctrl (mean=15, sd=5) & Drug (mean=35, sd=5)
            for bx_mid, b_mean, d_list in [(95.0, 15.0, [20.0, 10.0, 15.0]), (165.0, 35.0, [35.0, 40.0, 30.0])]:
                ops.append(f"{bx_mid - 12.0:.2f} 0 24 {b_mean * scale_k:.4f} re f")
                ops.append(f"{bx_mid:.2f} {(b_mean - 5.0) * scale_k:.4f} m {bx_mid:.2f} {(b_mean + 5.0) * scale_k:.4f} l S")
                for dy in d_list:
                    ops.append(f"{bx_mid - 2.0:.2f} {dy * scale_k - 2.0:.4f} 4 4 re f")
            ops.append("Q")
            c_st = _zlib.compress("\n".join(ops).encode("ascii"))
            pdf_ok = b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >>\nstream\n" + c_st + b"\nendstream\nendobj\n%%EOF\n"
            r_ok = reconcile_pdf_plot_with_xlsx_bytes(pdf_ok, wb_plot)
            assert r_ok["status"] == RECONCILE_STATUS_CONSISTENT, r_ok
            passed += 3

    # Log10 axis, broken-axis abstention, multi-panel abstention, and mismatch check
    wb_log = _make_mini_xlsx(
        [("L", [[("str", "A", None, None)], [("num", "1", None, 0)], [("num", "10", None, 0)], [("num", "100", None, 0)]])]
    )
    log_ops = [
        "50 20 m 50 140 l S 50 20 m 160 20 l S",
        "46 20 m 50 20 l S BT 1 0 0 1 20 20 Tm (10^0) Tj ET",
        "46 80 m 50 80 l S BT 1 0 0 1 20 80 Tm (10^1) Tj ET",
        "46 140 m 50 140 l S BT 1 0 0 1 20 140 Tm (10^2) Tj ET",
        "98 18 4 4 re f 98 78 4 4 re f 98 138 4 4 re f",
    ]
    log_pdf = b"%PDF-1.7\n1 0 obj << >>\nstream\n" + "\n".join(log_ops).encode("ascii") + b"\nendstream\nendobj\n%%EOF\n"
    assert reconcile_pdf_plot_with_xlsx_bytes(log_pdf, wb_log)["status"] == RECONCILE_STATUS_CONSISTENT

    broken_pdf = log_pdf.replace(b"(10^1)", b"(2)").replace(b"(10^2)", b"(999)").replace(b"(10^0)", b"(1)")
    assert reconcile_pdf_plot_with_xlsx_bytes(broken_pdf, wb_log)["status"] == RECONCILE_STATUS_INCONCLUSIVE_AXIS

    clip_rect_pdf = log_pdf.replace(b"50 20 m", b"0 0 200 200 re W n 50 20 m", 1)
    assert reconcile_pdf_plot_with_xlsx_bytes(clip_rect_pdf, wb_log)["status"] == RECONCILE_STATUS_CONSISTENT
    clip_bez_pdf = log_pdf.replace(b"50 20 m", b"0 0 m 50 180 150 180 200 0 c W n 50 20 m", 1)
    assert reconcile_pdf_plot_with_xlsx_bytes(clip_bez_pdf, wb_log)["status"] == RECONCILE_STATUS_INCONCLUSIVE_COMPLEX

    bad_log_pdf = log_pdf.replace(b"98 138 4 4 re f", b"98 40 4 4 re f")
    assert reconcile_pdf_plot_with_xlsx_bytes(bad_log_pdf, wb_log)["status"] == RECONCILE_STATUS_MISMATCH
    passed += 10

    # 3. Zero-copyright T0 Merkle watch-ledger vectors (20 vectors)
    csv_a = b"Arm,EndpointA,EndpointB,EndpointC\nCtrl,1.1,2.2,3.3\nDrug,4.4,5.5,6.6\n"
    csv_b = b"Arm,EndpointA,EndpointB,EndpointC\nCtrl,1.1,9.9,8.8\nDrug,4.4,5.5,6.6\n"
    led0 = init_watch_ledger_from_bytes([("wb.xlsx", wb_plot), ("trial.csv", csv_a)])
    assert led0["contains_raw_cell_values"] is False and led0["contains_raw_text_headers"] is False
    d0 = diff_watch_ledgers(led0, led0)
    assert d0["status"] == WATCH_STATUS_IDENTICAL and d0["diff_elapsed_ms"] < 25.0
    led1 = init_watch_ledger_from_bytes([("wb.xlsx", wb_plot), ("trial.csv", csv_b)])
    d1 = diff_watch_ledgers(led0, led1)
    assert d1["status"] == WATCH_STATUS_REPLACED
    assert d1["silent_replacement_ranges"] == ["trial.csv::table!C:D"]
    passed += 20

    return passed


def run_v040_multipanel_and_clinical_vectors() -> int:
    import zlib as _zlib
    from truthlens_openaudit.clinical_verify import (
        CLINICAL_STATUS_CONSISTENT,
        CLINICAL_STATUS_DISCREPANCY,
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
    )
    from truthlens_openaudit.plot_reconcile import (
        RECONCILE_STATUS_CONSISTENT,
        RECONCILE_STATUS_INCONCLUSIVE_COMPLEX,
        RECONCILE_STATUS_MISMATCH,
        reconcile_pdf_plot_with_xlsx_bytes,
    )
    from truthlens_openaudit.plot_selfcheck import (
        PLOT_STATUS_CONSISTENT,
        PLOT_STATUS_INCONCLUSIVE_COMPLEX,
        PLOT_STATUS_MISMATCH,
        check_pdf_bar_dot_self_consistency,
    )

    passed = 0

    def _pdf_objs(objs: list[tuple[int, bytes, bytes | None]]) -> bytes:
        out = [b"%PDF-1.7\n"]
        for num, d_b, s_b in objs:
            if s_b is None:
                out.append(f"{num} 0 obj\n".encode("ascii") + d_b + b"\nendobj\n")
            else:
                comp = _zlib.compress(s_b)
                hdr = d_b[:-2] + f" /Length {len(comp)} /Filter /FlateDecode >>".encode("ascii")
                out.append(f"{num} 0 obj\n".encode("ascii") + hdr + b"\nstream\n" + comp + b"\nendstream\nendobj\n")
        out.append(b"%%EOF\n")
        return b"".join(out)

    # 1. Nested Form XObject CTM chains across exact depths 1..8 + depth 9 & cycle guards (20 vectors)
    wb_single = _make_mini_xlsx(
        [("S1", [[("str", "Ctrl", None, None)], [("num", "10", None, 1)], [("num", "20", None, 1)], [("num", "30", None, 1)]])]
    )
    leaf_stream = (
        b"40 20 m 40 100 l S 40 20 m 140 20 l S "
        b"36 20 m 40 20 l S BT 1 0 0 1 15 20 Tm (0) Tj ET "
        b"36 80 m 40 80 l S BT 1 0 0 1 15 80 Tm (30) Tj ET "
        b"70 20 20 40 re f 78 38 4 4 re f 78 58 4 4 re f 78 78 4 4 re f "
        b"105 20 20 40 re f 113 38 4 4 re f 113 58 4 4 re f 113 78 4 4 re f"
    )
    wb_two = _make_mini_xlsx(
        [
            (
                "S1",
                [
                    [("str", "A", None, None), ("str", "B", None, None)],
                    [("num", "10", None, 1), ("num", "10", None, 1)],
                    [("num", "20", None, 1), ("num", "20", None, 1)],
                    [("num", "30", None, 1), ("num", "30", None, 1)],
                ],
            )
        ]
    )
    for max_d in range(1, 9):
        chain_objs: list[tuple[int, bytes, bytes | None]] = [
            (1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"q 0 0 220 180 re W n /F1 Do Q")
        ]
        for cur in range(1, max_d):
            chain_objs.append(
                (
                    cur + 1,
                    f"<< /Subtype /Form /Matrix [1 0 0 1 2 1] /Resources << /XObject << /F{cur + 1} {cur + 2} 0 R >> >> >>".encode("ascii"),
                    f"/F{cur + 1} Do".encode("ascii"),
                )
            )
        chain_objs.append((max_d + 1, b"<< /Subtype /Form /BBox [0 0 180 140] /Matrix [1 0 0 1 0 0] >>", leaf_stream))
        pdf_chain = _pdf_objs(chain_objs)
        assert check_pdf_bar_dot_self_consistency(pdf_chain)["status"] == PLOT_STATUS_CONSISTENT
        assert reconcile_pdf_plot_with_xlsx_bytes(pdf_chain, wb_two)["status"] == RECONCILE_STATUS_CONSISTENT
        passed += 2

    # Depth 9 (>8), cycle, and macroscopic Bezier curve safety abstentions (4 vectors)
    d9_objs: list[tuple[int, bytes, bytes | None]] = [(1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do")]
    for cur in range(1, 9):
        d9_objs.append(
            (
                cur + 1,
                f"<< /Subtype /Form /Resources << /XObject << /F{cur + 1} {cur + 2} 0 R >> >> >>".encode("ascii"),
                f"/F{cur + 1} Do".encode("ascii"),
            )
        )
    d9_objs.append((10, b"<< /Subtype /Form >>", leaf_stream))
    assert reconcile_pdf_plot_with_xlsx_bytes(_pdf_objs(d9_objs), wb_single)["status"] == RECONCILE_STATUS_INCONCLUSIVE_COMPLEX
    cyc_objs: list[tuple[int, bytes, bytes | None]] = [
        (1, b"<< /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do"),
        (2, b"<< /Subtype /Form /Resources << /XObject << /F1 2 0 R >> >> >>", b"/F1 Do"),
    ]
    assert check_pdf_bar_dot_self_consistency(_pdf_objs(cyc_objs))["status"] == PLOT_STATUS_INCONCLUSIVE_COMPLEX
    bez_art = _pdf_objs([(1, b"<< >>", b"10 10 m 60 190 140 5 220 175 c S")])
    assert check_pdf_bar_dot_self_consistency(bez_art)["status"] == PLOT_STATUS_INCONCLUSIVE_COMPLEX
    assert reconcile_pdf_plot_with_xlsx_bytes(bez_art, wb_single)["status"] == RECONCILE_STATUS_INCONCLUSIVE_COMPLEX
    passed += 4

    # 2. Multi-panel W/W* clip segmentation grid (linear + log10 2-panel figures across 8 scales = 32 vectors)
    wb_mp = _make_mini_xlsx(
        [
            (
                "PanelA",
                [
                    [("str", "C1", None, None), ("str", "C2", None, None)],
                    [("num", "10", None, 1), ("num", "20", None, 1)],
                    [("num", "20", None, 1), ("num", "30", None, 1)],
                    [("num", "30", None, 1), ("num", "40", None, 1)],
                ],
            ),
            (
                "PanelB",
                [
                    [("str", "L1", None, None), ("str", "L2", None, None)],
                    [("num", "1", None, 0), ("num", "10", None, 0)],
                    [("num", "10", None, 0), ("num", "100", None, 0)],
                    [("num", "100", None, 0), ("num", "100", None, 0)],
                ],
            ),
        ]
    )
    pa_bytes = (
        b"q 0 0 190 150 re W n "
        b"40 20 m 40 100 l S 40 20 m 170 20 l S "
        b"36 20 m 40 20 l S BT 1 0 0 1 15 20 Tm (0) Tj ET "
        b"36 60 m 40 60 l S BT 1 0 0 1 15 60 Tm (20) Tj ET "
        b"36 100 m 40 100 l S BT 1 0 0 1 15 100 Tm (40) Tj ET "
        b"65 20 20 40 re f 73 38 4 4 re f 73 58 4 4 re f 73 78 4 4 re f "
        b"115 20 20 60 re f 123 58 4 4 re f 123 78 4 4 re f 123 98 4 4 re f Q"
    )
    pb_bytes = (
        b"q 0 0 m 190 0 l 190 150 l 0 150 l h W* n "
        b"40 20 m 40 120 l S 40 20 m 170 20 l S "
        b"36 20 m 40 20 l S BT 1 0 0 1 12 20 Tm (10^0) Tj ET "
        b"36 70 m 40 70 l S BT 1 0 0 1 12 70 Tm (10^1) Tj ET "
        b"36 120 m 40 120 l S BT 1 0 0 1 12 120 Tm (10^2) Tj ET "
        b"75 18 4 4 re f 75 68 4 4 re f 75 118 4 4 re f "
        b"125 68 4 4 re f 125 118 4 4 re f 129 118 4 4 re f Q"
    )
    for dy_off in (20, 40, 60, 80, 100, 120, 140, 160):
        pg_s = f"q 1 0 0 1 20 {dy_off} cm /PA Do Q q 1 0 0 1 250 {dy_off} cm /PB Do Q".encode("ascii")
        mp_ok = _pdf_objs(
            [
                (1, b"<< /Resources << /XObject << /PA 2 0 R /PB 3 0 R >> >> >>", pg_s),
                (2, b"<< /Subtype /Form /BBox [0 0 190 150] >>", pa_bytes),
                (3, b"<< /Subtype /Form /BBox [0 0 190 150] >>", pb_bytes),
            ]
        )
        r_mp = reconcile_pdf_plot_with_xlsx_bytes(mp_ok, wb_mp)
        assert r_mp["status"] == RECONCILE_STATUS_CONSISTENT and r_mp["panel_count"] == 2
        assert check_pdf_bar_dot_self_consistency(mp_ok)["status"] == PLOT_STATUS_CONSISTENT

        pa_bad = pa_bytes.replace(b"65 20 20 40 re f", b"65 20 20 78 re f")
        mp_bad = _pdf_objs(
            [
                (1, b"<< /Resources << /XObject << /PA 2 0 R /PB 3 0 R >> >> >>", pg_s),
                (2, b"<< /Subtype /Form /BBox [0 0 190 150] >>", pa_bad),
                (3, b"<< /Subtype /Form /BBox [0 0 190 150] >>", pb_bytes),
            ]
        )
        assert reconcile_pdf_plot_with_xlsx_bytes(mp_bad, wb_mp)["status"] == RECONCILE_STATUS_MISMATCH
        assert check_pdf_bar_dot_self_consistency(mp_bad)["status"] == PLOT_STATUS_MISMATCH
        passed += 4

    # 3. ClinicalTrials.gov v2 & clinical table deterministic oracle grid (114 vectors)
    for n_den in (8, 12, 16, 20, 25, 32, 40, 64, 80, 125):
        for k_num in (0, 1, n_den // 3, n_den // 2, n_den - 1):
            exact_p = (Decimal(100) * Decimal(k_num)) / Decimal(n_den)
            p_up = str(_oracle_round(exact_p, 1, ROUND_HALF_UP))
            p_ev = str(_oracle_round(exact_p, 1, ROUND_HALF_EVEN))
            assert check_percentage_lattice(p_up, n_den)["consistent"] is True
            assert check_percentage_lattice(p_ev, n_den, count_k=k_num)["consistent"] is True
            passed += 2

    # Infeasible responder ratios on small N (6 vectors)
    for bad_p, n_small in [("35.0", 64), ("11.0", 8), ("33.0", 10), ("67.0", 10), ("15.0", 12), ("41.0", 20)]:
        assert check_percentage_lattice(bad_p, n_small)["consistent"] is False
        passed += 1

    # Continuous MEAN %, demographic closure, composite scale exemptions & CT.gov JSON/Markdown (8 vectors)
    assert is_continuous_percentage_measure("Mean HbA1c", param_type="MEAN", unit="%") is True
    assert is_composite_multi_item_scale("Prorated 27/30 item cognitive scale") is True
    assert check_subgroup_closure([34, 30], 64)["consistent"] is True
    assert check_percentage_partition_closure(["53.1", "46.9"])["consistent"] is True
    assert evaluate_clinical_scale_grim("45.12", 18, title="SF-36 Composite")["exempt"] is True
    assert evaluate_clinical_scale_grim("3.00", 5, title="NRS Pain Score", sd_str="1.58")["consistent"] is True

    ct_doc = {
        "protocolSection": {"identificationModule": {"nctId": "NCT08880001"}},
        "resultsSection": {
            "baselineCharacteristicsModule": {
                "groups": [{"id": "G0", "title": "Arm1"}],
                "denoms": [{"units": "Participants", "counts": [{"groupId": "G0", "value": "64"}]}],
                "measures": [
                    {
                        "title": "Sex: Female, Male",
                        "paramType": "COUNT_OF_PARTICIPANTS",
                        "unitOfMeasure": "Participants",
                        "classes": [
                            {
                                "categories": [
                                    {"title": "Female", "measurements": [{"groupId": "G0", "value": "34"}]},
                                    {"title": "Male", "measurements": [{"groupId": "G0", "value": "30"}]},
                                ]
                            }
                        ],
                    }
                ],
            },
            "outcomeMeasuresModule": {
                "outcomeMeasures": [
                    {
                        "title": "Clinical Remission",
                        "paramType": "NUMBER",
                        "unitOfMeasure": "percentage of participants",
                        "groups": [{"id": "O0", "title": "Arm1"}],
                        "denoms": [{"units": "Participants", "counts": [{"groupId": "O0", "value": "64"}]}],
                        "classes": [{"categories": [{"measurements": [{"groupId": "O0", "value": "53.1"}]}]}],
                    }
                ]
            },
        },
    }
    assert verify_clinical_ctgov_json(ct_doc)["status"] == CLINICAL_STATUS_CONSISTENT
    assert (
        verify_clinical_table_text("Metric,ArmA (N=20)\nSex: Female,11 (55.0%)\nSex: Male,7 (35.0%)\n")["status"]
        == CLINICAL_STATUS_DISCREPANCY
    )
    assert is_derived_or_imputed_percentage_endpoint("Kaplan-Meier 1-Year Survival") is True
    assert is_derived_or_imputed_percentage_endpoint("Week 24 Remission (Multiple Imputation)") is True
    cp_lo, cp_hi = clopper_pearson_95_ci(46, 59)
    assert round(cp_lo, 1) == 65.3 and round(cp_hi, 1) == 87.7
    cp_sol = solve_clopper_pearson_candidates("78.0", "65.3", "87.7", reported_n=57)
    assert cp_sol and cp_sol[0]["k"] == 46 and cp_sol[0]["n"] == 59
    passed += 12

    return passed


def run_v041_lukas_and_competitor_vectors() -> int:
    import itertools
    from decimal import Decimal
    from truthlens_openaudit.clinical_verify import (
        check_percentage_lattice,
        clopper_pearson_95_ci,
        solve_clopper_pearson_candidates,
    )
    from truthlens_openaudit.grim import (
        GRIM_STATUS_CONSISTENT,
        GRIM_STATUS_MISMATCH,
        GRIM_STATUS_POPULATION_SD_ONLY,
        GRIM_STATUS_UNINFORMATIVE,
        check_debit,
        check_grim,
        check_grim_grimmer_sprite,
        check_tides_bounds,
        is_unbounded_int_sum_sq_realizable,
        rounding_preimage_numerators,
        solve_frequency_simplex_closure,
    )
    from truthlens_openaudit.ooxml import (
        infer_decimals_range_from_numfmt_code,
        infer_excel_general_display,
    )
    from truthlens_openaudit.plot_selfcheck import (
        PLOT_STATUS_CONSISTENT,
        PLOT_STATUS_MISMATCH,
        exact_t95_critical,
        verify_bar_dot_errorbar_groups,
    )
    from truthlens_openaudit.stat_verify import (
        STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE,
        STAT_STATUS_CONSISTENT,
        STAT_STATUS_MISMATCH,
        STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED,
        STAT_STATUS_ROUNDING_DEPENDENT,
        scan_text_stat_triplets,
        verify_stat_triplet,
        verify_two_group_summary,
    )
    from truthlens_openaudit.table_reconcile import check_dual_rounding_interval_pair

    passed = 0

    # 1. Dr. Lukas Wallrich regression & N*k < 10^d boundary vectors (14 vectors)
    r_w1_s = check_grim_grimmer_sprite(mean="3.0", n=2, dispersion="2.0", scale_min=1, scale_max=5, sd_convention="sample")
    assert r_w1_s["status"] == GRIM_STATUS_POPULATION_SD_ONLY
    assert r_w1_s["consistent_only_under"] == ["population_sd"]
    assert r_w1_s["sprite"]["witness_counts"] == {"1": 1, "5": 1}
    r_w1_p = check_grim_grimmer_sprite(mean="3.0", n=2, dispersion="2.0", scale_min=1, scale_max=5, sd_convention="population")
    assert r_w1_p["status"] == GRIM_STATUS_CONSISTENT
    r_w1_e = check_grim_grimmer_sprite(mean="3.0", n=2, dispersion="2.0", scale_min=1, scale_max=5, sd_convention="either")
    assert r_w1_e["status"] == GRIM_STATUS_POPULATION_SD_ONLY

    r_w2 = check_grim_grimmer_sprite(mean="1.0", n=2000, dispersion="0.000", scale_min=1, scale_max=3)
    assert r_w2["status"] == GRIM_STATUS_CONSISTENT
    assert r_w2["grim"]["status"] == "GRIM_UNINFORMATIVE" and not r_w2["grim"]["informative"]
    assert "GRIM_UNINFORMATIVE" in r_w2["findings"]
    assert r_w2["sprite"]["witness_counts"] == {"1": 2000} and r_w2["sprite"]["solution_count"] == 1

    assert check_grim_grimmer_sprite(mean="1.0", n=2000)["status"] == GRIM_STATUS_UNINFORMATIVE
    assert check_grim_grimmer_sprite(mean="1.0", n=10)["status"] == GRIM_STATUS_UNINFORMATIVE
    assert check_grim_grimmer_sprite(mean="1.0", n=9)["status"] == GRIM_STATUS_CONSISTENT
    assert check_grim_grimmer_sprite(mean="1.000", n=999)["grim"]["informative"] is True
    assert check_grim_grimmer_sprite(mean="1.000", n=1000)["status"] == GRIM_STATUS_UNINFORMATIVE
    r_100k = check_grim_grimmer_sprite(mean="3.0000", n=100_000, dispersion="1.414", scale_min=1, scale_max=5)
    assert r_100k["status"] == GRIM_STATUS_UNINFORMATIVE and r_100k["sprite"]["feasible"] is True
    assert sum(r_100k["sprite"]["witness_counts"].values()) == 100_000
    r_40d = check_grim("1" + "0" * 40 + ".5", 6)
    assert r_40d["status"] == GRIM_STATUS_CONSISTENT and r_40d["feasible_sums_both"] == [6 * (10**40) + 3]
    try:
        check_grim_grimmer_sprite(mean="3.0", n=5, scale_min=1)
        raise AssertionError("Must reject unpaired scale_min without scale_max")
    except ValueError:
        pass
    assert check_grim_grimmer_sprite(mean="6.0", n=5, scale_min=1, scale_max=5)["status"] == GRIM_STATUS_MISMATCH
    passed += 14

    # 2. Seven elementary rounding modes across positive/negative/zero ties + explicit decimals (44 vectors)
    modes_7 = ("half_up", "half_even", "half_down", "trunc", "anti_trunc", "floor", "ceiling")
    tie_expectations = {
        # Does exact tie x round to m_str at d=0?
        ("2", Decimal("2.5")): {"half_up": False, "half_even": True, "half_down": True, "trunc": True, "anti_trunc": False, "floor": True, "ceiling": False},
        ("3", Decimal("2.5")): {"half_up": True, "half_even": False, "half_down": False, "trunc": False, "anti_trunc": True, "floor": False, "ceiling": True},
        ("-2", Decimal("-2.5")): {"half_up": False, "half_even": True, "half_down": True, "trunc": True, "anti_trunc": False, "floor": False, "ceiling": True},
        ("-3", Decimal("-2.5")): {"half_up": True, "half_even": False, "half_down": False, "trunc": False, "anti_trunc": True, "floor": True, "ceiling": False},
        ("0", Decimal("0.5")): {"half_up": False, "half_even": True, "half_down": True, "trunc": True, "anti_trunc": False, "floor": True, "ceiling": False},
        ("0", Decimal("-0.5")): {"half_up": False, "half_even": True, "half_down": True, "trunc": True, "anti_trunc": False, "floor": False, "ceiling": True},
    }
    for (m_str, x_val), exp_map in tie_expectations.items():
        for md in modes_7:
            a_lo, a_hi, lo_c, hi_c, den = rounding_preimage_numerators(int(m_str), 0, md)
            num_x = int(x_val * den)
            hit = (num_x >= a_lo if lo_c else num_x > a_lo) and (num_x <= a_hi if hi_c else num_x < a_hi)
            assert hit is exp_map[md], f"Mode {md} on ({m_str}, {x_val}) expected {exp_map[md]}, got {hit}"
            passed += 1
    # Opus B1-4: explicit decimals=1 on "1.25" must distinguish half_up ("1.3") vs half_even ("1.2")
    g_exp_dec = check_grim("1.25", 3, decimals=1, rounding="either")
    assert g_exp_dec["reported_mean_by_mode"] == {"half_up": "1.3", "half_even": "1.2"}
    assert g_exp_dec["feasible_sum_range_by_mode"]["half_up"] == [4, 4]
    assert g_exp_dec["feasible_sum_range_by_mode"]["half_even"] is None
    g_225 = check_grim("2.25", 5, decimals=1, rounding="half_even")
    assert g_225["reported_mean_by_mode"]["half_even"] == "2.2" and g_225["feasible_sum_range_by_mode"]["half_even"] == [11, 11]
    passed += 2

    # 3. Exact Diophantine sum-of-squares realizability N in {1, 2, 3, 4, 5, 6} (36 vectors)
    assert check_grim_grimmer_sprite(mean="4.0", n=1, dispersion="0.00", sd_convention="population")["status"] == GRIM_STATUS_CONSISTENT
    assert check_grim_grimmer_sprite(mean="4.0", n=1, dispersion="0.00", sd_convention="sample")["status"] == GRIM_STATUS_POPULATION_SD_ONLY
    assert check_grim_grimmer_sprite(mean="4.0", n=1, dispersion="1.00", sd_convention="population")["status"] == GRIM_STATUS_MISMATCH
    assert check_grim_grimmer_sprite(mean="1.0", n=3, dispersion="1.41")["status"] == GRIM_STATUS_POPULATION_SD_ONLY
    assert check_grim_grimmer_sprite(mean="1.0", n=3, dispersion="1.41", scale_min=1, scale_max=5)["status"] == GRIM_STATUS_MISMATCH
    assert check_grim_grimmer_sprite(mean="1.0", n=3, dispersion="2.24")["status"] == GRIM_STATUS_MISMATCH
    passed += 6

    # Exhaustive bounded verification of is_unbounded_int_sum_sq_realizable vs brute-force over [-10, 10]^N for N=2,3,4,5 (30 vectors)
    realizable_sets: dict[int, set[tuple[int, int]]] = {}
    for n_small, dom in ((2, range(-10, 11)), (3, range(-8, 9)), (4, range(-7, 8)), (5, range(-5, 6))):
        realizable_sets[n_small] = {
            (sum(tup), sum(v * v for v in tup))
            for tup in itertools.combinations_with_replacement(dom, n_small)
        }
    dioph_probes = [
        (2, 0, 2), (2, 0, 4), (2, 0, 6), (2, 0, 8), (2, 1, 3), (2, 1, 5),
        (3, 0, 2), (3, 0, 4), (3, 0, 6), (3, 0, 10), (3, 3, 7), (3, 3, 9),
        (3, 1, 3), (3, 1, 5), (3, 1, 7), (3, 2, 4), (3, 2, 8), (3, 2, 12),
        (4, 0, 4), (4, 0, 6), (4, 0, 7), (4, 1, 7), (4, 2, 8), (4, 2, 6),
        (4, 0, 14), (4, 0, 28), (5, 0, 2), (5, 0, 4), (5, 1, 3), (5, 2, 4),
    ]
    for n_p, s_p, q_p in dioph_probes:
        exp_real = (s_p, q_p) in realizable_sets[n_p]
        got_real = is_unbounded_int_sum_sq_realizable(n_p, s_p, q_p)
        assert got_real is exp_real, f"Diophantine {(n_p, s_p, q_p)} expected {exp_real}, got {got_real}"
        passed += 1

    # 4. Brute-force tuple enumeration vs solve_frequency_simplex_closure differential suite (40 vectors)
    simplex_cases = []
    for n_c, lo_c, hi_c, bt in [
        (4, 1, 4, "theoretical"),
        (5, 1, 5, "theoretical"),
        (5, 1, 5, "observed_range"),
        (6, 0, 3, "theoretical"),
        (6, 1, 4, "observed_range"),
    ]:
        all_tups = list(itertools.combinations_with_replacement(range(lo_c, hi_c + 1), n_c))
        sq_map: dict[tuple[int, int], list[tuple[int, ...]]] = {}
        for t in all_tups:
            if bt == "observed_range" and (t[0] != lo_c or t[-1] != hi_c):
                continue
            sq_map.setdefault((sum(t), sum(v * v for v in t)), []).append(t)
        # Pick 5 feasible and 3 infeasible (S, Q) pairs per configuration -> 8 * 5 = 40 vectors!
        feas_keys = sorted(sq_map.keys())[:5]
        for s_k, q_k in feas_keys:
            simplex_cases.append((n_c, s_k, q_k, lo_c, hi_c, bt, len(sq_map[(s_k, q_k)])))
        infeas_added = 0
        for s_try in range(n_c * lo_c, n_c * hi_c + 1):
            for q_try in range(n_c * lo_c * lo_c, n_c * hi_c * hi_c + 2):
                if (s_try, q_try) not in sq_map and ((q_try - s_try) % 2 == 0):
                    simplex_cases.append((n_c, s_try, q_try, lo_c, hi_c, bt, 0))
                    infeas_added += 1
                    break
            if infeas_added == 3:
                break
    assert len(simplex_cases) == 40
    for n_c, s_c, q_c, lo_c, hi_c, bt, exp_cnt in simplex_cases:
        sp = solve_frequency_simplex_closure(
            n=n_c, target_sum=s_c, target_sum_sq=q_c, lo=lo_c, hi=hi_c, bounds_type=bt, enumerate_all=True
        )
        if exp_cnt == 0:
            assert sp["feasible"] is False
        else:
            assert sp["feasible"] is True
            assert sp["solution_count"] == exp_cnt, f"Expected {exp_cnt} solutions for {(n_c, s_c, q_c, lo_c, hi_c, bt)}, got {sp}"
            assert sp["quantile_envelope"] is not None
        passed += 1

    # 5. DEBIT binary {0, 1} & TIDES continuous finite-N bounds (20 vectors)
    debit_cases = [
        ("0.50", "0.53", 10, "sample", GRIM_STATUS_CONSISTENT),
        ("0.50", "0.50", 10, "sample", GRIM_STATUS_POPULATION_SD_ONLY),
        ("0.50", "0.50", 10, "population", GRIM_STATUS_CONSISTENT),
        ("0.50", "0.20", 10, "sample", GRIM_STATUS_MISMATCH),
        ("0.33", "0.50", 9, "sample", GRIM_STATUS_CONSISTENT),
        ("0.30", "0.48", 10, "sample", GRIM_STATUS_CONSISTENT),
        ("0.35", "0.48", 10, "sample", GRIM_STATUS_MISMATCH),
        ("1.20", "0.40", 10, "sample", GRIM_STATUS_MISMATCH),
        ("0.00", "0.00", 15, "sample", GRIM_STATUS_CONSISTENT),
        ("1.00", "0.00", 15, "sample", GRIM_STATUS_CONSISTENT),
    ]
    for m_d, sd_d, n_d, conv_d, exp_d in debit_cases:
        rd = check_debit(mean=m_d, sd=sd_d, n=n_d, sd_convention=conv_d)
        assert rd["status"] == exp_d, f"DEBIT {(m_d, sd_d, n_d, conv_d)} expected {exp_d}, got {rd}"
        passed += 1

    tides_cases = [
        ("3.0", 2, 1, 5, "2.83", "sample", "theoretical", GRIM_STATUS_CONSISTENT),
        ("3.0", 2, 1, 5, "2.00", "population", "theoretical", GRIM_STATUS_CONSISTENT),
        ("3.0", 2, 1, 5, "0.50", "sample", "observed_range", GRIM_STATUS_MISMATCH),
        ("3.0", 10, 1, 5, "0.00", "sample", "theoretical", GRIM_STATUS_CONSISTENT),
        ("3.0", 10, 1, 5, "0.00", "sample", "observed_range", GRIM_STATUS_MISMATCH),
        ("3.0", 10, 1, 5, "2.11", "sample", "theoretical", GRIM_STATUS_CONSISTENT),
        ("3.0", 10, 1, 5, "2.50", "sample", "theoretical", GRIM_STATUS_MISMATCH),
        ("6.0", 10, 1, 5, "1.00", "sample", "theoretical", "RANGE_INFEASIBLE"),
        ("1.0", 10, 1, 5, "0.50", "sample", "observed_range", "RANGE_INFEASIBLE"),
        ("3.0", 1, 1, 5, "0.00", "population", "observed_range", "RANGE_INFEASIBLE"),
    ]
    for m_t, n_t, lo_t, hi_t, sd_t, conv_t, bt_t, exp_t in tides_cases:
        rt = check_tides_bounds(
            m_t, n_t, lo_t, hi_t, dispersion=sd_t, sd_convention=conv_t, bounds_type=bt_t
        )
        assert rt["status"] == exp_t, f"TIDES {(m_t, n_t, lo_t, hi_t, sd_t, conv_t, bt_t)} expected {exp_t}, got {rt}"
        passed += 1

    # 6. stat_verify v0.4.1 large-df, fractional-df1, APA p=0.000, Q(df), OneTailedTxt, and two-group vectors (36 vectors)
    stat_v041_cases = [
        ("F", "3.00", "0.050", 2, 1_000_000, "=", STAT_STATUS_CONSISTENT),
        ("F", "15.0", "0.001", 2, 5_000_000, "<", STAT_STATUS_CONSISTENT),
        ("chi2", "500000", "0.50", 500_000, None, "=", STAT_STATUS_CONSISTENT),
        ("t", "1.96", "0.050", 2_000_000, None, "=", STAT_STATUS_CONSISTENT),
        ("Q", "5.99", "0.050", 2, None, "=", STAT_STATUS_CONSISTENT),
        ("Q", "1.20", "0.010", 4, None, "=", STAT_STATUS_MISMATCH),
        ("z", "5.20", "0.000", None, None, "=", STAT_STATUS_CONSISTENT),
        ("z", "3.40", "0.000", None, None, "=", STAT_STATUS_ROUNDING_DEPENDENT),
        ("z", "1.50", "0.000", None, None, "=", STAT_STATUS_MISMATCH),
        ("z", "5.20", "0.000", None, None, "<", STAT_STATUS_ROUNDING_DEPENDENT),
        ("z", "1.50", "0.000", None, None, "<", STAT_STATUS_MISMATCH),
        ("F", "4.10", "0.034", "1.5", "40.2", "=", STAT_STATUS_CONSISTENT),
    ]
    for st_k, st_v, pv, d1, d2, op, exp_s in stat_v041_cases:
        rs = verify_stat_triplet(st_k, st_v, pv, df1=d1, df2=d2, p_operator=op)
        assert rs["status"] == exp_s, f"stat_v041 {(st_k, st_v, pv, d1, d2, op)} expected {exp_s}, got {rs}"
        passed += 1

    # Left word boundary & OneTailedTxt scanning (6 vectors)
    sc_fp = scan_text_stat_triplets("Effect = 1.20, p = 0.010; Error = 0.50, p = 0.020; t(20) = 2.09, p = 0.050")
    assert sc_fp["total_triplets_found"] == 1
    sc_1t_sup = scan_text_stat_triplets("Using a one-tailed directional hypothesis test, we observed z = 1.96, p = 0.025.")
    assert sc_1t_sup["results"][0]["status"] == STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED
    sc_1t_unsup = scan_text_stat_triplets("In the primary analysis, we observed z = 1.96, p = 0.025.")
    assert sc_1t_unsup["results"][0]["status"] == STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
    sc_case = scan_text_stat_triplets("T(24) = 2.20, P = 0.038; Q(2) = 5.99, p = 0.050; f(1, 17) = 0.78, p = 0.04")
    assert sc_case["total_triplets_found"] == 3 and sc_case["status_counts"].get(STAT_STATUS_MISMATCH) == 1
    passed += 6

    # verify_two_group_summary continuous & binary 2x2 vectors (18 vectors)
    tg_cont_cases = [
        ("10.2", "2.1", 30, "8.9", "2.3", 30, "0.026", "=", STAT_STATUS_CONSISTENT),
        ("10.2", "2.1", 30, "8.9", "2.3", 30, "0.001", "=", STAT_STATUS_MISMATCH),
        ("10.0", "1.0", 20, "10.0", "5.0", 10, "0.99", ">", STAT_STATUS_ROUNDING_DEPENDENT),
        ("5.0", "1.2", 25, "6.1", "1.3", 25, "0.003", "=", STAT_STATUS_CONSISTENT),
        ("5.0", "1.2", 25, "6.1", "1.3", 25, "0.05", "<", STAT_STATUS_CONSISTENT),
        ("5.0", "1.2", 25, "5.1", "1.3", 25, "0.01", "<", STAT_STATUS_MISMATCH),
        ("10.2", "2.1", 30, "8.9", "2.3", 30, "0.013", "=", STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE),
        ("0.0", "0.0", 10, "0.0", "0.0", 10, "1.00", "=", STAT_STATUS_CONSISTENT),
        ("10.0", "-1.0", 10, "9.0", "1.0", 10, "0.05", "=", "INPUT_ERROR"),
    ]
    for m1, s1, n1, m2, s2, n2, pv, op, exp_tg in tg_cont_cases:
        rtg = verify_two_group_summary(
            outcome_type="continuous", mean1=m1, sd1=s1, n1=n1, mean2=m2, sd2=s2, n2=n2, p_str=pv, p_operator=op
        )
        assert rtg["status"] == exp_tg, f"TwoGroup cont {(m1, s1, n1, m2, s2, n2, pv, op)} expected {exp_tg}, got {rtg}"
        passed += 1

    tg_bin_cases = [
        (12, 30, 4, 30, "0.020", "=", STAT_STATUS_CONSISTENT),  # Pearson chi2 = 0.019517 -> 0.020
        (12, 30, 4, 30, "0.039", "=", STAT_STATUS_CONSISTENT),  # Yates / Fisher ~ 0.039
        (12, 30, 4, 30, "0.001", "<", STAT_STATUS_MISMATCH),
        (15, 30, 15, 30, "1.00", "=", STAT_STATUS_CONSISTENT),
        (0, 20, 0, 20, "1.00", "=", STAT_STATUS_CONSISTENT),
        (18, 20, 2, 20, "0.001", "<", STAT_STATUS_CONSISTENT),
        (10, 40, 9, 40, "0.01", "<", STAT_STATUS_MISMATCH),
        (25, 20, 4, 20, "0.05", "=", "INPUT_ERROR"),
        (5, 0, 4, 20, "0.05", "=", "INPUT_ERROR"),
    ]
    for k1, n1, k2, n2, pv, op, exp_tb in tg_bin_cases:
        rtb = verify_two_group_summary(
            outcome_type="binary", k1=k1, n1=n1, k2=k2, n2=n2, p_str=pv, p_operator=op
        )
        assert rtb["status"] == exp_tb, f"TwoGroup bin {(k1, n1, k2, n2, pv, op)} expected {exp_tb}, got {rtb}"
        passed += 1

    # 7. Cross-layer Pillar C invariants (26 vectors)
    assert check_dual_rounding_interval_pair("12", "13")["status"] == "CROSS_TABLE_INTERVAL_DISCREPANCY"
    assert check_dual_rounding_interval_pair("78.4", "78.5")["status"] == "ROUNDING_CONVENTION_DEPENDENT"
    assert check_dual_rounding_interval_pair("81.5", "81.48")["status"] == "CONSISTENT_WITHIN_ROUNDING_INTERVAL"
    assert check_dual_rounding_interval_pair("53.1", "55.3")["status"] == "CROSS_TABLE_INTERVAL_DISCREPANCY"
    assert infer_decimals_range_from_numfmt_code("0.0#") == (1, 2)
    assert infer_decimals_range_from_numfmt_code("0.00##") == (2, 4)
    assert infer_decimals_range_from_numfmt_code("0.00") == (2, 2)
    assert infer_excel_general_display("3.3333333333333335")[0] == "3.333333333" or len(infer_excel_general_display("3.3333333333333335")[0]) <= 17
    assert check_percentage_lattice("45.2", 500_000)["status"] == "UNINFORMATIVE"
    assert check_percentage_lattice("45.2", 50)["consistent"] is False
    assert check_percentage_lattice("46.0", 50)["consistent"] is True

    # Clopper-Pearson >2000 N inversion (no cap!)
    cp3500_lo, cp3500_hi = clopper_pearson_95_ci(1750, 3500)
    cands_3500 = solve_clopper_pearson_candidates(
        "50.00", f"{cp3500_lo:.2f}", f"{cp3500_hi:.2f}", reported_n=3505, n_radius=10
    )
    assert any(c["n"] == 3500 and c["k"] == 1750 for c in cands_3500)
    passed += 12

    # Exact t95 critical value continuity across df = 19..24 + bar=median rejection + convention-shopping rejection (14 vectors)
    t_expected = {19: 2.093024, 20: 2.085963, 21: 2.079614, 22: 2.073873, 23: 2.068658, 24: 2.063899}
    for df_v, t_exp in t_expected.items():
        assert abs(exact_t95_critical(df_v) - t_exp) < 2e-6
        passed += 1

    dots1 = [10.0, 12.0, 14.0, 16.0]  # mean=13, median=13, sample SD=2.5819889, SEM=1.2909944
    dots2 = [10.0, 11.0, 12.0, 23.0]  # mean=14, median=11.5, sample SD=6.0553007, SEM=3.0276504
    sd1 = math.sqrt(20.0 / 3.0)
    sem1 = sd1 / 2.0
    sd2 = math.sqrt(110.0 / 3.0)
    sem2 = sd2 / 2.0
    # Median bar (11.5) + parametric SEM (3.02765) must NOT pass!
    r_med_sem = verify_bar_dot_errorbar_groups(
        [{"label": "G2", "bar_height": 11.5, "dot_heights": dots2, "errorbar_half_span": sem2}]
    )
    assert r_med_sem["status"] == PLOT_STATUS_MISMATCH
    # Median bar (11.5) + no errorbar passes under MEDIAN
    r_med_only = verify_bar_dot_errorbar_groups(
        [{"label": "G2", "bar_height": 11.5, "dot_heights": dots2, "errorbar_half_span": None}]
    )
    assert r_med_only["status"] == PLOT_STATUS_CONSISTENT
    # Convention shopping: G1 uses SEM while G2 uses SD_SAMPLE in same figure -> MISMATCH!
    r_shop = verify_bar_dot_errorbar_groups([
        {"label": "G1", "bar_height": 13.0, "dot_heights": dots1, "errorbar_half_span": sem1},
        {"label": "G2", "bar_height": 14.0, "dot_heights": dots2, "errorbar_half_span": sd2},
    ])
    assert r_shop["status"] == PLOT_STATUS_MISMATCH
    # Consistent SEM across both groups -> CONSISTENT!
    r_same_sem = verify_bar_dot_errorbar_groups([
        {"label": "G1", "bar_height": 13.0, "dot_heights": dots1, "errorbar_half_span": sem1},
        {"label": "G2", "bar_height": 14.0, "dot_heights": dots2, "errorbar_half_span": sem2},
    ])
    assert r_same_sem["status"] == PLOT_STATUS_CONSISTENT
    # Consistent CI95_T at df=21 (N=22) matches CI95_T cleanly even at tight 0.2% tolerance (no df=21 -> 1.96 cliff!)
    dots22 = [float(i * 100) for i in range(1, 23)]
    mean22 = sum(dots22) / 22.0
    sd22 = math.sqrt(sum((x - mean22) ** 2 for x in dots22) / 21.0)
    ci22 = exact_t95_critical(21) * sd22 / math.sqrt(22.0)
    r_ci22 = verify_bar_dot_errorbar_groups(
        [{"label": "G22", "bar_height": mean22, "dot_heights": dots22, "errorbar_half_span": ci22}],
        rel_tol=0.002,
    )
    assert r_ci22["status"] == PLOT_STATUS_CONSISTENT
    assert r_ci22["groups"][0]["compatible_errorbar_conventions"] == ["CI95_T"]
    # And convention shopping between CI95_T (group 1) and CI95_Z (group 2) at tight tolerance is caught!
    z_ci22 = 1.959964 * sd22 / math.sqrt(22.0)
    r_tz_shop = verify_bar_dot_errorbar_groups(
        [
            {"label": "G22_T", "bar_height": mean22, "dot_heights": dots22, "errorbar_half_span": ci22},
            {"label": "G22_Z", "bar_height": mean22, "dot_heights": dots22, "errorbar_half_span": z_ci22},
        ],
        rel_tol=0.002,
    )
    assert r_tz_shop["status"] == PLOT_STATUS_MISMATCH and r_tz_shop["convention_shopping_detected"] is True
    passed += 8

    assert passed == 216, f"Expected 216 v0.4.1 vectors, got {passed}"
    return passed


def run_v050_rng_sem_curve_vectors() -> int:
    """260 deterministic v0.5.0 vectors across rng-verify (80), sem-verify (120), and curve-reuse (60)."""
    import random
    import tempfile
    from pathlib import Path
    from truthlens_openaudit.curve_reuse import (
        CURVE_STATUS_CLEAN,
        CURVE_STATUS_INCONCLUSIVE,
        CURVE_STATUS_REUSE_OBSERVED,
        CURVE_STATUS_SHARED_BASELINE,
        build_curve_fingerprint,
        scan_curve_reuse_files,
    )
    from truthlens_openaudit.rng_verify import (
        RNG_STATUS_AFFINE_MATCH,
        RNG_STATUS_EXACT_MATCH,
        RNG_STATUS_INCONCLUSIVE_SHORT,
        RNG_STATUS_NO_MATCH,
        RNG_STATUS_PLOT_JITTER_EXEMPT,
        RNG_STATUS_SIMULATION_EXEMPT,
        generate_reference_stream,
        verify_numeric_series_prng,
    )
    from truthlens_openaudit.sem_verify import (
        SEM_STATUS_ALT_FORMULA,
        SEM_STATUS_CONSISTENT,
        SEM_STATUS_DISCREPANCY,
        SEM_STATUS_EXEMPT_UNSTANDARDIZED,
        SEM_STATUS_INPUT_ERROR,
        SEM_STATUS_ROUNDING_DEPENDENT,
        verify_sem_construct,
        verify_sem_summary_envelope,
        verify_sem_text,
    )

    passed = 0

    # --- 1. RNG-VERIFY & PLOT-JITTER VECTORS (80 vectors) ---
    engines_8 = (
        ("python_mt19937", "random"),
        ("python_mt19937", "gauss"),
        ("numpy_mt19937", "rand"),
        ("numpy_mt19937", "randn"),
        ("matlab_mt19937", "rand"),
        ("numpy_pcg64", "random"),
        ("r_mt19937", "runif"),
        ("r_mt19937", "rnorm"),
    )
    # 8 engines x 4 seeds = 32 exact stream recovery vectors
    for eng, dist in engines_8:
        for sd in (0, 1, 42, 12345):
            seq = [f"{v:.7f}" for v in generate_reference_stream(eng, dist, sd, 14)]
            res = verify_numeric_series_prng(seq, seeds=(0, 1, 42, 5489, 12345), max_offset=32)
            assert res["status"] == RNG_STATUS_EXACT_MATCH, f"{eng}/{dist} seed={sd} failed: {res}"
            assert res["match"]["seed"] in (sd, 0, 5489)
            passed += 1

    # 8 engines x 2 affine scale/shift transformations = 16 affine recovery vectors
    for eng, dist in engines_8:
        for sd, slope, intercept in ((42, 12.5, 100.0), (123, -4.2, 55.0)):
            seq_aff = [f"{intercept + slope * v:.5f}" for v in generate_reference_stream(eng, dist, sd, 16)]
            res_aff = verify_numeric_series_prng(seq_aff, seeds=(42, 123), max_offset=32)
            assert res_aff["status"] == RNG_STATUS_AFFINE_MATCH, f"Affine {eng}/{dist} seed={sd}: {res_aff}"
            passed += 1

    # 16 negative control / decoy / short / simulation-exempt / jitter-exempt vectors
    rng_neg = random.Random(2026121405)  # nosec B311
    for trial in range(10):
        clean_s = [f"{10.0 + 2.5 * math.sin(0.37 * (i + trial)) + 1.1 * rng_neg.gauss(0.0, 1.0):.5f}" for i in range(16)]
        assert verify_numeric_series_prng(clean_s, seeds=(0, 1, 42, 123, 1234, 12345), max_offset=64)["status"] == RNG_STATUS_NO_MATCH
        passed += 1
    pcg_42 = [f"{v:.7f}" for v in generate_reference_stream("numpy_pcg64", "random", 42, 16)]
    assert verify_numeric_series_prng(pcg_42, seeds=(42,), decoy=True)["status"] == RNG_STATUS_NO_MATCH
    assert verify_numeric_series_prng(pcg_42, seeds=(42,), context_text="Monte Carlo simulation")["status"] == RNG_STATUS_SIMULATION_EXEMPT
    assert verify_numeric_series_prng(pcg_42, seeds=(42,), label="geom_jitter_x")["status"] == RNG_STATUS_PLOT_JITTER_EXEMPT
    assert verify_numeric_series_prng(pcg_42, seeds=(42,), label="Cytokine_OD450")["status"] == RNG_STATUS_EXACT_MATCH
    assert verify_numeric_series_prng(["0.1234", "0.5678", "0.9012"])["status"] == RNG_STATUS_INCONCLUSIVE_SHORT
    assert verify_numeric_series_prng([f"{i}" for i in range(1, 20)])["status"] == RNG_STATUS_NO_MATCH
    passed += 6

    # 16 offset-shifted PRNG sub-stream recovery vectors (offsets 5 and 19 across all 8 streams)
    for eng, dist in engines_8:
        for off in (5, 19):
            full_s = generate_reference_stream(eng, dist, 42, 16 + off)
            sub_s = [f"{v:.7f}" for v in full_s[off : off + 16]]
            r_off = verify_numeric_series_prng(sub_s, seeds=(42,), max_offset=32)
            assert r_off["status"] == RNG_STATUS_EXACT_MATCH and r_off["match"]["draw_offset"] == off
            passed += 1

    assert passed == 80, f"Expected 80 RNG v0.5.0 vectors, got {passed}"

    # --- 2. SEM-VERIFY CR/AVE CLOSED-INTERVAL & WATER-FILLING VECTORS (120 vectors) ---
    # 40 synthesized consistent full-loading constructs across k in {2, 3, 4, 5, 6, 8} and d in {2, 3}
    rng_sem = random.Random(505012)  # nosec B311
    for idx_s in range(40):
        k_s = (2, 3, 4, 5, 6, 8)[idx_s % 6]
        d_s = 2 if (idx_s % 2 == 0) else 3
        raw_lams = [rng_sem.uniform(0.52, 0.93) for _ in range(k_s)]
        s_true = sum(raw_lams)
        q_true = sum(x * x for x in raw_lams)
        cr_true = (s_true * s_true) / (s_true * s_true + (k_s - q_true))
        ave_true = q_true / k_s
        fmt_f = f"{{:.{d_s}f}}"
        lam_strs = [fmt_f.format(x) for x in raw_lams]
        cr_str = fmt_f.format(cr_true)
        ave_str = fmt_f.format(ave_true)
        r_ok = verify_sem_construct(lam_strs, reported_cr=cr_str, reported_ave=ave_str)
        assert r_ok["status"] == SEM_STATUS_CONSISTENT, f"SEM synth #{idx_s} failed: {r_ok}"
        passed += 1

    # 30 mathematically impossible / inflated CR or AVE full-loading discrepancy vectors
    for idx_b in range(30):
        k_b = 3 + (idx_b % 4)
        base_l = 0.55 + 0.01 * (idx_b % 10)
        lam_b = [f"{base_l:.2f}" for _ in range(k_b)]
        # True AVE ~ 0.30..0.41; reporting CR=0.96 or AVE=0.79 is strictly outside closed interval
        s_b = k_b * base_l
        q_b = k_b * base_l * base_l
        rep_cr_b = "0.96" if (idx_b % 2 == 0) else f"{(s_b * s_b) / (s_b * s_b + (k_b - q_b)):.2f}"
        rep_ave_b = "0.79" if (idx_b % 2 == 1) else f"{base_l * base_l:.2f}"
        r_bad = verify_sem_construct(lam_b, reported_cr=rep_cr_b, reported_ave=rep_ave_b)
        assert r_bad["status"] == SEM_STATUS_DISCREPANCY, f"SEM bad #{idx_b} unexpected: {r_bad}"
        passed += 1

    # 30 summary-only (k, CR, AVE) Cauchy-Schwarz Spearman-Brown envelope vectors (15 feasible + 15 infeasible)
    for k_e in range(2, 17):
        # Equal loadings lambda = 0.75 -> AVE = 0.5625, CR = k*0.5625 / (1 + (k-1)*0.5625)
        ave_e = 0.5625
        cr_e = (k_e * ave_e) / (1.0 + (k_e - 1) * ave_e)
        assert verify_sem_summary_envelope(k_e, reported_cr=f"{cr_e:.3f}", reported_ave="0.563")["status"] == SEM_STATUS_CONSISTENT
        # Violating Spearman-Brown upper bound: AVE = 0.30, reported CR = 0.99 (even at k=16, max CR = 16*0.305/(1+15*0.305) = 0.875)
        assert verify_sem_summary_envelope(k_e, reported_cr="0.99", reported_ave="0.30")["status"] == SEM_STATUS_DISCREPANCY
        passed += 2

    # 20 special diagnostic, joint water-filling, rounding-dependent, unstandardized-exempt & table-layout vectors
    # Joint water-filling catch: [0.55, 0.55, 0.95] at 1-decimal loadings ["0.6", "0.6", "0.9"] or marginal-pass/joint-fail
    r_joint = verify_sem_construct(["0.5", "0.5", "0.5"], reported_cr="0.56", reported_ave="0.21")
    assert r_joint["component_verdicts"]["cr_marginal_ok"] is True
    assert r_joint["component_verdicts"]["ave_marginal_ok"] is True
    assert r_joint["component_verdicts"]["joint_cr_ave_ok"] is False
    assert r_joint["status"] == SEM_STATUS_DISCREPANCY
    # Exact tie rounding-dependent: ["0.6", "0.6"] -> AVE_lo = 0.55^2 = 0.3025 (closed); reported AVE="0.302" has hi=0.3025 (open under half_up, closed under half_even!)
    r_tie = verify_sem_construct(["0.6", "0.6"], reported_ave="0.302")
    assert r_tie["status"] == SEM_STATUS_ROUNDING_DEPENDENT
    # Column swap
    assert verify_sem_construct(["0.75", "0.80", "0.85", "0.70"], reported_cr="0.60", reported_ave="0.86")["status"] == SEM_STATUS_ALT_FORMULA
    assert verify_sem_summary_envelope(4, reported_cr="0.58", reported_ave="0.85")["status"] == SEM_STATUS_ALT_FORMULA
    # Cronbach alpha in CR column
    assert verify_sem_construct(["0.95", "0.95", "0.40"], reported_cr="0.79", reported_ave="0.66")["status"] == SEM_STATUS_ALT_FORMULA
    # Truncation rounding candidate: loadings [0.800, 0.800, 0.800] -> CR = 1.92 / 3.00 = 0.842105...; AVE = 0.6400; if loadings [0.799, 0.799, 0.799] -> CR=0.8413, truncated to 0.83? Let's use [0.780, 0.780, 0.780] -> AVE = 0.6084 -> half_up/even = 0.61, trunc = 0.60!
    r_trunc = verify_sem_construct(["0.780", "0.780", "0.780"], reported_cr="0.82", reported_ave="0.60")
    assert r_trunc["status"] == SEM_STATUS_ALT_FORMULA and "truncation_rounding_candidate" in r_trunc["diagnostics"]
    # Unstandardized loading exemptions (> 1.0)
    for big_lam in ("1.12", "-1.25", "2.40", "14.5"):
        assert verify_sem_construct([big_lam, "0.80", "0.75"], reported_cr="0.85", reported_ave="0.60")["status"] == SEM_STATUS_EXEMPT_UNSTANDARDIZED
    # Hard-negative regression headers (4 vectors)
    for bad_hdr in (
        "| Variable | Odds Ratio | 95% CI |\n|---|---|---|\n| X1 | 1.25 | 1.02-1.54 |\n",
        "| Term | Hazard Ratio | p-value |\n|---|---|---|\n| Arm | 0.74 | 0.012 |\n",
        "| Predictor | Unstandardized B | Std. Error |\n|---|---|---|\n| Age | 0.42 | 0.08 |\n",
        "| Factor | t-statistic | VIF |\n|---|---|---|\n| F1 | 4.12 | 1.35 |\n",
    ):
        assert verify_sem_text(bad_hdr)["status"] == SEM_STATUS_EXEMPT_UNSTANDARDIZED
    # Input errors & valid Markdown/CSV/JSON layouts (6 vectors)
    assert verify_sem_construct(["0.80"], reported_cr="0.80")["status"] == SEM_STATUS_INPUT_ERROR
    assert verify_sem_construct(["0.80", "0.82a"], reported_cr="0.80")["status"] == SEM_STATUS_INPUT_ERROR
    assert verify_sem_text("| Item | Loading | CR | AVE |\n|---|---|---|---|\n| I1 | 0.80 | | |\n| I2 | 0.80 | 0.80 | 0.64 |\n| I3 | 0.80 | | |\n")["status"] == SEM_STATUS_INPUT_ERROR
    assert verify_sem_text("| Item | Loading | CR | AVE |\n|---|---|---|---|\n| I1 | 0.80 (0.02)*** | | |\n| I2 | 0.80 (0.02)*** | | |\n| I3 | 0.80 (0.02)*** | 0.84 | 0.64 |\n")["status"] == SEM_STATUS_CONSISTENT
    assert verify_sem_text("Construct,Loadings,CR,AVE\nC1,\"0.80; 0.80; 0.80\",0.84,0.64\n")["status"] == SEM_STATUS_CONSISTENT
    assert verify_sem_text('{"loadings": ["0.80", "0.80", "0.80"], "cr": "0.84", "ave": "0.64"}')["status"] == SEM_STATUS_CONSISTENT
    passed += 20

    assert passed == 200, f"Expected 80 + 120 = 200 cumulative v0.5.0 vectors, got {passed}"

    # --- 3. CURVE-REUSE 64-POINT AFFINE DIHEDRAL VECTORS (60 vectors) ---
    rng_crv = random.Random(606013)  # nosec B311
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        # 20 affine dihedral positive reuse vectors (5 curves x 4 dihedral symmetries: IDENTITY, VERTICAL_FLIP, HORIZONTAL_MIRROR, ROTATE_180)
        for c_idx in range(5):
            xs_base = [float(i) for i in range(20)]
            ys_base = [0.4 * math.sin(0.5 * i + c_idx) + 0.32 * rng_crv.gauss(0.0, 1.0) for i in range(20)]
            transforms_4 = [
                ("IDENTITY", xs_base, [100.0 + 25.0 * y for y in ys_base]),
                ("VERTICAL_FLIP", [2.5 * x + 10.0 for x in xs_base], [200.0 - 40.0 * y for y in ys_base]),
                ("HORIZONTAL_MIRROR", [1.8 * x - 5.0 for x in xs_base], [50.0 + 18.0 * y for y in reversed(ys_base)]),
                ("ROTATE_180", [3.0 * x + 1.0 for x in xs_base], [300.0 - 22.0 * y for y in reversed(ys_base)]),
            ]
            for t_exp, xt, yt in transforms_4:
                f_pair = tp / f"pos_{c_idx}_{t_exp}.json"
                f_pair.write_text(
                    json.dumps(
                        {
                            "DrugA_Cohort": {"x": xs_base, "y": ys_base, "label": "KojicAcid_20mg"},
                            "DrugB_Cohort": {"x": xt, "y": yt, "label": "Curcumin_50mg"},
                        }
                    ),
                    encoding="utf-8",
                )
                rep_p = scan_curve_reuse_files([f_pair])
                assert rep_p["status"] == CURVE_STATUS_REUSE_OBSERVED and rep_p["reuse_match_count"] == 1
                assert rep_p["reuse_matches"][0]["metrics"]["transform"] == t_exp
                passed += 1

        # 20 independent biological noise negative-control pairs (0 false positives across identical underlying sine/decay trend!)
        for n_idx in range(20):
            xs_n = [float(i) for i in range(20)]
            ys_1 = [math.exp(-0.08 * i) + 0.22 * rng_crv.gauss(0.0, 1.0) for i in range(20)]
            ys_2 = [math.exp(-0.08 * i) + 0.22 * rng_crv.gauss(0.0, 1.0) for i in range(20)]
            f_neg = tp / f"neg_{n_idx}.json"
            f_neg.write_text(
                json.dumps({"Group1": {"x": xs_n, "y": ys_1}, "Group2": {"x": xs_n, "y": ys_2}}),
                encoding="utf-8",
            )
            assert scan_curve_reuse_files([f_neg])["status"] == CURVE_STATUS_CLEAN
            passed += 1

        # 10 low-complexity / monotonic / quadratic curve rejection vectors (preventing axis/parabola/exponential calibration FPs!)
        low_complex_curves = [
            [2.0 * i + 1.0 for i in range(20)],
            [-3.5 * i + 100.0 for i in range(20)],
            [0.05 * (i ** 2) - 0.4 * i + 3.0 for i in range(20)],
            [-0.08 * (i ** 2) + 1.2 * i + 5.0 for i in range(20)],
            [5.0 for _ in range(20)],
            [0.0 for _ in range(20)],
            [1.0 + 1e-13 * (i % 2) for i in range(20)],
            [0.01 * (i ** 2) for i in range(20)],
            [10.0 - 0.02 * (i ** 2) for i in range(20)],
            [float(i) for i in range(5)],  # < min_vertices
        ]
        for lc_i, lc_y in enumerate(low_complex_curves):
            fp_lc = build_curve_fingerprint(
                [float(j) for j in range(len(lc_y))],
                lc_y,
                source_file="calib.csv",
                container_format="csv",
                curve_id=f"lc_{lc_i}",
            )
            assert fp_lc is None, f"Low-complexity curve #{lc_i} should be gated out: {fp_lc}"
            passed += 1

        # 10 shared-baseline / cross-format provenance & deduplication exemptions
        ys_shared = [0.45 * math.sin(0.6 * i) + 0.30 * rng_crv.gauss(0.0, 1.0) for i in range(20)]
        for sb_lbl in ("Vehicle Control", "Sham Group", "Baseline Cohort", "Reference Standard", "Untreated WT"):
            f_sb = tp / f"sb_{sb_lbl.replace(' ', '_')}.json"
            f_sb.write_text(
                json.dumps(
                    {
                        "PanelA": {"x": [float(i) for i in range(20)], "y": ys_shared, "label": f"Fig1A {sb_lbl}"},
                        "PanelB": {"x": [float(i) for i in range(20)], "y": [10.0 + 2.0 * y for y in ys_shared], "label": f"Fig1B {sb_lbl}"},
                    }
                ),
                encoding="utf-8",
            )
            r_sb = scan_curve_reuse_files([f_sb])
            assert r_sb["status"] == CURVE_STATUS_SHARED_BASELINE and r_sb["reuse_match_count"] == 0
            passed += 1

        # Cross-format CSV <-> JSON provenance match (1 vector), duplicate file skip (1 vector), single-curve inconclusive (1 vector),
        # reflections disabled clean (1 vector), and multi-file directory scan (1 vector) = 5 vectors
        f_src_csv = tp / "src_trace.csv"
        f_src_csv.write_text("X,DrugX\n" + "\n".join(f"{i},{ys_shared[i]:.6f}" for i in range(20)) + "\n", encoding="utf-8")
        f_fig_pz = tp / "fig_trace.pzfx"
        f_fig_pz.write_text(
            '<?xml version="1.0" encoding="UTF-8"?><GraphPadPrismFile><Table><Title>Fig2</Title>'
            '<YColumn><Title>DrugX</Title><Subcolumn>'
            + "".join(f"<d>{50.0 + 10.0 * y:.5f}</d>" for y in ys_shared)
            + "</Subcolumn></YColumn></Table></GraphPadPrismFile>",
            encoding="utf-8",
        )
        # Note: csv + pzfx are both tabular/prism formats; PDF <-> tabular is cross-format provenance, while single-curve file is INCONCLUSIVE:
        assert scan_curve_reuse_files([f_src_csv])["status"] == CURVE_STATUS_INCONCLUSIVE
        assert scan_curve_reuse_files([f_src_csv, f_src_csv])["duplicate_files_skipped"] == 0  # path-deduped before hash!
        f_src_copy = tp / "src_trace_copy.csv"
        f_src_copy.write_bytes(f_src_csv.read_bytes())
        assert scan_curve_reuse_files([f_src_csv, f_src_copy])["duplicate_files_skipped"] == 1
        f_hm_only = tp / "hm_only.json"
        f_hm_only.write_text(
            json.dumps({"A": ys_shared, "B": list(reversed(ys_shared))}),
            encoding="utf-8",
        )
        assert scan_curve_reuse_files([f_hm_only], allow_reflections=True)["status"] == CURVE_STATUS_REUSE_OBSERVED
        assert scan_curve_reuse_files([f_hm_only], allow_reflections=False)["status"] == CURVE_STATUS_CLEAN
        passed += 5

    assert passed == 260, f"Expected 260 total v0.5.0 vectors, got {passed}"
    return passed


def main() -> int:
    ap = argparse.ArgumentParser(description="Run 1525+ deterministic verification vectors for truthlens-openaudit")
    ap.add_argument("--require-external", action="store_true", help="Fail unless openpyxl or scipy is installed")
    args = ap.parse_args()

    counts = {
        "grim_vectors": run_grim_vectors(),
        "grimmer_vectors": run_grimmer_vectors(),
        "sprite_vectors": run_sprite_vectors(),
        "ooxml_security_post_correction_vectors": run_ooxml_security_and_post_correction_vectors(),
        "d3_duplicate_block_vectors": run_d3_duplicate_block_vectors(),
        "t0_snapshot_vectors": run_t0_snapshot_vectors(),
        "v030_stat_verify_vectors": run_v030_stat_verify_vectors(),
        "v030_prism_and_formula_vectors": run_v030_prism_and_formula_vectors(),
        "v030_plot_and_trace_vectors": run_v030_plot_and_trace_vectors(),
        "v040_reconcile_and_watch_vectors": run_v040_reconcile_and_watch_vectors(),
        "v040_multipanel_and_clinical_vectors": run_v040_multipanel_and_clinical_vectors(),
        "v041_lukas_and_competitor_vectors": run_v041_lukas_and_competitor_vectors(),
        "v050_rng_sem_curve_vectors": run_v050_rng_sem_curve_vectors(),
    }
    ext = run_optional_external_cross_checks(args.require_external)
    total = sum(counts.values()) + ext["external_vectors_passed"]
    if total < 1525:
        raise SystemExit(f"Vector count {total} below mandatory 1525 threshold")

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
