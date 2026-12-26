# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic verifier for ClinicalTrials.gov v2 JSON & clinical trial summary tables (`clinical_verify`).

Pure Python >= 3.10 standard library (`decimal`, `json`, `re`, `pathlib`) only:
  1. Fixed-denominator ($N$) participant count/percentage dual-rounding (`ROUND_HALF_UP` & IEEE-754
     `ROUND_HALF_EVEN`) feasible lattice verification, with automatic filtering of continuous `MEAN`
     percentage metrics (e.g., LVEF %, HbA1c %, percent change from baseline) to prevent false alarms.
  2. Demographic and study-arm additive closure verification (e.g., `Female + Male == N_arm` and
     `Arm_1 + ... + Arm_M == Total`).
  3. Discrete integer clinical rating-scale mean `GRIM`/`GRIMMER` verification with automatic exemption
     and candidate-$k$ annotation for composite multi-item / transformed scales (e.g., SF-36, QLQ-C30,
     EQ-5D, WOMAC, or prorated $27/30$-item instruments).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.grim import (
    GRIM_STATUS_CONSISTENT,
    GRIM_STATUS_INCONCLUSIVE_BUDGET,
    GRIM_STATUS_INCONCLUSIVE_DOMAIN,
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_POPULATION_SD_ONLY,
    GRIM_STATUS_RANGE_INFEASIBLE,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    GRIM_STATUS_UNINFORMATIVE,
    _ceil_div,
    _intersect_interval,
    _union_interval,
    check_grim,
    check_grim_grimmer_sprite,
    rounding_preimage_numerators,
)
from truthlens_openaudit.ooxml import MAX_UPLOAD_FILE_BYTES, SourceSecurityError, sha256_bytes
from truthlens_openaudit.stat_verify import reg_incomplete_beta
from truthlens_openaudit.table_reconcile import parse_grid_from_text

CLINICAL_STATUS_CONSISTENT = "CONSISTENT_CLINICAL_SUMMARY"
CLINICAL_STATUS_DISCREPANCY = "CLINICAL_ARITHMETIC_DISCREPANCY"
CLINICAL_STATUS_INCONCLUSIVE = "INCONCLUSIVE_NO_ELIGIBLE_CLINICAL_METRICS"

_PCT_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_HEADER_N_RE = re.compile(r"\(\s*[nN]\s*=\s*([0-9][0-9,]*)\s*\)|\b[nN]\s*=\s*([0-9][0-9,]*)\b")
_COUNT_PCT_CELL_RE = re.compile(
    r"^\s*(\d[\d,]*)(?:\s*/\s*(\d[\d,]*))?\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*\)\s*$"
)
_STANDALONE_PCT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*%\s*$")
_MEAN_PM_SD_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-|\+-)\s*(\d+(?:\.\d+)?)\s*$")
_MEAN_PAREN_SD_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*$")

_CONTINUOUS_PCT_PARAM_TYPES = frozenset(
    {"MEAN", "MEDIAN", "LEAST_SQUARES_MEAN", "GEOMETRIC_MEAN", "LOG_MEAN"}
)
_CONTINUOUS_PCT_KEYWORDS: tuple[str, ...] = (
    "hba1c",
    "a1c",
    "lvef",
    "ejection fraction",
    "fev1",
    "fvc",
    "spo2",
    "oxygen saturation",
    "hematocrit",
    "body fat",
    "percent change",
    "% change",
    "percentage change",
    "change from baseline",
    "relative change",
    "bioavailability",
    "stenosis",
    "time in range",
    "per participant",
    "per subject",
    "per patient",
    "calculated estimate",
)
_DERIVED_OR_IMPUTED_PCT_KEYWORDS: tuple[str, ...] = (
    "multiple imputation",
    "multiply imputed",
    "imputed",
    "imputation",
    "rubin's rule",
    "rubin’s rule",
    "cmh",
    "cochran-mantel-haenszel",
    "mice",
    "mmrm",
    "kaplan-meier",
    "kaplan–meier",
    "kaplan meier",
    "km estimate",
    "actuarial",
    "progression-free",
    "progression free",
    "disease-free",
    "disease free",
    "event-free",
    "event free",
    "relapse-free",
    "relapse free",
    "freedom from",
    "pfs",
    "dfs",
    "efs",
    "overall survival",
    "survival rate",
    "cumulative incidence",
    "recurrence",
    "failure rate",
    "sensitivity",
    "specificity",
    "positive predictive value",
    "negative predictive value",
    "ppv",
    "npv",
    "diagnostic accuracy",
    "likelihood ratio",
)
_CONTINUOUS_UNIT_KEYWORDS: tuple[str, ...] = (
    "mg/dl",
    "mmol/l",
    "mmhg",
    "kg/m",
    "kg",
    "cm",
    "ml/min",
    "ml",
    "ng/ml",
    "pg/ml",
    "iu/l",
    "u/l",
    "seconds",
    "minutes",
    "hours",
    "months",
    "years",
    "weeks",
)
_DISCRETE_SCALE_KEYWORDS: tuple[str, ...] = (
    "score",
    "scale",
    "rating",
    "nrs",
    "mrs",
    "rankin",
    "apgar",
    "nyha",
    "ecog",
    "mmse",
    "ham-d",
    "hamd",
    "madrs",
    "phq-9",
    "gad-7",
    "nihss",
    "edss",
    "episode",
    "attack",
    "relapse",
    "seizure",
    "visit",
    "hospitalization",
)
_COMPOSITE_SCALE_KEYWORDS: tuple[str, ...] = (
    "sf-36",
    "sf36",
    "sf-12",
    "sf12",
    "eq-5d",
    "eq5d",
    "qlq-c30",
    "eortc",
    "womac",
    "koos",
    "promis",
    "adas-cog",
    "adascog",
    "composite",
    "subscale",
    "domain mean",
    "transformed",
    "normalized",
    "prorated",
    "t-score",
    "utility",
    "27/30",
    "27-item",
    "30-item",
)
_EXHAUSTIVE_PARTITION_KEYWORDS: tuple[str, ...] = (
    "sex",
    "gender",
    "ethnicity",
    "age, categorical",
    "age group",
    "age category",
    "randomization stratum",
    "allocation",
)
_TOTAL_ARM_NAMES = frozenset({"total", "all", "overall", "all participants", "all patients", "combined"})
_SEX_CATEGORY_NAMES = frozenset({"female", "male", "women", "men", "unknown", "not reported", "undifferentiated", "other"})

CLINICAL_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Modified intention-to-treat (mITT), per-protocol, or endpoint-specific evaluable denominators (n_eval < N_enrolled) shift exact responder percentage lattices when per-measure missingness is not listed inline.",
    "Continuous physiological or biochemical metrics denominated in percent (e.g., LVEF %, HbA1c %, or mean % change from baseline) represent continuous averages rather than integer k/N responder proportions.",
    "Composite multi-item clinical instruments (e.g., SF-36, EORTC QLQ-C30 0–100 linear transformations, WOMAC, or prorated 27/30-item subscales) produce non-integer participant scores that legitimately depart from single-item (k=1) GRIM lattices.",
    "Multi-response baseline categories (check-all-that-apply race or medical-history comorbidities) or unreported missing-data rows need not sum to 100% of enrolled arm size N.",
)


def _count_decimal_places(num_str: str) -> int:
    s = num_str.strip()
    if "." not in s:
        return 0
    return len(s.split(".", 1)[1])


def _parse_pos_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    s = str(raw).strip().replace(",", "")
    if not s.isdigit():
        return None
    val = int(s)
    return val if val <= 100_000_000 else None


def is_continuous_percentage_measure(
    title: str,
    *,
    param_type: str = "",
    unit: str = "",
    has_spread: bool = False,
) -> bool:
    """Return True if a `%`-denominated clinical metric is a continuous mean/median rather than `k/N * 100`."""
    pt = param_type.strip().upper()
    if pt in _CONTINUOUS_PCT_PARAM_TYPES:
        return True
    low_t = f"{title} {unit}".lower()
    if any(kw in low_t for kw in _CONTINUOUS_PCT_KEYWORDS):
        return True
    if has_spread and ("mean" in low_t or "median" in low_t or "sd" in low_t or "se" in low_t):
        return True
    return False


def is_derived_or_imputed_percentage_endpoint(
    title: str,
    *,
    description: str = "",
    population_description: str = "",
    class_title: str = "",
) -> bool:
    """Return True if a `%` endpoint uses Multiple Imputation, Kaplan-Meier, or Sensitivity/Specificity/PPV/NPV."""
    blob = f"{title} {class_title} {description} {population_description}".lower()
    if any(kw in blob for kw in _DERIVED_OR_IMPUTED_PCT_KEYWORDS):
        if re.search(r"\b(?:ppv|npv)\b", blob) or any(
            kw in blob for kw in _DERIVED_OR_IMPUTED_PCT_KEYWORDS if kw not in ("ppv", "npv")
        ):
            return True
    return False


def clopper_pearson_95_ci(k: int, n: int, *, alpha: float = 0.05) -> tuple[float, float]:
    """Compute exact two-sided `(1 - alpha)` Clopper-Pearson binomial confidence interval in `[0, 100]`%."""
    if n <= 0 or k < 0 or k > n:
        raise ValueError(f"Invalid binomial parameters k={k}, n={n}")
    half_a = 0.5 * alpha
    if k == 0:
        lo = 0.0
    else:
        a_lo, b_lo = float(k), float(n - k + 1)
        x_lo, x_hi = 0.0, 1.0
        for _ in range(60):
            mid = 0.5 * (x_lo + x_hi)
            if reg_incomplete_beta(mid, a_lo, b_lo) < half_a:
                x_lo = mid
            else:
                x_hi = mid
        lo = 50.0 * (x_lo + x_hi)

    if k == n:
        hi = 100.0
    else:
        a_hi, b_hi = float(k + 1), float(n - k)
        x_lo, x_hi = 0.0, 1.0
        target = 1.0 - half_a
        for _ in range(60):
            mid = 0.5 * (x_lo + x_hi)
            if reg_incomplete_beta(mid, a_hi, b_hi) < target:
                x_lo = mid
            else:
                x_hi = mid
        hi = 50.0 * (x_lo + x_hi)
    return (lo, hi)


def solve_clopper_pearson_candidates(
    pct_str: str,
    ci_low_str: str,
    ci_high_str: str,
    *,
    reported_n: int,
    n_radius: int = 25,
) -> list[dict[str, Any]]:
    """Find nearby `(k, N_alt)` pairs matching `(pct_str, ci_low_str, ci_high_str)` under exact Clopper-Pearson."""
    p_clean = pct_str.strip().rstrip("%").strip()
    lo_clean = ci_low_str.strip().rstrip("%").strip()
    hi_clean = ci_high_str.strip().rstrip("%").strip()
    if not (_PCT_NUM_RE.match(p_clean) and _PCT_NUM_RE.match(lo_clean) and _PCT_NUM_RE.match(hi_clean)):
        return []
    d_p = _count_decimal_places(p_clean)
    d_lo = _count_decimal_places(lo_clean)
    d_hi = _count_decimal_places(hi_clean)
    p_val, lo_val, hi_val = float(p_clean), float(lo_clean), float(hi_clean)
    tol_p = 0.5 * (10.0 ** (-d_p)) + 1e-9
    tol_lo = 0.5 * (10.0 ** (-d_lo)) + 1e-6
    tol_hi = 0.5 * (10.0 ** (-d_hi)) + 1e-6

    matches: list[dict[str, Any]] = []
    if reported_n > 10_000_000:
        return []
    n_lo = max(2, reported_n - n_radius)
    n_hi = min(10_000_000, reported_n + n_radius)
    for n_cand in range(n_lo, n_hi + 1):
        k_est = round(n_cand * p_val / 100.0)
        for k_cand in range(max(0, k_est - 1), min(n_cand, k_est + 1) + 1):
            pct_exact = 100.0 * k_cand / n_cand
            if abs(pct_exact - p_val) > tol_p:
                continue
            ci_l, ci_u = clopper_pearson_95_ci(k_cand, n_cand)
            if abs(ci_l - lo_val) <= tol_lo and abs(ci_u - hi_val) <= tol_hi:
                matches.append(
                    {
                        "k": k_cand,
                        "n": n_cand,
                        "exact_pct": round(pct_exact, 4),
                        "clopper_pearson_95_ci": [round(ci_l, 4), round(ci_u, 4)],
                    }
                )
    matches.sort(key=lambda m: abs(m["n"] - reported_n))
    return matches[:5]


def is_composite_multi_item_scale(title: str, *, unit: str = "", description: str = "") -> bool:
    """Return True if title/unit/description denotes a composite multi-item, prorated, or transformed scale."""
    blob = f"{title} {unit} {description}".lower()
    if any(kw in blob for kw in _COMPOSITE_SCALE_KEYWORDS):
        return True
    if re.search(r"\b\d+\s*/\s*\d+\s*(?:item|point|score|scale)", blob):
        return True
    if re.search(r"\b(?:[2-9]|\d{2,})\s*-\s*item\b", blob) and ("mean" in blob or "average" in blob or "subscale" in blob):
        return True
    return False


def is_discrete_clinical_scale(title: str, *, unit: str = "", description: str = "") -> bool:
    """Return True if a MEAN measure represents a discrete rating scale or integer clinical count."""
    blob = f"{title} {unit} {description}".lower()
    if any(u in blob for u in _CONTINUOUS_UNIT_KEYWORDS):
        return False
    return any(kw in blob for kw in _DISCRETE_SCALE_KEYWORDS)


def check_percentage_lattice(
    pct_str: str,
    denom_n: int,
    *,
    count_k: int | None = None,
) -> dict[str, Any]:
    """Verify dual-rounding (`ROUND_HALF_UP` & `ROUND_HALF_EVEN`) feasibility of `pct_str` under integer `denom_n`."""
    clean = pct_str.strip().rstrip("%").strip()
    if denom_n <= 0 or not _PCT_NUM_RE.match(clean):
        return {
            "status": "INPUT_ERROR",
            "consistent": False,
            "denom_n": denom_n,
            "reported_pct": clean,
        }

    d = _count_decimal_places(clean)
    try:
        p_dec = Decimal(clean)
    except InvalidOperation:
        return {"status": "INPUT_ERROR", "consistent": False, "denom_n": denom_n, "reported_pct": clean}

    if p_dec < Decimal(0) or p_dec > Decimal(100):
        return {
            "status": "PERCENTAGE_OUT_OF_RANGE",
            "consistent": False,
            "denom_n": denom_n,
            "reported_pct": clean,
        }

    quant = Decimal(1) if d == 0 else (Decimal(10) ** (-d))
    ten_d = 10 ** d
    informative = denom_n < (100 * ten_d)

    with localcontext() as ctx:
        ctx.prec = 50
        if count_k is not None:
            if count_k < 0 or count_k > denom_n:
                return {
                    "status": "PERCENTAGE_LATTICE_MISMATCH",
                    "consistent": False,
                    "informative": True,
                    "denom_n": denom_n,
                    "count_k": count_k,
                    "reported_pct": clean,
                    "half_up_ok": False,
                    "half_even_ok": False,
                    "feasible_counts_any": [],
                }
            exact_pct = (Decimal(100) * Decimal(count_k)) / Decimal(denom_n)
            up_ok = exact_pct.quantize(quant, rounding=ROUND_HALF_UP) == p_dec
            ev_ok = exact_pct.quantize(quant, rounding=ROUND_HALF_EVEN) == p_dec
            if up_ok and ev_ok:
                st = "CONSISTENT"
            elif up_ok or ev_ok:
                st = "ROUNDING_DEPENDENT"
            else:
                st = "PERCENTAGE_LATTICE_MISMATCH"
            return {
                "status": st,
                "consistent": up_ok or ev_ok,
                "informative": True,
                "denom_n": denom_n,
                "count_k": count_k,
                "reported_pct": clean,
                "exact_pct": f"{exact_pct:.6f}",
                "half_up_ok": up_ok,
                "half_even_ok": ev_ok,
                "feasible_counts_any": [count_k] if (up_ok or ev_ok) else [],
            }

        # Exact O(1) rational pre-image for 100 * k / denom_n under ROUND_HALF_UP and ROUND_HALF_EVEN
        m_int = int((p_dec * Decimal(ten_d)).to_integral_value(rounding=ROUND_HALF_EVEN))
        mode_rngs: dict[str, tuple[int, int] | None] = {}
        for em in ("half_up", "half_even"):
            a_lo, a_hi, lo_c, hi_c, den = rounding_preimage_numerators(m_int, d, em)
            den_k = 100 * den
            k_lo = _ceil_div(a_lo * denom_n, den_k) if lo_c else _ceil_div(a_lo * denom_n + 1, den_k)
            k_hi = (a_hi * denom_n) // den_k if hi_c else (a_hi * denom_n - 1) // den_k
            mode_rngs[em] = _intersect_interval((k_lo, k_hi), (0, denom_n))

        rng_hu = mode_rngs["half_up"]
        rng_he = mode_rngs["half_even"]
        rng_any = _union_interval(rng_hu, rng_he)
        up_ok_b = rng_hu is not None
        ev_ok_b = rng_he is not None

        if rng_any is None:
            any_hits: list[int] = []
            total_cnt = 0
        else:
            total_cnt = rng_any[1] - rng_any[0] + 1
            if total_cnt <= 50:
                s_set: set[int] = set()
                if rng_hu is not None:
                    s_set.update(range(rng_hu[0], rng_hu[1] + 1))
                if rng_he is not None:
                    s_set.update(range(rng_he[0], rng_he[1] + 1))
                any_hits = sorted(s_set)
                total_cnt = len(any_hits)
            else:
                any_hits = [rng_any[0], (rng_any[0] + rng_any[1]) // 2, rng_any[1]]

        if not (up_ok_b or ev_ok_b):
            st = "PERCENTAGE_LATTICE_MISMATCH"
        elif not informative:
            st = "UNINFORMATIVE"
        elif up_ok_b and ev_ok_b:
            st = "CONSISTENT"
        else:
            st = "ROUNDING_DEPENDENT"

        k_floor = max(0, min(denom_n, (m_int * denom_n) // (100 * ten_d)))
        k_ceil = min(denom_n, k_floor + 1)
        nearest_k = min(
            (k_floor, k_ceil),
            key=lambda kv: abs((Decimal(100) * Decimal(kv)) / Decimal(denom_n) - p_dec),
        )
        nearest_pct = (Decimal(100) * Decimal(nearest_k)) / Decimal(denom_n)
        return {
            "status": st,
            "consistent": bool(up_ok_b or ev_ok_b),
            "informative": informative,
            "denom_n": denom_n,
            "reported_pct": clean,
            "half_up_ok": up_ok_b,
            "half_even_ok": ev_ok_b,
            "feasible_counts_total_count": total_cnt,
            "feasible_counts_any": any_hits,
            "nearest_integer_k": nearest_k,
            "nearest_exact_pct": f"{nearest_pct:.4f}",
        }


def check_subgroup_closure(
    category_counts: Sequence[int],
    expected_total: int,
    *,
    label: str = "",
) -> dict[str, Any]:
    """Verify exact integer additive closure across mutually exclusive demographic/arm counts."""
    observed_sum = sum(int(c) for c in category_counts)
    ok = observed_sum == int(expected_total)
    return {
        "label": label,
        "status": "CONSISTENT" if ok else "SUBGROUP_CLOSURE_MISMATCH",
        "consistent": ok,
        "category_counts": [int(c) for c in category_counts],
        "observed_sum": observed_sum,
        "expected_total": int(expected_total),
        "delta": observed_sum - int(expected_total),
    }


def check_percentage_partition_closure(
    pct_strs: Sequence[str],
    *,
    label: str = "",
) -> dict[str, Any]:
    """Verify that mutually exclusive category percentages sum to `100%` within dual-rounding bounds."""
    if len(pct_strs) < 2:
        return {"label": label, "status": "SKIPPED", "consistent": True}
    with localcontext() as ctx:
        ctx.prec = 50
        vals: list[Decimal] = []
        rad = Decimal(0)
        for raw in pct_strs:
            clean = raw.strip().rstrip("%").strip()
            if not _PCT_NUM_RE.match(clean):
                return {"label": label, "status": "INPUT_ERROR", "consistent": False}
            d = _count_decimal_places(clean)
            vals.append(Decimal(clean))
            rad += Decimal("0.5") * (Decimal(1) if d == 0 else Decimal(10) ** (-d))
        total_p = sum(vals, Decimal(0))
        ok = (Decimal(100) - rad) <= total_p <= (Decimal(100) + rad)
        return {
            "label": label,
            "status": "CONSISTENT" if ok else "SUBGROUP_PCT_SUM_MISMATCH",
            "consistent": ok,
            "sum_pct": str(total_p),
            "feasible_sum_interval": [str(Decimal(100) - rad), str(Decimal(100) + rad)],
        }


def evaluate_clinical_scale_grim(
    mean_str: str,
    n: int,
    *,
    title: str = "",
    unit: str = "",
    description: str = "",
    sd_str: str | None = None,
    dispersion_kind: str = "SD",
    items_per_scale: int | None = None,
) -> dict[str, Any]:
    """Run discrete rating-scale `GRIM`/`GRIMMER` check with automatic composite multi-item scale exemption."""
    clean_mean = mean_str.strip()
    if items_per_scale is None and is_composite_multi_item_scale(title, unit=unit, description=description):
        return {
            "status": "EXEMPT_COMPOSITE_MULTI_ITEM_SCALE",
            "exempt": True,
            "consistent": True,
            "title": title,
            "mean": clean_mean,
            "n": n,
            "reason": "Composite multi-item, prorated, or linearly transformed clinical scale.",
        }

    k_use = items_per_scale if (items_per_scale is not None and items_per_scale >= 1) else 1
    clean_sd = sd_str.strip() if (sd_str and _PCT_NUM_RE.match(sd_str.strip())) else None
    try:
        res = check_grim_grimmer_sprite(
            mean=clean_mean,
            n=n,
            dispersion=clean_sd,
            dispersion_kind=dispersion_kind,
            items_per_scale=k_use,
        )
    except Exception as exc:
        return {
            "status": "SKIPPED_N_ABOVE_ENGINE_LIMIT",
            "grim_raw_status": "ENGINE_LIMIT",
            "exempt": False,
            "consistent": False,
            "uninformative": True,
            "population_sd_only": False,
            "title": title,
            "mean": clean_mean,
            "sd": clean_sd,
            "n": n,
            "items_per_scale": k_use,
            "isolated_warning": str(exc),
            "composite_scale_candidate_k": [],
        }

    st = res["status"]
    is_mismatch = st in {GRIM_STATUS_MISMATCH, GRIM_STATUS_RANGE_INFEASIBLE}
    is_pop_only = st == GRIM_STATUS_POPULATION_SD_ONLY
    is_uninf = st in {GRIM_STATUS_UNINFORMATIVE, GRIM_STATUS_INCONCLUSIVE_DOMAIN, GRIM_STATUS_INCONCLUSIVE_BUDGET}
    is_strict_consistent = st in {GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT}

    cand_ks: list[int] = []
    if is_mismatch and k_use == 1 and n <= 500:
        for k_cand in range(2, 31):
            g_c = check_grim(clean_mean, n, items_per_scale=k_cand)
            if g_c["status"] in (GRIM_STATUS_CONSISTENT, GRIM_STATUS_ROUNDING_DEPENDENT):
                cand_ks.append(k_cand)
                if len(cand_ks) >= 5:
                    break

    if is_strict_consistent:
        pub_st = "CONSISTENT"
    elif is_pop_only:
        pub_st = "POPULATION_SD_ONLY"
    elif is_uninf:
        pub_st = "UNINFORMATIVE"
    else:
        pub_st = "SCALE_GRIM_DISCREPANCY"

    return {
        "status": pub_st,
        "grim_raw_status": st,
        "exempt": False,
        "consistent": is_strict_consistent,
        "uninformative": is_uninf,
        "population_sd_only": is_pop_only,
        "title": title,
        "mean": clean_mean,
        "sd": clean_sd,
        "n": n,
        "items_per_scale": k_use,
        "composite_scale_candidate_k": cand_ks,
    }


def _extract_group_denoms(denoms_list: list[dict[str, Any]], *, allow_any_unit: bool = False) -> dict[str, int]:
    out: dict[str, int] = {}
    for d_obj in denoms_list or []:
        units = str(d_obj.get("units") or "").strip().lower()
        if not allow_any_unit and units and not any(
            u in units for u in ("participant", "subject", "patient", "eye", "analyzed", "evaluable")
        ):
            continue
        for c_item in d_obj.get("counts") or []:
            gid = str(c_item.get("groupId") or "")
            v_int = _parse_pos_int(c_item.get("value"))
            if gid and v_int is not None and v_int > 0:
                out[gid] = v_int
    if not out:
        for d_obj in denoms_list or []:
            for c_item in d_obj.get("counts") or []:
                gid = str(c_item.get("groupId") or "")
                v_int = _parse_pos_int(c_item.get("value"))
                if gid and v_int is not None and v_int > 0:
                    out[gid] = v_int
    return out


def _identify_total_and_arm_gids(groups: list[dict[str, Any]]) -> tuple[str | None, list[str]]:
    if len(groups) < 3:
        return None, [str(g.get("id") or "") for g in groups if g.get("id")]
    total_gid: str | None = None
    arm_gids: list[str] = []
    for g in groups:
        gid = str(g.get("id") or "")
        gtitle = str(g.get("title") or "").strip().lower()
        if not gid:
            continue
        if gtitle in _TOTAL_ARM_NAMES and total_gid is None:
            total_gid = gid
        else:
            arm_gids.append(gid)
    return total_gid, arm_gids


def _audit_single_ctgov_study(study: dict[str, Any], acc: dict[str, Any]) -> None:
    proto = study.get("protocolSection") if isinstance(study.get("protocolSection"), dict) else {}
    id_mod = proto.get("identificationModule") if isinstance(proto.get("identificationModule"), dict) else {}
    nct_id = str(id_mod.get("nctId") or study.get("nctId") or f"Study_{acc['studies_checked'] + 1}")
    res_sec = study.get("resultsSection") if isinstance(study.get("resultsSection"), dict) else study

    acc["studies_checked"] += 1

    # 1. Participant Flow arm-to-Total closure (if Total group present)
    pf_mod = res_sec.get("participantFlowModule")
    if isinstance(pf_mod, dict):
        pf_groups = pf_mod.get("groups") or []
        tot_gid, arm_gids = _identify_total_and_arm_gids(pf_groups)
        if tot_gid and len(arm_gids) >= 2:
            for period in pf_mod.get("periods") or []:
                for ms in period.get("milestones") or []:
                    m_type = str(ms.get("type") or "Milestone")
                    ach = {
                        str(a.get("groupId") or ""): _parse_pos_int(a.get("numSubjects"))
                        for a in (ms.get("achievements") or [])
                    }
                    if ach.get(tot_gid) is not None and all(ach.get(ag) is not None for ag in arm_gids):
                        acc["measures_scanned"] += 1
                        chk = check_subgroup_closure(
                            [int(ach[ag]) for ag in arm_gids],  # type: ignore[arg-type]
                            int(ach[tot_gid]),  # type: ignore[arg-type]
                            label=f"{nct_id}::Flow::{m_type}::ArmTotal",
                        )
                        acc["subgroup_closure_checked"] += 1
                        if chk["consistent"]:
                            acc["subgroup_closure_consistent"] += 1
                        else:
                            acc["discrepancies"].append({"nct_id": nct_id, "kind": "FLOW_ARM_CLOSURE", **chk})

    # 2. Baseline Characteristics & Outcome Measures
    measure_bundles: list[tuple[str, list[dict[str, Any]], dict[str, int], list[dict[str, Any]]]] = []
    bc_mod = res_sec.get("baselineCharacteristicsModule")
    if isinstance(bc_mod, dict):
        measure_bundles.append(
            (
                "Baseline",
                bc_mod.get("groups") or [],
                _extract_group_denoms(bc_mod.get("denoms") or []),
                bc_mod.get("measures") or [],
            )
        )
    om_mod = res_sec.get("outcomeMeasuresModule")
    if isinstance(om_mod, dict):
        for om in om_mod.get("outcomeMeasures") or []:
            if isinstance(om, dict):
                measure_bundles.append(
                    (
                        "Outcome",
                        om.get("groups") or [],
                        _extract_group_denoms(om.get("denoms") or []),
                        [om],
                    )
                )

    for sec_kind, sec_groups, sec_denoms, m_list in measure_bundles:
        g_titles = {str(g.get("id") or ""): str(g.get("title") or g.get("id") or "") for g in sec_groups}
        tot_gid, arm_gids = _identify_total_and_arm_gids(sec_groups)

        # Check denominator arm-to-Total closure once per bundle if Total group present
        if tot_gid and len(arm_gids) >= 2 and tot_gid in sec_denoms and all(ag in sec_denoms for ag in arm_gids):
            chk_d = check_subgroup_closure(
                [sec_denoms[ag] for ag in arm_gids],
                sec_denoms[tot_gid],
                label=f"{nct_id}::{sec_kind}::DenomArmTotal",
            )
            acc["subgroup_closure_checked"] += 1
            if chk_d["consistent"]:
                acc["subgroup_closure_consistent"] += 1
            else:
                acc["discrepancies"].append({"nct_id": nct_id, "kind": "DENOM_ARM_CLOSURE", **chk_d})

        for m_obj in m_list:
            if not isinstance(m_obj, dict):
                continue
            acc["measures_scanned"] += 1
            m_title = str(m_obj.get("title") or "Untitled")
            m_desc = str(m_obj.get("description") or "")
            m_pop_desc = str(m_obj.get("populationDescription") or "")
            param_type = str(m_obj.get("paramType") or "").strip().upper()
            disp_type = str(m_obj.get("dispersionType") or "").strip().upper()
            unit = str(m_obj.get("unitOfMeasure") or "").strip()
            unit_low = unit.lower()

            m_denoms = dict(sec_denoms)
            m_denoms.update(_extract_group_denoms(m_obj.get("denoms") or []))

            is_pct_unit = "%" in unit_low or "percent" in unit_low
            is_participant_count = param_type in {"COUNT_OF_PARTICIPANTS", "NUMBER"} and (
                "participant" in unit_low or "subject" in unit_low or "patient" in unit_low or unit_low == ""
            )
            title_low = m_title.lower()
            is_exhaustive_demo = any(kw in title_low for kw in _EXHAUSTIVE_PARTITION_KEYWORDS)

            for cls_obj in m_obj.get("classes") or []:
                if not isinstance(cls_obj, dict):
                    continue
                cls_title = str(cls_obj.get("title") or "")
                # Priority override: class.denoms overrides measure.denoms whenever present
                cls_denoms = dict(m_denoms)
                if cls_obj.get("denoms"):
                    cls_denoms.update(_extract_group_denoms(cls_obj.get("denoms") or [], allow_any_unit=True))
                cats = [c for c in (cls_obj.get("categories") or []) if isinstance(c, dict)]

                # Detect Sex/Gender partition from category titles as well
                cat_names_low = {str(c.get("title") or "").strip().lower() for c in cats if c.get("title")}
                is_sex_cats = bool(cat_names_low) and len(cats) >= 2 and cat_names_low.issubset(_SEX_CATEGORY_NAMES)

                # Track per-group category values for subgroup partition closure
                per_gid_cat_ints: dict[str, list[int]] = {}
                per_gid_cat_pcts: dict[str, list[str]] = {}

                for cat in cats:
                    cat_title = str(cat.get("title") or "")
                    meas_by_gid: dict[str, dict[str, Any]] = {}
                    for meas in cat.get("measurements") or []:
                        if isinstance(meas, dict) and meas.get("groupId"):
                            meas_by_gid[str(meas["groupId"])] = meas

                    # Cross-arm horizontal count closure if Total group present on integer participant counts
                    if is_participant_count and not is_pct_unit and tot_gid and len(arm_gids) >= 2:
                        t_int = _parse_pos_int((meas_by_gid.get(tot_gid) or {}).get("value"))
                        a_ints = [_parse_pos_int((meas_by_gid.get(ag) or {}).get("value")) for ag in arm_gids]
                        if t_int is not None and all(v is not None for v in a_ints):
                            chk_h = check_subgroup_closure(
                                [int(v) for v in a_ints],  # type: ignore[arg-type]
                                t_int,
                                label=f"{nct_id}::{m_title}::{cat_title or 'Count'}::ArmSum",
                            )
                            acc["subgroup_closure_checked"] += 1
                            if chk_h["consistent"]:
                                acc["subgroup_closure_consistent"] += 1
                            else:
                                acc["discrepancies"].append({"nct_id": nct_id, "kind": "ARM_COUNT_CLOSURE", **chk_h})

                    for gid, meas in meas_by_gid.items():
                        val_raw = str(meas.get("value") or "").strip()
                        spread_raw = str(meas.get("spread") or "").strip()
                        if not val_raw or not _PCT_NUM_RE.match(val_raw.rstrip("%").strip()):
                            continue
                        n_denom = cls_denoms.get(gid, 0)
                        g_lbl = g_titles.get(gid, gid)
                        item_lbl = f"{nct_id}::{m_title}::{cat_title}::{g_lbl}".strip(":")

                        # Operator 1: Percentage lattice vs Continuous MEAN / Imputed / KM / Diagnostic ratio filters
                        if is_pct_unit:
                            if is_continuous_percentage_measure(
                                m_title, param_type=param_type, unit=unit, has_spread=bool(spread_raw)
                            ):
                                acc["filtered_continuous_pct_count"] += 1
                                continue
                            if is_derived_or_imputed_percentage_endpoint(
                                m_title,
                                description=m_desc,
                                population_description=m_pop_desc,
                                class_title=cls_title,
                            ):
                                acc["exempt_derived_pct_count"] += 1
                                continue
                            if n_denom >= 1:
                                p_chk = check_percentage_lattice(val_raw, n_denom)
                                acc["percentage_lattice_checked"] += 1
                                if p_chk["status"] == "UNINFORMATIVE":
                                    acc["percentage_lattice_uninformative"] += 1
                                elif p_chk["consistent"]:
                                    acc["percentage_lattice_consistent"] += 1
                                else:
                                    ci_lo = str(meas.get("lowerLimit") or "").strip()
                                    ci_hi = str(meas.get("upperLimit") or "").strip()
                                    cp_cands = (
                                        solve_clopper_pearson_candidates(val_raw, ci_lo, ci_hi, reported_n=n_denom)
                                        if (ci_lo and ci_hi)
                                        else []
                                    )
                                    disc_item: dict[str, Any] = {
                                        "nct_id": nct_id,
                                        "kind": "PERCENTAGE_LATTICE",
                                        "label": item_lbl,
                                        **p_chk,
                                    }
                                    if cp_cands:
                                        disc_item["clopper_pearson_exact_candidates"] = cp_cands
                                    acc["discrepancies"].append(disc_item)
                            per_gid_cat_pcts.setdefault(gid, []).append(val_raw)
                            continue

                        # Collect integer category counts for Operator 2 demographic closure
                        if is_participant_count:
                            v_i = _parse_pos_int(val_raw)
                            if v_i is not None:
                                per_gid_cat_ints.setdefault(gid, []).append(v_i)
                            continue

                        # Operator 3: Discrete clinical rating scale MEAN GRIM & Composite Scale Exemption
                        if param_type == "MEAN" and n_denom >= 2 and is_discrete_clinical_scale(
                            m_title, unit=unit, description=m_desc
                        ):
                            dkind = "SEM" if "ERROR" in disp_type else "SD"
                            sd_pass = spread_raw if ("DEVIATION" in disp_type or "ERROR" in disp_type) else None
                            s_chk = evaluate_clinical_scale_grim(
                                val_raw,
                                n_denom,
                                title=m_title,
                                unit=unit,
                                description=m_desc,
                                sd_str=sd_pass,
                                dispersion_kind=dkind,
                            )
                            if s_chk.get("exempt"):
                                acc["exempt_composite_scale_count"] += 1
                            elif s_chk.get("status") == "SKIPPED_N_ABOVE_ENGINE_LIMIT":
                                acc["isolated_warnings"].append({"nct_id": nct_id, "label": item_lbl, **s_chk})
                            else:
                                acc["scale_grim_checked"] += 1
                                if s_chk["consistent"]:
                                    acc["scale_grim_consistent"] += 1
                                elif s_chk.get("uninformative"):
                                    acc["scale_grim_uninformative"] += 1
                                elif s_chk.get("population_sd_only"):
                                    acc["scale_grim_population_sd_only"] += 1
                                    acc["isolated_warnings"].append({"nct_id": nct_id, "kind": "SCALE_POPULATION_SD_ONLY", "label": item_lbl, **s_chk})
                                else:
                                    acc["discrepancies"].append(
                                        {"nct_id": nct_id, "kind": "CLINICAL_SCALE_GRIM", "label": item_lbl, **s_chk}
                                    )

                # Operator 2: Evaluate exhaustive demographic partition closure (e.g., Sex: Female + Male == N_g)
                if len(cats) >= 2 and (is_exhaustive_demo or is_sex_cats):
                    for gid, c_ints in per_gid_cat_ints.items():
                        if len(c_ints) == len(cats) and gid in cls_denoms:
                            chk_p = check_subgroup_closure(
                                c_ints,
                                cls_denoms[gid],
                                label=f"{nct_id}::{m_title}::{g_titles.get(gid, gid)}",
                            )
                            acc["subgroup_closure_checked"] += 1
                            if chk_p["consistent"]:
                                acc["subgroup_closure_consistent"] += 1
                            else:
                                acc["discrepancies"].append(
                                    {"nct_id": nct_id, "kind": "DEMOGRAPHIC_PARTITION_CLOSURE", **chk_p}
                                )
                    for gid, c_pcts in per_gid_cat_pcts.items():
                        if len(c_pcts) == len(cats):
                            chk_pp = check_percentage_partition_closure(
                                c_pcts,
                                label=f"{nct_id}::{m_title}::{g_titles.get(gid, gid)}::PctSum",
                            )
                            if chk_pp["status"] != "SKIPPED":
                                acc["subgroup_closure_checked"] += 1
                                if chk_pp["consistent"]:
                                    acc["subgroup_closure_consistent"] += 1
                                else:
                                    acc["discrepancies"].append(
                                        {"nct_id": nct_id, "kind": "DEMOGRAPHIC_PCT_CLOSURE", **chk_pp}
                                    )

    # 3. Adverse Events summary bounds (`numAffected <= numAtRisk`)
    ae_mod = res_sec.get("adverseEventsModule")
    if isinstance(ae_mod, dict):
        for eg in ae_mod.get("eventGroups") or []:
            if not isinstance(eg, dict):
                continue
            eg_id = str(eg.get("title") or eg.get("id") or "Arm")
            for a_key, r_key, tag in [
                ("seriousNumAffected", "seriousNumAtRisk", "SeriousAE"),
                ("otherNumAffected", "otherNumAtRisk", "OtherAE"),
            ]:
                n_aff = _parse_pos_int(eg.get(a_key))
                n_risk = _parse_pos_int(eg.get(r_key))
                if n_aff is not None and n_risk is not None and n_risk > 0:
                    acc["measures_scanned"] += 1
                    acc["subgroup_closure_checked"] += 1
                    if n_aff <= n_risk:
                        acc["subgroup_closure_consistent"] += 1
                    else:
                        acc["discrepancies"].append(
                            {
                                "nct_id": nct_id,
                                "kind": "ADVERSE_EVENT_EXCEEDS_AT_RISK",
                                "label": f"{nct_id}::{tag}::{eg_id}",
                                "num_affected": n_aff,
                                "num_at_risk": n_risk,
                            }
                        )


def _new_accumulator() -> dict[str, Any]:
    return {
        "studies_checked": 0,
        "measures_scanned": 0,
        "percentage_lattice_checked": 0,
        "percentage_lattice_consistent": 0,
        "percentage_lattice_uninformative": 0,
        "filtered_continuous_pct_count": 0,
        "exempt_derived_pct_count": 0,
        "subgroup_closure_checked": 0,
        "subgroup_closure_consistent": 0,
        "scale_grim_checked": 0,
        "scale_grim_consistent": 0,
        "scale_grim_uninformative": 0,
        "scale_grim_population_sd_only": 0,
        "exempt_composite_scale_count": 0,
        "isolated_warnings": [],
        "discrepancies": [],
    }


def _finalize_clinical_report(acc: dict[str, Any], *, fmt: str, source_name: str, sha256_hex: str | None = None) -> dict[str, Any]:
    total_checks = (
        acc["percentage_lattice_checked"]
        + acc["subgroup_closure_checked"]
        + acc["scale_grim_checked"]
    )
    disc = acc["discrepancies"]
    if (
        total_checks == 0
        and acc["filtered_continuous_pct_count"] == 0
        and acc["exempt_derived_pct_count"] == 0
        and acc["exempt_composite_scale_count"] == 0
    ):
        status = CLINICAL_STATUS_INCONCLUSIVE
    elif disc:
        status = CLINICAL_STATUS_DISCREPANCY
    else:
        status = CLINICAL_STATUS_CONSISTENT

    out: dict[str, Any] = {
        "source": source_name,
        "format": fmt,
        "status": status,
        "studies_checked": acc["studies_checked"],
        "measures_scanned": acc["measures_scanned"],
        "percentage_lattice_checked": acc["percentage_lattice_checked"],
        "percentage_lattice_consistent": acc["percentage_lattice_consistent"],
        "percentage_lattice_uninformative": acc["percentage_lattice_uninformative"],
        "filtered_continuous_pct_count": acc["filtered_continuous_pct_count"],
        "exempt_derived_pct_count": acc["exempt_derived_pct_count"],
        "subgroup_closure_checked": acc["subgroup_closure_checked"],
        "subgroup_closure_consistent": acc["subgroup_closure_consistent"],
        "scale_grim_checked": acc["scale_grim_checked"],
        "scale_grim_consistent": acc["scale_grim_consistent"],
        "scale_grim_uninformative": acc["scale_grim_uninformative"],
        "scale_grim_population_sd_only": acc["scale_grim_population_sd_only"],
        "exempt_composite_scale_count": acc["exempt_composite_scale_count"],
        "isolated_warnings_count": len(acc["isolated_warnings"]),
        "isolated_warnings": acc["isolated_warnings"],
        "discrepancy_count": len(disc),
        "discrepancies": disc,
        "observed_facts": (
            f"Audited {acc['studies_checked']} clinical study summary record(s) ({acc['measures_scanned']} measure(s)): "
            f"percentage lattice {acc['percentage_lattice_consistent']}/{acc['percentage_lattice_checked']} consistent "
            f"(filtered {acc['filtered_continuous_pct_count']} continuous %-mean and "
            f"{acc['exempt_derived_pct_count']} MI/KM/diagnostic-ratio endpoint(s)), "
            f"subgroup/arm closure {acc['subgroup_closure_consistent']}/{acc['subgroup_closure_checked']} consistent, "
            f"rating-scale GRIM {acc['scale_grim_consistent']}/{acc['scale_grim_checked']} consistent "
            f"(exempted {acc['exempt_composite_scale_count']} composite scale(s))."
        ),
        "mathematical_baseline_tests": (
            "50-digit Decimal closed-interval responder ratio k/N*100 feasibility under ROUND_HALF_UP & ROUND_HALF_EVEN, "
            "exact demographic/arm integer partition closure, and discrete rating-scale GRIM/GRIMMER verification."
        ),
        "benign_explanations": list(CLINICAL_BENIGN_EXPLANATIONS),
    }
    if sha256_hex is not None:
        out["sha256"] = sha256_hex
    return out


def verify_clinical_ctgov_json(
    payload: dict[str, Any] | list[Any],
    *,
    source_name: str = "ctgov_v2.json",
    sha256_hex: str | None = None,
) -> dict[str, Any]:
    """Verify one or more `ClinicalTrials.gov` API v2 study result JSON objects."""
    acc = _new_accumulator()
    if isinstance(payload, list):
        studies = [s for s in payload if isinstance(s, dict)]
    elif isinstance(payload, dict) and isinstance(payload.get("studies"), list):
        studies = [s for s in payload["studies"] if isinstance(s, dict)]
    elif isinstance(payload, dict):
        studies = [payload]
    else:
        studies = []

    for st_obj in studies:
        _audit_single_ctgov_study(st_obj, acc)

    return _finalize_clinical_report(acc, fmt="ctgov_v2_json", source_name=source_name, sha256_hex=sha256_hex)


def verify_clinical_table_text(
    text: str,
    *,
    fmt: str = "auto",
    source_name: str = "clinical_table",
    sha256_hex: str | None = None,
) -> dict[str, Any]:
    """Verify a clinical trial baseline/outcome summary table in Markdown, CSV, or TSV format."""
    if "\x00" in text:
        raise SourceSecurityError(f"NUL byte rejected in clinical summary text {source_name}")

    grid = parse_grid_from_text(text, fmt=fmt, table_index=0)
    acc = _new_accumulator()
    if len(grid) < 2 or len(grid[0]) < 2:
        return _finalize_clinical_report(acc, fmt="clinical_table", source_name=source_name, sha256_hex=sha256_hex)

    acc["studies_checked"] = 1
    headers = [c.strip() for c in grid[0]]
    n_cols = len(headers)

    # Extract per-column arm sample sizes N from headers `(N=120)` or explicit `N` / `Participants` row
    col_denoms: dict[int, int] = {}
    arm_names: dict[int, str] = {}
    total_col: int | None = None
    arm_cols: list[int] = []

    for c_idx in range(1, n_cols):
        hdr = headers[c_idx]
        m_n = _HEADER_N_RE.search(hdr)
        if m_n:
            n_str = m_n.group(1) or m_n.group(2)
            v_n = _parse_pos_int(n_str)
            if v_n is not None and v_n > 0:
                col_denoms[c_idx] = v_n
        clean_arm = _HEADER_N_RE.sub("", hdr).strip(" -–—:()[]*").strip()
        arm_names[c_idx] = clean_arm or f"Col_{c_idx}"
        if clean_arm.lower() in _TOTAL_ARM_NAMES and total_col is None and n_cols >= 4:
            total_col = c_idx
        else:
            arm_cols.append(c_idx)

    start_row = 1
    for r_idx in range(1, min(4, len(grid))):
        row_lbl = grid[r_idx][0].strip().lower()
        if row_lbl in {"n", "participants", "subjects", "patients", "sample size", "randomized", "enrolled"}:
            for c_idx in range(1, min(n_cols, len(grid[r_idx]))):
                v_n = _parse_pos_int(grid[r_idx][c_idx])
                if v_n is not None and v_n > 0:
                    col_denoms[c_idx] = v_n
            if r_idx == 1:
                start_row = 2

    if total_col is not None and len(arm_cols) >= 2 and total_col in col_denoms and all(ac in col_denoms for ac in arm_cols):
        chk_nd = check_subgroup_closure(
            [col_denoms[ac] for ac in arm_cols],
            col_denoms[total_col],
            label=f"{source_name}::HeaderDenom::ArmTotal",
        )
        acc["subgroup_closure_checked"] += 1
        if chk_nd["consistent"]:
            acc["subgroup_closure_consistent"] += 1
        else:
            acc["discrepancies"].append({"kind": "DENOM_ARM_CLOSURE", **chk_nd})

    # Track subgroup category partitions (e.g., `Sex: Female` + `Sex: Male` or section `Sex, n (%)`)
    current_section = ""
    current_section_n_pct = False
    partition_counts: dict[str, dict[int, list[int]]] = {}
    partition_pcts: dict[str, dict[int, list[str]]] = {}

    for r_idx in range(start_row, len(grid)):
        row = grid[r_idx]
        if not row:
            continue
        raw_lbl = row[0].strip()
        if not raw_lbl:
            continue
        data_cells = [row[c].strip() if c < len(row) else "" for c in range(1, n_cols)]
        if all(c == "" for c in data_cells):
            current_section = raw_lbl
            low_sec = raw_lbl.lower()
            current_section_n_pct = ("n (%)" in low_sec) or ("no. (%)" in low_sec)
            continue

        acc["measures_scanned"] += 1
        low_lbl = raw_lbl.lower()
        # Reset active section header once a standalone metric row with its own unit/statistic qualifier begins
        if current_section and (
            any(tok in low_lbl for tok in ("(%)", "mean", "median", "(sd)", "±", "score", "responder", ":"))
            and low_lbl not in _SEX_CATEGORY_NAMES
        ):
            current_section = ""
            current_section_n_pct = False

        row_is_n_pct = ("n (%)" in low_lbl) or ("no. (%)" in low_lbl) or current_section_n_pct
        row_is_mean_sd = ("mean" in low_lbl and ("sd" in low_lbl or "±" in low_lbl or "se" in low_lbl)) or "(sd)" in low_lbl

        # Identify exhaustive demographic partition group key if applicable
        part_group: str | None = None
        if ":" in raw_lbl:
            pfx, sfx = [p.strip() for p in raw_lbl.split(":", 1)]
            if any(kw in pfx.lower() for kw in _EXHAUSTIVE_PARTITION_KEYWORDS) or sfx.lower() in _SEX_CATEGORY_NAMES:
                part_group = pfx
        elif low_lbl in _SEX_CATEGORY_NAMES:
            part_group = current_section or "Sex"
        elif current_section and any(kw in current_section.lower() for kw in _EXHAUSTIVE_PARTITION_KEYWORDS):
            part_group = current_section

        full_title = f"{current_section} {raw_lbl}".strip() if current_section else raw_lbl
        row_arm_counts: dict[int, int] = {}

        for c_idx in range(1, n_cols):
            cell_txt = row[c_idx].strip() if c_idx < len(row) else ""
            if not cell_txt or cell_txt in {"-", "—", "NA", "N/A"}:
                continue
            n_arm = col_denoms.get(c_idx, 0)
            if n_arm == 0:
                m_rn = _HEADER_N_RE.search(full_title)
                if m_rn:
                    rv_n = _parse_pos_int(m_rn.group(1) or m_rn.group(2))
                    if rv_n is not None and rv_n > 0:
                        n_arm = rv_n
            cell_lbl = f"{source_name}::{full_title}::{arm_names.get(c_idx, f'Col_{c_idx}')}"

            # 1. Match `k (p%)`, `k/N_sub (p%)`, or `k (p)` under `n (%)` row
            m_cp = _COUNT_PCT_CELL_RE.match(cell_txt)
            if m_cp and ("%" in cell_txt or row_is_n_pct) and not row_is_mean_sd:
                k_val = _parse_pos_int(m_cp.group(1))
                sub_n = _parse_pos_int(m_cp.group(2)) if m_cp.group(2) else n_arm
                p_str = m_cp.group(3)
                if k_val is not None:
                    row_arm_counts[c_idx] = k_val
                    if part_group is not None:
                        partition_counts.setdefault(part_group, {}).setdefault(c_idx, []).append(k_val)
                    if sub_n and sub_n >= 1:
                        p_chk = check_percentage_lattice(p_str, sub_n, count_k=k_val)
                        acc["percentage_lattice_checked"] += 1
                        if p_chk["consistent"]:
                            acc["percentage_lattice_consistent"] += 1
                        else:
                            acc["discrepancies"].append({"kind": "PERCENTAGE_LATTICE", "label": cell_lbl, **p_chk})
                continue

            # 2. Match standalone `p%` (or numeric under `(%)` row) -> filter continuous `%` means first!
            m_sp = _STANDALONE_PCT_RE.match(cell_txt)
            is_pct_row_hdr = ("(%)" in low_lbl or "percent" in low_lbl) and not row_is_n_pct
            if m_sp or (is_pct_row_hdr and _PCT_NUM_RE.match(cell_txt)):
                p_only = m_sp.group(1) if m_sp else cell_txt
                if is_continuous_percentage_measure(full_title, has_spread=row_is_mean_sd):
                    acc["filtered_continuous_pct_count"] += 1
                    continue
                if is_derived_or_imputed_percentage_endpoint(full_title):
                    acc["exempt_derived_pct_count"] += 1
                    continue
                if n_arm >= 1:
                    p_chk = check_percentage_lattice(p_only, n_arm)
                    acc["percentage_lattice_checked"] += 1
                    if p_chk["status"] == "UNINFORMATIVE":
                        acc["percentage_lattice_uninformative"] += 1
                    elif p_chk["consistent"]:
                        acc["percentage_lattice_consistent"] += 1
                    else:
                        acc["discrepancies"].append({"kind": "PERCENTAGE_LATTICE", "label": cell_lbl, **p_chk})
                if part_group is not None:
                    partition_pcts.setdefault(part_group, {}).setdefault(c_idx, []).append(p_only)
                continue

            # 3. Match `mean ± sd` or `mean (sd)`
            m_pm = _MEAN_PM_SD_RE.match(cell_txt)
            m_pr = _MEAN_PAREN_SD_RE.match(cell_txt) if (not m_pm and row_is_mean_sd) else None
            if m_pm or m_pr:
                mm = m_pm if m_pm is not None else m_pr
                if mm is None:
                    continue
                mean_s, sd_s = mm.group(1), mm.group(2)
                if "%" in full_title or "percent" in full_title.lower():
                    acc["filtered_continuous_pct_count"] += 1
                    continue
                if n_arm >= 2 and is_discrete_clinical_scale(full_title):
                    dkind = "SEM" if ("sem" in low_lbl or "standard error" in low_lbl) else "SD"
                    s_chk = evaluate_clinical_scale_grim(
                        mean_s,
                        n_arm,
                        title=full_title,
                        sd_str=sd_s,
                        dispersion_kind=dkind,
                    )
                    if s_chk.get("exempt"):
                        acc["exempt_composite_scale_count"] += 1
                    elif s_chk.get("status") == "SKIPPED_N_ABOVE_ENGINE_LIMIT":
                        acc["isolated_warnings"].append({"label": cell_lbl, **s_chk})
                    else:
                        acc["scale_grim_checked"] += 1
                        if s_chk["consistent"]:
                            acc["scale_grim_consistent"] += 1
                        elif s_chk.get("uninformative"):
                            acc["scale_grim_uninformative"] += 1
                        elif s_chk.get("population_sd_only"):
                            acc["scale_grim_population_sd_only"] += 1
                            acc["isolated_warnings"].append({"kind": "SCALE_POPULATION_SD_ONLY", "label": cell_lbl, **s_chk})
                        else:
                            acc["discrepancies"].append({"kind": "CLINICAL_SCALE_GRIM", "label": cell_lbl, **s_chk})
                continue

            # 4. Plain integer count under demographic partition or discrete scale mean
            if part_group is not None:
                v_plain = _parse_pos_int(cell_txt)
                if v_plain is not None:
                    row_arm_counts[c_idx] = v_plain
                    partition_counts.setdefault(part_group, {}).setdefault(c_idx, []).append(v_plain)
            elif n_arm >= 2 and _PCT_NUM_RE.match(cell_txt) and is_discrete_clinical_scale(full_title) and "mean" in low_lbl:
                s_chk = evaluate_clinical_scale_grim(cell_txt, n_arm, title=full_title)
                if s_chk.get("exempt"):
                    acc["exempt_composite_scale_count"] += 1
                elif s_chk.get("status") == "SKIPPED_N_ABOVE_ENGINE_LIMIT":
                    acc["isolated_warnings"].append({"label": cell_lbl, **s_chk})
                else:
                    acc["scale_grim_checked"] += 1
                    if s_chk["consistent"]:
                        acc["scale_grim_consistent"] += 1
                    elif s_chk.get("uninformative"):
                        acc["scale_grim_uninformative"] += 1
                    elif s_chk.get("population_sd_only"):
                        acc["scale_grim_population_sd_only"] += 1
                        acc["isolated_warnings"].append({"kind": "SCALE_POPULATION_SD_ONLY", "label": cell_lbl, **s_chk})
                    else:
                        acc["discrepancies"].append({"kind": "CLINICAL_SCALE_GRIM", "label": cell_lbl, **s_chk})

        # Cross-arm horizontal integer count closure for this row if Total column present
        if total_col is not None and len(arm_cols) >= 2 and total_col in row_arm_counts and all(ac in row_arm_counts for ac in arm_cols):
            chk_row_tot = check_subgroup_closure(
                [row_arm_counts[ac] for ac in arm_cols],
                row_arm_counts[total_col],
                label=f"{source_name}::{full_title}::ArmSum",
            )
            acc["subgroup_closure_checked"] += 1
            if chk_row_tot["consistent"]:
                acc["subgroup_closure_consistent"] += 1
            else:
                acc["discrepancies"].append({"kind": "ARM_COUNT_CLOSURE", **chk_row_tot})

    # Evaluate accumulated demographic partition closures (`Female + Male == N_arm`)
    for p_grp, by_col in partition_counts.items():
        for c_idx, c_list in by_col.items():
            if len(c_list) >= 2 and c_idx in col_denoms:
                chk_demo = check_subgroup_closure(
                    c_list,
                    col_denoms[c_idx],
                    label=f"{source_name}::{p_grp}::{arm_names.get(c_idx, f'Col_{c_idx}')}",
                )
                acc["subgroup_closure_checked"] += 1
                if chk_demo["consistent"]:
                    acc["subgroup_closure_consistent"] += 1
                else:
                    acc["discrepancies"].append({"kind": "DEMOGRAPHIC_PARTITION_CLOSURE", **chk_demo})

    for p_grp, by_col_p in partition_pcts.items():
        for c_idx, p_list in by_col_p.items():
            if len(p_list) >= 2:
                chk_dp = check_percentage_partition_closure(
                    p_list,
                    label=f"{source_name}::{p_grp}::{arm_names.get(c_idx, f'Col_{c_idx}')}::PctSum",
                )
                if chk_dp["status"] != "SKIPPED":
                    acc["subgroup_closure_checked"] += 1
                    if chk_dp["consistent"]:
                        acc["subgroup_closure_consistent"] += 1
                    else:
                        acc["discrepancies"].append({"kind": "DEMOGRAPHIC_PCT_CLOSURE", **chk_dp})

    return _finalize_clinical_report(acc, fmt="clinical_table", source_name=source_name, sha256_hex=sha256_hex)


def verify_clinical_trial_summary(
    target: str | Path | dict[str, Any] | list[Any] | None = None,
    *,
    text: str | None = None,
    fmt: str = "auto",
) -> dict[str, Any]:
    """Unified clinical trial summary verifier for `ClinicalTrials.gov` v2 JSON and CSV/TSV/Markdown tables."""
    if isinstance(target, (dict, list)):
        return verify_clinical_ctgov_json(target, source_name="inline_ctgov_json")

    if text is not None:
        raw_b = text.encode("utf-8", errors="replace")
        if len(raw_b) > MAX_UPLOAD_FILE_BYTES:
            raise SourceSecurityError("Inline clinical summary exceeds 32 MiB limit")
        s_trim = text.lstrip()
        if fmt == "json" or (fmt == "auto" and s_trim.startswith(("{", "["))):
            parsed = json.loads(text)
            if not isinstance(parsed, (dict, list)):
                raise ValueError("Clinical JSON root must be an object or array")
            return verify_clinical_ctgov_json(parsed, source_name="inline_json", sha256_hex=sha256_bytes(raw_b))
        norm_text = text.replace("\\n", "\n") if ("\n" not in text and "\\n" in text) else text
        return verify_clinical_table_text(norm_text, fmt=fmt, source_name="inline_table", sha256_hex=sha256_bytes(raw_b))

    if target is None:
        raise ValueError("Provide either 'target' (file path or JSON object) or 'text'")

    p = Path(target)
    if p.is_dir():
        supported_exts = {".json", ".csv", ".tsv", ".md", ".markdown"}
        children = [
            child
            for child in sorted(p.iterdir())
            if not child.is_symlink() and child.is_file() and child.suffix.lower() in supported_exts
        ]
        file_results: list[dict[str, Any]] = []
        cons_f = 0
        disc_f = 0
        inc_f = 0
        err_f = 0
        total_disc_items = 0
        for child in children:
            try:
                f_rep = verify_clinical_trial_summary(child, fmt=fmt)
                file_results.append(f_rep)
                st_f = f_rep.get("status")
                if st_f == CLINICAL_STATUS_CONSISTENT:
                    cons_f += 1
                elif st_f == CLINICAL_STATUS_DISCREPANCY:
                    disc_f += 1
                    total_disc_items += int(f_rep.get("discrepancy_count") or 0)
                else:
                    inc_f += 1
            except Exception as exc:
                err_f += 1
                file_results.append({"source": child.name, "status": "INPUT_ERROR", "error": str(exc)})
        if not children:
            dir_st = CLINICAL_STATUS_INCONCLUSIVE
        elif disc_f > 0:
            dir_st = CLINICAL_STATUS_DISCREPANCY
        elif cons_f > 0:
            dir_st = CLINICAL_STATUS_CONSISTENT
        else:
            dir_st = CLINICAL_STATUS_INCONCLUSIVE
        return {
            "mode": "DIRECTORY_BATCH",
            "source": p.name,
            "status": dir_st,
            "files_checked": len(children),
            "consistent_files": cons_f,
            "discrepancy_files": disc_f,
            "inconclusive_files": inc_f,
            "error_files": err_f,
            "discrepancy_count": total_disc_items,
            "results": file_results,
        }

    if p.stat().st_size > MAX_UPLOAD_FILE_BYTES:
        raise SourceSecurityError(f"Clinical summary file {p.name} exceeds 32 MiB limit")
    raw_bytes = p.read_bytes()
    if b"\x00" in raw_bytes:
        raise SourceSecurityError(f"NUL byte rejected in clinical summary file {p.name}")
    doc_sha = sha256_bytes(raw_bytes)
    decoded = raw_bytes.decode("utf-8", errors="replace")

    ext = p.suffix.lower()
    if fmt == "json" or (fmt == "auto" and (ext == ".json" or decoded.lstrip().startswith(("{", "[")))):
        parsed_j = json.loads(decoded)
        if not isinstance(parsed_j, (dict, list)):
            raise ValueError("Clinical JSON root must be an object or array")
        return verify_clinical_ctgov_json(parsed_j, source_name=p.name, sha256_hex=doc_sha)

    use_fmt = fmt
    if use_fmt == "auto":
        if ext == ".csv":
            use_fmt = "csv"
        elif ext == ".tsv":
            use_fmt = "tsv"
        elif ext in {".md", ".markdown"}:
            use_fmt = "markdown"
    return verify_clinical_table_text(decoded, fmt=use_fmt, source_name=p.name, sha256_hex=doc_sha)
