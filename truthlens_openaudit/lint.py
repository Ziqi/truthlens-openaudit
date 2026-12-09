# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Offline zero-network pre-submission linter (`openaudit lint`) for .xlsx, .csv, .tsv, and .json.

100% Python >=3.10 standard library (zero external runtime dependencies).
Integrates:
  - ZIP-bomb & XXE safe OOXML parsing with xl/styles.xml numFmt precision resolution
  - Exact zero-truncation GRIM / GRIMMER / SPRITE granularity checkup
  - D3 five-class benign scientific reuse suppression & Tier-2 high-entropy triage
  - Optional `--post-correction-check` erratum pre-publication final gate
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any

from truthlens_openaudit.duplicate_blocks import scan_duplicate_blocks
from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_INPUT_ERROR,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    _split_combined_mean_disp,
    check_grim_grimmer_sprite,
    parse_summary_table_text,
)
from truthlens_openaudit.ooxml import (
    OOXML_ALTERNATIVE_EXPLANATIONS_EN,
    OOXML_ALTERNATIVE_EXPLANATIONS_ZH,
    auto_align_and_diff_workbooks,
    parse_xlsx_file,
)
from truthlens_openaudit.post_correction import run_post_correction_check


def _extract_summary_rows_from_sheet(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect header rows containing (Mean/M/Mean±SD/Mean(SD), N, optional SD/SEM) with numFmt precision."""
    cells = sheet.get("cells") or {}
    if not cells:
        return []
    max_r = min(int(sheet.get("max_r") or 0), 200)
    max_c = min(int(sheet.get("max_c") or 0), 40)

    def _norm(s: Any) -> str:
        return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s or "").strip().lower())

    found: list[dict[str, Any]] = []
    for hr in range(1, min(max_r, 15) + 1):
        col_mean = col_combined = col_sd = col_sem = col_n = col_label = None
        combined_hdr_norm = ""
        for c in range(1, max_c + 1):
            cell = cells.get((hr, c))
            if not cell or cell.get("is_num"):
                continue
            tok = _norm(cell.get("val"))
            if tok in {"meansd", "msd", "meansem", "msem", "meanse", "mse", "均值标准差", "均值标准误"} and col_combined is None:
                col_combined = c
                combined_hdr_norm = tok
            elif tok in {"mean", "avg", "average", "m", "均值", "平均值"} and col_mean is None:
                col_mean = c
            elif tok in {"sd", "stdev", "std", "标准差"} and col_sd is None:
                col_sd = c
            elif tok in {"sem", "se", "标准误"} and col_sem is None:
                col_sem = c
            elif tok in {"n", "count", "samplesize", "样本量"} and col_n is None:
                col_n = c
            elif tok in {"label", "group", "name", "variable", "组别", "指标"} and col_label is None:
                col_label = c

        if (col_mean is not None or col_combined is not None) and col_n is not None:
            for r in range(hr + 1, max_r + 1):
                nc = cells.get((r, col_n))
                if not nc or nc.get("val") is None or str(nc.get("val")).strip() == "":
                    continue
                n_raw = str(nc.get("raw_v") if nc.get("raw_v") is not None else nc.get("val")).strip()
                lbl = (
                    str(cells[(r, col_label)]["val"]).strip()
                    if (col_label is not None and (r, col_label) in cells and cells[(r, col_label)].get("val"))
                    else f"{sheet.get('sheet', 'Sheet')}!R{r}"
                )

                mean_raw: str | None = None
                dec_mean: int | None = None
                dec_src = "literal"
                disp_raw: str | None = None
                dec_disp: int | None = None
                disp_kind = "SD"

                if col_combined is not None and (r, col_combined) in cells and cells[(r, col_combined)].get("val"):
                    c_txt = str(cells[(r, col_combined)]["val"]).strip()
                    parsed_c = _split_combined_mean_disp(c_txt, combined_hdr_norm)
                    if parsed_c is not None:
                        mean_raw, disp_raw, disp_kind = parsed_c
                        dec_src = "literal"
                    else:
                        mean_raw = c_txt
                elif col_mean is not None:
                    mc = cells.get((r, col_mean))
                    if not mc or mc.get("val") is None or str(mc.get("val")).strip() == "":
                        continue
                    # Skip Excel percentage-formatted cells (e.g. 0.00% stores 0.1234 for 12.34%; prevents 100x scaling false positives)
                    if mc.get("is_percentage_format"):
                        continue
                    mean_raw = str(mc.get("raw_v") if mc.get("raw_v") is not None else mc.get("val")).strip()
                    if mc.get("style_decimals") is not None:
                        dec_mean = int(mc["style_decimals"])
                        dec_src = "numfmt"
                    if col_sd is not None and (r, col_sd) in cells and cells[(r, col_sd)].get("val") is not None:
                        dc = cells[(r, col_sd)]
                        disp_raw = str(dc.get("raw_v") if dc.get("raw_v") is not None else dc.get("val")).strip()
                        disp_kind = "SD"
                        if dc.get("style_decimals") is not None:
                            dec_disp = int(dc["style_decimals"])
                    elif col_sem is not None and (r, col_sem) in cells and cells[(r, col_sem)].get("val") is not None:
                        dc = cells[(r, col_sem)]
                        disp_raw = str(dc.get("raw_v") if dc.get("raw_v") is not None else dc.get("val")).strip()
                        disp_kind = "SEM"
                        if dc.get("style_decimals") is not None:
                            dec_disp = int(dc["style_decimals"])

                if not mean_raw:
                    continue
                found.append(
                    {
                        "label": f"{sheet.get('file', '')}::{lbl}",
                        "mean": mean_raw,
                        "n": n_raw,
                        "dispersion": disp_raw or None,
                        "dispersion_kind": disp_kind,
                        "decimals_mean": dec_mean,
                        "decimals_dispersion": dec_disp,
                        "decimals_source": dec_src,
                    }
                )
            break
    return found


def _inspect_formula_cache(wb: dict[str, Any]) -> dict[str, Any]:
    formula_with_cache = 0
    formula_without_cache = 0
    for sh in wb.get("sheets") or []:
        for cell in (sh.get("cells") or {}).values():
            if cell.get("has_f"):
                if cell.get("raw_v") is not None and str(cell.get("raw_v")).strip() != "":
                    formula_with_cache += 1
                else:
                    formula_without_cache += 1
    return {
        "formula_with_cached_v": formula_with_cache,
        "formula_without_cached_v": formula_without_cache,
        "has_calc_chain": bool(wb.get("has_calc_chain")),
    }


def _safe_eval_granularity_row(inp: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one summary row with per-row exception isolation (strict int failures -> INPUT_ERROR)."""
    lbl = str(inp.get("label") or "")
    try:
        dec_m = inp.get("decimals_mean")
        dec_d = inp.get("decimals_dispersion")
        src_tag = str(inp.get("decimals_source") or ("explicit" if dec_m is not None else "literal"))
        return check_grim_grimmer_sprite(
            mean=inp["mean"],
            n=inp["n"],
            dispersion=inp.get("dispersion"),
            dispersion_kind=str(inp.get("dispersion_kind") or "SD"),
            decimals_mean=dec_m,
            decimals_dispersion=dec_d,
            items_per_scale=inp.get("items_per_scale") if inp.get("items_per_scale") not in (None, "") else 1,
            scale_min=inp.get("scale_min") if inp.get("scale_min") not in (None, "") else None,
            scale_max=inp.get("scale_max") if inp.get("scale_max") not in (None, "") else None,
            label=lbl,
            decimals_source=src_tag,
        )
    except Exception as exc:
        return {
            "label": lbl,
            "status": GRIM_STATUS_INPUT_ERROR,
            "decimals_source": str(inp.get("decimals_source") or "literal"),
            "epistemic_tier": "OBSERVED",
            "error_zh": str(exc),
            "grim": None,
            "grimmer": None,
            "sprite": None,
            "explanation": {
                "observation_zh": f"条目 {lbl or '未命名'} 输入校验未通过：{exc}",
                "mathematical_basis_zh": "因该行输入不符合精确整数样本量或数值格式要求，系统已隔离该行而不中断其余行核验。",
                "alternative_explanations_zh": ["请检查样本量 N 是否存在非整数、文本注释或导入格式错位。"],
                "summary_en": f"Status=INPUT_ERROR; isolated row validation error: {exc}",
            },
        }


def lint_source_path(
    target: Path | str,
    *,
    mask_personal_author: bool = False,
    include_duplicate_blocks: bool = True,
    post_correction_check: bool = False,
) -> dict[str, Any]:
    """Run 100% offline pre-submission lint on a local .xlsx/.csv/.tsv/.json file or directory."""
    path = Path(target).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Target file or directory does not exist: {path}")

    checked_utc = _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    xlsx_paths: list[Path] = []
    table_paths: list[Path] = []
    json_paths: list[Path] = []

    if path.is_dir():
        for child in sorted(path.iterdir()):
            if child.is_symlink() or not child.is_file():
                continue
            suf = child.suffix.lower()
            if suf == ".xlsx":
                xlsx_paths.append(child)
            elif suf in {".csv", ".tsv"}:
                table_paths.append(child)
            elif suf == ".json":
                json_paths.append(child)
    else:
        suf = path.suffix.lower()
        if suf == ".xlsx":
            xlsx_paths.append(path)
        elif suf in {".csv", ".tsv"}:
            table_paths.append(path)
        elif suf == ".json":
            json_paths.append(path)
        else:
            raise ValueError(f"Unsupported file type: {suf} (supported: .xlsx / .csv / .tsv / .json)")

    parsed_wbs: list[dict[str, Any]] = []
    wb_lint_items: list[dict[str, Any]] = []
    privacy_notices: list[str] = []
    granularity_inputs: list[dict[str, Any]] = []

    for xp in xlsx_paths:
        wb = parse_xlsx_file(xp, mask_personal_author=mask_personal_author)
        parsed_wbs.append(wb)
        fcache = _inspect_formula_cache(wb)
        creator = str(wb.get("creator") or "").strip()
        last_mod = str(wb.get("lastModifiedBy") or "").strip()
        pii_present = bool(creator or last_mod) and not mask_personal_author
        if pii_present:
            privacy_notices.append(
                f"{xp.name} docProps/core.xml contains creator/lastModifiedBy metadata; consider redacting before submission."
            )
        wb_lint_items.append(
            {
                "filename": xp.name,
                "sha256": wb["sha256"],
                "sheet_count": wb["sheet_count"],
                "numeric_cells": wb["numeric_cells"],
                "formula_cells": wb["formula_cells"],
                "error_cells": wb["error_cells_count"],
                "sheet_id_gaps": wb["sheet_id_gaps"],
                "formula_cache": fcache,
                "core_metadata_present": pii_present,
                "creator": creator,
                "epistemic_tier": "OBSERVED",
            }
        )
        for sh in wb.get("sheets") or []:
            granularity_inputs.extend(_extract_summary_rows_from_sheet(sh))

    alignment = auto_align_and_diff_workbooks(parsed_wbs) if parsed_wbs else None
    dup_scan = scan_duplicate_blocks(parsed_wbs) if (parsed_wbs and include_duplicate_blocks) else None

    for tp in table_paths:
        rows = parse_summary_table_text(tp.read_text(encoding="utf-8-sig", errors="replace"))
        for r in rows:
            r["label"] = f"{tp.name}::{r['label']}"
            granularity_inputs.append(r)

    for jp in json_paths:
        raw_obj = json.loads(jp.read_text(encoding="utf-8"))
        if isinstance(raw_obj, list):
            entries = raw_obj
        elif isinstance(raw_obj, dict):
            entries = (
                raw_obj.get("items")
                or raw_obj.get("records")
                or raw_obj.get("entries")
                or [raw_obj]
            )
        else:
            entries = []
        for idx, entry in enumerate(entries, start=1):
            if not isinstance(entry, dict) or entry.get("mean") is None or entry.get("n") is None:
                continue
            disp = entry.get("dispersion")
            dkind = str(entry.get("dispersion_kind") or "SD").upper()
            if disp is None and entry.get("sd") is not None:
                disp = entry.get("sd")
                dkind = "SD"
            elif disp is None and entry.get("sem") is not None:
                disp = entry.get("sem")
                dkind = "SEM"
            granularity_inputs.append(
                {
                    "label": str(entry.get("label") or f"{jp.name}#{idx}"),
                    "mean": entry["mean"],
                    "n": entry["n"],
                    "dispersion": disp,
                    "dispersion_kind": dkind,
                    "decimals_mean": entry.get("decimals_mean"),
                    "decimals_dispersion": entry.get("decimals_dispersion"),
                    "decimals_source": "explicit" if entry.get("decimals_mean") is not None else "literal",
                    "items_per_scale": entry.get("items_per_scale") if entry.get("items_per_scale") is not None else 1,
                    "scale_min": entry.get("scale_min"),
                    "scale_max": entry.get("scale_max"),
                }
            )

    granularity_results = [_safe_eval_granularity_row(inp) for inp in granularity_inputs]
    post_corr = (
        run_post_correction_check(parsed_wbs, granularity_checks=granularity_results)
        if post_correction_check
        else None
    )

    mismatch_cnt = sum(1 for r in granularity_results if r["status"] == GRIM_STATUS_MISMATCH)
    round_dep_cnt = sum(1 for r in granularity_results if r["status"] == GRIM_STATUS_ROUNDING_DEPENDENT)
    consistent_cnt = sum(1 for r in granularity_results if r["status"] == GRIM_STATUS_CONSISTENT)
    inconclusive_cnt = sum(
        1 for r in granularity_results if r["status"] in {GRIM_STATUS_INCONCLUSIVE_DOMAIN, GRIM_STATUS_INCONCLUSIVE_BUDGET}
    )
    input_err_cnt = sum(1 for r in granularity_results if r["status"] == GRIM_STATUS_INPUT_ERROR)
    diff_cells_cnt = int((alignment or {}).get("diff_cells_count") or 0)

    return {
        "schema_version": "openaudit.lint.v2",
        "offline_mode": True,
        "checked_at_utc": checked_utc,
        "target_name": path.name,
        "summary": {
            "workbook_count": len(wb_lint_items),
            "cross_sheet_diff_cells": diff_cells_cnt,
            "cross_sheet_exact_pairs": int((alignment or {}).get("cross_sheet_exact_pairs") or 0),
            "granularity_checked": len(granularity_results),
            "granularity_consistent": consistent_cnt,
            "granularity_rounding_dependent": round_dep_cnt,
            "granularity_mismatch": mismatch_cnt,
            "granularity_inconclusive": inconclusive_cnt,
            "granularity_input_errors": input_err_cnt,
            "duplicate_tier2_triage": int((dup_scan or {}).get("tier2_manual_triage_count") or 0),
            "duplicate_suppressed_benign": int((dup_scan or {}).get("suppressed_benign_count") or 0),
            "duplicate_info_cohort_replot": int((dup_scan or {}).get("info_shared_cohort_replot_count") or 0),
            "post_correction_verdict": (post_corr or {}).get("verdict"),
            "post_correction_blocking_issues": int((post_corr or {}).get("total_blocking_issues") or 0),
            "privacy_notice_count": len(privacy_notices),
        },
        "workbooks": wb_lint_items,
        "cross_sheet_alignment": {
            "exact_pairs": int((alignment or {}).get("cross_sheet_exact_pairs") or 0),
            "diff_pairs": int((alignment or {}).get("cross_sheet_diff_pairs") or 0),
            "diff_cells_count": diff_cells_cnt,
            "diff_cells_preview": list((alignment or {}).get("diff_cells") or [])[:40],
        }
        if alignment is not None
        else None,
        "duplicate_blocks": dup_scan,
        "post_correction_check": post_corr,
        "privacy_notices": privacy_notices,
        "granularity_checks": granularity_results,
        "alternative_explanations_zh": list(OOXML_ALTERNATIVE_EXPLANATIONS_ZH),
        "alternative_explanations_en": list(OOXML_ALTERNATIVE_EXPLANATIONS_EN),
    }


def render_lint_markdown(report: dict[str, Any], *, lang: str = "en") -> str:
    """Render structured openaudit lint JSON into readable English or Chinese pre-submission Markdown."""
    s = report.get("summary") or {}
    is_en = (lang or "en").strip().lower().startswith("en")
    lines: list[str] = []

    if is_en:
        lines.extend(
            [
                f"# TruthLens OpenAudit Pre-Submission Checkup (`{report.get('target_name', '')}`)",
                "",
                "- **Execution Mode**: 100% offline local check (Python stdlib only; zero network transmission)",
                f"- **Workbooks Scanned**: {s.get('workbook_count', 0)} | **Cross-Sheet Diff Cells**: {s.get('cross_sheet_diff_cells', 0)}",
                f"- **GRIM/GRIMMER/SPRITE Checked**: {s.get('granularity_checked', 0)} "
                f"(Consistent: {s.get('granularity_consistent', 0)}, "
                f"Rounding/Denominator Dependent: {s.get('granularity_rounding_dependent', 0)}, "
                f"Granularity Mismatch: {s.get('granularity_mismatch', 0)}, "
                f"Inconclusive: {s.get('granularity_inconclusive', 0)}, "
                f"Input Errors: {s.get('granularity_input_errors', 0)})",
                f"- **D3 Duplicate Block Scan**: Tier-2 Manual Triage={s.get('duplicate_tier2_triage', 0)} | "
                f"Suppressed Benign={s.get('duplicate_suppressed_benign', 0)} | "
                f"Info Shared Cohort Re-plot={s.get('duplicate_info_cohort_replot', 0)} (Tier-1 Auto-Alerts=0)",
            ]
        )
        if report.get("post_correction_check"):
            pc = report["post_correction_check"]
            lines.append(
                f"- **Post-Correction Gate**: `{pc['verdict']}` "
                f"(Blocking={pc['total_blocking_issues']}: formula_errors={pc['formula_errors_count']}, "
                f"cache_desyncs={pc['formula_cache_desync_count']}, hardcoded_breaks={pc['hardcoded_breaks_count']}, "
                f"summary_mismatches={pc['summary_arithmetic_mismatch_count']}, grim_mismatches={pc['granularity_mismatch_count']})"
            )
        lines.append("")
        if report.get("granularity_checks"):
            lines.extend(
                [
                    "## GRIM / GRIMMER / SPRITE Summary",
                    "| Label | Mean | SD/SEM | N | Precision | Status |",
                    "| --- | ---: | ---: | ---: | --- | --- |",
                ]
            )
            for item in report["granularity_checks"]:
                g = item.get("grim")
                gm = item.get("grimmer")
                mean_s = g["reported_mean"] if g else "-"
                n_s = str(g["n"]) if g else "-"
                disp_s = f"{gm['dispersion_kind']} {gm['reported_dispersion']}" if gm else "-"
                lines.append(
                    f"| {item.get('label') or '-'} | `{mean_s}` | `{disp_s}` | {n_s} | `{item.get('decimals_source', 'literal')}` | `{item['status']}` |"
                )
            lines.append("")
        lines.append("> **Epistemic Boundary**: Deterministic arithmetic and container observations only; verify all findings against primary laboratory records.")
        return "\n".join(lines) + "\n"

    status_zh = {
        GRIM_STATUS_CONSISTENT: "粒度与统计口径一致",
        GRIM_STATUS_ROUNDING_DEPENDENT: "受舍入或分母口径影响（边界相容）",
        GRIM_STATUS_MISMATCH: "检出整数粒度不相容（待核原始口径）",
        GRIM_STATUS_INCONCLUSIVE_DOMAIN: "样本域过宽（未穷举，保持中立）",
        GRIM_STATUS_INCONCLUSIVE_BUDGET: "候选组合超出预算（未穷举，保持中立）",
        GRIM_STATUS_INPUT_ERROR: "输入格式或整数校验未通过",
    }
    lines.extend(
        [
            f"# 真镜·开放核验（TruthLens OpenAudit）投稿前本地体检单（`{report.get('target_name', '')}`）",
            "",
            "- **运行模式**：本机 100% 离线执行（纯 Python 标准库，零外网传输）",
            f"- **工作簿扫描**：{s.get('workbook_count', 0)} 簿 · 跨表差异格 {s.get('cross_sheet_diff_cells', 0)} 格",
            f"- **统计粒度核验**：共 {s.get('granularity_checked', 0)} 项（一致 {s.get('granularity_consistent', 0)} · 口径边界相容 {s.get('granularity_rounding_dependent', 0)} · 待核不相容 {s.get('granularity_mismatch', 0)} · 域/预算待核 {s.get('granularity_inconclusive', 0)} · 输入异常隔离 {s.get('granularity_input_errors', 0)}）",
            f"- **D3 表格重复块分诊**：Tier-2 人工分诊 {s.get('duplicate_tier2_triage', 0)} 项 · 自动抑制良性复用 {s.get('duplicate_suppressed_benign', 0)} 项 · 跨图共享队列信息提示 {s.get('duplicate_info_cohort_replot', 0)} 项",
        ]
    )
    if report.get("post_correction_check"):
        pc = report["post_correction_check"]
        v_zh = "通过（可进入勘误发布）" if pc["total_blocking_issues"] == 0 else f"待修正（检出 {pc['total_blocking_issues']} 项阻断问题）"
        lines.append(
            f"- **返修/勘误终检结论**：{v_zh}（公式错误 {pc['formula_errors_count']} · 缓存失步 {pc['formula_cache_desync_count']} · 硬编码打断 {pc['hardcoded_breaks_count']} · 汇总算术失配 {pc['summary_arithmetic_mismatch_count']}）"
        )
    lines.append("")
    if report.get("granularity_checks"):
        lines.extend(
            [
                "## 统计粒度核验明细",
                "| 指标名称 | 均值 | SD/SEM | N | 状态 |",
                "| --- | ---: | ---: | ---: | --- |",
            ]
        )
        for item in report["granularity_checks"]:
            g = item.get("grim")
            gm = item.get("grimmer")
            mean_s = g["reported_mean"] if g else "-"
            n_s = str(g["n"]) if g else "-"
            disp_s = f"{gm['dispersion_kind']} {gm['reported_dispersion']}" if gm else "-"
            lines.append(
                f"| {item.get('label') or '-'} | `{mean_s}` | `{disp_s}` | {n_s} | {status_zh.get(item['status'], '状态待核')} |"
            )
        lines.append("")
    lines.append("## 客观认知边界")
    for note in report.get("alternative_explanations_zh") or []:
        lines.append(f"- {note}")
    return "\n".join(lines) + "\n"
