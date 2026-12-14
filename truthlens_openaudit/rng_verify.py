# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic pure-stdlib PRNG placeholder & affine sequence verifier (`rng_verify`).

100% Python >= 3.10 standard library (`csv`, `functools`, `io`, `json`, `math`, `os`, `random`, `re`, `stat`, `pathlib`) only.

Cleanroom mathematical implementation from published specifications:
  - Matsumoto & Nishimura (1998) `MT19937` (`init_genrand` & `init_by_array`, 53-bit `genrand_res53`)
  - Marsaglia (1962) polar Box-Muller normal transform (`f * x2` emitted first, `f * x1` cached second,
    matching `numpy.random.RandomState.randn`)
  - O'Neill (2014) `PCG64` (`PCG-XSL-RR-128/64`) initialized via NumPy's Murmur-style `SeedSequence`
    (`numpy.random.default_rng(seed).random()`)
  - MATLAB `rng(0, 'twister')` / `rng('default')` (`MT19937` canonical seed `5489`) and `rng(seed)`
  - R `set.seed(seed)` (`MT19937` with 50-step `69069 * s + 1` LCG warmup, 32-bit `runif`, and
    two-uniform 27-bit `Inversion` normal transform via Wichura 1988 Algorithm AS 241 `qnorm5`)
  - Exact two-variable Fourier-Motzkin linear inequality elimination for `x_i = mu + sigma * z_i`
    under decimal rounding intervals `[x_i - 0.5 * 10^-d_i, x_i + 0.5 * 10^-d_i]`
  - Exact 4-corner two-anchor conditional window probability bound `p_win` (with `(n - 2)!` order-statistic
    multiplicity and truncated density mass `F(z_max) - F(z_min)` when testing monotone/sorted sequences)
    and Bonferroni family-wise error rate gate `p_FWER <= M * p_win <= 1e-12`, paired with `--decoy`
    empirical null calibration.
"""

from __future__ import annotations

import csv
import functools
import io
import json
import math
import os
import random
import re
import stat
from pathlib import Path
from typing import Any, Sequence

from truthlens_openaudit.ooxml import (
    MAX_UPLOAD_FILE_BYTES,
    SourceSecurityError,
    idx_to_col,
    infer_excel_general_display,
    parse_xlsx_bytes,
    sha256_bytes,
)
from truthlens_openaudit.plot_selfcheck import parse_pdf_vector_scene

RNG_STATUS_NO_MATCH = "NO_PRNG_MATCH"
RNG_STATUS_EXACT_MATCH = "EXACT_PRNG_MATCH"
RNG_STATUS_AFFINE_MATCH = "AFFINE_PRNG_MATCH"
RNG_STATUS_SIMULATION_EXEMPT = "SIMULATION_DISCLOSED_EXEMPT"
RNG_STATUS_PLOT_JITTER_EXEMPT = "BENIGN_PLOT_JITTER_EXEMPT"
RNG_STATUS_INCONCLUSIVE_SHORT = "INCONCLUSIVE_INSUFFICIENT_INFORMATION"

DEFAULT_FWER_THRESHOLD = 1e-12
DEFAULT_MAX_OFFSET = 64
MIN_SERIES_LEN_HIGH_PREC = 10
MIN_SERIES_LEN_LOW_PREC = 15
MIN_SERIES_LEN_SORTED = 18
MAX_SERIES_LEN = 2000
MAX_OFFSET_CAP = 512
MAX_SEEDS_CAP = 256
_TRACKS_PER_SEED = 10
MAX_WORK_BUDGET = 3_000_000

DEFAULT_SEEDS: tuple[int, ...] = (
    0,
    1,
    2,
    3,
    4,
    5,
    7,
    10,
    13,
    21,
    42,
    69,
    99,
    100,
    101,
    123,
    256,
    314,
    404,
    500,
    666,
    777,
    888,
    999,
    1000,
    1024,
    1234,
    1337,
    2019,
    2020,
    2021,
    2022,
    2023,
    2024,
    2025,
    2026,
    5489,
    12345,
    54321,
    65535,
    123456,
)

SUPPORTED_PRNG_MATRIX: tuple[dict[str, str], ...] = (
    {"engine": "numpy_mt19937", "distribution": "rand", "parity": "bit_exact_53bit"},
    {"engine": "numpy_mt19937", "distribution": "randn", "parity": "exact_after_rounding_1ulp_libm"},
    {"engine": "numpy_pcg64", "distribution": "random", "parity": "bit_exact_53bit"},
    {"engine": "matlab_mt19937", "distribution": "rand", "parity": "bit_exact_53bit_seed0_maps_to_5489"},
    {"engine": "python_mt19937", "distribution": "random", "parity": "bit_exact_53bit"},
    {"engine": "python_mt19937", "distribution": "gauss", "parity": "bit_exact_cpython_stdlib"},
    {"engine": "r_mt19937", "distribution": "runif", "parity": "bit_exact_32bit_fixup"},
    {"engine": "r_mt19937", "distribution": "rnorm", "parity": "exact_after_rounding_as241_inversion"},
)

UNSUPPORTED_STREAMS_NOTE = (
    "Table-driven Ziggurat normal generators (e.g., numpy.random.Generator(PCG64).standard_normal "
    "and MATLAB randn Ziggurat) are intentionally excluded from analytical parity claims without "
    "vendor fixtures. Absence of a PRNG match does not imply data authenticity."
)

RNG_BENIGN_EXPLANATIONS: tuple[str, ...] = (
    "Illustrative simulation, power analysis, synthetic validation series, or pedagogical example curve whose simulation context is described in a separate Methods section or external repository.",
    "Pre-submission figure-drafting template or pipeline unit-test placeholder column accidentally retained during workbook/figure export.",
    "Auxiliary jitter, Monte Carlo, bootstrap, or random-imputation vector generated from a fixed reproducibility seed.",
)

_PLOT_JITTER_CONTEXT_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?:jitter(?:ed|ing)?|geom_jitter|position_jitter(?:dodge)?|beeswarm|quasirandom|"
    r"strip[_\s-]*plot[_\s-]*(?:x|y|offset)|[xy][_\s-]*(?:jitter|dodge))(?![A-Za-z0-9])|"
    r"抖动偏移|散点横轴抖动)",
    re.IGNORECASE,
)

_TABULAR_COORD_HEADER_RE = re.compile(
    r"^(?:x|x[_\s-]*(?:pos|position|coord|coordinate|plot|strip|disp|axis)|"
    r"(?:plot|group\d*|strip\d*|panel[A-Za-z0-9]{0,8})[_\s-]*x(?:[_\s-]*(?:pos|coord))?)$",
    re.IGNORECASE,
)

_TABULAR_STRICT_PLOT_X_HEADER_RE = re.compile(
    r"^(?:x[_\s-]*(?:pos|position|coord|coordinate|plot|strip|disp)|"
    r"(?:plot|group\d+|strip\d*|panel[A-Za-z0-9]{1,8})[_\s-]*x(?:[_\s-]*(?:pos|coord))?)$",
    re.IGNORECASE,
)

_SIMULATION_CONTEXT_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?:simulat(?:e|es|ed|ion|ions|ing)|synthetic|monte[\s_-]*carlo|placeholder|"
    r"(?:mock|dummy|toy)[\s_-]*(?:data|values|series|dataset|column|example|model)|"
    r"bootstrap(?:ped)?|random[\s_-]*seed|"
    r"set\.seed|(?:numpy|np)\.random|default_rng|prng)(?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])(?:randn?|runif|rnorm)\s*\(|"
    r"模拟|仿真|合成数据|占位|随机数种子|蒙特卡洛)",
    re.IGNORECASE,
)

_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF
_MASK128 = (1 << 128) - 1
_PCG_MULT_128 = (2549297995355413924 << 64) | 4865540595714422341
_INV_2_53 = 1.0 / 9007199254740992.0
_R_I2_32 = 2.3283064365386963e-10
_R_I2_32M1_FIXUP = 2.328306437080797e-10
_R_BIG_2_27 = 134217728.0
_NORM_PEAK_DENSITY = 1.0 / math.sqrt(2.0 * math.pi)
_SQRT2 = math.sqrt(2.0)


def _read_regular_file_bounded(path: Path, max_bytes: int = MAX_UPLOAD_FILE_BYTES) -> bytes:
    """TOCTOU-safe regular file reader rejecting symlinks, FIFOs/devices (O_NONBLOCK), and oversized payloads."""
    if path.is_symlink():
        raise SourceSecurityError(f"Symlink target rejected: {path}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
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


def _round_outward(lo: float, hi: float, digits: int = 10) -> list[float]:
    """Outward-safe decimal formatting immune to `OverflowError` at extreme magnitudes."""
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [lo, hi]
    if max(abs(lo), abs(hi)) > 1e18:
        lo_g = float(f"{lo:.12g}")
        hi_g = float(f"{hi:.12g}")
        if lo_g > lo:
            lo_g = math.nextafter(lo_g, -math.inf)
        if hi_g < hi:
            hi_g = math.nextafter(hi_g, math.inf)
        return [lo_g, hi_g]
    scale = 10.0**digits
    lo_r = math.floor(lo * scale) / scale
    hi_r = math.ceil(hi * scale) / scale
    while lo_r > lo:
        lo_r = math.nextafter(lo_r, -math.inf)
    while hi_r < hi:
        hi_r = math.nextafter(hi_r, math.inf)
    return [lo_r, hi_r]


# ==============================================================================
# 1. Pure-Stdlib Bit-Exact PRNG Reference Engines
# ==============================================================================


def _mt19937_words_genrand(seed: int, n_words: int) -> list[int]:
    """Generate `n_words` raw tempered `uint32` outputs from `MT19937` (`init_genrand`)."""
    mt = [0] * 624
    mt[0] = seed & _MASK32
    for i in range(1, 624):
        prev = mt[i - 1]
        mt[i] = (1812433253 * (prev ^ (prev >> 30)) + i) & _MASK32
    idx = 624
    out: list[int] = []
    for _ in range(n_words):
        if idx >= 624:
            for kk in range(624):
                y = (mt[kk] & 0x80000000) | (mt[(kk + 1) % 624] & 0x7FFFFFFF)
                mt[kk] = mt[(kk + 397) % 624] ^ (y >> 1) ^ (0x9908B0DF if (y & 1) else 0)
            idx = 0
        y = mt[idx]
        idx += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        y ^= y >> 18
        out.append(y & _MASK32)
    return out


def _numpy_res53_from_words(words: Sequence[int], start_word: int, count: int) -> list[float]:
    """Convert pairs of raw `MT19937` `uint32` words starting at `start_word` into 53-bit `[0, 1)` floats."""
    out: list[float] = []
    pos = start_word
    n_w = len(words)
    for _ in range(count):
        if pos + 1 >= n_w:
            break
        a = words[pos] >> 5
        b = words[pos + 1] >> 6
        out.append((a * 67108864.0 + b) * _INV_2_53)
        pos += 2
    return out


def _numpy_randn_from_words(words: Sequence[int], start_word: int, count: int) -> list[float]:
    """Generate `numpy.random.RandomState.randn` variates starting at raw `uint32` index `start_word`."""
    out: list[float] = []
    pos = start_word
    n_w = len(words)
    has_gauss = False
    gauss_cached = 0.0
    while len(out) < count:
        if has_gauss:
            out.append(gauss_cached)
            has_gauss = False
            continue
        found = False
        x1 = 0.0
        x2 = 0.0
        r2 = 0.0
        while pos + 3 < n_w:
            u1 = ((words[pos] >> 5) * 67108864.0 + (words[pos + 1] >> 6)) * _INV_2_53
            u2 = ((words[pos + 2] >> 5) * 67108864.0 + (words[pos + 3] >> 6)) * _INV_2_53
            pos += 4
            x1 = 2.0 * u1 - 1.0
            x2 = 2.0 * u2 - 1.0
            r2 = x1 * x1 + x2 * x2
            if 0.0 < r2 < 1.0:
                found = True
                break
        if not found:
            break
        f = math.sqrt(-2.0 * math.log(r2) / r2)
        gauss_cached = f * x1
        has_gauss = True
        out.append(f * x2)
    return out


def _seed_sequence_u64_quad(entropy: int) -> tuple[int, int, int, int]:
    """Exact NumPy `SeedSequence(entropy).generate_state(4, dtype=uint64)` Murmur-style hashmix."""
    if entropy < 0:
        raise ValueError("SeedSequence requires non-negative integer entropy")
    if entropy == 0:
        ent_u32 = [0]
    else:
        ent_u32 = []
        v = entropy
        while v > 0:
            ent_u32.append(v & _MASK32)
            v >>= 32

    pool = [0, 0, 0, 0]
    hash_const = 0x43B0D7E5

    def _hashmix(val: int) -> int:
        nonlocal hash_const
        val = (val ^ hash_const) & _MASK32
        hash_const = (hash_const * 0x931E8875) & _MASK32
        val = (val * hash_const) & _MASK32
        val ^= val >> 16
        return val & _MASK32

    def _mix(x: int, y: int) -> int:
        res = ((0xCA01F9DD * x) - (0x4973F715 * y)) & _MASK32
        res ^= res >> 16
        return res & _MASK32

    for i in range(4):
        pool[i] = _hashmix(ent_u32[i]) if i < len(ent_u32) else _hashmix(0)
    for i_src in range(4):
        for i_dst in range(4):
            if i_src != i_dst:
                pool[i_dst] = _mix(pool[i_dst], _hashmix(pool[i_src]))
    for i_src in range(4, len(ent_u32)):
        for i_dst in range(4):
            pool[i_dst] = _mix(pool[i_dst], _hashmix(ent_u32[i_src]))

    hc_b = 0x8B51F9DD
    dst32: list[int] = []
    for i in range(8):
        val = (pool[i & 3] ^ hc_b) & _MASK32
        hc_b = (hc_b * 0x58F38DED) & _MASK32
        val = (val * hc_b) & _MASK32
        val ^= val >> 16
        dst32.append(val & _MASK32)
    return (
        (dst32[0] | (dst32[1] << 32)) & _MASK64,
        (dst32[2] | (dst32[3] << 32)) & _MASK64,
        (dst32[4] | (dst32[5] << 32)) & _MASK64,
        (dst32[6] | (dst32[7] << 32)) & _MASK64,
    )


def _numpy_pcg64_random_stream(seed: int, count: int) -> list[float]:
    """Generate `count` 53-bit uniform floats matching `numpy.random.default_rng(seed).random(count)`."""
    s0, s1, i0, i1 = _seed_sequence_u64_quad(seed)
    initstate = ((s0 << 64) | s1) & _MASK128
    initseq = ((i0 << 64) | i1) & _MASK128
    inc = ((initseq << 1) | 1) & _MASK128
    st = inc & _MASK128
    st = (st + initstate) & _MASK128
    st = (st * _PCG_MULT_128 + inc) & _MASK128
    out: list[float] = []
    for _ in range(count):
        st = (st * _PCG_MULT_128 + inc) & _MASK128
        xs = ((st >> 64) ^ st) & _MASK64
        rot = (st >> 122) & 63
        u64 = ((xs >> rot) | ((xs << ((-rot) & 63)) & _MASK64)) & _MASK64
        out.append((u64 >> 11) * _INV_2_53)
    return out


def _wichura_as241_qnorm(p: float) -> float:
    """Wichura (1988) Algorithm AS 241 rational `qnorm5(p, 0, 1)` used in R's default `Inversion` `rnorm`."""
    if p <= 0.0:
        return -math.inf
    if p >= 1.0:
        return math.inf
    q = p - 0.5
    if abs(q) <= 0.425:
        r = 0.180625 - q * q
        num = (
            (
                (
                    (
                        (
                            ((2.5090809287301226727e3 * r + 3.3430575583588128105e4) * r + 6.7265770927008700853e4) * r
                            + 4.5921953931549871457e4
                        )
                        * r
                        + 1.3731693765509461125e4
                    )
                    * r
                    + 1.9715909503065514427e3
                )
                * r
                + 1.3314166789178437745e2
            )
            * r
            + 3.3871328727963666080e0
        )
        den = (
            (
                (
                    (
                        (
                            ((5.2264952788528545610e3 * r + 2.8729085735721942674e4) * r + 3.9307895800092710610e4) * r
                            + 2.1213794301586595867e4
                        )
                        * r
                        + 5.3941960214247511077e3
                    )
                    * r
                    + 6.8718700749205790830e2
                )
                * r
                + 4.2313330701600911252e1
            )
            * r
            + 1.0
        )
        return q * num / den

    r = p if q < 0.0 else (1.0 - p)
    r = math.sqrt(-math.log(r))
    if r <= 5.0:
        r -= 1.6
        num = (
            (
                (
                    (
                        (
                            ((7.74545014278341407640e-4 * r + 2.27238449892691845833e-2) * r + 2.41780725177450611770e-1)
                            * r
                            + 1.27045825245236838258e0
                        )
                        * r
                        + 3.64784832476320460504e0
                    )
                    * r
                    + 5.76949722146069140550e0
                )
                * r
                + 4.63033784615654529590e0
            )
            * r
            + 1.42343711074968357734e0
        )
        den = (
            (
                (
                    (
                        (
                            ((1.05075007164441684324e-9 * r + 5.47593808499534494600e-4) * r + 1.51986665636164571966e-2)
                            * r
                            + 1.48103976427480074590e-1
                        )
                        * r
                        + 6.89767334985100004550e-1
                    )
                    * r
                    + 1.67638483018380384940e0
                )
                * r
                + 2.05319162663775882187e0
            )
            * r
            + 1.0
        )
    else:
        r -= 5.0
        num = (
            (
                (
                    (
                        (
                            ((2.01033439929228813265e-7 * r + 2.71155556874348757815e-5) * r + 1.24266094738807843860e-3)
                            * r
                            + 2.65321895265761230930e-2
                        )
                        * r
                        + 2.96560571828504891230e-1
                    )
                    * r
                    + 1.78482653991729133580e0
                )
                * r
                + 5.46378491116411436990e0
            )
            * r
            + 6.65790464350110377720e0
        )
        den = (
            (
                (
                    (
                        (
                            ((2.04426310338993978564e-15 * r + 1.42151175831644588870e-7) * r + 1.84631831751005468180e-5)
                            * r
                            + 7.86869131145613259100e-4
                        )
                        * r
                        + 1.48753612908506148525e-2
                    )
                    * r
                    + 1.36929880922735805310e-1
                )
                * r
                + 5.99832206555887937690e-1
            )
            * r
            + 1.0
        )
    return (-num / den) if q < 0.0 else (num / den)


def _r_mt19937_runif_stream(seed: int, n_uniforms: int) -> list[float]:
    """Generate `n_uniforms` 32-bit uniforms matching R's `set.seed(seed); runif(n_uniforms)`."""
    s = seed & _MASK32
    for _ in range(50):
        s = (69069 * s + 1) & _MASK32
    buf: list[int] = []
    for _ in range(625):
        s = (69069 * s + 1) & _MASK32
        buf.append(s)
    mt = buf[1:625]
    idx = 624
    out: list[float] = []
    for _ in range(n_uniforms):
        if idx >= 624:
            for kk in range(624):
                y = (mt[kk] & 0x80000000) | (mt[(kk + 1) % 624] & 0x7FFFFFFF)
                mt[kk] = mt[(kk + 397) % 624] ^ (y >> 1) ^ (0x9908B0DF if (y & 1) else 0)
            idx = 0
        y = mt[idx]
        idx += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        y ^= y >> 18
        u = (y & _MASK32) * _R_I2_32
        if u <= 0.0:
            u = 0.5 * _R_I2_32M1_FIXUP
        elif u >= 1.0:
            u = 1.0 - 0.5 * _R_I2_32M1_FIXUP
        out.append(u)
    return out


def _r_rnorm_from_uniforms(u_stream: Sequence[float], start_word: int, count: int) -> list[float]:
    """Generate R's default `Inversion` `rnorm` variates starting at 32-bit uniform offset `start_word`."""
    out: list[float] = []
    pos = start_word
    n_u = len(u_stream)
    for _ in range(count):
        if pos + 1 >= n_u:
            break
        u1 = u_stream[pos]
        u2 = u_stream[pos + 1]
        pos += 2
        p = (math.floor(_R_BIG_2_27 * u1) + u2) / _R_BIG_2_27
        out.append(_wichura_as241_qnorm(p))
    return out


def generate_reference_stream(engine: str, distribution: str, seed: int, count: int, word_offset: int = 0) -> list[float]:
    """Public helper returning `count` reference variates from a supported `(engine, distribution)` pair."""
    if seed < 0 or word_offset < 0:
        raise ValueError(f"seed and word_offset must be non-negative; got seed={seed!r}, word_offset={word_offset!r}")
    if count <= 0:
        return []
    if engine == "numpy_mt19937" and distribution == "rand":
        words = _mt19937_words_genrand(seed, word_offset + 2 * count + 4)
        return _numpy_res53_from_words(words, word_offset, count)
    if engine == "numpy_mt19937" and distribution == "randn":
        words = _mt19937_words_genrand(seed, word_offset + 8 * count + 64)
        return _numpy_randn_from_words(words, word_offset, count)
    if engine == "matlab_mt19937" and distribution == "rand":
        eff_seed = 5489 if seed == 0 else seed
        words = _mt19937_words_genrand(eff_seed, word_offset + 2 * count + 4)
        return _numpy_res53_from_words(words, word_offset, count)
    if engine == "numpy_pcg64" and distribution == "random":
        full = _numpy_pcg64_random_stream(seed, word_offset + count)
        return full[word_offset : word_offset + count]
    if engine == "python_mt19937" and distribution == "random":
        rng = random.Random(seed)  # nosec B311
        for _ in range(word_offset):
            rng.random()
        return [rng.random() for _ in range(count)]
    if engine == "python_mt19937" and distribution == "gauss":
        rng = random.Random(seed)  # nosec B311
        for _ in range(word_offset):
            rng.gauss(0.0, 1.0)
        return [rng.gauss(0.0, 1.0) for _ in range(count)]
    if engine == "r_mt19937" and distribution == "runif":
        full = _r_mt19937_runif_stream(seed, word_offset + count)
        return full[word_offset : word_offset + count]
    if engine == "r_mt19937" and distribution == "rnorm":
        u_full = _r_mt19937_runif_stream(seed, word_offset + 2 * count + 4)
        return _r_rnorm_from_uniforms(u_full, word_offset, count)
    raise ValueError(f"Unsupported (engine, distribution): ({engine!r}, {distribution!r})")


def make_decoy_seeds(seeds: Sequence[int]) -> tuple[int, ...]:
    """Construct an equal-sized disjoint decoy seed catalog (`10^9 + 7 + 7919*i`) for null calibration."""
    forb = set(int(s) for s in seeds)
    out: list[int] = []
    idx = 0
    while len(out) < len(seeds):
        cand = (1_000_000_007 + 7919 * idx) & _MASK32
        idx += 1
        if cand not in forb:
            out.append(cand)
    return tuple(out)


# ==============================================================================
# 2. Exact Two-Variable Fourier-Motzkin Affine Solver & 2-Anchor FWER Gate
# ==============================================================================

_NUM_STR_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$", re.ASCII)


def _infer_decimal_halfwidth(raw_text: str, explicit_decimals: int | None = None) -> tuple[float, int, float]:
    """Parse strict numeric token and return `(val, effective_decimals, halfwidth_h)` with IEEE-754 ULP floor."""
    s = raw_text.strip().replace("\u2212", "-")
    if not _NUM_STR_RE.match(s):
        raise ValueError(f"Invalid numeric lexical format: {raw_text!r}")
    val = float(s)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite numeric value: {raw_text!r}")
    if explicit_decimals is not None and explicit_decimals >= 0:
        d = int(explicit_decimals)
        half_dec = 0.5 * (10.0 ** (-d)) if d <= 300 else 0.0
    else:
        low = s.lower()
        if "e" in low:
            mant, exp_s = low.split("e", 1)
            exp_i = int(exp_s)
            mant_d = len(mant.split(".", 1)[1]) if "." in mant else 0
            eff_exp = exp_i - mant_d
            d = max(0, min(300, -eff_exp))
            half_dec = 0.5 * (10.0**eff_exp) if -300 <= eff_exp <= 300 else 0.0
        elif "." in s:
            d = min(300, len(s.split(".", 1)[1]))
            half_dec = 0.5 * (10.0 ** (-d))
        else:
            d = 0
            half_dec = 0.5
    ulp_floor = 16.0 * math.ulp(max(1.0, abs(val)))
    h = max(half_dec, ulp_floor)
    if not math.isfinite(h) or h <= 0.0 or h > 1e120:
        raise ValueError(f"Out-of-range rounding halfwidth for {raw_text!r}")
    return val, d, h


def _is_linear_ramp(xs: Sequence[float]) -> bool:
    """Detect arithmetic progressions / uniform grids (`1 - R^2 < 1e-6` against index `0..n-1`)."""
    n = len(xs)
    if n < 3:
        return True
    mx = 0.5 * (n - 1)
    my = math.fsum(xs) / n
    sxx = n * (n * n - 1) / 12.0
    syy = math.fsum((y - my) * (y - my) for y in xs)
    if syy <= 1e-24 * max(1.0, my * my) * n or not math.isfinite(syy):
        return True
    sxy = math.fsum((i - mx) * (y - my) for i, y in enumerate(xs))
    r2 = (sxy * sxy) / (sxx * syy)
    return (1.0 - r2) < 1e-6


def _is_monotone(xs: Sequence[float], hs: Sequence[float]) -> tuple[bool, int]:
    """Check if `xs` is weakly sorted ascending (`+1`) or descending (`-1`) within rounding halfwidths."""
    asc = all(xs[i + 1] + hs[i + 1] >= xs[i] - hs[i] - 1e-15 for i in range(len(xs) - 1)) and (xs[-1] > xs[0])
    if asc:
        return True, 1
    desc = all(xs[i + 1] - hs[i + 1] <= xs[i] + hs[i] + 1e-15 for i in range(len(xs) - 1)) and (xs[0] > xs[-1])
    if desc:
        return True, -1
    return False, 0


def solve_fourier_motzkin_affine(
    xs: Sequence[float],
    ls: Sequence[float],
    us: Sequence[float],
    hs: Sequence[float],
    zs: Sequence[float],
    *,
    f_star: float,
    is_sorted_transform: bool = False,
) -> dict[str, Any] | None:
    """Exact 2-variable Fourier-Motzkin check for `l_i <= mu + sigma * z_i <= u_i` (`sigma > 0`).

    Returns `None` if infeasible or degenerate (`sigma_lo <= 0` or `median(2h)/sigma_lo > 0.25`),
    otherwise returns exact feasible projections `[sigma_lo, sigma_hi]`, `[mu_lo, mu_hi]` and
    exact 4-corner 2-anchor conditional `log10_p_win` upper bound.
    """
    n = len(xs)
    if len(zs) != n or n < 3:
        return None

    # 1. Fast O(n) extremes pre-filter on (arg_min(z), arg_max(z))
    i_min = 0
    i_max = 0
    z_min = zs[0]
    z_max = zs[0]
    for i in range(1, n):
        zi = zs[i]
        if zi < z_min:
            z_min = zi
            i_min = i
        elif zi > z_max:
            z_max = zi
            i_max = i
    dz_ext = z_max - z_min
    if dz_ext <= 1e-12:
        return None

    sigma_lo = (ls[i_max] - us[i_min]) / dz_ext
    sigma_hi = (us[i_max] - ls[i_min]) / dz_ext
    if sigma_hi <= 0.0 or sigma_lo > sigma_hi:
        return None

    # 2. Fast O(n) single-anchor pruning against i_min and i_max before O(n^2) tightening
    for i in range(n):
        if i == i_min or i == i_max:
            continue
        zi = zs[i]
        d1 = zi - z_min
        if d1 > 1e-15:
            lo_c = (ls[i] - us[i_min]) / d1
            hi_c = (us[i] - ls[i_min]) / d1
            if lo_c > sigma_lo:
                sigma_lo = lo_c
            if hi_c < sigma_hi:
                sigma_hi = hi_c
            if sigma_lo > sigma_hi:
                return None
        d2 = z_max - zi
        if d2 > 1e-15:
            lo_c2 = (ls[i_max] - us[i]) / d2
            hi_c2 = (us[i_max] - ls[i]) / d2
            if lo_c2 > sigma_lo:
                sigma_lo = lo_c2
            if hi_c2 < sigma_hi:
                sigma_hi = hi_c2
            if sigma_lo > sigma_hi:
                return None

    # 3. Full exact all-pairs Fourier-Motzkin elimination of mu -> exact [sigma_lo, sigma_hi]
    for i in range(n):
        zi = zs[i]
        li = ls[i]
        ui = us[i]
        for j in range(i + 1, n):
            zj = zs[j]
            dz = zi - zj
            if abs(dz) <= 1e-15:
                if li > us[j] + 1e-15 or ls[j] > ui + 1e-15:
                    return None
            elif dz > 0.0:
                lo_ij = (li - us[j]) / dz
                hi_ij = (ui - ls[j]) / dz
                if lo_ij > sigma_lo:
                    sigma_lo = lo_ij
                if hi_ij < sigma_hi:
                    sigma_hi = hi_ij
                if sigma_lo > sigma_hi:
                    return None
            else:
                ndz = -dz
                lo_ji = (ls[j] - ui) / ndz
                hi_ji = (us[j] - li) / ndz
                if lo_ji > sigma_lo:
                    sigma_lo = lo_ji
                if hi_ji < sigma_hi:
                    sigma_hi = hi_ji
                if sigma_lo > sigma_hi:
                    return None

    if sigma_lo <= 0.0 or not (math.isfinite(sigma_lo) and math.isfinite(sigma_hi)):
        return None

    sorted_2h = sorted(2.0 * h for h in hs)
    med_2h = sorted_2h[n // 2]
    if (med_2h / sigma_lo) > 0.25:
        return None

    # 4. Exact projection [mu_lo, mu_hi] via complete dual Fourier-Motzkin elimination of sigma
    # Lower bounds on sigma: c_p + d_p * mu <= sigma; Upper bounds on sigma: sigma <= e_q + f_q * mu
    sig_lbs: list[tuple[float, float]] = [(sigma_lo, 0.0)]
    sig_ubs: list[tuple[float, float]] = [(sigma_hi, 0.0)]
    mu_lo = -math.inf
    mu_hi = math.inf
    for k in range(n):
        zk = zs[k]
        if zk > 1e-15:
            inv_z = 1.0 / zk
            sig_lbs.append((ls[k] * inv_z, -inv_z))
            sig_ubs.append((us[k] * inv_z, -inv_z))
        elif zk < -1e-15:
            inv_z = 1.0 / zk  # negative
            sig_lbs.append((us[k] * inv_z, -inv_z))
            sig_ubs.append((ls[k] * inv_z, -inv_z))
        else:
            mu_lo = max(mu_lo, ls[k])
            mu_hi = min(mu_hi, us[k])

    for c_p, d_p in sig_lbs:
        for e_q, f_q in sig_ubs:
            coef = d_p - f_q
            rhs = e_q - c_p
            if coef > 1e-15:
                cand_hi = rhs / coef
                if cand_hi < mu_hi:
                    mu_hi = cand_hi
            elif coef < -1e-15:
                cand_lo = rhs / coef
                if cand_lo > mu_lo:
                    mu_lo = cand_lo

    if mu_lo > mu_hi + 1e-12 or not (math.isfinite(mu_lo) and math.isfinite(mu_hi)):
        return None
    if mu_lo > mu_hi:
        mu_lo = mu_hi = 0.5 * (mu_lo + mu_hi)

    # 5. Exact 4-corner 2-anchor conditional window probability upper bound p_win
    # Condition ONLY on the two anchors (ia, ib). In sorted mode, anchors MUST be the min and max order statistics (i_min, i_max).
    if is_sorted_transform:
        ia, ib = i_min, i_max
    else:
        ia = 0
        ib = 0
        for i in range(1, n):
            if xs[i] < xs[ia]:
                ia = i
            if xs[i] > xs[ib]:
                ib = i
    den_lo = ls[ib] - us[ia]
    if den_lo <= 1e-15:
        return None
    dz_ab = abs(zs[ib] - zs[ia])
    if dz_ab <= 1e-15:
        return None

    # If sorted order statistics, condition interior density on [z_min, z_max] support mass F(z_max) - F(z_min)
    f_eff = f_star
    if is_sorted_transform:
        if abs(f_star - 1.0) <= 1e-9:
            mass = min(1.0, z_max - z_min)
        else:
            mass = 0.5 * (math.erf(z_max / _SQRT2) - math.erf(z_min / _SQRT2))
        if mass <= 1e-15:
            return None
        f_eff = f_star / mass

    corners_ab = ((ls[ia], ls[ib]), (ls[ia], us[ib]), (us[ia], ls[ib]), (us[ia], us[ib]))
    log10_p_win = 0.0
    for j in range(n):
        if j == ia or j == ib:
            continue
        lj = ls[j]
        uj = us[j]
        # Exact extremum of (Y - A)/(B - A) over [lj, uj] x [la, ua] x [lb, ub] (B - A >= den_lo > 0)
        alpha_min = min((lj - a_v) / (b_v - a_v) for a_v, b_v in corners_ab)
        alpha_max = max((uj - a_v) / (b_v - a_v) for a_v, b_v in corners_ab)
        w_j = dz_ab * max(0.0, alpha_max - alpha_min)
        prob_j = min(1.0, f_eff * w_j)
        if prob_j > 0.0:
            log10_p_win += math.log10(prob_j)
        else:
            log10_p_win += -300.0

    if is_sorted_transform and n > 2:
        # Order statistics of (n - 2) interior draws have joint density multiplicity (n - 2)!
        log10_p_win = min(0.0, log10_p_win + (math.lgamma(n - 1) / math.log(10.0)))

    # Joint feasibility test for exact identity (sigma = 1, mu = 0)
    is_exact_identity = all((ls[i] - 1e-12) <= zs[i] <= (us[i] + 1e-12) for i in range(n))
    return {
        "sigma_interval": [sigma_lo, sigma_hi],
        "mu_interval": [mu_lo, mu_hi],
        "sigma_mid": 0.5 * (sigma_lo + sigma_hi),
        "mu_mid": 0.5 * (mu_lo + mu_hi),
        "is_exact_identity": is_exact_identity,
        "log10_p_win": log10_p_win,
        "effective_bits": round(-log10_p_win / math.log10(2.0), 2),
    }


@functools.lru_cache(maxsize=2)
def _build_candidate_catalog(
    seeds: tuple[int, ...],
    max_offset: int,
    max_series_len: int,
) -> tuple[list[dict[str, Any]], int]:
    """Pre-compute deduplicated reference streams (+ pre-negated streams) and exact single-column hypothesis count."""
    need_len = max_offset + max_series_len + 8
    entries: list[dict[str, Any]] = []

    def _pack(parity_idx: int, step_words: int | None, pos_s: list[float]) -> tuple[int, int | None, list[float], list[float]]:
        return (parity_idx, step_words, pos_s, [-v for v in pos_s])

    for seed in seeds:
        # 1. MT19937 init_genrand(seed): allocate >= 6 * need_len + 256 words so Marsaglia polar (~2.55 words/draw) never starves
        mt_words = _mt19937_words_genrand(seed, 6 * need_len + 256)
        np_rand_even = _numpy_res53_from_words(mt_words, 0, need_len)
        np_rand_odd = _numpy_res53_from_words(mt_words, 1, need_len)
        aliases_rand = ["matlab_mt19937:rand"] if seed > 0 else []
        entries.append(
            {
                "engine": "numpy_mt19937",
                "distribution": "rand",
                "seed": seed,
                "f_star": 1.0,
                "streams": [_pack(0, 2, np_rand_even), _pack(1, 2, np_rand_odd)],
                "aliases": aliases_rand,
            }
        )

        # 2. MATLAB rng(0) / rng('default') -> init_genrand(5489)
        if seed == 0:
            mat0_words = _mt19937_words_genrand(5489, 2 * need_len + 32)
            entries.append(
                {
                    "engine": "matlab_mt19937",
                    "distribution": "rand",
                    "seed": 0,
                    "f_star": 1.0,
                    "streams": [
                        _pack(0, 2, _numpy_res53_from_words(mat0_words, 0, need_len)),
                        _pack(1, 2, _numpy_res53_from_words(mat0_words, 1, need_len)),
                    ],
                    "aliases": ["matlab_mt19937:rng_default_5489"],
                }
            )

        # 3. numpy_mt19937:randn — variable rejection word consumption, so word_offset is None (`step_words=None`)
        entries.append(
            {
                "engine": "numpy_mt19937",
                "distribution": "randn",
                "seed": seed,
                "f_star": _NORM_PEAK_DENSITY,
                "streams": [
                    _pack(0, None, _numpy_randn_from_words(mt_words, 0, need_len)),
                    _pack(1, None, _numpy_randn_from_words(mt_words, 1, need_len)),
                ],
                "aliases": [],
            }
        )

        # 4. numpy_pcg64:random (1 uint64 output per draw)
        if seed >= 0:
            entries.append(
                {
                    "engine": "numpy_pcg64",
                    "distribution": "random",
                    "seed": seed,
                    "f_star": 1.0,
                    "streams": [_pack(0, 1, _numpy_pcg64_random_stream(seed, need_len))],
                    "aliases": [],
                }
            )

        # 5 & 6. python_mt19937:random (2 uint32 words per 53-bit float) & gauss (variable / cached -> step_words=None)
        py_r = random.Random(seed)  # nosec B311
        entries.append(
            {
                "engine": "python_mt19937",
                "distribution": "random",
                "seed": seed,
                "f_star": 1.0,
                "streams": [_pack(0, 2, [py_r.random() for _ in range(need_len)])],
                "aliases": [],
            }
        )
        py_g = random.Random(seed)  # nosec B311
        entries.append(
            {
                "engine": "python_mt19937",
                "distribution": "gauss",
                "seed": seed,
                "f_star": _NORM_PEAK_DENSITY,
                "streams": [_pack(0, None, [py_g.gauss(0.0, 1.0) for _ in range(need_len)])],
                "aliases": [],
            }
        )

        # 7 & 8. r_mt19937:runif & rnorm (R set.seed accepts 32-bit signed integers <= 2^31 - 1)
        if seed <= 0x7FFFFFFF:
            r_unif = _r_mt19937_runif_stream(seed, 2 * need_len + 8)
            entries.append(
                {
                    "engine": "r_mt19937",
                    "distribution": "runif",
                    "seed": seed,
                    "f_star": 1.0,
                    "streams": [_pack(0, 1, r_unif[:need_len])],
                    "aliases": [],
                }
            )
            entries.append(
                {
                    "engine": "r_mt19937",
                    "distribution": "rnorm",
                    "seed": seed,
                    "f_star": _NORM_PEAK_DENSITY,
                    "streams": [
                        _pack(0, 2, _r_rnorm_from_uniforms(r_unif, 0, need_len)),
                        _pack(1, 2, _r_rnorm_from_uniforms(r_unif, 1, need_len)),
                    ],
                    "aliases": [],
                }
            )

    stream_tracks = sum(len(e["streams"]) for e in entries)
    hypotheses_per_series = stream_tracks * (max_offset + 1) * 4
    return entries, hypotheses_per_series


# ==============================================================================
# 3. Series & File Auditors (`.xlsx`, `.csv`/`.tsv`, Vector `.pdf`, Raw Arrays)
# ==============================================================================


def _compute_per_series_work(num_seeds: int, max_offset: int) -> int:
    return (num_seeds * _TRACKS_PER_SEED + 2) * (max_offset + 1) * 2


def _validate_rng_params(seeds: Sequence[int], max_offset: int, fwer_threshold: float) -> None:
    if isinstance(max_offset, bool) or not isinstance(max_offset, int) or not (0 <= max_offset <= MAX_OFFSET_CAP):
        raise ValueError(f"max_offset must be an integer in [0, {MAX_OFFSET_CAP}]; got {max_offset!r}")
    if (
        isinstance(fwer_threshold, bool)
        or not isinstance(fwer_threshold, (int, float))
        or not (math.isfinite(float(fwer_threshold)) and 0.0 < float(fwer_threshold) <= 1e-6)
    ):
        raise ValueError(f"fwer_threshold must be a finite float in (0, 1e-6]; got {fwer_threshold!r}")
    if not seeds or len(seeds) > MAX_SEEDS_CAP:
        raise ValueError(f"seeds length must be in [1, {MAX_SEEDS_CAP}]; got {len(seeds)}")
    for s in seeds:
        if isinstance(s, bool) or not isinstance(s, int) or not (0 <= s <= _MASK32):
            raise ValueError(f"Each seed must be an integer in [0, 2^32-1]; got {s!r}")
    if _compute_per_series_work(len(seeds), max_offset) > MAX_WORK_BUDGET:
        raise ValueError(f"Single-series search work exceeds MAX_WORK_BUDGET={MAX_WORK_BUDGET}")


def _generate_full_stream_with_shift(
    engine: str,
    distribution: str,
    seed: int,
    parity_idx: int,
    draw_offset: int,
    count: int,
) -> list[float]:
    """Generate full length-`count` candidate stream starting at `(parity_idx, draw_offset)` for whole-series check."""
    need = draw_offset + count + 4
    if engine == "numpy_mt19937" and distribution == "rand":
        words = _mt19937_words_genrand(seed, 2 * need + 16)
        return _numpy_res53_from_words(words, parity_idx, need)[draw_offset : draw_offset + count]
    if engine == "matlab_mt19937" and distribution == "rand":
        eff_s = 5489 if seed == 0 else seed
        words = _mt19937_words_genrand(eff_s, 2 * need + 16)
        return _numpy_res53_from_words(words, parity_idx, need)[draw_offset : draw_offset + count]
    if engine == "numpy_mt19937" and distribution == "randn":
        words = _mt19937_words_genrand(seed, 6 * need + 256)
        return _numpy_randn_from_words(words, parity_idx, need)[draw_offset : draw_offset + count]
    if engine == "r_mt19937" and distribution == "rnorm":
        u_full = _r_mt19937_runif_stream(seed, 2 * need + 16)
        return _r_rnorm_from_uniforms(u_full, parity_idx, need)[draw_offset : draw_offset + count]
    return generate_reference_stream(engine, distribution, seed, count, word_offset=draw_offset)


def verify_numeric_series_prng(
    raw_values: Sequence[str | float | int],
    *,
    explicit_decimals: Sequence[int | None] | None = None,
    fixed_halfwidth: float | None = None,
    label: str = "series",
    context_text: str = "",
    jitter_header_only: str | None = None,
    seeds: Sequence[int] = DEFAULT_SEEDS,
    decoy: bool = False,
    max_offset: int = DEFAULT_MAX_OFFSET,
    fwer_threshold: float = DEFAULT_FWER_THRESHOLD,
    total_series_in_sweep: int = 1,
) -> dict[str, Any]:
    """Verify a single numeric series against the cleanroom PRNG catalog under rounding & Bonferroni FWER."""
    _validate_rng_params(seeds, max_offset, fwer_threshold)
    if fixed_halfwidth is not None and (not math.isfinite(float(fixed_halfwidth)) or float(fixed_halfwidth) <= 0.0):
        raise ValueError(f"fixed_halfwidth must be positive and finite; got {fixed_halfwidth!r}")

    eff_seeds = make_decoy_seeds(seeds) if decoy else tuple(int(s) for s in seeds)
    xs: list[float] = []
    ds: list[int] = []
    hs: list[float] = []
    for idx, item in enumerate(raw_values):
        if isinstance(item, bool):
            return {
                "label": label,
                "status": RNG_STATUS_INCONCLUSIVE_SHORT,
                "n": 0,
                "reason": "Boolean token rejected in numeric series",
                "decoy_mode": decoy,
            }
        try:
            s_txt = str(item).strip()
        except (ValueError, OverflowError):
            return {
                "label": label,
                "status": RNG_STATUS_INCONCLUSIVE_SHORT,
                "n": len(xs),
                "reason": f"Oversized integer token at index {idx}",
                "decoy_mode": decoy,
            }
        if not s_txt:
            continue
        exp_d = explicit_decimals[idx] if (explicit_decimals is not None and idx < len(explicit_decimals)) else None
        try:
            val, d_i, h_i = _infer_decimal_halfwidth(s_txt, exp_d)
        except (ValueError, OverflowError):
            return {
                "label": label,
                "status": RNG_STATUS_INCONCLUSIVE_SHORT,
                "n": len(xs),
                "reason": f"Non-finite or unparseable numeric token at index {idx}",
                "decoy_mode": decoy,
            }
        if fixed_halfwidth is not None:
            h_i = max(h_i, float(fixed_halfwidth))
        xs.append(val)
        ds.append(d_i)
        hs.append(h_i)

    n = len(xs)
    if n < MIN_SERIES_LEN_HIGH_PREC:
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "reason": f"Series length n={n} < minimum {MIN_SERIES_LEN_HIGH_PREC}",
            "decoy_mode": decoy,
        }
    if n > MAX_SERIES_LEN:
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "reason": f"Series length n={n} exceeds maximum supported MAX_SERIES_LEN={MAX_SERIES_LEN}",
            "decoy_mode": decoy,
        }
    if max(abs(v) for v in xs) > 1e120:
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "reason": "Value magnitude exceeds 1e120 safe arithmetic domain",
            "decoy_mode": decoy,
        }

    med_d = sorted(ds)[n // 2]
    if fixed_halfwidth is None and med_d <= 2 and n < MIN_SERIES_LEN_LOW_PREC:
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "median_decimals": med_d,
            "reason": f"Low-precision series (median decimals={med_d}) requires n >= {MIN_SERIES_LEN_LOW_PREC}",
            "decoy_mode": decoy,
        }

    x_span_rel = max(xs) - min(xs)
    if x_span_rel > 0.0:
        n_distinct = len({round((v - xs[0]) / x_span_rel, 11) for v in xs})
    else:
        n_distinct = 1
    if n_distinct < max(8, int(0.6 * n)):
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "n_distinct": n_distinct,
            "reason": "Low-cardinality / discrete scale series skipped",
            "decoy_mode": decoy,
        }

    if _is_linear_ramp(xs):
        return {
            "label": label,
            "status": RNG_STATUS_NO_MATCH,
            "n": n,
            "benign_pattern": "BENIGN_MONOTONIC_GRID",
            "decoy_mode": decoy,
        }

    is_mono, mono_dir = _is_monotone(xs, hs)
    if is_mono and n < MIN_SERIES_LEN_SORTED:
        return {
            "label": label,
            "status": RNG_STATUS_INCONCLUSIVE_SHORT,
            "n": n,
            "reason": f"Monotone/sorted series requires n >= {MIN_SERIES_LEN_SORTED}",
            "decoy_mode": decoy,
        }

    ls_full = [xs[i] - hs[i] for i in range(n)]
    us_full = [xs[i] + hs[i] for i in range(n)]
    n_pref = min(n, 64)
    xs_e = xs[:n_pref]
    hs_e = hs[:n_pref]
    ls_e = ls_full[:n_pref]
    us_e = us_full[:n_pref]

    catalog, hyp_per_col = _build_candidate_catalog(eff_seeds, max_offset=max_offset, max_series_len=64)
    m_total = max(1, hyp_per_col * max(1, int(total_series_in_sweep)))
    log10_m = math.log10(m_total)
    log10_gate = math.log10(float(fwer_threshold))

    best_hit: dict[str, Any] | None = None
    full_stream_cache: dict[tuple[str, str, int, int], list[float]] = {}

    def _get_cached_full_base(eng: str, dist: str, sd: int, p_idx: int) -> list[float]:
        ck = (eng, dist, sd, p_idx)
        cached = full_stream_cache.get(ck)
        if cached is None:
            cached = _generate_full_stream_with_shift(eng, dist, sd, p_idx, 0, max_offset + n)
            full_stream_cache[ck] = cached
        return cached

    for entry in catalog:
        f_star = entry["f_star"]
        for parity_idx, step_words, pos_stream, neg_stream in entry["streams"]:
            max_k = min(max_offset, len(pos_stream) - n_pref)
            if is_mono and n > n_pref:
                full_base = _get_cached_full_base(entry["engine"], entry["distribution"], entry["seed"], parity_idx)
                max_k = min(max_offset, len(full_base) - n)
            else:
                full_base = None

            for k in range(max_k + 1):
                if is_mono:
                    if full_base is not None:
                        p_win_s = sorted(full_base[k : k + n])
                        n_win_s = [-v for v in reversed(p_win_s)]
                        p_ord = p_win_s if mono_dir > 0 else list(reversed(p_win_s))
                        n_ord = n_win_s if mono_dir > 0 else list(reversed(n_win_s))
                        cand_transforms = [(1, True, p_ord[:n_pref]), (-1, True, n_ord[:n_pref])]
                    else:
                        p_win_s = sorted(pos_stream[k : k + n_pref])
                        n_win_s = sorted(neg_stream[k : k + n_pref])
                        p_ord = p_win_s if mono_dir > 0 else list(reversed(p_win_s))
                        n_ord = n_win_s if mono_dir > 0 else list(reversed(n_win_s))
                        cand_transforms = [(1, True, p_ord), (-1, True, n_ord)]
                else:
                    cand_transforms = [
                        (1, False, pos_stream[k : k + n_pref]),
                        (-1, False, neg_stream[k : k + n_pref]),
                    ]

                for sign_mult, used_sorted, z_cand in cand_transforms:
                    fm = solve_fourier_motzkin_affine(
                        xs_e,
                        ls_e,
                        us_e,
                        hs_e,
                        z_cand,
                        f_star=f_star,
                        is_sorted_transform=used_sorted,
                    )
                    if fm is None:
                        continue
                    # Whole-series soundness: if n > 64, slice cached length-(max_offset + n) base stream once
                    if n > n_pref:
                        fb = full_base or _get_cached_full_base(
                            entry["engine"], entry["distribution"], entry["seed"], parity_idx
                        )
                        z_full_raw = fb[k : k + n]
                        if len(z_full_raw) < n:
                            continue
                        if used_sorted:
                            raw_signed = z_full_raw if sign_mult > 0 else [-v for v in z_full_raw]
                            z_s_full = sorted(raw_signed)
                            z_full = z_s_full if mono_dir > 0 else list(reversed(z_s_full))
                        else:
                            z_full = z_full_raw if sign_mult > 0 else [-v for v in z_full_raw]
                        fm = solve_fourier_motzkin_affine(
                            xs,
                            ls_full,
                            us_full,
                            hs,
                            z_full,
                            f_star=f_star,
                            is_sorted_transform=used_sorted,
                        )
                        if fm is None:
                            continue
                    log10_fwer = min(0.0, log10_m + fm["log10_p_win"])
                    if log10_fwer > log10_gate:
                        continue
                    eff_sigma_iv = (
                        fm["sigma_interval"]
                        if sign_mult > 0
                        else [-fm["sigma_interval"][1], -fm["sigma_interval"][0]]
                    )
                    exact_word_off = (parity_idx + k * step_words) if step_words is not None else None
                    hit = {
                        "engine": entry["engine"],
                        "distribution": entry["distribution"],
                        "seed": entry["seed"],
                        "draw_offset": k,
                        "initial_word_shift": parity_idx,
                        "word_offset": exact_word_off,
                        "sorted_order_statistics": used_sorted,
                        "aliases": entry["aliases"],
                        "evaluated_n": n,
                        "total_n": n,
                        "sigma_interval": _round_outward(eff_sigma_iv[0], eff_sigma_iv[1], 10),
                        "mu_interval": _round_outward(fm["mu_interval"][0], fm["mu_interval"][1], 10),
                        "is_exact_identity": bool(fm["is_exact_identity"] and sign_mult > 0 and not used_sorted),
                        "log10_p_win": round(fm["log10_p_win"], 3),
                        "log10_p_fwer": round(log10_fwer, 3),
                        "p_fwer_upper_bound": float(10.0 ** max(-308.0, log10_fwer)),
                        "m_hypotheses": m_total,
                        "effective_bits": fm["effective_bits"],
                    }
                    if best_hit is None or hit["log10_p_fwer"] < best_hit["log10_p_fwer"]:
                        best_hit = hit

    # Match explicit jitter token ONLY on the series' own column header / JSON key (never filename, sheet name, or context_text!)
    jitter_probe = (jitter_header_only if jitter_header_only is not None else label)[:240]
    has_jitter_disclosure = bool(jitter_probe and _PLOT_JITTER_CONTEXT_RE.search(jitter_probe))
    has_sim_disclosure = bool(_SIMULATION_CONTEXT_RE.search(f"{label[:240]} {context_text}"))
    if best_hit is None:
        return {
            "label": label,
            "status": RNG_STATUS_NO_MATCH,
            "n": n,
            "m_hypotheses": m_total,
            "fwer_threshold": fwer_threshold,
            "decoy_mode": decoy,
        }

    if has_jitter_disclosure:
        status = RNG_STATUS_PLOT_JITTER_EXEMPT
    elif has_sim_disclosure:
        status = RNG_STATUS_SIMULATION_EXEMPT
    elif best_hit["is_exact_identity"]:
        status = RNG_STATUS_EXACT_MATCH
    else:
        status = RNG_STATUS_AFFINE_MATCH

    off_desc = (
        f"draw_offset={best_hit['draw_offset']}, word_offset={best_hit['word_offset']}"
        if best_hit["word_offset"] is not None
        else f"draw_offset={best_hit['draw_offset']}, initial_word_shift={best_hit['initial_word_shift']}"
    )
    hw_desc = (
        f"coordinate halfwidth +-{float(fixed_halfwidth):.4g}"
        if fixed_halfwidth is not None
        else "decimal rounding +-0.5 * 10^-d"
    )
    res_payload: dict[str, Any] = {
        "label": label,
        "status": status,
        "n": n,
        "simulation_disclosure_detected": has_sim_disclosure,
        "plot_jitter_exempt": status == RNG_STATUS_PLOT_JITTER_EXEMPT,
        "decoy_mode": decoy,
        "match": best_hit,
        "epistemic_three_part_note": {
            "observed_facts": (
                f"Series '{label}' (n={n}, evaluated_n={best_hit['evaluated_n']}) coincides within "
                f"{hw_desc} intervals with {best_hit['engine']}:{best_hit['distribution']}(seed={best_hit['seed']}, "
                f"{off_desc}) under affine parameters sigma in {best_hit['sigma_interval']} and "
                f"mu in {best_hit['mu_interval']}."
            ),
            "mathematical_tests": (
                f"Two-variable Fourier-Motzkin linear inequality elimination under ROUND_HALF_UP / ROUND_HALF_EVEN "
                f"({hw_desc}) with 4-corner 2-anchor conditional window bound log10(p_win)={best_hit['log10_p_win']} "
                f"across M={best_hit['m_hypotheses']} single-file hypotheses (multi-file corpus sweeps should additionally "
                f"multiply M by corpus file count) yields Bonferroni log10(p_FWER)={best_hit['log10_p_fwer']} "
                f"(gate <= {math.log10(float(fwer_threshold)):.1f})."
            ),
            "benign_explanations": list(RNG_BENIGN_EXPLANATIONS),
        },
    }
    if has_jitter_disclosure:
        res_payload["plot_jitter_reason"] = "explicit_jitter_header_or_caption"
    return res_payload


def _extract_xlsx_cell_token_and_dec(cell: dict[str, Any]) -> tuple[str, int | None] | None:
    if not cell.get("is_num") or cell.get("val") is None:
        return None
    raw_s = str(cell.get("raw_v") if cell.get("raw_v") is not None else cell.get("val")).strip()
    if not raw_s or not _NUM_STR_RE.match(raw_s):
        return None
    try:
        if not math.isfinite(float(raw_s)):
            return None
    except (ValueError, OverflowError):
        return None
    if cell.get("style_decimals") is not None:
        return raw_s, int(cell["style_decimals"])
    s_rng = cell.get("style_decimals_range")
    if isinstance(s_rng, (list, tuple)) and len(s_rng) == 2:
        norm_txt, d_eff, _ = infer_excel_general_display(raw_s, (int(s_rng[0]), int(s_rng[1])))
        return norm_txt, d_eff
    return raw_s, None


def _split_1d_categorical_strips(coords: Sequence[tuple[float, float]], axis: int) -> list[list[tuple[float, float]]]:
    """Partition 2D markers into discrete 1D categorical strips along `axis` (0=x, 1=y) if clear inter-group gaps exist."""
    if len(coords) < MIN_SERIES_LEN_HIGH_PREC:
        return []
    indexed = sorted(enumerate(coords), key=lambda t: t[1][axis])
    vals = [t[1][axis] for t in indexed]
    total_span = vals[-1] - vals[0]
    if total_span <= 1e-6:
        return []
    gaps = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
    pos_gaps = sorted(g for g in gaps if g > 1e-6)
    if len(pos_gaps) < 4:
        return []
    med_step = pos_gaps[len(pos_gaps) // 2]
    gap_thresh = max(8.0, 4.5 * med_step, 0.08 * total_span)
    split_points = [i for i, g in enumerate(gaps) if g >= gap_thresh]
    if not split_points or len(split_points) > 19:
        return []

    clusters: list[list[tuple[int, tuple[float, float]]]] = []
    start = 0
    for sp in split_points:
        clusters.append(indexed[start : sp + 1])
        start = sp + 1
    clusters.append(indexed[start:])
    if len(clusters) < 2:
        return []

    centers = [sum(pt[axis] for _, pt in cl) / len(cl) for cl in clusters]
    min_center_gap = min(centers[i + 1] - centers[i] for i in range(len(centers) - 1))
    # Every cluster's half-width along `axis` must be <= 0.42 * min_center_gap (non-overlapping jitter strips)
    for cl, ctr in zip(clusters, centers, strict=True):
        if any(abs(pt[axis] - ctr) > 0.42 * min_center_gap for _, pt in cl):
            return []

    # Preserve original PDF emission order inside each categorical strip!
    out: list[list[tuple[float, float]]] = []
    for cl in clusters:
        if len(cl) >= MIN_SERIES_LEN_HIGH_PREC:
            cl_orig_order = [pt for _, pt in sorted(cl, key=lambda t: t[0])]
            out.append(cl_orig_order)
    return out


def _extract_pdf_series_from_scene(scene: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    texts_raw = scene.get("tagged_texts", [])
    texts = " ".join(t[2] for t in texts_raw if len(t) >= 3 and t[2])
    segs = scene.get("tagged_segments", [])

    chains: list[list[tuple[float, float]]] = []
    for x1, y1, x2, y2, _clip in segs:
        if chains and math.hypot(x1 - chains[-1][-1][0], y1 - chains[-1][-1][1]) <= 0.05:
            chains[-1].append((x2, y2))
        else:
            chains.append([(x1, y1), (x2, y2)])

    series_out: list[dict[str, Any]] = []
    for idx, pts in enumerate(chains):
        if len(pts) < MIN_SERIES_LEN_HIGH_PREC:
            continue
        xs_p = [p[0] for p in pts]
        ys_p = [p[1] for p in pts]
        y_span = max(ys_p) - min(ys_p)
        x_span = max(xs_p) - min(xs_p)
        dxs = [xs_p[i + 1] - xs_p[i] for i in range(len(xs_p) - 1)]
        if all(dx > 0.1 for dx in dxs) and y_span >= 8.0:
            coord_tol = max(0.05, 5e-4 * y_span)
            series_out.append(
                {
                    "label": f"PDF_Polyline_{idx + 1}[n={len(pts)}]",
                    "values": [f"{y:.6f}" for y in ys_p],
                    "fixed_halfwidth": coord_tol,
                }
            )
        elif all(dy > 0.1 for dy in [ys_p[i + 1] - ys_p[i] for i in range(len(ys_p) - 1)]) and x_span >= 8.0:
            coord_tol = max(0.05, 5e-4 * x_span)
            series_out.append(
                {
                    "label": f"PDF_VerticalPolyline_{idx + 1}[n={len(pts)}]",
                    "values": [f"{x:.6f}" for x in xs_p],
                    "fixed_halfwidth": coord_tol,
                }
            )

    # Also extract 2D scatter marker clouds (`tagged_markers`) per panel with categorical-jitter geometry tags
    markers_by_panel: dict[Any, list[tuple[float, float]]] = {}
    for mx, my, clip_tag in scene.get("tagged_markers", []):
        markers_by_panel.setdefault(clip_tag, []).append((float(mx), float(my)))

    for p_idx, (clip_tag, pts_m) in enumerate(markers_by_panel.items(), start=1):
        if len(pts_m) < MIN_SERIES_LEN_HIGH_PREC:
            continue
        all_xs = [pt[0] for pt in pts_m]
        all_ys = [pt[1] for pt in pts_m]
        min_x, max_x = min(all_xs), max(all_xs)
        min_y, max_y = min(all_ys), max(all_ys)

        # Count numeric tick labels along left y-spine vs bottom x-spine of this marker cloud
        y_num_ticks = 0
        x_num_ticks = 0
        x_cat_texts = 0
        for lx, ly, ltxt, lclip in texts_raw:
            if clip_tag is not None and lclip is not None and lclip != clip_tag:
                continue
            s_clean = str(ltxt).strip().replace("\u2212", "-")
            is_num_lbl = bool(_NUM_STR_RE.match(s_clean))
            if (min_x - 75.0) <= lx <= (min_x + 4.0) and (min_y - 18.0) <= ly <= (max_y + 18.0) and is_num_lbl:
                y_num_ticks += 1
            elif (min_y - 60.0) <= ly <= (min_y + 4.0) and (min_x - 18.0) <= lx <= (max_x + 18.0):
                if is_num_lbl:
                    x_num_ticks += 1
                elif len(s_clean) >= 2:
                    x_cat_texts += 1

        # 1. Check multi-group vertical strips (categorical x-axis jitter around K >= 2 group centers, strictly requiring >=2 calibrated numeric y-ticks and <2 numeric x-ticks)
        x_strips = _split_1d_categorical_strips(pts_m, axis=0)
        if x_strips and y_num_ticks >= 2 and x_num_ticks < 2:
            for s_i, cl_pts in enumerate(x_strips, start=1):
                c_xs = [pt[0] for pt in cl_pts]
                c_ys = [pt[1] for pt in cl_pts]
                sp_x = max(c_xs) - min(c_xs)
                sp_y = max(c_ys) - min(c_ys)
                gid = f"pdf_panel{p_idx}_xstrip{s_i}"
                if sp_x >= 0.5:
                    series_out.append(
                        {
                            "label": f"PDF_Scatter_Panel{p_idx}_Strip{s_i}_X[n={len(cl_pts)}]",
                            "values": [f"{v:.6f}" for v in c_xs],
                            "fixed_halfwidth": max(0.02, 5e-4 * max(sp_x, 10.0)),
                            "pair_group_id": gid,
                            "axis_role": "x",
                            "is_categorical_strip_geometry": True,
                        }
                    )
                if sp_y >= 4.0:
                    series_out.append(
                        {
                            "label": f"PDF_Scatter_Panel{p_idx}_Strip{s_i}_Y[n={len(cl_pts)}]",
                            "values": [f"{v:.6f}" for v in c_ys],
                            "fixed_halfwidth": max(0.05, 5e-4 * sp_y),
                            "pair_group_id": gid,
                            "axis_role": "y",
                            "is_categorical_strip_geometry": False,
                        }
                    )
            if sum(len(cl) for cl in x_strips) == len(pts_m):
                continue

        # 2. Check multi-group horizontal strips ONLY when x-axis has >=2 numeric ticks and y-axis has <2 numeric ticks
        y_strips = _split_1d_categorical_strips(pts_m, axis=1)
        if y_strips and x_num_ticks >= 2 and y_num_ticks < 2:
            for s_i, cl_pts in enumerate(y_strips, start=1):
                c_xs = [pt[0] for pt in cl_pts]
                c_ys = [pt[1] for pt in cl_pts]
                sp_x = max(c_xs) - min(c_xs)
                sp_y = max(c_ys) - min(c_ys)
                gid = f"pdf_panel{p_idx}_ystrip{s_i}"
                if sp_x >= 4.0:
                    series_out.append(
                        {
                            "label": f"PDF_Scatter_Panel{p_idx}_HStrip{s_i}_X[n={len(cl_pts)}]",
                            "values": [f"{v:.6f}" for v in c_xs],
                            "fixed_halfwidth": max(0.05, 5e-4 * sp_x),
                            "pair_group_id": gid,
                            "axis_role": "x",
                            "is_categorical_strip_geometry": False,
                        }
                    )
                if sp_y >= 0.5:
                    series_out.append(
                        {
                            "label": f"PDF_Scatter_Panel{p_idx}_HStrip{s_i}_Y[n={len(cl_pts)}]",
                            "values": [f"{v:.6f}" for v in c_ys],
                            "fixed_halfwidth": max(0.02, 5e-4 * max(sp_y, 10.0)),
                            "pair_group_id": gid,
                            "axis_role": "y",
                            "is_categorical_strip_geometry": True,
                        }
                    )
            if sum(len(cl) for cl in y_strips) == len(pts_m):
                continue

        # 3. Single-cloud panel scatter: require calibrated numeric ticks on measurement axis and <2 numeric ticks on categorical axis
        sp_x = max_x - min_x
        sp_y = max_y - min_y
        gid = f"pdf_panel{p_idx}_cloud"
        x_is_jitter_geom = bool(
            sp_y >= 12.0
            and y_num_ticks >= 2
            and x_num_ticks < 2
            and x_cat_texts >= 1
            and sp_x <= 0.45 * sp_y
        )
        y_is_jitter_geom = bool(
            sp_x >= 12.0
            and x_num_ticks >= 2
            and y_num_ticks < 2
            and sp_y <= 0.32 * sp_x
            and not x_is_jitter_geom
        )
        if sp_x >= 0.5:
            series_out.append(
                {
                    "label": f"PDF_Scatter_Panel{p_idx}_X[n={len(pts_m)}]",
                    "values": [f"{v:.6f}" for v in all_xs],
                    "fixed_halfwidth": max(0.02, 5e-4 * max(sp_x, 10.0)),
                    "pair_group_id": gid,
                    "axis_role": "x",
                    "is_categorical_strip_geometry": x_is_jitter_geom,
                }
            )
        if sp_y >= 0.5:
            series_out.append(
                {
                    "label": f"PDF_Scatter_Panel{p_idx}_Y[n={len(pts_m)}]",
                    "values": [f"{v:.6f}" for v in all_ys],
                    "fixed_halfwidth": max(0.02, 5e-4 * max(sp_y, 10.0)),
                    "pair_group_id": gid,
                    "axis_role": "y",
                    "is_categorical_strip_geometry": y_is_jitter_geom,
                }
            )

    return series_out, texts


def extract_pdf_polylines_for_rng(pdf_bytes: bytes) -> tuple[list[dict[str, Any]], str]:
    """Extract contiguous multi-vertex polylines (`n >= 10`) and text context from a vector PDF."""
    scene = parse_pdf_vector_scene(pdf_bytes, decompose_stroked_frames=True)
    all_s, texts = _extract_pdf_series_from_scene(scene)
    polylines = [s for s in all_s if s["label"].startswith("PDF_Polyline_") or s["label"].startswith("PDF_VerticalPolyline_")]
    return polylines, texts


def _is_valid_json_num_item(x: Any) -> bool:
    if isinstance(x, bool):
        return False
    if isinstance(x, (int, float)):
        try:
            v = float(x)
            return math.isfinite(v) and abs(v) <= 1e120
        except (ValueError, OverflowError):
            return False
    if isinstance(x, str):
        s = x.strip()
        if not _NUM_STR_RE.match(s):
            return False
        try:
            v = float(s)
            return math.isfinite(v) and abs(v) <= 1e120
        except (ValueError, OverflowError):
            return False
    return False


def _is_tabular_categorical_jitter_values(
    vals_str: Sequence[str],
    col_header: str,
    table_int_group_cols: Sequence[Sequence[int]],
) -> str | None:
    """Return plot-jitter exemption reason iff `vals_str` is an explicit horizontal/coordinate jitter column."""
    hdr_clean = col_header.strip()[:120].replace(" ", "")
    if not hdr_clean or not _TABULAR_COORD_HEADER_RE.match(hdr_clean):
        return None
    try:
        xs = [float(v) for v in vals_str]
    except ValueError:
        return None
    if len(xs) < MIN_SERIES_LEN_HIGH_PREC or any(not math.isfinite(v) for v in xs):
        return None

    # 1. Exact paired multi-group integer column: x_i = G_i + jitter_i across K >= 2 discrete group codes
    for g_col in table_int_group_cols:
        if len(g_col) == len(xs) and len(set(g_col)) >= 2 and all(0 <= g <= 20 for g in g_col):
            devs = [x - g for x, g in zip(xs, g_col, strict=True)]
            max_dev = max(abs(d) for d in devs)
            if 1e-4 <= max_dev <= 0.35 and min(devs) < -1e-4 and max(devs) > 1e-4:
                return "tabular_paired_group_index_jitter"

    # 2. Wide-format explicit plot-X / Group<k>_X column (never bare 'x'!) tightly and two-sidedly jittered around integer center(s) 1..12
    if not _TABULAR_STRICT_PLOT_X_HEADER_RE.match(hdr_clean):
        return None
    nearest = [round(x) for x in xs]
    centers = set(nearest)
    if len(centers) <= max(4, len(xs) // 4) and all(1 <= g <= 12 for g in centers):
        devs2 = [x - g for x, g in zip(xs, nearest, strict=True)]
        max_dev2 = max(abs(d) for d in devs2)
        mean_dev2 = sum(devs2) / len(devs2)
        if 1e-4 <= max_dev2 <= 0.25 and min(devs2) < -1e-4 and max(devs2) > 1e-4 and abs(mean_dev2) <= 0.10:
            return "tabular_coordinate_header_categorical_jitter"

    return None


def verify_rng_file(
    target_path: str | Path,
    *,
    context_text: str = "",
    seeds: Sequence[int] = DEFAULT_SEEDS,
    decoy: bool = False,
    max_offset: int = DEFAULT_MAX_OFFSET,
    fwer_threshold: float = DEFAULT_FWER_THRESHOLD,
) -> dict[str, Any]:
    """Audit `.xlsx`, `.csv`/`.tsv`, `.json`, or vector `.pdf` files for PRNG placeholder sequences."""
    _validate_rng_params(seeds, max_offset, fwer_threshold)
    p = Path(target_path)
    raw_bytes = _read_regular_file_bounded(p, MAX_UPLOAD_FILE_BYTES)
    digest = sha256_bytes(raw_bytes)
    suffix = p.suffix.lower()

    extracted_series: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    table_int_groups: dict[str, list[list[int]]] = {}

    def _add_candidate(
        lbl: str,
        vals: list[str],
        decs: list[int | None] | None,
        ctx: str,
        fixed_hw: float | None = None,
        *,
        table_scope: str = "",
        col_header: str = "",
        pair_group_id: str | None = None,
        axis_role: str | None = None,
        is_categorical_strip_geometry: bool = False,
    ) -> None:
        if len(vals) < MIN_SERIES_LEN_HIGH_PREC:
            return
        sig = sha256_bytes(("\n".join(vals[: MAX_SERIES_LEN + 1])).encode("utf-8"))
        if sig in seen_hashes:
            return
        seen_hashes.add(sig)
        extracted_series.append(
            {
                "label": lbl,
                "values": vals,
                "decimals": decs,
                "context": ctx,
                "fixed_halfwidth": fixed_hw,
                "table_scope": table_scope,
                "col_header": col_header,
                "pair_group_id": pair_group_id,
                "axis_role": axis_role,
                "is_categorical_strip_geometry": is_categorical_strip_geometry,
            }
        )

    def _maybe_record_int_group_col(scope: str, vals: Sequence[str]) -> None:
        if len(vals) < MIN_SERIES_LEN_HIGH_PREC:
            return
        ints: list[int] = []
        for s in vals:
            try:
                fv = float(s)
            except ValueError:
                return
            if not math.isfinite(fv) or abs(fv - round(fv)) > 1e-9 or not (0 <= round(fv) <= 20):
                return
            ints.append(int(round(fv)))
        if 2 <= len(set(ints)) <= min(20, max(2, len(ints) // 2)):
            table_int_groups.setdefault(scope, []).append(ints)

    if suffix == ".xlsx":
        wb = parse_xlsx_bytes(raw_bytes, filename=p.name)
        for sh in wb.get("sheets", []):
            sh_name = str(sh.get("sheet", "Sheet"))
            cells = sh.get("cells") or {}
            max_r = min(int(sh.get("max_r") or 0), 2000)
            max_c = min(int(sh.get("max_c") or 0), 200)

            for c in range(1, max_c + 1):
                col_let = idx_to_col(c)
                col_hdr = ""
                for hr in range(1, min(max_r, 5) + 1):
                    hc = cells.get((hr, c))
                    if hc and not hc.get("is_num") and hc.get("val"):
                        col_hdr = f"{col_hdr} {hc['val']}".strip()
                run_vals: list[str] = []
                run_decs: list[int | None] = []
                run_start = 1
                for r in range(1, max_r + 2):
                    cell = cells.get((r, c)) if r <= max_r else None
                    if cell and not cell.get("formula"):
                        parsed = _extract_xlsx_cell_token_and_dec(cell)
                    else:
                        parsed = None
                    if parsed is not None:
                        if not run_vals:
                            run_start = r
                        run_vals.append(parsed[0])
                        run_decs.append(parsed[1])
                    else:
                        if len(run_vals) >= MIN_SERIES_LEN_HIGH_PREC:
                            r_end = r - 1
                            _maybe_record_int_group_col(sh_name, run_vals)
                            _add_candidate(
                                f"{sh_name}!{col_let}{run_start}:{col_let}{r_end}" + (f" ({col_hdr})" if col_hdr else ""),
                                run_vals,
                                run_decs,
                                f"{sh_name} {col_hdr} {context_text}",
                                table_scope=sh_name,
                                col_header=col_hdr,
                            )
                        run_vals = []
                        run_decs = []

    elif suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        txt = raw_bytes.decode("utf-8-sig", errors="replace")
        try:
            reader = csv.reader(io.StringIO(txt), delimiter=delim)
            rows: list[list[str]] = []
            for row in reader:
                rows.append(row)
                if len(rows) >= 2000:
                    break
        except csv.Error as exc:
            raise SourceSecurityError(f"Malformed CSV/TSV input in {p.name}: {exc}") from exc
        if rows:
            max_cols = min(max(len(r) for r in rows), 200)
            for c in range(max_cols):
                hdr = rows[0][c].strip() if c < len(rows[0]) and not _NUM_STR_RE.match(rows[0][c].strip()) else f"Col_{c + 1}"
                start_idx = 1 if (c < len(rows[0]) and not _NUM_STR_RE.match(rows[0][c].strip())) else 0
                vals: list[str] = []
                for r_i in range(start_idx, len(rows)):
                    tok = rows[r_i][c].strip() if c < len(rows[r_i]) else ""
                    if tok and _is_valid_json_num_item(tok):
                        vals.append(tok)
                    else:
                        if len(vals) >= MIN_SERIES_LEN_HIGH_PREC:
                            _maybe_record_int_group_col(p.name, vals)
                            _add_candidate(
                                f"{p.name}::{hdr}",
                                vals,
                                None,
                                f"{hdr} {context_text}",
                                table_scope=p.name,
                                col_header=hdr,
                            )
                        vals = []
                if len(vals) >= MIN_SERIES_LEN_HIGH_PREC:
                    _maybe_record_int_group_col(p.name, vals)
                    _add_candidate(
                        f"{p.name}::{hdr}",
                        vals,
                        None,
                        f"{hdr} {context_text}",
                        table_scope=p.name,
                        col_header=hdr,
                    )

    elif suffix == ".pdf":
        scene = parse_pdf_vector_scene(raw_bytes, decompose_stroked_frames=True)
        pdf_series, pdf_txt = _extract_pdf_series_from_scene(scene)
        for ps in pdf_series:
            _add_candidate(
                f"{p.name}::{ps['label']}",
                ps["values"],
                None,
                f"{pdf_txt[:2000]} {context_text}",
                fixed_hw=ps["fixed_halfwidth"],
                pair_group_id=ps.get("pair_group_id"),
                axis_role=ps.get("axis_role"),
                is_categorical_strip_geometry=bool(ps.get("is_categorical_strip_geometry", False)),
            )

    elif suffix == ".json":
        try:
            doc = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise SourceSecurityError(f"Malformed JSON input in {p.name}: {exc}") from exc
        if isinstance(doc, list) and doc and all(_is_valid_json_num_item(x) for x in doc):
            _add_candidate(f"{p.name}::root", [str(x) for x in doc], None, context_text)
        elif isinstance(doc, dict):
            for k, v in doc.items():
                if isinstance(v, list) and v and all(_is_valid_json_num_item(x) for x in v):
                    s_list = [str(x) for x in v]
                    _maybe_record_int_group_col(p.name, s_list)
                    _add_candidate(
                        f"{p.name}::{k}",
                        s_list,
                        None,
                        f"{k} {context_text}",
                        table_scope=p.name,
                        col_header=str(k),
                    )
    else:
        raise SourceSecurityError(f"Unsupported file format for rng-verify: {suffix}")

    per_series_work = max(1, _compute_per_series_work(len(seeds), max_offset))
    max_series_cap = max(1, MAX_WORK_BUDGET // per_series_work)
    total_extracted = len(extracted_series)
    unevaluated_series_count = max(0, total_extracted - max_series_cap)
    extracted_series = extracted_series[:max_series_cap]

    evaluated_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    pair_axis_status: dict[tuple[str, str], str] = {}
    scope_has_non_prng_measurement: dict[str, bool] = {}

    for item in extracted_series:
        res = verify_numeric_series_prng(
            item["values"],
            explicit_decimals=item["decimals"],
            fixed_halfwidth=item["fixed_halfwidth"],
            label=item["label"],
            context_text=item["context"],
            jitter_header_only=item.get("col_header") or "",
            seeds=seeds,
            decoy=decoy,
            max_offset=max_offset,
            fwer_threshold=fwer_threshold,
            total_series_in_sweep=total_extracted,
        )
        evaluated_pairs.append((item, res))
        pg = item.get("pair_group_id")
        ar = item.get("axis_role")
        if pg and ar:
            pair_axis_status[(pg, ar)] = res["status"]
        t_scope = item.get("table_scope") or ""
        if t_scope and res["status"] == RNG_STATUS_NO_MATCH:
            # Require a genuinely continuous (non-integer) clean measurement series so integer group indices [1,1,2,2] cannot self-qualify!
            try:
                has_non_int = any(abs(float(v) - round(float(v))) > 1e-6 for v in item["values"])
            except (ValueError, OverflowError):
                has_non_int = False
            if has_non_int:
                scope_has_non_prng_measurement[t_scope] = True

    matches: list[dict[str, Any]] = []
    exempt_matches: list[dict[str, Any]] = []
    jitter_exempt_matches: list[dict[str, Any]] = []

    for item, res in evaluated_pairs:
        st_code = res["status"]
        if st_code in (RNG_STATUS_EXACT_MATCH, RNG_STATUS_AFFINE_MATCH):
            jitter_reason: str | None = None
            pg = item.get("pair_group_id")
            ar = item.get("axis_role")
            if pg and ar and item.get("is_categorical_strip_geometry"):
                orth_role = "y" if ar == "x" else "x"
                orth_st = pair_axis_status.get((pg, orth_role))
                if orth_st == RNG_STATUS_NO_MATCH:
                    jitter_reason = "pdf_2d_categorical_strip_jitter"
            if jitter_reason is None and st_code == RNG_STATUS_AFFINE_MATCH and item.get("table_scope"):
                t_scope = item["table_scope"]
                if scope_has_non_prng_measurement.get(t_scope, False):
                    jitter_reason = _is_tabular_categorical_jitter_values(
                        item["values"],
                        item.get("col_header") or "",
                        table_int_groups.get(t_scope, []),
                    )
            if jitter_reason is not None:
                res = dict(res)
                res["status"] = RNG_STATUS_PLOT_JITTER_EXEMPT
                res["plot_jitter_exempt"] = True
                res["plot_jitter_reason"] = jitter_reason
                jitter_exempt_matches.append(res)
            else:
                matches.append(res)
        elif st_code == RNG_STATUS_PLOT_JITTER_EXEMPT:
            jitter_exempt_matches.append(res)
        elif st_code == RNG_STATUS_SIMULATION_EXEMPT:
            exempt_matches.append(res)

    if matches:
        top_status = (
            RNG_STATUS_EXACT_MATCH
            if any(m["status"] == RNG_STATUS_EXACT_MATCH for m in matches)
            else RNG_STATUS_AFFINE_MATCH
        )
    elif unevaluated_series_count > 0:
        top_status = RNG_STATUS_INCONCLUSIVE_SHORT
    elif exempt_matches:
        top_status = RNG_STATUS_SIMULATION_EXEMPT
    elif jitter_exempt_matches:
        top_status = RNG_STATUS_PLOT_JITTER_EXEMPT
    else:
        top_status = RNG_STATUS_NO_MATCH

    return {
        "file": p.name,
        "artifact_sha256": digest,
        "status": top_status,
        "decoy_mode": decoy,
        "fwer_threshold": fwer_threshold,
        "evaluated_series_count": len(extracted_series),
        "unevaluated_series_count": unevaluated_series_count,
        "prng_match_no_disclosure_detected_count": len(matches),
        "simulation_exempt_match_count": len(exempt_matches),
        "plot_jitter_exempt_match_count": len(jitter_exempt_matches),
        "matches": matches,
        "simulation_exempt_matches": exempt_matches,
        "plot_jitter_exempt_matches": jitter_exempt_matches,
        "supported_prng_matrix": list(SUPPORTED_PRNG_MATRIX),
        "unsupported_streams_note": UNSUPPORTED_STREAMS_NOTE,
        "absence_of_match_does_not_imply_authenticity": True,
    }
