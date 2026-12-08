# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""D3 Five-Class Benign Scientific Reuse Suppressor & Small-Sample High-Entropy Triage.

Scans parsed OOXML workbooks for exact contiguous numeric sub-vector duplicates across
distinct columns/sheets, while deterministically recognizing and suppressing five common
benign scientific data-reuse patterns before routing remaining heterogeneous high-entropy
duplicates strictly to `TIER2_MANUAL_TRIAGE` (NEVER Tier-1 automatic anomaly alerts).

Five Benign Reuse Categories:
  1. BENIGN_PVAL_PADJ_IDENTITY: header pair matches raw p-value vs adjusted p-value/FDR/q-value.
  2. BENIGN_MONOTONIC_AXIS_GRID: monotonic arithmetic/geometric axis grid (voltage, Q, nm, time, index).
  3. BENIGN_SHARED_T0_OR_PRE_BASELINE: shared t=0 / pre-differentiation baseline prefix.
  4. BENIGN_LOW_CARDINALITY_STEP_OR_COUNT: low unique ratio (<0.5) or low precision (<4 sig digits,
     e.g., Kaplan-Meier survival step plateaus or discrete integer counts).
  5. INFO_SHARED_COHORT_REPLOT (BENIGN_MAIN_SUPP_REPLOT_REFERENCE): cross Main-Fig vs Supp/ED-Fig
     re-plotting of a shared control/cohort reference stem (e.g., WT, Control, Con A vs Con A-Female,
     COAD vs COAD-T).
"""

from __future__ import annotations

import math
import re
from typing import Any

from truthlens_openaudit.ooxml import canonical_num_str, idx_to_col

STATUS_BENIGN_PVAL_PADJ = "SUPPRESSED_BENIGN_PVAL_PADJ_IDENTITY"
STATUS_BENIGN_MONOTONIC_GRID = "SUPPRESSED_BENIGN_MONOTONIC_AXIS_GRID"
STATUS_BENIGN_SHARED_T0 = "SUPPRESSED_BENIGN_SHARED_T0_OR_PRE_BASELINE"
STATUS_BENIGN_LOW_CARDINALITY = "SUPPRESSED_BENIGN_LOW_CARDINALITY_STEP_OR_COUNT"
STATUS_INFO_COHORT_REPLOT = "INFO_SHARED_COHORT_REPLOT"
STATUS_TIER2_TRIAGE = "TIER2_MANUAL_TRIAGE"
STATUS_LOW_ENTROPY_OBSERVED = "OBSERVED_LOW_ENTROPY_MATCH"

_PVAL_RAW_RE = re.compile(r"^(?:p|pval|pvalue|rawp|pvalues|p_val|p_value)$")
_PADJ_RE = re.compile(
    r"^(?:padj|padjust|padjusted|fdr|qval|qvalue|qvalues|bh|bonferroni|adjp|adjpval|adjpvalue|p_adj)$"
)
_AXIS_HDR_TOKENS = frozenset(
    {
        "x", "axis", "time", "t", "sec", "s", "min", "ms", "hour", "hr", "day", "week", "month",
        "voltage", "mv", "v", "wavelength", "nm", "q", "2theta", "theta", "angle", "freq", "hz",
        "temp", "temperature", "dose", "conc", "concentration", "index", "idx", "id", "bin", "step",
    }
)
_BASELINE_HDR_TOKENS = frozenset(
    {"t0", "t=0", "day0", "d0", "0h", "0min", "0s", "baseline", "pre", "prediff", "initial", "start"}
)
_SUPP_SHEET_RE = re.compile(
    r"(?:^|[\s_\-.])(?:supp|supplementary|ed\s*fig|extended\s*data|sfig|fig\s*s\d|s\d+[a-z]?)(?:$|[\s_\-.\d])",
    flags=re.IGNORECASE,
)
_MAIN_SHEET_RE = re.compile(
    r"(?:^|[\s_\-.])(?:fig(?:ure)?\s*\d+[a-z]?|main)(?:$|[\s_\-.])",
    flags=re.IGNORECASE,
)
_SUBGROUP_SUFFIX_RE = re.compile(
    r"[\s_\-]+(?:female|male|f|m|t|n|tumor|normal|rep\d*|r\d+|avg|mean|sd|sem|ctrl|v\d+)$",
    flags=re.IGNORECASE,
)
_STOP_COHORT_TOKENS = frozenset(
    {
        "group", "sample", "value", "data", "col", "column", "series", "sheet",
        "fig", "figure", "panel", "test", "tissue", "line", "cell", "cells",
        "donor", "patient", "mouse", "mice", "rat", "cohort", "drug", "arm",
        "treatment", "condition", "replicate", "rep", "batch", "set", "exp",
        "experiment", "type", "organ", "subject",
    }
)


def _norm_header(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").strip().lower())


def _header_tokens(text: str) -> set[str]:
    raw = (text or "").strip().lower()
    raw = _SUBGROUP_SUFFIX_RE.sub("", raw)
    parts = [p for p in re.split(r"[^a-z0-9]+", raw) if len(p) >= 2 and p not in _STOP_COHORT_TOKENS]
    # Also include normalized multi-word base (e.g. "con a" -> "cona")
    compact = re.sub(r"[^a-z0-9]+", "", raw)
    if len(compact) >= 2 and compact not in _STOP_COHORT_TOKENS:
        parts.append(compact)
    return set(parts)


def count_significant_digits(num_str: str) -> int:
    """Count significant digits in a canonical decimal string (excluding leading zeros and sign)."""
    s = (num_str or "").strip().lstrip("+-")
    if "e" in s or "E" in s:
        s = s.split("e", 1)[0].split("E", 1)[0]
    s = s.replace(".", "").lstrip("0")
    return len(s) if s else 1


def count_nonzero_mantissa_digits(num_str: str) -> int:
    """Count non-zero-trimmed significant digits (strips both leading zeros and trailing zeros)."""
    s = (num_str or "").strip().lstrip("+-")
    if "e" in s or "E" in s:
        s = s.split("e", 1)[0].split("E", 1)[0]
    s = s.replace(".", "").strip("0")
    return len(s)


def is_monotonic_axis_grid(values: list[float], hdr_a: str = "", hdr_b: str = "") -> bool:
    """Detect strictly monotonic arithmetic or geometric coordinate grids (e.g., -120..+40 mV, Q, nm, 1..N)."""
    n = len(values)
    if n < 3:
        return False
    diffs = [values[i + 1] - values[i] for i in range(n - 1)]
    strict_inc = all(d > 1e-12 for d in diffs)
    strict_dec = all(d < -1e-12 for d in diffs)
    if not (strict_inc or strict_dec):
        return False

    # 1. Arithmetic progression (constant step within relative tolerance 1e-6)
    d0 = diffs[0]
    scale = max(abs(d0), max(abs(v) for v in values) * 1e-9, 1e-12)
    if all(abs(d - d0) <= max(1e-6 * abs(d0), 1e-9 * scale) for d in diffs):
        return True

    # 2. Geometric progression (all positive, constant ratio within 1e-5)
    if all(v > 0 for v in values):
        r0 = values[1] / values[0]
        if all(abs((values[i + 1] / values[i]) - r0) <= 1e-5 * abs(r0) for i in range(n - 1)):
            return True

    # 3. Explicit axis header + strictly monotonic sequence
    tok_a = set(re.split(r"[^a-z0-9]+", (hdr_a or "").lower()))
    tok_b = set(re.split(r"[^a-z0-9]+", (hdr_b or "").lower()))
    if (tok_a & _AXIS_HDR_TOKENS) or (tok_b & _AXIS_HDR_TOKENS):
        return True

    return False


def _is_pval_padj_pair(hdr_a: str, hdr_b: str) -> bool:
    na, nb = _norm_header(hdr_a), _norm_header(hdr_b)
    if not na or not nb:
        return False
    return bool(
        (_PVAL_RAW_RE.match(na) and _PADJ_RE.match(nb))
        or (_PVAL_RAW_RE.match(nb) and _PADJ_RE.match(na))
    )


def _is_main_vs_supp_pair(sheet_a: str, sheet_b: str) -> bool:
    sa_supp = bool(_SUPP_SHEET_RE.search(sheet_a))
    sb_supp = bool(_SUPP_SHEET_RE.search(sheet_b))
    if sa_supp == sb_supp:
        return False
    other = sheet_b if sa_supp else sheet_a
    # Either explicit Fig/Main naming OR non-supp main sheet paired with an explicit Supp/ED sheet
    return bool(_MAIN_SHEET_RE.search(other)) or not _SUPP_SHEET_RE.search(other)


def _shares_cohort_stem(hdr_a: str, hdr_b: str) -> bool:
    """Check whether two column headers share a core experimental cohort/group stem."""
    if not hdr_a.strip() or not hdr_b.strip():
        return False
    base_a = _SUBGROUP_SUFFIX_RE.sub("", hdr_a.strip().lower()).strip()
    base_b = _SUBGROUP_SUFFIX_RE.sub("", hdr_b.strip().lower()).strip()
    if base_a and base_b and (base_a == base_b or base_a in base_b or base_b in base_a):
        if len(min(base_a, base_b, key=len)) >= 2:
            return True
    ta = _header_tokens(hdr_a)
    tb = _header_tokens(hdr_b)
    return bool(ta & tb)


def _is_shared_t0_baseline(
    *,
    start_idx_a: int,
    start_idx_b: int,
    length: int,
    hdr_a: str,
    hdr_b: str,
    row_labels_a: list[str],
    row_labels_b: list[str],
) -> bool:
    if start_idx_a == 0 and start_idx_b == 0:
        if length <= 4:
            # Check explicit baseline/t=0 marker on leading row labels or headers
            combined = " ".join([hdr_a, hdr_b] + row_labels_a[:2] + row_labels_b[:2]).lower()
            tokens = set(re.findall(r"[a-z0-9=]+", combined))
            if tokens & _BASELINE_HDR_TOKENS:
                return True
            if re.search(r"(?:t\s*=\s*0|day\s*0|0\s*(?:h|hr|min|s)|baseline|pre[\s_-]*diff)", combined):
                return True
    return False


def classify_duplicate_block(
    *,
    sheet_a: str,
    header_a: str,
    sheet_b: str,
    header_b: str,
    raw_values: list[str],
    float_values: list[float],
    start_idx_a: int,
    start_idx_b: int,
    row_labels_a: list[str] | None = None,
    row_labels_b: list[str] | None = None,
) -> dict[str, Any]:
    """Classify a single shared contiguous numeric vector under D3 five-class suppression & Tier-2 triage."""
    n = len(raw_values)
    canon_vals = [canonical_num_str(v) for v in raw_values]
    unique_count = len(set(canon_vals))
    unique_ratio = unique_count / max(n, 1)
    sig_digits = sorted(count_significant_digits(c) for c in canon_vals)
    median_sig = sig_digits[n // 2] if n > 0 else 0
    min_nonzero_sig = min((count_nonzero_mantissa_digits(c) for c in canon_vals), default=0)

    # Category 1: p-value vs adjusted p-value / FDR identity
    if _is_pval_padj_pair(header_a, header_b):
        return {
            "status": STATUS_BENIGN_PVAL_PADJ,
            "tier": "SUPPRESSED_BENIGN",
            "auto_alert": False,
            "reason_code": "BENIGN_PVAL_PADJ_IDENTITY",
            "reason_zh": "表头对命中原始 p 值与校正后 padj/FDR 恒等复用，已自动抑制。",
            "reason_en": "Benign identity between raw p-value and adjusted p-value/FDR header pair (suppressed).",
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
        }

    # Category 2: Strictly monotonic arithmetic / geometric coordinate grid
    if is_monotonic_axis_grid(float_values, header_a, header_b):
        return {
            "status": STATUS_BENIGN_MONOTONIC_GRID,
            "tier": "SUPPRESSED_BENIGN",
            "auto_alert": False,
            "reason_code": "BENIGN_MONOTONIC_AXIS_GRID",
            "reason_zh": "严格单调等差/等比或坐标轴网格序列（如电压/波长/时间/序号），已自动抑制。",
            "reason_en": "Benign monotonic coordinate/axis grid sequence (suppressed).",
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
        }

    # Category 3: Shared t=0 or pre-differentiation baseline prefix
    if _is_shared_t0_baseline(
        start_idx_a=start_idx_a,
        start_idx_b=start_idx_b,
        length=n,
        hdr_a=header_a,
        hdr_b=header_b,
        row_labels_a=row_labels_a or [],
        row_labels_b=row_labels_b or [],
    ):
        return {
            "status": STATUS_BENIGN_SHARED_T0,
            "tier": "SUPPRESSED_BENIGN",
            "auto_alert": False,
            "reason_code": "BENIGN_SHARED_T0_OR_PRE_BASELINE",
            "reason_zh": "首行共享 t=0 或分化前历史基线前缀，已自动抑制。",
            "reason_en": "Benign shared t=0 or pre-differentiation baseline prefix (suppressed).",
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
        }

    # Category 4: Low-cardinality discrete step / KM survival plateau / low-precision count
    if unique_ratio < 0.5 or median_sig < 4:
        return {
            "status": STATUS_BENIGN_LOW_CARDINALITY,
            "tier": "SUPPRESSED_BENIGN",
            "auto_alert": False,
            "reason_code": "BENIGN_LOW_CARDINALITY_STEP_OR_COUNT",
            "reason_zh": f"低基数阶梯或低精度离散序列（唯一值占比 {unique_ratio:.2f}，中位有效数字 {median_sig} 位），已自动抑制。",
            "reason_en": f"Benign low-cardinality/low-precision discrete sequence (unique_ratio={unique_ratio:.2f}, median_sig={median_sig}; suppressed).",
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
        }

    # Category 5: Cross Main-Fig vs Supp/ED-Fig shared cohort reference re-plot
    if _is_main_vs_supp_pair(sheet_a, sheet_b) and _shares_cohort_stem(header_a, header_b):
        return {
            "status": STATUS_INFO_COHORT_REPLOT,
            "tier": "INFO",
            "auto_alert": False,
            "reason_code": "BENIGN_MAIN_SUPP_REPLOT_REFERENCE",
            "reason_zh": f"主图与附图间共享核心实验组词根（{header_a} vs {header_b}）的对照曲线复用，归类为信息提示而非异常。",
            "reason_en": f"Cross Main/Supplementary re-plot sharing cohort stem ({header_a} vs {header_b}); informational reference only.",
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
        }

    # Remaining non-benign duplicates: check heterogeneous headers & high-entropy criteria
    heterogeneous_headers = not _shares_cohort_stem(header_a, header_b)
    small_sample_high_entropy = (3 <= n <= 5) and (min_nonzero_sig >= 5) and (unique_ratio >= 0.8)
    standard_high_entropy = (n >= 6) and (unique_ratio >= 0.5) and (median_sig >= 4)

    if heterogeneous_headers and (standard_high_entropy or small_sample_high_entropy):
        triage_kind = "SMALL_SAMPLE_HIGH_ENTROPY" if small_sample_high_entropy and n < 6 else "HIGH_ENTROPY_BLOCK"
        return {
            "status": STATUS_TIER2_TRIAGE,
            "tier": "TIER2",
            "auto_alert": False,
            "reason_code": triage_kind,
            "reason_zh": (
                f"异质表头（{header_a or '未命名'} vs {header_b or '未命名'}）检出高信息熵重复数值块"
                f"（长度 {n}，唯一值占比 {unique_ratio:.2f}），归入 Tier-2 人工分诊（不触发 Tier-1 自动异常告警）。"
            ),
            "reason_en": (
                f"Heterogeneous headers ({header_a or 'unnamed'} vs {header_b or 'unnamed'}) share high-entropy "
                f"numeric block (len={n}, unique_ratio={unique_ratio:.2f}); routed strictly to TIER2_MANUAL_TRIAGE."
            ),
            "unique_ratio": round(unique_ratio, 4),
            "median_sig_digits": median_sig,
            "min_nonzero_sig_digits": min_nonzero_sig,
        }

    return {
        "status": STATUS_LOW_ENTROPY_OBSERVED,
        "tier": "OBSERVED",
        "auto_alert": False,
        "reason_code": "SAME_COHORT_OR_LOW_ENTROPY_OBSERVED",
        "reason_zh": "同词根表头或未达高熵阈值的共享数值段，仅作客观观测记录。",
        "reason_en": "Shared numeric segment with overlapping header stem or below high-entropy threshold (observed only).",
        "unique_ratio": round(unique_ratio, 4),
        "median_sig_digits": median_sig,
    }


def _extract_sheet_numeric_columns(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract contiguous numeric column vectors with nearest string header & row-0 label hints."""
    cells = sheet.get("cells") or {}
    max_r = min(int(sheet.get("max_r") or 0), 5000)
    max_c = min(int(sheet.get("max_c") or 0), 200)
    if max_r == 0 or max_c == 0:
        return []

    # Collect leftmost text column (col 1) as optional row labels (e.g. "t=0", "Day 0")
    row_labels: dict[int, str] = {}
    for r in range(1, max_r + 1):
        c1 = cells.get((r, 1))
        if c1 and not c1.get("is_num") and c1.get("val") is not None:
            row_labels[r] = str(c1["val"]).strip()

    columns: list[dict[str, Any]] = []
    for c in range(1, max_c + 1):
        # Gather numeric rows and nearest text header above first numeric row
        num_rows: list[tuple[int, str, float]] = []
        header_parts: list[str] = []
        first_num_row: int | None = None
        for r in range(1, max_r + 1):
            cell = cells.get((r, c))
            if not cell:
                continue
            if cell.get("is_num") and cell.get("raw_v") is not None:
                fv = float(cell["val"])
                if not math.isfinite(fv):
                    continue
                if first_num_row is None:
                    first_num_row = r
                num_rows.append((r, str(cell["raw_v"]), fv))
            elif first_num_row is None and cell.get("val") is not None:
                txt = str(cell["val"]).strip()
                if txt:
                    header_parts.append(txt)

        if len(num_rows) < 3:
            continue
        header_text = " / ".join(header_parts[-2:]) if header_parts else f"Col_{idx_to_col(c)}"
        columns.append(
            {
                "file": str(sheet.get("file") or ""),
                "sheet": str(sheet.get("sheet") or ""),
                "col_idx": c,
                "col_letter": idx_to_col(c),
                "header": header_text,
                "rows": [x[0] for x in num_rows],
                "raw_values": [x[1] for x in num_rows],
                "canon_values": [canonical_num_str(x[1]) for x in num_rows],
                "float_values": [x[2] for x in num_rows],
                "row_labels": [row_labels.get(x[0], "") for x in num_rows],
            }
        )
    return columns


def scan_duplicate_blocks(
    workbooks: list[dict[str, Any]],
    *,
    min_run_length: int = 3,
    max_findings: int = 200,
) -> dict[str, Any]:
    """Scan all numeric columns across workbooks for contiguous duplicate blocks with D3 benign suppression."""
    if min_run_length < 3:
        raise ValueError("min_run_length must be >= 3")

    all_cols: list[dict[str, Any]] = []
    for wb in workbooks:
        for sh in wb.get("sheets") or []:
            all_cols.extend(_extract_sheet_numeric_columns(sh))

    # Build 3-gram inverted index over canonical values to avoid O(N^2) cell scans
    kmer_len = min_run_length
    index: dict[tuple[str, ...], list[tuple[int, int]]] = {}
    for col_id, col in enumerate(all_cols):
        cvals = col["canon_values"]
        for pos in range(0, len(cvals) - kmer_len + 1):
            key = tuple(cvals[pos : pos + kmer_len])
            bucket = index.setdefault(key, [])
            if len(bucket) < 64:  # cap degenerate all-zero buckets
                bucket.append((col_id, pos))

    seen_spans: set[tuple[int, int, int, int, int]] = set()
    findings: list[dict[str, Any]] = []

    for hits in index.values():
        if len(hits) < 2:
            continue
        for i in range(len(hits)):
            ci, pi = hits[i]
            for j in range(i + 1, len(hits)):
                cj, pj = hits[j]
                if ci == cj:
                    continue
                if ci > cj:
                    ci_o, pi_o, cj_o, pj_o = cj, pj, ci, pi
                else:
                    ci_o, pi_o, cj_o, pj_o = ci, pi, cj, pj

                col_a, col_b = all_cols[ci_o], all_cols[cj_o]
                va, vb = col_a["canon_values"], col_b["canon_values"]

                # Only emit maximal runs: skip if previous elements also match
                if pi_o > 0 and pj_o > 0 and va[pi_o - 1] == vb[pj_o - 1]:
                    continue

                run_len = kmer_len
                while (
                    pi_o + run_len < len(va)
                    and pj_o + run_len < len(vb)
                    and va[pi_o + run_len] == vb[pj_o + run_len]
                ):
                    run_len += 1

                span_key = (ci_o, pi_o, cj_o, pj_o, run_len)
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)

                # Skip exact same sheet+header copy across two identically named sheets (handled by cross-sheet align)
                cls = classify_duplicate_block(
                    sheet_a=col_a["sheet"],
                    header_a=col_a["header"],
                    sheet_b=col_b["sheet"],
                    header_b=col_b["header"],
                    raw_values=col_a["raw_values"][pi_o : pi_o + run_len],
                    float_values=col_a["float_values"][pi_o : pi_o + run_len],
                    start_idx_a=pi_o,
                    start_idx_b=pj_o,
                    row_labels_a=col_a["row_labels"][pi_o : pi_o + run_len],
                    row_labels_b=col_b["row_labels"][pj_o : pj_o + run_len],
                )
                findings.append(
                    {
                        "source_a": {
                            "file": col_a["file"],
                            "sheet": col_a["sheet"],
                            "col": col_a["col_letter"],
                            "header": col_a["header"],
                            "start_row": col_a["rows"][pi_o],
                            "end_row": col_a["rows"][pi_o + run_len - 1],
                        },
                        "source_b": {
                            "file": col_b["file"],
                            "sheet": col_b["sheet"],
                            "col": col_b["col_letter"],
                            "header": col_b["header"],
                            "start_row": col_b["rows"][pj_o],
                            "end_row": col_b["rows"][pj_o + run_len - 1],
                        },
                        "length": run_len,
                        "sample_values": col_a["canon_values"][pi_o : pi_o + min(run_len, 6)],
                        **cls,
                    }
                )
                if len(findings) >= max_findings:
                    break
            if len(findings) >= max_findings:
                break
        if len(findings) >= max_findings:
            break

    tier2_items = [f for f in findings if f["status"] == STATUS_TIER2_TRIAGE]
    info_replot = [f for f in findings if f["status"] == STATUS_INFO_COHORT_REPLOT]
    suppressed = [f for f in findings if f["tier"] == "SUPPRESSED_BENIGN"]
    observed = [f for f in findings if f["tier"] == "OBSERVED"]

    suppressed_breakdown: dict[str, int] = {}
    for item in suppressed + info_replot:
        rc = str(item["reason_code"])
        suppressed_breakdown[rc] = suppressed_breakdown.get(rc, 0) + 1

    return {
        "schema_version": "openaudit.duplicate_blocks.v1",
        "columns_scanned": len(all_cols),
        "total_candidate_blocks": len(findings),
        "tier1_auto_alerts": 0,  # Hard invariant: duplicate blocks NEVER trigger Tier-1 auto-alerts
        "tier2_manual_triage_count": len(tier2_items),
        "info_shared_cohort_replot_count": len(info_replot),
        "suppressed_benign_count": len(suppressed),
        "observed_low_entropy_count": len(observed),
        "suppressed_breakdown": suppressed_breakdown,
        "tier2_items": tier2_items,
        "info_items": info_replot,
        "suppressed_items": suppressed,
        "observed_items": observed,
    }
