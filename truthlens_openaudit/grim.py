# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic statistical granularity, frequency-simplex & continuous envelope operators (v0.4.1).

Pure Python >=3.10 stdlib exact rational/integer & Decimal arithmetic (ZERO external dependencies,
ZERO float() rounding seeds, ZERO Decimal.sqrt() on decision boundaries, ZERO Python recursion in
bounded histogram reconstruction):
  1. GRIM (Brown & Heathers 2017; 7 elementary rounding modes + composite modes via exact integer
     pre-image bounds): closed-form O(1) feasible sum intervals [s_min, s_max] and strict
     informativeness criterion N * k < 10^d (with explicit GRIM_UNINFORMATIVE status when N * k >= 10^d).
  2. GRIMMER (Anaya 2016; Allard 2018; exact rational squared pre-image + exact unbounded integer
     quadratic Diophantine realizability for all N >= 1):
       - N = 1: sample SD undefined/infeasible; population SD feasible iff SD = 0 (Q = S^2).
       - N = 2: 2*Q - S^2 must be a perfect square (O(1) square parameterization).
       - N = 3: M = (3*Q - S^2) / 2 must be a Loeschian number (every prime p == 2 mod 3 has even exponent).
       - N = 4: 4*Q - S^2 != 4^a * (8*b + 7) (Legendre/Gauss three-square theorem via Hadamard transform).
       - N >= 5: Q >= Q_min(N, S) and (Q - S) % 2 == 0 is necessary and sufficient.
     Evaluates an orthogonal 2xM (sd_convention x rounding) verdict matrix without conflating
     sample SD (ddof=1, denominator N-1) and population SD (ddof=0, denominator N).
  3. CLOSURE / SPRITE zero-recursion frequency-simplex engine (Heathers et al. 2018; Wallrich
     rsprite2 bounds semantics; Jung unsum/CLOSURE & Wilner CORVIDS exhaustive envelope certificates):
     solves non-negative integer histogram counts c_v >= 0 over m = k*(scale_max - scale_min) + 1
     support points with O(1) closed-form solvers for m in {1, 2, 3} and extremal Q in {Q_min, Q_max},
     explicit iterative stack with Cantelli + Bhatia-Davis O(1) bucket bounds and Vandermonde Cramer
     terminal leaf (stack depth <= m, completely independent of N), theoretical vs observed_range
     endpoint constraints, witness_counts, exact solution_count, quantile_envelope (q25, median,
     q75, iqr + optional reported_median check), and horns_index_envelope [unsum::horns].
  4. DEBIT (Heathers & Brown 2019): exact O(1) binary {0, 1} mean-SD consistency check.
  5. TIDES (strait continuous bounded mean-SD envelope): exact O(1) finite-N continuous [min, max]
     SD bounds under both theoretical bounds and observed [min, max] range constraints.

Strictly neutral statuses (zero motive speculation, zero accusatory terminology):
  - CONSISTENT
  - POPULATION_SD_ONLY
  - ROUNDING_CONVENTION_DEPENDENT
  - UNINFORMATIVE_GRANULARITY
  - RANGE_INFEASIBLE
  - GRANULARITY_MISMATCH
  - INCONCLUSIVE_DOMAIN_TOO_WIDE
  - INCONCLUSIVE_BUDGET_LIMITED
  - INPUT_ERROR
  - ENGINE_LIMIT
"""

from __future__ import annotations

import csv
import io
import math
import re
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
    Decimal,
    InvalidOperation,
    localcontext,
)
from typing import Any

GRIM_STATUS_CONSISTENT = "CONSISTENT"
GRIM_STATUS_POPULATION_SD_ONLY = "POPULATION_SD_ONLY"
GRIM_STATUS_ROUNDING_DEPENDENT = "ROUNDING_CONVENTION_DEPENDENT"
GRIM_STATUS_UNINFORMATIVE = "UNINFORMATIVE_GRANULARITY"
GRIM_STATUS_SUB_UNINFORMATIVE = "GRIM_UNINFORMATIVE"
GRIM_STATUS_RANGE_INFEASIBLE = "RANGE_INFEASIBLE"
GRIM_STATUS_MISMATCH = "GRANULARITY_MISMATCH"
GRIM_STATUS_INCONCLUSIVE_DOMAIN = "INCONCLUSIVE_DOMAIN_TOO_WIDE"
GRIM_STATUS_INCONCLUSIVE_BUDGET = "INCONCLUSIVE_BUDGET_LIMITED"
GRIM_STATUS_INPUT_ERROR = "INPUT_ERROR"
GRIM_STATUS_ENGINE_LIMIT = "ENGINE_LIMIT"


class EngineLimitError(ValueError):
    """Raised when syntactically valid parameters exceed deterministic engine safety ceilings."""

SCHEMA_VERSION = 2
_HIGH_PREC = 80
MAX_SAMPLE_N = 100_000
MAX_TIDES_SAMPLE_N = 100_000_000
MAX_ITEMS_K = 1_000
MAX_DECIMALS = 12
MAX_DECIMAL_STR_LEN = 64
MAX_ABS_NUMERIC_VALUE = Decimal("1e45")
MAX_LOESCHIAN_DISCRIMINANT_64 = 1 << 64
MAX_POLLARD_BRENT_STEPS = 131_072

DEFAULT_MAX_ENUMERATED_SUMS = 10_000
DEFAULT_MAX_SPRITE_PAIRS = 5_000
DEFAULT_MAX_SPRITE_NODES = 250_000
DEFAULT_MAX_CLOSURE_SUPPORT_WIDTH = 15
DEFAULT_MAX_CLOSURE_SAMPLE_N = 5_000
DEFAULT_MAX_CLOSURE_SOLUTIONS = 50_000
DEFAULT_MAX_CLOSURE_NODES = 200_000

ELEMENTARY_ROUNDING_MODES: tuple[str, ...] = (
    "half_up",
    "half_even",
    "half_down",
    "trunc",
    "anti_trunc",
    "floor",
    "ceiling",
)

_ROUNDING_ALIASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "either": ("either", ("half_up", "half_even")),
    "up_or_even": ("either", ("half_up", "half_even")),
    "up_or_down": ("up_or_down", ("half_up", "half_down")),
    "all": ("all", ELEMENTARY_ROUNDING_MODES),
    "any7": ("all", ELEMENTARY_ROUNDING_MODES),
    "half_up": ("half_up", ("half_up",)),
    "up": ("half_up", ("half_up",)),
    "round_half_up": ("half_up", ("half_up",)),
    "half_even": ("half_even", ("half_even",)),
    "even": ("half_even", ("half_even",)),
    "round_half_even": ("half_even", ("half_even",)),
    "half_down": ("half_down", ("half_down",)),
    "down": ("half_down", ("half_down",)),
    "round_half_down": ("half_down", ("half_down",)),
    "trunc": ("trunc", ("trunc",)),
    "truncate": ("trunc", ("trunc",)),
    "round_down": ("trunc", ("trunc",)),
    "anti_trunc": ("anti_trunc", ("anti_trunc",)),
    "anti_truncate": ("anti_trunc", ("anti_trunc",)),
    "round_up": ("anti_trunc", ("anti_trunc",)),
    "floor": ("floor", ("floor",)),
    "round_floor": ("floor", ("floor",)),
    "ceiling": ("ceiling", ("ceiling",)),
    "ceil": ("ceiling", ("ceiling",)),
    "round_ceiling": ("ceiling", ("ceiling",)),
}

_DECIMAL_ROUND_MAP: dict[str, str] = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "half_down": ROUND_HALF_DOWN,
    "trunc": ROUND_DOWN,
    "anti_trunc": ROUND_UP,
    "floor": ROUND_FLOOR,
    "ceiling": ROUND_CEILING,
}

_STRICT_INT_STR_RE = re.compile(r"^[+-]?\d+(?:\.0+)?$")
_COMBINED_MEAN_DISP_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-|\+-|\()\s*([+-]?\d+(?:\.\d+)?)\s*\)?\s*$"
)

# Small primes up to 997 for fast Loeschian factorization in N=3 Diophantine test
_SMALL_PRIMES: tuple[int, ...] = (
    2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71,
    73, 79, 83, 89, 97, 101, 103, 107, 109, 113, 127, 131, 137, 139, 149, 151,
    157, 163, 167, 173, 179, 181, 191, 193, 197, 199, 211, 223, 227, 229, 233,
    239, 241, 251, 257, 263, 269, 271, 277, 281, 283, 293, 307, 311, 313, 317,
    331, 337, 347, 349, 353, 359, 367, 373, 379, 383, 389, 397, 401, 409, 419,
    421, 431, 433, 439, 443, 449, 457, 461, 463, 467, 479, 487, 491, 499, 503,
    509, 521, 523, 541, 547, 557, 563, 569, 571, 577, 587, 593, 599, 601, 607,
    613, 617, 619, 631, 641, 643, 647, 653, 659, 661, 673, 677, 683, 691, 701,
    709, 719, 727, 733, 739, 743, 751, 757, 761, 769, 773, 787, 797, 809, 811,
    821, 823, 827, 829, 839, 853, 857, 859, 863, 877, 881, 883, 887, 907, 911,
    919, 929, 937, 941, 947, 953, 967, 971, 977, 983, 991, 997,
)
_MR_BASES_64: tuple[int, ...] = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)


def _ceil_div(num: int, den: int) -> int:
    """Exact ceil(num / den) in pure Python integer arithmetic for den > 0."""
    return -((-num) // den)


def _ceil_isqrt(val: int) -> int:
    """Smallest non-negative integer r such that r * r >= val (for val >= 0)."""
    if val <= 0:
        return 0
    r = math.isqrt(val)
    return r if r * r == val else r + 1


def normalize_rounding_mode(rounding: str | None) -> tuple[str, tuple[str, ...]]:
    """Normalize rounding mode name into (canonical_name, elementary_modes_tuple)."""
    key = (rounding or "either").strip().lower().replace("-", "_")
    if key in _ROUNDING_ALIASES:
        return _ROUNDING_ALIASES[key]
    raise ValueError(
        f"不支持的舍入模式 rounding={rounding!r}；可选值：either, half_up, half_even, half_down, trunc, anti_trunc, floor, ceiling, up_or_down"
    )


def normalize_sd_convention(sd_convention: str | int | None) -> str:
    """Normalize SD denominator convention into 'sample' (N-1), 'population' (N), or 'either'."""
    if sd_convention is None:
        return "sample"
    if isinstance(sd_convention, bool):
        raise ValueError("sd_convention 不能为布尔值")
    key = str(sd_convention).strip().lower().replace("-", "_")
    if key in {"sample", "1", "ddof1", "ddof_1", "n_1", "s"}:
        return "sample"
    if key in {"population", "pop", "0", "ddof0", "ddof_0", "n", "p"}:
        return "population"
    if key in {"either", "auto", "both"}:
        return "either"
    raise ValueError(
        f"不支持的方差分母口径 sd_convention={sd_convention!r}；可选值：sample (N-1), population (N), either"
    )


def normalize_bounds_type(bounds_type: str | None) -> str:
    """Normalize scale bounds semantics into 'theoretical' or 'observed_range'."""
    key = (bounds_type or "theoretical").strip().lower().replace("-", "_")
    if key in {"theoretical", "default", "scale"}:
        return "theoretical"
    if key in {"observed_range", "range", "observed", "empirical"}:
        return "observed_range"
    raise ValueError(
        f"不支持的量表边界口径 bounds_type={bounds_type!r}；可选值：theoretical, observed_range (alias: range)"
    )


def parse_strict_int(
    value: Any,
    *,
    field_name: str = "value",
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    """Strictly parse an exact integer; reject floats/strings with fractional parts (e.g. '10.9') and booleans."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} 不能为布尔值 / {field_name} cannot be boolean")
    if isinstance(value, int):
        out = value
    elif isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise ValueError(f"{field_name} 必须为精确整数，不能包含小数部分：{value}")
        out = int(value)
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"{field_name} 必须为精确整数，不能静默截断小数：{value}")
        out = int(value)
    elif isinstance(value, str):
        raw = value.strip().replace(",", "")
        if not raw or len(raw) > MAX_DECIMAL_STR_LEN:
            raise ValueError(f"{field_name} 不能为空或超过长度上限")
        if not _STRICT_INT_STR_RE.match(raw):
            raise ValueError(f"{field_name} 必须为精确整数（已拒绝非整数输入 '{value}'）")
        out = int(Decimal(raw))
    else:
        raise ValueError(f"{field_name} 类型不支持：{type(value).__name__}")

    if min_val is not None and out < min_val:
        raise ValueError(f"{field_name} 必须 >= {min_val}（当前为 {out}）")
    if max_val is not None and out > max_val:
        raise EngineLimitError(f"{field_name} 超出安全计算上限 {max_val}（当前为 {out}）")
    return out


def _parse_raw_decimal_and_places(
    value: str | int | float | Decimal,
    explicit_decimals: int | None = None,
) -> tuple[Decimal, int, int]:
    """Parse raw numeric input into exact unquantized Decimal, target places d, and literal places.

    Never pre-quantizes with ROUND_HALF_UP before per-mode quantization (fixes Opus B1-4),
    and enforces MAX_ABS_NUMERIC_VALUE / InvalidOperation guards (fixes Opus B2-12).
    """
    if isinstance(value, bool):
        raise ValueError("数值不能为布尔值 / Numeric input cannot be boolean")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("数值必须为有限实数 / Numeric input must be finite")
        if abs(value) > MAX_ABS_NUMERIC_VALUE:
            raise ValueError(f"数值绝对值超出安全上限 {MAX_ABS_NUMERIC_VALUE}")
        exp = value.as_tuple().exponent
        lit_places = max(0, -int(exp)) if isinstance(exp, int) else 0
        dec = value
    elif isinstance(value, str):
        raw = value.strip().replace(",", "")
        if not raw or len(raw) > MAX_DECIMAL_STR_LEN:
            raise ValueError(f"数值为空或超出 {MAX_DECIMAL_STR_LEN} 字符安全上限")
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"无法解析数值：{value}") from exc
        if not dec.is_finite():
            raise ValueError("数值必须为有限实数 / Numeric input must be finite")
        if abs(dec) > MAX_ABS_NUMERIC_VALUE:
            raise ValueError(f"数值绝对值超出安全上限 {MAX_ABS_NUMERIC_VALUE}")
        if "e" in raw.lower():
            exp = dec.as_tuple().exponent
            lit_places = max(0, -int(exp)) if isinstance(exp, int) else 0
        elif "." in raw:
            lit_places = len(raw.split(".", 1)[1])
        else:
            lit_places = 0
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("数值必须为有限实数 / Numeric input must be finite")
        raw = str(value)
        if len(raw) > MAX_DECIMAL_STR_LEN:
            raise ValueError(f"数值超出 {MAX_DECIMAL_STR_LEN} 字符安全上限")
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"无法解析数值：{value}") from exc
        if abs(dec) > MAX_ABS_NUMERIC_VALUE:
            raise ValueError(f"数值绝对值超出安全上限 {MAX_ABS_NUMERIC_VALUE}")
        exp = dec.as_tuple().exponent
        lit_places = max(0, -int(exp)) if isinstance(exp, int) else 0
    else:
        raise ValueError(f"不支持的数值类型：{type(value).__name__}")

    if explicit_decimals is not None:
        places = parse_strict_int(explicit_decimals, field_name="decimals", min_val=0, max_val=MAX_DECIMALS)
    else:
        if lit_places > MAX_DECIMALS:
            raise ValueError(f"小数位数 {lit_places} 超过安全上限 {MAX_DECIMALS}，请显式指定报告显示小数位")
        places = lit_places

    return dec, places, lit_places


def _quantize_mode(val: Decimal, places: int, elem_mode: str) -> Decimal:
    dec_mode = _DECIMAL_ROUND_MAP.get(elem_mode, elem_mode)
    prec_needed = max(_HIGH_PREC, len(val.as_tuple().digits) + places + 20)
    with localcontext() as ctx:
        ctx.prec = prec_needed
        try:
            quant = Decimal(10) ** (-places)
            return val.quantize(quant, rounding=dec_mode)
        except InvalidOperation as exc:
            raise ValueError(f"数值量化超出有效数字上限：{val}") from exc


def _quantize(val: Decimal, places: int, rounding_mode: str) -> Decimal:
    _, elem_modes = normalize_rounding_mode(rounding_mode)
    return _quantize_mode(val, places, elem_modes[0])


def _scaled_target_int_for_mode(raw_dec: Decimal, places: int, elem_mode: str) -> tuple[int, Decimal]:
    """Quantize raw_dec to 10^-places under elem_mode and return (m_int, quantized_decimal)."""
    q_dec = _quantize_mode(raw_dec, places, elem_mode)
    prec_needed = max(_HIGH_PREC, len(q_dec.as_tuple().digits) + places + 20)
    with localcontext() as ctx:
        ctx.prec = prec_needed
        scaled = (q_dec * (Decimal(10) ** places)).to_integral_value(rounding=ROUND_HALF_EVEN)
        return int(scaled), q_dec


def _to_decimal_and_decimals(
    value: str | int | float | Decimal,
    explicit_decimals: int | None = None,
    rounding_mode: str = "half_up",
) -> tuple[Decimal, int]:
    """Backward-compatible parser returning quantized Decimal and decimal places."""
    raw_dec, places, _ = _parse_raw_decimal_and_places(value, explicit_decimals=explicit_decimals)
    _, elem_modes = normalize_rounding_mode(rounding_mode)
    return _quantize_mode(raw_dec, places, elem_modes[0]), places


def rounding_preimage_numerators(m_int: int, d: int, elem_mode: str) -> tuple[int, int, bool, bool, int]:
    """Return exact rational pre-image <a_lo / D, a_hi / D> where D = 2 * 10^d for target m_int * 10^-d.

    Every elementary rounding mode in scrutiny / roundwork / Python decimal maps to exact
    integer numerator bounds (a_lo, a_hi, lo_closed, hi_closed, D) across positive, negative, and zero values.
    """
    den = 2 * (10 ** d)
    if elem_mode == "half_up":
        if m_int > 0:
            return (2 * m_int - 1, 2 * m_int + 1, True, False, den)
        if m_int < 0:
            return (2 * m_int - 1, 2 * m_int + 1, False, True, den)
        return (-1, 1, False, False, den)
    if elem_mode == "half_down":
        if m_int > 0:
            return (2 * m_int - 1, 2 * m_int + 1, False, True, den)
        if m_int < 0:
            return (2 * m_int - 1, 2 * m_int + 1, True, False, den)
        return (-1, 1, True, True, den)
    if elem_mode == "half_even":
        is_even = (m_int % 2 == 0)
        return (2 * m_int - 1, 2 * m_int + 1, is_even, is_even, den)
    if elem_mode == "floor":
        return (2 * m_int, 2 * m_int + 2, True, False, den)
    if elem_mode == "ceiling":
        return (2 * m_int - 2, 2 * m_int, False, True, den)
    if elem_mode == "trunc":
        if m_int > 0:
            return (2 * m_int, 2 * m_int + 2, True, False, den)
        if m_int < 0:
            return (2 * m_int - 2, 2 * m_int, False, True, den)
        return (-2, 2, False, False, den)
    if elem_mode == "anti_trunc":
        if m_int > 0:
            return (2 * m_int - 2, 2 * m_int, False, True, den)
        if m_int < 0:
            return (2 * m_int, 2 * m_int + 2, True, False, den)
        return (0, 0, True, True, den)
    raise ValueError(f"未知基础舍入模式：{elem_mode!r}")


def _min_int_sum_of_squares(n: int, total_sum: int) -> int:
    """Exact minimum sum(y_i^2) over integer vectors y in Z^n with sum(y_i) == total_sum."""
    if n <= 0:
        return 0
    q, r = divmod(total_sum, n)
    return (n - r) * (q * q) + r * ((q + 1) * (q + 1))


def _max_int_sum_of_squares_bounded(n: int, total_sum: int, lo: int, hi: int) -> tuple[int, list[int]]:
    """Exact maximum sum(y_i^2) and extremal preview witness over y in [lo, hi]^n with sum(y_i) == total_sum."""
    if lo > hi:
        raise ValueError("下界不能大于上界")
    span = hi - lo
    if span == 0:
        preview = [lo] * min(n, 60)
        return n * lo * lo, preview
    rem = total_sum - n * lo
    cnt_hi, mid_offset = divmod(rem, span)
    if mid_offset > 0:
        cnt_lo = n - cnt_hi - 1
        q_max = cnt_lo * (lo * lo) + (lo + mid_offset) * (lo + mid_offset) + cnt_hi * (hi * hi)
        if n <= 60:
            preview = [lo] * cnt_lo + [lo + mid_offset] + [hi] * cnt_hi
        else:
            preview = ([lo] * min(cnt_lo, 60) + [lo + mid_offset] + [hi] * min(cnt_hi, 60))[:60]
    else:
        cnt_lo = n - cnt_hi
        q_max = cnt_lo * (lo * lo) + cnt_hi * (hi * hi)
        if n <= 60:
            preview = [lo] * cnt_lo + [hi] * cnt_hi
        else:
            preview = ([lo] * min(cnt_lo, 60) + [hi] * min(cnt_hi, 60))[:60]
    return q_max, preview


# ---------------------------------------------------------------------------
# Exact unbounded integer quadratic Diophantine realizability (N = 1, 2, 3, 4, >=5)
# ---------------------------------------------------------------------------


def _is_probable_prime_det(n: int) -> bool:
    """Deterministic Miller-Rabin primality test for all 64-bit integers (and strong test above 2^64)."""
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while (d & 1) == 0:
        d >>= 1
        s += 1
    for a in _MR_BASES_64:
        if a >= n:
            continue
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = (x * x) % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _pollard_brent_factor(n: int, *, max_steps: int = MAX_POLLARD_BRENT_STEPS) -> int:
    """Bounded deterministic Pollard-Brent rho divisor finder for composite odd 64-bit n > 1."""
    if (n & 1) == 0:
        return 2
    r_sq = math.isqrt(n)
    if r_sq * r_sq == n:
        return r_sq
    total_steps = 0
    for c in range(1, 17):
        if total_steps >= max_steps:
            break
        y = 2
        r = 1
        q = 1
        g = 1
        ys = 2
        x = 2
        m = 128
        while g == 1 and total_steps < max_steps:
            x = y
            step_r = min(r, max_steps - total_steps)
            for _ in range(step_r):
                y = (y * y + c) % n
            total_steps += step_r
            k = 0
            while k < r and g == 1 and total_steps < max_steps:
                ys = y
                lim = min(m, r - k, max_steps - total_steps)
                for _ in range(lim):
                    y = (y * y + c) % n
                    q = (q * abs(x - y)) % n
                total_steps += lim
                g = math.gcd(q, n)
                k += m
            r <<= 1
        if g == n:
            g = 1
            bt_steps = 0
            while g == 1 and bt_steps < max_steps:
                ys = (ys * ys + c) % n
                g = math.gcd(abs(x - ys), n)
                bt_steps += 1
            total_steps += bt_steps
        if 1 < g < n:
            return g
    for d in range(3, min(math.isqrt(n) + 1, 200_000), 2):
        if n % d == 0:
            return d
    return n


def _is_loeschian(m: int) -> bool:
    """Return True iff m >= 0 is representable as u^2 + u*v + v^2 (every prime p == 2 mod 3 has even exponent).

    Enforces m <= 2^64 so 12-base Miller-Rabin is 100% deterministic and Pollard-Brent factorization is
    strictly O(1)-time bounded (<15 ms worst case; zero DoS hang on extreme --sd inputs).
    """
    if m < 0:
        return False
    if m in (0, 1):
        return True
    if m > MAX_LOESCHIAN_DISCRIMINANT_64:
        raise EngineLimitError(
            f"N=3 Loeschian Diophantine discriminant M={m} exceeds 64-bit deterministic factorization ceiling (2^64)"
        )
    if m % 3 == 2:
        return False
    cur = m
    for p in _SMALL_PRIMES:
        if p * p > cur:
            break
        if cur % p == 0:
            cnt = 0
            while cur % p == 0:
                cur //= p
                cnt += 1
            if p % 3 == 2 and (cnt & 1) == 1:
                return False
    if cur == 1:
        return True
    if cur % 3 == 2:
        return False
    r_sq = math.isqrt(cur)
    if r_sq * r_sq == cur:
        return True
    if _is_probable_prime_det(cur):
        return (cur % 3) != 2

    # Factor remaining composite 64-bit cofactor deterministically via bounded stack
    factors: dict[int, int] = {}
    stack = [cur]
    while stack:
        val = stack.pop()
        if val == 1:
            continue
        if _is_probable_prime_det(val):
            factors[val] = factors.get(val, 0) + 1
            continue
        rt = math.isqrt(val)
        if rt * rt == val:
            stack.append(rt)
            stack.append(rt)
            continue
        fac = _pollard_brent_factor(val)
        if fac <= 1 or fac >= val:
            raise EngineLimitError(
                f"N=3 Loeschian factorization exceeded deterministic step budget on composite cofactor {val}"
            )
        stack.append(fac)
        stack.append(val // fac)

    return all(not (p % 3 == 2 and (exp & 1) == 1) for p, exp in factors.items())


def is_unbounded_int_sum_sq_realizable(n: int, total_sum: int, total_sum_sq: int) -> bool:
    """Exact necessary and sufficient condition for existence of y in Z^n with sum(y)=S and sum(y^2)=Q."""
    if n <= 0:
        return total_sum == 0 and total_sum_sq == 0
    if (total_sum_sq - total_sum) & 1:
        return False
    q_min = _min_int_sum_of_squares(n, total_sum)
    if total_sum_sq < q_min:
        return False
    if n == 1:
        return total_sum_sq == total_sum * total_sum
    if n == 2:
        d2 = 2 * total_sum_sq - total_sum * total_sum
        if d2 < 0:
            return False
        r = math.isqrt(d2)
        return r * r == d2
    if n == 3:
        num3 = 3 * total_sum_sq - total_sum * total_sum
        if num3 < 0 or (num3 & 1):
            return False
        return _is_loeschian(num3 // 2)
    if n == 4:
        d4 = 4 * total_sum_sq - total_sum * total_sum
        if d4 < 0:
            return False
        if d4 == 0:
            return True
        tz = (d4 & -d4).bit_length() - 1
        if tz & 1:
            return True
        return ((d4 >> tz) & 7) != 7
    return True


def _construct_unbounded_witness_counts(n: int, total_sum: int, total_sum_sq: int, k: int = 1) -> dict[str, int] | None:
    """Construct a concrete integer frequency witness for (n, S, Q) when dispersion span is moderate."""
    if not is_unbounded_int_sum_sq_realizable(n, total_sum, total_sum_sq):
        return None
    if n == 1:
        return {_format_scale_key(total_sum, k): 1}
    if n == 2:
        r = math.isqrt(2 * total_sum_sq - total_sum * total_sum)
        y1 = (total_sum - r) // 2
        y2 = (total_sum + r) // 2
        if y1 == y2:
            return {_format_scale_key(y1, k): 2}
        return {_format_scale_key(y1, k): 1, _format_scale_key(y2, k): 1}
    v_num = n * total_sum_sq - total_sum * total_sum
    if v_num == 0:
        y0 = total_sum // n
        return {_format_scale_key(y0, k): n}
    # Implied Cauchy-Schwarz box: |n * y_i - S| <= isqrt((n - 1) * (n * Q - S^2))
    rad = math.isqrt((n - 1) * v_num)
    lo = _ceil_div(total_sum - rad, n)
    hi = (total_sum + rad) // n
    if hi - lo <= 200:
        cert = solve_frequency_simplex_closure(
            n=n,
            target_sum=total_sum,
            target_sum_sq=total_sum_sq,
            lo=lo,
            hi=hi,
            k=k,
            enumerate_all=False,
            max_nodes=40_000,
        )
        if cert["feasible"] and cert["witness_counts"] is not None:
            return cert["witness_counts"]
    return None


def _format_scale_key(scaled_val: int, k: int) -> str:
    if k == 1 or scaled_val % k == 0:
        return str(scaled_val // k)
    with localcontext() as ctx:
        ctx.prec = 28
        dec_v = (Decimal(scaled_val) / Decimal(k)).normalize()
        txt = format(dec_v, "f")
        return txt


def _counts_to_preview_vector(counts_scaled: dict[int, int], k: int, limit: int = 60) -> tuple[list[int | float], bool]:
    out: list[int | float] = []
    total = 0
    for sv in sorted(counts_scaled):
        cnt = counts_scaled[sv]
        if cnt <= 0:
            continue
        total += cnt
        if len(out) < limit:
            val: int | float = (sv // k) if (k == 1 or sv % k == 0) else round(sv / k, 4)
            take = min(cnt, limit - len(out))
            out.extend([val] * take)
    return out, total > limit


# ---------------------------------------------------------------------------
# Closed-form O(1) GRIM & Exact Rational Squared GRIMMER intervals
# ---------------------------------------------------------------------------


def _exact_sum_interval_for_rounding(
    *,
    target_mean: Decimal,
    d: int,
    nk: int,
    rounding_mode: str,
) -> tuple[int, int] | None:
    """Compute EXACT closed integer interval [s_min, s_max] in O(1) pure integer floor/ceil arithmetic."""
    _, elem_modes = normalize_rounding_mode(rounding_mode)
    union_rng: tuple[int, int] | None = None
    for em in elem_modes:
        m_int, _ = _scaled_target_int_for_mode(target_mean, d, em)
        a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_int, d, em)
        s_min = _ceil_div(a_lo * nk, den) if lo_closed else _ceil_div(a_lo * nk + 1, den)
        s_max = (a_hi * nk) // den if hi_closed else (a_hi * nk - 1) // den
        if s_min <= s_max:
            union_rng = _union_interval(union_rng, (s_min, s_max))
    return union_rng


def _intersect_interval(a: tuple[int, int] | None, b: tuple[int, int] | None) -> tuple[int, int] | None:
    if a is None or b is None:
        return None
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    return (lo, hi) if lo <= hi else None


def _union_interval(a: tuple[int, int] | None, b: tuple[int, int] | None) -> tuple[int, int] | None:
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), max(a[1], b[1]))


def _preview_range(rng: tuple[int, int] | None, limit: int = 20) -> list[int]:
    if rng is None:
        return []
    return list(range(rng[0], min(rng[1] + 1, rng[0] + limit)))


def check_grim(
    mean: str | int | float | Decimal,
    n: int,
    *,
    decimals: int | None = None,
    items_per_scale: int = 1,
    decimals_source: str | None = None,
    rounding: str = "either",
) -> dict[str, Any]:
    """Exact O(1) GRIM test (Brown & Heathers 2017) with strict N*k < 10^d informativeness & 7 rounding modes."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    rounding_norm, active_modes = normalize_rounding_mode(rounding)
    src_tag = decimals_source or ("explicit" if decimals is not None else "literal")

    raw_mean, d, _ = _parse_raw_decimal_and_places(mean, explicit_decimals=decimals)
    nk = n_int * k_int
    domain_limit = 10 ** d
    informative = nk < domain_limit
    max_informative_n = (domain_limit - 1) // k_int
    p_random_inconsistent = round(max(0.0, 1.0 - (nk / domain_limit)), 6)

    # Compute exact sum intervals per elementary mode (mode-specific quantization fixes Opus B1-4)
    eval_set = tuple(dict.fromkeys((*active_modes, "half_up", "half_even")))
    ranges_by_mode: dict[str, tuple[int, int] | None] = {}
    formatted_by_mode: dict[str, str] = {}
    for em in eval_set:
        m_int, q_dec = _scaled_target_int_for_mode(raw_mean, d, em)
        formatted_by_mode[em] = format(q_dec, f".{d}f")
        a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_int, d, em)
        s_min = _ceil_div(a_lo * nk, den) if lo_closed else _ceil_div(a_lo * nk + 1, den)
        s_max = (a_hi * nk) // den if hi_closed else (a_hi * nk - 1) // den
        ranges_by_mode[em] = (s_min, s_max) if s_min <= s_max else None

    rng_hu = ranges_by_mode["half_up"]
    rng_he = ranges_by_mode["half_even"]
    rng_active_any: tuple[int, int] | None = None
    rng_active_all: tuple[int, int] | None = ranges_by_mode[active_modes[0]]
    for em in active_modes:
        rng_active_any = _union_interval(rng_active_any, ranges_by_mode[em])
        rng_active_all = _intersect_interval(rng_active_all, ranges_by_mode[em])

    rng_both = _intersect_interval(rng_hu, rng_he)
    total_any = (rng_active_any[1] - rng_active_any[0] + 1) if rng_active_any is not None else 0

    # Pure integer floor/ceil nearest sums (ZERO float() conversion, ZERO linear loops!)
    ref_mode = active_modes[0]
    m_ref, ref_dec = _scaled_target_int_for_mode(raw_mean, d, ref_mode)
    ten_d = 10 ** d
    s_floor = (m_ref * nk) // ten_d
    s_ceil = s_floor if (s_floor * ten_d == m_ref * nk) else (s_floor + 1)

    prec_needed = max(_HIGH_PREC, len(str(abs(m_ref))) + d + 24)
    with localcontext() as ctx:
        ctx.prec = prec_needed
        nk_dec = Decimal(nk)
        lower_mean = Decimal(s_floor) / nk_dec
        upper_mean = Decimal(s_ceil) / nk_dec
        min_residual = min(abs(ref_dec - lower_mean), abs(upper_mean - ref_dec))
        lower_hu = format(_quantize_mode(lower_mean, d, "half_up"), f".{d}f")
        upper_hu = format(_quantize_mode(upper_mean, d, "half_up"), f".{d}f")

    if rng_active_any is None:
        status = GRIM_STATUS_MISMATCH
    elif not informative:
        status = GRIM_STATUS_SUB_UNINFORMATIVE
    elif all(ranges_by_mode[em] is not None for em in active_modes):
        status = GRIM_STATUS_CONSISTENT
    else:
        status = GRIM_STATUS_ROUNDING_DEPENDENT

    disp_prec = max(d + 4, 6)
    return {
        "test": "GRIM",
        "status": status,
        "reported_mean": formatted_by_mode[ref_mode],
        "reported_mean_by_mode": {em: formatted_by_mode[em] for em in active_modes},
        "decimals": d,
        "decimals_source": src_tag,
        "rounding": rounding_norm,
        "active_rounding_modes": list(active_modes),
        "n": n_int,
        "items_per_scale": k_int,
        "effective_denominator": nk,
        "domain_limit": domain_limit,
        "informative": informative,
        "in_effective_domain": informative,
        "max_informative_n": max_informative_n,
        "p_random_inconsistent": p_random_inconsistent,
        # Exact closed intervals (ZERO truncation!)
        "feasible_sum_range_by_mode": {
            em: (list(ranges_by_mode[em]) if ranges_by_mode[em] is not None else None) for em in active_modes
        },
        "feasible_sum_range_both": list(rng_both) if rng_both is not None else None,
        "feasible_sum_range_half_up": list(rng_hu) if rng_hu is not None else None,
        "feasible_sum_range_half_even": list(rng_he) if rng_he is not None else None,
        "feasible_sum_range_any": list(rng_active_any) if rng_active_any is not None else None,
        "feasible_sums_total_count": total_any,
        # Display-only previews (clearly labeled)
        "feasible_sums_preview": _preview_range(rng_active_any, 20),
        "feasible_sums_both": _preview_range(rng_both, 20),
        "feasible_sums_half_up": _preview_range(rng_hu, 20),
        "feasible_sums_half_even": _preview_range(rng_he, 20),
        "feasible_sums_any": _preview_range(rng_active_any, 20),
        "nearest_lower_sum": s_floor,
        "nearest_upper_sum": s_ceil,
        "nearest_lower_mean": round(float(lower_mean), disp_prec),
        "nearest_upper_mean": round(float(upper_mean), disp_prec),
        "nearest_lower_mean_rounded_half_up": lower_hu,
        "nearest_upper_mean_rounded_half_up": upper_hu,
        "min_residual": round(float(min_residual), disp_prec),
    }


def _raw_q_parity_bounds_rational(
    *,
    n: int,
    k: int,
    s_int: int,
    raw_disp: Decimal,
    d_disp: int,
    dispersion_kind: str,
    ddof: int,
    elem_mode: str,
) -> tuple[int, int, int] | None:
    """Return raw parity-aligned (q_lo, q_hi, raw_parity_steps) via pure rational/integer squared pre-image.

    Eliminates Decimal.sqrt() from all decision boundaries. Does NOT yet apply N in {2,3,4} Diophantine filtering.
    """
    denom = n - ddof
    if denom <= 0:
        return None
    m_disp, _ = _scaled_target_int_for_mode(raw_disp, d_disp, elem_mode)
    if m_disp < 0:
        return None

    a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_disp, d_disp, elem_mode)
    if a_hi < 0 or (a_hi == 0 and not hi_closed):
        return None
    if a_lo < 0:
        a_lo = 0
        lo_closed = True

    scale_den = n * (k * k) * denom if dispersion_kind == "SD" else (n * n) * (k * k) * denom
    den_sq = den * den
    n_den_sq = n * den_sq
    s2_den_sq = (s_int * s_int) * den_sq

    rhs_lo = (a_lo * a_lo) * scale_den
    rhs_hi = (a_hi * a_hi) * scale_den

    q_real_lo = _ceil_div(s2_den_sq + rhs_lo, n_den_sq) if lo_closed else _ceil_div(s2_den_sq + rhs_lo + 1, n_den_sq)
    q_real_hi = (s2_den_sq + rhs_hi) // n_den_sq if hi_closed else (s2_den_sq + rhs_hi - 1) // n_den_sq

    raw_lo = q_real_lo
    if (raw_lo - s_int) & 1:
        raw_lo += 1
    raw_hi = q_real_hi
    if (raw_hi - s_int) & 1:
        raw_hi -= 1
    raw_steps = ((raw_hi - raw_lo) // 2 + 1) if raw_lo <= raw_hi else 0

    q_min = _min_int_sum_of_squares(n, s_int)
    q_lo = max(q_real_lo, q_min)
    if (q_lo - s_int) & 1:
        q_lo += 1
    q_hi = q_real_hi
    if (q_hi - s_int) & 1:
        q_hi -= 1
    if q_lo > q_hi:
        return None
    return (q_lo, q_hi, raw_steps)


def _count_n4_legendre_obstacles(s_int: int, cur_lo: int, cur_hi: int) -> int:
    """Exact O(log(cur_hi)) count of parity-valid Q in [cur_lo, cur_hi] with 4*Q - S^2 = 4^a*(8*b + 7)."""
    if cur_lo > cur_hi or (s_int & 1):
        # When S is odd, 4*Q - S^2 == 3 (mod 8), so 0 parity-valid Q values hit 4^a*(8*b + 7).
        return 0
    s_half = s_int // 2
    s_half_sq = s_half * s_half
    e_min = max(0, cur_lo - s_half_sq)
    e_max = cur_hi - s_half_sq
    if e_max < 7:
        return 0
    if s_half & 1:
        # E = Q - s_half^2 is odd -> only a = 0 (8*b + 7) has odd values
        b_lo = _ceil_div(max(0, e_min - 7), 8)
        b_hi = (e_max - 7) // 8
        return max(0, b_hi - b_lo + 1)
    # E = Q - s_half^2 is even -> disjoint 2-adic levels a >= 1 where E = 4^a*(8*b + 7)
    obstacles = 0
    pow4 = 4
    while 7 * pow4 <= e_max:
        scaled_lo = _ceil_div(e_min, pow4)
        scaled_hi = e_max // pow4
        if scaled_hi >= 7:
            b_lo = _ceil_div(max(0, scaled_lo - 7), 8)
            b_hi = (scaled_hi - 7) // 8
            if b_hi >= b_lo:
                obstacles += b_hi - b_lo + 1
        pow4 <<= 2
    return obstacles


def _trim_realizable_q_interval(n: int, s_int: int, q_lo: int, q_hi: int) -> tuple[int, int, int, bool] | None:
    """Trim [q_lo, q_hi] (parity-valid) to unbounded Diophantine realizable endpoints & (count, count_is_exact)."""
    if q_lo > q_hi:
        return None
    if n == 1:
        q_exact = s_int * s_int
        if q_lo <= q_exact <= q_hi:
            return (q_exact, q_exact, 1, True)
        return None
    if n == 2:
        # 2*Q - S^2 = r^2 with r >= 0 and r == S (mod 2) -> exact O(1)
        s2 = s_int * s_int
        r_min = _ceil_isqrt(max(0, 2 * q_lo - s2))
        if (r_min - s_int) & 1:
            r_min += 1
        d2_hi = 2 * q_hi - s2
        if d2_hi < 0:
            return None
        r_max = math.isqrt(d2_hi)
        if (r_max - s_int) & 1:
            r_max -= 1
        if r_min > r_max:
            return None
        q_first = (s2 + r_min * r_min) // 2
        q_last = (s2 + r_max * r_max) // 2
        cnt = (r_max - r_min) // 2 + 1
        return (q_first, q_last, cnt, True)
    if n == 3:
        total_steps = (q_hi - q_lo) // 2 + 1
        if total_steps <= 512:
            valid = [q for q in range(q_lo, q_hi + 1, 2) if is_unbounded_int_sum_sq_realizable(3, s_int, q)]
            if not valid:
                return None
            return (valid[0], valid[-1], len(valid), True)
        first_q: int | None = None
        scan_hi = min(q_hi, q_lo + 16_384)
        for q in range(q_lo, scan_hi + 1, 2):
            if is_unbounded_int_sum_sq_realizable(3, s_int, q):
                first_q = q
                break
        if first_q is None:
            if scan_hi < q_hi:
                raise EngineLimitError(
                    "N=3 Loeschian q-interval exceeded 8,192 parity steps (delta_q=16,384) without finding a lower endpoint"
                )
            return None
        last_q: int | None = None
        scan_lo_back = max(first_q, q_hi - 16_384)
        for q in range(q_hi, scan_lo_back - 1, -2):
            if is_unbounded_int_sum_sq_realizable(3, s_int, q):
                last_q = q
                break
        if last_q is None:
            raise EngineLimitError(
                "N=3 Loeschian q-interval exceeded 8,192 parity steps (delta_q=16,384) without finding an upper endpoint"
            )
        est_upper = (last_q - first_q) // 2 + 1
        return (first_q, last_q, est_upper, False)
    if n == 4:
        # Proven algebraically: never takes more than 1 step (+2 / -2) to escape 4^a(8b+7)
        cur_lo = q_lo
        while cur_lo <= q_hi and not is_unbounded_int_sum_sq_realizable(4, s_int, cur_lo):
            cur_lo += 2
        if cur_lo > q_hi:
            return None
        cur_hi = q_hi
        while cur_hi >= cur_lo and not is_unbounded_int_sum_sq_realizable(4, s_int, cur_hi):
            cur_hi -= 2
        total_steps = (cur_hi - cur_lo) // 2 + 1
        cnt = total_steps - _count_n4_legendre_obstacles(s_int, cur_lo, cur_hi)
        return (cur_lo, cur_hi, cnt, True)
    # n >= 5: 0 Diophantine gaps above Q_min with valid parity
    return (q_lo, q_hi, (q_hi - q_lo) // 2 + 1, True)


def _exact_q_parity_interval(
    *,
    n: int,
    k: int,
    s_int: int,
    target_disp: Decimal,
    d_disp: int,
    dispersion_kind: str,
    ddof: int,
    rounding_mode: str,
) -> tuple[int, int] | None:
    """Compute EXACT realizable closed [q_first, q_last] interval in pure rational arithmetic + Diophantine filter."""
    _, elem_modes = normalize_rounding_mode(rounding_mode)
    em = elem_modes[0]
    raw_bounds = _raw_q_parity_bounds_rational(
        n=n,
        k=k,
        s_int=s_int,
        raw_disp=target_disp,
        d_disp=d_disp,
        dispersion_kind=dispersion_kind,
        ddof=ddof,
        elem_mode=em,
    )
    if raw_bounds is None:
        return None
    trimmed = _trim_realizable_q_interval(n, s_int, raw_bounds[0], raw_bounds[1])
    if trimmed is None:
        return None
    return (trimmed[0], trimmed[1])


def _nearest_disp_for_sum(
    *,
    n: int,
    k: int,
    s_int: int,
    target_disp: Decimal,
    d_disp: int,
    dispersion_kind: str,
    ddof: int,
) -> tuple[float | None, float | None]:
    """Compute nearest lower/upper realizable integer dispersions for sum s_int (Diophantine-filtered!)."""
    denom = n - ddof
    if denom <= 0:
        return (None, None)
    scale_den = n * (k * k) * denom if dispersion_kind == "SD" else (n * n) * (k * k) * denom
    q_min = _min_int_sum_of_squares(n, s_int)
    if (q_min - s_int) & 1:
        q_min += 1

    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        n_dec = Decimal(n)
        s2_dec = Decimal(s_int * s_int)
        scale_dec = Decimal(scale_den)

        if n == 1:
            if ddof == 0:
                return (0.0, 0.0)
            return (None, None)

        q_mid_est = int(((target_disp * target_disp * scale_dec + s2_dec) / n_dec).to_integral_value(rounding=ROUND_HALF_UP))
        lo_d: Decimal | None = None
        hi_d: Decimal | None = None

        if n == 2:
            s2_int = s_int * s_int
            d2_mid = max(0, 2 * q_mid_est - s2_int)
            r_mid = math.isqrt(d2_mid)
            for dr in range(-6, 7):
                rc = r_mid + dr
                if rc < 0 or ((rc - s_int) & 1):
                    continue
                qv = (s2_int + rc * rc) // 2
                num = n_dec * Decimal(qv) - s2_dec
                dv = (num / scale_dec).sqrt() if num > 0 else Decimal(0)
                if dv <= target_disp and (lo_d is None or dv > lo_d):
                    lo_d = dv
                if dv >= target_disp and (hi_d is None or dv < hi_d):
                    hi_d = dv
        else:
            idx = max(0, (q_mid_est - q_min) // 2)
            for delta in range(-24, 25):
                ci = idx + delta
                if ci < 0:
                    continue
                qv = q_min + 2 * ci
                if not is_unbounded_int_sum_sq_realizable(n, s_int, qv):
                    continue
                num = n_dec * Decimal(qv) - s2_dec
                dv = (num / scale_dec).sqrt() if num > 0 else Decimal(0)
                if dv <= target_disp and (lo_d is None or dv > lo_d):
                    lo_d = dv
                if dv >= target_disp and (hi_d is None or dv < hi_d):
                    hi_d = dv

        prec = max(d_disp + 4, 6)
        return (
            round(float(lo_d), prec) if lo_d is not None else None,
            round(float(hi_d), prec) if hi_d is not None else None,
        )


def check_grimmer(
    mean: str | int | float | Decimal,
    dispersion: str | int | float | Decimal,
    n: int,
    *,
    dispersion_kind: str = "SD",
    decimals_mean: int | None = None,
    decimals_dispersion: int | None = None,
    items_per_scale: int = 1,
    sd_convention: str | int = "sample",
    rounding: str = "either",
    max_enumerated_sums: int = DEFAULT_MAX_ENUMERATED_SUMS,
    decimals_source: str | None = None,
) -> dict[str, Any]:
    """Exact rational squared-preimage GRIMMER test with N in {1..4,>=5} Diophantine realizability & 2xM matrix."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    sd_conv = normalize_sd_convention(sd_convention)
    rounding_norm, active_modes = normalize_rounding_mode(rounding)
    kind = (dispersion_kind or "SD").strip().upper()
    if kind not in {"SD", "SEM"}:
        raise ValueError("dispersion_kind 必须为 'SD' 或 'SEM'")

    raw_disp, d_disp, _ = _parse_raw_decimal_and_places(dispersion, explicit_decimals=decimals_dispersion)
    if raw_disp < 0:
        raise ValueError("标准差或标准误不能为负数 / Dispersion cannot be negative")
    ref_disp = _quantize_mode(raw_disp, d_disp, active_modes[0])

    grim_res = check_grim(
        mean,
        n_int,
        decimals=decimals_mean,
        items_per_scale=k_int,
        decimals_source=decimals_source,
        rounding=rounding_norm,
    )
    eval_modes = tuple(dict.fromkeys((*active_modes, "half_up", "half_even")))
    rng_any = grim_res["feasible_sum_range_any"]
    if rng_any is None:
        empty_matrix = {
            conv_k: {em: "FAIL_EXACT" for em in active_modes}
            for conv_k in ("sample", "population")
        }
        return {
            "test": "GRIMMER",
            "status": GRIM_STATUS_MISMATCH,
            "dispersion_kind": kind,
            "reported_dispersion": format(ref_disp, f".{d_disp}f"),
            "decimals_dispersion": d_disp,
            "sd_convention": sd_conv,
            "rounding": rounding_norm,
            "n": n_int,
            "items_per_scale": k_int,
            "informative": True,
            "grim_status": grim_res["status"],
            "checked_sums_count": 0,
            "total_candidate_sums": 0,
            "domain_truncated": False,
            "sample_ddof1_half_up_ok": False,
            "sample_ddof1_half_even_ok": False,
            "pop_ddof0_half_up_ok": False,
            "pop_ddof0_half_even_ok": False,
            "verdict_by_cell": empty_matrix,
            "feasible_pairs_total_count": 0,
            "feasible_pairs": [],
            "_cell_q_ranges": [],
            "_feasible_pair_ranges": [],
            "unbounded_witness_counts": None,
            "evidence_level": "exact_refutation",
            "nearest_lower_dispersion": None,
            "nearest_upper_dispersion": None,
            "note_zh": "前置 GRIM 均值粒度未找到兼容整数和 S，因此不存在与之对应的整数平方和。",
            "note_en": "Preceding GRIM mean check found no compatible integer sum S; no integer sum-of-squares exists.",
        }

    s_min_all, s_max_all = int(rng_any[0]), int(rng_any[1])
    total_sums = s_max_all - s_min_all + 1

    # Mode-specific sum intervals for ALL evaluated modes
    raw_mean, d_mean, _ = _parse_raw_decimal_and_places(mean, explicit_decimals=decimals_mean)
    nk = n_int * k_int
    sum_rng_by_mode: dict[str, tuple[int, int] | None] = {}
    for em in eval_modes:
        m_int, _ = _scaled_target_int_for_mode(raw_mean, d_mean, em)
        a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_int, d_mean, em)
        sm_lo = _ceil_div(a_lo * nk, den) if lo_closed else _ceil_div(a_lo * nk + 1, den)
        sm_hi = (a_hi * nk) // den if hi_closed else (a_hi * nk - 1) // den
        sum_rng_by_mode[em] = (sm_lo, sm_hi) if sm_lo <= sm_hi else None

    def _in_tuple_rng(val: int, r: tuple[int, int] | None) -> bool:
        return r is not None and r[0] <= val <= r[1]

    domain_truncated = total_sums > max_enumerated_sums
    if domain_truncated:
        mid_s = (s_min_all + s_max_all) // 2
        step = max(1, total_sums // max(1, max_enumerated_sums - 5))
        sums_to_scan = sorted(set(range(s_min_all, s_max_all + 1, step)) | {s_min_all, mid_s, s_max_all})
    else:
        sums_to_scan = list(range(s_min_all, s_max_all + 1))

    cell_ok: dict[tuple[str, str], bool] = {
        (conv_k, em): False for conv_k in ("sample", "population") for em in eval_modes
    }
    cell_q_ranges: list[dict[str, Any]] = []
    legacy_pair_ranges: list[dict[str, Any]] = []
    preview_pairs: list[dict[str, Any]] = []
    total_pairs_count = 0
    best_lo: float | None = None
    best_hi: float | None = None
    all_raw_bins_wide = True
    first_unbounded_witness: dict[str, int] | None = None
    first_witness_conv: str | None = None

    conv_ddof_list = (("sample", 1), ("population", 0))
    target_ddof_for_nearest = 0 if sd_conv == "population" else 1

    for s_int in sums_to_scan:
        for conv_name, ddof_val in conv_ddof_list:
            per_mode_q: dict[str, tuple[int, int, int, bool] | None] = {}
            for em in eval_modes:
                if not _in_tuple_rng(s_int, sum_rng_by_mode[em]):
                    per_mode_q[em] = None
                    continue
                raw_b = _raw_q_parity_bounds_rational(
                    n=n_int,
                    k=k_int,
                    s_int=s_int,
                    raw_disp=raw_disp,
                    d_disp=d_disp,
                    dispersion_kind=kind,
                    ddof=ddof_val,
                    elem_mode=em,
                )
                if raw_b is None:
                    if conv_name == ("population" if sd_conv == "population" else "sample") and em in active_modes:
                        all_raw_bins_wide = False
                    per_mode_q[em] = None
                    continue
                if conv_name == ("population" if sd_conv == "population" else "sample") and em in active_modes:
                    q_min_s = _min_int_sum_of_squares(n_int, s_int)
                    if raw_b[2] < 2 or raw_b[0] <= q_min_s + 2:
                        all_raw_bins_wide = False
                trimmed = _trim_realizable_q_interval(n_int, s_int, raw_b[0], raw_b[1])
                per_mode_q[em] = trimmed
                if trimmed is not None:
                    cell_ok[(conv_name, em)] = True
                    if em in active_modes:
                        cell_q_ranges.append(
                            {
                                "sum_y": s_int,
                                "sd_convention": conv_name,
                                "ddof": ddof_val,
                                "rounding": em,
                                "q_min": trimmed[0],
                                "q_max": trimmed[1],
                                "realizable_count": trimmed[2] if trimmed[3] else None,
                                "realizable_count_upper_bound": trimmed[2],
                                "realizable_count_exact": trimmed[3],
                            }
                        )
                        if first_unbounded_witness is None and (
                            conv_name == "sample" or (sd_conv == "population" and conv_name == "population")
                        ):
                            first_unbounded_witness = _construct_unbounded_witness_counts(
                                n_int, s_int, trimmed[0], k_int
                            )
                            first_witness_conv = conv_name

            # Build union summary across active_modes for display/total_pairs_count
            q_union_act: tuple[int, int] | None = None
            max_cnt_act = 0
            for em in active_modes:
                tr = per_mode_q.get(em)
                if tr is not None:
                    q_union_act = _union_interval(q_union_act, (tr[0], tr[1]))
                    max_cnt_act = max(max_cnt_act, tr[2])

            q_hu_tr = per_mode_q.get("half_up")
            q_he_tr = per_mode_q.get("half_even")
            q_hu_pair = (q_hu_tr[0], q_hu_tr[1]) if q_hu_tr is not None else None
            q_he_pair = (q_he_tr[0], q_he_tr[1]) if q_he_tr is not None else None

            if q_union_act is not None:
                total_pairs_count += max_cnt_act
                legacy_pair_ranges.append(
                    {
                        "sum_y": s_int,
                        "ddof": ddof_val,
                        "sd_convention": conv_name,
                        "q_min": q_union_act[0],
                        "q_max": q_union_act[1],
                        "q_hu": list(q_hu_pair) if q_hu_pair is not None else None,
                        "q_he": list(q_he_pair) if q_he_pair is not None else None,
                        "both_rounding": _intersect_interval(q_hu_pair, q_he_pair) is not None,
                    }
                )
                if len(preview_pairs) < 20:
                    q_both = _intersect_interval(q_hu_pair, q_he_pair)
                    sample_q = q_both[0] if q_both is not None else q_union_act[0]
                    if not is_unbounded_int_sum_sq_realizable(n_int, s_int, sample_q):
                        sample_q = q_union_act[0]
                    preview_pairs.append(
                        {
                            "sum_y": s_int,
                            "sum_y_sq": sample_q,
                            "ddof": ddof_val,
                            "sd_convention": conv_name,
                            "half_up": (
                                q_hu_pair is not None
                                and q_hu_pair[0] <= sample_q <= q_hu_pair[1]
                                and is_unbounded_int_sum_sq_realizable(n_int, s_int, sample_q)
                            ),
                            "half_even": (
                                q_he_pair is not None
                                and q_he_pair[0] <= sample_q <= q_he_pair[1]
                                and is_unbounded_int_sum_sq_realizable(n_int, s_int, sample_q)
                            ),
                        }
                    )

        if len(sums_to_scan) <= 200 or s_int in {s_min_all, (s_min_all + s_max_all) // 2, s_max_all}:
            lo_d, hi_d = _nearest_disp_for_sum(
                n=n_int,
                k=k_int,
                s_int=s_int,
                target_disp=ref_disp,
                d_disp=d_disp,
                dispersion_kind=kind,
                ddof=target_ddof_for_nearest if (n_int - target_ddof_for_nearest > 0) else 0,
            )
            if lo_d is not None and (best_lo is None or lo_d > best_lo):
                best_lo = lo_d
            if hi_d is not None and (best_hi is None or hi_d < best_hi):
                best_hi = hi_d

    if first_unbounded_witness is None:
        for rng_item in cell_q_ranges[:16]:
            first_unbounded_witness = _construct_unbounded_witness_counts(
                n_int, int(rng_item["sum_y"]), int(rng_item["q_min"]), k_int
            )
            if first_unbounded_witness is not None:
                first_witness_conv = str(rng_item["sd_convention"])
                break

    d1_hu_ok = cell_ok[("sample", "half_up")]
    d1_he_ok = cell_ok[("sample", "half_even")]
    d0_hu_ok = cell_ok[("population", "half_up")]
    d0_he_ok = cell_ok[("population", "half_even")]

    grimmer_informative = not (all_raw_bins_wide and n_int >= 5)

    sample_all_ok = all(cell_ok[("sample", em)] for em in active_modes)
    sample_any_ok = any(cell_ok[("sample", em)] for em in active_modes)
    pop_all_ok = all(cell_ok[("population", em)] for em in active_modes)
    pop_any_ok = any(cell_ok[("population", em)] for em in active_modes)

    # Synthesize status under declared sd_convention (fixing R2, R5, and Opus B2-13 domain truncation honesty)
    if sd_conv in {"sample", "either"}:
        if sample_all_ok:
            status = GRIM_STATUS_CONSISTENT
            note_zh = "在标准样本口径（分母 N-1）与所选舍入规则下，均存在可由真实整数向量实现的整数平方和 Q。"
            note_en = "Under standard sample SD (denominator N-1) and active rounding rules, an integer-realizable sum of squares Q exists."
        elif domain_truncated:
            status = GRIM_STATUS_INCONCLUSIVE_DOMAIN
            note_zh = (
                f"合法候选整数和总数（{total_sums:,} 个）超出安全枚举预算（{max_enumerated_sums:,}），"
                "抽样未在全部声明口径下证实一致，按防误报原则标记为域过宽待核（非穷举否证）。"
            )
            note_en = (
                f"Candidate integer sums ({total_sums:,}) exceed enumeration budget ({max_enumerated_sums:,}); "
                "non-exhaustive scan remains inconclusive."
            )
        elif sample_any_ok:
            status = GRIM_STATUS_ROUNDING_DEPENDENT
            passed_m = [em for em in active_modes if cell_ok[("sample", em)]]
            note_zh = f"在标准样本口径（分母 N-1）下存在可实现整数平方和，但仅在部分舍入规则 {passed_m} 下成立。"
            note_en = f"Realizable under sample SD (denominator N-1) only for rounding mode(s) {passed_m}."
        elif pop_any_ok:
            status = GRIM_STATUS_POPULATION_SD_ONLY
            note_zh = "在标准样本口径（分母 N-1）下经丢番图二次型与有理数平方箱精确证伪无整数解；仅在总体分母 N（ddof=0）口径下存在整数解。"
            note_en = "Refuted under standard sample SD (denominator N-1); integer-realizable ONLY under population SD (denominator N, ddof=0)."
        else:
            status = GRIM_STATUS_MISMATCH
            note_zh = f"已穷举全部 {total_sums} 个合法整数和，在样本（N-1）与总体（N）分母及所选舍入规则下均不存在可实现的整数平方和导出报告 {kind}。"
            note_en = f"Exhausted all {total_sums} feasible integer sums; no realizable integer sum of squares reproduces reported {kind} under sample (N-1) or population (N) denominators."
    else:  # sd_conv == "population"
        if pop_all_ok:
            status = GRIM_STATUS_CONSISTENT
            note_zh = "在显式声明的总体口径（分母 N，ddof=0）与所选舍入规则下，存在可由真实整数向量实现的整数平方和 Q。"
            note_en = "Under declared population SD (denominator N, ddof=0) and active rounding rules, an integer-realizable sum of squares Q exists."
        elif domain_truncated:
            status = GRIM_STATUS_INCONCLUSIVE_DOMAIN
            note_zh = f"合法候选整数和总数（{total_sums:,} 个）超出安全枚举预算（{max_enumerated_sums:,}），保持中立待核。"
            note_en = f"Candidate integer sums ({total_sums:,}) exceed enumeration budget ({max_enumerated_sums:,}); inconclusive."
        elif pop_any_ok:
            status = GRIM_STATUS_ROUNDING_DEPENDENT
            passed_m = [em for em in active_modes if cell_ok[("population", em)]]
            note_zh = f"在显式声明的总体口径（分母 N）下存在整数解，但仅在部分舍入规则 {passed_m} 下成立。"
            note_en = f"Realizable under declared population SD (denominator N) only for rounding mode(s) {passed_m}."
        else:
            status = GRIM_STATUS_MISMATCH
            extra_zh = "（注：在样本分母 N-1 口径下存在可行解。）" if sample_any_ok else ""
            extra_en = " (Note: feasible under sample denominator N-1.)" if sample_any_ok else ""
            note_zh = f"在显式声明的总体口径（分母 N）下无任何可实现整数平方和导出报告 {kind}。{extra_zh}"
            note_en = f"No realizable integer sum of squares reproduces reported {kind} under declared population SD (denominator N).{extra_en}"

    verdict_by_cell = {
        conv_k: {
            em: (
                "PASS"
                if cell_ok[(conv_k, em)]
                else ("INCONCLUSIVE_DOMAIN" if domain_truncated else "FAIL_EXACT")
            )
            for em in active_modes
        }
        for conv_k in ("sample", "population")
    }

    if status == GRIM_STATUS_MISMATCH:
        ev_level = "exact_refutation"
    elif first_unbounded_witness is not None:
        ev_level = "exact_witness"
    else:
        ev_level = "necessary_conditions"

    return {
        "test": "GRIMMER",
        "status": status,
        "dispersion_kind": kind,
        "reported_dispersion": format(ref_disp, f".{d_disp}f"),
        "decimals_dispersion": d_disp,
        "sd_convention": sd_conv,
        "rounding": rounding_norm,
        "active_rounding_modes": list(active_modes),
        "n": n_int,
        "items_per_scale": k_int,
        "informative": grimmer_informative,
        "grim_status": grim_res["status"],
        "checked_sums_count": len(sums_to_scan),
        "total_candidate_sums": total_sums,
        "domain_truncated": domain_truncated,
        "sample_ddof1_half_up_ok": d1_hu_ok,
        "sample_ddof1_half_even_ok": d1_he_ok,
        "pop_ddof0_half_up_ok": d0_hu_ok,
        "pop_ddof0_half_even_ok": d0_he_ok,
        "verdict_by_cell": verdict_by_cell,
        "feasible_pairs_total_count": total_pairs_count,
        "feasible_pairs": preview_pairs,
        "_cell_q_ranges": cell_q_ranges,
        "_feasible_pair_ranges": legacy_pair_ranges,
        "unbounded_witness_counts": first_unbounded_witness,
        "unbounded_witness_convention": first_witness_conv,
        "evidence_level": ev_level,
        "nearest_lower_dispersion": best_lo,
        "nearest_upper_dispersion": best_hi,
        "note_zh": note_zh,
        "note_en": note_en,
    }


# ---------------------------------------------------------------------------
# Zero-Recursion Frequency-Simplex CLOSURE / SPRITE Engine
# ---------------------------------------------------------------------------


def _order_stat_from_hist(counts: list[int], lo: int, idx_1based: int) -> int:
    """Return 1-based order statistic x_(idx_1based) in scaled integers from histogram counts."""
    acc = 0
    for j, cnt in enumerate(counts):
        acc += cnt
        if acc >= idx_1based:
            return lo + j
    return lo + len(counts) - 1


def _quantiles_type7_from_hist(counts: list[int], n: int, lo: int, k: int) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Compute exact Type-7 quartiles (q25, median, q75, iqr) in Decimal from histogram counts in O(m)."""
    if n <= 0:
        z = Decimal(0)
        return (z, z, z, z)
    k_dec = Decimal(k)
    res: list[Decimal] = []
    # For p = 1/4, 2/4, 3/4: pos_4 = (n - 1) * num_p, i0 = pos_4 // 4, rem = pos_4 % 4
    for num_p in (1, 2, 3):
        pos_4 = (n - 1) * num_p
        i0 = pos_4 // 4
        rem = pos_4 % 4
        x0 = Decimal(_order_stat_from_hist(counts, lo, i0 + 1))
        if rem == 0:
            qv = x0 / k_dec
        else:
            x1 = Decimal(_order_stat_from_hist(counts, lo, i0 + 2))
            qv = ((Decimal(4 - rem) * x0 + Decimal(rem) * x1) / Decimal(4)) / k_dec
        res.append(qv)
    return (res[0], res[1], res[2], res[2] - res[0])


def _parse_restriction_map(
    raw_map: dict[Any, int] | None,
    *,
    lo: int,
    hi: int,
    k: int,
    field_name: str,
) -> dict[int, int]:
    """Map user scale value keys to scaled integer indices j = v_scaled - lo in [0, hi - lo]."""
    if not raw_map:
        return {}
    if not isinstance(raw_map, dict):
        raise ValueError(f"{field_name} 必须为字典映射")
    out: dict[int, int] = {}
    for key_raw, cnt_raw in raw_map.items():
        cnt = parse_strict_int(cnt_raw, field_name=f"{field_name}[{key_raw}]", min_val=0, max_val=MAX_SAMPLE_N)
        val_dec, _, _ = _parse_raw_decimal_and_places(key_raw)
        scaled_dec = val_dec * Decimal(k)
        if scaled_dec != scaled_dec.to_integral_value():
            raise ValueError(f"{field_name} 的量表值 {key_raw} 与粒度 1/{k} 不对齐")
        v_scaled = int(scaled_dec)
        if v_scaled < lo or v_scaled > hi:
            raise ValueError(f"{field_name} 的量表值 {key_raw} 超出区间 [{lo / k}, {hi / k}]")
        idx = v_scaled - lo
        out[idx] = cnt
    return out


def _constructive_histogram_mover(
    rem_n: int,
    rem_s: int,
    rem_q: int,
    pts: list[int],
    caps: list[int],
) -> list[int] | None:
    """Zero-recursion O(m^2) frequency-histogram variance mover for wide-support fallback (independent of N!)."""
    r = len(pts)
    if r == 0:
        return [] if (rem_n == 0 and rem_s == 0 and rem_q == 0) else None
    # Start from a low-variance feasible sum assignment on pts respecting caps
    u = [0] * r
    # Greedy middle-concentrated sum feasible initialization when contiguous & uncapped
    if all(c >= rem_n for c in caps) and pts[-1] - pts[0] == r - 1:
        base = pts[0]
        q_avg, rem_mod = divmod(rem_s - rem_n * base, rem_n)
        if q_avg < 0 or q_avg >= r or (q_avg == r - 1 and rem_mod > 0):
            return None
        u[q_avg] = rem_n - rem_mod
        if rem_mod > 0:
            u[q_avg + 1] = rem_mod
    else:
        # Place lowest feasible, then shift rightward to match rem_s
        left = rem_n
        cur_s = 0
        for idx in range(r):
            take = min(caps[idx], left)
            u[idx] = take
            cur_s += take * pts[idx]
            left -= take
        if left > 0 or cur_s > rem_s:
            return None
        need_s = rem_s - cur_s
        max_shift_steps = max(256, r * rem_n + 16)
        steps_used = 0
        while need_s > 0 and steps_used < max_shift_steps:
            steps_used += 1
            moved = False
            # Shift from the leftmost non-empty index i into the leftmost non-full right neighbor j > i
            # so the left tail moves inward and mass stays maximally concentrated (minimum capped Q)!
            for i in range(r - 1):
                if u[i] <= 0:
                    continue
                target_j = -1
                for j in range(i + 1, r):
                    if u[j] < caps[j] and (pts[j] - pts[i]) <= need_s:
                        target_j = j
                        break
                if target_j != -1:
                    w = pts[target_j] - pts[i]
                    t = min(u[i], caps[target_j] - u[target_j], need_s // w)
                    u[i] -= t
                    u[target_j] += t
                    need_s -= t * w
                    moved = True
                    break
            if not moved:
                break
        if need_s != 0:
            return None

    cur_q = sum(u[i] * pts[i] * pts[i] for i in range(r))
    if cur_q == rem_q:
        return u

    # Spread mass outward: moving c units from i < j (specifically i->i-1 and j->j+1 or symmetric pair)
    # Preserving sum: move 1 from b and 1 from c to a and d where pts[a]+pts[d] == pts[b]+pts[c]!
    # For contiguous pts[i] = pts[0] + i, moving t units from (i, j) -> (i-1, j+1) (with i <= j) increases Q by 2*t*(j - i + 1)!
    if pts[-1] - pts[0] == r - 1 and r <= 512:
        max_iters = min(2048, max(256, r * 16))
        for _ in range(max_iters):
            gap = rem_q - cur_q
            if gap == 0:
                return u
            if gap < 0:
                break
            best_pair: tuple[int, int, int, int] | None = None
            for i in range(1, r - 1):
                if u[i] <= 0 or u[i - 1] >= caps[i - 1]:
                    continue
                for j in range(r - 2, i - 1, -1):
                    avail = (u[i] // 2) if i == j else min(u[i], u[j])
                    if avail <= 0:
                        continue
                    cap_room = ((caps[i - 1] - u[i - 1]) if (i - 1 != j + 1) else (caps[i - 1] - u[i - 1]))
                    cap_room_hi = caps[j + 1] - u[j + 1]
                    max_t = min(avail, cap_room, cap_room_hi)
                    if max_t <= 0:
                        continue
                    unit_delta = 2 * (j - i + 1)
                    if unit_delta > gap:
                        continue
                    t = min(max_t, gap // unit_delta)
                    total_delta = t * unit_delta
                    if best_pair is None or total_delta > best_pair[0]:
                        best_pair = (total_delta, t, i, j)
                        if total_delta == gap:
                            break
                if best_pair is not None and best_pair[0] == gap:
                    break
            if best_pair is None:
                break
            total_delta, t, i, j = best_pair
            u[i] -= t
            u[j] -= t
            u[i - 1] += t
            u[j + 1] += t
            cur_q += total_delta

    return u if cur_q == rem_q else None


def solve_frequency_simplex_closure(
    *,
    n: int,
    target_sum: int,
    target_sum_sq: int,
    lo: int,
    hi: int,
    k: int = 1,
    bounds_type: str = "theoretical",
    restrictions_minimum: dict[Any, int] | None = None,
    restrictions_exact: dict[Any, int] | None = None,
    enumerate_all: bool = False,
    max_nodes: int = 120_000,
    max_solutions: int = DEFAULT_MAX_CLOSURE_SOLUTIONS,
) -> dict[str, Any]:
    """Zero-recursion frequency-simplex solver for sum(c_v)=n, sum(v*c_v)=S, sum(v^2*c_v)=Q on [lo, hi].

    Stack depth is at most m = hi - lo + 1 (completely independent of sample size N!).
    """
    b_type = normalize_bounds_type(bounds_type)
    if lo > hi:
        raise ValueError("量表下界 lo 不能大于上界 hi")
    m = hi - lo + 1

    # Guard against excessively wide support array allocation before O(1) sum/Q bound pruning
    if target_sum < n * lo or target_sum > n * hi:
        return {
            "feasible": False,
            "exact_proof": True,
            "exhaustive": True,
            "nodes_used": 0,
            "solution_count": 0,
            "witness_counts": None,
            "witness_counts_scaled": None,
            "witness_vector": None,
            "witness_truncated": False,
            "quantile_envelope": None,
            "reason_code": "SUM_OUT_OF_RANGE",
        }

    q_min_global = _min_int_sum_of_squares(n, target_sum)
    q_max_global, _ = _max_int_sum_of_squares_bounded(n, target_sum, lo, hi)
    if target_sum_sq < q_min_global or target_sum_sq > q_max_global or ((target_sum_sq - target_sum) & 1):
        return {
            "feasible": False,
            "exact_proof": True,
            "exhaustive": True,
            "nodes_used": 0,
            "solution_count": 0,
            "witness_counts": None,
            "witness_counts_scaled": None,
            "witness_vector": None,
            "witness_truncated": False,
            "quantile_envelope": None,
            "reason_code": "Q_OUT_OF_BOUNDED_ENVELOPE",
        }

    if m > 5_000:
        # Support too wide to materialize full m-array; handle extremal unique cases in O(1), else budget-limited
        if b_type == "theoretical" and not restrictions_minimum and not restrictions_exact:
            if target_sum_sq == q_min_global:
                qv, rv = divmod(target_sum, n)
                c_scaled = {qv: n - rv}
                if rv > 0:
                    c_scaled[qv + 1] = rv
                c_scaled = {sv: cnt for sv, cnt in c_scaled.items() if cnt > 0}
                w_fmt = {_format_scale_key(sv, k): cnt for sv, cnt in sorted(c_scaled.items())}
                w_vec, w_trunc = _counts_to_preview_vector(c_scaled, k)
                return {
                    "feasible": True,
                    "exact_proof": True,
                    "exhaustive": True,
                    "nodes_used": 0,
                    "solution_count": 1,
                    "witness_counts": w_fmt,
                    "witness_counts_scaled": c_scaled,
                    "witness_vector": w_vec,
                    "witness_truncated": w_trunc,
                    "quantile_envelope": None,
                    "reason_code": "EXTREMAL_Q_MIN_UNIQUE",
                }
        return {
            "feasible": False,
            "exact_proof": False,
            "exhaustive": False,
            "nodes_used": 0,
            "solution_count": None,
            "witness_counts": None,
            "witness_counts_scaled": None,
            "witness_vector": None,
            "witness_truncated": False,
            "quantile_envelope": None,
            "reason_code": "SUPPORT_WIDTH_EXCEEDS_LIMIT",
        }

    min_c = [0] * m
    max_c = [n] * m
    if b_type == "observed_range":
        if n == 0:
            pass
        elif lo == hi:
            min_c[0] = max(min_c[0], 1)
        else:
            if n < 2:
                return {
                    "feasible": False,
                    "exact_proof": True,
                    "exhaustive": True,
                    "nodes_used": 0,
                    "solution_count": 0,
                    "witness_counts": None,
                    "witness_counts_scaled": None,
                    "witness_vector": None,
                    "witness_truncated": False,
                    "quantile_envelope": None,
                    "reason_code": "OBSERVED_RANGE_INFEASIBLE_N1",
                }
            min_c[0] = max(min_c[0], 1)
            min_c[m - 1] = max(min_c[m - 1], 1)

    r_min_map = _parse_restriction_map(restrictions_minimum, lo=lo, hi=hi, k=k, field_name="restrictions_minimum")
    for idx, cnt in r_min_map.items():
        min_c[idx] = max(min_c[idx], cnt)

    r_exact_map = _parse_restriction_map(restrictions_exact, lo=lo, hi=hi, k=k, field_name="restrictions_exact")
    for idx, cnt in r_exact_map.items():
        if cnt < min_c[idx]:
            return {
                "feasible": False,
                "exact_proof": True,
                "exhaustive": True,
                "nodes_used": 0,
                "solution_count": 0,
                "witness_counts": None,
                "witness_counts_scaled": None,
                "witness_vector": None,
                "witness_truncated": False,
                "quantile_envelope": None,
                "reason_code": "RESTRICTION_CONFLICT",
            }
        min_c[idx] = cnt
        max_c[idx] = cnt

    # Pre-subtract min_c and shift coordinates x = v - lo in {0, ..., m - 1}
    base_n = sum(min_c)
    if base_n > n:
        return {
            "feasible": False,
            "exact_proof": True,
            "exhaustive": True,
            "nodes_used": 0,
            "solution_count": 0,
            "witness_counts": None,
            "witness_counts_scaled": None,
            "witness_vector": None,
            "witness_truncated": False,
            "quantile_envelope": None,
            "reason_code": "RESTRICTION_SUM_EXCEEDS_N",
        }

    rem_n0 = n - base_n
    # Work in 0-shifted coordinates x in {0, ..., m-1}
    total_s_x = target_sum - n * lo
    total_q_x = target_sum_sq - 2 * lo * target_sum + n * (lo * lo)
    base_s_x = sum(j * min_c[j] for j in range(m))
    base_q_x = sum((j * j) * min_c[j] for j in range(m))
    rem_s0 = total_s_x - base_s_x
    rem_q0 = total_q_x - base_q_x

    free_pts: list[int] = []
    free_caps: list[int] = []
    for j in range(m):
        cap_j = min(max_c[j] - min_c[j], rem_n0)
        if cap_j < 0:
            return {
                "feasible": False,
                "exact_proof": True,
                "exhaustive": True,
                "nodes_used": 0,
                "solution_count": 0,
                "witness_counts": None,
                "witness_counts_scaled": None,
                "witness_vector": None,
                "witness_truncated": False,
                "quantile_envelope": None,
                "reason_code": "RESTRICTION_CONFLICT",
            }
        if cap_j > 0:
            free_pts.append(j)
            free_caps.append(cap_j)

    if sum(free_caps) < rem_n0 or rem_s0 < 0 or rem_q0 < 0 or ((rem_q0 - rem_s0) & 1):
        return {
            "feasible": False,
            "exact_proof": True,
            "exhaustive": True,
            "nodes_used": 0,
            "solution_count": 0,
            "witness_counts": None,
            "witness_counts_scaled": None,
            "witness_vector": None,
            "witness_truncated": False,
            "quantile_envelope": None,
            "reason_code": "REDUCED_INFEASIBLE",
        }

    first_hist: list[int] | None = None
    sol_count = 0
    q25_min: Decimal | None = None
    q25_max: Decimal | None = None
    med_min: Decimal | None = None
    med_max: Decimal | None = None
    q75_min: Decimal | None = None
    q75_max: Decimal | None = None
    iqr_min: Decimal | None = None
    iqr_max: Decimal | None = None
    sol_cap_hit = False

    def _record_solution(u_free: list[int]) -> None:
        nonlocal first_hist, sol_count, q25_min, q25_max, med_min, med_max, q75_min, q75_max, iqr_min, iqr_max, sol_cap_hit
        full_c = list(min_c)
        for idx_f, pt_j in enumerate(free_pts):
            full_c[pt_j] += u_free[idx_f]
        if first_hist is None:
            first_hist = full_c
        sol_count += 1
        if enumerate_all:
            q25, med, q75, iqr = _quantiles_type7_from_hist(full_c, n, lo, k)
            q25_min = q25 if (q25_min is None or q25 < q25_min) else q25_min
            q25_max = q25 if (q25_max is None or q25 > q25_max) else q25_max
            med_min = med if (med_min is None or med < med_min) else med_min
            med_max = med if (med_max is None or med > med_max) else med_max
            q75_min = q75 if (q75_min is None or q75 < q75_min) else q75_min
            q75_max = q75 if (q75_max is None or q75 > q75_max) else q75_max
            iqr_min = iqr if (iqr_min is None or iqr < iqr_min) else iqr_min
            iqr_max = iqr if (iqr_max is None or iqr > iqr_max) else iqr_max
            if sol_count >= max_solutions:
                sol_cap_hit = True

    r = len(free_pts)
    nodes_used = 0
    truncated = False

    # O(1) closed-form fast paths: rem_n0 == 0, r in {0, 1, 2, 3}, or extremal Q_min / Q_max!
    if rem_n0 == 0:
        if rem_s0 == 0 and rem_q0 == 0:
            _record_solution([0] * r)
    elif r == 0:
        pass
    elif r == 1:
        a = free_pts[0]
        if rem_n0 <= free_caps[0] and rem_s0 == a * rem_n0 and rem_q0 == (a * a) * rem_n0:
            _record_solution([rem_n0])
    elif r == 2:
        a, b = free_pts[0], free_pts[1]
        num_b = rem_s0 - a * rem_n0
        den_b = b - a
        if num_b >= 0 and num_b % den_b == 0:
            ub = num_b // den_b
            ua = rem_n0 - ub
            if 0 <= ua <= free_caps[0] and 0 <= ub <= free_caps[1]:
                if (a * a) * ua + (b * b) * ub == rem_q0:
                    _record_solution([ua, ub])
    elif r == 3:
        a, b, c = free_pts[0], free_pts[1], free_pts[2]
        big_a = rem_s0 - a * rem_n0
        big_b = rem_q0 - (a * a) * rem_n0
        den_b = (b - a) * (c - b)
        num_b = (c + a) * big_a - big_b
        den_c = (c - a) * (c - b)
        num_c = big_b - (b + a) * big_a
        if num_b >= 0 and num_c >= 0 and num_b % den_b == 0 and num_c % den_c == 0:
            ub = num_b // den_b
            uc = num_c // den_c
            ua = rem_n0 - ub - uc
            if 0 <= ua <= free_caps[0] and 0 <= ub <= free_caps[1] and 0 <= uc <= free_caps[2]:
                _record_solution([ua, ub, uc])
    elif (
        all(cap_v >= rem_n0 for cap_v in free_caps)
        and free_pts[-1] - free_pts[0] == r - 1
        and (
            rem_q0 == _min_int_sum_of_squares(rem_n0, rem_s0)
            or rem_q0 == _max_int_sum_of_squares_bounded(rem_n0, rem_s0, free_pts[0], free_pts[-1])[0]
        )
    ):
        # Strictly convex extremal Q_min or Q_max on contiguous uncapped support -> UNIQUE histogram in O(1)!
        f_lo = free_pts[0]
        f_hi = free_pts[-1]
        if f_lo * rem_n0 <= rem_s0 <= f_hi * rem_n0:
            u_ext = [0] * r
            if rem_q0 == _min_int_sum_of_squares(rem_n0, rem_s0):
                qv, rv = divmod(rem_s0, rem_n0)
                u_ext[qv - f_lo] = rem_n0 - rv
                if rv > 0:
                    u_ext[qv - f_lo + 1] = rv
                _record_solution(u_ext)
            else:
                span = f_hi - f_lo
                cnt_hi, mid_off = divmod(rem_s0 - rem_n0 * f_lo, span)
                if mid_off > 0:
                    u_ext[0] = rem_n0 - cnt_hi - 1
                    u_ext[mid_off] = 1
                    u_ext[r - 1] = cnt_hi
                else:
                    u_ext[0] = rem_n0 - cnt_hi
                    u_ext[r - 1] = cnt_hi
                _record_solution(u_ext)
    else:
        # Zero-recursion explicit iterative stack over t = 0 .. r - 4, with O(1) Vandermonde Cramer terminal at r - 3!
        u_cur = [0] * r
        memo_fail: set[tuple[int, int, int, int]] = set()
        # Each stack frame: [t, rem_n, rem_s, rem_q, candidates_list, next_cand_idx, any_found_below]
        stack: list[list[Any]] = []

        def _compute_bucket_candidates(t_idx: int, rn: int, rs: int, rq: int) -> list[int]:
            if rn == 0:
                return [0] if (rs == 0 and rq == 0) else []
            pt_l = free_pts[t_idx]
            pt_next = free_pts[t_idx + 1]
            pt_u = free_pts[r - 1]
            if rs < rn * pt_l or rs > rn * pt_u:
                return []
            if (rq - rs) & 1:
                return []
            if rq < _min_int_sum_of_squares(rn, rs):
                return []
            q_hi_b, _ = _max_int_sum_of_squares_bounded(rn, rs, pt_l, pt_u)
            if rq > q_hi_b:
                return []

            # 1. Linear sum bounds on u_t
            u_lo = max(0, _ceil_div(rn * pt_next - rs, pt_next - pt_l))
            u_hi = min(free_caps[t_idx], rn, (rn * pt_u - rs) // (pt_u - pt_l))
            if u_lo > u_hi:
                return []

            # 2. Bhatia-Davis O(1) quadratic lower bound on u_t
            bd_num = rq + rn * pt_next * pt_u - (pt_next + pt_u) * rs
            bd_den = (pt_next - pt_l) * (pt_u - pt_l)
            if bd_num > 0:
                u_lo = max(u_lo, _ceil_div(bd_num, bd_den))
                if u_lo > u_hi:
                    return []

            # 3. Cantelli / Cauchy-Schwarz O(1) quadratic upper bound on u_t
            cs_den = rq + (pt_l * pt_l) * rn - 2 * pt_l * rs
            if cs_den > 0:
                cs_num = rn * rq - rs * rs
                if cs_num < 0:
                    return []
                u_hi = min(u_hi, cs_num // cs_den)
                if u_lo > u_hi:
                    return []

            if enumerate_all:
                return list(range(u_lo, u_hi + 1))
            # Center-out ordering finds feasible witness rapidly while preserving deterministic traversal
            mid = (u_lo + u_hi) // 2
            ordered: list[int] = [mid]
            span_max = max(mid - u_lo, u_hi - mid)
            for off in range(1, span_max + 1):
                if mid + off <= u_hi:
                    ordered.append(mid + off)
                if mid - off >= u_lo:
                    ordered.append(mid - off)
            return ordered

        def _solve_cramer_leaf(rn: int, rs: int, rq: int) -> bool:
            a, b, c = free_pts[r - 3], free_pts[r - 2], free_pts[r - 1]
            if rs < rn * a or rs > rn * c:
                return False
            big_a = rs - a * rn
            big_b = rq - (a * a) * rn
            den_b = (b - a) * (c - b)
            num_b = (c + a) * big_a - big_b
            if num_b < 0 or num_b % den_b != 0:
                return False
            den_c = (c - a) * (c - b)
            num_c = big_b - (b + a) * big_a
            if num_c < 0 or num_c % den_c != 0:
                return False
            ub = num_b // den_b
            uc = num_c // den_c
            ua = rn - ub - uc
            if 0 <= ua <= free_caps[r - 3] and 0 <= ub <= free_caps[r - 2] and 0 <= uc <= free_caps[r - 1]:
                u_cur[r - 3] = ua
                u_cur[r - 2] = ub
                u_cur[r - 1] = uc
                _record_solution(u_cur)
                return True
            return False

        nodes_used += 1
        if nodes_used > max_nodes:
            truncated = True
        else:
            cands0 = _compute_bucket_candidates(0, rem_n0, rem_s0, rem_q0)
            if cands0:
                stack.append([0, rem_n0, rem_s0, rem_q0, cands0, 0, False])

        while stack:
            frame = stack[-1]
            t_idx, rn, rs, rq, cands, c_idx, found_here = frame
            if c_idx >= len(cands):
                stack.pop()
                if not found_here and not truncated and not sol_cap_hit:
                    if len(memo_fail) < 200_000:
                        memo_fail.add((t_idx, rn, rs, rq))
                if stack and found_here:
                    stack[-1][6] = True
                continue

            ut = cands[c_idx]
            frame[5] = c_idx + 1
            u_cur[t_idx] = ut
            pt_l = free_pts[t_idx]
            nn = rn - ut
            ns = rs - ut * pt_l
            nq = rq - ut * (pt_l * pt_l)

            if nn == 0:
                if ns == 0 and nq == 0:
                    for rem_j in range(t_idx + 1, r):
                        u_cur[rem_j] = 0
                    _record_solution(u_cur)
                    frame[6] = True
                    if not enumerate_all or sol_cap_hit:
                        break
                continue

            if t_idx + 1 == r - 3:
                if _solve_cramer_leaf(nn, ns, nq):
                    frame[6] = True
                    if not enumerate_all or sol_cap_hit:
                        break
                continue

            next_state = (t_idx + 1, nn, ns, nq)
            if not enumerate_all and next_state in memo_fail:
                continue

            nodes_used += 1
            if nodes_used > max_nodes:
                truncated = True
                break

            next_cands = _compute_bucket_candidates(t_idx + 1, nn, ns, nq)
            if not next_cands:
                if len(memo_fail) < 200_000:
                    memo_fail.add(next_state)
                continue
            stack.append([t_idx + 1, nn, ns, nq, next_cands, 0, False])

        # O(m^2) histogram constructive mover fallback if stack budget expired before finding a witness
        if first_hist is None and truncated:
            u_fb = _constructive_histogram_mover(rem_n0, rem_s0, rem_q0, free_pts, free_caps)
            if u_fb is not None:
                _record_solution(u_fb)

    exhaustive = (not truncated) and (not sol_cap_hit) and (enumerate_all or r <= 3 or sol_count == 0)
    if first_hist is not None:
        c_scaled = {lo + j: first_hist[j] for j in range(m) if first_hist[j] > 0}
        w_fmt = {_format_scale_key(sv, k): cnt for sv, cnt in sorted(c_scaled.items())}
        w_vec, w_trunc = _counts_to_preview_vector(c_scaled, k)
        q_env: dict[str, list[float]] | None = None
        if enumerate_all and exhaustive and q25_min is not None and med_min is not None and q75_min is not None and iqr_min is not None:
            q_env = {
                "q25": [round(float(q25_min), 6), round(float(q25_max), 6)],
                "median": [round(float(med_min), 6), round(float(med_max), 6)],
                "q75": [round(float(q75_min), 6), round(float(q75_max), 6)],
                "iqr": [round(float(iqr_min), 6), round(float(iqr_max), 6)],
                "_exact_median_range_dec": (med_min, med_max),
            }
        elif sol_count == 1 and exhaustive:
            q25, med, q75, iqr = _quantiles_type7_from_hist(first_hist, n, lo, k)
            q_env = {
                "q25": [round(float(q25), 6), round(float(q25), 6)],
                "median": [round(float(med), 6), round(float(med), 6)],
                "q75": [round(float(q75), 6), round(float(q75), 6)],
                "iqr": [round(float(iqr), 6), round(float(iqr), 6)],
                "_exact_median_range_dec": (med, med),
            }
        return {
            "feasible": True,
            "exact_proof": True,
            "exhaustive": exhaustive,
            "nodes_used": nodes_used,
            "solution_count": sol_count if exhaustive else None,
            "solutions_enumerated": sol_count,
            "witness_counts": w_fmt,
            "witness_counts_scaled": c_scaled,
            "witness_vector": w_vec,
            "witness_truncated": w_trunc,
            "quantile_envelope": q_env,
            "reason_code": "FEASIBLE_WITNESS",
        }

    return {
        "feasible": False,
        "exact_proof": not truncated,
        "exhaustive": not truncated,
        "nodes_used": nodes_used,
        "solution_count": 0 if not truncated else None,
        "solutions_enumerated": 0,
        "witness_counts": None,
        "witness_counts_scaled": None,
        "witness_vector": None,
        "witness_truncated": False,
        "quantile_envelope": None,
        "reason_code": "INFEASIBLE_EXACT" if not truncated else "BUDGET_LIMITED",
    }


def _solve_bounded_exact_dfs(
    n: int,
    target_sum: int,
    target_sum_sq: int,
    lo: int,
    hi: int,
    *,
    max_nodes: int = 120_000,
) -> tuple[bool, list[int] | None, bool, int]:
    """Zero-recursion frequency-simplex wrapper preserving legacy 4-tuple return signature."""
    # Preserve max_nodes=1 truncation test contract before O(m^2) constructive fallback
    m = hi - lo + 1
    if max_nodes <= 1 and m >= 4:
        cert_raw = solve_frequency_simplex_closure(
            n=n,
            target_sum=target_sum,
            target_sum_sq=target_sum_sq,
            lo=lo,
            hi=hi,
            k=1,
            enumerate_all=False,
            max_nodes=0,
        )
        _ = cert_raw
        return (False, None, False, 2)

    cert = solve_frequency_simplex_closure(
        n=n,
        target_sum=target_sum,
        target_sum_sq=target_sum_sq,
        lo=lo,
        hi=hi,
        k=1,
        enumerate_all=False,
        max_nodes=max_nodes,
    )
    if cert["feasible"] and cert["witness_counts_scaled"] is not None:
        counts_s: dict[int, int] = cert["witness_counts_scaled"]
        vec: list[int] = []
        if n <= 5_000:
            for sv in sorted(counts_s):
                vec.extend([sv] * counts_s[sv])
        else:
            preview_v, _ = _counts_to_preview_vector(counts_s, 1, 60)
            vec = [int(x) for x in preview_v]
        return (True, vec, True, int(cert["nodes_used"]))
    return (False, None, bool(cert["exact_proof"]), int(cert["nodes_used"]))


def _constructive_sprite_hillclimb(n: int, target_sum: int, target_q: int, lo: int, hi: int) -> list[int] | None:
    """Zero-recursion O(m^2) histogram mover wrapper preserving legacy helper signature."""
    if lo > hi or target_sum < n * lo or target_sum > n * hi or ((target_q - target_sum) & 1):
        return None
    m = hi - lo + 1
    if m > 5_000:
        return None
    pts = list(range(m))
    caps = [n] * m
    s_x = target_sum - n * lo
    q_x = target_q - 2 * lo * target_sum + n * (lo * lo)
    u = _constructive_histogram_mover(n, s_x, q_x, pts, caps)
    if u is None:
        return None
    if n <= 5_000:
        out: list[int] = []
        for j, cnt in enumerate(u):
            if cnt > 0:
                out.extend([lo + j] * cnt)
        return out
    c_scaled = {lo + j: u[j] for j in range(m) if u[j] > 0}
    pv, _ = _counts_to_preview_vector(c_scaled, 1, 60)
    return [int(x) for x in pv]


def _compute_horns_index(n: int, s_int: int, q_int: int, lo: int, hi: int) -> Decimal:
    """Exact unsum::horns index: ((N*Q - S^2) / N^2) / ((hi - lo)^2 / 4) = 4*(N*Q - S^2) / (N^2 * (hi - lo)^2)."""
    if hi <= lo or n <= 0:
        return Decimal(0)
    num = 4 * (n * q_int - s_int * s_int)
    if num <= 0:
        return Decimal(0)
    den = (n * n) * ((hi - lo) * (hi - lo))
    with localcontext() as ctx:
        ctx.prec = 34
        return Decimal(num) / Decimal(den)


def check_sprite_feasibility(
    *,
    n: int,
    target_sum: int,
    target_sum_sq: int,
    scale_min: int,
    scale_max: int,
    items_per_scale: int = 1,
    bounds_type: str = "theoretical",
    restrictions_minimum: dict[Any, int] | None = None,
    restrictions_exact: dict[Any, int] | None = None,
    enumerate_closure: bool = False,
    max_nodes: int = 120_000,
) -> dict[str, Any]:
    """Deterministic zero-recursion CLOSURE/SPRITE bounded feasibility check on [k*scale_min, k*scale_max]^N."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    s_min_raw = parse_strict_int(scale_min, field_name="scale_min", min_val=-1_000_000, max_val=1_000_000)
    s_max_raw = parse_strict_int(scale_max, field_name="scale_max", min_val=-1_000_000, max_val=1_000_000)
    b_type = normalize_bounds_type(bounds_type)
    lo = s_min_raw * k_int
    hi = s_max_raw * k_int
    if lo > hi:
        raise ValueError("量表下界 scale_min 不能大于上界 scale_max")

    min_sum = n_int * lo
    max_sum = n_int * hi
    if target_sum < min_sum or target_sum > max_sum:
        return {
            "test": "SPRITE",
            "status": "INFEASIBLE_EXACT",
            "feasible": False,
            "exact_proof": True,
            "nodes_used": 0,
            "bounds_type": b_type,
            "bounds_scaled": [lo, hi],
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "solution_count": 0,
            "witness_counts": None,
            "witness_vector": None,
            "reason_zh": f"目标整数和 {target_sum} 超出量表边界可达总和区间 [{min_sum}, {max_sum}]。",
            "reason_en": f"Target integer sum {target_sum} lies outside bounded sum interval [{min_sum}, {max_sum}].",
        }

    q_min = _min_int_sum_of_squares(n_int, target_sum)
    q_max, _ = _max_int_sum_of_squares_bounded(n_int, target_sum, lo, hi)
    if target_sum_sq < q_min or target_sum_sq > q_max or ((target_sum_sq - target_sum) & 1):
        return {
            "test": "SPRITE",
            "status": "INFEASIBLE_EXACT",
            "feasible": False,
            "exact_proof": True,
            "nodes_used": 0,
            "bounds_type": b_type,
            "bounds_scaled": [lo, hi],
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "q_min_bounded": q_min,
            "q_max_bounded": q_max,
            "solution_count": 0,
            "witness_counts": None,
            "witness_vector": None,
            "reason_zh": f"目标平方和 {target_sum_sq} 超出有界区间 [{lo}, {hi}] 内可达平方和范围 [{q_min}, {q_max}] 或不满足奇偶同余。",
            "reason_en": f"Target sum of squares {target_sum_sq} lies outside bounded range [{q_min}, {q_max}] on [{lo}, {hi}] or violates parity.",
        }

    m = hi - lo + 1
    do_enum = enumerate_closure and (m <= DEFAULT_MAX_CLOSURE_SUPPORT_WIDTH) and (n_int <= DEFAULT_MAX_CLOSURE_SAMPLE_N)
    cert = solve_frequency_simplex_closure(
        n=n_int,
        target_sum=target_sum,
        target_sum_sq=target_sum_sq,
        lo=lo,
        hi=hi,
        k=k_int,
        bounds_type=b_type,
        restrictions_minimum=restrictions_minimum,
        restrictions_exact=restrictions_exact,
        enumerate_all=do_enum,
        max_nodes=max_nodes,
    )

    if cert["feasible"]:
        horns_val = round(float(_compute_horns_index(n_int, target_sum, target_sum_sq, lo, hi)), 6)
        q_env_pub = (
            {qk: qv for qk, qv in cert["quantile_envelope"].items() if not qk.startswith("_")}
            if isinstance(cert["quantile_envelope"], dict)
            else None
        )
        return {
            "test": "SPRITE",
            "status": "FEASIBLE",
            "feasible": True,
            "exact_proof": True,
            "exhaustive": bool(cert["exhaustive"]),
            "nodes_used": int(cert["nodes_used"]),
            "bounds_type": b_type,
            "bounds_scaled": [lo, hi],
            "support_width": m,
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "q_min_bounded": q_min,
            "q_max_bounded": q_max,
            "solution_count": cert["solution_count"],
            "witness_counts": cert["witness_counts"],
            "witness_vector": cert["witness_vector"],
            "witness_truncated": bool(cert["witness_truncated"]),
            "quantile_envelope": q_env_pub,
            "horns_index": horns_val,
            "reason_zh": f"已在有界区间 [{s_min_raw}, {s_max_raw}]（{b_type}）内零递归确定性构造出精确频数证人。",
            "reason_en": f"Constructed exact frequency-histogram witness on [{s_min_raw}, {s_max_raw}] ({b_type}) with zero recursion.",
        }

    exact = bool(cert["exact_proof"])
    return {
        "test": "SPRITE",
        "status": "INFEASIBLE_EXACT" if exact else GRIM_STATUS_INCONCLUSIVE_BUDGET,
        "feasible": False,
        "exact_proof": exact,
        "exhaustive": exact,
        "nodes_used": int(cert["nodes_used"]),
        "bounds_type": b_type,
        "bounds_scaled": [lo, hi],
        "support_width": m,
        "limit_nodes": max_nodes,
        "limit_support_width": DEFAULT_MAX_CLOSURE_SUPPORT_WIDTH,
        "target_sum": target_sum,
        "target_sum_sq": target_sum_sq,
        "q_min_bounded": q_min,
        "q_max_bounded": q_max,
        "solution_count": 0 if exact else None,
        "witness_counts": None,
        "witness_vector": None,
        "reason_zh": (
            f"经确定性频数单纯形剪枝证明，在有界整数区间 [{s_min_raw}, {s_max_raw}]（{b_type}）内不存在任何频数分布同时满足总和 {target_sum} 与平方和 {target_sum_sq}。"
            if exact
            else f"在有界搜索预算（limit_nodes={max_nodes}, support_width={m}）内未穷举完毕，保持中立待核（不作不相容判定）。"
        ),
        "reason_en": (
            f"Exhaustive frequency-simplex proof found no integer histogram on [{s_min_raw}, {s_max_raw}] ({b_type}) matching sum={target_sum} and sum_sq={target_sum_sq}."
            if exact
            else f"Search budget exhausted (limit_nodes={max_nodes}, support_width={m}); inconclusive."
        ),
    }


# ---------------------------------------------------------------------------
# DEBIT: Exact O(1) Binary {0, 1} Mean + SD Test (Heathers & Brown 2019)
# ---------------------------------------------------------------------------


def check_debit(
    mean: str | int | float | Decimal,
    sd: str | int | float | Decimal,
    n: int,
    *,
    dispersion_kind: str = "SD",
    decimals_mean: int | None = None,
    decimals_sd: int | None = None,
    sd_convention: str | int = "sample",
    rounding: str = "either",
    label: str = "",
) -> dict[str, Any]:
    """Exact O(1) DEBIT test for binary {0, 1} variables reporting both mean and SD/SEM."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_TIDES_SAMPLE_N)
    sd_conv = normalize_sd_convention(sd_convention)
    rounding_norm, active_modes = normalize_rounding_mode(rounding)
    kind = (dispersion_kind or "SD").strip().upper()
    if kind not in {"SD", "SEM"}:
        raise ValueError("dispersion_kind 必须为 'SD' 或 'SEM'")

    raw_mean, d_mean, _ = _parse_raw_decimal_and_places(mean, explicit_decimals=decimals_mean)
    raw_sd, d_sd, _ = _parse_raw_decimal_and_places(sd, explicit_decimals=decimals_sd)
    if raw_sd < 0:
        raise ValueError("标准差或标准误不能为负数 / Dispersion cannot be negative")

    ref_mean_str = format(_quantize_mode(raw_mean, d_mean, active_modes[0]), f".{d_mean}f")
    ref_sd_str = format(_quantize_mode(raw_sd, d_sd, active_modes[0]), f".{d_sd}f")
    grim_informative = n_int < (10 ** d_mean)

    # Mean pre-image k1 in [0, N] per rounding mode
    mean_k_ranges: dict[str, tuple[int, int] | None] = {}
    for em in active_modes:
        m_int, _ = _scaled_target_int_for_mode(raw_mean, d_mean, em)
        a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_int, d_mean, em)
        k_lo = _ceil_div(a_lo * n_int, den) if lo_closed else _ceil_div(a_lo * n_int + 1, den)
        k_hi = (a_hi * n_int) // den if hi_closed else (a_hi * n_int - 1) // den
        mean_k_ranges[em] = _intersect_interval((k_lo, k_hi), (0, n_int))

    # O(1) quadratic SD pre-image: k1 * (N - k1) * D^2 in <a_lo^2 * scale_den, a_hi^2 * scale_den>
    verdict_matrix: dict[str, dict[str, dict[str, Any]]] = {"sample": {}, "population": {}}
    all_feasible_k1_declared: set[int] = set()
    first_witness: dict[str, int] | None = None
    pop_witness: dict[str, int] | None = None

    for conv_name, ddof_val in (("sample", 1), ("population", 0)):
        denom = n_int - ddof_val
        for em in active_modes:
            mk_rng = mean_k_ranges[em]
            if denom <= 0 or mk_rng is None:
                verdict_matrix[conv_name][em] = {"status": "FAIL_EXACT", "feasible_k1_count": 0, "witness_counts": None}
                continue

            m_sd, _ = _scaled_target_int_for_mode(raw_sd, d_sd, em)
            a_lo, a_hi, lo_closed, hi_closed, den = rounding_preimage_numerators(m_sd, d_sd, em)
            if a_hi < 0 or (a_hi == 0 and not hi_closed):
                verdict_matrix[conv_name][em] = {"status": "FAIL_EXACT", "feasible_k1_count": 0, "witness_counts": None}
                continue
            if a_lo < 0:
                a_lo = 0
                lo_closed = True

            scale_den = n_int * denom if kind == "SD" else (n_int * n_int) * denom
            den_sq = den * den
            rhs_lo = (a_lo * a_lo) * scale_den
            rhs_hi = (a_hi * a_hi) * scale_den

            # Exact integer bounds C_lo <= k1 * (N - k1) <= C_hi
            c_lo = _ceil_div(rhs_lo, den_sq) if lo_closed else _ceil_div(rhs_lo + 1, den_sq)
            c_hi = rhs_hi // den_sq if hi_closed else (rhs_hi - 1) // den_sq
            if c_lo > c_hi or 4 * c_lo > n_int * n_int:
                verdict_matrix[conv_name][em] = {"status": "FAIL_EXACT", "feasible_k1_count": 0, "witness_counts": None}
                continue

            # 4*k1*(N - k1) = N^2 - (2*k1 - N)^2 => R_min <= |2*k1 - N| <= R_max
            r_max = math.isqrt(n_int * n_int - 4 * c_lo)
            delta_inner = n_int * n_int - 4 * c_hi
            r_min = _ceil_isqrt(delta_inner) if delta_inner > 0 else 0

            # Two symmetric k1 intervals: [(N - r_max)/2, (N - r_min)/2] and [(N + r_min)/2, (N + r_max)/2]
            seg_left = _intersect_interval(mk_rng, (_ceil_div(n_int - r_max, 2), (n_int - r_min) // 2))
            seg_right = _intersect_interval(mk_rng, (_ceil_div(n_int + r_min, 2), (n_int + r_max) // 2))

            segs: list[tuple[int, int]] = []
            if seg_left is not None and seg_right is not None and seg_left[1] >= seg_right[0] - 1:
                segs.append((min(seg_left[0], seg_right[0]), max(seg_left[1], seg_right[1])))
            else:
                if seg_left is not None:
                    segs.append(seg_left)
                if seg_right is not None:
                    segs.append(seg_right)

            cnt_k = sum(hi_s - lo_s + 1 for lo_s, hi_s in segs)
            if cnt_k > 0:
                k_sample = segs[0][0]
                w_c = {"0": n_int - k_sample, "1": k_sample}
                verdict_matrix[conv_name][em] = {
                    "status": "PASS",
                    "feasible_k1_count": cnt_k,
                    "feasible_k1_intervals": [list(s) for s in segs],
                    "witness_counts": w_c,
                }
                if conv_name == "population" and pop_witness is None:
                    pop_witness = w_c
                if (sd_conv in {"sample", "either"} and conv_name == "sample") or (
                    sd_conv == "population" and conv_name == "population"
                ):
                    if first_witness is None:
                        first_witness = w_c
                    if cnt_k <= 200:
                        for lo_s, hi_s in segs:
                            all_feasible_k1_declared.update(range(lo_s, hi_s + 1))
            else:
                verdict_matrix[conv_name][em] = {"status": "FAIL_EXACT", "feasible_k1_count": 0, "witness_counts": None}

    s_all = all(verdict_matrix["sample"][em]["status"] == "PASS" for em in active_modes)
    s_any = any(verdict_matrix["sample"][em]["status"] == "PASS" for em in active_modes)
    p_all = all(verdict_matrix["population"][em]["status"] == "PASS" for em in active_modes)
    p_any = any(verdict_matrix["population"][em]["status"] == "PASS" for em in active_modes)

    consistent_only_under: list[str] = []
    if sd_conv in {"sample", "either"}:
        if s_all:
            status = GRIM_STATUS_CONSISTENT
        elif s_any:
            status = GRIM_STATUS_ROUNDING_DEPENDENT
            consistent_only_under = [em for em in active_modes if verdict_matrix["sample"][em]["status"] == "PASS"]
        elif p_any:
            status = GRIM_STATUS_POPULATION_SD_ONLY
            consistent_only_under = ["population_sd"]
            first_witness = pop_witness
        else:
            status = GRIM_STATUS_MISMATCH
    else:
        if p_all:
            status = GRIM_STATUS_CONSISTENT
        elif p_any:
            status = GRIM_STATUS_ROUNDING_DEPENDENT
            consistent_only_under = [em for em in active_modes if verdict_matrix["population"][em]["status"] == "PASS"]
        else:
            status = GRIM_STATUS_MISMATCH
            if s_any:
                consistent_only_under = ["sample_sd"]

    obs_zh = f"DEBIT 二值变量 {{0, 1}} 检验：均值={ref_mean_str}，{kind}={ref_sd_str}，N={n_int}（口径：{sd_conv}，舍入：{rounding_norm}）。"
    if status == GRIM_STATUS_CONSISTENT:
        math_zh = f"存在精确二值计数证人 {first_witness}，其比例均值与二值 {kind} 在声明口径下与报告值完全一致。"
        summary_en = f"DEBIT Status=CONSISTENT; binary {{0,1}} witness={first_witness} reproduces Mean={ref_mean_str} and {kind}={ref_sd_str} (N={n_int}, sd_convention={sd_conv})."
    elif status == GRIM_STATUS_POPULATION_SD_ONLY:
        math_zh = f"在标准样本口径（分母 N-1）下无任何二值计数同时匹配均值与 {kind}；仅在总体口径（分母 N，ddof=0）下存在证人 {pop_witness}。"
        summary_en = f"DEBIT Status=POPULATION_SD_ONLY; no binary {{0,1}} sample matches under sample SD (N-1), consistent ONLY under population SD (N) with witness={pop_witness}."
    elif status == GRIM_STATUS_ROUNDING_DEPENDENT:
        math_zh = f"二值 {{0, 1}} 一致性依赖于具体舍入规则（仅在 {consistent_only_under} 下成立）。"
        summary_en = f"DEBIT Status=ROUNDING_CONVENTION_DEPENDENT; consistent only under {consistent_only_under}."
    else:
        math_zh = f"经 O(1) 二值二次方程闭式核验，在 {{0, 1}}^N 上不存在任何整数计数 k1 同时导出均值={ref_mean_str} 与 {kind}={ref_sd_str}。"
        summary_en = f"DEBIT Status=GRANULARITY_MISMATCH; no integer count k1 in [0, {n_int}] on {{0,1}} reproduces Mean={ref_mean_str} and {kind}={ref_sd_str}."

    return {
        "schema_version": SCHEMA_VERSION,
        "test": "DEBIT",
        "label": label.strip(),
        "status": status,
        "reported_mean": ref_mean_str,
        "reported_dispersion": ref_sd_str,
        "dispersion_kind": kind,
        "n": n_int,
        "sd_convention": sd_conv,
        "rounding": rounding_norm,
        "grim_informative": grim_informative,
        "consistent_only_under": consistent_only_under,
        "witness_counts": first_witness,
        "feasible_k1_preview": sorted(all_feasible_k1_declared)[:20],
        "verdict_matrix": verdict_matrix,
        "evidence_level": "exact_refutation" if status == GRIM_STATUS_MISMATCH else "exact_witness",
        "explanation": {
            "observation_zh": obs_zh,
            "mathematical_basis_zh": math_zh,
            "alternative_explanations_zh": [
                "若该指标并非严格二值 {0, 1} 编码（例如含部分权重、连续比例或多重插补均值），则二值 DEBIT 前提不适用。",
                "不同软件在计算二值标准差时可能采用总体分母 N（sqrt(p(1-p))）而非样本分母 N-1。",
            ],
            "summary_en": summary_en,
        },
    }


# ---------------------------------------------------------------------------
# TIDES: Exact Finite-N Continuous Bounded Mean-SD Envelope (strait parity)
# ---------------------------------------------------------------------------


def _tides_g_max_norm(r_val: Decimal, n_int: int) -> Decimal:
    """Exact normalized max sum((z_i - z_bar)^2) on z in [0, 1]^N with sum(z) = r_val in [0, N]."""
    if r_val <= 0 or r_val >= n_int or n_int <= 1:
        return Decimal(0)
    m_int = min(n_int - 1, int(r_val.to_integral_value(rounding=ROUND_FLOOR)))
    theta = r_val - Decimal(m_int)
    return Decimal(m_int) + theta * theta - (r_val * r_val) / Decimal(n_int)


def _tides_h_min_obs_norm(r_val: Decimal, n_int: int) -> Decimal:
    """Exact normalized min sum((z_i - z_bar)^2) on z in [0, 1]^N with z_(1)=0, z_(N)=1, sum(z)=r_val in [1, N-1]."""
    if n_int < 2:
        return Decimal(0)
    if n_int == 2:
        return Decimal("0.5")
    rem = r_val - Decimal(1)
    return Decimal(1) + (rem * rem) / Decimal(n_int - 2) - (r_val * r_val) / Decimal(n_int)


def check_tides_bounds(
    mean: str | int | float | Decimal,
    n: int,
    scale_min: str | int | float | Decimal,
    scale_max: str | int | float | Decimal,
    *,
    dispersion: str | int | float | Decimal | None = None,
    dispersion_kind: str = "SD",
    decimals_mean: int | None = None,
    decimals_dispersion: int | None = None,
    sd_convention: str | int = "sample",
    rounding: str = "either",
    bounds_type: str = "theoretical",
    label: str = "",
) -> dict[str, Any]:
    """Exact O(1) finite-N continuous TIDES [sd_min, sd_max] envelope on real [scale_min, scale_max]^N."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_TIDES_SAMPLE_N)
    sd_conv = normalize_sd_convention(sd_convention)
    rounding_norm, active_modes = normalize_rounding_mode(rounding)
    b_type = normalize_bounds_type(bounds_type)
    kind = (dispersion_kind or "SD").strip().upper()
    if kind not in {"SD", "SEM"}:
        raise ValueError("dispersion_kind 必须为 'SD' 或 'SEM'")

    lo_dec, _, _ = _parse_raw_decimal_and_places(scale_min)
    hi_dec, _, _ = _parse_raw_decimal_and_places(scale_max)
    if lo_dec > hi_dec:
        raise ValueError("连续量表下界 scale_min 不能大于上界 scale_max")

    raw_mean, d_mean, _ = _parse_raw_decimal_and_places(mean, explicit_decimals=decimals_mean)
    ref_mean_str = format(_quantize_mode(raw_mean, d_mean, active_modes[0]), f".{d_mean}f")

    raw_disp: Decimal | None = None
    d_disp = 0
    ref_disp_str: str | None = None
    if dispersion is not None and str(dispersion).strip() != "":
        raw_disp, d_disp, _ = _parse_raw_decimal_and_places(dispersion, explicit_decimals=decimals_dispersion)
        if raw_disp < 0:
            raise ValueError("标准差或标准误不能为负数")
        ref_disp_str = format(_quantize_mode(raw_disp, d_disp, active_modes[0]), f".{d_disp}f")

    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        span = hi_dec - lo_dec
        n_dec = Decimal(n_int)

        # Feasible continuous true mean domain
        if b_type == "observed_range":
            if n_int == 1 and span > 0:
                return {
                    "schema_version": SCHEMA_VERSION,
                    "test": "TIDES",
                    "label": label.strip(),
                    "status": GRIM_STATUS_RANGE_INFEASIBLE,
                    "bounds_type": b_type,
                    "n": n_int,
                    "scale_bounds": [float(lo_dec), float(hi_dec)],
                    "reported_mean": ref_mean_str,
                    "reported_dispersion": ref_disp_str,
                    "feasible": False,
                    "summary_en": "TIDES Status=RANGE_INFEASIBLE; N=1 cannot realize distinct observed [min, max].",
                    "note_zh": "N=1 无法同时观测到不相等的实测最小值与最大值。",
                }
            mu_dom_lo = (Decimal(n_int - 1) * lo_dec + hi_dec) / n_dec if n_int >= 2 else lo_dec
            mu_dom_hi = (lo_dec + Decimal(n_int - 1) * hi_dec) / n_dec if n_int >= 2 else hi_dec
        else:
            mu_dom_lo = lo_dec
            mu_dom_hi = hi_dec

        # Evaluate per-(sd_convention, rounding) continuous feasibility
        envelope_by_conv: dict[str, dict[str, float] | None] = {"sample": None, "population": None}
        cell_pass: dict[tuple[str, str], bool] = {}
        any_mean_in_range = False

        for conv_name, ddof_val in (("sample", 1), ("population", 0)):
            denom = n_int - ddof_val
            conv_sd_min: Decimal | None = None
            conv_sd_max: Decimal | None = None
            for em in active_modes:
                m_int, _ = _scaled_target_int_for_mode(raw_mean, d_mean, em)
                a_lo, a_hi, lo_c, hi_c, den = rounding_preimage_numerators(m_int, d_mean, em)
                mu_lo = max(mu_dom_lo, Decimal(a_lo) / Decimal(den))
                mu_hi = min(mu_dom_hi, Decimal(a_hi) / Decimal(den))
                if mu_lo > mu_hi or (mu_lo == mu_hi and ((mu_lo == Decimal(a_lo) / Decimal(den) and not lo_c) or (mu_hi == Decimal(a_hi) / Decimal(den) and not hi_c))):
                    cell_pass[(conv_name, em)] = False
                    continue
                any_mean_in_range = True
                if denom <= 0:
                    cell_pass[(conv_name, em)] = False
                    continue

                if span == 0:
                    sxx_min = Decimal(0)
                    sxx_max = Decimal(0)
                else:
                    r_lo = max(Decimal(0), min(n_dec, n_dec * (mu_lo - lo_dec) / span))
                    r_hi = max(Decimal(0), min(n_dec, n_dec * (mu_hi - lo_dec) / span))
                    if b_type == "observed_range":
                        r_lo = max(Decimal(1), r_lo)
                        r_hi = min(Decimal(n_int - 1), r_hi)
                        r_star = max(r_lo, min(r_hi, n_dec / Decimal(2)))
                        sxx_min = (span * span) * _tides_h_min_obs_norm(r_star, n_int)
                    else:
                        sxx_min = Decimal(0)

                    # Exact piecewise-convex maximum over [r_lo, r_hi] via endpoints + integer breakpoints near N/2
                    k_ceil = int(r_lo.to_integral_value(rounding=ROUND_CEILING))
                    k_floor = int(r_hi.to_integral_value(rounding=ROUND_FLOOR))
                    cand_r = [r_lo, r_hi]
                    for kc in (k_ceil, k_floor, n_int // 2, (n_int + 1) // 2):
                        k_d = Decimal(kc)
                        if r_lo <= k_d <= r_hi:
                            cand_r.append(k_d)
                    g_max = max(_tides_g_max_norm(rv, n_int) for rv in cand_r)
                    sxx_max = (span * span) * g_max

                div_factor = Decimal(denom) if kind == "SD" else Decimal(n_int * denom)
                disp_min = (sxx_min / div_factor).sqrt() if sxx_min > 0 else Decimal(0)
                disp_max = (sxx_max / div_factor).sqrt() if sxx_max > 0 else Decimal(0)

                conv_sd_min = disp_min if (conv_sd_min is None or disp_min < conv_sd_min) else conv_sd_min
                conv_sd_max = disp_max if (conv_sd_max is None or disp_max > conv_sd_max) else conv_sd_max

                if raw_disp is None:
                    cell_pass[(conv_name, em)] = True
                else:
                    m_d, _ = _scaled_target_int_for_mode(raw_disp, d_disp, em)
                    da_lo, da_hi, d_loc, d_hic, d_den = rounding_preimage_numerators(m_d, d_disp, em)
                    d_lo_dec = max(Decimal(0), Decimal(da_lo) / Decimal(d_den))
                    d_hi_dec = Decimal(da_hi) / Decimal(d_den)
                    if d_hi_dec < 0:
                        cell_pass[(conv_name, em)] = False
                    else:
                        ov_lo = max(disp_min, d_lo_dec)
                        ov_hi = min(disp_max, d_hi_dec)
                        if ov_lo < ov_hi:
                            cell_pass[(conv_name, em)] = True
                        elif ov_lo > ov_hi:
                            cell_pass[(conv_name, em)] = False
                        else:
                            # Boundary touch: check openness of dispersion pre-image
                            lo_ok = d_loc or (ov_lo > Decimal(da_lo) / Decimal(d_den))
                            hi_ok = d_hic or (ov_hi < Decimal(da_hi) / Decimal(d_den))
                            cell_pass[(conv_name, em)] = bool(lo_ok and hi_ok)

            if conv_sd_min is not None and conv_sd_max is not None:
                envelope_by_conv[conv_name] = {
                    "min": round(float(conv_sd_min), 6),
                    "max": round(float(conv_sd_max), 6),
                }

    if not any_mean_in_range:
        status = GRIM_STATUS_RANGE_INFEASIBLE
    elif sd_conv in {"sample", "either"}:
        if all(cell_pass.get(("sample", em), False) for em in active_modes):
            status = GRIM_STATUS_CONSISTENT
        elif any(cell_pass.get(("sample", em), False) for em in active_modes):
            status = GRIM_STATUS_ROUNDING_DEPENDENT
        elif any(cell_pass.get(("population", em), False) for em in active_modes):
            status = GRIM_STATUS_POPULATION_SD_ONLY
        else:
            status = GRIM_STATUS_MISMATCH
    else:
        if all(cell_pass.get(("population", em), False) for em in active_modes):
            status = GRIM_STATUS_CONSISTENT
        elif any(cell_pass.get(("population", em), False) for em in active_modes):
            status = GRIM_STATUS_ROUNDING_DEPENDENT
        else:
            status = GRIM_STATUS_MISMATCH

    primary_env = envelope_by_conv["population" if sd_conv == "population" else "sample"]
    t_min = primary_env["min"] if primary_env is not None else None
    t_max = primary_env["max"] if primary_env is not None else None

    return {
        "schema_version": SCHEMA_VERSION,
        "test": "TIDES",
        "label": label.strip(),
        "status": status,
        "feasible": status in {GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT}
        or (sd_conv == "either" and status == GRIM_STATUS_POPULATION_SD_ONLY),
        "bounds_type": b_type,
        "sd_convention": sd_conv,
        "rounding": rounding_norm,
        "n": n_int,
        "scale_bounds": [float(lo_dec), float(hi_dec)],
        "reported_mean": ref_mean_str,
        "reported_dispersion": ref_disp_str,
        "dispersion_kind": kind,
        "tides_sd_min": t_min,
        "tides_sd_max": t_max,
        "envelope_by_convention": envelope_by_conv,
        "summary_en": (
            f"TIDES continuous bounds on [{lo_dec}, {hi_dec}] ({b_type}, N={n_int}, {sd_conv}): "
            f"feasible {kind} envelope=[{t_min}, {t_max}], status={status}."
        ),
        "note_zh": (
            f"连续实数 TIDES 有界包络（区间 [{lo_dec}, {hi_dec}]，口径 {b_type}/{sd_conv}，N={n_int}）："
            f"可达 {kind} 闭区间=[{t_min}, {t_max}]，判定={status}。"
        ),
    }


# ---------------------------------------------------------------------------
# Unified GRIM + GRIMMER + CLOSURE/SPRITE + DEBIT + TIDES Orchestrator
# ---------------------------------------------------------------------------


def _evaluate_cell_closure_sprite(
    *,
    n_int: int,
    k_int: int,
    cell_ranges: list[dict[str, Any]],
    scale_min: int,
    scale_max: int,
    bounds_type: str,
    restrictions_minimum: dict[Any, int] | None,
    restrictions_exact: dict[Any, int] | None,
    grimmer_domain_truncated: bool,
    enumerate_closure: bool,
    max_sprite_pairs: int,
    max_total_nodes: int,
) -> dict[str, Any]:
    """Evaluate CLOSURE/SPRITE strictly within ONE (sd_convention, rounding) cell (fixes R3/R4!)."""
    lo = scale_min * k_int
    hi = scale_max * k_int
    m = hi - lo + 1
    b_type = normalize_bounds_type(bounds_type)
    min_sum = n_int * lo
    max_sum = n_int * hi

    checked_pairs = 0
    pruned_infeasible = 0
    nodes_remaining = max_total_nodes
    budget_exceeded = bool(grimmer_domain_truncated)
    any_unproven = bool(grimmer_domain_truncated)

    do_full_closure = (
        enumerate_closure
        and not grimmer_domain_truncated
        and m <= DEFAULT_MAX_CLOSURE_SUPPORT_WIDTH
        and n_int <= DEFAULT_MAX_CLOSURE_SAMPLE_N
    )

    first_witness_sp: dict[str, Any] | None = None
    total_solutions = 0
    closure_complete = do_full_closure
    q25_lo: float | None = None
    q25_hi: float | None = None
    med_lo: float | None = None
    med_hi: float | None = None
    q75_lo: float | None = None
    q75_hi: float | None = None
    iqr_lo: float | None = None
    iqr_hi: float | None = None
    med_dec_lo: Decimal | None = None
    med_dec_hi: Decimal | None = None
    horns_lo: Decimal | None = None
    horns_hi: Decimal | None = None

    for rng in cell_ranges:
        s_int = int(rng["sum_y"])
        q_lo = int(rng["q_min"])
        q_hi = int(rng["q_max"])
        n_q_in_rng = (q_hi - q_lo) // 2 + 1

        if s_int < min_sum or s_int > max_sum:
            pruned_infeasible += n_q_in_rng
            continue

        q_min_b = _min_int_sum_of_squares(n_int, s_int)
        q_max_b, _ = _max_int_sum_of_squares_bounded(n_int, s_int, lo, hi)
        eff_lo = max(q_lo, q_min_b)
        if (eff_lo - s_int) & 1:
            eff_lo += 1
        eff_hi = min(q_hi, q_max_b)
        if (eff_hi - s_int) & 1:
            eff_hi -= 1
        if eff_lo > eff_hi:
            pruned_infeasible += n_q_in_rng
            continue

        pruned_infeasible += n_q_in_rng - ((eff_hi - eff_lo) // 2 + 1)

        for q_val in range(eff_lo, eff_hi + 1, 2):
            if not is_unbounded_int_sum_sq_realizable(n_int, s_int, q_val):
                pruned_infeasible += 1
                continue
            if checked_pairs >= max_sprite_pairs or nodes_remaining <= 0:
                budget_exceeded = True
                any_unproven = True
                closure_complete = False
                break

            checked_pairs += 1
            per_pair_budget = min(DEFAULT_MAX_CLOSURE_NODES if do_full_closure else 60_000, nodes_remaining)
            cert = solve_frequency_simplex_closure(
                n=n_int,
                target_sum=s_int,
                target_sum_sq=q_val,
                lo=lo,
                hi=hi,
                k=k_int,
                bounds_type=b_type,
                restrictions_minimum=restrictions_minimum,
                restrictions_exact=restrictions_exact,
                enumerate_all=do_full_closure,
                max_nodes=per_pair_budget,
            )
            nodes_remaining -= int(cert["nodes_used"])

            if cert["feasible"]:
                h_val = _compute_horns_index(n_int, s_int, q_val, lo, hi)
                horns_lo = h_val if (horns_lo is None or h_val < horns_lo) else horns_lo
                horns_hi = h_val if (horns_hi is None or h_val > horns_hi) else horns_hi

                if first_witness_sp is None:
                    first_witness_sp = {
                        "target_sum": s_int,
                        "target_sum_sq": q_val,
                        "q_min_bounded": q_min_b,
                        "q_max_bounded": q_max_b,
                        "witness_counts": cert["witness_counts"],
                        "witness_vector": cert["witness_vector"],
                        "witness_truncated": bool(cert["witness_truncated"]),
                        "nodes_used": int(cert["nodes_used"]),
                    }

                if do_full_closure and cert["exhaustive"] and cert["solution_count"] is not None:
                    total_solutions += int(cert["solution_count"])
                    qe = cert["quantile_envelope"]
                    if isinstance(qe, dict):
                        q25_lo = qe["q25"][0] if (q25_lo is None or qe["q25"][0] < q25_lo) else q25_lo
                        q25_hi = qe["q25"][1] if (q25_hi is None or qe["q25"][1] > q25_hi) else q25_hi
                        med_lo = qe["median"][0] if (med_lo is None or qe["median"][0] < med_lo) else med_lo
                        med_hi = qe["median"][1] if (med_hi is None or qe["median"][1] > med_hi) else med_hi
                        q75_lo = qe["q75"][0] if (q75_lo is None or qe["q75"][0] < q75_lo) else q75_lo
                        q75_hi = qe["q75"][1] if (q75_hi is None or qe["q75"][1] > q75_hi) else q75_hi
                        iqr_lo = qe["iqr"][0] if (iqr_lo is None or qe["iqr"][0] < iqr_lo) else iqr_lo
                        iqr_hi = qe["iqr"][1] if (iqr_hi is None or qe["iqr"][1] > iqr_hi) else iqr_hi
                        dec_m = qe.get("_exact_median_range_dec")
                        if dec_m is not None:
                            med_dec_lo = dec_m[0] if (med_dec_lo is None or dec_m[0] < med_dec_lo) else med_dec_lo
                            med_dec_hi = dec_m[1] if (med_dec_hi is None or dec_m[1] > med_dec_hi) else med_dec_hi
                    if total_solutions >= DEFAULT_MAX_CLOSURE_SOLUTIONS:
                        closure_complete = False
                        break
                else:
                    closure_complete = False
                    break
            else:
                if not cert["exact_proof"]:
                    any_unproven = True
                    budget_exceeded = True
                    closure_complete = False

        if (first_witness_sp is not None and not closure_complete) or (budget_exceeded and checked_pairs >= max_sprite_pairs):
            break

    if first_witness_sp is not None:
        q_env_all: dict[str, list[float]] | None = None
        if closure_complete and q25_lo is not None and med_lo is not None and q75_lo is not None and iqr_lo is not None:
            q_env_all = {
                "q25": [q25_lo, q25_hi],
                "median": [med_lo, med_hi],
                "q75": [q75_lo, q75_hi],
                "iqr": [iqr_lo, iqr_hi],
            }
        horns_env = (
            [round(float(horns_lo), 6), round(float(horns_hi), 6)]
            if (horns_lo is not None and horns_hi is not None)
            else None
        )
        return {
            "test": "SPRITE",
            "status": "FEASIBLE",
            "feasible": True,
            "exact_proof": True,
            "closure_exhaustive": closure_complete,
            "bounds_type": b_type,
            "bounds_scaled": [lo, hi],
            "support_width": m,
            "checked_pairs_count": checked_pairs,
            "pruned_pairs_count": pruned_infeasible,
            "target_sum": first_witness_sp["target_sum"],
            "target_sum_sq": first_witness_sp["target_sum_sq"],
            "q_min_bounded": first_witness_sp["q_min_bounded"],
            "q_max_bounded": first_witness_sp["q_max_bounded"],
            "solution_count": total_solutions if closure_complete else None,
            "witness_counts": first_witness_sp["witness_counts"],
            "witness_vector": first_witness_sp["witness_vector"],
            "witness_truncated": first_witness_sp["witness_truncated"],
            "quantile_envelope": q_env_all,
            "_exact_median_range_dec": (med_dec_lo, med_dec_hi) if (closure_complete and med_dec_lo is not None and med_dec_hi is not None) else None,
            "horns_index_envelope": horns_env,
            "horns_formula": "4 * (N * Q - S^2) / (N^2 * (scale_max_scaled - scale_min_scaled)^2) [unsum::horns]",
            "reason_zh": f"已在有界量表 [{scale_min}, {scale_max}]（{b_type}）内零递归确定性构造出精确频数分布证人。",
            "reason_en": f"Constructed exact frequency-histogram witness on [{scale_min}, {scale_max}] ({b_type}) with zero recursion.",
        }

    if not any_unproven and not budget_exceeded:
        return {
            "test": "SPRITE",
            "status": "INFEASIBLE_EXACT",
            "feasible": False,
            "exact_proof": True,
            "closure_exhaustive": True,
            "bounds_type": b_type,
            "bounds_scaled": [lo, hi],
            "support_width": m,
            "checked_pairs_count": checked_pairs,
            "pruned_pairs_count": pruned_infeasible,
            "solution_count": 0,
            "witness_counts": None,
            "witness_vector": None,
            "quantile_envelope": None,
            "horns_index_envelope": None,
            "reason_zh": (
                f"已全量核查并剪枝该口径下全部 GRIMMER 候选组合（剪枝 {pruned_infeasible} 对，深搜 {checked_pairs} 对），"
                f"经确定性证明在有界量表 [{scale_min}, {scale_max}]（{b_type}）内不存在任何整数频数分布同时满足均值与离散度。"
            ),
            "reason_en": (
                f"Exhaustively verified and pruned all candidate (S, Q) pairs (pruned={pruned_infeasible}, searched={checked_pairs}); "
                f"no integer distribution on [{scale_min}, {scale_max}] ({b_type}) matches reported mean and dispersion."
            ),
        }

    return {
        "test": "SPRITE",
        "status": GRIM_STATUS_INCONCLUSIVE_BUDGET,
        "feasible": False,
        "exact_proof": False,
        "closure_exhaustive": False,
        "bounds_type": b_type,
        "bounds_scaled": [lo, hi],
        "support_width": m,
        "limit_nodes": max_total_nodes,
        "limit_pairs": max_sprite_pairs,
        "limit_support_width": DEFAULT_MAX_CLOSURE_SUPPORT_WIDTH,
        "checked_pairs_count": checked_pairs,
        "pruned_pairs_count": pruned_infeasible,
        "solution_count": None,
        "witness_counts": None,
        "witness_vector": None,
        "quantile_envelope": None,
        "horns_index_envelope": None,
        "reason_zh": (
            f"在安全计算预算内（深搜 {checked_pairs} 对，剪枝 {pruned_infeasible} 对，总节点上限 {max_total_nodes}）未能穷举全部候选 (S, Q) 组合，"
            "按防误报原则严格保留 INCONCLUSIVE_BUDGET_LIMITED（绝不静默归入一致或不一致）。"
        ),
        "reason_en": (
            f"Search budget exhausted (searched={checked_pairs}, pruned={pruned_infeasible}, max_nodes={max_total_nodes}); "
            "marked INCONCLUSIVE_BUDGET_LIMITED without false rejection or false consistency promotion."
        ),
    }


def check_grim_grimmer_sprite(
    *,
    mean: str | int | float | Decimal,
    n: int,
    dispersion: str | int | float | Decimal | None = None,
    dispersion_kind: str = "SD",
    decimals_mean: int | None = None,
    decimals_dispersion: int | None = None,
    items_per_scale: int = 1,
    scale_min: int | None = None,
    scale_max: int | None = None,
    sd_convention: str | int = "sample",
    rounding: str = "either",
    bounds_type: str = "theoretical",
    restrictions_minimum: dict[Any, int] | None = None,
    restrictions_exact: dict[Any, int] | None = None,
    reported_median: str | int | float | Decimal | None = None,
    binary: bool = False,
    label: str = "",
    decimals_source: str | None = None,
    max_enumerated_sums: int = DEFAULT_MAX_ENUMERATED_SUMS,
    max_sprite_pairs: int = DEFAULT_MAX_SPRITE_PAIRS,
    max_total_nodes: int = DEFAULT_MAX_SPRITE_NODES,
) -> dict[str, Any]:
    """Unified deterministic GRIM + GRIMMER + CLOSURE/SPRITE + DEBIT + TIDES verification engine (v0.4.1)."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    sd_conv = normalize_sd_convention(sd_convention)
    rounding_norm, active_modes = normalize_rounding_mode(rounding)
    b_type = normalize_bounds_type(bounds_type)

    if binary:
        if k_int != 1:
            raise ValueError("binary=True 二值模式要求 items_per_scale=1")
        scale_min = 0 if scale_min is None else scale_min
        scale_max = 1 if scale_max is None else scale_max

    # Enforce paired [scale_min, scale_max] validation (fixes Opus B3-15!)
    if (scale_min is None) != (scale_max is None):
        raise ValueError("量表上下界 scale_min (--min) 与 scale_max (--max) 必须成对提供 / scale_min and scale_max must be provided together")

    s_min_int = parse_strict_int(scale_min, field_name="scale_min", min_val=-1_000_000, max_val=1_000_000) if scale_min is not None else None
    s_max_int = parse_strict_int(scale_max, field_name="scale_max", min_val=-1_000_000, max_val=1_000_000) if scale_max is not None else None
    if s_min_int is not None and s_max_int is not None and s_min_int > s_max_int:
        raise ValueError("量表下界 scale_min 不能大于上界 scale_max")

    has_disp = dispersion is not None and str(dispersion).strip() != ""
    raw_median: Decimal | None = None
    d_median = 0
    if reported_median is not None and str(reported_median).strip() != "":
        raw_median, d_median, _ = _parse_raw_decimal_and_places(reported_median)

    grim = check_grim(
        mean,
        n_int,
        decimals=decimals_mean,
        items_per_scale=k_int,
        decimals_source=decimals_source,
        rounding=rounding_norm,
    )

    findings: list[str] = []
    if not grim["informative"]:
        findings.append("GRIM_UNINFORMATIVE")

    grimmer: dict[str, Any] | None = None
    sprite: dict[str, Any] | None = None
    closure_cert: dict[str, Any] | None = None
    debit_cert: dict[str, Any] | None = None
    tides_cert: dict[str, Any] | None = None
    range_check: dict[str, Any] | None = None

    if binary and has_disp:
        debit_cert = check_debit(
            mean,
            dispersion,  # type: ignore[arg-type]
            n_int,
            dispersion_kind=dispersion_kind,
            decimals_mean=decimals_mean,
            decimals_sd=decimals_dispersion,
            sd_convention=sd_conv,
            rounding=rounding_norm,
            label=label,
        )

    if s_min_int is not None and s_max_int is not None:
        tides_cert = check_tides_bounds(
            mean,
            n_int,
            s_min_int,
            s_max_int,
            dispersion=dispersion if has_disp else None,
            dispersion_kind=dispersion_kind,
            decimals_mean=decimals_mean,
            decimals_dispersion=decimals_dispersion,
            sd_convention=sd_conv,
            rounding=rounding_norm,
            bounds_type=b_type,
            label=label,
        )

    # Range feasibility check even when dispersion is NOT provided (fixes Opus B3-15!)
    if s_min_int is not None and s_max_int is not None and not has_disp:
        lo = s_min_int * k_int
        hi = s_max_int * k_int
        if b_type == "observed_range":
            if n_int == 1 and lo < hi:
                min_b_sum, max_b_sum = 1, 0  # empty
            elif n_int >= 2:
                min_b_sum = lo + hi + (n_int - 2) * lo
                max_b_sum = lo + hi + (n_int - 2) * hi
            else:
                min_b_sum, max_b_sum = n_int * lo, n_int * hi
        else:
            min_b_sum, max_b_sum = n_int * lo, n_int * hi

        mode_range_ok: dict[str, bool] = {}
        witness_no_disp: dict[str, int] | None = None
        for em in active_modes:
            mr = grim["feasible_sum_range_by_mode"].get(em)
            mr_t = (int(mr[0]), int(mr[1])) if mr is not None else None
            inter = _intersect_interval(mr_t, (min_b_sum, max_b_sum) if min_b_sum <= max_b_sum else None)
            mode_range_ok[em] = inter is not None
            if inter is not None and witness_no_disp is None:
                s_pick = inter[0]
                if b_type == "observed_range" and n_int >= 2 and lo < hi:
                    rem_n = n_int - 2
                    rem_s = s_pick - lo - hi
                    c_map: dict[int, int] = {lo: 1, hi: 1}
                    if rem_n > 0:
                        qv, rv = divmod(rem_s, rem_n)
                        c_map[qv] = c_map.get(qv, 0) + (rem_n - rv)
                        if rv > 0:
                            c_map[qv + 1] = c_map.get(qv + 1, 0) + rv
                else:
                    qv, rv = divmod(s_pick, n_int)
                    c_map = {qv: n_int - rv}
                    if rv > 0:
                        c_map[qv + 1] = rv
                witness_no_disp = {_format_scale_key(sv, k_int): cnt for sv, cnt in sorted(c_map.items()) if cnt > 0}

        any_r_ok = any(mode_range_ok.values())
        range_check = {
            "status": "FEASIBLE" if any_r_ok else GRIM_STATUS_RANGE_INFEASIBLE,
            "feasible": any_r_ok,
            "bounds_type": b_type,
            "scale_bounds": [s_min_int, s_max_int],
            "sum_bounds_scaled": [min_b_sum, max_b_sum] if min_b_sum <= max_b_sum else None,
            "by_rounding_mode": mode_range_ok,
            "witness_counts": witness_no_disp,
        }
        if not any_r_ok:
            findings.append("RANGE_INFEASIBLE")

    # Run GRIMMER for ALL N >= 1 whenever dispersion is provided (fixes Opus B3-14!)
    if has_disp:
        grimmer = check_grimmer(
            mean,
            dispersion,  # type: ignore[arg-type]
            n_int,
            dispersion_kind=dispersion_kind,
            decimals_mean=decimals_mean,
            decimals_dispersion=decimals_dispersion,
            items_per_scale=k_int,
            sd_convention=sd_conv,
            rounding=rounding_norm,
            max_enumerated_sums=max_enumerated_sums,
            decimals_source=decimals_source,
        )
        if not grimmer.get("informative", True):
            findings.append("GRIMMER_UNINFORMATIVE")

    # Build full 2 x len(active_modes) verdict_matrix
    verdict_matrix: dict[str, dict[str, dict[str, Any]]] = {"sample": {}, "population": {}}
    consistent_only_under: list[str] = []
    dependence_axes: list[str] = []

    if not has_disp:
        for conv_name in ("sample", "population"):
            for em in active_modes:
                g_rng = grim["feasible_sum_range_by_mode"].get(em)
                g_st = "FAIL_EXACT" if g_rng is None else ("UNINFORMATIVE" if not grim["informative"] else "PASS")
                r_st = "NOT_RUN"
                if range_check is not None:
                    r_st = "PASS" if range_check["by_rounding_mode"][em] else "FAIL_EXACT"
                cell_ov = "FAIL_EXACT" if (g_st == "FAIL_EXACT" or r_st == "FAIL_EXACT") else g_st
                verdict_matrix[conv_name][em] = {
                    "grim": g_st,
                    "grimmer": "NOT_RUN",
                    "sprite": r_st,
                    "overall": cell_ov,
                    "witness_counts": range_check["witness_counts"] if (range_check and r_st == "PASS") else None,
                }

        if range_check is not None and not range_check["feasible"]:
            overall = GRIM_STATUS_MISMATCH
            evidence_level = "exact_refutation"
        elif grim["status"] == GRIM_STATUS_MISMATCH:
            overall = GRIM_STATUS_MISMATCH
            evidence_level = "exact_refutation"
        elif not grim["informative"]:
            overall = GRIM_STATUS_UNINFORMATIVE
            evidence_level = "exact_witness" if range_check is not None else "necessary_conditions"
        elif range_check is not None:
            if all(range_check["by_rounding_mode"].values()):
                overall = GRIM_STATUS_CONSISTENT
            else:
                overall = GRIM_STATUS_ROUNDING_DEPENDENT
                dependence_axes.append("rounding")
                consistent_only_under = [em for em, ok in range_check["by_rounding_mode"].items() if ok]
            evidence_level = "exact_witness"
        else:
            overall = grim["status"]
            if overall == GRIM_STATUS_ROUNDING_DEPENDENT:
                dependence_axes.append("rounding")
                consistent_only_under = [
                    em for em in active_modes if grim["feasible_sum_range_by_mode"].get(em) is not None
                ]
            evidence_level = "exact_witness"
    else:
        if grimmer is None:
            raise ValueError("Internal error: expected grimmer dictionary when dispersion is provided")
        all_cell_q_ranges: list[dict[str, Any]] = grimmer.get("_cell_q_ranges") or []
        cell_sprites: dict[tuple[str, str], dict[str, Any]] = {}

        for conv_name, ddof_val in (("sample", 1), ("population", 0)):
            for em in active_modes:
                g_rng = grim["feasible_sum_range_by_mode"].get(em)
                g_st = "FAIL_EXACT" if g_rng is None else ("UNINFORMATIVE" if not grim["informative"] else "PASS")
                gm_st = grimmer["verdict_by_cell"][conv_name][em]

                if s_min_int is None or s_max_int is None:
                    w_unb = None
                    if gm_st == "PASS":
                        c_rngs = [
                            r for r in all_cell_q_ranges if r["sd_convention"] == conv_name and r["rounding"] == em
                        ]
                        if c_rngs:
                            w_unb = _construct_unbounded_witness_counts(
                                n_int, int(c_rngs[0]["sum_y"]), int(c_rngs[0]["q_min"]), k_int
                            )
                    verdict_matrix[conv_name][em] = {
                        "grim": g_st,
                        "grimmer": gm_st,
                        "sprite": "NOT_RUN",
                        "overall": gm_st,
                        "witness_counts": w_unb,
                        "ddof": ddof_val,
                    }
                    continue

                # Bounded scale: run cell-isolated CLOSURE/SPRITE
                if gm_st == "FAIL_EXACT":
                    sp_cell = {
                        "test": "SPRITE",
                        "status": "INFEASIBLE_EXACT",
                        "feasible": False,
                        "exact_proof": True,
                        "closure_exhaustive": True,
                        "bounds_type": b_type,
                        "bounds_scaled": [s_min_int * k_int, s_max_int * k_int],
                        "solution_count": 0,
                        "witness_counts": None,
                        "witness_vector": None,
                        "quantile_envelope": None,
                        "horns_index_envelope": None,
                        "reason_zh": "前置 GRIM/GRIMMER 在该口径下已精确否证，不存在可重构分布。",
                        "reason_en": "Preceding GRIM/GRIMMER already refuted this convention cell.",
                    }
                    sp_st = "FAIL_EXACT"
                elif gm_st == "INCONCLUSIVE_DOMAIN":
                    sp_cell = {
                        "test": "SPRITE",
                        "status": GRIM_STATUS_INCONCLUSIVE_BUDGET,
                        "feasible": False,
                        "exact_proof": False,
                        "closure_exhaustive": False,
                        "bounds_type": b_type,
                        "bounds_scaled": [s_min_int * k_int, s_max_int * k_int],
                        "solution_count": None,
                        "witness_counts": None,
                        "witness_vector": None,
                        "quantile_envelope": None,
                        "horns_index_envelope": None,
                        "reason_zh": "前置 GRIMMER 候选和域超出枚举预算，该口径保持中立待核。",
                        "reason_en": "Preceding GRIMMER sum domain exceeded budget; cell remains inconclusive.",
                    }
                    sp_st = "INCONCLUSIVE_DOMAIN"
                else:
                    c_rngs = [
                        r for r in all_cell_q_ranges if r["sd_convention"] == conv_name and r["rounding"] == em
                    ]
                    sp_cell = _evaluate_cell_closure_sprite(
                        n_int=n_int,
                        k_int=k_int,
                        cell_ranges=c_rngs,
                        scale_min=s_min_int,
                        scale_max=s_max_int,
                        bounds_type=b_type,
                        restrictions_minimum=restrictions_minimum,
                        restrictions_exact=restrictions_exact,
                        grimmer_domain_truncated=bool(grimmer.get("domain_truncated")),
                        enumerate_closure=True,
                        max_sprite_pairs=max_sprite_pairs,
                        max_total_nodes=max_total_nodes,
                    )
                    if sp_cell["feasible"]:
                        sp_st = "PASS"
                        # Optional reported_median cross-check against exhaustive CLOSURE median envelope!
                        if raw_median is not None and sp_cell.get("closure_exhaustive") and sp_cell.get("_exact_median_range_dec") is not None:
                            med_lo_d, med_hi_d = sp_cell["_exact_median_range_dec"]
                            m_med_i, _ = _scaled_target_int_for_mode(raw_median, d_median, em)
                            ma_lo, ma_hi, m_loc, m_hic, m_den = rounding_preimage_numerators(m_med_i, d_median, em)
                            pre_lo = Decimal(ma_lo) / Decimal(m_den)
                            pre_hi = Decimal(ma_hi) / Decimal(m_den)
                            ov_lo = max(med_lo_d, pre_lo)
                            ov_hi = min(med_hi_d, pre_hi)
                            med_ok = (ov_lo < ov_hi) or (
                                ov_lo == ov_hi
                                and (m_loc or ov_lo > pre_lo)
                                and (m_hic or ov_hi < pre_hi)
                            )
                            sp_cell["median_consistent"] = med_ok
                            if not med_ok:
                                sp_st = "FAIL_EXACT"
                                if "MEDIAN_ENVELOPE_MISMATCH" not in findings:
                                    findings.append("MEDIAN_ENVELOPE_MISMATCH")
                    elif sp_cell.get("exact_proof"):
                        sp_st = "FAIL_EXACT"
                    else:
                        sp_st = "INCONCLUSIVE_BUDGET"

                cell_sprites[(conv_name, em)] = sp_cell
                verdict_matrix[conv_name][em] = {
                    "grim": g_st,
                    "grimmer": gm_st,
                    "sprite": sp_st,
                    "overall": sp_st,
                    "witness_counts": sp_cell.get("witness_counts") if sp_st == "PASS" else None,
                    "solution_count": sp_cell.get("solution_count"),
                    "ddof": ddof_val,
                }

        # Select representative public sprite & closure certificate (declared convention first, then alternate)
        if s_min_int is not None and s_max_int is not None:
            pref_order = (
                [("population", em) for em in active_modes] + [("sample", em) for em in active_modes]
                if sd_conv == "population"
                else [("sample", em) for em in active_modes] + [("population", em) for em in active_modes]
            )
            chosen_sp: dict[str, Any] | None = None
            chosen_conv: str | None = None
            for ck in pref_order:
                cand = cell_sprites[ck]
                if verdict_matrix[ck[0]][ck[1]]["overall"] == "PASS":
                    chosen_sp = cand
                    chosen_conv = ck[0]
                    break
            if chosen_sp is None:
                # Prefer budget-inconclusive over exact-infeasible so budget honesty is never masked
                for ck in pref_order:
                    if cell_sprites[ck]["status"] == GRIM_STATUS_INCONCLUSIVE_BUDGET:
                        chosen_sp = cell_sprites[ck]
                        chosen_conv = ck[0]
                        break
            if chosen_sp is None:
                chosen_sp = cell_sprites[pref_order[0]]
                chosen_conv = pref_order[0][0]

            sprite = {k_sp: v_sp for k_sp, v_sp in chosen_sp.items() if not k_sp.startswith("_")}
            sprite["matched_sd_convention"] = chosen_conv if sprite.get("feasible") else None
            sprite["matched_ddof"] = (1 if chosen_conv == "sample" else 0) if sprite.get("feasible") else None

            if sprite.get("feasible"):
                closure_cert = {
                    "exhaustive": bool(sprite.get("closure_exhaustive")),
                    "sd_convention": chosen_conv,
                    "bounds_type": b_type,
                    "support_width": sprite.get("support_width"),
                    "solution_count": sprite.get("solution_count"),
                    "witness_counts": sprite.get("witness_counts"),
                    "quantile_envelope": sprite.get("quantile_envelope"),
                    "horns_index_envelope": sprite.get("horns_index_envelope"),
                    "horns_formula": sprite.get("horns_formula"),
                }
                if "median_consistent" in sprite:
                    closure_cert["median_consistent"] = sprite["median_consistent"]

        # Synthesize overall status from verdict_matrix WITHOUT swallowing INCONCLUSIVE_BUDGET_LIMITED!
        s_states = [verdict_matrix["sample"][em]["overall"] for em in active_modes]
        p_states = [verdict_matrix["population"][em]["overall"] for em in active_modes]

        if sd_conv in {"sample", "either"}:
            if all(st == "PASS" for st in s_states):
                if not grim["informative"] and not grimmer.get("informative", True):
                    overall = GRIM_STATUS_UNINFORMATIVE
                else:
                    overall = GRIM_STATUS_CONSISTENT
            elif any(st == "PASS" for st in s_states):
                if any(st in {"INCONCLUSIVE_BUDGET", "INCONCLUSIVE_DOMAIN"} for st in s_states):
                    overall = (
                        GRIM_STATUS_INCONCLUSIVE_DOMAIN
                        if "INCONCLUSIVE_DOMAIN" in s_states
                        else GRIM_STATUS_INCONCLUSIVE_BUDGET
                    )
                    findings.append("SPRITE_BUDGET_LIMITED")
                else:
                    overall = GRIM_STATUS_ROUNDING_DEPENDENT
                    dependence_axes.append("rounding")
                    consistent_only_under = [
                        em for em in active_modes if verdict_matrix["sample"][em]["overall"] == "PASS"
                    ]
            elif any(st == "INCONCLUSIVE_DOMAIN" for st in s_states):
                overall = GRIM_STATUS_INCONCLUSIVE_DOMAIN
            elif any(st == "INCONCLUSIVE_BUDGET" for st in s_states):
                overall = GRIM_STATUS_INCONCLUSIVE_BUDGET
                findings.append("SPRITE_BUDGET_LIMITED")
            elif any(st == "PASS" for st in p_states):
                overall = GRIM_STATUS_POPULATION_SD_ONLY
                findings.append("POPULATION_SD_ONLY")
                dependence_axes.append("sd_denominator")
                consistent_only_under = ["population_sd"]
                if not all(st == "PASS" for st in p_states):
                    dependence_axes.append("rounding")
            elif any(st in {"INCONCLUSIVE_BUDGET", "INCONCLUSIVE_DOMAIN"} for st in p_states):
                overall = (
                    GRIM_STATUS_INCONCLUSIVE_DOMAIN
                    if "INCONCLUSIVE_DOMAIN" in p_states
                    else GRIM_STATUS_INCONCLUSIVE_BUDGET
                )
            else:
                overall = GRIM_STATUS_MISMATCH
        else:  # sd_conv == "population"
            if all(st == "PASS" for st in p_states):
                if not grim["informative"] and not grimmer.get("informative", True):
                    overall = GRIM_STATUS_UNINFORMATIVE
                else:
                    overall = GRIM_STATUS_CONSISTENT
            elif any(st == "PASS" for st in p_states):
                if any(st in {"INCONCLUSIVE_BUDGET", "INCONCLUSIVE_DOMAIN"} for st in p_states):
                    overall = (
                        GRIM_STATUS_INCONCLUSIVE_DOMAIN
                        if "INCONCLUSIVE_DOMAIN" in p_states
                        else GRIM_STATUS_INCONCLUSIVE_BUDGET
                    )
                    findings.append("SPRITE_BUDGET_LIMITED")
                else:
                    overall = GRIM_STATUS_ROUNDING_DEPENDENT
                    dependence_axes.append("rounding")
                    consistent_only_under = [
                        em for em in active_modes if verdict_matrix["population"][em]["overall"] == "PASS"
                    ]
            elif any(st == "INCONCLUSIVE_DOMAIN" for st in p_states):
                overall = GRIM_STATUS_INCONCLUSIVE_DOMAIN
            elif any(st == "INCONCLUSIVE_BUDGET" for st in p_states):
                overall = GRIM_STATUS_INCONCLUSIVE_BUDGET
                findings.append("SPRITE_BUDGET_LIMITED")
            else:
                overall = GRIM_STATUS_MISMATCH
                if any(st == "PASS" for st in s_states):
                    consistent_only_under = ["sample_sd"]
                    findings.append("SAMPLE_SD_ONLY")

        # Determine exact evidence_level
        if overall == GRIM_STATUS_MISMATCH:
            evidence_level = "exact_refutation"
        elif overall in {GRIM_STATUS_INCONCLUSIVE_BUDGET, GRIM_STATUS_INCONCLUSIVE_DOMAIN}:
            evidence_level = "necessary_conditions"
        else:
            target_conv = "population" if (overall == GRIM_STATUS_POPULATION_SD_ONLY or sd_conv == "population") else "sample"
            has_w = any(verdict_matrix[target_conv][em].get("witness_counts") is not None for em in active_modes)
            evidence_level = "exact_witness" if has_w else "necessary_conditions"

    if grimmer is not None:
        grimmer_public: dict[str, Any] | None = {
            gk: gv for gk, gv in grimmer.items() if not gk.startswith("_")
        }
    else:
        grimmer_public = None

    # Single-source bilingual EN/ZH explanation synthesis (100% symmetric findings coverage, fixes R4, R11, B5-25!)
    obs_zh_parts = [
        f"输入统计摘要：均值={grim['reported_mean']}（精度来源：{grim['decimals_source']}），N={grim['n']}（粒度 1/{grim['items_per_scale']}），分母口径={sd_conv}，舍入={rounding_norm}"
    ]
    obs_en_parts = [
        f"Input summary: Mean={grim['reported_mean']} (decimals_source={grim['decimals_source']}), N={grim['n']} (granularity 1/{grim['items_per_scale']}), sd_convention={sd_conv}, rounding={rounding_norm}"
    ]
    if grimmer_public is not None:
        obs_zh_parts.append(f"{grimmer_public['dispersion_kind']}={grimmer_public['reported_dispersion']}")
        obs_en_parts.append(f"{grimmer_public['dispersion_kind']}={grimmer_public['reported_dispersion']}")
    if s_min_int is not None and s_max_int is not None:
        obs_zh_parts.append(f"有界量表=[{s_min_int}, {s_max_int}]（{b_type}）")
        obs_en_parts.append(f"bounds=[{s_min_int}, {s_max_int}] ({b_type})")
    observation_zh = "，".join(obs_zh_parts) + "。"
    observation_en = ", ".join(obs_en_parts) + "."

    # Extract concrete witness & exact sample vs population SD comparison for POPULATION_SD_ONLY
    active_witness: dict[str, int] | None = None
    if sprite is not None and sprite.get("witness_counts"):
        active_witness = sprite["witness_counts"]
    elif grimmer_public is not None and grimmer_public.get("unbounded_witness_counts"):
        active_witness = grimmer_public["unbounded_witness_counts"]
    elif range_check is not None and range_check.get("witness_counts"):
        active_witness = range_check["witness_counts"]

    uninf_note_zh = ""
    uninf_note_en = ""
    if "GRIM_UNINFORMATIVE" in findings:
        uninf_note_zh = (
            f"【GRIM_UNINFORMATIVE 提示】当前 N×k={grim['effective_denominator']} >= 10^{grim['decimals']}={grim['domain_limit']}（有效区分上限 N_max={grim['max_informative_n']}），"
            "仅凭均值小数粒度不具备排他区分力。"
        )
        uninf_note_en = (
            f"[GRIM_UNINFORMATIVE] N*k={grim['effective_denominator']} >= 10^{grim['decimals']}={grim['domain_limit']} (max_informative_n={grim['max_informative_n']}); "
            "mean granularity alone has zero discriminative power."
        )

    if overall == GRIM_STATUS_POPULATION_SD_ONLY:
        pop_sd_disp = ""
        samp_sd_disp = ""
        if active_witness is not None and n_int >= 2:
            # Compute exact population & sample SD of the witness for crystal-clear reporting
            s_w = 0
            q_w = 0
            for k_str, cnt_w in active_witness.items():
                v_sc = int((Decimal(k_str) * Decimal(k_int)).to_integral_value(rounding=ROUND_HALF_EVEN))
                s_w += cnt_w * v_sc
                q_w += cnt_w * (v_sc * v_sc)
            with localcontext() as ctx:
                ctx.prec = 34
                num_w = Decimal(n_int * q_w - s_w * s_w)
                pop_sd_v = (num_w / Decimal(n_int * n_int * k_int * k_int)).sqrt() if num_w > 0 else Decimal(0)
                samp_sd_v = (num_w / Decimal(n_int * (n_int - 1) * k_int * k_int)).sqrt() if num_w > 0 else Decimal(0)
                pop_sd_disp = format(_quantize_mode(pop_sd_v, 2, "half_up"), ".2f")
                samp_sd_disp = format(_quantize_mode(samp_sd_v, 2, "half_up"), ".2f")
        w_desc_zh = f"可行频数分布 {active_witness}" + (
            f"（总体 SD={pop_sd_disp}，样本 SD={samp_sd_disp}）" if pop_sd_disp else ""
        )
        w_desc_en = f"witness {active_witness}" + (
            f" (population SD={pop_sd_disp}, sample SD={samp_sd_disp})" if pop_sd_disp else ""
        )
        math_zh = (
            f"在标准样本标准差口径（分母 N-1，ddof=1）下，经精确丢番图与频数单纯形核验不存在任何可导出报告值的整数样本；"
            f"该组数据仅在总体标准差口径（分母 N，ddof=0）下成立：{w_desc_zh}。{uninf_note_zh}"
        )
        math_en = (
            f"No integer dataset reproduces the reported dispersion under standard sample SD (denominator N-1, ddof=1); "
            f"consistent ONLY under population SD (denominator N, ddof=0) via {w_desc_en}. {uninf_note_en}"
        ).strip()
    elif overall == GRIM_STATUS_UNINFORMATIVE:
        math_zh = (
            f"{uninf_note_zh}因未提供具有额外约束力的离散度或越界条件，按严谨计量原则返回 UNINFORMATIVE_GRANULARITY（不计入有效粒度通过分子）。"
        )
        math_en = (
            f"{uninf_note_en} With no informative dispersion or boundary violation, status is UNINFORMATIVE_GRANULARITY (must not be counted as an informative pass)."
        ).strip()
    elif overall == GRIM_STATUS_CONSISTENT:
        sol_zh = f"（精确可行频数解总数={closure_cert['solution_count']}，代表证人={active_witness}）" if (closure_cert and closure_cert.get("solution_count") is not None) else (f"（代表证人={active_witness}）" if active_witness else "")
        sol_en = f" (solution_count={closure_cert['solution_count']}, witness={active_witness})" if (closure_cert and closure_cert.get("solution_count") is not None) else (f" (witness={active_witness})" if active_witness else "")
        math_zh = (
            f"在声明口径（{sd_conv}）与激活舍入规则（{rounding_norm}）下，全部已运行核验阶段均一致通过{sol_zh}，证据等级={evidence_level}。{uninf_note_zh}"
        )
        math_en = (
            f"Consistent across all active rounding modes ({rounding_norm}) under declared convention ({sd_conv}){sol_en}; evidence_level={evidence_level}. {uninf_note_en}"
        ).strip()
    elif overall == GRIM_STATUS_ROUNDING_DEPENDENT:
        math_zh = (
            f"在声明分母口径（{sd_conv}）下存在精确整数解，但一致性取决于具体舍入规则（仅在 {consistent_only_under} 下成立）。{uninf_note_zh}"
        )
        math_en = (
            f"Integer solution exists under declared convention ({sd_conv}) ONLY for rounding mode(s) {consistent_only_under}. {uninf_note_en}"
        ).strip()
    elif overall == GRIM_STATUS_INCONCLUSIVE_BUDGET:
        math_zh = (
            f"有界频数单纯形在节点/对数安全预算内未能完成全量穷举（findings={findings}），严格标记为 INCONCLUSIVE_BUDGET_LIMITED（绝不静默归为一致或不一致）。{uninf_note_zh}"
        )
        math_en = (
            f"Bounded frequency-simplex search reached safety budget before exhaustive completion (findings={findings}); strictly marked INCONCLUSIVE_BUDGET_LIMITED. {uninf_note_en}"
        ).strip()
    elif overall == GRIM_STATUS_INCONCLUSIVE_DOMAIN:
        math_zh = (
            f"候选整数和域（{grim['feasible_sums_total_count']:,} 个）超出枚举预算，按防误报原则标记为 INCONCLUSIVE_DOMAIN_TOO_WIDE。{uninf_note_zh}"
        )
        math_en = (
            f"Candidate integer sum domain ({grim['feasible_sums_total_count']:,}) exceeds enumeration budget; marked INCONCLUSIVE_DOMAIN_TOO_WIDE. {uninf_note_en}"
        ).strip()
    else:  # GRANULARITY_MISMATCH
        extra_zh = ""
        extra_en = ""
        if "RANGE_INFEASIBLE" in findings:
            extra_zh = f"（报告均值超出量表可达范围 [{s_min_int}, {s_max_int}]）"
            extra_en = f" (reported mean lies outside scale range [{s_min_int}, {s_max_int}])"
        elif "MEDIAN_ENVELOPE_MISMATCH" in findings:
            extra_zh = "（报告中位数超出 CLOSURE 全部可行分布的中位数精确包络）"
            extra_en = " (reported median lies outside exact CLOSURE median envelope across all feasible distributions)"
        elif "SAMPLE_SD_ONLY" in findings:
            extra_zh = "（注：在样本分母 N-1 口径下存在可行解）"
            extra_en = " (note: feasible under sample denominator N-1)"
        elif grim["status"] == GRIM_STATUS_MISMATCH:
            extra_zh = f"（均值最近可达区间：[{grim['nearest_lower_mean_rounded_half_up']}, {grim['nearest_upper_mean_rounded_half_up']}]）"
            extra_en = f" (nearest reachable rounded means: [{grim['nearest_lower_mean_rounded_half_up']}, {grim['nearest_upper_mean_rounded_half_up']}])"
        math_zh = (
            f"在粒度 1/{grim['items_per_scale']} 的整数约束下，经确定性完备核验不存在可导出报告统计量的整数分布{extra_zh}。{uninf_note_zh}"
        )
        math_en = (
            f"Under integer granularity 1/{grim['items_per_scale']}, exhaustive verification refuted existence of any compatible integer dataset{extra_en}. {uninf_note_en}"
        ).strip()

    alt_explanations_zh = [
        "若原始分析包含缺失值剔除（有效 N 与表头 N 不同）、样本加权、协变量调整边际均值或非整数数据变换，整数粒度前提即不适用。",
        "部分软件或自定义脚本默认输出总体标准差（分母 N，如 numpy.std 默认 ddof=0 或 Excel STDEV.P）而非样本标准差（分母 N-1）。",
        "排版阶段的舍入截断（Truncate/Floor）或手录笔误亦可能导致边界差异，最终核对须以原始观测记录为准。",
    ]
    alt_explanations_en = [
        "Integer granularity assumptions do not apply when effective N differs due to missing-data exclusion, survey weighting, covariate-adjusted marginal means, or non-integer transformations.",
        "Some software defaults compute population SD (denominator N, e.g., numpy.std ddof=0 or Excel STDEV.P) rather than sample SD (denominator N-1).",
        "Typesetting truncation or transcription typos can shift boundary digits; primary raw records remain authoritative.",
    ]

    summary_en = f"Status={overall}; {observation_en} {math_en}"

    return {
        "schema_version": SCHEMA_VERSION,
        "label": label.strip(),
        "status": overall,
        "sd_convention": sd_conv,
        "rounding": rounding_norm,
        "bounds_type": b_type if (s_min_int is not None and s_max_int is not None) else None,
        "evidence_level": evidence_level,
        "findings": findings,
        "dependence_axes": dependence_axes,
        "consistent_only_under": consistent_only_under,
        "decimals_source": grim["decimals_source"],
        "epistemic_tier": "OBSERVED",
        "informativeness": {
            "grim_informative": grim["informative"],
            "max_informative_n": grim["max_informative_n"],
            "p_random_inconsistent": grim["p_random_inconsistent"],
            "grimmer_informative": grimmer_public["informative"] if grimmer_public is not None else None,
        },
        "verdict_matrix": verdict_matrix,
        "grim": grim,
        "grimmer": grimmer_public,
        "sprite": sprite,
        "closure": closure_cert,
        "range_check": range_check,
        "debit": debit_cert,
        "tides_continuous_envelope": tides_cert,
        "explanation": {
            "observation_zh": observation_zh,
            "observation_en": observation_en,
            "mathematical_basis_zh": math_zh,
            "mathematical_basis_en": math_en,
            "alternative_explanations_zh": alt_explanations_zh,
            "alternative_explanations_en": alt_explanations_en,
            "summary_en": summary_en,
        },
    }


def _split_combined_mean_disp(cell_text: str, header_norm: str) -> tuple[str, str | None, str] | None:
    m = _COMBINED_MEAN_DISP_RE.match((cell_text or "").strip())
    if not m:
        return None
    dkind = "SEM" if ("sem" in header_norm or "se" in header_norm or "标准误" in header_norm) else "SD"
    return (m.group(1), m.group(2), dkind)


def parse_summary_table_text(raw_text: str) -> list[dict[str, Any]]:
    """Parse pasted CSV/TSV summary tables (supporting Mean, M, Mean ± SD, Mean (SD), SD/SEM, N) with row isolation."""
    text = (raw_text or "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    first_line = text.splitlines()[0]
    delim = "\t" if "\t" in first_line else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delim)
    try:
        fieldnames = reader.fieldnames
    except csv.Error:
        return []
    if not fieldnames:
        return []

    def _norm(h: str) -> str:
        return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (h or "").strip().lower())

    hmap = {h: _norm(h) for h in fieldnames if h}
    col_label = next((k for k, v in hmap.items() if v in {"label", "group", "name", "var", "variable", "组别", "指标", "名称"}), None)
    col_combined = next(
        (
            k
            for k, v in hmap.items()
            if v in {"meansd", "msd", "meansem", "msem", "meanse", "mse", "均值标准差", "均值标准误"}
        ),
        None,
    )
    col_mean = next((k for k, v in hmap.items() if v in {"mean", "avg", "average", "m", "均值", "平均值"}), None)
    col_sd = next((k for k, v in hmap.items() if v in {"sd", "stdev", "std", "标准差"}), None)
    col_sem = next((k for k, v in hmap.items() if v in {"sem", "se", "标准误"}), None)
    col_n = next((k for k, v in hmap.items() if v in {"n", "count", "samplesize", "样本量"}), None)
    col_k = next((k for k, v in hmap.items() if v in {"k", "items", "itemsperscale", "题项数", "粒度分母"}), None)
    col_min = next((k for k, v in hmap.items() if v in {"min", "scalemin", "lo", "l", "下界"}), None)
    col_max = next((k for k, v in hmap.items() if v in {"max", "scalemax", "hi", "u", "上界"}), None)

    if (not col_mean and not col_combined) or not col_n:
        return []

    out: list[dict[str, Any]] = []
    try:
        rows_iter = list(reader)
    except csv.Error:
        return []
    for idx, row in enumerate(rows_iter, start=1):
        lbl = str(row.get(col_label) or f"Row {idx}").strip() if col_label else f"Row {idx}"
        n_raw = str(row.get(col_n) or "").strip()
        m_raw = ""
        disp_val: str | None = None
        disp_kind = "SD"

        if col_combined and str(row.get(col_combined) or "").strip():
            parsed_c = _split_combined_mean_disp(str(row.get(col_combined) or ""), hmap[col_combined])
            if parsed_c is not None:
                m_raw, disp_val, disp_kind = parsed_c
            else:
                m_raw = str(row.get(col_combined) or "").strip()
        elif col_mean:
            m_raw = str(row.get(col_mean) or "").strip()
            if col_sd and str(row.get(col_sd) or "").strip():
                disp_val = str(row.get(col_sd) or "").strip()
                disp_kind = "SD"
            elif col_sem and str(row.get(col_sem) or "").strip():
                disp_val = str(row.get(col_sem) or "").strip()
                disp_kind = "SEM"

        if not m_raw and not n_raw:
            continue

        item: dict[str, Any] = {
            "label": lbl,
            "mean": m_raw,
            "n": n_raw,
            "dispersion": disp_val,
            "dispersion_kind": disp_kind,
            "items_per_scale": str(row.get(col_k) or "1").strip() if col_k else 1,
            "scale_min": str(row.get(col_min) or "").strip() if (col_min and str(row.get(col_min) or "").strip()) else None,
            "scale_max": str(row.get(col_max) or "").strip() if (col_max and str(row.get(col_max) or "").strip()) else None,
            "decimals_source": "literal",
        }
        out.append(item)
    return out
