# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Unified pre-submission safety-belt preflight engine (`openaudit preflight`, v0.6.0).

Pure Python >= 3.10 standard library (`0` third-party runtime dependencies, `0` outbound network sockets).
Recursively or single-file audits research manuscripts and supplementary data directories across
`.xlsx`, `.csv`, `.tsv`, `JATS .xml/.jats`, `.html/.htm`, `.md`, `.tex`, and `.txt`, chaining:
  1. 8-stream PRNG placeholder sequence screening (`rng-verify`) with automatic exemptions for
     orthogonal 2D `Plot Jitter` (`geom_jitter` / `stripplot`) and disclosed Monte Carlo / synthetic
     simulation tables (`simulation`, `simulated`, `Monte Carlo`, `synthetic`, `random seed`);
  2. OOXML `.xlsx` formula-cache desynchronization, summary-row arithmetic, residual spreadsheet error
     tokens (`#DIV/0!`, `#REF!`, `#VALUE!`, `#NAME?`, `#N/A`, `#NUM!`, `#NULL!`), and ECMA-376 bounds;
  3. Inline statistical test triplets (`t / F / chi2 / Q / r / z -> p` with `B6` upward monotonicity
     guard), discrete `GRIM / GRIMMER`, responder `k/N (%)` & Clopper-Pearson 95% CI, dual-denominator
     `N-1 / N`, and `SEM CR/AVE` closed-interval checks.

Exit-code contract:
  - `0` (`PREFLIGHT_PASS`): all checked items are `CONSISTENT` or `BENIGN_EXEMPT`;
  - `1` (`PREFLIGHT_DISCREPANCY_FOUND`): one or more high-certainty `DISCREPANCY` items found;
  - `2` (`INPUT_ERROR`): invalid path, symlink/traversal rejection, XXE/ZIP-bomb block, or malformed file;
  - `3` (`ENGINE_LIMIT`): file-count or cumulative-byte safety budget exceeded.
"""

from __future__ import annotations

import csv
import datetime as _dt
import html as _html
import io
import os
import re
import shlex
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from truthlens_openaudit.clinical_verify import (
    check_percentage_lattice,
    is_continuous_percentage_measure,
    is_derived_or_imputed_percentage_endpoint,
    solve_clopper_pearson_candidates,
)
from truthlens_openaudit.grim import (
    EngineLimitError,
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_POPULATION_SD_ONLY,
    GRIM_STATUS_RANGE_INFEASIBLE,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    GRIM_STATUS_UNINFORMATIVE,
    _split_combined_mean_disp,
    check_grim_grimmer_sprite,
)
from truthlens_openaudit.lint import _normalize_xlsx_numeric_cell
from truthlens_openaudit.observatory_v4 import (
    BENIGN_GUARD_ADJUSTED_P,
    BENIGN_GUARD_AVG_AT_R,
    BENIGN_GUARD_CONTINUOUS_PCT,
    BENIGN_GUARD_DUAL_DENOMINATOR,
    BENIGN_GUARD_DUAL_ROUNDING,
    BENIGN_GUARD_NON_ARITHMETIC_CTX,
    BENIGN_GUARD_PLOT_JITTER,
    VERDICT_BENIGN_EXEMPT,
    VERDICT_CONSISTENT,
    _two_step_rounding_matches,
    classify_record_with_benign_guards,
    has_non_arithmetic_estimator_context,
    has_stat_df_notation_exemption,
)
from truthlens_openaudit.ooxml import (
    SourceSecurityError,
    parse_xlsx_bytes,
    sha256_bytes,
)
from truthlens_openaudit.post_correction import run_post_correction_check
from truthlens_openaudit.rng_verify import (
    DEFAULT_FWER_THRESHOLD,
    DEFAULT_MAX_OFFSET,
    DEFAULT_SEEDS,
    RNG_STATUS_AFFINE_MATCH,
    RNG_STATUS_EXACT_MATCH,
    RNG_STATUS_PLOT_JITTER_EXEMPT,
    RNG_STATUS_SIMULATION_EXEMPT,
    _SIMULATION_CONTEXT_RE,
    verify_numeric_series_prng,
    verify_rng_file,
)
from truthlens_openaudit.sem_verify import (
    SEM_STATUS_ALT_FORMULA,
    SEM_STATUS_CONSISTENT,
    SEM_STATUS_DISCREPANCY,
    SEM_STATUS_EXEMPT_UNSTANDARDIZED,
    SEM_STATUS_ROUNDING_DEPENDENT,
    scan_sem_grid,
)
from truthlens_openaudit.stat_verify import (
    STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE,
    STAT_STATUS_CONSISTENT,
    STAT_STATUS_MISMATCH,
    STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED,
    STAT_STATUS_ROUNDING_DEPENDENT,
    _INLINE_STAT_RE,
    _ONE_TAILED_CONTEXT_RE,
    verify_stat_triplet,
)

PREFLIGHT_SCHEMA = "truthlens-openaudit-preflight-receipt/v0.6.0"
PREFLIGHT_RECEIPT_MARKER = "<!-- openaudit-preflight-receipt/v0.6.0 -->"
PREFLIGHT_STATUS_PASS = "PREFLIGHT_PASS"  # nosec B105
PREFLIGHT_STATUS_DISCREPANCY = "PREFLIGHT_DISCREPANCY_FOUND"

PREFLIGHT_EXTENSIONS: frozenset[str] = frozenset(
    {".xlsx", ".csv", ".tsv", ".xml", ".jats", ".html", ".htm", ".md", ".tex", ".txt"}
)
IGNORED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        "build",
        "dist",
        ".eggs",
    }
)

DEFAULT_MAX_FILES = 500
MAX_FILES_HARD_CAP = 5_000
DEFAULT_MAX_FILE_BYTES = 16 * 1024 * 1024       # 16 MiB per file
DEFAULT_MAX_TOTAL_BYTES = 64 * 1024 * 1024      # 64 MiB cumulative directory scan cap

_XXE_ENTITY_RE = re.compile(r"<!ENTITY\b", flags=re.IGNORECASE)
_CONT_PHYS_UNIT_RE = re.compile(
    r"\b(?:mg/dl|mmol/l|mmhg|kg/m|ml/min|ng/ml|pg/ml|iu/l|seconds|minutes|hours|months|years)\b",
    flags=re.IGNORECASE,
)
_EXPLICIT_KN_PCT_RE = re.compile(r"^(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)$")
_STRICT_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_BENCHMARK_CTX_RE = re.compile(
    r"\b(?:pass@1|avg@\d*|swe-bench|humaneval|mmlu|gsm8k|benchmark|seeds?|eval)\b",
    flags=re.IGNORECASE,
)
_ATTRITION_CTX_RE = re.compile(
    r"\b(?:dropouts?|attrition|missing|evaluable|excluded|lost\s+to\s+follow)\b",
    flags=re.IGNORECASE,
)
_STRICT_PLOT_X_HDR_RE = re.compile(
    r"^(?:group\d*[_\s-]*x|plot[_\s-]*x|jitter[_\s-]*x|cat[_\s-]*x|x[_\s-]*jitter|x[_\s-]*(?:pos|coord))$",
    flags=re.IGNORECASE,
)


_MACOS_SYSTEM_ROOT_ALIASES: frozenset[str] = frozenset({"/tmp", "/var", "/etc"})  # nosec B108
_GENERIC_PROSE_FILE_STEMS: frozenset[str] = frozenset(
    {
        "data",
        "results",
        "result",
        "table",
        "tables",
        "study",
        "paper",
        "manuscript",
        "supplement",
        "supplementary",
        "supp",
        "source",
        "dataset",
        "datasets",
        "values",
        "output",
        "outputs",
        "summary",
        "metrics",
        "notes",
        "figure",
        "figures",
        "model",
        "models",
        "cohort",
        "sample",
        "samples",
        "trial",
        "trials",
        "sheet",
        "sheets",
        "input",
        "inputs",
        "test",
        "tests",
        "analysis",
        "report",
        "main",
        "index",
        "readme",
    }
)


def _reject_ancestor_symlinks(path_obj: Path, *, role: str) -> None:
    """Reject any symlink along `path_obj` or its ancestor chain (exempting macOS /tmp, /var, /etc root aliases)."""
    full = path_obj if path_obj.is_absolute() else (Path(os.getcwd()) / path_obj)
    parts = full.parts
    if not parts:
        return
    acc = Path(parts[0])
    for part in parts[1:]:
        acc = acc / part
        if acc.as_posix() in _MACOS_SYSTEM_ROOT_ALIASES:
            continue
        if acc.is_symlink():
            raise SourceSecurityError(
                f"Symlink component rejected in {role} path (anti-escape guard): {acc.name}"
            )


def _is_safe_overwritable_receipt_file(p: Path) -> bool:
    """Allow overwriting only 0-byte empty files (e.g. $GITHUB_STEP_SUMMARY) or prior OpenAudit receipts."""
    st = p.stat()
    if st.st_size == 0:
        return True
    head = p.read_bytes()[:1024]
    if _is_previous_preflight_receipt(p.suffix.lower(), head):
        return True
    head_txt = head.decode("utf-8", errors="ignore")
    return (
        "truthlens-openaudit-preflight-receipt/" in head_txt
        or '"id": "openaudit_preflight"' in head_txt
    )


def validate_safe_output_path(out_path: str | Path) -> Path:
    """Validate an output receipt path against NUL injection, ancestor symlink escape, and non-receipt overwrite."""
    raw_s = str(out_path)
    if "\x00" in raw_s or not raw_s.strip():
        raise SourceSecurityError("Invalid output file path")
    p = Path(raw_s).expanduser()
    _reject_ancestor_symlinks(p, role="output")
    if p.exists():
        if p.is_dir():
            raise SourceSecurityError(f"Output receipt path points to an existing directory: {p}")
        if not _is_safe_overwritable_receipt_file(p):
            raise SourceSecurityError(
                f"Refusing to overwrite existing non-receipt file: {p.name}"
            )
    return p


def _collect_preflight_files(
    targets: Sequence[str | Path],
    *,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
    excluded_resolved_paths: set[Path],
) -> tuple[list[tuple[Path, str, bytes]], list[dict[str, Any]]]:
    """Safely enumerate regular target files across single-file and recursive directory inputs."""
    if not targets:
        raise ValueError("Provide at least one file or directory path for preflight inspection")
    if max_files < 1 or max_files > MAX_FILES_HARD_CAP:
        raise ValueError(f"max_files must lie in [1, {MAX_FILES_HARD_CAP}]")
    if max_file_bytes < 1024 or max_total_bytes < max_file_bytes:
        raise ValueError("Invalid byte safety limits for preflight scan")

    raw_discovered: list[tuple[Path, Path, str, bytes]] = []
    skipped: list[dict[str, Any]] = []
    seen_resolved: set[Path] = set()
    cumulative_bytes = 0

    for raw_t in targets:
        t_str = str(raw_t)
        if "\x00" in t_str or not t_str.strip():
            raise SourceSecurityError("Invalid NUL or empty target path")
        tp = Path(t_str).expanduser()
        _reject_ancestor_symlinks(tp, role="target")
        if not tp.exists():
            raise FileNotFoundError(f"Preflight target does not exist: {tp}")

        if tp.is_file():
            res_p = tp.resolve(strict=True)
            if res_p in excluded_resolved_paths or res_p in seen_resolved:
                continue
            suf = tp.suffix.lower()
            if suf not in PREFLIGHT_EXTENSIONS:
                raise SourceSecurityError(
                    f"Unsupported preflight file extension {suf!r} for {tp.name}; "
                    f"supported: {', '.join(sorted(PREFLIGHT_EXTENSIONS))}"
                )
            sz = tp.stat().st_size
            if sz > max_file_bytes:
                raise SourceSecurityError(
                    f"File {tp.name} ({sz} B) exceeds max_file_bytes ({max_file_bytes} B)"
                )
            if len(raw_discovered) + 1 > max_files:
                raise EngineLimitError(f"Preflight file count exceeds safety budget ({max_files} files)")
            if cumulative_bytes + sz > max_total_bytes:
                raise EngineLimitError(
                    f"Preflight cumulative bytes exceed safety budget ({max_total_bytes} B)"
                )
            data = tp.read_bytes()
            if _is_previous_preflight_receipt(suf, data):
                skipped.append({"path": tp.name, "reason": "previous_preflight_receipt"})
                continue
            seen_resolved.add(res_p)
            cumulative_bytes += len(data)
            raw_discovered.append((tp, res_p, tp.name, data))

        elif tp.is_dir():
            canon_root = tp.resolve(strict=True)
            for dirpath, dirnames, filenames in os.walk(tp, topdown=True, followlinks=False):
                dp_obj = Path(dirpath)
                kept_dirs: list[str] = []
                for d in sorted(dirnames):
                    if d in IGNORED_DIR_NAMES or d.startswith("."):
                        continue
                    child_dir = dp_obj / d
                    if child_dir.is_symlink():
                        raise SourceSecurityError(
                            f"Symlink directory inside preflight tree rejected (anti-escape guard): "
                            f"{child_dir.relative_to(tp).as_posix()}"
                        )
                    res_dir = child_dir.resolve(strict=True)
                    if not res_dir.is_relative_to(canon_root):
                        raise SourceSecurityError(
                            f"Directory traversal outside preflight root rejected: {d}"
                        )
                    kept_dirs.append(d)
                dirnames[:] = kept_dirs

                for fn in sorted(filenames):
                    if fn.startswith("."):
                        continue
                    fp = dp_obj / fn
                    rel_posix = fp.relative_to(tp).as_posix()
                    if fp.is_symlink():
                        raise SourceSecurityError(
                            f"Symlink file inside preflight tree rejected (anti-escape guard): {rel_posix}"
                        )
                    res_fp = fp.resolve(strict=True)
                    if not res_fp.is_relative_to(canon_root):
                        raise SourceSecurityError(
                            f"File path escape outside preflight root rejected: {rel_posix}"
                        )
                    if res_fp in excluded_resolved_paths or res_fp in seen_resolved:
                        continue
                    suf = fp.suffix.lower()
                    if suf not in PREFLIGHT_EXTENSIONS:
                        continue
                    st = fp.stat()
                    if not fp.is_file():
                        continue
                    if st.st_size > max_file_bytes:
                        skipped.append(
                            {
                                "path": rel_posix,
                                "size_bytes": st.st_size,
                                "reason": "exceeds_max_file_bytes",
                            }
                        )
                        continue
                    if len(raw_discovered) + 1 > max_files:
                        raise EngineLimitError(
                            f"Preflight file count exceeds safety budget ({max_files} files)"
                        )
                    if cumulative_bytes + st.st_size > max_total_bytes:
                        raise EngineLimitError(
                            f"Preflight cumulative bytes exceed safety budget ({max_total_bytes} B)"
                        )
                    data = fp.read_bytes()
                    if _is_previous_preflight_receipt(suf, data):
                        skipped.append({"path": rel_posix, "reason": "previous_preflight_receipt"})
                        continue
                    seen_resolved.add(res_fp)
                    cumulative_bytes += len(data)
                    raw_discovered.append((fp, res_fp, rel_posix, data))
        else:
            raise SourceSecurityError(f"Unsupported special filesystem entry: {tp}")

    # PREFLIGHT-BUG-05: Disambiguate colliding rel_label across multi-target invocations (e.g. exp_a/data.csv vs exp_b/data.csv)
    label_counts: dict[str, int] = {}
    for _fp, _res_p, lbl, _data in raw_discovered:
        label_counts[lbl] = label_counts.get(lbl, 0) + 1

    if any(cnt > 1 for cnt in label_counts.values()):
        common_root = Path(os.path.commonpath([str(rp) for (_fp, rp, _lbl, _d) in raw_discovered]))
        if common_root.is_file():
            common_root = common_root.parent
        discovered = [
            (
                fp,
                (res_p.relative_to(common_root).as_posix() if label_counts[lbl] > 1 else lbl),
                data,
            )
            for (fp, res_p, lbl, data) in raw_discovered
        ]
    else:
        discovered = [(fp, lbl, data) for (fp, _res_p, lbl, data) in raw_discovered]

    return discovered, skipped


def _is_previous_preflight_receipt(suffix: str, raw_bytes: bytes) -> bool:
    if suffix not in {".md", ".txt"}:
        return False
    head = raw_bytes[:512].decode("utf-8", errors="ignore")
    return PREFLIGHT_RECEIPT_MARKER in head or "truthlens-openaudit-preflight-receipt/" in head


def _strip_tags_preserve_sup(markup: str) -> str:
    with_sup = re.sub(
        r"<(?:\w+:)?sup\b[^>]*>\s*([−\-+]?\d+)\s*</(?:\w+:)?sup>",
        r"^\1",
        markup,
        flags=re.IGNORECASE,
    )
    no_tags = re.sub(r"<[^>]+>", " ", with_sup)
    return re.sub(r"\s+", " ", _html.unescape(no_tags)).strip()


def _parse_jats_or_html(raw_text: str, rel_label: str) -> tuple[list[dict[str, Any]], str]:
    """Flatten JATS `<table-wrap>` / HTML `<table>` (`rowspan`/`colspan` + `<td/>`) and extract paragraph prose."""
    if _XXE_ENTITY_RE.search(raw_text):
        raise SourceSecurityError(
            f"Forbidden XML <!ENTITY declaration detected in {rel_label} (anti-XXE defense)"
        )
    if "\x00" in raw_text:
        raise SourceSecurityError(f"Forbidden NUL byte detected in {rel_label}")

    has_wrap = bool(re.search(r"<(?:\w+:)?table-wrap\b", raw_text, flags=re.IGNORECASE))
    block_re = (
        re.compile(r"<(?:\w+:)?table-wrap\b[^>]*>([\s\S]*?)</(?:\w+:)?table-wrap>", re.IGNORECASE)
        if has_wrap
        else re.compile(r"<(?:\w+:)?table\b[^>]*>([\s\S]*?)</(?:\w+:)?table>", re.IGNORECASE)
    )
    tr_re = re.compile(r"<(?:\w+:)?tr\b[^>]*?(?:/>|>([\s\S]*?)</(?:\w+:)?tr>)", re.IGNORECASE)
    cell_re = re.compile(
        r"<(?:\w+:)?(?:th|td)\b([^>]*?)(?:/>|>([\s\S]*?)</(?:\w+:)?(?:th|td)>)",
        re.IGNORECASE,
    )

    tables: list[dict[str, Any]] = []
    for idx, wm in enumerate(block_re.finditer(raw_text), 1):
        block = wm.group(1)
        cap_m = re.search(
            r"<(?:\w+:)?(?:caption|label)\b[^>]*>([\s\S]*?)</(?:\w+:)?(?:caption|label)>",
            block,
            flags=re.IGNORECASE,
        )
        foot_m = re.search(
            r"<(?:\w+:)?table-wrap-foot\b[^>]*>([\s\S]*?)</(?:\w+:)?table-wrap-foot>",
            block,
            flags=re.IGNORECASE,
        )
        title = _strip_tags_preserve_sup(cap_m.group(1)) if cap_m else f"Table_{idx}"
        footnote = _strip_tags_preserve_sup(foot_m.group(1)) if foot_m else ""

        grid: list[list[str]] = []
        spans: dict[tuple[int, int], str] = {}
        r_idx = 0
        max_cols = 0

        for tr_m in tr_re.finditer(block):
            tr_inner = tr_m.group(1)
            if not tr_inner:
                continue
            row: list[str] = []
            c_idx = 0
            while (r_idx, c_idx) in spans:
                row.append(spans.pop((r_idx, c_idx)))
                c_idx += 1
            for cm in cell_re.finditer(tr_inner):
                while (r_idx, c_idx) in spans:
                    row.append(spans.pop((r_idx, c_idx)))
                    c_idx += 1
                attrs = cm.group(1) or ""
                val = _strip_tags_preserve_sup(cm.group(2) or "")
                rs_m = re.search(r"\browspan\s*=\s*[\"']?(\d+)", attrs, flags=re.IGNORECASE)
                cs_m = re.search(r"\bcolspan\s*=\s*[\"']?(\d+)", attrs, flags=re.IGNORECASE)
                rs = min(64, max(1, int(rs_m.group(1)) if rs_m else 1))
                cs = min(64, max(1, int(cs_m.group(1)) if cs_m else 1))
                for dc in range(cs):
                    row.append(val)
                    for dr in range(1, rs):
                        spans[(r_idx + dr, c_idx + dc)] = val
                c_idx += cs
            while (r_idx, c_idx) in spans:
                row.append(spans.pop((r_idx, c_idx)))
                c_idx += 1
            if any(cell != "" for cell in row):
                max_cols = max(max_cols, len(row))
                grid.append(row)
            r_idx += 1

        for r in grid:
            if len(r) < max_cols:
                r.extend([""] * (max_cols - len(r)))
        if grid:
            pre_raw = raw_text[max(0, wm.start() - 320) : wm.start()]
            sec_break = max(pre_raw.rfind("</sec>"), pre_raw.rfind("<sec"))
            if sec_break >= 0:
                pre_raw = pre_raw[sec_break:]
            local_ctx = _strip_tags_preserve_sup(pre_raw)[-240:]
            tables.append({"title": title, "footnote": footnote, "local_context": local_ctx, "rows": grid})

    para_marked = re.sub(
        r"</(?:\w+:)?(?:p|sec|title|caption|table-wrap-foot|div|li|tr)>",
        "\n\n",
        raw_text,
        flags=re.IGNORECASE,
    )
    prose = _strip_tags_preserve_sup(re.sub(r"\n\s*\n", " __OA_PARA__ ", para_marked)).replace(
        "__OA_PARA__", "\n\n"
    )
    return tables, prose


def _clean_latex_cell_or_prose(tex: str) -> str:
    """Normalize common LaTeX math/formatting tokens while preserving escaped `\\%` percentages."""
    # Strip unescaped % comments
    s = re.sub(r"(?<!\\)%[^\n]*", "", tex)
    s = s.replace(r"\%", "%").replace("~", " ")
    s = re.sub(r"\\pm\b", "±", s)
    s = re.sub(r"\\times\b", "×", s)
    s = re.sub(r"\\chi\^2\b", "chi2", s)
    s = re.sub(r"10\^\{\s*([−\-+]?\d+)\s*\}", r"10^\1", s)
    s = re.sub(r"\\(?:textbf|textit|textrm|mathrm|text|emph)\{([^{}]*)\}", r"\1", s)
    s = s.replace("$", "")
    return s


def _parse_markdown_or_latex(raw_text: str, is_tex: bool) -> tuple[list[dict[str, Any]], str]:
    """Extract Markdown pipe tables and LaTeX `tabular` blocks alongside normalized prose."""
    text = _clean_latex_cell_or_prose(raw_text) if is_tex else raw_text
    tables: list[dict[str, Any]] = []

    # 1. Markdown pipe tables (preserving immediate <=240c same-section local context)
    lines_all = text.splitlines()
    cur_pipe: list[str] = []
    cur_start_idx = 0

    def _local_md_ctx(start_ln: int, end_ln: int) -> str:
        before_lines: list[str] = []
        for j in range(start_ln - 1, max(-1, start_ln - 8), -1):
            s_ln = lines_all[j].strip()
            before_lines.insert(0, s_ln)
            if s_ln.startswith("#"):
                break
        after_lines: list[str] = []
        for j in range(end_ln, min(len(lines_all), end_ln + 5)):
            s_ln = lines_all[j].strip()
            if s_ln.startswith("#"):
                break
            after_lines.append(s_ln)
        return (" ".join(before_lines)[-240:] + " " + " ".join(after_lines)[:240]).strip()

    def _flush_pipe(end_idx: int) -> None:
        if len(cur_pipe) >= 2:
            rows: list[list[str]] = []
            max_c = 0
            for ln in cur_pipe:
                inner = ln.strip().strip("|")
                cells = [c.strip() for c in inner.split("|")]
                if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c != "") and any(cells):
                    continue
                max_c = max(max_c, len(cells))
                rows.append(cells)
            for r in rows:
                if len(r) < max_c:
                    r.extend([""] * (max_c - len(r)))
            if len(rows) >= 2:
                tables.append(
                    {
                        "title": f"Markdown_Table_{len(tables) + 1}",
                        "footnote": "",
                        "local_context": _local_md_ctx(cur_start_idx, end_idx),
                        "rows": rows,
                    }
                )
        cur_pipe.clear()

    for ln_i, ln in enumerate(lines_all):
        if ln.count("|") >= 2:
            if not cur_pipe:
                cur_start_idx = ln_i
            cur_pipe.append(ln)
        else:
            _flush_pipe(ln_i)
    _flush_pipe(len(lines_all))

    # 2. LaTeX tabular environments
    if is_tex or "\\begin{tabular" in text:
        tab_re = re.compile(
            r"\\begin\{tabular\*?\}(?:\[[^\]]*\])?\{[^{}]*\}([\s\S]*?)\\end\{tabular\*?\}",
            flags=re.IGNORECASE,
        )
        for idx, tm in enumerate(tab_re.finditer(text), 1):
            body = tm.group(1)
            body = re.sub(
                r"\\(?:hline|toprule|midrule|bottomrule)\b|\\cline\{[^{}]*\}",
                " ",
                body,
            )
            raw_rows = re.split(r"\\\\", body)
            grid: list[list[str]] = []
            max_c = 0
            for rr in raw_rows:
                if "&" not in rr:
                    continue
                cells = [re.sub(r"\s+", " ", c).strip() for c in re.split(r"(?<!\\)&", rr)]
                if any(cells):
                    max_c = max(max_c, len(cells))
                    grid.append(cells)
            for r in grid:
                if len(r) < max_c:
                    r.extend([""] * (max_c - len(r)))
            if len(grid) >= 2:
                pre_t = text[max(0, tm.start() - 240) : tm.start()]
                sec_i = pre_t.rfind("\\section")
                if sec_i >= 0:
                    pre_t = pre_t[sec_i:]
                post_t = text[tm.end() : min(len(text), tm.end() + 240)]
                sec_j = post_t.find("\\section")
                if sec_j >= 0:
                    post_t = post_t[:sec_j]
                tables.append(
                    {
                        "title": f"LaTeX_Tabular_{idx}",
                        "footnote": "",
                        "local_context": f"{pre_t} {post_t}".strip(),
                        "rows": grid,
                    }
                )

    return tables, text


def _extract_xlsx_grids_and_notes(wb: Mapping[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """Convert parsed `parse_xlsx_bytes` sheets into display-precision 2D string grids + text notes."""
    tables: list[dict[str, Any]] = []
    note_tokens: list[str] = []

    for sh in wb.get("sheets") or []:
        sname = str(sh.get("sheet") or "Sheet")
        note_tokens.append(sname)
        cells = sh.get("cells") or {}
        max_r = min(int(sh.get("max_r") or 0), 2000)
        max_c = min(int(sh.get("max_c") or 0), 200)
        grid: list[list[str]] = []
        for r in range(1, max_r + 1):
            row_arr: list[str] = []
            has_any = False
            for c in range(1, max_c + 1):
                cell = cells.get((r, c))
                if not cell or cell.get("val") is None:
                    row_arr.append("")
                    continue
                if cell.get("is_num"):
                    norm_s, dec_eff, _ = _normalize_xlsx_numeric_cell(cell)
                    if cell.get("is_percentage_format"):
                        try:
                            fv = float(cell["val"]) * 100.0
                            dp = int(dec_eff) if dec_eff is not None else 2
                            disp = f"{fv:.{dp}f}%"
                        except (TypeError, ValueError):
                            disp = str(norm_s)
                    elif dec_eff is not None and "." in str(norm_s):
                        try:
                            disp = f"{float(norm_s):.{int(dec_eff)}f}"
                        except ValueError:
                            disp = str(norm_s)
                    elif dec_eff is not None and int(dec_eff) > 0:
                        try:
                            disp = f"{float(norm_s):.{int(dec_eff)}f}"
                        except ValueError:
                            disp = str(norm_s)
                    else:
                        disp = str(norm_s)
                else:
                    disp = str(cell.get("val") or "").strip()
                    if disp and len(" ".join(note_tokens)) < 6000:
                        note_tokens.append(disp)
                if disp != "":
                    has_any = True
                row_arr.append(disp)
            if has_any:
                grid.append(row_arr)
        if grid:
            tables.append({"title": sname, "footnote": "", "rows": grid})

    return tables, " ".join(note_tokens)


def _collect_sibling_simulation_disclosures(
    discovered: Sequence[tuple[Path, str, bytes]],
) -> dict[str, str]:
    """Find file-specific simulation disclosures in sibling manuscript/README files (within +-240c of file stem)."""
    prose_blobs: list[str] = []
    tabular_targets: list[tuple[str, str, str]] = []

    for fp, rel_posix, raw_b in discovered:
        suf = fp.suffix.lower()
        if suf in {".md", ".tex", ".txt", ".xml", ".jats", ".html", ".htm"}:
            prose_blobs.append(raw_b[:300_000].decode("utf-8", errors="replace"))
        if suf in {".xlsx", ".csv", ".tsv", ".xml", ".jats", ".html", ".htm", ".md", ".tex"}:
            tabular_targets.append((rel_posix, fp.name, fp.stem))

    sim_map: dict[str, str] = {}
    if not prose_blobs:
        return sim_map

    for rel_posix, fname, fstem in tabular_targets:
        tokens_to_find = [fname]
        if len(fstem) >= 6 and fstem.lower() not in _GENERIC_PROSE_FILE_STEMS:
            tokens_to_find.append(fstem)
        pat = re.compile(
            "|".join(rf"(?<![A-Za-z0-9_]){re.escape(tok)}(?![A-Za-z0-9_])" for tok in tokens_to_find),
            flags=re.IGNORECASE,
        )
        for blob in prose_blobs:
            for m in pat.finditer(blob):
                lo = max(0, m.start() - 240)
                hi = min(len(blob), m.end() + 240)
                window = blob[lo:hi]
                sim_m = _SIMULATION_CONTEXT_RE.search(window)
                if sim_m:
                    sim_map[rel_posix] = f"Disclosed in manuscript context: {sim_m.group(0)}"
                    break
            if rel_posix in sim_map:
                break
    return sim_map


def _audit_inline_stat_triplets(prose: str, rel_label: str) -> list[dict[str, Any]]:
    """Audit inline APA/biomedical test triplets (`t / F / chi2 / Q / r / z -> p`) with B6 monotonicity & df guards."""
    findings: list[dict[str, Any]] = []
    raw = str(prose or "")[:500_000]
    q_rel = shlex.quote(rel_label)

    for m in _INLINE_STAT_RE.finditer(raw):
        matched_raw = m.group(0).strip()
        kind_tok = m.group("kind_df") or m.group("kind_z") or ""
        df1 = m.group("df1") or m.group("z_df")
        df2 = m.group("df2")
        if kind_tok.lower() != "f" and df2 is not None:
            continue
        stat_s = m.group("stat")
        op = m.group("op")
        pval = m.group("pval")
        pow10 = m.group("pow10")
        if pow10 is not None:
            if "e" in pval.lower():
                continue
            pval = f"{pval}e{pow10.replace('−', '-')}"

        # Paragraph-bounded +-300c window for B6 multiple-testing / sphericity / one-tailed cues
        p_lo = max(0, m.start() - 300)
        p_hi = min(len(raw), m.end() + 300)
        left_s = raw[p_lo : m.start()]
        if "\n\n" in left_s:
            p_lo = p_lo + left_s.rfind("\n\n") + 2
        right_s = raw[m.end() : p_hi]
        if "\n\n" in right_s:
            p_hi = m.end() + right_s.find("\n\n")
        para_ctx = raw[p_lo:p_hi]

        cli_parts = ["openaudit", "stat-verify", "--type", kind_tok, "--stat", shlex.quote(stat_s)]
        if df1 is not None:
            cli_parts.extend(["--df1", shlex.quote(df1)])
        if df2 is not None:
            cli_parts.extend(["--df2", shlex.quote(df2)])
        if op != "=":
            cli_parts.extend(["--op", shlex.quote(op)])
        cli_parts.extend(["--p", shlex.quote(pval)])
        repro_cmd = " ".join(cli_parts)

        # JATS/ANOVA df notation guards (F(1,1) factorial shorthand & European thousands df2)
        df_ex_ok, df_ex_reason = has_stat_df_notation_exemption(
            kind_tok, stat_s, pval, df1=df1, df2=df2, p_operator=op
        )
        if df_ex_ok:
            findings.append(
                {
                    "file": rel_label,
                    "location": f"{rel_label} @{m.start()}",
                    "check_type": "STAT_TRIPLET",
                    "verdict": VERDICT_BENIGN_EXEMPT,
                    "exempted_by": [BENIGN_GUARD_NON_ARITHMETIC_CTX],
                    "observed_facts": f"In {q_rel}, detected test triplet '{matched_raw}'.",
                    "mathematical_tests": f"ANOVA degree-of-freedom notation guard matched ({df_ex_reason}).",
                    "benign_explanations": "Consistent with 2x2 factor-df shorthand or European thousands-separator convention.",
                    "repro_cli_cmd": repro_cmd,
                }
            )
            continue

        has_one_tail = bool(_ONE_TAILED_CONTEXT_RE.search(para_ctx))
        res = verify_stat_triplet(
            kind_tok,
            stat_s,
            pval,
            df1=df1,
            df2=df2,
            p_operator=op,
            one_tailed_context_detected=has_one_tail,
        )
        status = str(res.get("status") or "")
        if status in ("INPUT_ERROR", "INCONCLUSIVE"):
            continue
        recomp = res.get("recomputed") or {}
        rep_iv = recomp.get("reported_p_interval")

        if status == STAT_STATUS_CONSISTENT:
            findings.append(
                {
                    "file": rel_label,
                    "location": f"{rel_label} @{m.start()}",
                    "check_type": "STAT_TRIPLET",
                    "verdict": VERDICT_CONSISTENT,
                    "exempted_by": [],
                    "observed_facts": f"Reported test triplet '{matched_raw}'.",
                    "mathematical_tests": str(res.get("mathematical_tests") or "Closed-interval p-value check passed."),
                    "benign_explanations": "Consistent across ROUND_HALF_UP and ROUND_HALF_EVEN.",
                    "repro_cli_cmd": repro_cmd,
                }
            )
            continue

        if status in (
            STAT_STATUS_ROUNDING_DEPENDENT,
            STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED,
            STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE,
            "ONE_TAILED_OR_CORRECTED_CANDIDATE",
        ):
            g_tag = (
                BENIGN_GUARD_DUAL_ROUNDING
                if status == STAT_STATUS_ROUNDING_DEPENDENT
                else BENIGN_GUARD_ADJUSTED_P
            )
            findings.append(
                {
                    "file": rel_label,
                    "location": f"{rel_label} @{m.start()}",
                    "check_type": "STAT_TRIPLET",
                    "verdict": VERDICT_BENIGN_EXEMPT,
                    "exempted_by": [g_tag],
                    "observed_facts": f"Reported test triplet '{matched_raw}'.",
                    "mathematical_tests": str(res.get("mathematical_tests") or status),
                    "benign_explanations": "Compatible with rounding boundary or one-tailed directional hypothesis.",
                    "repro_cli_cmd": repro_cmd,
                }
            )
            continue

        if status == STAT_STATUS_MISMATCH:
            cls = classify_record_with_benign_guards(
                {
                    "tuple_kind": "STAT_TRIPLET",
                    "stat_type": kind_tok,
                    "stat": stat_s,
                    "df1": df1,
                    "df2": df2,
                    "p": pval,
                    "p_operator": op,
                    "unadjusted_p_min": recomp.get("p_feasible_min"),
                    "reported_p_hi": rep_iv[1] if isinstance(rep_iv, (list, tuple)) and len(rep_iv) == 2 else None,
                    "interval_disjoint": True,
                    "stat_status": status,
                    "stat_context_240c": para_ctx,
                }
            )
            if cls["verdict"] == VERDICT_BENIGN_EXEMPT:
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{rel_label} @{m.start()}",
                        "check_type": "STAT_TRIPLET",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": list(cls["exempted_by"]),
                        "observed_facts": f"Reported test triplet '{matched_raw}' within adjusted-p context.",
                        "mathematical_tests": str(res.get("mathematical_tests") or "Monotone upward adjusted-p compatible."),
                        "benign_explanations": "Compatible with disclosed multiple-testing (BH-FDR / Bonferroni / Holm) or sphericity adjustment.",
                        "repro_cli_cmd": repro_cmd,
                    }
                )
            else:
                t_alias_note = ""
                if kind_tok.lower() == "f" and str(df1) in ("1", "1.0") and df2 is not None:
                    vt = verify_stat_triplet("t", stat_s, pval, df1=df2, p_operator=op)
                    if vt.get("status") == STAT_STATUS_CONSISTENT:
                        t_alias_note = (
                            f" Note: two-tailed Student t({df2}) = {stat_s} matches printed p "
                            f"(candidate t statistic printed under F(1, {df2}) header)."
                        )
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{rel_label} @{m.start()}",
                        "check_type": "STAT_TRIPLET",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Reported test triplet '{matched_raw}'.",
                        "mathematical_tests": str(res.get("mathematical_tests") or "") + t_alias_note,
                        "benign_explanations": (
                            "Candidate technical explanations include cross-row transcription during revision, "
                            "undisclosed multiple-comparison adjustment, or rounded fractional degrees of freedom."
                        ),
                        "repro_cli_cmd": repro_cmd,
                    }
                )
    return findings


def _audit_2d_table(
    table_obj: Mapping[str, Any],
    rel_label: str,
    *,
    check_embedded_prng: bool = False,
    sim_context: str = "",
) -> list[dict[str, Any]]:
    """Run SEM CR/AVE, GRIM/GRIMMER, ratio/CI lattice, and optional embedded-table PRNG checks on a 2D grid."""
    findings: list[dict[str, Any]] = []
    rows = table_obj.get("rows") or []
    if len(rows) < 2:
        return findings

    title = str(table_obj.get("title") or "Table")
    footnote = str(table_obj.get("footnote") or "")
    loc_prefix = f"{rel_label}::{title}"

    # Locate actual column header row within first 15 rows (handles Row-1 title banners in .xlsx / .csv)
    hdr_idx = 0
    for cand_i in range(min(len(rows) - 1, 15)):
        cand_cells = [str(c or "").strip().lower() for c in rows[cand_i]]
        if sum(1 for c in cand_cells if c) < 2:
            continue
        joined_c = " | ".join(cand_cells)
        if re.search(
            r"(?:\bcr\b|\bave\b|composite\s*reliability|average\s*variance|loading|"
            r"\bmean\b|\baverage\b|\bscore\b|\bsd\b|\bsem\b|percent|responder|^n$|\|\s*n\s*\||sample\s*size|group\d*[_\s-]*x)",
            joined_c,
        ):
            hdr_idx = cand_i
            break

    banner_notes = " ".join(" ".join(str(c or "") for c in r) for r in rows[:hdr_idx]).strip()
    eff_rows = rows[hdr_idx:]
    if len(eff_rows) < 2:
        return findings

    hdr = [str(c or "").strip() for c in eff_rows[0]]
    hdr_low = [h.lower() for h in hdr]
    table_ctx = f"{rel_label} {title} {banner_notes} {footnote} {' '.join(hdr)}".strip()

    # 1. Embedded PRNG column check for non-.xlsx/.csv tables (Markdown / LaTeX / JATS / HTML)
    if check_embedded_prng and len(eff_rows) >= 13 and len(hdr) >= 1:
        col_series: list[tuple[int, str, list[str], list[float]]] = []
        for c_idx, h_name in enumerate(hdr):
            s_vals: list[str] = []
            f_vals: list[float] = []
            for r in eff_rows[1:]:
                if c_idx >= len(r):
                    continue
                tok = str(r[c_idx] or "").strip()
                if "." in tok and _STRICT_NUM_RE.match(tok):
                    try:
                        fv = float(tok)
                    except ValueError:
                        continue
                    s_vals.append(tok)
                    f_vals.append(fv)
            if len(s_vals) >= 12:
                col_series.append((c_idx, h_name or f"Col_{c_idx + 1}", s_vals, f_vals))

        has_orth_meas = any(
            not _STRICT_PLOT_X_HDR_RE.match(h_n)
            and any(abs(v - round(v)) > 0.26 or abs(v) > 15.0 for v in f_v)
            for (_ci, h_n, _sv, f_v) in col_series
        )
        for _c_idx, h_name, s_vals, f_vals in col_series:
            if (
                has_orth_meas
                and _STRICT_PLOT_X_HDR_RE.match(h_name)
                and all(1 <= round(v) <= 12 and 1e-6 < abs(v - round(v)) <= 0.25 for v in f_vals)
            ):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{h_name}",
                        "check_type": "PRNG_PLACEHOLDER_SCREEN",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_PLOT_JITTER],
                        "observed_facts": f"Column '{h_name}' ({len(s_vals)} values) contains <= 0.25 horizontal jitter offsets alongside a continuous measurement column.",
                        "mathematical_tests": "Orthogonal 2D Plot Jitter guard exempted categorical strip/jitter coordinates.",
                        "benign_explanations": "Standard plotting jitter (geom_jitter / stripplot) added for visual point separation.",
                        "repro_cli_cmd": f"openaudit rng-verify --values {shlex.quote(','.join(s_vals[:16]))}",
                    }
                )
                continue

            rng_r = verify_numeric_series_prng(
                s_vals,
                context_text=f"{table_ctx} {h_name} {sim_context}".strip(),
            )
            r_st = str(rng_r.get("status") or "")
            if r_st in (RNG_STATUS_EXACT_MATCH, RNG_STATUS_AFFINE_MATCH):
                tm = rng_r.get("match") or rng_r.get("top_match") or {}
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{h_name}",
                        "check_type": "UNDECLARED_PRNG_PLACEHOLDER",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": (
                            f"Column '{h_name}' ({len(s_vals)} values) matches deterministic PRNG stream "
                            f"{tm.get('engine')}/{tm.get('distribution')} "
                            f"(seed={tm.get('seed')}, draw_offset={tm.get('draw_offset', 0)}) "
                            "with no simulation disclosure."
                        ),
                        "mathematical_tests": (
                            f"8-stream Fourier-Motzkin interval elimination returned {r_st} "
                            f"(log10(p_FWER)={tm.get('log10_p_fwer')})."
                        ),
                        "benign_explanations": (
                            "If this table presents synthetic or Monte Carlo validation results, add an explicit "
                            "'simulated / Monte Carlo (random seed = ...)' caption or Methods note; otherwise verify "
                            "that draft placeholder values were replaced with primary experimental measurements."
                        ),
                        "repro_cli_cmd": f"openaudit rng-verify --values {shlex.quote(','.join(s_vals[:20]))}",
                    }
                )
            elif r_st in (RNG_STATUS_PLOT_JITTER_EXEMPT, RNG_STATUS_SIMULATION_EXEMPT):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{h_name}",
                        "check_type": "PRNG_PLACEHOLDER_SCREEN",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_PLOT_JITTER],
                        "observed_facts": f"Column '{h_name}' matched fixed-seed PRNG stream under disclosed simulation/jitter context ({r_st}).",
                        "mathematical_tests": "8-stream PRNG verifier routed disclosed synthetic/jitter series to BENIGN_EXEMPT.",
                        "benign_explanations": "Reproducible fixed-seed simulation or plotting jitter convention.",
                        "repro_cli_cmd": f"openaudit rng-verify --values {shlex.quote(','.join(s_vals[:16]))}",
                    }
                )

    # 2. CFA / SEM Measurement Model (CR & AVE) Check (PREFLIGHT-BUG-03: exclude clinical Complete Response CR (%) headers)
    has_ave_col = any(re.search(r"average\s*variance\s*extracted|\bave\b", hl) for hl in hdr_low)
    has_sem_companion = has_ave_col or any(
        re.search(r"\bloading|\blambda\b|\bcronbach|\balpha\b|\bconstruct\b|\blatent\b|\bfactor\b|\bitems?\b", hl)
        for hl in hdr_low
    )
    has_cr_col = any(
        (
            bool(re.search(r"composite\s*reliability|\brho[_\s]*c\b", hl))
            or (
                bool(re.search(r"\bcr\b", hl))
                and has_sem_companion
                and not re.search(r"%|rate|resp|complete|critical\s*ratio|c\.r\.|creatinine|clearance", hl)
            )
        )
        for hl in hdr_low
    )
    if has_cr_col or has_ave_col:
        sem_rep = scan_sem_grid(eff_rows, source_name=loc_prefix)
        if sem_rep.get("status") == SEM_STATUS_EXEMPT_UNSTANDARDIZED and not sem_rep.get("constructs"):
            findings.append(
                {
                    "file": rel_label,
                    "location": loc_prefix,
                    "check_type": "SEM_CONSTRUCT",
                    "verdict": VERDICT_BENIGN_EXEMPT,
                    "exempted_by": [BENIGN_GUARD_NON_ARITHMETIC_CTX],
                    "observed_facts": f"Table '{loc_prefix}' carries unstandardized regression / OR / HR headers.",
                    "mathematical_tests": "SEM_EXEMPT_UNSTANDARDIZED bypassed [-1, 1] standardized loading bounds.",
                    "benign_explanations": "Unstandardized regression parameters are not bounded to [-1, 1].",
                    "repro_cli_cmd": f"openaudit sem-verify {shlex.quote(rel_label)}",
                }
            )
            return findings

        sem_constructs = list(sem_rep.get("constructs") or [])
        for c_item in sem_constructs:
            c_st = str(c_item.get("status") or "")
            c_lbl = str(c_item.get("label") or "Construct")
            note = c_item.get("epistemic_three_part_note") or {}
            repro_sem = f"openaudit sem-verify {shlex.quote(rel_label)}"
            if c_item.get("mode") == "SUMMARY_ENVELOPE" and c_item.get("k"):
                repro_sem = (
                    f"openaudit sem-verify --k {c_item['k']} "
                    f"--cr {shlex.quote(str(c_item.get('reported_cr') or ''))} "
                    f"--ave {shlex.quote(str(c_item.get('reported_ave') or ''))}"
                )
            if c_st == SEM_STATUS_CONSISTENT:
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{c_lbl}",
                        "check_type": "SEM_CONSTRUCT",
                        "verdict": VERDICT_CONSISTENT,
                        "exempted_by": [],
                        "observed_facts": str(note.get("observed_facts") or f"Construct '{c_lbl}' CR/AVE consistent."),
                        "mathematical_tests": str(note.get("mathematical_tests") or "50-digit closed-interval SEM check passed."),
                        "benign_explanations": "Standardized factor loadings jointly reproduce printed CR and AVE.",
                        "repro_cli_cmd": repro_sem,
                    }
                )
            elif c_st in (SEM_STATUS_ROUNDING_DEPENDENT, SEM_STATUS_ALT_FORMULA, SEM_STATUS_EXEMPT_UNSTANDARDIZED):
                g_sem = (
                    BENIGN_GUARD_NON_ARITHMETIC_CTX
                    if c_st == SEM_STATUS_EXEMPT_UNSTANDARDIZED
                    else BENIGN_GUARD_DUAL_ROUNDING
                )
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{c_lbl}",
                        "check_type": "SEM_CONSTRUCT",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [g_sem],
                        "observed_facts": str(note.get("observed_facts") or f"Construct '{c_lbl}' returned {c_st}."),
                        "mathematical_tests": str(note.get("mathematical_tests") or c_st),
                        "benign_explanations": "Compatible with rounding convention, Cronbach's alpha / swapped column convention, or unstandardized scale.",
                        "repro_cli_cmd": repro_sem,
                    }
                )
            elif c_st == SEM_STATUS_DISCREPANCY:
                ben_list = note.get("benign_explanations")
                ben_txt = (
                    " ".join(str(x) for x in ben_list[:2])
                    if isinstance(ben_list, list) and ben_list
                    else "Compatible with unprinted correlated error terms cov(e_i, e_j) != 0 or pre-pruning CR/AVE summary carryover."
                )
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{c_lbl}",
                        "check_type": "SEM_CONSTRUCT",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": str(note.get("observed_facts") or f"Construct '{c_lbl}' CR/AVE discrepancy."),
                        "mathematical_tests": str(note.get("mathematical_tests") or "50-digit joint (CR, AVE) attainability empty."),
                        "benign_explanations": ben_txt,
                        "repro_cli_cmd": repro_sem,
                    }
                )
        if sem_constructs:
            return findings

    # 3. Structured GRIM / GRIMMER columns: (N, Mean / Score / Mean±SD, optional SD / SEM)
    n_col = next(
        (
            i
            for i, h in enumerate(hdr_low)
            if re.search(r"^n$|^count$|^sample\s*size$|\bn\b\s*(?:=|\()|^analyzed\s*n$", h)
        ),
        -1,
    )
    mean_col = next(
        (
            i
            for i, h in enumerate(hdr_low)
            if re.search(r"\bmean\b|\bscore\b|\baverage\b", h)
            and not re.search(r"geometric|ls-?mean|least", h)
        ),
        -1,
    )
    sd_col = next((i for i, h in enumerate(hdr_low) if re.search(r"^sd$|\bstd\.?\s*dev|\bstdev\b", h)), -1)
    sem_col = next((i for i, h in enumerate(hdr_low) if re.search(r"^sem$|^se$|\bstd\.?\s*err", h)), -1)
    pct_col = next((i for i, h in enumerate(hdr_low) if re.search(r"^%$|\(%\)|%\s*$|percent|rate|responder", h)), -1)
    ci_lo_col = next(
        (i for i, h in enumerate(hdr_low) if re.search(r"ci[_\s-]*low|lower\s*95|95%\s*ci\s*low", h)),
        -1,
    )
    ci_hi_col = next(
        (i for i, h in enumerate(hdr_low) if re.search(r"ci[_\s-]*high|ci[_\s-]*up|upper\s*95|95%\s*ci\s*high", h)),
        -1,
    )

    if n_col >= 0 and mean_col >= 0:
        hdr_norm = re.sub(r"[^a-z0-9]+", "", hdr_low[mean_col]) or "meansd"
        for r_i, row in enumerate(eff_rows[1:], start=hdr_idx + 2):
            if n_col >= len(row) or mean_col >= len(row):
                continue
            n_cell_s = str(row[n_col] or "").strip()
            n_m = re.match(r"^(\d+)(?:\.0+)?$", n_cell_s)
            m_cell = str(row[mean_col] or "").strip()
            if not n_m or not m_cell or m_cell.endswith("%"):
                continue
            n_raw = n_m.group(1)

            disp_raw: str | None = None
            disp_kind = "SD"
            if sd_col >= 0 and sd_col < len(row) and str(row[sd_col] or "").strip():
                disp_raw = str(row[sd_col]).strip()
                disp_kind = "SD"
            elif sem_col >= 0 and sem_col < len(row) and str(row[sem_col] or "").strip():
                disp_raw = str(row[sem_col]).strip()
                disp_kind = "SEM"

            m_raw = m_cell
            if disp_raw is None:
                split_c = _split_combined_mean_disp(m_cell, hdr_norm)
                if split_c is not None:
                    m_raw, disp_raw, disp_kind = split_c

            if "." not in m_raw or not _STRICT_NUM_RE.match(m_raw):
                continue
            if disp_raw is not None and not _STRICT_NUM_RE.match(disp_raw):
                disp_raw = None

            row_lbl = str(row[0] or f"Row_{r_i}").strip()
            row_ctx = f"{' '.join(str(x) for x in row)} {table_ctx}"
            has_non_arith, est_cue = has_non_arithmetic_estimator_context(row_ctx)
            repro_grim = f"openaudit grim {shlex.quote(m_raw)} {n_raw}" + (
                f" --{disp_kind.lower()} {shlex.quote(disp_raw)}" if disp_raw else ""
            )

            if has_non_arith:
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "SUMMARY_GRIM_GRIMMER",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_NON_ARITHMETIC_CTX],
                        "observed_facts": f"Row '{row_lbl}' (N={n_raw}, value={m_raw}) occurs in '{est_cue}' context.",
                        "mathematical_tests": "B7 non-arithmetic estimator guard bypassed integer-sum GRIM lattice.",
                        "benign_explanations": "Medians, IQRs, geometric means, LS-means, and multiply-imputed estimates are exempt from integer-sum GRIM.",
                        "repro_cli_cmd": repro_grim,
                    }
                )
                continue

            if _CONT_PHYS_UNIT_RE.search(row_ctx):
                continue

            try:
                gr = check_grim_grimmer_sprite(
                    mean=m_raw,
                    n=int(n_raw),
                    dispersion=disp_raw,
                    dispersion_kind=disp_kind,
                    sd_convention="sample",
                    rounding="either",
                )
            except (ValueError, EngineLimitError):
                continue

            g_st = str(gr.get("status") or "")
            if g_st in (GRIM_STATUS_CONSISTENT, GRIM_STATUS_UNINFORMATIVE):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "SUMMARY_GRIM_GRIMMER",
                        "verdict": VERDICT_CONSISTENT,
                        "exempted_by": [],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, Mean={m_raw}" + (f", {disp_kind}={disp_raw}." if disp_raw else "."),
                        "mathematical_tests": f"Exact rational/Decimal pre-image verification returned {g_st}.",
                        "benign_explanations": "Summary statistics are realizable by integer observations.",
                        "repro_cli_cmd": repro_grim,
                    }
                )
            elif g_st in (GRIM_STATUS_POPULATION_SD_ONLY, GRIM_STATUS_ROUNDING_DEPENDENT):
                g_code = (
                    BENIGN_GUARD_DUAL_DENOMINATOR
                    if g_st == GRIM_STATUS_POPULATION_SD_ONLY
                    else BENIGN_GUARD_DUAL_ROUNDING
                )
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "SUMMARY_GRIM_GRIMMER",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [g_code],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, Mean={m_raw}" + (f", {disp_kind}={disp_raw}." if disp_raw else "."),
                        "mathematical_tests": f"Dual-convention check resolved row under {g_st} ({g_code}).",
                        "benign_explanations": (
                            "Matches population SD denominator (N instead of N-1, e.g. ddof=0)."
                            if g_st == GRIM_STATUS_POPULATION_SD_ONLY
                            else "Consistent under one standard rounding mode (ROUND_HALF_UP vs. ROUND_HALF_EVEN)."
                        ),
                        "repro_cli_cmd": repro_grim,
                    }
                )
            elif g_st in (GRIM_STATUS_MISMATCH, GRIM_STATUS_RANGE_INFEASIBLE):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "SUMMARY_GRIM_GRIMMER",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, Mean={m_raw}" + (f", {disp_kind}={disp_raw}." if disp_raw else "."),
                        "mathematical_tests": f"Exact 2x2 matrix (HALF_UP/EVEN x N-1/N) found 0 integer solutions ({g_st}).",
                        "benign_explanations": (
                            "Compatible with a multi-item averaged subscale (k > 1 items summed and divided by k; "
                            "re-check with '--items k'), missing-item proration, or an unannotated effective sample size N_eff."
                        ),
                        "repro_cli_cmd": repro_grim,
                    }
                )

    # 4. Percentage Lattice & Clopper-Pearson 95% CI columns: (N, %, optional CI_Low, CI_High)
    if n_col >= 0 and pct_col >= 0:
        for r_i, row in enumerate(eff_rows[1:], start=hdr_idx + 2):
            if n_col >= len(row) or pct_col >= len(row):
                continue
            n_cell_s = str(row[n_col] or "").strip()
            n_m = re.match(r"^(\d+)(?:\.0+)?$", n_cell_s)
            p_raw = str(row[pct_col] or "").strip().rstrip("%").strip()
            if not n_m or "." not in p_raw or not re.match(r"^\d+\.\d+$", p_raw):
                continue
            n_raw = n_m.group(1)
            n_int = int(n_raw)
            if n_int <= 0:
                continue

            row_lbl = str(row[0] or f"Row_{r_i}").strip()
            row_ctx = f"{' '.join(str(x) for x in row)} {table_ctx}"

            if (
                is_continuous_percentage_measure(row_ctx)
                or is_derived_or_imputed_percentage_endpoint(row_ctx)
                or has_non_arithmetic_estimator_context(row_ctx)[0]
            ):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "RATIO_PERCENT_LATTICE",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_CONTINUOUS_PCT],
                        "observed_facts": f"Percentage row '{row_lbl}' (N={n_raw}, {p_raw}%) describes a continuous, censored, or imputed '%' endpoint.",
                        "mathematical_tests": "B4/B7 guard exempted non-binomial percentage measure from k/N lattice check.",
                        "benign_explanations": "Continuous physiological '%', Kaplan-Meier rates, and multiply-imputed proportions need not equal k/N.",
                        "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                    }
                )
                continue

            has_ci = (
                ci_lo_col >= 0
                and ci_hi_col >= 0
                and ci_lo_col < len(row)
                and ci_hi_col < len(row)
                and bool(re.match(r"^\d+\.\d+$", str(row[ci_lo_col] or "").strip().rstrip("%").strip()))
                and bool(re.match(r"^\d+\.\d+$", str(row[ci_hi_col] or "").strip().rstrip("%").strip()))
            )
            if has_ci:
                lo_s = str(row[ci_lo_col]).strip().rstrip("%").strip()
                hi_s = str(row[ci_hi_col]).strip().rstrip("%").strip()
                cands = solve_clopper_pearson_candidates(p_raw, lo_s, hi_s, reported_n=n_int)
                if any(c["n"] == n_int for c in cands):
                    findings.append(
                        {
                            "file": rel_label,
                            "location": f"{loc_prefix}::{row_lbl}",
                            "check_type": "CLINICAL_CLOPPER_PEARSON_CI",
                            "verdict": VERDICT_CONSISTENT,
                            "exempted_by": [],
                            "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}% [95% CI: {lo_s}, {hi_s}].",
                            "mathematical_tests": "Joint responder count k/N and exact Clopper-Pearson 95% CI are mutually consistent.",
                            "benign_explanations": "Verified consistent with exact binomial 95% confidence limits.",
                            "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                        }
                    )
                else:
                    rec_note = (
                        f" Nearby exact (k, n_eff) recovery: {cands[0]['k']}/{cands[0]['n']} "
                        f"({cands[0]['exact_pct']:.2f}%, CI {cands[0]['clopper_pearson_95_ci']})."
                        if cands
                        else ""
                    )
                    findings.append(
                        {
                            "file": rel_label,
                            "location": f"{loc_prefix}::{row_lbl}",
                            "check_type": "CLINICAL_CLOPPER_PEARSON_CI",
                            "verdict": "DISCREPANCY",
                            "exempted_by": [],
                            "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}% [95% CI: {lo_s}, {hi_s}].",
                            "mathematical_tests": f"No integer numerator k at N={n_raw} satisfies both {p_raw}% and exact Clopper-Pearson 95% CI [{lo_s}, {hi_s}]." + rec_note,
                            "benign_explanations": "Compatible with follow-up participant attrition (evaluable sub-denominator n_eff != baseline header N) or adjacent timepoint row carryover.",
                            "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                        }
                    )
                continue

            lat = check_percentage_lattice(p_raw, n_int)
            l_st = str(lat.get("status") or "")
            dp = len(p_raw.split(".", 1)[1])
            prop_s = f"{float(p_raw) / 100.0:.{dp + 2}f}"
            repro_pct = f"openaudit grim {prop_s} {n_int}"

            if lat.get("consistent") and lat.get("half_up_ok") and lat.get("half_even_ok"):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "RATIO_PERCENT_LATTICE",
                        "verdict": VERDICT_CONSISTENT,
                        "exempted_by": [],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}%.",
                        "mathematical_tests": f"Integer numerator k/{n_raw} reproduces {p_raw}% ({l_st}).",
                        "benign_explanations": "Consistent with discrete responder count lattice.",
                        "repro_cli_cmd": repro_pct,
                    }
                )
            elif lat.get("consistent"):
                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "RATIO_PERCENT_LATTICE",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_DUAL_ROUNDING],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}%.",
                        "mathematical_tests": "Consistent under one standard rounding mode (ROUND_HALF_UP vs. ROUND_HALF_EVEN).",
                        "benign_explanations": "Boundary half-ULP tie resolved via dual-rounding guard.",
                        "repro_cli_cmd": repro_pct,
                    }
                )
            else:
                k_near = int(lat.get("nearest_integer_k") or round((float(p_raw) / 100.0) * n_int))
                exact_pct_str = f"{(100.0 * k_near) / n_int:.6f}"
                if _two_step_rounding_matches(exact_pct_str, p_raw):
                    findings.append(
                        {
                            "file": rel_label,
                            "location": f"{loc_prefix}::{row_lbl}",
                            "check_type": "RATIO_PERCENT_LATTICE",
                            "verdict": VERDICT_BENIGN_EXEMPT,
                            "exempted_by": [BENIGN_GUARD_DUAL_ROUNDING],
                            "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}%.",
                            "mathematical_tests": f"{k_near}/{n_int} = {exact_pct_str}% matches {p_raw}% via two-stage decimal rounding.",
                            "benign_explanations": "Benign two-step decimal rounding pipeline (e.g. 4-decimal proportion -> 2-decimal % -> 1-decimal %).",
                            "repro_cli_cmd": repro_pct,
                        }
                    )
                    continue

                if _ATTRITION_CTX_RE.search(row_ctx) and (
                    (n_int > 5 and check_percentage_lattice(p_raw, n_int - 1).get("consistent"))
                    or check_percentage_lattice(p_raw, n_int + 1).get("consistent")
                ):
                    findings.append(
                        {
                            "file": rel_label,
                            "location": f"{loc_prefix}::{row_lbl}",
                            "check_type": "RATIO_PERCENT_LATTICE",
                            "verdict": VERDICT_BENIGN_EXEMPT,
                            "exempted_by": [BENIGN_GUARD_DUAL_DENOMINATOR],
                            "observed_facts": f"Row '{row_lbl}' reports header N={n_raw}, {p_raw}% with attrition disclosure.",
                            "mathematical_tests": "Feasible at N +- 1 evaluable denominator under disclosed missingness.",
                            "benign_explanations": "Header lists baseline N while row percentage reflects N +- 1 evaluable participants.",
                            "repro_cli_cmd": repro_pct,
                        }
                    )
                    continue

                if _BENCHMARK_CTX_RE.search(row_ctx):
                    cls_b3 = classify_record_with_benign_guards(
                        {
                            "interval_disjoint": True,
                            "avg_at_r_runs": 16,
                            "benchmark_items_n": n_int,
                            "reported_score": f"{p_raw}%",
                        }
                    )
                    # Check standard multi-seed run counts R in (2, 3, 4, 5, 8, 10, 16)
                    b3_hit = any(
                        BENIGN_GUARD_AVG_AT_R
                        in classify_record_with_benign_guards(
                            {
                                "interval_disjoint": True,
                                "avg_at_r_runs": r_runs,
                                "benchmark_items_n": n_int,
                                "reported_score": f"{p_raw}%",
                            }
                        )["exempted_by"]
                        for r_runs in (2, 3, 4, 5, 8, 10, 16)
                    )
                    if b3_hit or cls_b3["verdict"] == VERDICT_BENIGN_EXEMPT:
                        findings.append(
                            {
                                "file": rel_label,
                                "location": f"{loc_prefix}::{row_lbl}",
                                "check_type": "RATIO_PERCENT_LATTICE",
                                "verdict": VERDICT_BENIGN_EXEMPT,
                                "exempted_by": [BENIGN_GUARD_AVG_AT_R],
                                "observed_facts": f"Benchmark row '{row_lbl}' reports N={n_raw}, {p_raw}%.",
                                "mathematical_tests": "Feasible on multi-seed avg@R evaluation lattice.",
                                "benign_explanations": "Multi-seed evaluation averaging across R runs produces fractional-item percentages.",
                                "repro_cli_cmd": repro_pct,
                            }
                        )
                        continue

                findings.append(
                    {
                        "file": rel_label,
                        "location": f"{loc_prefix}::{row_lbl}",
                        "check_type": "RATIO_PERCENT_LATTICE",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Row '{row_lbl}' reports N={n_raw}, {p_raw}%.",
                        "mathematical_tests": f"Nearest integer ratio {k_near}/{n_int} = {(100.0 * k_near) / n_int:.{dp + 2}f}% leaves {p_raw}% unattainable under dual rounding.",
                        "benign_explanations": f"Compatible with an unannotated missing-data denominator n_eff != {n_int} or weighted proportion estimation.",
                        "repro_cli_cmd": repro_pct,
                    }
                )

    # 5. Inline explicit `k / N (P%)` cells anywhere in the 2D table
    for r_i, row in enumerate(rows, start=1):
        for c_i, raw_c in enumerate(row, start=1):
            cell_s = str(raw_c or "").strip()
            km = _EXPLICIT_KN_PCT_RE.match(cell_s)
            if not km:
                continue
            k_v, n_v, p_str = int(km.group(1)), int(km.group(2)), km.group(3)
            if n_v <= 0 or k_v > n_v:
                continue
            lat_k = check_percentage_lattice(p_str, n_v, count_k=k_v)
            exact_p_str = f"{(100.0 * k_v) / n_v:.6f}"
            loc_cell = f"{loc_prefix}!R{r_i}C{c_i}"
            if lat_k.get("consistent"):
                findings.append(
                    {
                        "file": rel_label,
                        "location": loc_cell,
                        "check_type": "EXPLICIT_RATIO_CELL",
                        "verdict": VERDICT_CONSISTENT,
                        "exempted_by": [],
                        "observed_facts": f"Cell reports '{cell_s}'.",
                        "mathematical_tests": f"{k_v}/{n_v} = {(100.0 * k_v) / n_v:.4f}% rounds to {p_str}%.",
                        "benign_explanations": "Numerator, denominator, and percentage are arithmetically consistent.",
                        "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                    }
                )
            elif _two_step_rounding_matches(exact_p_str, p_str):
                findings.append(
                    {
                        "file": rel_label,
                        "location": loc_cell,
                        "check_type": "EXPLICIT_RATIO_CELL",
                        "verdict": VERDICT_BENIGN_EXEMPT,
                        "exempted_by": [BENIGN_GUARD_DUAL_ROUNDING],
                        "observed_facts": f"Cell reports '{cell_s}'.",
                        "mathematical_tests": f"{k_v}/{n_v} = {exact_p_str}% matches {p_str}% under two-step rounding.",
                        "benign_explanations": "Benign intermediate decimal rounding convention.",
                        "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                    }
                )
            else:
                findings.append(
                    {
                        "file": rel_label,
                        "location": loc_cell,
                        "check_type": "EXPLICIT_RATIO_CELL",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Cell reports '{cell_s}'.",
                        "mathematical_tests": f"Exact ratio {k_v}/{n_v} = {(100.0 * k_v) / n_v:.4f}% does not round to printed {p_str}%.",
                        "benign_explanations": "Compatible with updating count k or denominator N during revision without refreshing the formatted percentage.",
                        "repro_cli_cmd": f"openaudit clinical-verify {shlex.quote(rel_label)}",
                    }
                )

    return findings


def _collect_rng_file_findings(
    rng_rep: Mapping[str, Any],
    rel_label: str,
    repro_cmd: str,
) -> list[dict[str, Any]]:
    """Translate `verify_rng_file` matches & exempt lists into 3-part preflight findings."""
    out: list[dict[str, Any]] = []
    for s_res in rng_rep.get("matches") or []:
        s_st = str(s_res.get("status") or "")
        s_lbl = str(s_res.get("label") or rel_label)
        tm = s_res.get("match") or {}
        out.append(
            {
                "file": rel_label,
                "location": s_lbl,
                "check_type": "UNDECLARED_PRNG_PLACEHOLDER",
                "verdict": "DISCREPANCY",
                "exempted_by": [],
                "observed_facts": (
                    f"Series '{s_lbl}' (n={s_res.get('n')}) matches deterministic PRNG stream "
                    f"{tm.get('engine')}/{tm.get('distribution')} "
                    f"(seed={tm.get('seed')}, draw_offset={tm.get('draw_offset', 0)}) "
                    "with no simulation disclosure."
                ),
                "mathematical_tests": (
                    f"8-stream Fourier-Motzkin interval elimination returned {s_st} "
                    f"(log10(p_FWER)={tm.get('log10_p_fwer')})."
                ),
                "benign_explanations": (
                    "If this table stores synthetic or Monte Carlo validation outputs, add an explicit "
                    "'simulated / Monte Carlo (random seed = ...)' header comment, caption, or Methods note; "
                    "otherwise verify that template placeholder numbers were replaced with primary records."
                ),
                "repro_cli_cmd": repro_cmd,
            }
        )
    for ex_key in ("simulation_exempt_matches", "plot_jitter_exempt_matches"):
        for s_res in rng_rep.get(ex_key) or []:
            s_st = str(s_res.get("status") or "")
            s_lbl = str(s_res.get("label") or rel_label)
            out.append(
                {
                    "file": rel_label,
                    "location": s_lbl,
                    "check_type": "PRNG_PLACEHOLDER_SCREEN",
                    "verdict": VERDICT_BENIGN_EXEMPT,
                    "exempted_by": [BENIGN_GUARD_PLOT_JITTER],
                    "observed_facts": f"Series '{s_lbl}' matched fixed-seed stream under benign context ({s_st}).",
                    "mathematical_tests": "Orthogonal 2D Plot Jitter / simulation disclosure guard applied.",
                    "benign_explanations": "Benign horizontal scatter jitter or disclosed reproducible simulation.",
                    "repro_cli_cmd": repro_cmd,
                }
            )
    return out


def run_preflight(
    targets: str | Path | Sequence[str | Path],
    *,
    context_text: str = "",
    seeds: Sequence[int] = DEFAULT_SEEDS,
    max_offset: int = DEFAULT_MAX_OFFSET,
    fwer_threshold: float = DEFAULT_FWER_THRESHOLD,
    max_files: int = DEFAULT_MAX_FILES,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    report_md_path: str | Path | None = None,
    json_out_path: str | Path | None = None,
    multiqc_json_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run unified offline pre-submission preflight across one or more files or directories."""
    t_start = time.perf_counter()
    if isinstance(targets, (str, Path)):
        target_list: list[str | Path] = [targets]
    else:
        target_list = list(targets)

    safe_md_out = validate_safe_output_path(report_md_path) if report_md_path is not None else None
    safe_json_out = validate_safe_output_path(json_out_path) if json_out_path is not None else None
    safe_mqc_out = validate_safe_output_path(multiqc_json_path) if multiqc_json_path is not None else None

    explicit_target_resolved: set[Path] = set()
    for raw_t in target_list:
        tp_chk = Path(str(raw_t)).expanduser()
        if tp_chk.exists():
            explicit_target_resolved.add(tp_chk.resolve())

    excluded_paths: set[Path] = set()
    for out_p in (safe_md_out, safe_json_out, safe_mqc_out):
        if out_p is None:
            continue
        res_out = out_p.resolve() if out_p.exists() else (out_p.parent.resolve() / out_p.name)
        if res_out in explicit_target_resolved:
            raise SourceSecurityError(
                f"Output receipt path collides with explicit input target: {out_p.name}"
            )
        if out_p.exists():
            excluded_paths.add(res_out)

    discovered, skipped_files = _collect_preflight_files(
        target_list,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
        excluded_resolved_paths=excluded_paths,
    )
    sibling_sim_map = _collect_sibling_simulation_disclosures(discovered)

    all_findings: list[dict[str, Any]] = []
    files_inventory: list[dict[str, Any]] = []

    for fp, rel_label, raw_bytes in discovered:
        suf = fp.suffix.lower()
        file_sha = sha256_bytes(raw_bytes)
        file_findings: list[dict[str, Any]] = []
        q_rel = shlex.quote(rel_label)
        sibling_cue = sibling_sim_map.get(rel_label, "")
        base_sim_ctx = f"{rel_label} {context_text} {sibling_cue}".strip()

        if suf == ".xlsx":
            wb = parse_xlsx_bytes(raw_bytes, filename=rel_label)
            tables, wb_notes = _extract_xlsx_grids_and_notes(wb)

            # Pillar 1: 8-stream PRNG placeholder screening (with Plot Jitter & simulation disclosure guards)
            rng_rep = verify_rng_file(
                fp,
                context_text=f"{base_sim_ctx} {wb_notes}".strip(),
                seeds=seeds,
                max_offset=max_offset,
                fwer_threshold=fwer_threshold,
            )
            file_findings.extend(_collect_rng_file_findings(rng_rep, rel_label, f"openaudit rng-verify {q_rel}"))

            # Pillar 2: OOXML formula-cache desync, residual #DIV/0! / #REF! / #VALUE! / #NAME? errors & summary rows
            pc = run_post_correction_check([wb])
            for fe in pc.get("formula_errors") or []:
                loc = f"{rel_label}::{fe['sheet']}!{fe['ref']}"
                f_expr = f" (formula: ={fe['formula']})" if fe.get("formula") else ""
                file_findings.append(
                    {
                        "file": rel_label,
                        "location": loc,
                        "check_type": "OOXML_FORMULA_ERROR_TOKEN",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Cell {loc}{f_expr} caches spreadsheet error token '{fe['error_token']}'.",
                        "mathematical_tests": "Direct OOXML <c> XML inspection detected residual evaluation error token.",
                        "benign_explanations": "Typically caused by cross-version Excel function prefixes (_xludf.XLOOKUP/MINIFS) or broken sheet references after tab renaming.",
                        "repro_cli_cmd": f"openaudit lint {q_rel} --post-correction-check",
                    }
                )
            for cd in pc.get("formula_cache_desyncs") or []:
                loc = f"{rel_label}::{cd['sheet']}!{cd['ref']}"
                if cd.get("kind") == "MISSING_CACHED_VALUE":
                    obs = f"Cell {loc} contains formula '={cd.get('formula')}' with no cached <v> value."
                    m_txt = "OOXML XML check verified <f> node present while <v> value cache node is absent."
                    ben = "Common when workbooks are generated programmatically (openpyxl/XlsxWriter) without a desktop Excel recalculation pass."
                else:
                    obs = (
                        f"Cell {loc} formula '={cd.get('formula')}' caches {cd.get('cached_value')} "
                        f"while cell inputs recompute to {cd.get('recomputed_value')}."
                    )
                    m_txt = f"Deterministic range/formula evaluation detected cache delta = {cd.get('delta')}."
                    ben = "Occurs when input cells are updated under manual calculation mode without refreshing cached formula outputs."
                file_findings.append(
                    {
                        "file": rel_label,
                        "location": loc,
                        "check_type": "OOXML_FORMULA_CACHE_DESYNC",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": obs,
                        "mathematical_tests": m_txt,
                        "benign_explanations": ben,
                        "repro_cli_cmd": f"openaudit lint {q_rel} --post-correction-check",
                    }
                )
            for sm in pc.get("summary_mismatches") or []:
                loc = f"{rel_label}::{sm['sheet']}!{sm['ref']}"
                file_findings.append(
                    {
                        "file": rel_label,
                        "location": loc,
                        "check_type": "OOXML_SUMMARY_ROW_MISMATCH",
                        "verdict": "DISCREPANCY",
                        "exempted_by": [],
                        "observed_facts": f"Summary {sm['metric']} cell {loc} prints {sm['reported']} across {sm['n_replicates']} replicate rows above it.",
                        "mathematical_tests": (
                            f"Recomputed {sm['metric']} from contiguous replicate block = "
                            f"{sm.get('recomputed', sm.get('recomputed_sample_sd'))}."
                        ),
                        "benign_explanations": "Compatible with excluded outlier replicates not removed from the sheet or summary values copied prior to final replicate entry.",
                        "repro_cli_cmd": f"openaudit lint {q_rel} --post-correction-check",
                    }
                )
            for pw in pc.get("population_sd_warnings") or []:
                if pw.get("sheet") and pw.get("ref"):
                    loc = f"{rel_label}::{pw['sheet']}!{pw['ref']}"
                    file_findings.append(
                        {
                            "file": rel_label,
                            "location": loc,
                            "check_type": "OOXML_POPULATION_SD_CONVENTION",
                            "verdict": VERDICT_BENIGN_EXEMPT,
                            "exempted_by": [BENIGN_GUARD_DUAL_DENOMINATOR],
                            "observed_facts": f"Summary SD cell {loc} prints {pw.get('reported')}.",
                            "mathematical_tests": f"Matches population SD denominator N ({pw.get('recomputed_pop_sd')}) rather than sample SD N-1 ({pw.get('recomputed_sample_sd')}).",
                            "benign_explanations": "Consistent with numpy.std(..., ddof=0) or Excel STDEV.P convention.",
                            "repro_cli_cmd": f"openaudit lint {q_rel} --post-correction-check",
                        }
                    )

            # Pillar 3: 2D tables + inline statistical triplets in text notes
            for tbl in tables:
                file_findings.extend(_audit_2d_table(tbl, rel_label))
            file_findings.extend(_audit_inline_stat_triplets(wb_notes, rel_label))

        elif suf in {".csv", ".tsv"}:
            delim = "\t" if suf == ".tsv" else ","
            raw_txt = raw_bytes.decode("utf-8-sig", errors="replace")
            if "\x00" in raw_txt:
                raise SourceSecurityError(f"Forbidden NUL byte in {rel_label}")

            comment_notes: list[str] = []
            data_lines: list[str] = []
            for ln in raw_txt.splitlines():
                if ln.lstrip().startswith("#"):
                    comment_notes.append(ln.lstrip("#").strip())
                else:
                    data_lines.append(ln)

            try:
                rows_csv = [
                    [c.strip() for c in r]
                    for r in csv.reader(io.StringIO("\n".join(data_lines)), delimiter=delim)
                    if any(c.strip() for c in r)
                ]
            except csv.Error as exc:
                raise SourceSecurityError(f"Malformed CSV/TSV in {rel_label}: {exc}") from exc

            non_num_cells = " ".join(
                c for r in rows_csv[:30] for c in r if c and not _STRICT_NUM_RE.match(c.rstrip("%"))
            )[:4000]
            csv_sim_ctx = f"{base_sim_ctx} {' '.join(comment_notes)} {non_num_cells}".strip()

            rng_rep = verify_rng_file(
                fp,
                context_text=csv_sim_ctx,
                seeds=seeds,
                max_offset=max_offset,
                fwer_threshold=fwer_threshold,
            )
            file_findings.extend(_collect_rng_file_findings(rng_rep, rel_label, f"openaudit rng-verify {q_rel}"))

            if rows_csv:
                file_findings.extend(
                    _audit_2d_table(
                        {"title": fp.name, "footnote": " ".join(comment_notes), "rows": rows_csv},
                        rel_label,
                    )
                )
            file_findings.extend(_audit_inline_stat_triplets(raw_txt, rel_label))

        elif suf in {".xml", ".jats", ".html", ".htm"}:
            raw_txt = raw_bytes.decode("utf-8-sig", errors="replace")
            tables_jh, prose_jh = _parse_jats_or_html(raw_txt, rel_label)
            for tbl in tables_jh:
                tbl_local_ctx = f"{base_sim_ctx} {tbl.get('title', '')} {tbl.get('footnote', '')} {tbl.get('local_context', '')}".strip()
                file_findings.extend(
                    _audit_2d_table(
                        tbl,
                        rel_label,
                        check_embedded_prng=True,
                        sim_context=tbl_local_ctx,
                    )
                )
            file_findings.extend(_audit_inline_stat_triplets(prose_jh, rel_label))

        else:
            # .md, .tex, .txt
            raw_txt = raw_bytes.decode("utf-8-sig", errors="replace")
            if "\x00" in raw_txt:
                raise SourceSecurityError(f"Forbidden NUL byte in {rel_label}")
            tables_mt, prose_mt = _parse_markdown_or_latex(raw_txt, is_tex=(suf == ".tex"))
            for tbl in tables_mt:
                tbl_local_ctx = f"{base_sim_ctx} {tbl.get('title', '')} {tbl.get('footnote', '')} {tbl.get('local_context', '')}".strip()
                file_findings.extend(
                    _audit_2d_table(
                        tbl,
                        rel_label,
                        check_embedded_prng=True,
                        sim_context=tbl_local_ctx,
                    )
                )
            file_findings.extend(_audit_inline_stat_triplets(prose_mt, rel_label))

        d_cnt = sum(1 for f in file_findings if f["verdict"] == "DISCREPANCY")
        e_cnt = sum(1 for f in file_findings if f["verdict"] == VERDICT_BENIGN_EXEMPT)
        c_cnt = sum(1 for f in file_findings if f["verdict"] == VERDICT_CONSISTENT)
        files_inventory.append(
            {
                "path": rel_label,
                "format": suf.lstrip("."),
                "size_bytes": len(raw_bytes),
                "sha256": file_sha,
                "discrepancy_count": d_cnt,
                "benign_exempt_count": e_cnt,
                "consistent_count": c_cnt,
            }
        )
        all_findings.extend(file_findings)

    total_disc = sum(1 for f in all_findings if f["verdict"] == "DISCREPANCY")
    total_ex = sum(1 for f in all_findings if f["verdict"] == VERDICT_BENIGN_EXEMPT)
    total_cons = sum(1 for f in all_findings if f["verdict"] == VERDICT_CONSISTENT)
    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

    receipt: dict[str, Any] = {
        "schema": PREFLIGHT_SCHEMA,
        "checked_utc": _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "air_gapped_zero_egress": True,
        "egress_bytes": 0,
        "status": PREFLIGHT_STATUS_PASS if total_disc == 0 else PREFLIGHT_STATUS_DISCREPANCY,
        "exit_code": 0 if total_disc == 0 else 1,
        "files_scanned": len(files_inventory),
        "files_skipped": len(skipped_files),
        "total_bytes_scanned": sum(f["size_bytes"] for f in files_inventory),
        "elapsed_ms": elapsed_ms,
        "discrepancy_count": total_disc,
        "benign_exempt_count": total_ex,
        "consistent_count": total_cons,
        "epistemic_scope": (
            "Protective pre-submission self-check reporting objective arithmetic, rounding-interval, "
            "PRNG-stream, and container-structure observations only (ROUND_HALF_UP / ROUND_HALF_EVEN; "
            "N-1 / N). Contains zero intent inference."
        ),
        "files_inventory": files_inventory,
        "skipped_files": skipped_files,
        "findings": all_findings,
    }

    if safe_md_out is not None:
        safe_md_out.parent.mkdir(parents=True, exist_ok=True)
        if safe_md_out.is_symlink():
            raise SourceSecurityError(f"Refusing to overwrite symlink: {safe_md_out}")
        safe_md_out.write_text(render_preflight_markdown(receipt), encoding="utf-8")

    if safe_json_out is not None:
        import json

        safe_json_out.parent.mkdir(parents=True, exist_ok=True)
        if safe_json_out.is_symlink():
            raise SourceSecurityError(f"Refusing to overwrite symlink: {safe_json_out}")
        safe_json_out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if safe_mqc_out is not None:
        import json

        safe_mqc_out.parent.mkdir(parents=True, exist_ok=True)
        if safe_mqc_out.is_symlink():
            raise SourceSecurityError(f"Refusing to overwrite symlink: {safe_mqc_out}")
        mqc_doc = build_multiqc_custom_content(receipt)
        safe_mqc_out.write_text(json.dumps(mqc_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return receipt


def build_multiqc_custom_content(receipt: Mapping[str, Any]) -> dict[str, Any]:
    """Build declarative MultiQC Custom Content (`*_mqc.json`) table dictionary (zero third-party/GPL deps)."""
    data_rows: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(receipt.get("files_inventory") or [], start=1):
        sample_key = str(item["path"])
        if sample_key in data_rows:
            sample_key = f"{sample_key}#{idx}"
        d_cnt = int(item["discrepancy_count"])
        data_rows[sample_key] = {
            "status": "PASS" if d_cnt == 0 else "ACTION_NEEDED",
            "format": str(item["format"]),
            "discrepancy_count": d_cnt,
            "benign_exempt_count": int(item["benign_exempt_count"]),
            "consistent_count": int(item["consistent_count"]),
            "size_bytes": int(item["size_bytes"]),
            "sha256_prefix": str(item["sha256"])[:16],
        }
    return {
        "id": "openaudit_preflight",
        "section_name": "OpenAudit Pre-Submission Deterministic QC",
        "description": (
            "Offline zero-dependency source-data and statistical consistency check "
            "(8-stream PRNG screen, OOXML formula/cache check, test-statistic p-values, GRIM/GRIMMER, SEM CR/AVE)."
        ),
        "plot_type": "table",
        "pconfig": {
            "id": "openaudit_preflight_table",
            "title": "OpenAudit Pre-Submission Artifact Inventory",
        },
        "headers": {
            "status": {"title": "QC Status", "description": "Deterministic pre-submission check outcome"},
            "format": {"title": "Format", "description": "Detected container format"},
            "discrepancy_count": {
                "title": "Discrepancies",
                "description": "High-certainty arithmetic, formula, or undeclared PRNG discrepancies",
                "format": "{:,.0f}",
            },
            "benign_exempt_count": {
                "title": "Benign Exempt",
                "description": "Items exempted under B1..B7 domain conventions",
                "format": "{:,.0f}",
            },
            "consistent_count": {
                "title": "Consistent",
                "description": "Items verified consistent across dual rounding",
                "format": "{:,.0f}",
            },
            "size_bytes": {"title": "Bytes", "description": "Artifact byte length", "format": "{:,.0f}"},
            "sha256_prefix": {
                "title": "SHA-256 (16c)",
                "description": "Leading 16 hex characters of local SHA-256 digest",
            },
        },
        "data": data_rows,
    }


def render_preflight_compact(receipt: Mapping[str, Any]) -> str:
    """Render concise single-line-per-finding output for `PRE_COMMIT=1` and CI logs."""
    verdict_tag = "PASS" if receipt.get("status") == PREFLIGHT_STATUS_PASS else "ACTION_NEEDED"
    lines = [
        (
            f"[openaudit-preflight] {verdict_tag} | files={receipt.get('files_scanned', 0)} | "
            f"discrepancy={receipt.get('discrepancy_count', 0)} | "
            f"benign_exempt={receipt.get('benign_exempt_count', 0)} | "
            f"consistent={receipt.get('consistent_count', 0)} | "
            f"elapsed={receipt.get('elapsed_ms', 0)}ms"
        )
    ]
    for f in receipt.get("findings") or []:
        if f.get("verdict") == "DISCREPANCY":
            repro = f" (repro: {f['repro_cli_cmd']})" if f.get("repro_cli_cmd") else ""
            lines.append(f"{f['location']}: [DISCREPANCY] {f['check_type']} — {f['observed_facts']}{repro}")
    return "\n".join(lines) + "\n"


def render_preflight_markdown(receipt: Mapping[str, Any]) -> str:
    """Render an epistemically neutral Markdown `Pre-Submission Self-Check Receipt` with SHA-256 inventory."""
    status = str(receipt.get("status") or PREFLIGHT_STATUS_PASS)
    badge = "PASS (Exit 0 — Ready for Submission)" if status == PREFLIGHT_STATUS_PASS else "ACTION NEEDED (Exit 1 — Verify Highlighted Items Before Submission)"
    lines: list[str] = [
        PREFLIGHT_RECEIPT_MARKER,
        "# OpenAudit Pre-Submission Self-Check Receipt",
        "",
        f"- **Preflight Verdict**: `{badge}`",
        "- **Execution Mode**: `100% Local Offline Standard Library · 0 Bytes Uploaded`",
        f"- **Checked UTC**: `{receipt.get('checked_utc', '')}` (`{receipt.get('elapsed_ms', 0)} ms`)",
        f"- **Artifacts Scanned**: `{receipt.get('files_scanned', 0)}` file(s) (`{receipt.get('total_bytes_scanned', 0):,}` bytes)",
        (
            f"- **Verification Counts**: `DISCREPANCY = {receipt.get('discrepancy_count', 0)}` | "
            f"`BENIGN_EXEMPT = {receipt.get('benign_exempt_count', 0)}` | "
            f"`CONSISTENT = {receipt.get('consistent_count', 0)}`"
        ),
        f"- **Epistemic Boundary**: {receipt.get('epistemic_scope', '')}",
        "",
        "## 1. Audited Artifact SHA-256 Inventory",
        "",
    ]

    inv = receipt.get("files_inventory") or []
    if not inv:
        lines.append("- *(No matching `.xlsx / .csv / .tsv / .xml / .html / .md / .tex / .txt` artifacts found)*")
    else:
        lines.extend(
            [
                "| File | Format | Bytes | SHA-256 | Discrepancies | Benign Exempt | Consistent |",
                "| :--- | :--- | ---: | :--- | ---: | ---: | ---: |",
            ]
        )
        for item in inv:
            sha_short = f"{str(item['sha256'])[:16]}...{str(item['sha256'])[-8:]}"
            lines.append(
                f"| `{item['path']}` | `{item['format']}` | {item['size_bytes']:,} | `{sha_short}` | "
                f"{item['discrepancy_count']} | {item['benign_exempt_count']} | {item['consistent_count']} |"
            )
    lines.append("")

    findings = list(receipt.get("findings") or [])
    actionable = [f for f in findings if f.get("verdict") in ("DISCREPANCY", VERDICT_BENIGN_EXEMPT)]
    lines.append("## 2. Three-Part Verification Checklist")
    lines.append("")
    if not actionable:
        lines.append(
            "- All scanned tables, spreadsheet formulas, numeric columns, and inline statistical triplets passed "
            "deterministic consistency checks (`0` discrepancies)."
        )
        lines.append("")
        return "\n".join(lines) + "\n"

    order = {"DISCREPANCY": 0, VERDICT_BENIGN_EXEMPT: 1, VERDICT_CONSISTENT: 2}
    actionable.sort(key=lambda x: order.get(str(x.get("verdict")), 9))

    for idx, f in enumerate(actionable, start=1):
        lines.append(f"### {idx}. [{f['verdict']}] {f['check_type']} — `{f['location']}`")
        ex_by = f.get("exempted_by") or []
        if ex_by:
            lines.append(f"- **Benign Domain Convention Guard**: `{', '.join(str(g) for g in ex_by)}`")
        lines.append(f"- **1. Observed Facts**: {f['observed_facts']}")
        lines.append(f"- **2. Deterministic Mathematical / Container Check**: {f['mathematical_tests']}")
        lines.append(f"- **3. Candidate Benign Technical Explanations**: {f['benign_explanations']}")
        if f.get("repro_cli_cmd"):
            lines.append(f"- **Local Reproduction (`< 0.1s` stdlib)**: `{f['repro_cli_cmd']}`")
        lines.append("")

    return "\n".join(lines) + "\n"
