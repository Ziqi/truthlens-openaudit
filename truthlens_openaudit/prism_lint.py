# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Read-only in-memory GraphPad Prism (`.pzfx` XML & `.prism` ZIP/JSON/CSV) auditor (`prism_lint`).

Pure Python >= 3.10 standard library only. Zero disk extraction, bounded ZIP/XML safety:
  1. Legacy `.pzfx` XML projects (Prism <= 8): anti-XXE `safe_parse_xml_bytes`, extracts
     `<Table>` / `<YColumn>` / `<Subcolumn>` / `<d Excluded="1">` masked points, asymmetric
     group exclusion rates, and `<Analysis>` nonlinear-regression fixed parameter constraints
     (e.g., locked `Top = 1.0` or `Bottom = 0.0`).
  2. Modern `.prism` ZIP containers (Prism 9 / 10): streaming `_safe_zip_read` with 64 MiB &
     100:1 Zip-bomb guards, parses `document.json`, `analyses/*.json`, and `data/sets/*.csv`
     (including `*`-marked or `excludedCells` masked values) entirely in memory.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    _safe_zip_read,
    mask_person_name,
    safe_parse_xml_bytes,
    sha256_bytes,
    validate_ooxml_zip_safety,
)

PRISM_STATUS_CLEAN = "CLEAN_NO_EXCLUSIONS_OR_CONSTRAINTS"
PRISM_STATUS_OBSERVED = "OBSERVED_EXCLUSIONS_OR_CONSTRAINTS"

PRISM_ALT_EXPLANATIONS_EN: tuple[str, ...] = (
    "Data points marked Excluded in GraphPad Prism frequently reflect pre-specified outlier rules (e.g., ROUT or Grubbs test) or documented technical recording artifacts.",
    "Fixing Top = 1.0 or Bottom = 0.0 in nonlinear regression (e.g., Boltzmann or Hill dose-response fits) is standard biophysical practice when responses are normalized to [0, 1], though residual sums of squares (SS) and R^2 can differ substantially from unconstrained fits.",
    "Container version strings and timestamps reflect the last save environment and never alone imply unannounced post-hoc alteration.",
)


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _is_truthy_attr(val: str | None) -> bool:
    return str(val or "").strip().lower() in {"1", "true", "yes", "excluded", "constant", "fixed"}


def _parse_float_safe(txt: str | None) -> float | None:
    s = str(txt or "").strip().rstrip("*")
    if not s:
        return None
    try:
        v = float(s)
        return v if v == v and abs(v) != float("inf") else None
    except ValueError:
        return None


def _audit_pzfx_xml_bytes(raw_bytes: bytes, *, filename: str = "", mask_author: bool = False) -> dict[str, Any]:
    if len(raw_bytes) > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("Prism .pzfx XML exceeds 32 MiB upload limit")
    root = safe_parse_xml_bytes(raw_bytes, member_name=filename or "project.pzfx")
    rtag = _local_tag(root.tag)
    if rtag not in {"GraphPadPrismFile", "PrismFile"}:
        raise SourceSecurityError(f"Unexpected root XML element <{rtag}> for GraphPad Prism .pzfx")

    prism_xml_version = str(root.attrib.get("PrismXMLVersion") or "")
    created_version = ""
    author_name = ""

    for elem in root.iter():
        lt = _local_tag(elem.tag)
        if lt == "OriginalVersion" and not created_version:
            created_version = str(elem.attrib.get("Version") or elem.attrib.get("ProgramVersion") or "").strip()
        elif lt in {"Author", "UserName"} and elem.text and not author_name:
            raw_auth = elem.text.strip()
            author_name = mask_person_name(raw_auth) if mask_author else raw_auth

    tables_summary: list[dict[str, Any]] = []
    excluded_cells: list[dict[str, Any]] = []
    constraints: list[dict[str, Any]] = []
    total_numeric = 0
    total_excluded = 0

    for tbl_idx, tbl in enumerate(e for e in root if _local_tag(e.tag) in {"Table", "HugeTable"}):
        title_el = next((c for c in tbl if _local_tag(c.tag) == "Title"), None)
        tbl_title = (title_el.text.strip() if (title_el is not None and title_el.text) else f"Table_{tbl_idx + 1}")
        y_cols = [c for c in tbl if _local_tag(c.tag) in {"YColumn", "Column"}]
        col_excl_ratios: list[float] = []
        tbl_num = 0
        tbl_excl = 0

        for col_idx, ycol in enumerate(y_cols, 1):
            ct_el = next((c for c in ycol if _local_tag(c.tag) == "Title"), None)
            col_title = (ct_el.text.strip() if (ct_el is not None and ct_el.text) else f"Y{col_idx}")
            subcols = [sc for sc in ycol if _local_tag(sc.tag) == "Subcolumn"]
            col_num = 0
            col_ex = 0
            for sub_idx, sc in enumerate(subcols, 1):
                d_nodes = [d for d in sc if _local_tag(d.tag) == "d"]
                for row_idx, d_el in enumerate(d_nodes, 1):
                    fv = _parse_float_safe(d_el.text)
                    is_excl = _is_truthy_attr(d_el.attrib.get("Excluded"))
                    if fv is not None:
                        col_num += 1
                        tbl_num += 1
                        total_numeric += 1
                        if is_excl:
                            col_ex += 1
                            tbl_excl += 1
                            total_excluded += 1
                            excluded_cells.append(
                                {
                                    "table": tbl_title,
                                    "column": col_title,
                                    "subcolumn": sub_idx,
                                    "row": row_idx,
                                    "has_numeric_value": True,
                                }
                            )
            if col_num >= 3:
                col_excl_ratios.append(col_ex / max(1, col_num))

        asym_spread = (max(col_excl_ratios) - min(col_excl_ratios)) if len(col_excl_ratios) >= 2 else 0.0
        tables_summary.append(
            {
                "table": tbl_title,
                "y_columns": len(y_cols),
                "numeric_values": tbl_num,
                "excluded_points": tbl_excl,
                "max_column_exclusion_asymmetry": round(asym_spread, 6),
            }
        )

    # Scan Analysis / Regression blocks only (explicitly excluding <Info><Constant> project metadata)
    analysis_containers = {"Analysis", "Analyses", "NonlinearRegression", "Regression", "Model"}
    seen_constraint_ids: set[int] = set()
    for container in root.iter():
        if _local_tag(container.tag) not in analysis_containers:
            continue
        for elem in container.iter():
            if id(elem) in seen_constraint_ids:
                continue
            lt = _local_tag(elem.tag)
            if lt in {"Constraint", "ParameterConstraint", "Constant"}:
                seen_constraint_ids.add(id(elem))
                pname = str(
                    elem.attrib.get("Name")
                    or elem.attrib.get("Parameter")
                    or elem.findtext("Name")
                    or elem.findtext("Parameter")
                    or ""
                ).strip()
                ctype = str(
                    elem.attrib.get("Type")
                    or elem.attrib.get("ConstraintType")
                    or elem.findtext("Type")
                    or ("Constant" if lt == "Constant" else "")
                ).strip()
                cval = str(
                    elem.attrib.get("Value")
                    or elem.findtext("Value")
                    or (elem.text.strip() if elem.text and not list(elem) else "")
                ).strip()
                if pname and (
                    ctype.lower() in {"constant", "fixed", "mustbehigher", "mustbelower", "mustbebetween"}
                    or _is_truthy_attr(elem.attrib.get("Fixed"))
                    or _is_truthy_attr(elem.attrib.get("Locked"))
                ):
                    constraints.append(
                        {
                            "parameter": pname,
                            "constraint_type": ctype or "Constant",
                            "value": cval,
                        }
                    )

    status = PRISM_STATUS_OBSERVED if (total_excluded > 0 or len(constraints) > 0) else PRISM_STATUS_CLEAN
    return {
        "format": "pzfx_xml",
        "filename": filename,
        "sha256": sha256_bytes(raw_bytes),
        "status": status,
        "metadata": {
            "prism_xml_version": prism_xml_version,
            "program_version": created_version,
            "author": author_name,
        },
        "summary": {
            "tables_count": len(tables_summary),
            "numeric_values_total": total_numeric,
            "excluded_points_total": total_excluded,
            "fit_constraints_total": len(constraints),
        },
        "tables": tables_summary,
        "excluded_points_preview": excluded_cells[:100],
        "fit_constraints": constraints[:100],
        "observed_facts": (
            f"Parsed .pzfx XML ({len(tables_summary)} tables, {total_numeric} numeric cells): "
            f"observed {total_excluded} Excluded points and {len(constraints)} regression parameter constraints."
        ),
        "mathematical_tests": (
            f"Evaluated per-column exclusion ratios across all columns with n>=3; "
            f"max inter-column exclusion asymmetry = {max((t['max_column_exclusion_asymmetry'] for t in tables_summary), default=0.0):.4f}."
        ),
        "alternative_explanations": list(PRISM_ALT_EXPLANATIONS_EN),
    }


def _audit_modern_prism_zip_bytes(raw_bytes: bytes, *, filename: str = "", mask_author: bool = False) -> dict[str, Any]:
    validate_ooxml_zip_safety(raw_bytes)
    budget: dict[str, int] = {"total_bytes": 0}

    tables_summary: list[dict[str, Any]] = []
    excluded_cells: list[dict[str, Any]] = []
    constraints: list[dict[str, Any]] = []
    total_numeric = 0
    total_excluded = 0
    prism_version = ""
    author_name = ""

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise SourceSecurityError("Duplicate ZIP member names detected in .prism archive")

        # 1. Inspect document.json if present
        doc_json: dict[str, Any] = {}
        for cand in [n for n in names if n.endswith("document.json")]:
            raw_doc = _safe_zip_read(zf, cand, budget=budget)
            try:
                parsed = json.loads(raw_doc.decode("utf-8"))
                if isinstance(parsed, dict):
                    doc_json = parsed
                    break
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SourceSecurityError(f"Malformed JSON in {cand}: {exc}") from exc

        if doc_json:
            prism_version = str(
                doc_json.get("version")
                or (doc_json.get("createdBy") or {}).get("version", "")
                if isinstance(doc_json.get("createdBy"), dict)
                else doc_json.get("prismVersion", "")
            )
            raw_auth = str(doc_json.get("author") or "")
            author_name = mask_person_name(raw_auth) if (mask_author and raw_auth) else raw_auth

        # 2. Parse CSV data sets (`data/sets/*.csv` or `*.csv`)
        csv_members = sorted(n for n in names if n.lower().endswith(".csv"))
        for csv_name in csv_members:
            csv_raw = _safe_zip_read(zf, csv_name, budget=budget).decode("utf-8-sig", errors="replace")
            reader = csv.reader(io.StringIO(csv_raw))
            rows = list(reader)
            if not rows:
                continue
            headers = rows[0]
            data_rows = rows[1:]
            tbl_num = 0
            tbl_excl = 0
            col_counts = [0] * len(headers)
            col_excls = [0] * len(headers)
            tbl_label = Path(csv_name).stem

            for r_idx, row in enumerate(data_rows, 1):
                for c_idx, cell_txt in enumerate(row):
                    s = cell_txt.strip()
                    if not s:
                        continue
                    fv = _parse_float_safe(s)
                    is_star_excl = s.endswith("*") and (fv is not None)
                    if fv is not None:
                        tbl_num += 1
                        total_numeric += 1
                        if c_idx < len(col_counts):
                            col_counts[c_idx] += 1
                    if is_star_excl:
                        tbl_excl += 1
                        total_excluded += 1
                        if c_idx < len(col_excls):
                            col_excls[c_idx] += 1
                        excluded_cells.append(
                            {
                                "table": tbl_label,
                                "column": headers[c_idx] if c_idx < len(headers) else f"C{c_idx + 1}",
                                "subcolumn": 1,
                                "row": r_idx,
                                "has_numeric_value": fv is not None,
                            }
                        )
            ratios = [ex / cnt for cnt, ex in zip(col_counts, col_excls, strict=False) if cnt >= 3]
            asym = (max(ratios) - min(ratios)) if len(ratios) >= 2 else 0.0
            tables_summary.append(
                {
                    "table": tbl_label,
                    "y_columns": len(headers),
                    "numeric_values": tbl_num,
                    "excluded_points": tbl_excl,
                    "max_column_exclusion_asymmetry": round(asym, 6),
                }
            )

        # 3. Parse table/sheet JSON masks & analysis constraint JSON files
        json_members = sorted(n for n in names if n.lower().endswith(".json") and not n.endswith("document.json"))
        for jm in json_members:
            jraw = _safe_zip_read(zf, jm, budget=budget)
            try:
                jobj = json.loads(jraw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SourceSecurityError(f"Malformed JSON in {jm}: {exc}") from exc
            if not isinstance(jobj, dict):
                continue

            # Explicit excludedCells list in Prism 9/10 sheet JSON
            ex_list = jobj.get("excludedCells") or jobj.get("excluded")
            if isinstance(ex_list, list):
                tname = str(jobj.get("title") or Path(jm).stem)
                for entry in ex_list:
                    if isinstance(entry, dict):
                        total_excluded += 1
                        excluded_cells.append(
                            {
                                "table": tname,
                                "column": str(entry.get("column") or entry.get("dataSet") or "col"),
                                "subcolumn": int(entry.get("subcolumn") or 1),
                                "row": int(entry.get("row") or 0),
                                "has_numeric_value": True,
                            }
                        )

            # Analysis parameter constraints
            raw_cons = jobj.get("constraints") or (jobj.get("parameters") if "equation" in jobj else None)
            if isinstance(raw_cons, list):
                for citem in raw_cons:
                    if not isinstance(citem, dict):
                        continue
                    pname = str(citem.get("parameter") or citem.get("name") or "").strip()
                    ctype = str(citem.get("type") or citem.get("constraintType") or "").strip()
                    cval = citem.get("value", citem.get("constantValue", ""))
                    if pname and ctype and ctype.lower() not in {"none", "no constraint", "unconstrained"}:
                        constraints.append(
                            {
                                "parameter": pname,
                                "constraint_type": ctype,
                                "value": str(cval),
                            }
                        )
            elif isinstance(raw_cons, dict):
                for pname, cspec in raw_cons.items():
                    if isinstance(cspec, dict):
                        ctype = str(cspec.get("type") or cspec.get("mode") or "").strip()
                        if ctype and ctype.lower() not in {"none", "unconstrained"}:
                            constraints.append(
                                {
                                    "parameter": str(pname),
                                    "constraint_type": ctype,
                                    "value": str(cspec.get("value", "")),
                                }
                            )

        # 4. Hybrid fallback if archive embeds a legacy .pzfx/.xml sheet
        if not tables_summary and not constraints:
            xml_cands = [n for n in names if n.lower().endswith((".pzfx", ".xml"))]
            if xml_cands:
                xbytes = _safe_zip_read(zf, xml_cands[0], budget=budget)
                sub = _audit_pzfx_xml_bytes(xbytes, filename=filename, mask_author=mask_author)
                sub["format"] = "prism_zip_embedded_xml"
                sub["sha256"] = sha256_bytes(raw_bytes)
                return sub

        if not doc_json and not csv_members and not json_members:
            raise SourceSecurityError("Archive does not contain recognizable GraphPad .prism JSON/CSV structures")

    status = PRISM_STATUS_OBSERVED if (total_excluded > 0 or len(constraints) > 0) else PRISM_STATUS_CLEAN
    return {
        "format": "prism_zip",
        "filename": filename,
        "sha256": sha256_bytes(raw_bytes),
        "status": status,
        "metadata": {
            "prism_xml_version": "",
            "program_version": prism_version,
            "author": author_name,
        },
        "summary": {
            "tables_count": len(tables_summary),
            "numeric_values_total": total_numeric,
            "excluded_points_total": total_excluded,
            "fit_constraints_total": len(constraints),
        },
        "tables": tables_summary,
        "excluded_points_preview": excluded_cells[:100],
        "fit_constraints": constraints[:100],
        "observed_facts": (
            f"Parsed Prism 9/10 .prism container ({len(tables_summary)} data tables, {total_numeric} numeric cells): "
            f"observed {total_excluded} Excluded points and {len(constraints)} regression parameter constraints."
        ),
        "mathematical_tests": (
            f"Evaluated in-memory CSV/JSON exclusion markers and nonlinear-regression parameter constraint specs; "
            f"max inter-column exclusion asymmetry = {max((t['max_column_exclusion_asymmetry'] for t in tables_summary), default=0.0):.4f}."
        ),
        "alternative_explanations": list(PRISM_ALT_EXPLANATIONS_EN),
    }


def audit_prism_bytes(raw_bytes: bytes, *, filename: str = "", mask_author: bool = False) -> dict[str, Any]:
    """Audit either a legacy XML `.pzfx` or a modern ZIP-based `.prism` project in memory."""
    if not raw_bytes:
        raise SourceSecurityError("Empty Prism file")
    if raw_bytes.startswith(b"PK\x03\x04") or filename.lower().endswith(".prism"):
        if raw_bytes.startswith(b"PK\x03\x04"):
            return _audit_modern_prism_zip_bytes(raw_bytes, filename=filename, mask_author=mask_author)
    return _audit_pzfx_xml_bytes(raw_bytes, filename=filename, mask_author=mask_author)


def audit_prism_file(path: str | Path, *, mask_author: bool = False) -> dict[str, Any]:
    p = Path(path)
    if p.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError("Prism file exceeds 32 MiB upload limit")
    return audit_prism_bytes(p.read_bytes(), filename=p.name, mask_author=mask_author)
