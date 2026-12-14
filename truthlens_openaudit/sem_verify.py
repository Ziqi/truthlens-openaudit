# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic pure-stdlib SEM measurement-model CR / AVE closed-interval verifier (`sem_verify`).

100% Python >= 3.10 standard library (`csv`, `decimal`, `io`, `json`, `os`, `re`, `stat`, `pathlib`) only.

Verifies Structural Equation Modeling (CB-SEM / CFA / PLS-SEM) reflective construct tables:
  1. Full-Loading Mode (`loadings` lambda_1..lambda_k provided):
     - Exact 50-digit `Decimal` rounding-preimage intervals under `ROUND_HALF_UP` and `ROUND_HALF_EVEN`.
     - Exact attainable closed intervals for Average Variance Extracted:
         AVE(lambda) = (1 / k) * sum_{i=1}^k lambda_i^2
       and Fornell-Larcker / Joreskog Composite Reliability (`rho_c`):
         CR(lambda)  = (sum_{i=1}^k lambda_i)^2 / ((sum_{i=1}^k lambda_i)^2 + sum_{i=1}^k (1 - lambda_i^2))
     - Joint `(CR, AVE)` simultaneous feasibility check over `{lambda in prod [l_i, u_i] : AVE(lambda) in I_AVE}`
       using exact piecewise-linear water-filling for `S_max(Q)` and concave secant-chord fractional knapsack
       for `S_min(Q)`.
     - Diagnostic alternative-formula triage: CR/AVE column swap, standardized Cronbach's alpha reported in CR
       column, single-item exclusion (`k - 1` subset after item deletion), single-loading digit typo, truncation
       rounding, and implied correlated-uniqueness sum `2 * sum_{i<j} cov(e_i, e_j)`.
  2. Summary-Envelope Mode (`k`, `reported_cr`, `reported_ave` without item loadings):
     - Exact Cauchy-Schwarz / Spearman-Brown upper bound `CR <= (k * AVE) / (1 + (k - 1) * AVE)` (valid for all
       `lambda in [-1, 1]^k`) and non-negative loading lower bound `S_min(Q) = floor(Q) + sqrt(Q - floor(Q))`.
  3. Hard-Negative Guards:
     - Rejects constructs with `k < 2` as `SEM_INPUT_ERROR` and any loading preimage strictly exceeding
       `|lambda_i| > 1` as `SEM_EXEMPT_UNSTANDARDIZED` (e.g., unstandardized regression `B`, Odds Ratios,
       Hazard Ratios, or `t`-stats).
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import stat
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.ooxml import MAX_UPLOAD_FILE_BYTES, SourceSecurityError, parse_xlsx_bytes, sha256_bytes

SEM_STATUS_CONSISTENT = "SEM_CONSISTENT"
SEM_STATUS_ROUNDING_DEPENDENT = "SEM_ROUNDING_DEPENDENT"
SEM_STATUS_ALT_FORMULA = "SEM_ALTERNATIVE_FORMULA_CANDIDATE"
SEM_STATUS_DISCREPANCY = "SEM_DISCREPANCY"
SEM_STATUS_EXEMPT_UNSTANDARDIZED = "SEM_EXEMPT_UNSTANDARDIZED"
SEM_STATUS_INPUT_ERROR = "SEM_INPUT_ERROR"

MAX_CONSTRUCT_ITEMS = 500
MAX_SCAN_CONSTRUCTS = 256
MAX_TOTAL_LOADINGS_BUDGET = 4000
MAX_LABEL_LEN = 240

_DEC_STR_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_MD_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")

_HARD_NEGATIVE_HEADER_RE = re.compile(
    r"\b(?:odds\s*ratio|hazard\s*ratio|unstandardized|std\.?\s*err(?:or)?|p[\s_-]*val(?:ue)?|"
    r"t[\s_-]*stat(?:istic)?|z[\s_-]*stat(?:istic)?|chi[\s_-]*square|vif)\b",
    re.IGNORECASE,
)

SEM_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Correlated indicator error terms (e.g., post-hoc Modification Index residual covariances cov(e_i, e_j) != 0 in AMOS, lavaan, or Mplus) alter the denominator of Joreskog's rho_c relative to uncorrelated uniquenesses sum(1 - lambda_i^2).",
    "PLS-SEM software (e.g., SmartPLS 4) outputs both Dijkstra-Henseler rho_A and Joreskog composite reliability rho_c alongside Cronbach's alpha; reporting rho_A or Cronbach's alpha under a generic 'CR' header produces systematic numerical differences.",
    "Multi-factor cross-loadings in ESEM or correlated-factor CFA alter indicator communalities so error variance theta_i differs from 1 - lambda_i^2.",
    "Summary reliability rows computed after dropping a low-loading indicator during model respecification may accidentally retain the removed indicator row in the printed loading table.",
    "In summary-only (k, CR, AVE) mode without item loadings, the lower envelope bound assumes non-negative (or reverse-recoded positive) standardized loadings.",
)


def _read_regular_file_bounded(path: Path, max_bytes: int = MAX_UPLOAD_FILE_BYTES) -> bytes:
    """TOCTOU-safe regular file reader rejecting symlinks, FIFOs/devices, and oversized files."""
    if path.is_symlink():
        raise SourceSecurityError(f"Symlink target rejected: {path}")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise SourceSecurityError(f"Unable to open regular non-symlink file {path}: {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SourceSecurityError(f"Target must be a regular non-symlink file: {path}")
        if st.st_size > max_bytes:
            raise SourceSecurityError(f"File exceeds {max_bytes} byte limit: {path.name}")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise SourceSecurityError(f"File exceeds {max_bytes} byte limit: {path.name}")
        return b"".join(chunks)
    finally:
        os.close(fd)


def _parse_decimal_token(raw: Any, field_name: str) -> tuple[Decimal, int, Decimal, int]:
    """Parse a strict decimal string (preserving trailing zeros & APA `.84` leading-dot notation).

    Returns `(value, decimals_count, half_ulp, last_digit)`.
    Rejects `float` and `bool` so trailing zeros (e.g. `"0.80"`) are never silently stripped.
    """
    if isinstance(raw, bool) or isinstance(raw, float):
        raise ValueError(
            f"{field_name} must be a decimal string preserving trailing zeros (e.g. '0.80'), not {type(raw).__name__}"
        )
    if isinstance(raw, int):
        s = str(raw)
    elif isinstance(raw, Decimal):
        s = format(raw, "f")
    elif isinstance(raw, str):
        s = raw.strip().replace("\u2212", "-")
    else:
        raise ValueError(f"Unsupported type for {field_name}: {type(raw).__name__}")

    if not s or len(s) > 64 or not _DEC_STR_RE.match(s):
        raise ValueError(f"Invalid decimal string for {field_name}: {raw!r}")

    # Normalize APA leading-dot '.84' / '-.84' -> '0.84' / '-0.84'
    if s.startswith("."):
        s_norm = "0" + s
    elif s.startswith("+.") or s.startswith("-."):
        s_norm = s[0] + "0" + s[1:]
    else:
        s_norm = s

    if "." in s_norm:
        frac = s_norm.split(".", 1)[1]
        d_count = len(frac)
        digits_only = s_norm.lstrip("+-").replace(".", "")
    else:
        d_count = 0
        digits_only = s_norm.lstrip("+-")

    if d_count > 18:
        raise ValueError(f"{field_name} exceeds maximum 18 decimal places: {raw!r}")

    with localcontext() as ctx:
        ctx.prec = 50
        try:
            val = Decimal(s_norm)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid Decimal token for {field_name}: {raw!r}") from exc
        if not val.is_finite():
            raise ValueError(f"Non-finite Decimal token for {field_name}: {raw!r}")
        half_ulp = Decimal(5) * (Decimal(10) ** (-(d_count + 1)))
        last_digit = int(digits_only[-1]) if digits_only else 0
        return val, d_count, half_ulp, last_digit


def _target_preimage_bounds(
    val: Decimal,
    half_ulp: Decimal,
    last_digit: int,
    mode: str,
    *,
    clamp_lo: Decimal = Decimal(0),
    clamp_hi: Decimal = Decimal(1),
) -> tuple[Decimal, bool, Decimal, bool] | None:
    """Exact preimage `(lo, lo_closed, hi, hi_closed)` of a rounded metric in `[clamp_lo, clamp_hi]`."""
    with localcontext() as ctx:
        ctx.prec = 50
        if mode == "half_up":
            if val > 0:
                lo, lo_c = val - half_ulp, True
                hi, hi_c = val + half_ulp, False
            elif val < 0:
                lo, lo_c = val - half_ulp, False
                hi, hi_c = val + half_ulp, True
            else:
                lo, lo_c = -half_ulp, False
                hi, hi_c = half_ulp, False
        elif mode == "half_even":
            is_even = (last_digit % 2) == 0
            lo, lo_c = val - half_ulp, is_even
            hi, hi_c = val + half_ulp, is_even
        elif mode == "trunc":
            step = half_ulp * Decimal(2)
            if val >= 0:
                lo, lo_c = val, True
                hi, hi_c = val + step, False
            else:
                lo, lo_c = val - step, False
                hi, hi_c = val, True
        else:
            raise ValueError(f"Unsupported rounding mode: {mode}")

        if lo < clamp_lo:
            lo = clamp_lo
            lo_c = True
        if hi > clamp_hi:
            hi = clamp_hi
            hi_c = True
        if lo > hi or (lo == hi and not (lo_c and hi_c)):
            return None
        return lo, lo_c, hi, hi_c


def _intervals_intersect(
    a: tuple[Decimal, bool, Decimal, bool] | None,
    b: tuple[Decimal, bool, Decimal, bool] | None,
) -> tuple[Decimal, bool, Decimal, bool] | None:
    """Exact intersection of two intervals with explicit open/closed endpoints."""
    if a is None or b is None:
        return None
    a_lo, a_lc, a_hi, a_hc = a
    b_lo, b_lc, b_hi, b_hc = b
    if a_lo > b_lo:
        lo, lc = a_lo, a_lc
    elif b_lo > a_lo:
        lo, lc = b_lo, b_lc
    else:
        lo, lc = a_lo, (a_lc and b_lc)

    if a_hi < b_hi:
        hi, hc = a_hi, a_hc
    elif b_hi < a_hi:
        hi, hc = b_hi, b_hc
    else:
        hi, hc = a_hi, (a_hc and b_hc)

    if lo > hi or (lo == hi and not (lc and hc)):
        return None
    return lo, lc, hi, hc


def _cr_from_sum_and_sumsq(s_val: Decimal, q_val: Decimal, k: int) -> Decimal:
    """Compute `CR = S^2 / (S^2 + k - Q)` in 50-digit `Decimal` arithmetic."""
    with localcontext() as ctx:
        ctx.prec = 50
        s2 = s_val * s_val
        err_sum = Decimal(k) - q_val
        if err_sum < Decimal(0):
            err_sum = Decimal(0)
        denom = s2 + err_sum
        if denom <= Decimal(0):
            return Decimal(0)
        return s2 / denom


def _exact_waterfill_s_max(a_list: Sequence[Decimal], b_list: Sequence[Decimal], q_target: Decimal) -> Decimal:
    """Exact O(k log k) global maximum of `sum_{i=1}^k sqrt(q_i)` over `q_i in [a_i, b_i], sum q_i = q_target`."""
    with localcontext() as ctx:
        ctx.prec = 50
        q_min = sum(a_list, Decimal(0))
        q_max = sum(b_list, Decimal(0))
        if q_target <= q_min:
            return sum((x.sqrt() for x in a_list), Decimal(0))
        if q_target >= q_max:
            return sum((x.sqrt() for x in b_list), Decimal(0))

        # Single O(k log k) event sweep across breakpoint deltas: Phi'(tau) increases by +1 at a_i and -1 at b_i
        events: dict[Decimal, int] = {}
        for ai, bi in zip(a_list, b_list, strict=True):
            if bi > ai:
                events[ai] = events.get(ai, 0) + 1
                events[bi] = events.get(bi, 0) - 1

        pts = sorted(events)
        tau_star = pts[-1]
        cur_phi = q_min
        active_slope = 0
        for idx in range(len(pts) - 1):
            t0, t1 = pts[idx], pts[idx + 1]
            active_slope += events[t0]
            next_phi = cur_phi + Decimal(active_slope) * (t1 - t0)
            if cur_phi <= q_target <= next_phi:
                if active_slope > 0:
                    tau_star = t0 + (q_target - cur_phi) / Decimal(active_slope)
                else:
                    tau_star = t0
                break
            cur_phi = next_phi

        s_max = Decimal(0)
        for ai, bi in zip(a_list, b_list, strict=True):
            qi = ai if tau_star <= ai else (bi if tau_star >= bi else tau_star)
            s_max += qi.sqrt()
        return s_max


def _sound_chord_s_min(
    l_list: Sequence[Decimal],
    u_list: Sequence[Decimal],
    a_list: Sequence[Decimal],
    b_list: Sequence[Decimal],
    q_target: Decimal,
) -> Decimal:
    """Sound global lower bound on `min sum_{i=1}^k sqrt(q_i)` over `q_i in [a_i, b_i], sum q_i = q_target`.

    Replaces `sqrt(q_i)` on `[l_i^2, u_i^2]` by its concave secant chord `l_i + (q_i - l_i^2) / (u_i + l_i) <= sqrt(q_i)`
    and solves the resulting continuous fractional knapsack exactly in descending order of `(u_i + l_i)`.
    """
    with localcontext() as ctx:
        ctx.prec = 50
        rem = q_target - sum(a_list, Decimal(0))
        base_s = sum(l_list, Decimal(0))
        if rem <= Decimal(0):
            return base_s
        items = sorted(
            range(len(l_list)),
            key=lambda idx: u_list[idx] + l_list[idx],
            reverse=True,
        )
        ans = base_s
        for idx in items:
            cap = b_list[idx] - a_list[idx]
            if cap <= Decimal(0):
                continue
            denom = u_list[idx] + l_list[idx]
            if denom <= Decimal(0):
                return Decimal(0)
            take = cap if rem >= cap else rem
            ans += take / denom
            rem -= take
            if rem <= Decimal(0):
                break
        return ans


def verify_sem_summary_envelope(
    k: int,
    *,
    reported_cr: str,
    reported_ave: str,
    label: str = "Construct",
    allow_negative_loadings: bool = False,
) -> dict[str, Any]:
    """Verify summary-only SEM construct row `(k, reported_cr, reported_ave)` via Cauchy-Schwarz bounds."""
    label = str(label)[:MAX_LABEL_LEN]
    if isinstance(k, bool) or not isinstance(k, int) or k < 2 or k > MAX_CONSTRUCT_ITEMS:
        return {
            "label": label,
            "mode": "SUMMARY_ENVELOPE",
            "status": SEM_STATUS_INPUT_ERROR,
            "error": f"k must be an integer in [2, {MAX_CONSTRUCT_ITEMS}]; received {k!r}",
        }
    try:
        cr_val, cr_d, cr_h, cr_last = _parse_decimal_token(reported_cr, "reported_cr")
        ave_val, ave_d, ave_h, ave_last = _parse_decimal_token(reported_ave, "reported_ave")
    except ValueError as exc:
        return {
            "label": label,
            "mode": "SUMMARY_ENVELOPE",
            "status": SEM_STATUS_INPUT_ERROR,
            "error": str(exc),
        }

    with localcontext() as ctx:
        ctx.prec = 50
        if not (Decimal(0) < cr_val <= Decimal(1)) or not (Decimal(0) < ave_val <= Decimal(1)):
            return {
                "label": label,
                "mode": "SUMMARY_ENVELOPE",
                "status": SEM_STATUS_INPUT_ERROR,
                "error": "reported_cr and reported_ave must lie in (0, 1]",
            }

        k_dec = Decimal(k)
        mode_verdicts: dict[str, bool] = {}
        env_ranges: dict[str, list[str]] = {}

        for rmode in ("half_up", "half_even"):
            ave_iv = _target_preimage_bounds(ave_val, ave_h, ave_last, rmode)
            cr_iv = _target_preimage_bounds(cr_val, cr_h, cr_last, rmode)
            if ave_iv is None or cr_iv is None:
                mode_verdicts[rmode] = False
                continue
            ave_lo, ave_lc, ave_hi, ave_hc = ave_iv

            # Exact Cauchy-Schwarz Spearman-Brown upper bound: CR_max = (k * AVE_hi) / (1 + (k - 1) * AVE_hi)
            cr_upper = (k_dec * ave_hi) / (Decimal(1) + (k_dec - Decimal(1)) * ave_hi)
            cr_uc = ave_hc

            if allow_negative_loadings:
                cr_lower = Decimal(0)
                cr_lc = True
            else:
                q_lo = k_dec * ave_lo
                m_int = int(q_lo.to_integral_value(rounding="ROUND_FLOOR"))
                m_int = max(0, min(k, m_int))
                rem_q = max(Decimal(0), q_lo - Decimal(m_int))
                s_min = Decimal(m_int) + rem_q.sqrt()
                cr_lower = _cr_from_sum_and_sumsq(s_min, q_lo, k)
                cr_lc = ave_lc

            att_iv = (cr_lower, cr_lc, cr_upper, cr_uc)
            mode_verdicts[rmode] = _intervals_intersect(att_iv, cr_iv) is not None
            env_ranges[rmode] = [f"{cr_lower:.6f}", f"{cr_upper:.6f}"]

        hu_ok = mode_verdicts.get("half_up", False)
        he_ok = mode_verdicts.get("half_even", False)
        diagnostics: list[str] = []

        # Check CR/AVE column swap: AVE <= CR always holds when k >= 2 and CR >= AVE for equal loadings;
        # specifically test if swapping reported_cr and reported_ave satisfies the Cauchy-Schwarz envelope!
        if not hu_ok and not he_ok:
            swapped_upper = (k_dec * min(Decimal(1), cr_val + cr_h)) / (
                Decimal(1) + (k_dec - Decimal(1)) * min(Decimal(1), cr_val + cr_h)
            )
            q_sw_lo = k_dec * max(Decimal(0), cr_val - cr_h)
            m_sw = max(0, min(k, int(q_sw_lo.to_integral_value(rounding="ROUND_FLOOR"))))
            s_sw_min = Decimal(m_sw) + max(Decimal(0), q_sw_lo - Decimal(m_sw)).sqrt()
            swapped_lower = _cr_from_sum_and_sumsq(s_sw_min, q_sw_lo, k)
            if swapped_lower <= ave_val + ave_h and ave_val - ave_h <= swapped_upper and ave_val > cr_val:
                diagnostics.append("cr_ave_column_swap_candidate")

        if hu_ok and he_ok:
            status = SEM_STATUS_CONSISTENT
        elif hu_ok or he_ok:
            status = SEM_STATUS_ROUNDING_DEPENDENT
        elif diagnostics:
            status = SEM_STATUS_ALT_FORMULA
        else:
            status = SEM_STATUS_DISCREPANCY

        disp_env = env_ranges.get("half_up") or ["0.000000", "1.000000"]
        safe_lbl = str(label)[:MAX_LABEL_LEN]
        return {
            "label": safe_lbl,
            "mode": "SUMMARY_ENVELOPE",
            "status": status,
            "k": k,
            "reported_cr": str(reported_cr).strip(),
            "reported_ave": str(reported_ave).strip(),
            "decimals_cr": cr_d,
            "decimals_ave": ave_d,
            "cr_feasible_envelope_given_ave": disp_env,
            "rounding_verdicts": {
                "ROUND_HALF_UP": hu_ok,
                "ROUND_HALF_EVEN": he_ok,
            },
            "diagnostics": diagnostics,
            "epistemic_three_part_note": {
                "observed_facts": (
                    f"Construct '{safe_lbl}' reports k={k} indicators, CR={str(reported_cr).strip()}, and "
                    f"AVE={str(reported_ave).strip()}."
                ),
                "mathematical_tests": (
                    f"Evaluated exact 50-digit Decimal Cauchy-Schwarz Spearman-Brown upper bound "
                    f"CR <= (k*AVE)/(1+(k-1)*AVE) and non-negative simplex boundary lower bound -> attainable "
                    f"uncorrelated-error standardized CR in [{disp_env[0]}, {disp_env[1]}] under "
                    f"ROUND_HALF_UP ({hu_ok}) and ROUND_HALF_EVEN ({he_ok})."
                ),
                "benign_explanations": list(SEM_BENIGN_EXPLANATIONS),
            },
        }


def verify_sem_construct(
    loadings: Sequence[str] | None = None,
    *,
    reported_cr: str | None = None,
    reported_ave: str | None = None,
    k: int | None = None,
    label: str = "Construct",
) -> dict[str, Any]:
    """Verify a single SEM construct from standardized factor loadings (or summary `(k, CR, AVE)` envelope)."""
    label = str(label)[:MAX_LABEL_LEN]
    if loadings is None or len(loadings) == 0:
        if k is not None and reported_cr is not None and reported_ave is not None:
            return verify_sem_summary_envelope(
                k,
                reported_cr=reported_cr,
                reported_ave=reported_ave,
                label=label,
            )
        return {
            "label": label,
            "status": SEM_STATUS_INPUT_ERROR,
            "error": "Provide either 'loadings' (with reported_cr and/or reported_ave) or ('k', 'reported_cr', 'reported_ave').",
        }

    if reported_cr is None and reported_ave is None:
        return {
            "label": label,
            "status": SEM_STATUS_INPUT_ERROR,
            "error": "At least one of 'reported_cr' or 'reported_ave' must be provided.",
        }

    n_items = len(loadings)
    if n_items < 2 or n_items > MAX_CONSTRUCT_ITEMS:
        return {
            "label": label,
            "status": SEM_STATUS_INPUT_ERROR,
            "k": n_items,
            "error": f"SEM construct requires k in [2, {MAX_CONSTRUCT_ITEMS}] standardized loadings; received k={n_items}.",
        }

    parsed_loadings: list[tuple[Decimal, int, Decimal, int]] = []
    for idx, raw_lam in enumerate(loadings):
        try:
            parsed_loadings.append(_parse_decimal_token(raw_lam, f"loadings[{idx}]"))
        except ValueError as exc:
            return {
                "label": label,
                "status": SEM_STATUS_INPUT_ERROR,
                "k": n_items,
                "error": str(exc),
            }

    cr_parsed: tuple[Decimal, int, Decimal, int] | None = None
    ave_parsed: tuple[Decimal, int, Decimal, int] | None = None
    try:
        if reported_cr is not None and str(reported_cr).strip() != "":
            cr_parsed = _parse_decimal_token(reported_cr, "reported_cr")
            if not (Decimal(0) < cr_parsed[0] <= Decimal(1)):
                return {
                    "label": label,
                    "status": SEM_STATUS_INPUT_ERROR,
                    "error": f"reported_cr must lie in (0, 1]; received {reported_cr!r}",
                }
        if reported_ave is not None and str(reported_ave).strip() != "":
            ave_parsed = _parse_decimal_token(reported_ave, "reported_ave")
            if not (Decimal(0) < ave_parsed[0] <= Decimal(1)):
                return {
                    "label": label,
                    "status": SEM_STATUS_INPUT_ERROR,
                    "error": f"reported_ave must lie in (0, 1]; received {reported_ave!r}",
                }
    except ValueError as exc:
        return {
            "label": label,
            "status": SEM_STATUS_INPUT_ERROR,
            "error": str(exc),
        }

    if cr_parsed is None and ave_parsed is None:
        return {
            "label": label,
            "status": SEM_STATUS_INPUT_ERROR,
            "error": "At least one non-empty 'reported_cr' or 'reported_ave' is required.",
        }

    with localcontext() as ctx:
        ctx.prec = 50
        # Hard-negative guard: reject unstandardized coefficients (|lambda_i| - h_i > 1) or all-zero vectors
        for idx, (lam_v, _lam_d, lam_h, _lam_last) in enumerate(parsed_loadings):
            if abs(lam_v) - lam_h > Decimal(1):
                return {
                    "label": label,
                    "mode": "FULL_LOADINGS",
                    "status": SEM_STATUS_EXEMPT_UNSTANDARDIZED,
                    "k": n_items,
                    "reason": (
                        f"Indicator index {idx} ({loadings[idx]!r}) exceeds standardized domain [-1, 1] "
                        "even after rounding allowance; exempted as unstandardized parameter / non-loading."
                    ),
                }

        k_dec = Decimal(n_items)
        has_negative = any(lam_v < Decimal(0) for lam_v, _, _, _ in parsed_loadings)

        # Point estimates evaluated directly at the printed loadings
        s_pt_mag = sum((abs(v) for v, _, _, _ in parsed_loadings), Decimal(0))
        q_pt = sum((v * v for v, _, _, _ in parsed_loadings), Decimal(0))
        ave_point = q_pt / k_dec
        cr_point = _cr_from_sum_and_sumsq(s_pt_mag, q_pt, n_items)

        def _evaluate_under_mode(rmode: str) -> dict[str, Any]:
            # Build per-loading intervals in [-1, 1] and magnitude intervals in [0, 1]
            mag_lo: list[Decimal] = []
            mag_lc: list[bool] = []
            mag_hi: list[Decimal] = []
            mag_hc: list[bool] = []

            sign_lo: list[Decimal] = []
            sign_hi: list[Decimal] = []

            for lam_v, _d, lam_h, lam_last in parsed_loadings:
                iv = _target_preimage_bounds(
                    lam_v,
                    lam_h,
                    lam_last,
                    "half_up" if rmode == "trunc" else rmode,
                    clamp_lo=Decimal(-1),
                    clamp_hi=Decimal(1),
                )
                assert iv is not None
                lo_i, lc_i, hi_i, hc_i = iv
                sign_lo.append(lo_i)
                sign_hi.append(hi_i)

                if lo_i >= Decimal(0):
                    mag_lo.append(lo_i)
                    mag_lc.append(lc_i)
                    mag_hi.append(hi_i)
                    mag_hc.append(hc_i)
                elif hi_i <= Decimal(0):
                    mag_lo.append(-hi_i)
                    mag_lc.append(hc_i)
                    mag_hi.append(-lo_i)
                    mag_hc.append(lc_i)
                else:
                    mag_lo.append(Decimal(0))
                    mag_lc.append(True)
                    if (-lo_i) > hi_i:
                        mag_hi.append(-lo_i)
                        mag_hc.append(lc_i)
                    elif hi_i > (-lo_i):
                        mag_hi.append(hi_i)
                        mag_hc.append(hc_i)
                    else:
                        mag_hi.append(hi_i)
                        mag_hc.append(lc_i or hc_i)

            # Cap magnitude upper bounds at 1.0 defensively before computing sum(1 - lambda^2)
            for m_idx in range(len(mag_hi)):
                if mag_hi[m_idx] > Decimal(1):
                    mag_hi[m_idx] = Decimal(1)
                    mag_hc[m_idx] = True

            any_neg_preimage = has_negative or any(lo_i < Decimal(0) for lo_i in sign_lo)

            q_lo_list = [x * x for x in mag_lo]
            q_hi_list = [x * x for x in mag_hi]
            ave_lo = sum(q_lo_list, Decimal(0)) / k_dec
            ave_hi = sum(q_hi_list, Decimal(0)) / k_dec
            ave_lc = all(mag_lc)
            ave_hc = all(mag_hc)
            att_ave = (ave_lo, ave_lc, ave_hi, ave_hc)

            s_mag_lo = sum(mag_lo, Decimal(0))
            s_mag_hi = sum(mag_hi, Decimal(0))
            cr_lo = _cr_from_sum_and_sumsq(s_mag_lo, sum(q_lo_list, Decimal(0)), n_items)
            cr_hi = _cr_from_sum_and_sumsq(s_mag_hi, sum(q_hi_list, Decimal(0)), n_items)
            cr_lc = all(mag_lc)
            cr_hc = all(mag_hc)

            # If reverse-coded negative loadings or zero-crossing ("0.00") preimages exist, widen lower bound to cover signed-sum convention as well
            if any_neg_preimage:
                s_sign_lo = sum(sign_lo, Decimal(0))
                s_sign_hi = sum(sign_hi, Decimal(0))
                if s_sign_lo <= Decimal(0) <= s_sign_hi:
                    s_abs_min = Decimal(0)
                else:
                    s_abs_min = min(abs(s_sign_lo), abs(s_sign_hi))
                e_max = k_dec - sum(q_lo_list, Decimal(0))
                s2_min = s_abs_min * s_abs_min
                signed_cr_lo = (s2_min / (s2_min + e_max)) if (s2_min + e_max) > Decimal(0) else Decimal(0)
                if signed_cr_lo < cr_lo:
                    cr_lo = signed_cr_lo
                    cr_lc = True

            att_cr = (cr_lo, cr_lc, cr_hi, cr_hc)

            ave_ok = True
            ave_inter: tuple[Decimal, bool, Decimal, bool] | None = att_ave
            if ave_parsed is not None:
                t_ave = _target_preimage_bounds(ave_parsed[0], ave_parsed[2], ave_parsed[3], rmode)
                ave_inter = _intervals_intersect(att_ave, t_ave)
                ave_ok = ave_inter is not None

            cr_ok = True
            t_cr: tuple[Decimal, bool, Decimal, bool] | None = None
            if cr_parsed is not None:
                t_cr = _target_preimage_bounds(cr_parsed[0], cr_parsed[2], cr_parsed[3], rmode)
                cr_ok = _intervals_intersect(att_cr, t_cr) is not None

            joint_ok = ave_ok and cr_ok
            # Joint (CR, AVE) simultaneous feasibility check when both CR and AVE pass marginally
            if joint_ok and cr_parsed is not None and ave_parsed is not None and ave_inter is not None and t_cr is not None:
                q_feas_lo = k_dec * ave_inter[0]
                q_feas_hi = k_dec * ave_inter[2]
                s_joint_max = _exact_waterfill_s_max(q_lo_list, q_hi_list, q_feas_hi)
                cr_joint_hi = _cr_from_sum_and_sumsq(s_joint_max, q_feas_hi, n_items)
                if any_neg_preimage:
                    cr_joint_lo = cr_lo
                else:
                    s_joint_min = _sound_chord_s_min(mag_lo, mag_hi, q_lo_list, q_hi_list, q_feas_lo)
                    cr_joint_lo = _cr_from_sum_and_sumsq(s_joint_min, q_feas_lo, n_items)
                joint_cr_iv = (cr_joint_lo, True, cr_joint_hi, True)
                joint_ok = _intervals_intersect(joint_cr_iv, t_cr) is not None

            return {
                "ave_ok": ave_ok,
                "cr_ok": cr_ok,
                "joint_ok": joint_ok,
                "ave_interval": [ave_lo, ave_hi],
                "cr_interval": [cr_lo, cr_hi],
            }

        res_hu = _evaluate_under_mode("half_up")
        res_he = _evaluate_under_mode("half_even")
        res_tr = _evaluate_under_mode("trunc")

        hu_ok = bool(res_hu["joint_ok"])
        he_ok = bool(res_he["joint_ok"])

        diagnostics: list[str] = []
        diagnostic_details: dict[str, Any] = {}

        if not hu_ok and not he_ok:
            if bool(res_tr["joint_ok"]):
                diagnostics.append("truncation_rounding_candidate")

            # 1. CR / AVE swapped columns check
            if cr_parsed is not None and ave_parsed is not None:
                t_cr_as_ave = _target_preimage_bounds(cr_parsed[0], cr_parsed[2], cr_parsed[3], "half_up")
                t_ave_as_cr = _target_preimage_bounds(ave_parsed[0], ave_parsed[2], ave_parsed[3], "half_up")
                att_ave_hu = (res_hu["ave_interval"][0], True, res_hu["ave_interval"][1], True)
                att_cr_hu = (res_hu["cr_interval"][0], True, res_hu["cr_interval"][1], True)
                if (
                    _intervals_intersect(att_ave_hu, t_cr_as_ave) is not None
                    and _intervals_intersect(att_cr_hu, t_ave_as_cr) is not None
                ):
                    diagnostics.append("cr_ave_column_swap_candidate")

            # 2. Standardized Cronbach's alpha reported in CR column (note: alpha_std <= CR by Cauchy-Schwarz,
            #    strictly smaller when loadings are heterogeneous, and must respect feasible AVE when reported):
            #    alpha_std = (k / (k - 1)) * (1 - k / (S^2 + k - Q))
            if cr_parsed is not None and cr_parsed[0] < cr_point and (ave_parsed is None or res_hu["ave_ok"]):
                s_lo_d = sum((max(Decimal(0), abs(v) - h) for v, _, h, _ in parsed_loadings), Decimal(0))
                q_lo_d = sum((max(Decimal(0), abs(v) - h) ** 2 for v, _, h, _ in parsed_loadings), Decimal(0))
                q_hi_list_d = [min(Decimal(1), abs(v) + h) ** 2 for v, _, h, _ in parsed_loadings]
                q_lo_list_d = [max(Decimal(0), abs(v) - h) ** 2 for v, _, h, _ in parsed_loadings]
                if ave_parsed is not None:
                    t_ave_hu = _target_preimage_bounds(ave_parsed[0], ave_parsed[2], ave_parsed[3], "half_up")
                    att_ave_d = (res_hu["ave_interval"][0], True, res_hu["ave_interval"][1], True)
                    ave_int_d = _intervals_intersect(att_ave_d, t_ave_hu)
                    q_hi_eff = (k_dec * ave_int_d[2]) if ave_int_d is not None else sum(q_hi_list_d, Decimal(0))
                else:
                    q_hi_eff = sum(q_hi_list_d, Decimal(0))
                s_hi_eff = _exact_waterfill_s_max(q_lo_list_d, q_hi_list_d, q_hi_eff)
                tot_var_lo = s_lo_d * s_lo_d + (k_dec - q_lo_d)
                tot_var_hi = s_hi_eff * s_hi_eff + (k_dec - q_hi_eff)
                if tot_var_lo > Decimal(0) and tot_var_hi > Decimal(0):
                    alpha_lo = (k_dec / (k_dec - Decimal(1))) * (Decimal(1) - k_dec / tot_var_lo)
                    alpha_hi = (k_dec / (k_dec - Decimal(1))) * (Decimal(1) - k_dec / tot_var_hi)
                    t_cr_hu = _target_preimage_bounds(cr_parsed[0], cr_parsed[2], cr_parsed[3], "half_up")
                    if t_cr_hu is not None and _intervals_intersect((alpha_lo, True, alpha_hi, True), t_cr_hu) is not None:
                        diagnostics.append("cronbach_alpha_in_cr_column_candidate")
                        diagnostic_details["implied_standardized_alpha_interval"] = [
                            f"{max(Decimal(0), alpha_lo):.6f}",
                            f"{min(Decimal(1), alpha_hi):.6f}",
                        ]

            # 3. Single dropped indicator (`k - 1` subset) reconciling reported metrics
            if n_items >= 3 and n_items <= 40:
                for drop_idx in range(n_items):
                    sub_p = [parsed_loadings[j] for j in range(n_items) if j != drop_idx]
                    k_sub = Decimal(n_items - 1)
                    q_sub_lo = sum((max(Decimal(0), abs(v) - h) ** 2 for v, _, h, _ in sub_p), Decimal(0))
                    q_sub_hi = sum((min(Decimal(1), abs(v) + h) ** 2 for v, _, h, _ in sub_p), Decimal(0))
                    s_sub_lo = sum((max(Decimal(0), abs(v) - h) for v, _, h, _ in sub_p), Decimal(0))
                    s_sub_hi = sum((min(Decimal(1), abs(v) + h) for v, _, h, _ in sub_p), Decimal(0))
                    ave_s_iv = (q_sub_lo / k_sub, True, q_sub_hi / k_sub, True)
                    cr_s_iv = (
                        _cr_from_sum_and_sumsq(s_sub_lo, q_sub_lo, n_items - 1),
                        True,
                        _cr_from_sum_and_sumsq(s_sub_hi, q_sub_hi, n_items - 1),
                        True,
                    )
                    ok_a = True
                    if ave_parsed is not None:
                        ok_a = (
                            _intervals_intersect(
                                ave_s_iv,
                                _target_preimage_bounds(ave_parsed[0], ave_parsed[2], ave_parsed[3], "half_up"),
                            )
                            is not None
                        )
                    ok_c = True
                    if cr_parsed is not None:
                        ok_c = (
                            _intervals_intersect(
                                cr_s_iv,
                                _target_preimage_bounds(cr_parsed[0], cr_parsed[2], cr_parsed[3], "half_up"),
                            )
                            is not None
                        )
                    if ok_a and ok_c:
                        diagnostics.append("dropped_single_item_subset_match")
                        diagnostic_details["dropped_item_index"] = drop_idx
                        diagnostic_details["dropped_item_loading"] = str(loadings[drop_idx])
                        break

            # 4. If AVE is consistent while CR differs, compute implied residual error-covariance sum
            #    2 * sum_{i<j} cov(e_i, e_j) = S^2 * (1 - CR_rep) / CR_rep - sum(1 - lambda_i^2)
            if res_hu["ave_ok"] and cr_parsed is not None and not res_hu["cr_ok"]:
                s2_pt = s_pt_mag * s_pt_mag
                implied_err_total = s2_pt * (Decimal(1) - cr_parsed[0]) / cr_parsed[0]
                uncorr_err = k_dec - q_pt
                delta_cov = implied_err_total - uncorr_err
                diagnostic_details["implied_residual_covariance_sum"] = f"{delta_cov:.6f}"

        if hu_ok and he_ok:
            status = SEM_STATUS_CONSISTENT
        elif hu_ok or he_ok:
            status = SEM_STATUS_ROUNDING_DEPENDENT
        elif any(
            d in diagnostics
            for d in (
                "truncation_rounding_candidate",
                "cr_ave_column_swap_candidate",
                "cronbach_alpha_in_cr_column_candidate",
            )
        ):
            status = SEM_STATUS_ALT_FORMULA
        else:
            status = SEM_STATUS_DISCREPANCY

        ave_iv_s = [f"{res_hu['ave_interval'][0]:.6f}", f"{res_hu['ave_interval'][1]:.6f}"]
        cr_iv_s = [f"{res_hu['cr_interval'][0]:.6f}", f"{res_hu['cr_interval'][1]:.6f}"]
        cr_delta = f"{(cr_parsed[0] - cr_point):+.6f}" if cr_parsed is not None else None
        ave_delta = f"{(ave_parsed[0] - ave_point):+.6f}" if ave_parsed is not None else None

        safe_lbl = str(label)[:MAX_LABEL_LEN]
        return {
            "label": safe_lbl,
            "mode": "FULL_LOADINGS",
            "status": status,
            "k": n_items,
            "loadings": [str(x).strip() for x in loadings],
            "reported_cr": str(reported_cr).strip() if cr_parsed is not None else None,
            "reported_ave": str(reported_ave).strip() if ave_parsed is not None else None,
            "point_from_printed_loadings": {
                "cr": f"{cr_point:.6f}",
                "ave": f"{ave_point:.6f}",
                "reported_minus_point_cr": cr_delta,
                "reported_minus_point_ave": ave_delta,
            },
            "attainable_intervals": {
                "cr": cr_iv_s,
                "ave": ave_iv_s,
            },
            "component_verdicts": {
                "cr_marginal_ok": bool(res_hu["cr_ok"] or res_he["cr_ok"]),
                "ave_marginal_ok": bool(res_hu["ave_ok"] or res_he["ave_ok"]),
                "joint_cr_ave_ok": bool(hu_ok or he_ok),
            },
            "rounding_verdicts": {
                "ROUND_HALF_UP": hu_ok,
                "ROUND_HALF_EVEN": he_ok,
            },
            "diagnostics": diagnostics,
            "diagnostic_details": diagnostic_details,
            "epistemic_three_part_note": {
                "observed_facts": (
                    f"Construct '{safe_lbl}' reports k={n_items} standardized loadings "
                    f"({', '.join(str(x).strip() for x in loadings[:8])}{'...' if n_items > 8 else ''}) with "
                    f"CR={str(reported_cr).strip() if cr_parsed else 'N/A'} and "
                    f"AVE={str(reported_ave).strip() if ave_parsed else 'N/A'}."
                ),
                "mathematical_tests": (
                    f"50-digit Decimal closed-interval monotonicity & O(k log k) piecewise-linear water-filling joint "
                    f"(CR, AVE) feasibility test yields attainable CR in [{cr_iv_s[0]}, {cr_iv_s[1]}] "
                    f"(point={cr_point:.4f}) and AVE in [{ave_iv_s[0]}, {ave_iv_s[1]}] (point={ave_point:.4f}) across "
                    f"ROUND_HALF_UP ({hu_ok}) and ROUND_HALF_EVEN ({he_ok})."
                ),
                "benign_explanations": list(SEM_BENIGN_EXPLANATIONS),
            },
        }


def _parse_grid_from_markdown_or_delimited(text: str, fmt: str = "auto") -> tuple[list[list[str]], bool]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return [], False
    eff_fmt = fmt.lower()
    if eff_fmt == "auto":
        if any("|" in ln for ln in lines[:5]) and sum(1 for ln in lines if "|" in ln) >= 2:
            eff_fmt = "markdown"
        elif "\t" in lines[0]:
            eff_fmt = "tsv"
        else:
            eff_fmt = "csv"

    if eff_fmt == "markdown":
        grid: list[list[str]] = []
        rows_truncated = False
        for ln in lines:
            if "|" not in ln or _MD_SEP_RE.match(ln):
                continue
            if len(grid) >= 4000:
                rows_truncated = True
                break
            s = ln.strip()
            if s.startswith("|"):
                s = s[1:]
            if s.endswith("|"):
                s = s[:-1]
            grid.append([c.strip() for c in s.split("|")])
        return grid, rows_truncated

    delim = "\t" if eff_fmt == "tsv" else ","
    clean_text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    out: list[list[str]] = []
    rows_truncated = False
    try:
        reader = csv.reader(io.StringIO(clean_text), delimiter=delim)
        for row in reader:
            if any(c.strip() for c in row):
                if len(out) >= 4000:
                    rows_truncated = True
                    break
                out.append([c.strip() for c in row])
    except csv.Error:
        return [], False
    return out, rows_truncated


_TRAILING_PAREN_SE_RE = re.compile(r"\s*[\(\[][+-]?(?:\d+(?:\.\d*)?|\.\d+)[\)\]]\s*$")


def _clean_numeric_cell(cell_txt: str) -> str | None:
    """Strip trailing significance asterisks or a single trailing parenthesized SE/t annotation if unambiguous."""
    s = cell_txt.strip().replace("\u2212", "-").rstrip("*†‡").strip()
    s = _TRAILING_PAREN_SE_RE.sub("", s).rstrip("*†‡").strip()
    if not s:
        return None
    if _DEC_STR_RE.match(s):
        return s
    return None


def scan_sem_grid(
    rows: Sequence[Sequence[str]],
    *,
    source_name: str = "table",
    budget_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract and verify SEM constructs from a parsed 2D table grid (item-grouped or summary-envelope layout)."""
    bstate = (
        budget_state
        if budget_state is not None
        else {"loadings_used": 0, "constructs_used": 0, "truncated": False, "budget_exhausted": False}
    )
    bstate.setdefault("loadings_used", 0)
    bstate.setdefault("constructs_used", 0)
    bstate.setdefault("truncated", False)
    bstate.setdefault("budget_exhausted", False)
    if len(rows) > 4000:
        bstate["truncated"] = True
        rows = rows[:4000]
    if len(rows) < 2:
        return {
            "source": source_name,
            "status": SEM_STATUS_INPUT_ERROR,
            "constructs_evaluated": 0,
            "discrepancy_count": 0,
            "truncated": bool(bstate["truncated"]),
            "constructs": [],
            "error": "Table has fewer than 2 non-empty rows.",
        }

    header = [str(h).strip() for h in rows[0]]
    joined_hdr = " | ".join(header)
    if _HARD_NEGATIVE_HEADER_RE.search(joined_hdr) and not re.search(r"\b(?:ave|composite\s*reliability|\bcr\b)\b", joined_hdr, re.I):
        return {
            "source": source_name,
            "status": SEM_STATUS_EXEMPT_UNSTANDARDIZED,
            "constructs_evaluated": 0,
            "discrepancy_count": 0,
            "truncated": bool(bstate["truncated"]),
            "constructs": [],
            "reason": f"Table header exempted by hard-negative regression/OR filter: {joined_hdr[:120]}",
        }

    col_construct: int | None = None
    col_loading: int | None = None
    col_cr: int | None = None
    col_ave: int | None = None
    col_k: int | None = None

    for idx, h in enumerate(header):
        hl = h.lower()
        if col_loading is None and re.search(r"(?:standardized\s*)?(?:factor\s*)?loadings?|\blambda\b|std\.?\s*est", hl):
            col_loading = idx
        elif col_cr is None and (
            re.search(r"composite\s*reliability|\brho[_\s]*c\b|\bcr\b", hl)
            and not re.search(r"critical\s*ratio|c\.r\.", hl)
        ):
            col_cr = idx
        elif col_ave is None and re.search(r"average\s*variance\s*extracted|\bave\b", hl):
            col_ave = idx
        elif col_k is None and re.search(r"^(?:k|n[_\s]*items?|items|indicators|#?\s*items)$", hl):
            col_k = idx
        elif col_construct is None and re.search(r"\b(?:construct|factor|latent|dimension|variable|scale)\b", hl):
            col_construct = idx

    if col_construct is None:
        col_construct = 0

    if col_cr is None and col_ave is None:
        return {
            "source": source_name,
            "status": SEM_STATUS_INPUT_ERROR,
            "constructs_evaluated": 0,
            "discrepancy_count": 0,
            "truncated": bool(bstate["truncated"]),
            "constructs": [],
            "error": "Could not identify CR or AVE columns in table header.",
        }

    # Distinguish multi-value list cells (e.g. "0.75, 0.81, 0.77" or "0.75; 0.81") from single-item cells like "0.812 (0.021) ***"
    is_list_cell_mode = False
    if col_loading is not None:
        for r in rows[1:50]:
            if col_loading < len(r) and r[col_loading].strip():
                cell_raw = r[col_loading].strip()
                if any(sep in cell_raw for sep in (",", ";", "/")):
                    parts = [p.strip() for p in re.split(r"[,;/]+", cell_raw) if p.strip()]
                    if sum(1 for p in parts if _clean_numeric_cell(p) is not None) >= 2:
                        is_list_cell_mode = True
                        break

    results: list[dict[str, Any]] = []

    # Layout A: One row per construct with list-formatted loadings cell OR summary (k, CR, AVE)
    if is_list_cell_mode or (col_loading is None and col_k is not None):
        for r_idx, r in enumerate(rows[1:], start=2):
            c_name = r[col_construct].strip() if col_construct < len(r) and r[col_construct].strip() else f"Row_{r_idx}"
            cr_s = _clean_numeric_cell(r[col_cr]) if (col_cr is not None and col_cr < len(r)) else None
            ave_s = _clean_numeric_cell(r[col_ave]) if (col_ave is not None and col_ave < len(r)) else None
            if cr_s is None and ave_s is None:
                continue
            if is_list_cell_mode and col_loading is not None and col_loading < len(r) and r[col_loading].strip():
                raw_parts = [p.strip() for p in re.split(r"[,;/]+", r[col_loading].strip()) if p.strip()]
                if (
                    int(bstate["constructs_used"]) >= MAX_SCAN_CONSTRUCTS
                    or int(bstate["loadings_used"]) + len(raw_parts) > MAX_TOTAL_LOADINGS_BUDGET
                ):
                    bstate["truncated"] = True
                    bstate["budget_exhausted"] = True
                    break
                bstate["constructs_used"] = int(bstate["constructs_used"]) + 1
                bstate["loadings_used"] = int(bstate["loadings_used"]) + len(raw_parts)
                # Preserve any unparseable token verbatim so verify_sem_construct returns SEM_INPUT_ERROR instead of shrinking k!
                norm_list = [(_clean_numeric_cell(p) or p) for p in raw_parts]
                results.append(verify_sem_construct(norm_list, reported_cr=cr_s, reported_ave=ave_s, label=c_name))
            elif col_k is not None and col_k < len(r) and cr_s is not None and ave_s is not None:
                k_clean = _clean_numeric_cell(r[col_k])
                if k_clean is not None and k_clean.isdigit():
                    if int(bstate["constructs_used"]) >= MAX_SCAN_CONSTRUCTS:
                        bstate["truncated"] = True
                        bstate["budget_exhausted"] = True
                        break
                    bstate["constructs_used"] = int(bstate["constructs_used"]) + 1
                    results.append(
                        verify_sem_summary_envelope(
                            int(k_clean),
                            reported_cr=cr_s,
                            reported_ave=ave_s,
                            label=c_name,
                        )
                    )
    # Layout B: Standard multi-row item-grouped measurement table
    elif col_loading is not None:
        _BLANK_LOADING_PLACEHOLDERS = {"", "-", "—", "–", "n/a", "na"}
        parsed_rows: list[tuple[str, str | None, str | None, str | None]] = []
        for r in rows[1:]:
            if not any(c.strip() for c in r):
                continue
            raw_cname = r[col_construct].strip() if col_construct < len(r) else ""
            raw_lam_cell = r[col_loading].strip() if col_loading < len(r) else ""
            if raw_lam_cell.lower() in _BLANK_LOADING_PLACEHOLDERS:
                lam_tok = None
            else:
                # Preserve unparseable loading tokens (e.g. "0.81ᵃ") verbatim so verify_sem_construct reports SEM_INPUT_ERROR instead of shrinking k!
                lam_tok = _clean_numeric_cell(raw_lam_cell) or raw_lam_cell
            cr_tok = _clean_numeric_cell(r[col_cr]) if (col_cr is not None and col_cr < len(r)) else None
            ave_tok = _clean_numeric_cell(r[col_ave]) if (col_ave is not None and col_ave < len(r)) else None
            if not raw_cname and lam_tok is None and cr_tok is None and ave_tok is None:
                continue
            parsed_rows.append((raw_cname, lam_tok, cr_tok, ave_tok))

        loading_c_vals = [rc for (rc, lam, _, _) in parsed_rows if lam is not None]
        # Dedicated construct column either leaves continuation cells blank or repeats the construct name across adjacent items
        # (so repeating item numbers "1, 2, 3, 1, 2, 3" are never misclassified as construct names!).
        is_dedicated_construct_col = bool(loading_c_vals) and (
            any(v == "" for v in loading_c_vals)
            or any(loading_c_vals[i] == loading_c_vals[i - 1] for i in range(1, len(loading_c_vals)))
        )

        def _ambiguous_layout_error(msg: str) -> dict[str, Any]:
            return {
                "source": source_name,
                "status": SEM_STATUS_INPUT_ERROR,
                "truncated": bool(bstate["truncated"]),
                "constructs_evaluated": 0,
                "consistent_count": 0,
                "rounding_dependent_count": 0,
                "alternative_formula_count": 0,
                "discrepancy_count": 0,
                "exempt_unstandardized_count": 0,
                "input_error_count": 1,
                "constructs": [],
                "error": msg,
            }

        grouped: list[dict[str, Any]] = []
        if is_dedicated_construct_col:
            current: dict[str, Any] | None = None
            for raw_cname, lam_tok, cr_tok, ave_tok in parsed_rows:
                if raw_cname:
                    if current is None:
                        current = {"label": raw_cname, "loadings": [], "cr": None, "ave": None, "rel_rows": 0}
                    elif raw_cname != current["label"] and (
                        current["loadings"] or current["cr"] is not None or current["ave"] is not None
                    ):
                        grouped.append(current)
                        current = {"label": raw_cname, "loadings": [], "cr": None, "ave": None, "rel_rows": 0}
                if current is None:
                    current = {"label": "Construct_1", "loadings": [], "cr": None, "ave": None, "rel_rows": 0}
                if lam_tok is not None:
                    current["loadings"].append(lam_tok)
                if cr_tok is not None or ave_tok is not None:
                    current["rel_rows"] += 1
                    if current["rel_rows"] > 1:
                        return _ambiguous_layout_error(
                            f"Multiple rows carry CR/AVE values within construct block '{current['label']}'."
                        )
                if cr_tok is not None:
                    current["cr"] = cr_tok
                if ave_tok is not None:
                    current["ave"] = ave_tok
            if current is not None:
                grouped.append(current)
        else:
            no_lam_idxs = [idx for idx, (_, lam, _, _) in enumerate(parsed_rows) if lam is None]
            if no_lam_idxs:
                # Validated pre-block subheader table: row 0 must be a subheader and every subheader block must contain >=2 loading rows
                if no_lam_idxs[0] > 0 or any(
                    (b - a - 1) < 2 for a, b in zip(no_lam_idxs, no_lam_idxs[1:] + [len(parsed_rows)], strict=True)
                ):
                    return _ambiguous_layout_error(
                        "Ambiguous no-loading summary/subheader row placement in item-only table without dedicated Construct column."
                    )
                current = None
                for raw_cname, lam_tok, cr_tok, ave_tok in parsed_rows:
                    if lam_tok is None:
                        if current is not None and current["loadings"]:
                            grouped.append(current)
                        current = {
                            "label": raw_cname or f"Construct_{len(grouped) + 1}",
                            "loadings": [],
                            "cr": cr_tok,
                            "ave": ave_tok,
                            "rel_rows": 1 if (cr_tok is not None or ave_tok is not None) else 0,
                        }
                        continue
                    if current is None:
                        current = {"label": raw_cname or "Construct_1", "loadings": [], "cr": None, "ave": None, "rel_rows": 0}
                    current["loadings"].append(lam_tok)
                    if cr_tok is not None or ave_tok is not None:
                        current["rel_rows"] += 1
                        if current["rel_rows"] > 1:
                            return _ambiguous_layout_error(
                                f"Multiple rows carry CR/AVE values inside subheader block '{current['label']}'."
                            )
                    if cr_tok is not None:
                        current["cr"] = cr_tok
                    if ave_tok is not None:
                        current["ave"] = ave_tok
                if current is not None and current["loadings"]:
                    grouped.append(current)
            else:
                # Flat item-only table (every row has an item label + loading): require unambiguous first-row OR last-row CR/AVE convention
                rel_idxs = [idx for idx, (_, _, cr_t, ave_t) in enumerate(parsed_rows) if (cr_t is not None or ave_t is not None)]
                m_rows = len(parsed_rows)
                if not rel_idxs or m_rows < 2:
                    return _aggregate_sem_results([], source_name=source_name, truncated=bool(bstate["truncated"]))
                is_first_row_conv = (
                    rel_idxs[0] == 0
                    and all((b - a) >= 2 for a, b in zip(rel_idxs, rel_idxs[1:] + [m_rows], strict=True))
                )
                is_last_row_conv = (
                    rel_idxs[0] >= 1
                    and rel_idxs[-1] == m_rows - 1
                    and all((b - a) >= 2 for a, b in zip([-1] + rel_idxs[:-1], rel_idxs, strict=True))
                )
                if is_first_row_conv and not is_last_row_conv:
                    for b_i, (s_i, e_i) in enumerate(zip(rel_idxs, rel_idxs[1:] + [m_rows], strict=True), start=1):
                        rc0, _, cr0, ave0 = parsed_rows[s_i]
                        grouped.append(
                            {
                                "label": rc0 or f"Construct_{b_i}",
                                "loadings": [parsed_rows[k][1] for k in range(s_i, e_i) if parsed_rows[k][1] is not None],
                                "cr": cr0,
                                "ave": ave0,
                            }
                        )
                elif is_last_row_conv and not is_first_row_conv:
                    for b_i, (prev_e, end_i) in enumerate(zip([-1] + rel_idxs[:-1], rel_idxs, strict=True), start=1):
                        s_i = prev_e + 1
                        rc0 = parsed_rows[s_i][0]
                        _, _, cr_last, ave_last = parsed_rows[end_i]
                        grouped.append(
                            {
                                "label": rc0 or f"Construct_{b_i}",
                                "loadings": [parsed_rows[k][1] for k in range(s_i, end_i + 1) if parsed_rows[k][1] is not None],
                                "cr": cr_last,
                                "ave": ave_last,
                            }
                        )
                else:
                    return _ambiguous_layout_error(
                        "Ambiguous construct block boundaries in item-only table without dedicated Construct column."
                    )

        for grp in grouped:
            if len(grp["loadings"]) >= 2 and (grp["cr"] is not None or grp["ave"] is not None):
                if (
                    int(bstate["constructs_used"]) >= MAX_SCAN_CONSTRUCTS
                    or int(bstate["loadings_used"]) + len(grp["loadings"]) > MAX_TOTAL_LOADINGS_BUDGET
                ):
                    bstate["truncated"] = True
                    bstate["budget_exhausted"] = True
                    break
                bstate["constructs_used"] = int(bstate["constructs_used"]) + 1
                bstate["loadings_used"] = int(bstate["loadings_used"]) + len(grp["loadings"])
                results.append(
                    verify_sem_construct(
                        grp["loadings"],
                        reported_cr=grp["cr"],
                        reported_ave=grp["ave"],
                        label=grp["label"],
                    )
                )

    return _aggregate_sem_results(results, source_name=source_name, truncated=bool(bstate["truncated"]))


def _aggregate_sem_results(
    results: list[dict[str, Any]],
    *,
    source_name: str,
    truncated: bool = False,
) -> dict[str, Any]:
    disc_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_DISCREPANCY)
    alt_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_ALT_FORMULA)
    rnd_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_ROUNDING_DEPENDENT)
    err_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_INPUT_ERROR)
    cons_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_CONSISTENT)
    ex_cnt = sum(1 for x in results if x.get("status") == SEM_STATUS_EXEMPT_UNSTANDARDIZED)

    if not results:
        top_status = SEM_STATUS_INPUT_ERROR
    elif disc_cnt > 0:
        top_status = SEM_STATUS_DISCREPANCY
    elif alt_cnt > 0:
        top_status = SEM_STATUS_ALT_FORMULA
    elif rnd_cnt > 0:
        top_status = SEM_STATUS_ROUNDING_DEPENDENT
    elif err_cnt > 0 or truncated:
        top_status = SEM_STATUS_INPUT_ERROR
    elif cons_cnt > 0:
        top_status = SEM_STATUS_CONSISTENT
    elif ex_cnt > 0:
        top_status = SEM_STATUS_EXEMPT_UNSTANDARDIZED
    else:
        top_status = SEM_STATUS_INPUT_ERROR

    return {
        "source": source_name,
        "status": top_status,
        "truncated": truncated,
        "constructs_evaluated": len(results),
        "consistent_count": cons_cnt,
        "rounding_dependent_count": rnd_cnt,
        "alternative_formula_count": alt_cnt,
        "discrepancy_count": disc_cnt,
        "exempt_unstandardized_count": ex_cnt,
        "input_error_count": err_cnt,
        "constructs": results,
    }


def verify_sem_text(text: str, *, fmt: str = "auto", source_name: str = "inline_text") -> dict[str, Any]:
    """Verify SEM measurement constructs from Markdown, CSV, TSV, or JSON string."""
    s = text.strip()
    if not s:
        return {
            "source": source_name,
            "status": SEM_STATUS_INPUT_ERROR,
            "constructs_evaluated": 0,
            "discrepancy_count": 0,
            "constructs": [],
            "error": "Empty input text.",
        }
    if fmt == "json" or (fmt == "auto" and s[0] in ("{", "[")):
        try:
            doc = json.loads(s)
        except (json.JSONDecodeError, RecursionError, ValueError) as exc:
            return {
                "source": source_name,
                "status": SEM_STATUS_INPUT_ERROR,
                "constructs_evaluated": 0,
                "discrepancy_count": 0,
                "constructs": [],
                "error": f"Invalid JSON: {exc}",
            }
        items = doc if isinstance(doc, list) else (doc.get("constructs") if isinstance(doc, dict) else None)
        if isinstance(doc, dict) and items is None and ("loadings" in doc or "k" in doc):
            items = [doc]
        if not isinstance(items, list):
            return {
                "source": source_name,
                "status": SEM_STATUS_INPUT_ERROR,
                "constructs_evaluated": 0,
                "discrepancy_count": 0,
                "constructs": [],
                "error": "JSON payload must be a construct object or list of construct objects.",
            }
        results = []
        json_budget: dict[str, Any] = {"loadings_used": 0, "constructs_used": 0, "truncated": False}
        for idx, entry in enumerate(items, start=1):
            if not isinstance(entry, dict):
                continue
            lbl = str(entry.get("label") or entry.get("construct") or f"Construct_{idx}")
            lds = entry.get("loadings")
            if int(json_budget["constructs_used"]) >= MAX_SCAN_CONSTRUCTS:
                json_budget["truncated"] = True
                break
            if isinstance(lds, list):
                if int(json_budget["loadings_used"]) + len(lds) > MAX_TOTAL_LOADINGS_BUDGET:
                    json_budget["truncated"] = True
                    break
                json_budget["loadings_used"] = int(json_budget["loadings_used"]) + len(lds)
            json_budget["constructs_used"] = int(json_budget["constructs_used"]) + 1
            r_cr = entry.get("reported_cr", entry.get("cr"))
            r_ave = entry.get("reported_ave", entry.get("ave"))
            k_item = entry.get("k", entry.get("items"))
            if isinstance(k_item, str) and k_item.strip().isdigit():
                k_item = int(k_item.strip())
            results.append(
                verify_sem_construct(
                    lds if isinstance(lds, list) else None,
                    reported_cr=r_cr,
                    reported_ave=r_ave,
                    k=k_item,
                    label=lbl,
                )
            )
        return _aggregate_sem_results(results, source_name=source_name, truncated=bool(json_budget["truncated"]))

    grid, rows_trunc = _parse_grid_from_markdown_or_delimited(s, fmt=fmt)
    return scan_sem_grid(
        grid,
        source_name=source_name,
        budget_state={"loadings_used": 0, "constructs_used": 0, "truncated": rows_trunc},
    )


def verify_sem_file(target_path: str | Path, *, fmt: str = "auto", sheet_name: str | None = None) -> dict[str, Any]:
    """Verify SEM measurement tables from `.json`, `.csv`, `.tsv`, `.md`, or `.xlsx` files."""
    p = Path(target_path)
    raw_bytes = _read_regular_file_bounded(p, MAX_UPLOAD_FILE_BYTES)
    digest = sha256_bytes(raw_bytes)
    suffix = p.suffix.lower()

    if suffix == ".xlsx":
        wb = parse_xlsx_bytes(raw_bytes, filename=p.name)
        sheet_reports: list[dict[str, Any]] = []
        all_constructs: list[dict[str, Any]] = []
        xlsx_budget: dict[str, Any] = {
            "loadings_used": 0,
            "constructs_used": 0,
            "truncated": False,
            "budget_exhausted": False,
        }
        for sh in wb.get("sheets", []):
            sname = str(sh.get("sheet") or "Sheet")
            if sheet_name is not None and sname != sheet_name:
                continue
            cells = sh.get("cells") or {}
            raw_mr = int(sh.get("max_r") or 0)
            raw_mc = int(sh.get("max_c") or 0)
            if raw_mr > 2000 or raw_mc > 50:
                xlsx_budget["truncated"] = True
            max_r = min(raw_mr, 2000)
            max_c = min(raw_mc, 50)
            grid: list[list[str]] = []
            for r_i in range(1, max_r + 1):
                row_s: list[str] = []
                for c_i in range(1, max_c + 1):
                    cell = cells.get((r_i, c_i))
                    if cell is None or cell.get("val") is None:
                        row_s.append("")
                    elif cell.get("is_num") and cell.get("style_decimals") is not None:
                        try:
                            d_f = max(0, min(18, int(cell["style_decimals"])))
                            f_raw = float(cell.get("raw_v") if cell.get("raw_v") is not None else cell["val"])
                            d_sig = Decimal(f"{f_raw:.15g}")
                            q_step = Decimal(1) if d_f == 0 else (Decimal(10) ** (-d_f))
                            row_s.append(format(d_sig.quantize(q_step, rounding="ROUND_HALF_UP"), "f"))
                        except (ValueError, InvalidOperation, OverflowError):
                            row_s.append(str(cell["val"]).strip())
                    elif cell.get("is_num"):
                        row_s.append(str(cell.get("raw_v") if cell.get("raw_v") is not None else cell["val"]).strip())
                    else:
                        # For non-numeric strings (sharedStrings / inlineStr), use resolved cell['val'] (never raw_v SST index!)
                        row_s.append(str(cell["val"]).strip())
                if any(x for x in row_s):
                    grid.append(row_s)
            if len(grid) >= 2:
                rep = scan_sem_grid(grid, source_name=f"{p.name}::{sname}", budget_state=xlsx_budget)
                if rep["constructs_evaluated"] > 0:
                    sheet_reports.append(rep)
                    all_constructs.extend(rep["constructs"])
                elif rep.get("input_error_count", 0) > 0:
                    all_constructs.append(
                        {
                            "label": f"{p.name}::{sname}",
                            "status": SEM_STATUS_INPUT_ERROR,
                            "error": rep.get("error", "Ambiguous SEM table layout."),
                        }
                    )
                if xlsx_budget["budget_exhausted"]:
                    break
        agg_x = _aggregate_sem_results(all_constructs, source_name=p.name, truncated=bool(xlsx_budget["truncated"]))
        agg_x["file"] = p.name
        agg_x["artifact_sha256"] = digest
        return agg_x

    eff_fmt = fmt
    if eff_fmt == "auto":
        if suffix == ".json":
            eff_fmt = "json"
        elif suffix == ".tsv":
            eff_fmt = "tsv"
        elif suffix == ".csv":
            eff_fmt = "csv"
        elif suffix in (".md", ".markdown"):
            eff_fmt = "markdown"

    txt = raw_bytes.decode("utf-8-sig", errors="replace")
    rep = verify_sem_text(txt, fmt=eff_fmt, source_name=p.name)
    rep["file"] = p.name
    rep["artifact_sha256"] = digest
    return rep
