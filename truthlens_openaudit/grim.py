# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic statistical granularity & bounded feasibility operators (Wave 5.2 / v0.6.2).

Pure Python stdlib exact Decimal arithmetic (50-digit local context; ZERO IEEE-754 float drift):
  1. GRIM (Brown & Heathers 2017): computes EXACT closed integer feasible sum intervals
     [s_min, s_max] across BOTH Round-Half-Up and IEEE-754 Round-Half-Even (ZERO [:20] math
     truncation!). Preview lists are strictly display-only alongside exact total counts.
  2. GRIMMER (Anaya 2016 / Allard 2018): iterates EVERY feasible integer sum S in the exact
     GRIM closed interval (up to safe budget max_enumerated_sums=10000; returns explicit
     INCONCLUSIVE_DOMAIN_TOO_WIDE rather than ever fabricating GRANULARITY_MISMATCH!), checks
     exact parity congruence ((Q - S) % 2 == 0) & tight integer Cauchy-Schwarz lower bound across
     BOTH sample (N-1) and population (N) denominators and both rounding conventions.
  3. SPRITE bounded feasibility reconstruction: verifies ALL GRIMMER-feasible (S, Q) pairs
     (ZERO [:12] truncation!) using O(1) bounded-range pruning + deterministic exact DFS.
     Only promotes to GRANULARITY_MISMATCH when 100% of GRIMMER-feasible (S, Q) pairs are
     exhaustively proven infeasible; otherwise marks sprite.status='INCONCLUSIVE_BUDGET_LIMITED'
     and preserves GRIM+GRIMMER consistency!

Strictly neutral statuses:
  - CONSISTENT
  - ROUNDING_CONVENTION_DEPENDENT
  - GRANULARITY_MISMATCH
  - INCONCLUSIVE_DOMAIN_TOO_WIDE
  - INCONCLUSIVE_BUDGET_LIMITED
  - INPUT_ERROR
Zero accusatory terminology, zero motive speculation.
"""

from __future__ import annotations

import csv
import io
import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from typing import Any

GRIM_STATUS_CONSISTENT = "CONSISTENT"
GRIM_STATUS_ROUNDING_DEPENDENT = "ROUNDING_CONVENTION_DEPENDENT"
GRIM_STATUS_MISMATCH = "GRANULARITY_MISMATCH"
GRIM_STATUS_INCONCLUSIVE_DOMAIN = "INCONCLUSIVE_DOMAIN_TOO_WIDE"
GRIM_STATUS_INCONCLUSIVE_BUDGET = "INCONCLUSIVE_BUDGET_LIMITED"
GRIM_STATUS_INPUT_ERROR = "INPUT_ERROR"

_HIGH_PREC = 50
MAX_SAMPLE_N = 100_000
MAX_ITEMS_K = 1_000
MAX_DECIMALS = 12
MAX_DECIMAL_STR_LEN = 64
DEFAULT_MAX_ENUMERATED_SUMS = 10_000
DEFAULT_MAX_SPRITE_PAIRS = 5_000
DEFAULT_MAX_SPRITE_NODES = 250_000

_STRICT_INT_STR_RE = re.compile(r"^[+-]?\d+(?:\.0+)?$")
_COMBINED_MEAN_DISP_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-|\+-|\()\s*([+-]?\d+(?:\.\d+)?)\s*\)?\s*$"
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
        raise ValueError(f"{field_name} 不能为布尔值")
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
        raise ValueError(f"{field_name} 超出安全计算上限 {max_val}（当前为 {out}）")
    return out


def _to_decimal_and_decimals(
    value: str | int | float | Decimal,
    explicit_decimals: int | None = None,
) -> tuple[Decimal, int]:
    """Parse numeric string/number into exact Decimal and decimal places (preserving trailing zeros)."""
    if isinstance(value, bool):
        raise ValueError("数值不能为布尔值")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("数值必须为有限实数")
        raw = format(value, "f")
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
            raise ValueError("数值必须为有限实数")
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("数值必须为有限实数")
        raw = str(value)
        if len(raw) > MAX_DECIMAL_STR_LEN:
            raise ValueError(f"数值超出 {MAX_DECIMAL_STR_LEN} 字符安全上限")
        dec = Decimal(raw)
    else:
        raise ValueError(f"不支持的数值类型：{type(value).__name__}")

    if explicit_decimals is not None:
        places = parse_strict_int(explicit_decimals, field_name="decimals", min_val=0, max_val=MAX_DECIMALS)
    else:
        if "e" in raw.lower():
            exp = dec.as_tuple().exponent
            places = max(0, -int(exp)) if isinstance(exp, int) else 0
        elif "." in raw:
            places = len(raw.split(".", 1)[1])
        else:
            places = 0
        if places > MAX_DECIMALS:
            raise ValueError(f"小数位数 {places} 超过安全上限 {MAX_DECIMALS}，请显式指定报告显示小数位")

    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        quant = Decimal(10) ** (-places)
        dec_q = dec.quantize(quant, rounding=ROUND_HALF_UP)
    return dec_q, places


def _quantize(val: Decimal, places: int, rounding_mode: str) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        quant = Decimal(10) ** (-places)
        return val.quantize(quant, rounding=rounding_mode)


def _min_int_sum_of_squares(n: int, total_sum: int) -> int:
    """Exact minimum sum(y_i^2) over integer vectors y in Z^n with sum(y_i) == total_sum."""
    q, r = divmod(total_sum, n)
    return (n - r) * (q * q) + r * ((q + 1) * (q + 1))


def _max_int_sum_of_squares_bounded(n: int, total_sum: int, lo: int, hi: int) -> tuple[int, list[int]]:
    """Exact maximum sum(y_i^2) and extremal integer witness over y in [lo, hi]^n with sum(y_i) == total_sum."""
    if lo > hi:
        raise ValueError("下界不能大于上界")
    span = hi - lo
    if span == 0:
        vec = [lo] * n
        return n * lo * lo, vec
    rem = total_sum - n * lo
    cnt_hi, mid_offset = divmod(rem, span)
    if mid_offset > 0:
        cnt_lo = n - cnt_hi - 1
        vec = [lo] * cnt_lo + [lo + mid_offset] + [hi] * cnt_hi
    else:
        cnt_lo = n - cnt_hi
        vec = [lo] * cnt_lo + [hi] * cnt_hi
    q_max = sum(x * x for x in vec)
    return q_max, vec


def _exact_sum_interval_for_rounding(
    *,
    target_mean: Decimal,
    d: int,
    nk: int,
    rounding_mode: str,
) -> tuple[int, int] | None:
    """Compute EXACT closed integer interval [s_min, s_max] where _quantize(S/nk, d, mode) == target_mean in O(1).

    Because f(S) = _quantize(Decimal(S)/Decimal(nk), d, mode) is monotonically non-decreasing in S,
    the solution set {S in Z : f(S) == target_mean} is ALWAYS either empty or a contiguous closed interval [s_min, s_max]!
    """
    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        nk_dec = Decimal(nk)
        half_ulp = Decimal("0.5") * (Decimal(10) ** (-d))
        lo_real = (target_mean - half_ulp) * nk_dec
        hi_real = (target_mean + half_ulp) * nk_dec

        s_lo = math.floor(float(lo_real)) - 3
        s_hi = math.ceil(float(hi_real)) + 3

        def _check(s_val: int) -> bool:
            return _quantize(Decimal(s_val) / nk_dec, d, rounding_mode) == target_mean

        def _cmp(s_val: int) -> int:
            qv = _quantize(Decimal(s_val) / nk_dec, d, rounding_mode)
            if qv < target_mean:
                return -1
            if qv > target_mean:
                return 1
            return 0

        # Ensure strict bracketing around s_lo and s_hi
        while _cmp(s_lo) >= 0:
            s_lo -= max(1, nk // 10)
        while _cmp(s_hi) <= 0:
            s_hi += max(1, nk // 10)

        # Binary search for smallest S with _cmp(S) >= 0
        l_idx, r_idx = s_lo, s_hi
        while l_idx < r_idx:
            mid = (l_idx + r_idx) // 2
            if _cmp(mid) < 0:
                l_idx = mid + 1
            else:
                r_idx = mid
        first_ge = l_idx
        if not _check(first_ge):
            return None

        # Binary search for largest S with _cmp(S) <= 0
        l_idx, r_idx = first_ge, s_hi
        while l_idx < r_idx:
            mid = (l_idx + r_idx + 1) // 2
            if _cmp(mid) > 0:
                r_idx = mid - 1
            else:
                l_idx = mid
        last_le = l_idx
        return (first_ge, last_le) if first_ge <= last_le else None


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
) -> dict[str, Any]:
    """Exact O(1) GRIM test (Brown & Heathers 2017) with ZERO [:20] truncation of feasible intervals."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    src_tag = decimals_source or ("explicit" if decimals is not None else "literal")

    target_mean, d = _to_decimal_and_decimals(mean, explicit_decimals=decimals)
    nk = n_int * k_int
    domain_limit = 10 ** d
    in_effective_domain = nk <= domain_limit

    rng_hu = _exact_sum_interval_for_rounding(target_mean=target_mean, d=d, nk=nk, rounding_mode=ROUND_HALF_UP)
    rng_he = _exact_sum_interval_for_rounding(target_mean=target_mean, d=d, nk=nk, rounding_mode=ROUND_HALF_EVEN)
    rng_both = _intersect_interval(rng_hu, rng_he)
    rng_any = _union_interval(rng_hu, rng_he)

    total_any = (rng_any[1] - rng_any[0] + 1) if rng_any is not None else 0

    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        nk_dec = Decimal(nk)
        exact_s = target_mean * nk_dec
        s_floor = math.floor(float(exact_s))
        while Decimal(s_floor + 1) / nk_dec <= target_mean:
            s_floor += 1
        while Decimal(s_floor) / nk_dec > target_mean:
            s_floor -= 1
        s_ceil = s_floor if Decimal(s_floor) / nk_dec == target_mean else s_floor + 1

        lower_mean = Decimal(s_floor) / nk_dec
        upper_mean = Decimal(s_ceil) / nk_dec
        min_residual = min(abs(target_mean - lower_mean), abs(upper_mean - target_mean))

    if rng_both is not None:
        status = GRIM_STATUS_CONSISTENT
    elif rng_any is not None:
        status = GRIM_STATUS_ROUNDING_DEPENDENT
    else:
        status = GRIM_STATUS_MISMATCH

    return {
        "test": "GRIM",
        "status": status,
        "reported_mean": format(target_mean, f".{d}f"),
        "decimals": d,
        "decimals_source": src_tag,
        "n": n_int,
        "items_per_scale": k_int,
        "effective_denominator": nk,
        "domain_limit": domain_limit,
        "in_effective_domain": in_effective_domain,
        # Exact closed intervals (ZERO truncation!)
        "feasible_sum_range_both": list(rng_both) if rng_both is not None else None,
        "feasible_sum_range_half_up": list(rng_hu) if rng_hu is not None else None,
        "feasible_sum_range_half_even": list(rng_he) if rng_he is not None else None,
        "feasible_sum_range_any": list(rng_any) if rng_any is not None else None,
        "feasible_sums_total_count": total_any,
        # Display-only previews (clearly labeled)
        "feasible_sums_preview": _preview_range(rng_any, 20),
        "feasible_sums_both": _preview_range(rng_both, 20),
        "feasible_sums_half_up": _preview_range(rng_hu, 20),
        "feasible_sums_half_even": _preview_range(rng_he, 20),
        "feasible_sums_any": _preview_range(rng_any, 20),
        "nearest_lower_sum": s_floor,
        "nearest_upper_sum": s_ceil,
        "nearest_lower_mean": round(float(lower_mean), max(d + 4, 6)),
        "nearest_upper_mean": round(float(upper_mean), max(d + 4, 6)),
        "nearest_lower_mean_rounded_half_up": format(_quantize(lower_mean, d, ROUND_HALF_UP), f".{d}f"),
        "nearest_upper_mean_rounded_half_up": format(_quantize(upper_mean, d, ROUND_HALF_UP), f".{d}f"),
        "min_residual": round(float(min_residual), max(d + 4, 6)),
    }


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
    """Compute EXACT closed parity-step interval [q_min_ok, q_max_ok] (step 2) where disp(Q) rounds to target_disp in O(log Q)."""
    denom = n - ddof
    if denom <= 0:
        return None

    scale_den = n * (k * k) * denom if dispersion_kind == "SD" else (n * n) * (k * k) * denom
    q_min = _min_int_sum_of_squares(n, s_int)
    if (q_min - s_int) % 2 != 0:
        q_min += 1

    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        n_dec = Decimal(n)
        s2_dec = Decimal(s_int * s_int)
        scale_dec = Decimal(scale_den)
        half_ulp = Decimal("0.5") * (Decimal(10) ** (-d_disp))

        def _disp(q_val: int) -> Decimal:
            num = n_dec * Decimal(q_val) - s2_dec
            if num <= 0:
                return Decimal(0)
            return (num / scale_dec).sqrt()

        def _cmp_idx(idx: int) -> int:
            qv = _quantize(_disp(q_min + 2 * idx), d_disp, rounding_mode)
            if qv < target_disp:
                return -1
            if qv > target_disp:
                return 1
            return 0

        if _cmp_idx(0) > 0:
            return None

        low_v = max(Decimal(0), target_disp - half_ulp)
        high_v = target_disp + half_ulp
        q_lo_est = int(((low_v * low_v * scale_dec + s2_dec) / n_dec).to_integral_value(rounding=ROUND_HALF_UP))
        q_hi_est = int(((high_v * high_v * scale_dec + s2_dec) / n_dec).to_integral_value(rounding=ROUND_HALF_UP))

        idx_lo = max(0, (q_lo_est - q_min) // 2 - 4)
        idx_hi = max(0, (q_hi_est - q_min) // 2 + 4)

        while idx_lo > 0 and _cmp_idx(idx_lo) >= 0:
            idx_lo = max(0, idx_lo - max(4, idx_lo // 2))
        while _cmp_idx(idx_hi) <= 0:
            idx_hi = idx_hi * 2 + 8

        # Binary search for smallest idx with _cmp_idx(idx) >= 0
        l_i, r_i = idx_lo, idx_hi
        while l_i < r_i:
            mid = (l_i + r_i) // 2
            if _cmp_idx(mid) < 0:
                l_i = mid + 1
            else:
                r_i = mid
        first_i = l_i
        if _cmp_idx(first_i) != 0:
            return None

        # Binary search for largest idx with _cmp_idx(idx) <= 0
        l_i, r_i = first_i, idx_hi
        while l_i < r_i:
            mid = (l_i + r_i + 1) // 2
            if _cmp_idx(mid) > 0:
                r_i = mid - 1
            else:
                l_i = mid
        last_i = l_i
        return (q_min + 2 * first_i, q_min + 2 * last_i)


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
    denom = n - ddof
    if denom <= 0:
        return (None, None)
    scale_den = n * (k * k) * denom if dispersion_kind == "SD" else (n * n) * (k * k) * denom
    q_min = _min_int_sum_of_squares(n, s_int)
    if (q_min - s_int) % 2 != 0:
        q_min += 1
    with localcontext() as ctx:
        ctx.prec = _HIGH_PREC
        n_dec = Decimal(n)
        s2_dec = Decimal(s_int * s_int)
        scale_dec = Decimal(scale_den)
        q_mid_est = int(((target_disp * target_disp * scale_dec + s2_dec) / n_dec).to_integral_value(rounding=ROUND_HALF_UP))
        idx = max(0, (q_mid_est - q_min) // 2)
        lo_d: Decimal | None = None
        hi_d: Decimal | None = None
        for delta in range(-4, 5):
            ci = max(0, idx + delta)
            qv = q_min + 2 * ci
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
    max_enumerated_sums: int = DEFAULT_MAX_ENUMERATED_SUMS,
    decimals_source: str | None = None,
) -> dict[str, Any]:
    """Exact GRIMMER test (Anaya 2016 / Allard 2018) over the FULL GRIM closed sum interval (ZERO [:20] truncation!)."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=2, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    kind = (dispersion_kind or "SD").strip().upper()
    if kind not in {"SD", "SEM"}:
        raise ValueError("dispersion_kind 必须为 'SD' 或 'SEM'")

    target_disp, d_disp = _to_decimal_and_decimals(dispersion, explicit_decimals=decimals_dispersion)
    if target_disp < 0:
        raise ValueError("标准差或标准误不能为负数")

    grim_res = check_grim(
        mean,
        n_int,
        decimals=decimals_mean,
        items_per_scale=k_int,
        decimals_source=decimals_source,
    )
    rng_any = grim_res["feasible_sum_range_any"]
    if rng_any is None:
        return {
            "test": "GRIMMER",
            "status": GRIM_STATUS_MISMATCH,
            "dispersion_kind": kind,
            "reported_dispersion": format(target_disp, f".{d_disp}f"),
            "decimals_dispersion": d_disp,
            "n": n_int,
            "items_per_scale": k_int,
            "grim_status": grim_res["status"],
            "checked_sums_count": 0,
            "domain_truncated": False,
            "sample_ddof1_half_up_ok": False,
            "sample_ddof1_half_even_ok": False,
            "pop_ddof0_half_up_ok": False,
            "pop_ddof0_half_even_ok": False,
            "feasible_pairs_total_count": 0,
            "feasible_pairs": [],
            "_feasible_pair_ranges": [],
            "nearest_lower_dispersion": None,
            "nearest_upper_dispersion": None,
            "note_zh": "前置 GRIM 均值粒度未找到兼容整数和 S，因此不存在与之对应的整数平方和。",
        }

    s_min_all, s_max_all = int(rng_any[0]), int(rng_any[1])
    total_sums = s_max_all - s_min_all + 1
    rng_hu = grim_res["feasible_sum_range_half_up"]
    rng_he = grim_res["feasible_sum_range_half_even"]

    def _in_rng(val: int, r: list[int] | None) -> bool:
        return r is not None and r[0] <= val <= r[1]

    domain_truncated = total_sums > max_enumerated_sums
    if domain_truncated:
        # Sample evenly + center + endpoints within budget; if a match is found we can confirm consistency,
        # otherwise MUST return INCONCLUSIVE_DOMAIN_TOO_WIDE (NEVER fabricate GRANULARITY_MISMATCH!)
        mid_s = (s_min_all + s_max_all) // 2
        step = max(1, total_sums // max(1, max_enumerated_sums - 5))
        sums_to_scan = sorted(set(range(s_min_all, s_max_all + 1, step)) | {s_min_all, mid_s, s_max_all})
    else:
        sums_to_scan = list(range(s_min_all, s_max_all + 1))

    d1_hu_ok = False
    d1_he_ok = False
    d0_hu_ok = False
    d0_he_ok = False
    feasible_pair_ranges: list[dict[str, Any]] = []
    preview_pairs: list[dict[str, Any]] = []
    total_pairs_count = 0
    best_lo: float | None = None
    best_hi: float | None = None

    for s_int in sums_to_scan:
        s_hu = _in_rng(s_int, rng_hu)
        s_he = _in_rng(s_int, rng_he)

        for ddof_val in (1, 0):
            q_hu = _exact_q_parity_interval(
                n=n_int, k=k_int, s_int=s_int, target_disp=target_disp, d_disp=d_disp,
                dispersion_kind=kind, ddof=ddof_val, rounding_mode=ROUND_HALF_UP,
            ) if s_hu else None
            q_he = _exact_q_parity_interval(
                n=n_int, k=k_int, s_int=s_int, target_disp=target_disp, d_disp=d_disp,
                dispersion_kind=kind, ddof=ddof_val, rounding_mode=ROUND_HALF_EVEN,
            ) if s_he else None

            if ddof_val == 1:
                if q_hu is not None:
                    d1_hu_ok = True
                if q_he is not None:
                    d1_he_ok = True
            else:
                if q_hu is not None:
                    d0_hu_ok = True
                if q_he is not None:
                    d0_he_ok = True

            q_union = _union_interval(q_hu, q_he)
            if q_union is not None:
                cnt_q = (q_union[1] - q_union[0]) // 2 + 1
                total_pairs_count += cnt_q
                feasible_pair_ranges.append(
                    {
                        "sum_y": s_int,
                        "ddof": ddof_val,
                        "q_min": q_union[0],
                        "q_max": q_union[1],
                        "q_hu": list(q_hu) if q_hu is not None else None,
                        "q_he": list(q_he) if q_he is not None else None,
                        "both_rounding": _intersect_interval(q_hu, q_he) is not None,
                    }
                )
                if len(preview_pairs) < 20:
                    q_both = _intersect_interval(q_hu, q_he)
                    sample_q = q_both[0] if q_both is not None else q_union[0]
                    preview_pairs.append(
                        {
                            "sum_y": s_int,
                            "sum_y_sq": sample_q,
                            "ddof": ddof_val,
                            "half_up": q_hu is not None and q_hu[0] <= sample_q <= q_hu[1],
                            "half_even": q_he is not None and q_he[0] <= sample_q <= q_he[1],
                        }
                    )

        if len(sums_to_scan) <= 200 or s_int in {s_min_all, (s_min_all + s_max_all) // 2, s_max_all}:
            lo_d, hi_d = _nearest_disp_for_sum(
                n=n_int, k=k_int, s_int=s_int, target_disp=target_disp, d_disp=d_disp, dispersion_kind=kind, ddof=1
            )
            if lo_d is not None and (best_lo is None or lo_d > best_lo):
                best_lo = lo_d
            if hi_d is not None and (best_hi is None or hi_d < best_hi):
                best_hi = hi_d

    if d1_hu_ok and d1_he_ok:
        status = GRIM_STATUS_CONSISTENT
        note_zh = "在标准样本口径（分母 N-1）下，四舍五入与银行家舍入均存在满足奇偶同余与下界约束的整数平方和。"
    elif d1_hu_ok or d1_he_ok or d0_hu_ok or d0_he_ok:
        status = GRIM_STATUS_ROUNDING_DEPENDENT
        reasons = []
        if (d1_hu_ok != d1_he_ok) or (d0_hu_ok != d0_he_ok):
            reasons.append("取决于四舍五入或银行家舍入规则")
        if (d0_hu_ok or d0_he_ok) and not (d1_hu_ok or d1_he_ok):
            reasons.append("仅在总体分母 N（ddof=0）口径下成立")
        note_zh = "存在数学上相容的整数平方和，但" + "，且".join(reasons or ["受边界舍入口径影响"]) + "。"
    elif domain_truncated:
        status = GRIM_STATUS_INCONCLUSIVE_DOMAIN
        note_zh = (
            f"合法候选整数和总数（{total_sums:,} 个）超出安全枚举预算（{max_enumerated_sums:,}），"
            "未能全量穷举，故保持中立（不作不相容判定）。"
        )
    else:
        status = GRIM_STATUS_MISMATCH
        note_zh = f"已穷举全部 {total_sums} 个合法整数和，在样本（N-1）与总体（N）及两种标准舍入规则下均未找到满足奇偶同余约束的整数平方和可导出报告 {kind}。"

    return {
        "test": "GRIMMER",
        "status": status,
        "dispersion_kind": kind,
        "reported_dispersion": format(target_disp, f".{d_disp}f"),
        "decimals_dispersion": d_disp,
        "n": n_int,
        "items_per_scale": k_int,
        "grim_status": grim_res["status"],
        "checked_sums_count": len(sums_to_scan),
        "total_candidate_sums": total_sums,
        "domain_truncated": domain_truncated,
        "sample_ddof1_half_up_ok": d1_hu_ok,
        "sample_ddof1_half_even_ok": d1_he_ok,
        "pop_ddof0_half_up_ok": d0_hu_ok,
        "pop_ddof0_half_even_ok": d0_he_ok,
        "feasible_pairs_total_count": total_pairs_count,
        "feasible_pairs": preview_pairs,
        "_feasible_pair_ranges": feasible_pair_ranges,
        "nearest_lower_dispersion": best_lo,
        "nearest_upper_dispersion": best_hi,
        "note_zh": note_zh,
    }


def _solve_bounded_exact_dfs(
    n: int,
    target_sum: int,
    target_q: int,
    lo: int,
    hi: int,
    *,
    max_nodes: int = 120_000,
) -> tuple[bool, list[int] | None, bool, int]:
    """Deterministic non-decreasing integer vector solver with exact [Q_min, Q_max] pruning.

    Returns (feasible, witness_or_None, exact_proof_complete, nodes_used).
    """
    nodes = 0
    truncated = False
    memo_fail: set[tuple[int, int, int, int]] = set()
    witness: list[int] = []

    def dfs(rem_n: int, rem_s: int, rem_q: int, cur_min: int) -> bool:
        nonlocal nodes, truncated
        if rem_n == 0:
            return rem_s == 0 and rem_q == 0
        if rem_s < rem_n * cur_min or rem_s > rem_n * hi:
            return False
        if (rem_q - rem_s) % 2 != 0:
            return False
        q_lo = _min_int_sum_of_squares(rem_n, rem_s)
        if rem_q < q_lo:
            return False
        q_hi, _ = _max_int_sum_of_squares_bounded(rem_n, rem_s, cur_min, hi)
        if rem_q > q_hi:
            return False
        if rem_n == 1:
            if cur_min <= rem_s <= hi and rem_s * rem_s == rem_q:
                witness.append(rem_s)
                return True
            return False

        state = (rem_n, rem_s, rem_q, cur_min)
        if state in memo_fail:
            return False

        nodes += 1
        if nodes > max_nodes:
            truncated = True
            return False

        x_min = max(cur_min, rem_s - (rem_n - 1) * hi)
        x_max = min(hi, rem_s // rem_n)
        for x in range(x_min, x_max + 1):
            if dfs(rem_n - 1, rem_s - x, rem_q - x * x, x):
                witness.append(x)
                return True
            if truncated:
                return False

        memo_fail.add(state)
        return False

    ok = dfs(n, target_sum, target_q, lo)
    if ok:
        witness.reverse()
        return True, witness, True, nodes
    return False, None, not truncated, nodes


def _constructive_sprite_hillclimb(n: int, target_sum: int, target_q: int, lo: int, hi: int) -> list[int] | None:
    """Deterministic greedy constructive witness search for large N."""
    q, r = divmod(target_sum, n)
    vec = [q] * (n - r) + [q + 1] * r
    cur_q = sum(x * x for x in vec)
    if cur_q == target_q:
        return vec

    for _ in range(min(n * max(1, hi - lo) + 500, 20_000)):
        gap = target_q - cur_q
        if gap == 0:
            return sorted(vec)
        best_move: tuple[int, int, int] | None = None
        if gap > 0:
            for i in range(n):
                if vec[i] <= lo:
                    continue
                for j in range(n - 1, -1, -1):
                    if i == j or vec[j] >= hi:
                        continue
                    delta = 2 * (vec[j] - vec[i] + 1)
                    if 0 < delta <= gap:
                        if best_move is None or delta > best_move[0]:
                            best_move = (delta, i, j)
                            if delta == gap:
                                break
                if best_move and best_move[0] == gap:
                    break
            if best_move is None:
                break
            delta, i, j = best_move
            vec[i] -= 1
            vec[j] += 1
            cur_q += delta
        else:
            break
    return sorted(vec) if cur_q == target_q else None


def check_sprite_feasibility(
    *,
    n: int,
    target_sum: int,
    target_sum_sq: int,
    scale_min: int,
    scale_max: int,
    items_per_scale: int = 1,
    max_nodes: int = 120_000,
) -> dict[str, Any]:
    """Deterministic SPRITE bounded feasibility check for y in [k*scale_min, k*scale_max]^N."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    s_min_raw = parse_strict_int(scale_min, field_name="scale_min", min_val=-1_000_000, max_val=1_000_000)
    s_max_raw = parse_strict_int(scale_max, field_name="scale_max", min_val=-1_000_000, max_val=1_000_000)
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
            "bounds_scaled": [lo, hi],
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "reason_zh": f"目标整数和 {target_sum} 超出量表边界可达总和区间 [{min_sum}, {max_sum}]。",
            "witness_vector": None,
        }

    q_min = _min_int_sum_of_squares(n_int, target_sum)
    q_max, _ = _max_int_sum_of_squares_bounded(n_int, target_sum, lo, hi)
    if target_sum_sq < q_min or target_sum_sq > q_max or (target_sum_sq - target_sum) % 2 != 0:
        return {
            "test": "SPRITE",
            "status": "INFEASIBLE_EXACT",
            "feasible": False,
            "exact_proof": True,
            "nodes_used": 0,
            "bounds_scaled": [lo, hi],
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "q_min_bounded": q_min,
            "q_max_bounded": q_max,
            "reason_zh": f"目标平方和 {target_sum_sq} 超出有界区间 [{lo}, {hi}] 内可达平方和范围 [{q_min}, {q_max}] 或不满足奇偶同余。",
            "witness_vector": None,
        }

    feasible, witness, exact, nodes_used = _solve_bounded_exact_dfs(
        n_int, target_sum, target_sum_sq, lo, hi, max_nodes=max_nodes
    )
    if not feasible and not exact:
        hc = _constructive_sprite_hillclimb(n_int, target_sum, target_sum_sq, lo, hi)
        if hc is not None:
            feasible, witness, exact = True, hc, True

    if feasible and witness is not None:
        scaled_witness = [round(v / k_int, 4) if k_int > 1 else v for v in witness]
        return {
            "test": "SPRITE",
            "status": "FEASIBLE",
            "feasible": True,
            "exact_proof": True,
            "nodes_used": nodes_used,
            "bounds_scaled": [lo, hi],
            "target_sum": target_sum,
            "target_sum_sq": target_sum_sq,
            "q_min_bounded": q_min,
            "q_max_bounded": q_max,
            "witness_vector": scaled_witness[:60],
            "witness_truncated": len(scaled_witness) > 60,
            "reason_zh": f"已确定性构造出位于 [{s_min_raw}, {s_max_raw}] 内的整数样本向量，精确复现目标和与平方和。",
        }

    return {
        "test": "SPRITE",
        "status": "INFEASIBLE_EXACT" if exact else GRIM_STATUS_INCONCLUSIVE_BUDGET,
        "feasible": False,
        "exact_proof": exact,
        "nodes_used": nodes_used,
        "bounds_scaled": [lo, hi],
        "target_sum": target_sum,
        "target_sum_sq": target_sum_sq,
        "q_min_bounded": q_min,
        "q_max_bounded": q_max,
        "witness_vector": None,
        "reason_zh": (
            f"经确定性穷举剪枝证明，在有界整数区间 [{lo}, {hi}] 内不存在任何向量同时满足总和 {target_sum} 与平方和 {target_sum_sq}。"
            if exact
            else "在有界搜索节点预算内未穷举完毕，目标值处于理论上下界内，保持中立（不作不相容判定）。"
        ),
    }


def _verify_all_grimmer_pairs_sprite(
    *,
    n_int: int,
    k_int: int,
    pair_ranges: list[dict[str, Any]],
    scale_min: int,
    scale_max: int,
    grimmer_domain_truncated: bool,
    max_sprite_pairs: int = DEFAULT_MAX_SPRITE_PAIRS,
    max_total_nodes: int = DEFAULT_MAX_SPRITE_NODES,
) -> dict[str, Any]:
    """Exhaustively check ALL GRIMMER-feasible (S, Q) pairs with O(1) bounded pruning & budget honesty (fixes P0-4!)."""
    lo = scale_min * k_int
    hi = scale_max * k_int
    min_sum = n_int * lo
    max_sum = n_int * hi

    # Order: ddof=1 & dual-rounding first so feasible cases succeed fast
    ordered_ranges = sorted(
        pair_ranges,
        key=lambda r: (0 if r["ddof"] == 1 else 1, 0 if r.get("both_rounding") else 1, r["sum_y"]),
    )

    checked_pairs = 0
    pruned_infeasible = 0
    nodes_remaining = max_total_nodes
    budget_exceeded = bool(grimmer_domain_truncated)
    any_unproven = bool(grimmer_domain_truncated)

    for rng in ordered_ranges:
        s_int = int(rng["sum_y"])
        q_lo = int(rng["q_min"])
        q_hi = int(rng["q_max"])
        n_q_in_rng = (q_hi - q_lo) // 2 + 1

        # O(1) sum bound pruning
        if s_int < min_sum or s_int > max_sum:
            pruned_infeasible += n_q_in_rng
            continue

        # O(1) bounded Q interval pruning
        q_min_b = _min_int_sum_of_squares(n_int, s_int)
        q_max_b, _ = _max_int_sum_of_squares_bounded(n_int, s_int, lo, hi)
        eff_lo = max(q_lo, q_min_b)
        if (eff_lo - s_int) % 2 != 0:
            eff_lo += 1
        eff_hi = min(q_hi, q_max_b)
        if (eff_hi - s_int) % 2 != 0:
            eff_hi -= 1
        if eff_lo > eff_hi:
            pruned_infeasible += n_q_in_rng
            continue

        pruned_infeasible += n_q_in_rng - ((eff_hi - eff_lo) // 2 + 1)

        for q_val in range(eff_lo, eff_hi + 1, 2):
            if checked_pairs >= max_sprite_pairs or nodes_remaining <= 0:
                budget_exceeded = True
                any_unproven = True
                break
            checked_pairs += 1
            per_pair_budget = min(60_000, nodes_remaining)
            sp = check_sprite_feasibility(
                n=n_int,
                target_sum=s_int,
                target_sum_sq=q_val,
                scale_min=scale_min,
                scale_max=scale_max,
                items_per_scale=k_int,
                max_nodes=per_pair_budget,
            )
            nodes_remaining -= int(sp.get("nodes_used") or 0)
            if sp["feasible"]:
                sp["checked_pairs_count"] = checked_pairs
                sp["pruned_pairs_count"] = pruned_infeasible
                sp["matched_ddof"] = int(rng["ddof"])
                return sp
            if not sp.get("exact_proof"):
                any_unproven = True
                budget_exceeded = True
        if budget_exceeded and checked_pairs >= max_sprite_pairs:
            break

    if not any_unproven and not budget_exceeded:
        return {
            "test": "SPRITE",
            "status": "INFEASIBLE_EXACT",
            "feasible": False,
            "exact_proof": True,
            "bounds_scaled": [lo, hi],
            "checked_pairs_count": checked_pairs,
            "pruned_pairs_count": pruned_infeasible,
            "witness_vector": None,
            "reason_zh": (
                f"已全量核查并剪枝全部 GRIMMER 候选组合（剪枝 {pruned_infeasible} 对，深搜 {checked_pairs} 对），"
                f"经确定性证明在有界量表 [{scale_min}, {scale_max}] 内不存在任何整数向量同时满足报告均值与离散度。"
            ),
        }

    return {
        "test": "SPRITE",
        "status": GRIM_STATUS_INCONCLUSIVE_BUDGET,
        "feasible": False,
        "exact_proof": False,
        "bounds_scaled": [lo, hi],
        "checked_pairs_count": checked_pairs,
        "pruned_pairs_count": pruned_infeasible,
        "witness_vector": None,
        "reason_zh": (
            f"在安全计算预算内（深搜 {checked_pairs} 对，剪枝 {pruned_infeasible} 对）未能穷举全部候选 (S, Q) 组合，"
            "按防误报原则标记为预算受限待核，保留前置 GRIM/GRIMMER 一致性结论。"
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
    label: str = "",
    decimals_source: str | None = None,
    max_enumerated_sums: int = DEFAULT_MAX_ENUMERATED_SUMS,
    max_sprite_pairs: int = DEFAULT_MAX_SPRITE_PAIRS,
    max_total_nodes: int = DEFAULT_MAX_SPRITE_NODES,
) -> dict[str, Any]:
    """Unified objective GRIM + GRIMMER + SPRITE verification with ZERO truncation false positives."""
    n_int = parse_strict_int(n, field_name="样本量 N", min_val=1, max_val=MAX_SAMPLE_N)
    k_int = parse_strict_int(items_per_scale, field_name="粒度分母 k", min_val=1, max_val=MAX_ITEMS_K)
    s_min_int = parse_strict_int(scale_min, field_name="scale_min", min_val=-1_000_000, max_val=1_000_000) if scale_min is not None else None
    s_max_int = parse_strict_int(scale_max, field_name="scale_max", min_val=-1_000_000, max_val=1_000_000) if scale_max is not None else None
    if s_min_int is not None and s_max_int is not None and s_min_int > s_max_int:
        raise ValueError("量表下界 scale_min 不能大于上界 scale_max")

    grim = check_grim(
        mean,
        n_int,
        decimals=decimals_mean,
        items_per_scale=k_int,
        decimals_source=decimals_source,
    )
    grimmer: dict[str, Any] | None = None
    sprite: dict[str, Any] | None = None

    if dispersion is not None and str(dispersion).strip() != "" and n_int >= 2:
        grimmer = check_grimmer(
            mean,
            dispersion,
            n_int,
            dispersion_kind=dispersion_kind,
            decimals_mean=decimals_mean,
            decimals_dispersion=decimals_dispersion,
            items_per_scale=k_int,
            max_enumerated_sums=max_enumerated_sums,
            decimals_source=decimals_source,
        )

    if s_min_int is not None and s_max_int is not None and grimmer is not None:
        pair_ranges = grimmer.get("_feasible_pair_ranges") or []
        if pair_ranges:
            sprite = _verify_all_grimmer_pairs_sprite(
                n_int=n_int,
                k_int=k_int,
                pair_ranges=pair_ranges,
                scale_min=s_min_int,
                scale_max=s_max_int,
                grimmer_domain_truncated=bool(grimmer.get("domain_truncated")),
                max_sprite_pairs=max_sprite_pairs,
                max_total_nodes=max_total_nodes,
            )
        elif grimmer["status"] == GRIM_STATUS_INCONCLUSIVE_DOMAIN:
            sprite = {
                "test": "SPRITE",
                "status": GRIM_STATUS_INCONCLUSIVE_BUDGET,
                "feasible": False,
                "exact_proof": False,
                "bounds_scaled": [s_min_int * k_int, s_max_int * k_int],
                "witness_vector": None,
                "reason_zh": "因前置 GRIMMER 候选整数和域过宽未能穷举，SPRITE 有界核验保持中立。",
            }
        else:
            sprite = {
                "test": "SPRITE",
                "status": "INFEASIBLE_EXACT",
                "feasible": False,
                "exact_proof": True,
                "bounds_scaled": [s_min_int * k_int, s_max_int * k_int],
                "witness_vector": None,
                "reason_zh": "因前置 GRIM/GRIMMER 未检出兼容的 (S, sum(y_i^2)) 组合，无法在给定有界区间内重构整数分布。",
            }

    # Strip private internal ranges before serializing
    if grimmer is not None:
        grimmer_public = {k: v for k, v in grimmer.items() if k != "_feasible_pair_ranges"}
    else:
        grimmer_public = None

    # Conservative overall status synthesis (NEVER promote unproven/budget-limited SPRITE to GRANULARITY_MISMATCH!)
    statuses = [grim["status"]]
    if grimmer_public is not None:
        statuses.append(grimmer_public["status"])
    if sprite is not None and sprite.get("status") == "INFEASIBLE_EXACT" and sprite.get("exact_proof"):
        statuses.append(GRIM_STATUS_MISMATCH)

    if GRIM_STATUS_MISMATCH in statuses:
        overall = GRIM_STATUS_MISMATCH
    elif GRIM_STATUS_INCONCLUSIVE_DOMAIN in statuses:
        overall = GRIM_STATUS_INCONCLUSIVE_DOMAIN
    elif GRIM_STATUS_ROUNDING_DEPENDENT in statuses:
        overall = GRIM_STATUS_ROUNDING_DEPENDENT
    else:
        overall = GRIM_STATUS_CONSISTENT

    # Strictly neutral 3-part mathematical explanation (0 accusatory wording, 0 motive speculation)
    obs_parts = [f"输入统计摘要：均值={grim['reported_mean']}（精度来源：{grim['decimals_source']}），N={grim['n']}（粒度 1/{grim['items_per_scale']}）"]
    if grimmer_public is not None:
        obs_parts.append(f"{grimmer_public['dispersion_kind']}={grimmer_public['reported_dispersion']}")
    if s_min_int is not None and s_max_int is not None:
        obs_parts.append(f"有界量表=[{s_min_int}, {s_max_int}]")
    observation_zh = "，".join(obs_parts) + "。"

    if overall == GRIM_STATUS_CONSISTENT:
        math_zh = (
            "在整数粒度约束下，存在合法整数和 S"
            + ("及满足奇偶同余与下界约束的整数平方和" if grimmer_public is not None else "")
            + ("，且已在给定边界内确定性构造出可行整数分布样本" if (sprite is not None and sprite["feasible"]) else "")
            + "，在四舍五入与银行家舍入口径下均与报告值一致。"
        )
        if sprite is not None and sprite.get("status") == GRIM_STATUS_INCONCLUSIVE_BUDGET:
            math_zh += "（注：SPRITE 有界候选组合超出单次搜索预算，未穷举完毕，已保留前置 GRIM/GRIMMER 一致结论。）"
        elif not grim["in_effective_domain"]:
            math_zh += f"（注：当前 N×k={grim['effective_denominator']} 超过 10^{grim['decimals']}，GRIM 均值检验在此小数位数下不具排他区分力。）"
    elif overall == GRIM_STATUS_INCONCLUSIVE_DOMAIN:
        math_zh = (
            f"当前合法候选整数和域包含 {grim['feasible_sums_total_count']:,} 个整数和，超出安全穷举上限，"
            "按防误报原则标记为域过宽待核，不作不相容判定。"
        )
    elif overall == GRIM_STATUS_ROUNDING_DEPENDENT:
        math_zh = (
            "存在数学上相容的整数统计组合，但其与报告值的一致性取决于具体舍入惯例（四舍五入 Round-Half-Up 与银行家舍入 Round-Half-Even）"
            "或方差分母口径（样本 N-1 与总体 N），属常见软件实现差异边界。"
        )
    else:
        math_zh = (
            f"在假设全部观测值为粒度 1/{grim['items_per_scale']} 的整数计数或量表得分的前提下，"
            "已穷举全部合法整数和并同时兼容四舍五入与银行家舍入"
            + ("以及样本 N-1 与总体 N 两种方差分母口径" if grimmer_public is not None else "")
            + "，未检出可精确导出报告数值的整数组合"
            + (f"（均值最近可达区间：[{grim['nearest_lower_mean_rounded_half_up']}, {grim['nearest_upper_mean_rounded_half_up']}]）。" if grim["status"] == GRIM_STATUS_MISMATCH else "。")
        )

    alt_explanations = [
        "若实际参与计算的样本存在缺失值剔除、加权平均、非整数变换（如对数或标准化）或复测均值聚合，整数粒度假设即不适用。",
        "不同统计软件（Excel、GraphPad Prism、SPSS、R、Python）在分母口径（N-1 vs N）与浮点显示舍入上可能存在边界差异。",
        "印刷或排版阶段的笔误或截断（Truncate）亦可能导致末位差异，任何核对结论须以作者原始数据记录为准。",
    ]

    summary_en = (
        f"Status={overall}; Mean={grim['reported_mean']} (N={grim['n']}, k={grim['items_per_scale']}, decimals_source={grim['decimals_source']})"
        + (f", {grimmer_public['dispersion_kind']}={grimmer_public['reported_dispersion']}" if grimmer_public is not None else "")
        + ". Objective mathematical granularity check only; verify against primary data and non-integer/missing-value workflows."
    )

    return {
        "label": label.strip(),
        "status": overall,
        "decimals_source": grim["decimals_source"],
        "epistemic_tier": "OBSERVED",
        "grim": grim,
        "grimmer": grimmer_public,
        "sprite": sprite,
        "explanation": {
            "observation_zh": observation_zh,
            "mathematical_basis_zh": math_zh,
            "alternative_explanations_zh": alt_explanations,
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

    hmap = {h: _norm(h) for h in reader.fieldnames if h}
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

        # Preserve raw strings so strict integer validation catches e.g. n='10.9' as INPUT_ERROR per row!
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
