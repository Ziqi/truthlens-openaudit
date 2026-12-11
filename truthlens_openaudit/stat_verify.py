# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic test-statistic & two-group summary <-> p-value interval verifier (`stat_verify` v0.4.1).

Pure Python >= 3.10 standard-library implementation (zero SciPy / R runtime dependency):
  - Log-space regularized incomplete Beta I_x(a, b) and upper incomplete Gamma Q(a, x)
    with dynamic O(sqrt(df)) iteration budgets (< 1e-13 precision across df <= 10^6) +
    Temme (1979) and Peizer-Pratt (1968) uniform saddle-point expansions up to df = 10^8
    across t, F, chi2, Cochran's meta-analysis Q(df), Pearson r, and normal z distributions.
  - Interior golden-section + 21-point scan on fractional df1 for F tests (eliminating
    non-monotonic corner-grid narrowing near F ~ 1).
  - Exact directional half-open / banker's rounding pre-images (`ROUND_HALF_UP` vs
    `ROUND_HALF_EVEN`), three-tier APA triage for `p = 0.000` (`< 0.5*10^-d` rounding-consistent
    with APA `p < .001` note; `[0.5*10^-d, 10^-d)` floor/truncation convention-dependent;
    `>= 10^-d` mismatch), and explicit `zero_threshold_notation` handling for `p < 0.000`.
  - Word-boundary inline APA/biomedical scanner (`t`, `F`, `chi2`/`χ2`, `r`, `z`, `Q(df)`) with
    `+-200`-character `OneTailedTxt` context detection (`ONE_TAILED_TEXT_SUPPORTED` vs
    `ONE_TAILED_OR_CORRECTED_CANDIDATE`) and symmetric bilingual EN/ZH explanations.
  - `verify_two_group_summary`: closed-interval Student & Welch t-test p-value envelope from
    two-group `(mean, sd, n)` summaries, plus exact binary `2x2` `(k1, n1, k2, n2)` Pearson chi2
    (uncorrected, N-1, Yates) and Fisher exact test (minimum-likelihood & doubled one-tail)
    verification under strict single-row epistemic neutrality.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from typing import Any

from truthlens_openaudit.grim import parse_strict_int, rounding_preimage_numerators

STAT_STATUS_CONSISTENT = "CONSISTENT"
STAT_STATUS_ROUNDING_DEPENDENT = "ROUNDING_CONVENTION_DEPENDENT"
STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED = "ONE_TAILED_TEXT_SUPPORTED"
STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE = "ONE_TAILED_OR_CORRECTED_CANDIDATE"
STAT_STATUS_MISMATCH = "STAT_P_MISMATCH"
STAT_STATUS_INCONCLUSIVE = "INCONCLUSIVE"
STAT_STATUS_INPUT_ERROR = "INPUT_ERROR"

SUPPORTED_STAT_TYPES = frozenset({"t", "f", "chi2", "r", "z", "q"})
VALID_P_OPERATORS = frozenset({"=", "<", "<=", ">", ">="})

_LENTZ_BASE_ITER = 2_000
_LENTZ_MAX_CAP = 60_000
_LENTZ_EPS = 3.0e-15
_LENTZ_TINY = 1.0e-300
_TEMME_GAMMA_THRESHOLD = 100_000.0
_MAX_DF = 1.0e8
_MAX_STAT_ABS = 1.0e7
_MAX_BINARY_FISHER_N = 250_000
_DECIMAL_STR_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?$")

# Strict left non-word boundary prevents 'Effect = 0.5' -> t or 'Error = 0.2' -> r false matches (fixes Opus B5-27).
# Parenthesized (df) is required for t/F/chi2/r/Q in prose scanning (uppercase Q only so Tukey's two-df q(k,df) is never misread as chi2); z allows optional (df) or bare 'z = ...'.
_INLINE_STAT_RE = re.compile(
    r"""
    (?<![A-Za-z0-9_])
    (?:
        (?P<kind_df>t|T|F|f|chi2|CHI2|χ2|χ\^2|r|R|Q)
        \s*
        \(\s*
        (?P<df1>\d+(?:\.\d+)?)
        (?:\s*,\s*(?:[Nn]\s*=\s*\d+\s*,\s*)?(?P<df2>\d+(?:\.\d+)?))?
        (?:\s*,\s*[Nn]\s*=\s*\d+)?
        \s*\)
      |
        (?P<kind_z>z|Z)
        (?:
            \s*\(\s*(?P<z_df>\d+(?:\.\d+)?)\s*\)
        )?
    )
    \s*=\s*
    (?P<stat>[+-]?(?:\d+(?:\.\d*)?|\.\d+))
    \s*[,;]\s*
    [pP]\s*(?P<op><=|>=|=|<|>)\s*
    (?P<pval>(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,3})?)
    (?:\s*[×x*·⋅]\s*10\s*\^?\s*(?P<pow10>[+−-]?\d{1,3}))?
    (?!(?:\.\d|[\deE\^−]))
    (?!\s*(?:[×x*·⋅]\s*10|10\s*[\^−-]))
    """,
    re.VERBOSE,
)

_ONE_TAILED_CONTEXT_RE = re.compile(
    r"(?<!\bnot\s)(?<!\bthan\s)(?:\bone[-_\s]?(?:tailed|sided)\b|\bdirectional\s+(?:test|hypothesis|prediction|p[-_\s]?value)\b|(?<!非)(?<!不是)单侧|(?<!非)(?<!不是)单尾)",
    re.IGNORECASE,
)


def _beta_cf(a: float, b: float, x: float) -> float:
    """Evaluate continued fraction for I_x(a, b) via modified Lentz's method with dynamic O(sqrt(a+b)) budget."""
    max_iter = min(_LENTZ_MAX_CAP, max(_LENTZ_BASE_ITER, int(6.0 * math.sqrt(a + b)) + 1_000))
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _LENTZ_TINY:
        d = _LENTZ_TINY
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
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
    """Regularized incomplete Beta I_x(a, b) in [0, 1] with log-space prefactor & asymptotic protection."""
    if a <= 0.0 or b <= 0.0 or not math.isfinite(x):
        raise ValueError("Invalid parameters for regularized incomplete Beta")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0

    # Peizer-Pratt (1968, JASA 63:1416-1456, Eq. 2.2) normal-deviance approximation for massive (a, b) > 5e5
    if a > 500_000.0 and b > 500_000.0:
        n_tot = a + b - 1.0
        q_x = 1.0 - x
        d1 = (
            a
            - (1.0 / 3.0)
            - (n_tot + (1.0 / 3.0)) * x
            + 0.02 * (q_x / a - x / b + (0.5 - x) / (a + b))
        )
        u1 = (a - 0.5) / (n_tot * x)
        u2 = (b - 0.5) / (n_tot * q_x)
        if u1 > 0.0 and u2 > 0.0:
            def _pp_g(t: float) -> float:
                if abs(t - 1.0) < 1.0e-5:
                    dt = t - 1.0
                    return -dt / 3.0 + (dt * dt) / 6.0 - (dt ** 3) / 10.0
                return (1.0 - t * t + 2.0 * t * math.log(t)) / ((1.0 - t) * (1.0 - t))

            rad_num = 1.0 + q_x * _pp_g(u1) + x * _pp_g(u2)
            rad_den = (n_tot + (1.0 / 6.0)) * x * q_x
            if rad_num > 0.0 and rad_den > 0.0:
                z_pp = d1 * math.sqrt(rad_num / rad_den)
                return min(1.0, max(0.0, 0.5 * math.erfc(z_pp / math.sqrt(2.0))))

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


def _temme_upper_gamma_large_a(a: float, x: float) -> float:
    """Temme (1979) / NIST DLMF 8.11.10 uniform saddle-point asymptotic expansion for Q(a, x) at a > 100,000."""
    lam = x / a
    u = lam - 1.0
    if abs(u) < 1.0e-3:
        half_eta2 = (u * u) * (
            0.5 - u / 3.0 + (u * u) / 4.0 - (u ** 3) / 5.0 + (u ** 4) / 6.0 - (u ** 5) / 7.0 + (u ** 6) / 8.0
        )
        eta = math.copysign(math.sqrt(max(0.0, 2.0 * half_eta2)), u)
        # Taylor series for -c0(eta) = 1/u - 1/eta = -1/3 + eta/12 - 23*eta^2/540 ...
        neg_c0 = -1.0 / 3.0 + eta / 12.0 - (23.0 * eta * eta) / 540.0
    else:
        half_eta2 = max(0.0, u - math.log(lam))
        eta = math.copysign(math.sqrt(2.0 * half_eta2), u)
        neg_c0 = (1.0 / u) - (1.0 / eta)

    main_term = 0.5 * math.erfc(eta * math.sqrt(0.5 * a))
    exp_arg = -a * half_eta2
    corr = 0.0 if exp_arg < -745.0 else (math.exp(exp_arg) / math.sqrt(2.0 * math.pi * a)) * neg_c0
    return min(1.0, max(0.0, main_term + corr))


def reg_upper_gamma(a: float, x: float) -> float:
    """Regularized upper incomplete Gamma Q(a, x) = Gamma(a, x) / Gamma(a) up to df = 10^8."""
    if a <= 0.0 or not math.isfinite(x):
        raise ValueError("Invalid parameters for regularized upper Gamma")
    if x <= 0.0:
        return 1.0

    if a > _TEMME_GAMMA_THRESHOLD:
        return _temme_upper_gamma_large_a(a, x)

    max_iter = min(_LENTZ_MAX_CAP, max(_LENTZ_BASE_ITER, int(18.0 * math.sqrt(a)) + 1_000))
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(max_iter):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) <= abs(total) * _LENTZ_EPS:
                ln_p = -x + a * math.log(x) - math.lgamma(a)
                if ln_p < -745.0:
                    return 1.0
                p_low = total * math.exp(ln_p)
                return min(1.0, max(0.0, 1.0 - p_low))
        return _temme_upper_gamma_large_a(a, x)

    b = x + 1.0 - a
    c = 1.0 / _LENTZ_TINY
    d = 1.0 / b if abs(b) >= _LENTZ_TINY else 1.0 / _LENTZ_TINY
    h = d
    for i in range(1, max_iter + 1):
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
    return _temme_upper_gamma_large_a(a, x)


def compute_exact_pvalue(
    stat_type: str,
    stat_val: float,
    *,
    df1: float | None = None,
    df2: float | None = None,
    tails: int = 2,
) -> float:
    """Compute exact p-value for t, F, chi2, Cochran's Q (chi2), Pearson r, or normal z."""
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

    if kind in ("chi2", "q"):
        if df1 is None or df1 <= 0.0:
            raise ValueError(f"{kind} statistic requires df1 > 0")
        if stat_val < 0.0:
            raise ValueError(f"{kind} statistic must be >= 0")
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


def _parse_decimal_bounds(
    raw: str | int | float,
    *,
    non_negative: bool = False,
    max_abs: float = _MAX_STAT_ABS,
) -> tuple[Decimal, int, float, float]:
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
        exp = dec.as_tuple().exponent
        decimals = max(0, -int(exp)) if isinstance(exp, int) else 0
        half_ulp = Decimal(1).scaleb(-decimals) / Decimal(2)
        lo_d = dec - half_ulp
        hi_d = dec + half_ulp
        if non_negative and lo_d < 0:
            lo_d = Decimal(0)
        return dec, decimals, float(lo_d), float(hi_d)


def _rel_tol(a: float, b: float = 0.0) -> float:
    """Scale-relative floating-point comparison tolerance safe across scientific notation down to 1e-300."""
    return 1.0e-12 * max(abs(a), abs(b), 1.0e-300)


def _rounds_to_target(val: float, target_dec: Decimal, decimals: int) -> tuple[bool, bool]:
    """Check if `val` rounds to `target_dec` at `decimals` places under HALF_UP and HALF_EVEN."""
    if decimals > 320 or not math.isfinite(val):
        return (False, False)
    with localcontext() as ctx:
        ctx.prec = max(60, decimals + 28)
        dval = Decimal(f"{val:.16e}")
        q = Decimal(1).scaleb(-decimals)
        up_hit = dval.quantize(q, rounding=ROUND_HALF_UP) == target_dec
        even_hit = dval.quantize(q, rounding=ROUND_HALF_EVEN) == target_dec
        return up_hit, even_hit


def _interval_hits_rounding_preimage(
    p_min: float,
    p_max: float,
    p_point: float,
    p_dec: Decimal,
    p_d: int,
    elem_mode: str,
) -> bool:
    """Exact half-open / banker's pre-image intersection check for [p_min, p_max] against p_dec (scale-invariant down to 1e-300)."""
    if p_d > 320:
        return False
    with localcontext() as ctx:
        ctx.prec = max(60, p_d + 28)
        m_int = int((p_dec * (Decimal(10) ** p_d)).to_integral_value(rounding=ROUND_HALF_EVEN))
    a_lo, a_hi, lo_c, hi_c, den = rounding_preimage_numerators(m_int, p_d, elem_mode)
    r_lo = max(0.0, a_lo / den)
    r_hi = min(1.0, a_hi / den)
    if a_lo < 0:
        lo_c = True
    if a_hi > den:
        hi_c = True

    ov_lo = max(p_min, r_lo)
    ov_hi = min(p_max, r_hi)
    tol_ov = _rel_tol(ov_lo, ov_hi)
    if ov_lo < ov_hi - tol_ov:
        return True
    if ov_lo > ov_hi + tol_ov:
        return False

    # Boundary-touch / tie point: inspect exact openness & Decimal quantize of endpoints
    up_lo, ev_lo = _rounds_to_target(p_min, p_dec, p_d)
    up_hi, ev_hi = _rounds_to_target(p_max, p_dec, p_d)
    up_pt, ev_pt = _rounds_to_target(p_point, p_dec, p_d)
    if elem_mode == "half_up":
        if up_lo or up_hi or up_pt:
            return True
    elif elem_mode == "half_even":
        if ev_lo or ev_hi or ev_pt:
            return True

    touch = 0.5 * (ov_lo + ov_hi)
    if abs(touch - r_lo) <= _rel_tol(touch, r_lo) and not lo_c:
        return False
    if abs(touch - r_hi) <= _rel_tol(touch, r_hi) and not hi_c:
        return False
    return True


def _golden_opt_df1_f(
    stat_val: float,
    d1_lo: float,
    d1_hi: float,
    d2_val: float,
    *,
    maximize: bool,
) -> float:
    """Golden-section search on [d1_lo, d1_hi] for F-test p-value extremum (fixes Grok L61 non-monotonicity)."""
    phi = 0.5 * (math.sqrt(5.0) - 1.0)
    a, b = d1_lo, d1_hi
    c = b - phi * (b - a)
    d = a + phi * (b - a)
    fc = compute_exact_pvalue("f", stat_val, df1=c, df2=d2_val, tails=1)
    fd = compute_exact_pvalue("f", stat_val, df1=d, df2=d2_val, tails=1)
    for _ in range(32):
        if (fc > fd) if maximize else (fc < fd):
            b = d
            d = c
            fd = fc
            c = b - phi * (b - a)
            fc = compute_exact_pvalue("f", stat_val, df1=c, df2=d2_val, tails=1)
        else:
            a = c
            c = d
            fc = fd
            d = a + phi * (b - a)
            fd = compute_exact_pvalue("f", stat_val, df1=d, df2=d2_val, tails=1)
    mid = 0.5 * (a + b)
    return compute_exact_pvalue("f", stat_val, df1=mid, df2=d2_val, tails=1)


def _evaluate_p_against_reported(
    *,
    p_min: float,
    p_max: float,
    p_point: float,
    p_dec: Decimal,
    p_d: int,
    p_rep_lo: float,
    p_rep_hi: float,
    p_str: str,
    op: str,
    allow_one_tail_alt: bool,
    one_tailed_context_detected: bool,
    alpha: float,
) -> dict[str, Any]:
    """Unified p-interval vs reported p triage (exact half-open pre-images + 3-tier p=0.000 + p<0.000)."""
    p_rep_float = float(p_dec)
    p_rep_hi_c = min(1.0, p_rep_hi)

    half_up_ok = _interval_hits_rounding_preimage(p_min, p_max, p_point, p_dec, p_d, "half_up")
    half_even_ok = _interval_hits_rounding_preimage(p_min, p_max, p_point, p_dec, p_d, "half_even")

    alt_one_tail_match = False
    zero_p_truncation_candidate = False
    zero_p_triage: str | None = None
    zero_threshold_notation = False
    apa_notation_note: str | None = None

    lt_suggestion = f"p < .{('0' * max(0, p_d - 1)) + '1'}" if p_d >= 1 else "p < .001"

    if op == "=":
        if p_dec == Decimal(0):
            half_bin = 0.5 * (10.0 ** (-p_d)) if p_d >= 1 else 0.5
            full_bin = (10.0 ** (-p_d)) if p_d >= 1 else 1.0
            if p_min < half_bin:
                # Tier 1: True p rounds to 0.000 under standard rounding; add APA style advisory
                status = STAT_STATUS_CONSISTENT
                half_up_ok = True
                half_even_ok = True
                zero_p_triage = "ROUNDING_CONSISTENT_APA_PREFER_LT"
                apa_notation_note = f"Numerically rounds to {p_str}; APA 7th style recommends reporting {lt_suggestion}."
            elif p_min < full_bin:
                # Tier 2: [0.5*10^-d, 10^-d) only maps to 0.000 under floor/truncation (e.g. SPSS display truncation)
                status = STAT_STATUS_ROUNDING_DEPENDENT
                zero_p_truncation_candidate = True
                zero_p_triage = "FLOOR_TRUNCATION_ONLY"
                apa_notation_note = f"Recomputed p lies in [{half_bin:g}, {full_bin:g}); matches {p_str} only under floor/truncation (APA recommends {lt_suggestion})."
            else:
                # Tier 3: p >= 10^-d
                zero_p_triage = "EXCEEDS_ZERO_BIN"
                if allow_one_tail_alt and (0.5 * p_min < full_bin):
                    alt_one_tail_match = True
                    status = (
                        STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED
                        if one_tailed_context_detected
                        else STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
                    )
                else:
                    status = STAT_STATUS_MISMATCH
        elif half_up_ok and half_even_ok:
            status = STAT_STATUS_CONSISTENT
        elif half_up_ok or half_even_ok:
            status = STAT_STATUS_ROUNDING_DEPENDENT
        else:
            if allow_one_tail_alt:
                p1_min, p1_max, p1_pt = 0.5 * p_min, 0.5 * p_max, 0.5 * p_point
                u1 = _interval_hits_rounding_preimage(p1_min, p1_max, p1_pt, p_dec, p_d, "half_up")
                e1 = _interval_hits_rounding_preimage(p1_min, p1_max, p1_pt, p_dec, p_d, "half_even")
                if u1 or e1:
                    alt_one_tail_match = True
            if alt_one_tail_match:
                status = (
                    STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED
                    if one_tailed_context_detected
                    else STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
                )
            else:
                status = STAT_STATUS_MISMATCH
    elif op in ("<", "<="):
        if op == "<" and p_dec == Decimal(0):
            # Impossible strict inequality 'p < 0.000' -> flag as zero_threshold_notation (likely 'p < .001' typo)
            zero_threshold_notation = True
            full_bin = 10.0 ** (-max(1, p_d))
            if p_min < full_bin:
                status = STAT_STATUS_ROUNDING_DEPENDENT
                apa_notation_note = f"Strict inequality 'p < {p_str}' is mathematically impossible for p > 0; likely intended '{lt_suggestion}'."
            else:
                status = STAT_STATUS_MISMATCH
        else:
            thr = p_rep_float if op == "<" else p_rep_hi_c
            tol_t = _rel_tol(thr)
            if (p_max < thr if (op == "<" and p_min == p_max) else p_max <= thr + tol_t):
                status = STAT_STATUS_CONSISTENT
            elif p_min <= thr + tol_t:
                status = STAT_STATUS_ROUNDING_DEPENDENT
            else:
                if allow_one_tail_alt and 0.5 * p_min <= thr + tol_t:
                    alt_one_tail_match = True
                    status = (
                        STAT_STATUS_ONE_TAILED_TEXT_SUPPORTED
                        if one_tailed_context_detected
                        else STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
                    )
                else:
                    status = STAT_STATUS_MISMATCH
    else:  # ">" or ">="
        thr = p_rep_float if op == ">" else p_rep_lo
        tol_t = _rel_tol(thr)
        if (p_min > thr if (op == ">" and p_min == p_max) else p_min >= thr - tol_t):
            status = STAT_STATUS_CONSISTENT
        elif p_max >= thr - tol_t:
            status = STAT_STATUS_ROUNDING_DEPENDENT
        else:
            status = STAT_STATUS_MISMATCH

    reported_sig = (p_rep_float < alpha) if op == "<" else (p_rep_float <= alpha if op in ("=", "<=") else False)
    if zero_threshold_notation:
        reported_sig = True
    recomputed_sig_all = p_max <= alpha
    recomputed_sig_any = p_min <= alpha
    alpha_boundary_crossed = (reported_sig and not recomputed_sig_any) or (
        (not reported_sig) and op in ("=", ">", ">=") and recomputed_sig_all
    )

    return {
        "status": status,
        "half_up_ok": half_up_ok,
        "half_even_ok": half_even_ok,
        "alt_one_tail_match": alt_one_tail_match,
        "zero_p_truncation_candidate": zero_p_truncation_candidate,
        "zero_p_triage": zero_p_triage,
        "zero_threshold_notation": zero_threshold_notation,
        "apa_notation_note": apa_notation_note,
        "alpha_boundary_crossed": alpha_boundary_crossed,
        "p_rep_hi_clamped": p_rep_hi_c,
    }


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
    one_tailed_context_detected: bool = False,
) -> dict[str, Any]:
    """Verify consistency of a reported (statistic, df, p) tuple across exact rounding pre-images."""
    raw_kind = str(stat_type or "").strip()
    kind = {
        "χ2": "chi2",
        "χ^2": "chi2",
        "chi2": "chi2",
        "f": "f",
        "t": "t",
        "r": "r",
        "z": "z",
        "q": "q",
    }.get(raw_kind.lower() if raw_kind not in ("χ2", "χ^2") else raw_kind, "")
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

    non_neg = kind in ("f", "chi2", "q")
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
        df1_d = 0

        if kind in ("t", "f", "chi2", "q", "r"):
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
        elif df2 is not None and str(df2).strip() != "":
            raise ValueError(
                f"{kind} statistic takes at most one degree of freedom (unexpected df2={df2!r}; "
                "note two-df q(k, df) is Tukey's studentized range, not chi-square)"
            )
    except ValueError as exc:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

    stat_cands = sorted(
        {
            abs(float(stat_dec)),
            abs(stat_lo),
            abs(stat_hi),
            (0.0 if stat_lo <= 0.0 <= stat_hi else abs(float(stat_dec))),
        }
    )
    if kind == "r":
        stat_cands = [min(1.0, c) for c in stat_cands]

    if df1_point is None:
        d1_cands: list[float | None] = [None]
    elif kind == "f" and df1_d > 0 and df1_bounds[1] > df1_bounds[0]:
        # 21-point interior grid on fractional df1 to capture non-monotonicity near F ~ 1 (fixes Grok L61)
        span_d1 = df1_bounds[1] - df1_bounds[0]
        d1_cands = sorted({df1_point, *(df1_bounds[0] + (i / 20.0) * span_d1 for i in range(21))})
    else:
        d1_cands = sorted({df1_point, df1_bounds[0], df1_bounds[1]})

    d2_cands: list[float | None] = [None] if df2_point is None else sorted({df2_point, df2_bounds[0], df2_bounds[1]})

    eff_tails = 1 if kind in ("f", "chi2", "q") else tails
    try:
        p_point = compute_exact_pvalue(kind, float(stat_dec), df1=df1_point, df2=df2_point, tails=eff_tails)
        p_grid = [
            compute_exact_pvalue(kind, sc, df1=d1c, df2=d2c, tails=eff_tails)
            for sc in stat_cands
            for d1c in d1_cands
            for d2c in d2_cands
        ]
        if kind == "f" and df1_d > 0 and df1_bounds[1] > df1_bounds[0]:
            for sc in (stat_cands[0], stat_cands[-1]):
                for d2c in d2_cands:
                    if d2c is not None:
                        p_grid.append(_golden_opt_df1_f(sc, df1_bounds[0], df1_bounds[1], d2c, maximize=False))
                        p_grid.append(_golden_opt_df1_f(sc, df1_bounds[0], df1_bounds[1], d2c, maximize=True))
    except ArithmeticError as exc:
        return {"status": STAT_STATUS_INCONCLUSIVE, "error": str(exc)}
    except ValueError as exc:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

    p_min = min(p_grid)
    p_max = max(p_grid)

    triage = _evaluate_p_against_reported(
        p_min=p_min,
        p_max=p_max,
        p_point=p_point,
        p_dec=p_dec,
        p_d=p_d,
        p_rep_lo=p_rep_lo,
        p_rep_hi=p_rep_hi,
        p_str=str(p_str).strip(),
        op=op,
        allow_one_tail_alt=(kind in ("t", "r", "z") and eff_tails == 2),
        one_tailed_context_detected=one_tailed_context_detected,
        alpha=alpha,
    )
    status = triage["status"]

    alt_explanations_en = [
        "One-tailed versus two-tailed hypothesis specification (halving or doubling p).",
        "Unreported multiple-comparison adjustment (Bonferroni, Holm, or Benjamini-Hochberg FDR) applied to p.",
        "Satterthwaite/Welch fractional degrees-of-freedom or Greenhouse-Geisser sphericity adjustment rounded in display.",
        "Software display truncation (e.g., reporting 'p = 0.000' when p < 0.001) or continuity-corrected test variant.",
    ]
    alt_explanations_zh = [
        "单侧检验（One-tailed）与双侧检验（Two-tailed）假设方向约定差异（p 值减半或加倍）。",
        "对报告 p 值施加了多重比较校正（如 Bonferroni、Holm 或 Benjamini-Hochberg FDR）。",
        "Welch 异方差或 Greenhouse-Geisser 球形校正产生的小数自由度在文本展示中被舍入。",
        "统计软件显示截断（如 SPSS 将 p < 0.001 显示为 p = .000）或连续性校正检验变体。",
    ]

    obs_en = f"Reported {kind} statistic '{stat_str}' (df1={df1}, df2={df2}) with 'p {op} {p_str}'."
    obs_zh = f"报告检验统计量：{kind}={stat_str}（df1={df1}, df2={df2}），报告显著性：p {op} {p_str}。"
    math_en = (
        f"Evaluated {eff_tails}-tailed input rounding pre-images -> feasible p in "
        f"[{p_min:.8g}, {p_max:.8g}] (point p={p_point:.8g}; status={status}; alpha={alpha} boundary crossed={triage['alpha_boundary_crossed']})."
        + (f" Note: {triage['apa_notation_note']}" if triage["apa_notation_note"] else "")
    )
    math_zh = (
        f"经 {eff_tails} 侧输入舍入原像重算，可行 p 值闭区间为 [{p_min:.8g}, {p_max:.8g}]（点估计 p={p_point:.8g}；判定={status}；"
        f"alpha={alpha} 显著性阈值跨越={triage['alpha_boundary_crossed']}）。"
        + (f" 提示：{triage['apa_notation_note']}" if triage["apa_notation_note"] else "")
    )

    return {
        "status": status,
        "stat_type": kind,
        "tails_evaluated": eff_tails,
        "one_tailed_context_detected": one_tailed_context_detected,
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
            "reported_p_interval": [round(p_rep_lo, 12), round(triage["p_rep_hi_clamped"], 12)],
            "round_half_up_compatible": triage["half_up_ok"],
            "round_half_even_compatible": triage["half_even_ok"],
            "one_tailed_match_candidate": triage["alt_one_tail_match"],
            "zero_p_truncation_candidate": triage["zero_p_truncation_candidate"],
            "zero_p_triage": triage["zero_p_triage"],
            "zero_threshold_notation": triage["zero_threshold_notation"],
            "apa_notation_note": triage["apa_notation_note"],
            "alpha_005_boundary_crossed": triage["alpha_boundary_crossed"],
        },
        "observed_facts": obs_en,
        "observed_facts_zh": obs_zh,
        "mathematical_tests": math_en,
        "mathematical_tests_zh": math_zh,
        "alternative_explanations": alt_explanations_en,
        "alternative_explanations_zh": alt_explanations_zh,
        "explanation": {
            "observation_en": obs_en,
            "observation_zh": obs_zh,
            "mathematical_basis_en": math_en,
            "mathematical_basis_zh": math_zh,
            "alternative_explanations_en": alt_explanations_en,
            "alternative_explanations_zh": alt_explanations_zh,
            "summary_en": f"Status={status}; {obs_en} {math_en}",
        },
    }


def scan_text_stat_triplets(text: str, *, max_matches: int = 500) -> dict[str, Any]:
    """Scan inline manuscript/table text for APA/biomedical test-statistic triplets with +-200-char OneTailedTxt context."""
    raw = str(text or "")[:500_000]
    items: list[dict[str, Any]] = []
    for idx, m in enumerate(_INLINE_STAT_RE.finditer(raw), 1):
        if idx > max_matches:
            break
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
            exp_norm = pow10.replace("−", "-")
            pval = f"{pval}e{exp_norm}"

        ctx_lo = max(0, m.start() - 200)
        ctx_hi = min(len(raw), m.end() + 200)
        has_one_tail_ctx = bool(_ONE_TAILED_CONTEXT_RE.search(raw[ctx_lo:ctx_hi]))

        res = verify_stat_triplet(
            kind_tok,
            stat_s,
            pval,
            df1=df1,
            df2=df2,
            p_operator=op,
            one_tailed_context_detected=has_one_tail_ctx,
        )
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


# ---------------------------------------------------------------------------
# Two-Group Summary -> p-Value Closed-Interval Verifier (Continuous & 2x2 Binary)
# ---------------------------------------------------------------------------


def _student_t_p_value(delta: float, s1: float, n1: int, s2: float, n2: int, tails: int) -> float:
    df = float(n1 + n2 - 2)
    num_var = (n1 - 1) * (s1 * s1) + (n2 - 1) * (s2 * s2)
    if num_var <= 0.0:
        return 1.0 if delta == 0.0 else 0.0
    se = math.sqrt((num_var / df) * (1.0 / n1 + 1.0 / n2))
    if se <= 0.0:
        return 1.0 if delta == 0.0 else 0.0
    return compute_exact_pvalue("t", delta / se, df1=df, tails=tails)


def _welch_t_p_value(delta: float, s1: float, n1: int, s2: float, n2: int, tails: int) -> float:
    v1 = (s1 * s1) / n1
    v2 = (s2 * s2) / n2
    v_sum = v1 + v2
    if v_sum <= 0.0:
        return 1.0 if delta == 0.0 else 0.0
    denom_df = (v1 * v1) / (n1 - 1) + (v2 * v2) / (n2 - 1)
    df_w = (v_sum * v_sum) / max(1.0e-300, denom_df)
    se = math.sqrt(v_sum)
    return compute_exact_pvalue("t", delta / se, df1=df_w, tails=tails)


def _fisher_exact_2x2(a: int, b: int, c: int, d: int) -> dict[str, float]:
    """Exact 2x2 hypergeometric Fisher test (minimum-likelihood two-sided, doubled one-tail, and one-tailed)."""
    r1 = a + b
    r2 = c + d
    c1 = a + c
    n_tot = r1 + r2
    x_min = max(0, c1 - r2)
    x_max = min(r1, c1)

    log_const = (
        math.lgamma(r1 + 1)
        + math.lgamma(r2 + 1)
        + math.lgamma(c1 + 1)
        + math.lgamma(n_tot - c1 + 1)
        - math.lgamma(n_tot + 1)
    )
    log_probs: list[float] = []
    xs = list(range(x_min, x_max + 1))
    for x in xs:
        lp = (
            log_const
            - math.lgamma(x + 1)
            - math.lgamma(r1 - x + 1)
            - math.lgamma(c1 - x + 1)
            - math.lgamma(r2 - (c1 - x) + 1)
        )
        log_probs.append(lp)

    max_lp = max(log_probs)
    unnorm = [math.exp(lp - max_lp) for lp in log_probs]
    z_sum = sum(unnorm)
    probs = [u / z_sum for u in unnorm]

    obs_idx = a - x_min
    p_obs = probs[obs_idx]
    p_left = min(1.0, sum(probs[: obs_idx + 1]))
    p_right = min(1.0, sum(probs[obs_idx:]))
    p_one = min(p_left, p_right)
    p_doubled = min(1.0, 2.0 * p_one)

    # Bracket floating-point lgamma symmetry ties cleanly between (1 - 1e-12) and (1 + 1e-7)
    p_ml_strict = min(1.0, sum(pr for pr in probs if pr <= p_obs * (1.0 - 1.0e-12) or pr == p_obs))
    p_ml_std = min(1.0, sum(pr for pr in probs if pr <= p_obs * (1.0 + 1.0e-7)))
    return {
        "fisher_two_sided_min_likelihood_min": min(p_ml_strict, p_ml_std),
        "fisher_two_sided_min_likelihood_max": max(p_ml_strict, p_ml_std),
        "fisher_two_sided_min_likelihood": p_ml_std,
        "fisher_two_sided_doubled_one_tail": p_doubled,
        "fisher_one_sided": p_one,
    }


def verify_two_group_summary(
    *,
    p_str: str,
    n1: int | str,
    n2: int | str,
    mean1: str | int | float | None = None,
    sd1: str | int | float | None = None,
    mean2: str | int | float | None = None,
    sd2: str | int | float | None = None,
    k1: int | str | None = None,
    k2: int | str | None = None,
    outcome_type: str = "auto",
    test_variant: str = "either",
    p_operator: str = "=",
    tails: int = 2,
    alpha: float = 0.05,
    label: str = "",
) -> dict[str, Any]:
    """Verify single-row two-group summary statistics <-> p-value consistency (continuous Mean+-SD or binary 2x2).

    Strictly single-row arithmetic verification only; never computes cross-variable independence fabrication scores.
    """
    op = str(p_operator or "=").strip()
    if op not in VALID_P_OPERATORS:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": f"Unsupported p_operator {p_operator!r}"}
    if tails not in (1, 2):
        return {"status": STAT_STATUS_INPUT_ERROR, "error": "tails must be 1 or 2"}

    mode = (outcome_type or "auto").strip().lower()
    if mode == "auto":
        if k1 is not None and k2 is not None and mean1 is None:
            mode = "binary"
        elif mean1 is not None and sd1 is not None and mean2 is not None and sd2 is not None:
            mode = "continuous"
        else:
            return {
                "status": STAT_STATUS_INPUT_ERROR,
                "error": "Specify continuous (mean1, sd1, n1, mean2, sd2, n2, p_str) or binary (k1, n1, k2, n2, p_str)",
            }

    try:
        p_dec, p_d, p_rep_lo, p_rep_hi = _parse_decimal_bounds(p_str, non_negative=True, max_abs=1.0)
        if p_dec > Decimal(1):
            raise ValueError("Reported p-value cannot exceed 1.0")
    except ValueError as exc:
        return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

    if mode == "continuous":
        variant = (test_variant or "either").strip().lower()
        if variant not in {"either", "student", "welch"}:
            return {"status": STAT_STATUS_INPUT_ERROR, "error": "continuous test_variant must be 'either', 'student', or 'welch'"}
        try:
            if mean1 is None or sd1 is None or mean2 is None or sd2 is None:
                raise ValueError("Continuous two-group check requires mean1, sd1, mean2, sd2")
            n1_i = parse_strict_int(n1, field_name="n1", min_val=2, max_val=int(_MAX_DF))
            n2_i = parse_strict_int(n2, field_name="n2", min_val=2, max_val=int(_MAX_DF))
            m1_dec, _, m1_lo, m1_hi = _parse_decimal_bounds(mean1)
            s1_dec, _, s1_lo, s1_hi = _parse_decimal_bounds(sd1, non_negative=True)
            m2_dec, _, m2_lo, m2_hi = _parse_decimal_bounds(mean2)
            s2_dec, _, s2_lo, s2_hi = _parse_decimal_bounds(sd2, non_negative=True)
        except ValueError as exc:
            return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

        delta_pt = abs(float(m1_dec - m2_dec))
        delta_max = max(abs(m1_hi - m2_lo), abs(m2_hi - m1_lo))
        if m1_lo <= m2_hi and m2_lo <= m1_hi:
            delta_min = 0.0
        else:
            delta_min = min(abs(m1_lo - m2_hi), abs(m2_lo - m1_hi))

        try:
            # Exact monotonic Student equal-variance t-test p-value bounds
            p_stu_pt = _student_t_p_value(delta_pt, float(s1_dec), n1_i, float(s2_dec), n2_i, tails)
            p_stu_min = _student_t_p_value(delta_max, s1_lo, n1_i, s2_lo, n2_i, tails)
            p_stu_max = _student_t_p_value(delta_min, s1_hi, n1_i, s2_hi, n2_i, tails)
            if p_stu_min > p_stu_max:
                p_stu_min, p_stu_max = p_stu_max, p_stu_min

            # Welch Satterthwaite t-test p-value bounds across 5x5 SD box + equal-ratio interior point
            p_wel_pt = _welch_t_p_value(delta_pt, float(s1_dec), n1_i, float(s2_dec), n2_i, tails)
            s1_grid = sorted({float(s1_dec), *(s1_lo + (i / 4.0) * (s1_hi - s1_lo) for i in range(5))})
            s2_grid = sorted({float(s2_dec), *(s2_lo + (i / 4.0) * (s2_hi - s2_lo) for i in range(5))})
            wel_vals = [
                _welch_t_p_value(d_v, sg1, n1_i, sg2, n2_i, tails)
                for d_v in (delta_min, delta_pt, delta_max)
                for sg1 in s1_grid
                for sg2 in s2_grid
            ]
            p_wel_min = min(wel_vals)
            p_wel_max = max(wel_vals)
        except ArithmeticError as exc:
            return {"status": STAT_STATUS_INCONCLUSIVE, "error": str(exc)}

        if variant == "student":
            p_min, p_max, p_pt = p_stu_min, p_stu_max, p_stu_pt
        elif variant == "welch":
            p_min, p_max, p_pt = p_wel_min, p_wel_max, p_wel_pt
        else:
            p_min = min(p_stu_min, p_wel_min)
            p_max = max(p_stu_max, p_wel_max)
            p_pt = p_stu_pt

        triage_stu = _evaluate_p_against_reported(
            p_min=p_stu_min, p_max=p_stu_max, p_point=p_stu_pt, p_dec=p_dec, p_d=p_d,
            p_rep_lo=p_rep_lo, p_rep_hi=p_rep_hi, p_str=str(p_str).strip(), op=op,
            allow_one_tail_alt=(tails == 2), one_tailed_context_detected=False, alpha=alpha,
        )
        triage_wel = _evaluate_p_against_reported(
            p_min=p_wel_min, p_max=p_wel_max, p_point=p_wel_pt, p_dec=p_dec, p_d=p_d,
            p_rep_lo=p_rep_lo, p_rep_hi=p_rep_hi, p_str=str(p_str).strip(), op=op,
            allow_one_tail_alt=(tails == 2), one_tailed_context_detected=False, alpha=alpha,
        )
        triage = _evaluate_p_against_reported(
            p_min=p_min, p_max=p_max, p_point=p_pt, p_dec=p_dec, p_d=p_d,
            p_rep_lo=p_rep_lo, p_rep_hi=p_rep_hi, p_str=str(p_str).strip(), op=op,
            allow_one_tail_alt=(tails == 2), one_tailed_context_detected=False, alpha=alpha,
        )
        matched_variants: list[str] = []
        if triage_stu["status"] in {STAT_STATUS_CONSISTENT, STAT_STATUS_ROUNDING_DEPENDENT}:
            matched_variants.append("student_t")
        if triage_wel["status"] in {STAT_STATUS_CONSISTENT, STAT_STATUS_ROUNDING_DEPENDENT}:
            matched_variants.append("welch_t")

        obs_en = f"Two-group continuous summary: Group1=({mean1} +- {sd1}, n={n1_i}) vs Group2=({mean2} +- {sd2}, n={n2_i}), reported p {op} {p_str}."
        obs_zh = f"双组连续结局汇总：组1=({mean1} ± {sd1}, n={n1_i}) vs 组2=({mean2} ± {sd2}, n={n2_i})，报告 p {op} {p_str}。"
        math_en = (
            f"Student t feasible p=[{p_stu_min:.8g}, {p_stu_max:.8g}] (point={p_stu_pt:.8g}); "
            f"Welch t feasible p=[{p_wel_min:.8g}, {p_wel_max:.8g}] (point={p_wel_pt:.8g}); "
            f"variant={variant} -> status={triage['status']}, matched_variants={matched_variants}."
        )
        math_zh = (
            f"等方差 Student t 可行 p=[{p_stu_min:.8g}, {p_stu_max:.8g}]（点值={p_stu_pt:.8g}）；"
            f"异方差 Welch t 可行 p=[{p_wel_min:.8g}, {p_wel_max:.8g}]（点值={p_wel_pt:.8g}）；"
            f"核验口径={variant} -> 判定={triage['status']}，匹配方法={matched_variants}。"
        )
        alt_en = [
            "Reported p-value may derive from a non-parametric test (Mann-Whitney U / Wilcoxon), ANCOVA/regression adjusted for covariates, or log-transformed data.",
            "Effective per-variable sample size n may differ from column-header total N due to missing observations.",
        ]
        alt_zh = [
            "报告 p 值可能源自非参数检验（如 Mann-Whitney U 秩和检验）、控制基线协变量的 ANCOVA/回归模型或对数变换后检验。",
            "单个指标的实际有效样本量可能因缺失值与表头总 N 存在差异。",
        ]
        return {
            "test": "TWO_GROUP_SUMMARY",
            "outcome_type": "continuous",
            "label": label.strip(),
            "status": triage["status"],
            "test_variant": variant,
            "matched_variants": matched_variants,
            "reported": {
                "mean1": str(mean1).strip(),
                "sd1": str(sd1).strip(),
                "n1": n1_i,
                "mean2": str(mean2).strip(),
                "sd2": str(sd2).strip(),
                "n2": n2_i,
                "p_operator": op,
                "p": str(p_str).strip(),
            },
            "recomputed": {
                "student_t_p_point": round(p_stu_pt, 12),
                "student_t_p_interval": [round(p_stu_min, 12), round(p_stu_max, 12)],
                "welch_t_p_point": round(p_wel_pt, 12),
                "welch_t_p_interval": [round(p_wel_min, 12), round(p_wel_max, 12)],
                "p_feasible_min": round(p_min, 12),
                "p_feasible_max": round(p_max, 12),
                "round_half_up_compatible": triage["half_up_ok"],
                "round_half_even_compatible": triage["half_even_ok"],
                "one_tailed_match_candidate": triage["alt_one_tail_match"],
                "zero_p_triage": triage["zero_p_triage"],
                "zero_threshold_notation": triage["zero_threshold_notation"],
                "alpha_005_boundary_crossed": triage["alpha_boundary_crossed"],
            },
            "observed_facts": obs_en,
            "observed_facts_zh": obs_zh,
            "mathematical_tests": math_en,
            "mathematical_tests_zh": math_zh,
            "alternative_explanations": alt_en,
            "alternative_explanations_zh": alt_zh,
            "epistemic_note": "Single-row arithmetic consistency check only; cross-variable baseline p-values in clinical tables are correlated and not assumed independent U(0,1).",
        }

    if mode == "binary":
        variant = (test_variant or "either").strip().lower()
        valid_b_vars = {"either", "pearson", "yates", "fisher", "fisher_min_likelihood", "fisher_doubled"}
        if variant not in valid_b_vars:
            return {"status": STAT_STATUS_INPUT_ERROR, "error": f"binary test_variant must be in {sorted(valid_b_vars)}"}
        try:
            if k1 is None or k2 is None:
                raise ValueError("Binary 2x2 check requires exact integer counts k1, n1, k2, n2")
            n1_i = parse_strict_int(n1, field_name="n1", min_val=1, max_val=int(_MAX_DF))
            n2_i = parse_strict_int(n2, field_name="n2", min_val=1, max_val=int(_MAX_DF))
            k1_i = parse_strict_int(k1, field_name="k1", min_val=0, max_val=n1_i)
            k2_i = parse_strict_int(k2, field_name="k2", min_val=0, max_val=n2_i)
        except ValueError as exc:
            return {"status": STAT_STATUS_INPUT_ERROR, "error": str(exc)}

        a_c, b_c = k1_i, n1_i - k1_i
        c_c, d_c = k2_i, n2_i - k2_i
        r1, r2 = n1_i, n2_i
        c1, c2 = a_c + c_c, b_c + d_c
        n_tot = r1 + r2
        denom_prod = r1 * r2 * c1 * c2
        if denom_prod == 0:
            p_pearson = 1.0
            p_e_pearson = 1.0
            p_yates = 1.0
        else:
            det = abs(a_c * d_c - b_c * c_c)
            chi2_p = (n_tot * (det * det)) / denom_prod
            chi2_ep = ((n_tot - 1) * (det * det)) / denom_prod if n_tot > 1 else 0.0
            det_y = max(0.0, float(det) - 0.5 * n_tot)
            chi2_y = (n_tot * (det_y * det_y)) / denom_prod
            p_pearson = reg_upper_gamma(0.5, 0.5 * chi2_p)
            p_e_pearson = reg_upper_gamma(0.5, 0.5 * chi2_ep)
            p_yates = reg_upper_gamma(0.5, 0.5 * chi2_y)
            if tails == 1:
                p_pearson *= 0.5
                p_e_pearson *= 0.5
                p_yates *= 0.5

        variants_map: dict[str, tuple[float, float]] = {
            "pearson_chi2": (p_pearson, p_pearson),
            "e_pearson_n_minus_1_chi2": (p_e_pearson, p_e_pearson),
            "yates_chi2": (p_yates, p_yates),
        }
        fisher_info: dict[str, float] | None = None
        if n_tot <= _MAX_BINARY_FISHER_N:
            fisher_info = _fisher_exact_2x2(a_c, b_c, c_c, d_c)
            variants_map["fisher_min_likelihood"] = (
                fisher_info["fisher_two_sided_min_likelihood_min"],
                fisher_info["fisher_two_sided_min_likelihood_max"],
            )
            variants_map["fisher_doubled_one_tail"] = (
                fisher_info["fisher_two_sided_doubled_one_tail"],
                fisher_info["fisher_two_sided_doubled_one_tail"],
            )
            if tails == 1:
                variants_map["fisher_one_sided"] = (fisher_info["fisher_one_sided"], fisher_info["fisher_one_sided"])

        if variant == "pearson":
            active_v = {"pearson_chi2": variants_map["pearson_chi2"], "e_pearson_n_minus_1_chi2": variants_map["e_pearson_n_minus_1_chi2"]}
        elif variant == "yates":
            active_v = {"yates_chi2": variants_map["yates_chi2"]}
        elif variant in {"fisher", "fisher_min_likelihood"}:
            if fisher_info is None:
                return {"status": STAT_STATUS_INCONCLUSIVE, "error": f"Total N={n_tot} exceeds exact Fisher budget {_MAX_BINARY_FISHER_N}"}
            active_v = {k_v: v_v for k_v, v_v in variants_map.items() if k_v.startswith("fisher")}
        elif variant == "fisher_doubled":
            if fisher_info is None:
                return {"status": STAT_STATUS_INCONCLUSIVE, "error": f"Total N={n_tot} exceeds exact Fisher budget {_MAX_BINARY_FISHER_N}"}
            active_v = {"fisher_doubled_one_tail": variants_map["fisher_doubled_one_tail"]}
        else:
            active_v = variants_map

        matched_consistent: list[str] = []
        matched_rounding: list[str] = []
        matched_one_tail: list[str] = []
        best_triage: dict[str, Any] | None = None
        for v_name, (vp_lo, vp_hi) in active_v.items():
            vp_pt = 0.5 * (vp_lo + vp_hi)
            tr = _evaluate_p_against_reported(
                p_min=vp_lo, p_max=vp_hi, p_point=vp_pt, p_dec=p_dec, p_d=p_d,
                p_rep_lo=p_rep_lo, p_rep_hi=p_rep_hi, p_str=str(p_str).strip(), op=op,
                allow_one_tail_alt=(tails == 2 and not v_name.endswith("one_sided")),
                one_tailed_context_detected=False, alpha=alpha,
            )
            if tr["status"] == STAT_STATUS_CONSISTENT:
                matched_consistent.append(v_name)
                if best_triage is None or best_triage["status"] != STAT_STATUS_CONSISTENT:
                    best_triage = tr
            elif tr["status"] == STAT_STATUS_ROUNDING_DEPENDENT:
                matched_rounding.append(v_name)
                if best_triage is None or best_triage["status"] not in {STAT_STATUS_CONSISTENT, STAT_STATUS_ROUNDING_DEPENDENT}:
                    best_triage = tr
            elif tr["status"] == STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE:
                matched_one_tail.append(v_name)
                if best_triage is None:
                    best_triage = tr

        if fisher_info is not None and tails == 2 and not matched_consistent and not matched_rounding:
            # Also check Fisher exact one-sided as one-tailed candidate
            fo = fisher_info["fisher_one_sided"]
            tr_fo = _evaluate_p_against_reported(
                p_min=fo, p_max=fo, p_point=fo, p_dec=p_dec, p_d=p_d,
                p_rep_lo=p_rep_lo, p_rep_hi=p_rep_hi, p_str=str(p_str).strip(), op=op,
                allow_one_tail_alt=False, one_tailed_context_detected=False, alpha=alpha,
            )
            if tr_fo["status"] in {STAT_STATUS_CONSISTENT, STAT_STATUS_ROUNDING_DEPENDENT}:
                matched_one_tail.append("fisher_one_sided")

        if matched_consistent:
            overall_st = STAT_STATUS_CONSISTENT
        elif matched_rounding:
            overall_st = STAT_STATUS_ROUNDING_DEPENDENT
        elif matched_one_tail:
            overall_st = STAT_STATUS_ALT_HYPOTHESIS_CANDIDATE
        else:
            overall_st = STAT_STATUS_MISMATCH

        p_all_min = min(v[0] for v in active_v.values())
        p_all_max = max(v[1] for v in active_v.values())
        variants_display = {k_v: round(0.5 * (v_v[0] + v_v[1]), 12) for k_v, v_v in variants_map.items()}

        obs_en = f"Binary 2x2 summary: ({k1_i}/{n1_i}) vs ({k2_i}/{n2_i}), reported p {op} {p_str}."
        obs_zh = f"二分类 2×2 计数汇总：({k1_i}/{n1_i}) vs ({k2_i}/{n2_i})，报告 p {op} {p_str}。"
        math_en = f"Recomputed 2x2 variants={variants_display}; matched_consistent={matched_consistent}, matched_rounding={matched_rounding} -> status={overall_st}."
        math_zh = f"重算 2×2 精确/卡方各变体 p 值={variants_display}；一致匹配={matched_consistent}，舍入边界匹配={matched_rounding} -> 判定={overall_st}。"

        return {
            "test": "TWO_GROUP_SUMMARY",
            "outcome_type": "binary",
            "label": label.strip(),
            "status": overall_st,
            "test_variant": variant,
            "matched_variants": matched_consistent or matched_rounding or matched_one_tail,
            "reported": {
                "k1": k1_i,
                "n1": n1_i,
                "k2": k2_i,
                "n2": n2_i,
                "p_operator": op,
                "p": str(p_str).strip(),
            },
            "recomputed": {
                "variants": variants_display,
                "p_feasible_min": round(p_all_min, 12),
                "p_feasible_max": round(p_all_max, 12),
                "matched_consistent": matched_consistent,
                "matched_rounding_dependent": matched_rounding,
                "matched_one_tailed_candidates": matched_one_tail,
                "zero_p_triage": best_triage["zero_p_triage"] if best_triage else None,
                "zero_threshold_notation": best_triage["zero_threshold_notation"] if best_triage else False,
            },
            "observed_facts": obs_en,
            "observed_facts_zh": obs_zh,
            "mathematical_tests": math_en,
            "mathematical_tests_zh": math_zh,
            "alternative_explanations": [
                "Reported p-value may derive from a stratified Mantel-Haenszel test, logistic regression adjusted for covariates, or mid-p exact variant.",
            ],
            "alternative_explanations_zh": [
                "报告 p 值可能来自分层 Cochran-Mantel-Haenszel 检验、控制协变量的 Logistic 回归或 mid-p 精确检验变体。",
            ],
            "epistemic_note": "Single-row arithmetic consistency check only; cross-variable baseline p-values are correlated and not assumed independent U(0,1).",
        }

    return {"status": STAT_STATUS_INPUT_ERROR, "error": f"Unsupported outcome_type {outcome_type!r}"}
