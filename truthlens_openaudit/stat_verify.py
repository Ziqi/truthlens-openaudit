# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic test-statistic <-> p-value interval consistency verifier (`stat_verify`).

Pure Python >= 3.10 standard-library implementation (zero SciPy / R runtime dependency):
  - Log-space regularized incomplete Beta I_x(a, b) and upper incomplete Gamma Q(a, x)
    via modified Lentz continued fractions with explicit iteration & convergence guards
    (precision < 1e-13 across t, F, chi2, Pearson r, and normal z distributions).
  - Dual-rounding closed-interval mapping (`ROUND_HALF_UP` and `ROUND_HALF_EVEN`):
    maps reported test statistics (and fractional Welch/Greenhouse-Geisser df) from their
    decimal rounding intervals [x_lo, x_hi] to the exact feasible p-value interval [p_min, p_max].
  - Distinguishes exact equality (`p = 0.042`) vs threshold inequalities (`p < 0.05`),
    checks one-tailed vs two-tailed conventions, and reports alpha = 0.05 threshold crossings
    under mandatory three-part epistemic neutrality.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from typing import Any

STAT_STATUS_CONSISTENT = "CONSISTENT"
STAT_STATUS_ROUNDING_DEPENDENT = "ROUNDING_CONVENTION_DEPENDENT"
STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE = "ONE_TAILED_OR_CORRECTED_CANDIDATE"
STAT_STATUS_MISMATCH = "STAT_P_MISMATCH"
STAT_STATUS_INCONCLUSIVE = "INCONCLUSIVE"
STAT_STATUS_INPUT_ERROR = "INPUT_ERROR"

SUPPORTED_STAT_TYPES = frozenset({"t", "f", "chi2", "r", "z"})
VALID_P_OPERATORS = frozenset({"=", "<", "<=", ">", ">="})

_LENTZ_MAX_ITER = 500
_LENTZ_EPS = 3.0e-15
_LENTZ_TINY = 1.0e-300
_MAX_DF = 1.0e8
_MAX_STAT_ABS = 1.0e7
_DECIMAL_STR_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")

_INLINE_STAT_RE = re.compile(
    r"""
    (?P<kind>t|F|chi2|χ2|χ\^2|r|z)
    \s*
    (?:
        \(\s*
        (?P<df1>\d+(?:\.\d+)?)
        (?:\s*,\s*(?:[Nn]\s*=\s*\d+\s*,\s*)?(?P<df2>\d+(?:\.\d+)?))?
        (?:\s*,\s*[Nn]\s*=\s*\d+)?
        \s*\)
    )?
    \s*=\s*
    (?P<stat>[+-]?(?:\d+(?:\.\d*)?|\.\d+))
    \s*[,;]\s*
    [pP]\s*(?P<op><=|>=|=|<|>)\s*
    (?P<pval>(?:\d+(?:\.\d*)?|\.\d+))
    """,
    re.VERBOSE,
)


def _beta_cf(a: float, b: float, x: float) -> float:
    """Evaluate continued fraction for I_x(a, b) via modified Lentz's method."""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _LENTZ_TINY:
        d = _LENTZ_TINY
    d = 1.0 / d
    h = d
    for m in range(1, _LENTZ_MAX_ITER + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _LENTZ_TINY:
            d = _LENTZ_TINY
        c = 1.0 + aa / c
        if abs(c) < _LENTZ_TINY:
            c = _LENTZ_TINY
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _LENTZ_TINY:
            d = _LENTZ_TINY
        c = 1.0 + aa / c
        if abs(c) < _LENTZ_TINY:
            c = _LENTZ_TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) <= _LENTZ_EPS:
            return h
    raise ArithmeticError("Incomplete Beta continued fraction did not converge within budget")


def reg_incomplete_beta(x: float, a: float, b: float) -> float:
    """Regularized incomplete Beta I_x(a, b) in [0, 1] with log-space prefactor protection."""
    if a <= 0.0 or b <= 0.0 or not math.isfinite(x):
        raise ValueError("Invalid parameters for regularized incomplete Beta")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_beta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    if x < (a + 1.0) / (a + b + 2.0):
        ln_pref = a * math.log(x) + b * math.log1p(-x) - ln_beta
        if ln_pref < -745.0:
            return 0.0
        val = math.exp(ln_pref) * _beta_cf(a, b, x) / a
        return min(1.0, max(0.0, val))
    one_minus_x = 1.0 - x
    ln_pref = b * math.log(one_minus_x) + a * math.log(x) - ln_beta
    if ln_pref < -745.0:
        return 1.0
    comp = math.exp(ln_pref) * _beta_cf(b, a, one_minus_x) / b
    return min(1.0, max(0.0, 1.0 - comp))


def reg_upper_gamma(a: float, x: float) -> float:
    """Regularized upper incomplete Gamma Q(a, x) = Gamma(a, x) / Gamma(a)."""
    if a <= 0.0 or not math.isfinite(x):
        raise ValueError("Invalid parameters for regularized upper Gamma")
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(_LENTZ_MAX_ITER):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) <= abs(total) * _LENTZ_EPS:
                ln_p = -x + a * math.log(x) - math.lgamma(a)
                if ln_p < -745.0:
                    return 1.0
                p_low = total * math.exp(ln_p)
                return min(1.0, max(0.0, 1.0 - p_low))
        raise ArithmeticError("Incomplete Gamma series did not converge within budget")

    b = x + 1.0 - a
    c = 1.0 / _LENTZ_TINY
    d = 1.0 / b if abs(b) >= _LENTZ_TINY else 1.0 / _LENTZ_TINY
    h = d
    for i in range(1, _LENTZ_MAX_ITER + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _LENTZ_TINY:
            d = _LENTZ_TINY
        c = b + an / c
        if abs(c) < _LENTZ_TINY:
            c = _LENTZ_TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) <= _LENTZ_EPS:
            ln_pref = -x + a * math.log(x) - math.lgamma(a)
            if ln_pref < -745.0:
                return 0.0
            return min(1.0, max(0.0, math.exp(ln_pref) * h))
    raise ArithmeticError("Incomplete Gamma continued fraction did not converge within budget")


def compute_exact_pvalue(
    stat_type: str,
    stat_val: float,
    *,
    df1: float | None = None,
    df2: float | None = None,
    tails: int = 2,
) -> float:
    """Compute exact p-value for t, F, chi2, r, or z."""
    kind = stat_type.strip().lower()
    if tails not in (1, 2):
        raise ValueError("tails must be 1 or 2")

    if kind == "z":
        p_two = math.erfc(abs(stat_val) / math.sqrt(2.0))
        return p_two if tails == 2 else 0.5 * p_two

    if kind == "t":
        if df1 is None or df1 <= 0.0:
            raise ValueError("t statistic requires df1 > 0")
        t2 = stat_val * stat_val
        if t2 == 0.0:
            p_two = 1.0
        else:
            # Avoid 1 - x cancellation when t^2 << df
            denom = df1 + t2
            x = df1 / denom
            if x <= (0.5 * df1 + 1.0) / (0.5 * df1 + 1.5):
                p_two = reg_incomplete_beta(x, 0.5 * df1, 0.5)
            else:
                y = t2 / denom
                ln_beta = math.lgamma(0.5) + math.lgamma(0.5 * df1) - math.lgamma(0.5 * df1 + 0.5)
                ln_pref = 0.5 * math.log(y) + 0.5 * df1 * math.log(x) - ln_beta
                comp = 0.0 if ln_pref < -745.0 else math.exp(ln_pref) * _beta_cf(0.5, 0.5 * df1, y) / 0.5
                p_two = min(1.0, max(0.0, 1.0 - comp))
        return p_two if tails == 2 else 0.5 * p_two

    if kind == "f":
        if df1 is None or df2 is None or df1 <= 0.0 or df2 <= 0.0:
            raise ValueError("F statistic requires df1 > 0 and df2 > 0")
        if stat_val < 0.0:
            raise ValueError("F statistic must be >= 0")
        if stat_val == 0.0:
            return 1.0
        x = df2 / (df2 + df1 * stat_val)
        return reg_incomplete_beta(x, 0.5 * df2, 0.5 * df1)

    if kind == "chi2":
        if df1 is None or df1 <= 0.0:
            raise ValueError("chi2 statistic requires df1 > 0")
        if stat_val < 0.0:
            raise ValueError("chi2 statistic must be >= 0")
        return reg_upper_gamma(0.5 * df1, 0.5 * stat_val)

    if kind == "r":
        if df1 is None or df1 <= 0.0:
            raise ValueError("Pearson r requires df1 (= N - 2) > 0")
        ar = abs(stat_val)
        if ar > 1.0:
            raise ValueError("Pearson |r| cannot exceed 1.0")
        if ar == 1.0:
            return 0.0
        t_equiv = ar * math.sqrt(df1 / max(1.0e-300, (1.0 - ar) * (1.0 + ar)))
        return compute_exact_pvalue("t", t_equiv, df1=df1, tails=tails)

    raise ValueError(f"Unsupported statistic type: {stat_type!r}")


def _parse_decimal_bounds(raw: str | int | float, *, non_negative: bool = False, max_abs: float = _MAX_STAT_ABS) -> tuple[Decimal, int, float, float]:
    """Return (exact_decimal, decimals_d, lower_unrounded_float, upper_unrounded_float)."""
    if isinstance(raw, bool):
        raise ValueError("Boolean not allowed as numeric string")
    s = str(raw).strip()
    if s.startswith("."):
        s = "0" + s
    elif s.startswith("-."):
        s = "-0" + s[1:]
    elif s.startswith("+."):
        s = "+0" + s[1:]
    if not s or len(s) > 48 or not _DECIMAL_STR_RE.match(s):
        raise ValueError(f"Invalid decimal string: {raw!r}")
    with localcontext() as ctx:
        ctx.prec = 50
        dec = Decimal(s)
        if abs(dec) > Decimal(str(max_abs)):
            raise ValueError(f"Value exceeds magnitude bound: {raw!r}")
        if non_negative and dec < 0:
            raise ValueError(f"Value must be non-negative: {raw!r}")
        decimals = max(0, -dec.as_tuple().exponent)
        half_ulp = Decimal(1).scaleb(-decimals) / Decimal(2)
        lo_d = dec - half_ulp
        hi_d = dec + half_ulp
        if non_negative and lo_d < 0:
            lo_d = Decimal(0)
        return dec, decimals, float(lo_d), float(hi_d)


def _rounds_to_target(val: float, target_dec: Decimal, decimals: int) -> tuple[bool, bool]:
    """Check if `val` rounds to `target_dec` at `decimals` places under HALF_UP and HALF_EVEN."""
    with localcontext() as ctx:
        ctx.prec = 50
        dval = Decimal(f"{val:.16e}")
        q = Decimal(1).scaleb(-decimals)
        up_hit = dval.quantize(q, rounding=ROUND_HALF_UP) == target_dec
        even_hit = dval.quantize(q, rounding=ROUND_HALF_EVEN) == target_dec
        return up_hit, even_hit


def verify_stat_triplet(
    stat_type: str,
    stat_str: str,
    p_str: str,
    *,
    df1: str | int | float | None = None,
    df2: str | int | float | None = None,
    p_operator: str = "=",
    tails: int = 2,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Verify consistency of a reported (statistic, df, p) tuple across dual rounding intervals."""
    raw_kind = str(stat_type or "").strip()
    kind = {"χ2": "chi2", "χ^2": "chi2", "f": "f", "t": "t", "r": "r", "z": "z", "chi2": "chi2"}.get(
        raw_kind.lower() if raw_kind not in ("χ2", "χ^2") else raw_kind, ""
    )
    op = str(p_operator or "=").strip()

    if kind not in SUPPORTED_STAT_TYPES:
        return {
            "status": STAT_STATUS_INPUT_ERROR,
            "error": f"Unsupported stat_type {stat_type!r}; choose from {sorted(SUPPORTED_STAT_TYPES)}",
        }
    if op not in VALID_P_OPERATORS:
        return {
            "status": STAT_STATUS_INPUT_ERROR,
            "error": f"Unsupported p_operator {p_operator!r}; choose from {sorted(VALID_P_OPERATORS)}",
        }
    if tails not in (1, 2):
        return {"status": STAT_STATUS_INPUT_ERROR, "error": "tails must be 1 or 2"}

    non_neg = kind in ("f", "chi2")
    try:
        stat_dec, stat_d, stat_lo, stat_hi = _parse_decimal_bounds(stat_str, non_negative=non_neg)
        p_dec, p_d, p_rep_lo, p_rep_hi = _parse_decimal_bounds(p_str, non_negative=True, max_abs=1.0)
        if p_dec > Decimal(1):
            raise ValueError("Reported p-value cannot exceed 1.0")
        if kind == "r":
            if abs(stat_dec) > Decimal(1):
                raise ValueError("Reported Pearson |r| cannot exceed 1.0")
            stat_lo = max(-1.0, min(1.0, stat_lo))
            stat_hi = max(-1.0, min(1.0, stat_hi))

        df1_bounds: tuple[float, float] = (0.0, 0.0)
        df2_bounds: tuple[float, float] = (0.0, 0.0)
        df1_point: float | None = None
        df2_point: float | None = None

        if kind in ("t", "f", "chi2", "r"):
            if df1 is None or str(df1).strip() == "":
                raise ValueError(f"{kind} requires df1")
            df1_dec, df1_d, d1_lo, d1_hi = _parse_decimal_bounds(df1, non_negative=True, max_abs=_MAX_DF)
            if df1_dec <= 0:
                raise ValueError("df1 must be > 0")
            df1_point = float(df1_dec)
            df1_bounds = (df1_point, df1_point) if df1_d == 0 else (max(1e-9, d1_lo), d1_hi)

        if kind == "f":
            if df2 is None or str(df2).strip() == "":
                raise ValueError("F statistic requires df2")
            df2_dec, df2_d, d2_lo, d2_hi = _parse_decimal_bounds(df2, non_negative=True, max_abs=_MAX_DF)
            if df2_dec <= 0:
                raise ValueError("df2 must be > 0")
            df2_point = float(df2_dec)
            df2_bounds = (df2_point, df2_point) if df2_d == 0 else (max(1e-9, d2_lo), d2_hi)
    except ValueError as exc:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

    # Evaluate corner & midpoint combinations across rounding intervals
    stat_cands = sorted({abs(float(stat_dec)), abs(stat_lo), abs(stat_hi), (0.0 if stat_lo <= 0.0 <= stat_hi else abs(float(stat_dec)))})
    if kind == "r":
        stat_cands = [min(1.0, c) for c in stat_cands]
    d1_cands = [None] if df1_point is None else sorted({df1_point, df1_bounds[0], df1_bounds[1]})
    d2_cands = [None] if df2_point is None else sorted({df2_point, df2_bounds[0], df2_bounds[1]})

    eff_tails = 1 if kind in ("f", "chi2") else tails
    try:
        p_point = compute_exact_pvalue(kind, float(stat_dec), df1=df1_point, df2=df2_point, tails=eff_tails)
        p_grid = [
            compute_exact_pvalue(kind, sc, df1=d1c, df2=d2c, tails=eff_tails)
            for sc in stat_cands
            for d1c in d1_cands
            for d2c in d2_cands
        ]
    except ArithmeticError as exc:
        return {"status": STAT_STATUS_INCONCLUSIVE, "error": str(exc)}
    except ValueError as exc:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

    p_min = min(p_grid)
    p_max = max(p_grid)
    p_rep_float = float(p_dec)
    p_rep_hi = min(1.0, p_rep_hi)

    # Check both rounding conventions on interval overlap & endpoint rounding
    interval_overlap = (p_min <= p_rep_hi + 1e-15) and (p_max >= p_rep_lo - 1e-15)
    up_lo, even_lo = _rounds_to_target(p_min, p_dec, p_d)
    up_hi, even_hi = _rounds_to_target(p_max, p_dec, p_d)
    up_pt, even_pt = _rounds_to_target(p_point, p_dec, p_d)

    half_up_ok = interval_overlap or up_lo or up_hi or up_pt
    half_even_ok = interval_overlap or even_lo or even_hi or even_pt

    alt_one_tail_match = False
    zero_p_truncation_candidate = False

    if op == "=":
        if p_dec == Decimal(0) and 0.0 < p_min < float(Decimal(1).scaleb(-p_d)):
            # Continuous test statistic has p > 0; 'p = 0.000' reflects display rounding/truncation
            zero_p_truncation_candidate = True
            status = STAT_STATUS_ROUNDING_DEPENDENT
        elif half_up_ok and half_even_ok:
            if not (p_rep_lo <= p_point <= p_rep_hi) and (up_pt != even_pt):
                status = STAT_STATUS_ROUNDING_DEPENDENT
            else:
                status = STAT_STATUS_CONSISTENT
        elif half_up_ok or half_even_ok:
            status = STAT_STATUS_ROUNDING_DEPENDENT
        else:
            # Check if one-tailed vs two-tailed explains the discrepancy
            if kind in ("t", "r", "z") and eff_tails == 2:
                p1_min, p1_max = 0.5 * p_min, 0.5 * p_max
                if p1_min <= p_rep_hi + 1e-15 and p1_max >= p_rep_lo - 1e-15:
                    alt_one_tail_match = True
            status = STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE if alt_one_tail_match else STAT_STATUS_MISMATCH
    elif op in ("<", "<="):
        thr = p_rep_float if op == "<" else p_rep_hi
        if p_max <= thr + 1e-15:
            status = STAT_STATUS_CONSISTENT
        elif p_min <= thr + 1e-15:
            status = STAT_STATUS_ROUNDING_DEPENDENT
        else:
            if kind in ("t", "r", "z") and eff_tails == 2 and 0.5 * p_min <= thr + 1e-15:
                alt_one_tail_match = True
                status = STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
            else:
                status = STAT_STATUS_MISMATCH
    else:  # ">" or ">="
        thr = p_rep_float if op == ">" else p_rep_lo
        if p_min >= thr - 1e-15:
            status = STAT_STATUS_CONSISTENT
        elif p_max >= thr - 1e-15:
            status = STAT_STATUS_ROUNDING_DEPENDENT
        else:
            status = STAT_STATUS_MISMATCH

    reported_sig = (p_rep_float < alpha) if op in ("<",) else (p_rep_float <= alpha if op in ("=", "<=") else False)
    recomputed_sig_all = p_max <= alpha
    recomputed_sig_any = p_min <= alpha
    alpha_boundary_crossed = (reported_sig and not recomputed_sig_any) or ((not reported_sig) and op in ("=", ">", ">=") and recomputed_sig_all)

    alt_explanations = [
        "One-tailed versus two-tailed hypothesis specification (halving or doubling p).",
        "Unreported multiple-comparison adjustment (Bonferroni, Holm, or Benjamini-Hochberg FDR) applied to p.",
        "Satterthwaite/Welch fractional degrees-of-freedom or Greenhouse-Geisser sphericity adjustment rounded in display.",
        "Software display truncation (e.g., reporting 'p = 0.000' when p < 0.0005) or continuity-corrected test variant.",
    ]

    return {
        "status": status,
        "stat_type": kind,
        "tails_evaluated": eff_tails,
        "reported": {
            "stat": str(stat_str).strip(),
            "df1": None if df1 is None else str(df1).strip(),
            "df2": None if df2 is None else str(df2).strip(),
            "p_operator": op,
            "p": str(p_str).strip(),
        },
        "recomputed": {
            "p_point": round(p_point, 12),
            "p_feasible_min": round(p_min, 12),
            "p_feasible_max": round(p_max, 12),
            "reported_p_interval": [round(p_rep_lo, 12), round(p_rep_hi, 12)],
            "round_half_up_compatible": half_up_ok,
            "round_half_even_compatible": half_even_ok,
            "one_tailed_match_candidate": alt_one_tail_match,
            "zero_p_truncation_candidate": zero_p_truncation_candidate,
            "alpha_005_boundary_crossed": alpha_boundary_crossed,
        },
        "observed_facts": (
            f"Reported {kind} statistic '{stat_str}' (df1={df1}, df2={df2}) with 'p {op} {p_str}'."
        ),
        "mathematical_tests": (
            f"Evaluated {eff_tails}-tailed closed input rounding intervals -> feasible p in "
            f"[{p_min:.8g}, {p_max:.8g}] (point p={p_point:.8g}; alpha={alpha} boundary crossed={alpha_boundary_crossed})."
        ),
        "alternative_explanations": alt_explanations,
    }


def scan_text_stat_triplets(text: str, *, max_matches: int = 500) -> dict[str, Any]:
    """Scan inline manuscript/table text for APA/biomedical test-statistic triplets."""
    raw = str(text or "")[:500_000]
    items: list[dict[str, Any]] = []
    for idx, m in enumerate(_INLINE_STAT_RE.finditer(raw), 1):
        if idx > max_matches:
            break
        kind_tok = m.group("kind")
        df1 = m.group("df1")
        df2 = m.group("df2")
        stat_s = m.group("stat")
        op = m.group("op")
        pval = m.group("pval")
        res = verify_stat_triplet(kind_tok, stat_s, pval, df1=df1, df2=df2, p_operator=op)
        res["matched_text"] = m.group(0).strip()
        items.append(res)

    counts: dict[str, int] = {}
    for it in items:
        st = str(it.get("status") or "UNKNOWN")
        counts[st] = counts.get(st, 0) + 1
    return {
        "total_triplets_found": len(items),
        "status_counts": counts,
        "results": items,
    }
