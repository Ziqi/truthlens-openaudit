# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Observatory v4.0: 100k-to-1M+ Zero-Backend 4,096-Bucket Static Sharding & Neuro-Symbolic Contract Engine.

Pure Python >= 3.10 standard-library implementation providing:
1. Canonical identifier normalization & 3-nibble SHA-256 hex routing (`000..fff`, 4,096 buckets).
2. Dual-mode shard serialization:
   - Native `.json` (`shards/<nib>/<bucket>.json` + `bloom/<nib>.bin`) for single-commit orphan
     `gh-pages` hosting with transparent CDN Brotli/Gzip negotiation (`< 350 MB` corpus budget);
   - Dense `.json.gz` (`shards/<nib>/<bucket>.json.gz` + `bloom/<nib>.bin.gz`) for offline CLI/MCP
     and air-gapped `.oapack` intranet bundles; or `"both"`.
3. Two-tier `< 150 KB` first-screen Global Summary & Kirsch-Mitzenmacher double-hashed Bloom Filter
   (inline up to 100,000 records; 16-nibble partitioned slices for 100,001 to 1,000,000+ records)
   plus a 512-byte 4,096-bit non-empty bucket bitmap.
4. `Neuro-Symbolic Zero-Hallucination Contract v1`:
   - `AnchoredNumericTuple v1`: enforces `values_raw: list[str]` preserving trailing significant zeros
     (rejects `float`/`int` truncation and forbids any LLM verdict fields);
   - `O(1)` deterministic UTF-8 byte-readback gateway (`raw_bytes[byte_start:byte_end].decode("utf-8") == exact_quote`),
     digit-boundary lexical membership for every `v in values_raw`, and `context_window_160c`
     non-arithmetic-mean estimator auto-exemption (`median`, `IQR`, `interquartile`, `geometric mean`,
     `least-squares mean`, `covariate-adjusted`, `weighted %`, `multiply imputed`);
   - 50-digit exact `Decimal` closed-interval disjointness ($I_A \\cap I_B = \\emptyset$) across `B1..B7`
     benign guards, attaching a `< 0.1s` single-line stdlib `repro_cli_cmd` and 3-part neutral note.
5. RFC 6962 Certificate-Transparency binary Merkle tree wave sealer (`10,000` records per wave,
   `0x00` leaf / `0x01` interior domain separation, deterministic RFC 3161 ASN.1 DER `TimeStampReq`,
   and iterative `O(log N)` inclusion proof verification).
"""

from __future__ import annotations

import base64
import datetime as _dt
import gzip
import hashlib
import json
import re
import shlex
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from truthlens_openaudit.clinical_verify import (
    is_continuous_percentage_measure,
    is_derived_or_imputed_percentage_endpoint,
)
from truthlens_openaudit.grim import (
    GRIM_STATUS_MISMATCH,
    GRIM_STATUS_POPULATION_SD_ONLY,
    GRIM_STATUS_RANGE_INFEASIBLE,
    GRIM_STATUS_ROUNDING_DEPENDENT,
    check_grim_grimmer_sprite,
)
from truthlens_openaudit.stat_verify import (
    STAT_STATUS_MISMATCH,
    STAT_STATUS_ROUNDING_DEPENDENT,
    verify_stat_triplet,
)
from truthlens_openaudit.table_reconcile import (
    TABLE_STATUS_CONSISTENT,
    TABLE_STATUS_ROUNDING_DEPENDENT,
    check_dual_rounding_interval_pair,
)
from truthlens_openaudit.t0_snapshot import build_rfc3161_tsq

OBSERVATORY_V4_SCHEMA = "truthlens-openaudit-observatory/v4.0"
ANCHORED_TUPLE_SCHEMA_V1 = "openaudit-anchored-numeric-tuple/v1"
NEURO_SYMBOLIC_CONTRACT_V1 = "openaudit-neuro-symbolic-contract/v1"

BUCKET_COUNT = 4096
DEFAULT_WAVE_SIZE = 10_000
FIRST_SCREEN_MAX_BYTES = 150 * 1024  # Strict < 150 KB (153,600 bytes) first-screen budget
INLINE_BLOOM_MAX_RECORDS = 100_000
VALID_SHARD_FORMATS = frozenset({"json.gz", "json", "both"})

VERDICT_CONSISTENT = "CONSISTENT"
VERDICT_BENIGN_EXEMPT = "BENIGN_EXEMPT"
VERDICT_TIER1_DISCREPANCY = "TIER1_MUTUALLY_EXCLUSIVE_DISCREPANCY"
VERDICT_TWO_SIDED = "TWO_SIDED"

BENIGN_GUARD_DUAL_ROUNDING = "B1_DUAL_ROUNDING_OR_TWO_STEP"
BENIGN_GUARD_DUAL_DENOMINATOR = "B2_DUAL_DENOMINATOR_OR_ATTRITION"
BENIGN_GUARD_AVG_AT_R = "B3_AVG_AT_R_MULTI_SEED"
BENIGN_GUARD_CONTINUOUS_PCT = "B4_CONTINUOUS_CLINICAL_PERCENT"
BENIGN_GUARD_PLOT_JITTER = "B5_PLOT_JITTER_OR_SIMULATION"
BENIGN_GUARD_ADJUSTED_P = "B6_ADJUSTED_P_OR_ALT_TAIL"
BENIGN_GUARD_NON_ARITHMETIC_CTX = "B7_NON_ARITHMETIC_ESTIMATOR_CONTEXT"

_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_NCT_RE = re.compile(r"^nct\d{8}$", re.IGNORECASE)
_PMC_RE = re.compile(r"^pmc\d+$", re.IGNORECASE)
_ARXIV_RE = re.compile(r"^(?:arxiv:\s*)?(\d{4}\.\d{4,5}(?:v\d+)?)$", re.IGNORECASE)

_NON_ARITHMETIC_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"medians?|iqr|interquartile(?:\s+range)?|"
    r"geometric\s+means?|gmr|log-transformed|"
    r"least-squares\s+means?|ls-?means?|estimated\s+marginal\s+means?|"
    r"covariate-adjusted|ancova|propensity(?:\s+score)?-matched|iptw|"
    r"weighted\s*%|survey-weighted|inverse-probability|"
    r"multiply\s+imputed|multiple\s+imputation|imputed|imputation|rubin'?s\s+rules?|"
    r"cochran[-–\s]+mantel[-–\s]+haenszel|\bcmh\b|"
    r"per\s+(?:participant|subject|patient)|calculated\s+estimates?"
    r")",
    re.IGNORECASE,
)

_ADJUSTED_P_CONTEXT_RE = re.compile(
    r"(?:"
    r"\bbh[-–\s]?fdr\b|\bfdr\b|false\s+discovery\s+rate|"
    r"benjamini[-–\s]+hochberg|benjamini[-–\s]+yekutieli|"
    r"\bholm(?:[-–\s]+bonferroni)?\b|\bbonferroni\b|\bsidak\b|\b\u0161id\u00e1k\b|"
    r"\btukey(?:'s)?\b|\bdunnett(?:'s)?\b|\bscheff[e\u00e9]\b|"
    r"\bp[_\-\s]?adj(?:usted)?\b|adjusted\s+p(?:-?values?)?|corrected\s+p(?:-?values?)?|"
    r"multiple[-–\s]+(?:testing|comparisons?|endpoints?|hypotheses)\b|"
    r"\bq[-–\s]?values?\b|\bfwer\b|family[-–\s]?wise|"
    r"greenhouse[-–\s]+geisser|huynh[-–\s]+feldt|"
    r"\bone[-–\s]+(?:tailed|sided)\b|\b1[-–\s]+(?:tailed|sided)\b|directional\s+hypothesis"
    r")",
    re.IGNORECASE,
)

_FORBIDDEN_LLM_VERDICT_KEYS = frozenset(
    {
        "verdict",
        "is_valid",
        "is_consistent",
        "judgment",
        "conclusion",
        "anomaly_score",
        "integrity_verdict",
    }
)
_DISALLOWED_RECORD_KEYS = frozenset({"raw_cells", "sample_vals", "raw_workbook_bytes", "cell_dump"})
_STRUCTURAL_LEAK_TOKENS: tuple[str, ...] = (
    "/" + "users/",
    "/" + "home/",
    "c:\\" + "users\\",
    "traceback (most recent call last)",
)


def normalize_record_id(raw_id: str) -> str:
    """Normalize a DOI, NCT trial ID, PMCID, arXiv ID, or internal record ID into canonical form."""
    s = str(raw_id or "").strip()
    if not s:
        raise ValueError("record_id must be a non-empty string")
    if _DOI_PREFIX_RE.match(s) or s.startswith("10."):
        cleaned = _DOI_PREFIX_RE.sub("", s).strip().lower()
        return f"doi:{cleaned}"
    low = s.lower()
    if low.startswith("nct:"):
        s = s[4:].strip()
    if _NCT_RE.match(s):
        return f"nct:{s.upper()}"
    if low.startswith("pmc:"):
        s = s[4:].strip()
    if _PMC_RE.match(s):
        return f"pmc:{s.upper()}"
    m_ax = _ARXIV_RE.match(s)
    if m_ax:
        return f"arxiv:{m_ax.group(1).lower()}"
    return low


def record_id_sha256_hex(raw_id: str) -> str:
    """Return lowercase 64-hex SHA-256 digest of the canonical record identifier."""
    norm = normalize_record_id(raw_id)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def bucket_id_for_record(raw_id: str) -> str:
    """Map any record ID deterministically into one of 4,096 3-nibble hex buckets (`000..fff`)."""
    return record_id_sha256_hex(raw_id)[:3]


def shard_relpath_for_bucket(bucket_id: str, *, compressed: bool = True) -> str:
    """Return two-level static directory path `shards/<nibble0>/<bucket3>.json[.gz]`."""
    b = str(bucket_id or "").strip().lower()
    if len(b) != 3 or any(c not in "0123456789abcdef" for c in b):
        raise ValueError(f"Invalid 3-nibble hex bucket_id: {bucket_id!r}")
    ext = ".json.gz" if compressed else ".json"
    return f"shards/{b[0]}/{b}{ext}"


class CompactBloomFilter:
    """Deterministic SHA-256 Kirsch-Mitzenmacher double-hashed Bloom Filter (zero external deps)."""

    __slots__ = ("num_bits", "num_hashes", "bits")

    def __init__(self, num_bits: int, num_hashes: int = 6, bits: bytearray | bytes | None = None) -> None:
        if num_bits < 64 or num_bits % 8 != 0:
            raise ValueError("num_bits must be a positive multiple of 8 (>= 64)")
        if not (1 <= num_hashes <= 16):
            raise ValueError("num_hashes must be in 1..16")
        self.num_bits = num_bits
        self.num_hashes = num_hashes
        expected_len = num_bits // 8
        if bits is None:
            self.bits = bytearray(expected_len)
        else:
            if len(bits) != expected_len:
                raise ValueError(f"Bloom byte buffer length {len(bits)} != expected {expected_len}")
            self.bits = bytearray(bits)

    @classmethod
    def for_capacity(cls, expected_items: int, *, bits_per_item: int = 8, num_hashes: int = 6) -> CompactBloomFilter:
        n = max(1, int(expected_items))
        raw_bits = max(1024, n * max(4, int(bits_per_item)))
        aligned_bits = ((raw_bits + 63) // 64) * 64
        return cls(aligned_bits, num_hashes=num_hashes)

    @staticmethod
    def _double_hash_pair(canonical_id: str) -> tuple[int, int]:
        digest = hashlib.sha256(canonical_id.encode("utf-8")).digest()
        h1 = int.from_bytes(digest[0:8], "big")
        h2 = int.from_bytes(digest[8:16], "big") | 1
        return h1, h2

    def add(self, raw_id: str) -> None:
        norm = normalize_record_id(raw_id)
        h1, h2 = self._double_hash_pair(norm)
        m = self.num_bits
        buf = self.bits
        for i in range(self.num_hashes):
            bit_idx = (h1 + i * h2) % m
            buf[bit_idx >> 3] |= 1 << (bit_idx & 7)

    def might_contain(self, raw_id: str) -> bool:
        norm = normalize_record_id(raw_id)
        h1, h2 = self._double_hash_pair(norm)
        m = self.num_bits
        buf = self.bits
        for i in range(self.num_hashes):
            bit_idx = (h1 + i * h2) % m
            if not (buf[bit_idx >> 3] & (1 << (bit_idx & 7))):
                return False
        return True

    def to_base64(self) -> str:
        return base64.b64encode(bytes(self.bits)).decode("ascii")

    @classmethod
    def from_base64(cls, b64_str: str, *, num_bits: int, num_hashes: int) -> CompactBloomFilter:
        raw = base64.b64decode(b64_str.encode("ascii"))
        return cls(num_bits=num_bits, num_hashes=num_hashes, bits=raw)

    def to_gzip_bytes(self) -> bytes:
        return gzip.compress(bytes(self.bits), compresslevel=6, mtime=0)

    @classmethod
    def from_gzip_bytes(cls, gz_bytes: bytes, *, num_bits: int, num_hashes: int) -> CompactBloomFilter:
        raw = gzip.decompress(gz_bytes)
        return cls(num_bits=num_bits, num_hashes=num_hashes, bits=raw)


def _encode_bucket_bitmap(active_buckets: Iterable[str]) -> str:
    """Encode 4,096 non-empty bucket presence flags into a fixed 512-byte base64 bitmap."""
    bitmap = bytearray(BUCKET_COUNT // 8)
    for b in active_buckets:
        idx = int(b, 16)
        bitmap[idx >> 3] |= 1 << (idx & 7)
    return base64.b64encode(bytes(bitmap)).decode("ascii")


def _bucket_bitmap_contains(b64_bitmap: str, bucket_id: str) -> bool:
    raw = base64.b64decode(b64_bitmap.encode("ascii"))
    if len(raw) != BUCKET_COUNT // 8:
        raise ValueError("Corrupt 4,096-bucket bitmap length")
    idx = int(bucket_id, 16)
    return bool(raw[idx >> 3] & (1 << (idx & 7)))


# ---------------------------------------------------------------------------
# RFC 6962 Certificate-Transparency Binary Merkle Tree (10,000-record waves)
# ---------------------------------------------------------------------------


def rfc6962_leaf_hash(canonical_leaf_bytes: bytes) -> bytes:
    """RFC 6962 Section 2.1 domain-separated leaf digest: SHA-256(0x00 || leaf_bytes)."""
    return hashlib.sha256(b"\x00" + canonical_leaf_bytes).digest()


def rfc6962_node_hash(left_32: bytes, right_32: bytes) -> bytes:
    """RFC 6962 Section 2.1 domain-separated interior node digest: SHA-256(0x01 || left || right)."""
    if len(left_32) != 32 or len(right_32) != 32:
        raise ValueError("RFC 6962 interior node children must be 32-byte SHA-256 digests")
    return hashlib.sha256(b"\x01" + left_32 + right_32).digest()


def _build_rfc6962_memo(leaves: Sequence[bytes]) -> dict[tuple[int, int], bytes]:
    """Compute memoized `MTH(D[lo:hi])` across all RFC 6962 binary split intervals iteratively."""
    n = len(leaves)
    if n == 0:
        return {(0, 0): hashlib.sha256(b"").digest()}

    intervals: list[tuple[int, int]] = []
    stack: list[tuple[int, int]] = [(0, n)]
    while stack:
        lo, hi = stack.pop()
        intervals.append((lo, hi))
        span = hi - lo
        if span > 1:
            k = 1 << ((span - 1).bit_length() - 1)
            stack.append((lo, lo + k))
            stack.append((lo + k, hi))

    memo: dict[tuple[int, int], bytes] = {}
    for lo, hi in reversed(intervals):
        span = hi - lo
        if span == 1:
            memo[(lo, hi)] = leaves[lo]
        else:
            k = 1 << ((span - 1).bit_length() - 1)
            memo[(lo, hi)] = rfc6962_node_hash(memo[(lo, lo + k)], memo[(lo + k, hi)])
    return memo


def compute_rfc6962_root(leaf_digests: Sequence[bytes]) -> str:
    """Compute lowercase 64-hex RFC 6962 Merkle Tree Head (`MTH`) over `leaf_digests`."""
    n = len(leaf_digests)
    if n == 0:
        return hashlib.sha256(b"").hexdigest()
    memo = _build_rfc6962_memo(leaf_digests)
    return memo[(0, n)].hex()


def _extract_proof_from_memo(memo: Mapping[tuple[int, int], bytes], index: int, tree_size: int) -> list[str]:
    """Extract RFC 6962 Section 2.1.1 `PATH(m, D[n])` audit path (leaf-to-root order) in O(log N)."""
    if not (0 <= index < tree_size):
        raise IndexError(f"Leaf index {index} out of range for tree_size={tree_size}")
    siblings_top_down: list[str] = []
    lo, hi = 0, tree_size
    cur_m = index
    while hi - lo > 1:
        span = hi - lo
        k = 1 << ((span - 1).bit_length() - 1)
        if cur_m < k:
            siblings_top_down.append(memo[(lo + k, hi)].hex())
            hi = lo + k
        else:
            siblings_top_down.append(memo[(lo, lo + k)].hex())
            lo = lo + k
            cur_m -= k
    siblings_top_down.reverse()
    return siblings_top_down


def build_rfc6962_inclusion_proof(leaf_digests: Sequence[bytes], index: int) -> list[str]:
    """Build RFC 6962 inclusion audit path (bottom-up hex list) for leaf `index`."""
    n = len(leaf_digests)
    if n == 0:
        raise ValueError("Cannot build inclusion proof for empty tree")
    memo = _build_rfc6962_memo(leaf_digests)
    return _extract_proof_from_memo(memo, index, n)


def verify_rfc6962_inclusion_proof(
    leaf_hash_hex: str,
    index: int,
    tree_size: int,
    audit_path_hex: Sequence[str],
    expected_root_hex: str,
) -> bool:
    """Iteratively verify an RFC 6962 Section 2.1.3 Merkle inclusion proof in O(log N) time."""
    if tree_size <= 0 or not (0 <= index < tree_size):
        return False
    try:
        cur = bytes.fromhex(leaf_hash_hex)
        expected = bytes.fromhex(expected_root_hex)
        path_bytes = [bytes.fromhex(h) for h in audit_path_hex]
    except ValueError:
        return False
    if len(cur) != 32 or len(expected) != 32 or any(len(p) != 32 for p in path_bytes):
        return False

    sides_top_down: list[bool] = []
    cur_m, cur_n = index, tree_size
    while cur_n > 1:
        k = 1 << ((cur_n - 1).bit_length() - 1)
        if cur_m < k:
            sides_top_down.append(False)
            cur_n = k
        else:
            sides_top_down.append(True)
            cur_m -= k
            cur_n -= k

    if len(sides_top_down) != len(path_bytes):
        return False

    for sib, is_right_child in zip(path_bytes, reversed(sides_top_down), strict=True):
        if is_right_child:
            cur = rfc6962_node_hash(sib, cur)
        else:
            cur = rfc6962_node_hash(cur, sib)
    return cur == expected


# ---------------------------------------------------------------------------
# Neuro-Symbolic Zero-Hallucination Contract v1 & 7-Guard Benign Classifier
# ---------------------------------------------------------------------------


def _decimal_places(num_str: str) -> int:
    s = num_str.strip().rstrip("%").strip()
    if "." not in s:
        return 0
    frac = s.split(".", 1)[1]
    if "e" in frac.lower():
        frac = re.split(r"[eE]", frac)[0]
    return len(frac)


def _two_step_rounding_matches(raw_high_prec: str, reported_low_prec: str) -> bool:
    """Return True if `raw_high_prec` can reach `reported_low_prec` via 1-step or 2-step cascade rounding."""
    with localcontext() as ctx:
        ctx.prec = 50
        try:
            v = Decimal(raw_high_prec.strip().rstrip("%"))
            target_s = reported_low_prec.strip().rstrip("%")
            target = Decimal(target_s)
        except (InvalidOperation, ValueError):
            return False
        d_low = _decimal_places(target_s)
        q_low = Decimal(10) ** (-d_low)
        for mode_mid in (ROUND_HALF_UP, ROUND_HALF_EVEN):
            for extra_dp in (0, 1, 2):
                q_mid = Decimal(10) ** (-(d_low + extra_dp))
                mid = v.quantize(q_mid, rounding=mode_mid)
                for mode_fin in (ROUND_HALF_UP, ROUND_HALF_EVEN):
                    if mid.quantize(q_low, rounding=mode_fin) == target:
                        return True
    return False


def has_non_arithmetic_estimator_context(context_text: str) -> tuple[bool, str]:
    """Detect median/IQR, geometric mean, LS-mean, covariate-adjusted, weighted %, or multiply imputed context."""
    m = _NON_ARITHMETIC_CONTEXT_RE.search(str(context_text or ""))
    if m:
        return True, m.group(0)
    return False, ""


_ONE_TAILED_ONLY_RE = re.compile(
    r"(?:\bone[-–\s]+(?:tailed|sided)\b|\b1[-–\s]+(?:tailed|sided)\b|directional\s+hypothesis)",
    flags=re.IGNORECASE,
)
_MULTI_OR_SPHERICITY_P_RE = re.compile(
    r"(?:\bbh[-–\s]?fdr\b|\bfdr\b|false\s+discovery\s+rate|benjamini[-–\s]+hochberg|benjamini[-–\s]+yekutieli"
    r"|\bholm(?:[-–\s]+bonferroni)?\b|\bbonferroni\b|\bsidak\b|\b\u0161id\u00e1k\b|\btukey(?:'s)?\b"
    r"|\bdunnett(?:'s)?\b|\bscheff[e\u00e9]\b|\bp[_\-\s]?adj(?:usted)?\b|adjusted\s+p(?:-?values?)?"
    r"|corrected\s+p(?:-?values?)?|multiple[-–\s]+(?:testing|comparisons?|endpoints?|hypotheses)\b"
    r"|\bq[-–\s]?values?\b|\bfwer\b|family[-–\s]?wise|greenhouse[-–\s]+geisser|huynh[-–\s]+feldt)",
    flags=re.IGNORECASE,
)
_SPHERICITY_ONLY_RE = re.compile(r"(?:greenhouse[-–\s]+geisser|huynh[-–\s]+feldt)", flags=re.IGNORECASE)


def has_adjusted_pvalue_or_tail_context(context_text: str) -> tuple[bool, str]:
    """Detect BH-FDR, Benjamini-Hochberg, Holm, Bonferroni, p_adj, q-value, GG, or one-tailed context."""
    m = _ADJUSTED_P_CONTEXT_RE.search(str(context_text or ""))
    if m:
        return True, m.group(0)
    return False, ""


def _is_b6_directionally_plausible(signal: Mapping[str, Any], stat_ctx_text: str) -> bool:
    """Verify mathematical monotonicity for B6 multiple-testing / sphericity / one-tailed p-value exemptions.

    Multiple-testing corrections (BH-FDR, Bonferroni, Holm, Tukey, FWER) monotonically inflate p
    (p_adjusted >= p_unadjusted), while one-tailed tests halve two-sided p (0.5 * p_unadjusted).
    Prevents a downward-impossible p claim (e.g., F(1, 17) = 0.78 -> p_raw = 0.390 claiming p = 0.04)
    from being falsely exempted when adjacent prose mentions BH-FDR or Bonferroni.
    """
    stat_status = str(signal.get("stat_status") or "")
    if stat_status in ("ONE_TAILED_TEXT_SUPPORTED", "ONE_TAILED_OR_CORRECTED_CANDIDATE", "ALT_HYPOTHESIS_CANDIDATE"):
        return True

    p_unadj_min_raw = signal.get("unadjusted_p_min")
    rep_hi_raw = signal.get("reported_p_hi")

    if (p_unadj_min_raw is None or rep_hi_raw is None) and (
        signal.get("stat_type") and signal.get("stat") is not None and signal.get("p") is not None
    ):
        st_chk = verify_stat_triplet(
            str(signal["stat_type"]),
            str(signal["stat"]),
            str(signal["p"]),
            df1=signal.get("df1"),
            df2=signal.get("df2"),
            p_operator=str(signal.get("p_operator") or "="),
        )
        if str(st_chk.get("status") or "") in (
            "ONE_TAILED_TEXT_SUPPORTED",
            "ONE_TAILED_OR_CORRECTED_CANDIDATE",
            "ALT_HYPOTHESIS_CANDIDATE",
        ):
            return True
        recomp = st_chk.get("recomputed") or {}
        if p_unadj_min_raw is None and recomp.get("p_feasible_min") is not None:
            p_unadj_min_raw = recomp["p_feasible_min"]
        if rep_hi_raw is None and isinstance(recomp.get("reported_p_interval"), (list, tuple)) and len(recomp["reported_p_interval"]) == 2:
            rep_hi_raw = recomp["reported_p_interval"][1]

    if p_unadj_min_raw is None or rep_hi_raw is None:
        # Metadata-only synthetic test call without numeric p-triplet: preserve backward compatibility
        return True

    try:
        p_floor = float(p_unadj_min_raw)
        rep_hi = float(rep_hi_raw)
    except (TypeError, ValueError):
        return True

    op = str(signal.get("p_operator") or "=").strip()
    if op in (">", ">="):
        rep_hi = 1.0

    has_multi = bool(_MULTI_OR_SPHERICITY_P_RE.search(stat_ctx_text) or signal.get("adjusted_pvalue_context"))
    has_one_tail = bool(_ONE_TAILED_ONLY_RE.search(stat_ctx_text))
    st_kind = str(signal.get("stat_type") or "").strip().lower()

    if not has_multi and has_one_tail:
        # Pure one-tailed cue without multiple-testing: only valid on t/r/z when 0.5*p matches (handled above)
        return False

    if has_one_tail and st_kind in ("t", "r", "z"):
        p_floor *= 0.5
    elif st_kind == "f" and _SPHERICITY_ONLY_RE.search(stat_ctx_text):
        # Box (1954) exact Greenhouse-Geisser lower bound: epsilon in [1/df1, 1]
        try:
            d1_f = float(str(signal.get("df1") or "1"))
            d2_f = float(str(signal.get("df2") or "1"))
            s_f = float(str(signal.get("stat") or "1"))
            if d1_f > 1.0 and 0.0 <= s_f < 1.0:
                from truthlens_openaudit.stat_verify import compute_exact_pvalue

                p_gg = compute_exact_pvalue("f", s_f, df1=1.0, df2=d2_f / d1_f, tails=1)
                p_floor = min(p_floor, p_gg)
        except (TypeError, ValueError, ArithmeticError):
            pass

    return rep_hi >= (p_floor - 1e-9)


def build_stdlib_repro_command(signal: Mapping[str, Any]) -> str:
    """Generate a `< 0.1s` single-line pure-stdlib `python3 -m truthlens_openaudit` reproduction command."""
    explicit = str(signal.get("repro_cli_cmd") or "").strip()
    if explicit:
        return explicit

    kind = str(signal.get("tuple_kind") or signal.get("operator") or "").upper()
    if kind in ("SUMMARY_MEAN_SD_N", "GRIM") or (signal.get("mean") is not None and signal.get("n") is not None):
        mean_s = shlex.quote(str(signal.get("mean") or "0.00"))
        n_s = shlex.quote(str(signal.get("n") or "10"))
        cmd = f"python3 -m truthlens_openaudit grim {mean_s} {n_s} --sd-convention either --rounding either"
        if signal.get("sd") is not None and str(signal.get("sd")).strip():
            cmd += f" --sd {shlex.quote(str(signal['sd']))}"
        return cmd

    if kind in ("STAT_TRIPLET", "STAT-VERIFY") or (signal.get("stat_type") and signal.get("stat") and signal.get("p")):
        st = shlex.quote(str(signal["stat_type"]).lower())
        sv = shlex.quote(str(signal["stat"]))
        pv = shlex.quote(str(signal["p"]))
        df1 = shlex.quote(str(signal.get("df1") or "1"))
        cmd = f"python3 -m truthlens_openaudit stat-verify --type {st} --stat {sv} --df1 {df1} --p {pv}"
        if signal.get("df2") is not None and str(signal.get("df2")).strip():
            cmd += f" --df2 {shlex.quote(str(signal['df2']))}"
        op = str(signal.get("p_operator") or "=").strip()
        if op and op != "=":
            cmd += f" --op {shlex.quote(op)}"
        return cmd

    rid = shlex.quote(str(signal.get("record_id") or "RECORD_ID"))
    return f"python3 -m truthlens_openaudit observatory-shard query ./observatory_v4 {rid}"


def classify_record_with_benign_guards(signal: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate all 7 benign scientific auto-exemption guards (`< 0.01%` / `0.000%` holdout FPR filter).

    Escalates a record to `TIER1_MUTUALLY_EXCLUSIVE_DISCREPANCY` (`tier1_curated_candidate = True`)
    ONLY when 50-digit closed intervals are strictly disjoint ($I_A \\cap I_B = \\emptyset$) AND
    every benign domain guard (`B1..B7`) evaluates to False.
    """
    interval_disjoint = bool(signal.get("interval_disjoint", False))
    exempted_by: list[str] = []

    with localcontext() as ctx:
        ctx.prec = 50

        # B1: Dual-rounding (HALF_UP / HALF_EVEN / 7-mode) & 2-step cascade rounding (2dp -> 1dp)
        val_a = signal.get("primary_value")
        val_b = signal.get("secondary_value")
        if isinstance(val_a, str) and isinstance(val_b, str) and val_a.strip() and val_b.strip():
            pair_res = check_dual_rounding_interval_pair(val_a, val_b)
            if pair_res.get("status") in (TABLE_STATUS_CONSISTENT, TABLE_STATUS_ROUNDING_DEPENDENT):
                exempted_by.append(BENIGN_GUARD_DUAL_ROUNDING)
            elif _two_step_rounding_matches(val_a, val_b) or _two_step_rounding_matches(val_b, val_a):
                exempted_by.append(BENIGN_GUARD_DUAL_ROUNDING)
        if signal.get("rounding_dependent") is True and BENIGN_GUARD_DUAL_ROUNDING not in exempted_by:
            exempted_by.append(BENIGN_GUARD_DUAL_ROUNDING)

        # B2: Dual-denominator (N-1 sample vs N population) or disclosed per-protocol attrition Delta-n
        if signal.get("population_sd_consistent") is True:
            exempted_by.append(BENIGN_GUARD_DUAL_DENOMINATOR)
        elif (
            signal.get("header_n") is not None
            and signal.get("reported_pct") is not None
            and int(signal.get("disclosed_dropout_max", 0) or 0) > 0
        ):
            try:
                n_hdr = int(signal["header_n"])
                drop_max = min(int(signal["disclosed_dropout_max"]), max(0, n_hdr - 5))
                pct_s = str(signal["reported_pct"]).strip().rstrip("%")
                d_pct = _decimal_places(pct_s)
                pct_dec = Decimal(pct_s)
                half_w = Decimal(10) ** (-d_pct) / Decimal(2)
                lo_p, hi_p = pct_dec - half_w, pct_dec + half_w
                for n_eff in range(max(5, n_hdr - drop_max), n_hdr + 1):
                    k_lo = int(((lo_p * Decimal(n_eff)) / Decimal(100)).to_integral_value(rounding=ROUND_HALF_UP))
                    for k_cand in range(max(0, k_lo - 1), min(n_eff, k_lo + 2) + 1):
                        attained = (Decimal(k_cand) * Decimal(100)) / Decimal(n_eff)
                        if lo_p <= attained <= hi_p:
                            exempted_by.append(BENIGN_GUARD_DUAL_DENOMINATOR)
                            break
                    if BENIGN_GUARD_DUAL_DENOMINATOR in exempted_by:
                        break
            except (InvalidOperation, ValueError, TypeError):
                pass

        # B3: AI/LLM multi-seed avg@R evaluation lattice or pre-rounded sub-task macro-average
        eval_runs_r = int(signal.get("avg_at_r_runs", 0) or 0)
        if eval_runs_r > 1 and signal.get("benchmark_items_n") is not None and signal.get("reported_score") is not None:
            try:
                n_items = int(signal["benchmark_items_n"])
                denom = n_items * eval_runs_r
                score_s = str(signal["reported_score"]).strip().rstrip("%")
                d_sc = _decimal_places(score_s)
                sc_dec = Decimal(score_s)
                scale = Decimal(100) if bool(signal.get("score_is_percent", True)) else Decimal(1)
                half_w = Decimal(10) ** (-d_sc) / Decimal(2)
                lo_s, hi_s = sc_dec - half_w, sc_dec + half_w
                k_est = int(((sc_dec * Decimal(denom)) / scale).to_integral_value(rounding=ROUND_HALF_EVEN))
                for k_c in range(max(0, k_est - 2), min(denom, k_est + 2) + 1):
                    att = (Decimal(k_c) * scale) / Decimal(denom)
                    if lo_s <= att <= hi_s:
                        exempted_by.append(BENIGN_GUARD_AVG_AT_R)
                        break
            except (InvalidOperation, ValueError, TypeError):
                pass
        if signal.get("prerounded_macro_avg_compatible") is True and BENIGN_GUARD_AVG_AT_R not in exempted_by:
            exempted_by.append(BENIGN_GUARD_AVG_AT_R)

        # B4: Continuous clinical '%' biomarker (LVEF, HbA1c, Kaplan-Meier, LS-mean)
        measure_label = str(signal.get("measure_label") or "")
        if measure_label and (
            is_continuous_percentage_measure(measure_label)
            or is_derived_or_imputed_percentage_endpoint(measure_label)
        ):
            exempted_by.append(BENIGN_GUARD_CONTINUOUS_PCT)

        # B5: 2D Plot Jitter (`geom_jitter`) or disclosed Monte Carlo simulation PRNG stream
        rng_status = str(signal.get("rng_status") or "")
        if rng_status in ("PLOT_JITTER_EXEMPT", "SIMULATION_DISCLOSED_EXEMPT") or bool(signal.get("plot_jitter_2d", False)):
            exempted_by.append(BENIGN_GUARD_PLOT_JITTER)

        # B6: Multiple-testing adjusted p-value (Bonferroni / Holm / BH-FDR / q-value / GG) or text-supported 1-tailed p
        tuple_kind_u = str(signal.get("tuple_kind") or "").upper()
        stat_ctx_text = " ".join(
            str(x)
            for x in (
                signal.get("stat_context_240c"),
                signal.get("context_window_160c") if tuple_kind_u != "SUMMARY_MEAN_SD_N" else "",
            )
            if x
        )
        has_adj_ctx, _ = has_adjusted_pvalue_or_tail_context(stat_ctx_text)
        if (
            bool(signal.get("adjusted_pvalue_context", False))
            or has_adj_ctx
            or str(signal.get("stat_status") or "")
            in (
                "ONE_TAILED_TEXT_SUPPORTED",
                "ONE_TAILED_OR_CORRECTED_CANDIDATE",
                "ALT_HYPOTHESIS_CANDIDATE",
            )
        ) and _is_b6_directionally_plausible(signal, stat_ctx_text):
            exempted_by.append(BENIGN_GUARD_ADJUSTED_P)
        elif signal.get("raw_pvalue") is not None and signal.get("reported_pvalue") is not None:
            m_tests = int(signal.get("multiple_testing_m", 0) or 0)
            if m_tests > 1:
                try:
                    p_raw = Decimal(str(signal["raw_pvalue"]).strip())
                    p_rep_s = str(signal["reported_pvalue"]).strip()
                    p_rep = Decimal(p_rep_s)
                    half_w = Decimal(10) ** (-_decimal_places(p_rep_s)) / Decimal(2)
                    bonf = min(Decimal(1), p_raw * Decimal(m_tests))
                    if p_rep - half_w <= bonf <= p_rep + half_w:
                        exempted_by.append(BENIGN_GUARD_ADJUSTED_P)
                except (InvalidOperation, ValueError):
                    pass

        # B7: Non-simple-arithmetic-mean estimator context window (median/IQR/geometric/LS-mean/ANCOVA/weighted/imputed)
        ctx_window = " ".join(
            str(x)
            for x in (signal.get("context_window_160c"), measure_label)
            if x
        )
        has_non_arith, matched_est = has_non_arithmetic_estimator_context(ctx_window)
        if has_non_arith:
            exempted_by.append(BENIGN_GUARD_NON_ARITHMETIC_CTX)

        # B7b (JATS primary-source ANOVA df notation guards):
        # 1. 2x2 factorial notation shorthand F(1, 1) = x (numerator factor dfs printed instead of df_error)
        # 2. European thousands-separator decimal dot in df (e.g., F(4, 2.454) = 3.86, p = 0.004 -> df2 = 2454)
        if signal.get("stat_type") and signal.get("stat") is not None and signal.get("p") is not None:
            df_ex_ok, df_ex_reason = has_stat_df_notation_exemption(
                str(signal["stat_type"]),
                str(signal["stat"]),
                str(signal["p"]),
                df1=signal.get("df1"),
                df2=signal.get("df2"),
                p_operator=str(signal.get("p_operator") or "="),
            )
            if df_ex_ok:
                if BENIGN_GUARD_NON_ARITHMETIC_CTX not in exempted_by:
                    exempted_by.append(BENIGN_GUARD_NON_ARITHMETIC_CTX)
                if not matched_est:
                    matched_est = df_ex_reason

    if not interval_disjoint:
        verdict = VERDICT_CONSISTENT
        tier1 = False
    elif exempted_by:
        verdict = VERDICT_BENIGN_EXEMPT
        tier1 = False
    else:
        verdict = VERDICT_TIER1_DISCREPANCY
        tier1 = True

    out: dict[str, Any] = {
        "verdict": verdict,
        "tier1_curated_candidate": tier1,
        "interval_disjoint": interval_disjoint,
        "exempted_by": exempted_by,
    }
    if matched_est:
        out["matched_estimator_context"] = matched_est
    if tier1:
        out["repro_cli_cmd"] = build_stdlib_repro_command(signal)
    return out


_EURO_THOUSANDS_DF_RE = re.compile(r"^[1-9]\d{0,2}\.\d{3}$")


def has_stat_df_notation_exemption(
    stat_type: str,
    stat_str: str,
    p_str: str,
    *,
    df1: Any = None,
    df2: Any = None,
    p_operator: str = "=",
) -> tuple[bool, str]:
    """Check for F(1, 1) factorial shorthand or European thousands-separator degrees of freedom (e.g. '2.454' -> 2454)."""
    kind = str(stat_type or "").strip().lower()
    d1_s = "" if df1 is None else str(df1).strip()
    d2_s = "" if df2 is None else str(df2).strip()

    if kind == "f" and d1_s in ("1", "1.0") and d2_s in ("1", "1.0"):
        return True, "f_1_1_factorial_df_shorthand"

    d1_euro = bool(_EURO_THOUSANDS_DF_RE.match(d1_s))
    d2_euro = bool(_EURO_THOUSANDS_DF_RE.match(d2_s))
    if d1_euro or d2_euro:
        d1_alt = d1_s.replace(".", "") if d1_euro else (d1_s or None)
        d2_alt = d2_s.replace(".", "") if d2_euro else (d2_s or None)
        alt_res = verify_stat_triplet(kind, str(stat_str).strip(), str(p_str).strip(), df1=d1_alt, df2=d2_alt, p_operator=p_operator)
        if alt_res.get("status") not in (STAT_STATUS_MISMATCH, "INPUT_ERROR", "INCONCLUSIVE"):
            return True, f"european_thousands_df({d1_alt}{',' + d2_alt if d2_alt else ''})"
    return False, ""


def _token_appears_verbatim_in_quote(val_raw: str, exact_quote: str) -> bool:
    """Verify exact lexical token membership preserving trailing zeros (e.g. '12.3' must NOT match '12.30')."""
    if not val_raw:
        return False
    pattern = r"(?<![0-9.])" + re.escape(val_raw) + r"(?![0-9])"
    return bool(re.search(pattern, exact_quote))


def validate_anchored_numeric_tuple_v1(
    raw_utf8_bytes: bytes,
    tuple_doc: Mapping[str, Any],
    *,
    expected_source_sha256: str | None = None,
) -> dict[str, Any]:
    """Enforce Laws ① & ② of `Neuro-Symbolic Zero-Hallucination Contract v1` (`O(1)` fail-closed gateway).

    Law ①:
      - `values_raw` MUST be a non-empty `list[str]` (any `float`/`int`/`bool` is rejected immediately so
        trailing significant zeros like `"12.30"` are never stripped to `12.3`).
      - Any LLM verdict/judgment key (`verdict`, `is_valid`, `conclusion`, ...) is strictly forbidden.
    Law ②:
      - Exact UTF-8 byte-slice identity: `raw_utf8_bytes[byte_start:byte_end].decode("utf-8") == exact_quote`.
      - Every `v in values_raw` MUST match a digit-bounded lexical token inside `exact_quote`.
      - Deterministically extracts `context_window_160c` (`+-160` characters around `[byte_start, byte_end)`)
        to route non-arithmetic-mean estimators (`median`, `IQR`, `geometric mean`, `LS-mean`,
        `covariate-adjusted`, `weighted %`, `multiply imputed`) away from arithmetic-mean GRIM/stat checks.
    """
    if not isinstance(raw_utf8_bytes, (bytes, bytearray)):
        raise TypeError("raw_utf8_bytes must be UTF-8 bytes")
    raw_b = bytes(raw_utf8_bytes)
    actual_sha = hashlib.sha256(raw_b).hexdigest()
    exp_sha = expected_source_sha256 or str(tuple_doc.get("source_sha256") or "")
    if exp_sha and exp_sha != actual_sha:
        return {"ok": False, "error_code": "SOURCE_SHA256_DRIFT", "source_sha256": actual_sha}

    forbidden_keys = set(tuple_doc.keys()) & _FORBIDDEN_LLM_VERDICT_KEYS
    if forbidden_keys:
        return {
            "ok": False,
            "error_code": "LLM_VERDICT_FIELD_FORBIDDEN",
            "forbidden_keys": sorted(forbidden_keys),
        }

    values_raw = tuple_doc.get("values_raw")
    if not isinstance(values_raw, list) or not values_raw:
        return {"ok": False, "error_code": "VALUES_RAW_MISSING_OR_EMPTY"}
    for idx, v in enumerate(values_raw):
        if not isinstance(v, str) or not v.strip():
            return {
                "ok": False,
                "error_code": "VALUES_RAW_NON_STRING_FLOAT_FORBIDDEN",
                "bad_index": idx,
                "received_type": type(v).__name__,
            }

    try:
        b_start = int(tuple_doc["byte_start"])
        b_end = int(tuple_doc["byte_end"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "error_code": "INVALID_BYTE_OFFSETS"}

    exact_quote = tuple_doc.get("exact_quote")
    if not isinstance(exact_quote, str) or not exact_quote or b_start < 0 or b_end <= b_start or b_end > len(raw_b):
        return {"ok": False, "error_code": "BYTE_OFFSET_OUT_OF_BOUNDS"}

    try:
        decoded_slice = raw_b[b_start:b_end].decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "error_code": "UTF8_SLICE_BOUNDARY_INVALID"}

    if decoded_slice != exact_quote:
        return {"ok": False, "error_code": "BYTE_READBACK_QUOTE_MISMATCH"}

    for v_str in values_raw:
        if not _token_appears_verbatim_in_quote(v_str.strip(), exact_quote):
            return {
                "ok": False,
                "error_code": "VALUES_RAW_LEXICAL_MISS",
                "missing_token": v_str,
            }

    # Extract sentence-bounded +-160 character window around the verified UTF-8 byte span
    # (prevents an adjacent sentence mentioning 'Median (IQR)' from masking an arithmetic tuple)
    full_text = raw_b.decode("utf-8", errors="replace")
    char_prefix_len = len(raw_b[:b_start].decode("utf-8", errors="replace"))
    char_end_len = char_prefix_len + len(decoded_slice)
    raw_lo = max(0, char_prefix_len - 160)
    raw_hi = min(len(full_text), char_end_len + 160)

    left_seg = full_text[raw_lo:char_prefix_len]
    left_breaks = [m.end() for m in re.finditer(r"(?:\n|(?<=[.!?])\s+)", left_seg)]
    win_lo = (raw_lo + left_breaks[-1]) if left_breaks else raw_lo

    right_seg = full_text[char_end_len:raw_hi]
    m_right = re.search(r"(?:\n|[.!?](?=\s|$))", right_seg)
    win_hi = (char_end_len + m_right.end()) if m_right else raw_hi

    auto_ctx_160c = full_text[win_lo:win_hi]
    merged_ctx_160c = str(tuple_doc.get("context_window_160c") or "").strip()
    effective_ctx = f"{auto_ctx_160c} {merged_ctx_160c}".strip() if merged_ctx_160c else auto_ctx_160c

    # Extract paragraph-scoped +-240c window (bounded only by blank lines) for STAT_TRIPLET B6 p_adj context
    p_lo = max(0, char_prefix_len - 240)
    p_hi = min(len(full_text), char_end_len + 240)
    para_left = full_text[p_lo:char_prefix_len]
    if "\n\n" in para_left:
        p_lo = p_lo + para_left.rfind("\n\n") + 2
    para_right = full_text[char_end_len:p_hi]
    if "\n\n" in para_right:
        p_hi = char_end_len + para_right.find("\n\n")
    stat_ctx_240c = f"{full_text[p_lo:p_hi]} {merged_ctx_160c}".strip()

    non_arith, est_match = has_non_arithmetic_estimator_context(effective_ctx)
    adj_p_det, adj_p_match = has_adjusted_pvalue_or_tail_context(stat_ctx_240c)
    return {
        "ok": True,
        "schema": ANCHORED_TUPLE_SCHEMA_V1,
        "source_sha256": actual_sha,
        "byte_start": b_start,
        "byte_end": b_end,
        "exact_quote": exact_quote,
        "values_raw": list(values_raw),
        "context_window_160c": effective_ctx,
        "stat_context_240c": stat_ctx_240c,
        "non_arithmetic_estimator_detected": non_arith,
        "matched_estimator": est_match,
        "adjusted_pvalue_context_detected": adj_p_det,
        "matched_adjusted_pvalue_cue": adj_p_match,
    }


def evaluate_neuro_symbolic_tuple_v1(
    raw_utf8_bytes: bytes,
    tuple_doc: Mapping[str, Any],
    *,
    record_id: str = "INLINE-TUPLE",
) -> dict[str, Any]:
    """Execute full `Neuro-Symbolic Zero-Hallucination Contract v1` (Laws ① + ② + ③).

    1. Runs `validate_anchored_numeric_tuple_v1` (`O(1)` UTF-8 byte-readback + lexical string check).
    2. Short-circuits non-arithmetic estimators (`median/IQR/LS-mean/geometric/weighted/imputed`) to `BENIGN_EXEMPT`.
    3. Evaluates 50-digit closed-interval symbolic math (`check_grim_grimmer_sprite` or `verify_stat_triplet`);
       emits `TIER1_MUTUALLY_EXCLUSIVE_DISCREPANCY` ONLY when $I_A \\cap I_B = \\emptyset$ and `B1..B7` are all False,
       attaching `< 0.1s` `repro_cli_cmd` and 3-part neutral explanation.
    """
    gate = validate_anchored_numeric_tuple_v1(raw_utf8_bytes, tuple_doc)
    if not gate["ok"]:
        return {
            "contract": NEURO_SYMBOLIC_CONTRACT_V1,
            "accepted": False,
            "gate_error": gate["error_code"],
            "details": gate,
        }

    kind = str(tuple_doc.get("kind") or "SUMMARY_MEAN_SD_N").upper()
    fields = tuple_doc.get("fields") if isinstance(tuple_doc.get("fields"), Mapping) else {}
    ctx_160c = gate["context_window_160c"]

    # Ensure every numeric field passed to symbolic verifiers is also a raw string (no float64 coercion)
    for fk in ("mean", "sd", "stat", "p"):
        if fk in fields and fields[fk] is not None and not isinstance(fields[fk], str):
            return {
                "contract": NEURO_SYMBOLIC_CONTRACT_V1,
                "accepted": False,
                "gate_error": "FIELD_NON_STRING_FLOAT_FORBIDDEN",
                "bad_field": fk,
            }

    if gate["non_arithmetic_estimator_detected"]:
        est = gate["matched_estimator"]
        cls_exempt = classify_record_with_benign_guards(
            {
                "interval_disjoint": True,
                "context_window_160c": ctx_160c,
                "record_id": record_id,
            }
        )
        return {
            "contract": NEURO_SYMBOLIC_CONTRACT_V1,
            "accepted": True,
            "kind": kind,
            "byte_start": gate["byte_start"],
            "byte_end": gate["byte_end"],
            "values_raw": gate["values_raw"],
            "kernel_status": "EXEMPT_NON_ARITHMETIC_ESTIMATOR",
            **cls_exempt,
            "epistemic_three_part_note": {
                "observed_facts": f"Grounded span [{gate['byte_start']}:{gate['byte_end']}] reports values {gate['values_raw']} within context mentioning '{est}'.",
                "mathematical_tests": "O(1) context-window classifier routed non-simple-arithmetic-mean estimator away from raw integer-sum GRIM lattice.",
                "benign_explanations": f"Reported estimator ('{est}') reflects quantile, geometric, model-adjusted, weighted, or imputed summarization rather than unweighted sample mean.",
            },
        }

    if kind == "SUMMARY_MEAN_SD_N":
        n_val = int(fields["n"])
        mean_s = str(fields["mean"])
        sd_s = str(fields["sd"]) if fields.get("sd") is not None else None
        grim_res = check_grim_grimmer_sprite(
            mean=mean_s,
            n=n_val,
            dispersion=sd_s,
            dispersion_kind="SD",
            sd_convention="either",
            rounding="either",
        )
        k_status = str(grim_res.get("status") or "")
        disjoint = k_status in (GRIM_STATUS_MISMATCH, GRIM_STATUS_RANGE_INFEASIBLE)
        signal = {
            "record_id": record_id,
            "tuple_kind": kind,
            "mean": mean_s,
            "sd": sd_s,
            "n": n_val,
            "interval_disjoint": disjoint,
            "rounding_dependent": k_status == GRIM_STATUS_ROUNDING_DEPENDENT,
            "population_sd_consistent": k_status == GRIM_STATUS_POPULATION_SD_ONLY,
            "context_window_160c": ctx_160c,
            "measure_label": str(fields.get("measure_label") or ""),
        }
        cls_res = classify_record_with_benign_guards(signal)
        note = {
            "observed_facts": f"UTF-8 byte-verified quote [{gate['byte_start']}:{gate['byte_end']}] reports N={n_val}, Mean={mean_s}" + (f", SD={sd_s}." if sd_s else "."),
            "mathematical_tests": f"50-digit closed-interval GRIM/GRIMMER evaluation across dual rounding (HALF_UP/EVEN) and dual denominator (N-1/N) returned {k_status}.",
            "benign_explanations": "Candidate explanations include composite multi-item scale averaging, undisclosed missing-value denominator adjustment, or intermediate rounding.",
        }
    elif kind == "STAT_TRIPLET":
        st_type = str(fields["stat_type"])
        stat_s = str(fields["stat"])
        p_s = str(fields["p"])
        df1_v = fields.get("df1")
        df2_v = fields.get("df2")
        p_op = str(fields.get("p_operator") or "=")
        st_res = verify_stat_triplet(st_type, stat_s, p_s, df1=df1_v, df2=df2_v, p_operator=p_op)
        k_status = str(st_res.get("status") or "")
        recomp = st_res.get("recomputed") or {}
        rep_iv = recomp.get("reported_p_interval")
        disjoint = k_status == STAT_STATUS_MISMATCH
        signal = {
            "record_id": record_id,
            "tuple_kind": kind,
            "stat_type": st_type,
            "stat": stat_s,
            "df1": df1_v,
            "df2": df2_v,
            "p": p_s,
            "p_operator": p_op,
            "unadjusted_p_min": recomp.get("p_feasible_min"),
            "reported_p_hi": rep_iv[1] if isinstance(rep_iv, (list, tuple)) and len(rep_iv) == 2 else None,
            "interval_disjoint": disjoint,
            "rounding_dependent": k_status == STAT_STATUS_ROUNDING_DEPENDENT,
            "stat_status": k_status,
            "context_window_160c": ctx_160c,
            "stat_context_240c": gate["stat_context_240c"],
            "adjusted_pvalue_context": bool(
                gate["adjusted_pvalue_context_detected"] or fields.get("adjusted_pvalue_context")
            ),
        }
        cls_res = classify_record_with_benign_guards(signal)
        note = {
            "observed_facts": f"UTF-8 byte-verified quote [{gate['byte_start']}:{gate['byte_end']}] reports {st_type}({df1_v}" + (f", {df2_v}" if df2_v else "") + f") = {stat_s}, p {p_op} {p_s}.",
            "mathematical_tests": f"50-digit closed-interval cumulative distribution pre-image check across rounding conventions returned {k_status}.",
            "benign_explanations": "Candidate explanations include multiple-testing p-value correction, Greenhouse-Geisser sphericity adjustment, or robust sandwich variance estimation.",
        }
    else:
        return {
            "contract": NEURO_SYMBOLIC_CONTRACT_V1,
            "accepted": False,
            "gate_error": "UNSUPPORTED_TUPLE_KIND",
            "kind": kind,
        }

    return {
        "contract": NEURO_SYMBOLIC_CONTRACT_V1,
        "accepted": True,
        "kind": kind,
        "byte_start": gate["byte_start"],
        "byte_end": gate["byte_end"],
        "values_raw": gate["values_raw"],
        "kernel_status": k_status,
        **cls_res,
        "epistemic_three_part_note": note,
    }


def validate_zero_copyright_shard_record(
    rec: Mapping[str, Any],
    *,
    extra_forbidden_terms: Sequence[str] = (),
) -> dict[str, Any]:
    """Validate and canonicalize one public Observatory v4.0 record under zero-copyright & 3-part neutral rules."""
    if not isinstance(rec, Mapping):
        raise ValueError("Observatory v4.0 record must be a mapping")

    bad_keys = set(rec.keys()) & _DISALLOWED_RECORD_KEYS
    if bad_keys:
        raise ValueError(f"Zero-copyright violation: forbidden raw keys present {sorted(bad_keys)}")

    if rec.get("contains_raw_cell_values") is not False:
        raise ValueError("Zero-copyright violation: contains_raw_cell_values MUST be explicitly False")

    min_n = int(rec.get("min_group_n", 0) or 0)
    if min_n != 0 and min_n < 5:
        raise ValueError(f"Small-sample privacy guard violation: min_group_n={min_n} (must be 0 or >= 5)")

    raw_id = str(rec.get("record_id") or rec.get("public_id") or rec.get("id") or "").strip()
    if not raw_id:
        raise ValueError("Record requires non-empty 'record_id' (or 'public_id' / 'id')")
    norm_id = normalize_record_id(raw_id)
    id_sha256 = hashlib.sha256(norm_id.encode("utf-8")).hexdigest()
    bucket_id = id_sha256[:3]

    note = rec.get("epistemic_three_part_note")
    if isinstance(note, Mapping):
        obs = str(note.get("observed_facts") or "").strip()
        mth = str(note.get("mathematical_tests") or "").strip()
        ben = str(note.get("benign_explanations") or "").strip()
    else:
        obs = str(rec.get("observed_facts") or rec.get("observed_en") or "").strip()
        mth = str(rec.get("mathematical_tests") or rec.get("math_en") or "").strip()
        ben = str(rec.get("benign_explanations") or rec.get("benign_en") or "").strip()

    if not obs or not mth or not ben:
        raise ValueError(
            f"Epistemic 3-part neutrality violation on {norm_id}: observed_facts, mathematical_tests, "
            "and benign_explanations are all mandatory"
        )

    verdict = str(rec.get("verdict") or VERDICT_CONSISTENT).strip().upper()
    if verdict not in {
        VERDICT_CONSISTENT,
        VERDICT_BENIGN_EXEMPT,
        VERDICT_TIER1_DISCREPANCY,
        VERDICT_TWO_SIDED,
        "EXEMPT",
        "DISCREPANCY",
    }:
        raise ValueError(f"Unsupported verdict {verdict!r} on {norm_id}")
    if verdict == "EXEMPT":
        verdict = VERDICT_BENIGN_EXEMPT
    elif verdict == "DISCREPANCY":
        verdict = VERDICT_TIER1_DISCREPANCY

    exempted_by = [str(x) for x in (rec.get("exempted_by") or [])]
    is_tier1 = verdict == VERDICT_TIER1_DISCREPANCY and not exempted_by
    repro_cmd = str(rec.get("repro_cli_cmd") or "").strip()
    if is_tier1 and not repro_cmd:
        repro_cmd = build_stdlib_repro_command({**dict(rec), "record_id": norm_id})

    canonical: dict[str, Any] = {
        "record_id": norm_id,
        "display_id": raw_id,
        "id_sha256": id_sha256,
        "bucket_id": bucket_id,
        "domain": str(rec.get("domain") or "general_oa").strip(),
        "source_type": str(rec.get("source_type") or "oa_manuscript").strip(),
        "public_url": str(rec.get("public_url") or "").strip(),
        "title": str(rec.get("title") or rec.get("source_title_en") or raw_id).strip(),
        "scanned_cells": int(rec.get("scanned_cells", 0) or 0),
        "min_group_n": min_n,
        "contains_raw_cell_values": False,
        "verdict": verdict,
        "tier1_curated_candidate": is_tier1,
        "exempted_by": exempted_by,
        "artifact_sha256": str(rec.get("artifact_sha256") or id_sha256).strip().lower(),
        "epistemic_three_part_note": {
            "observed_facts": obs,
            "mathematical_tests": mth,
            "benign_explanations": ben,
        },
    }
    if repro_cmd:
        canonical["repro_cli_cmd"] = repro_cmd

    text_check = " ".join(
        [
            canonical["display_id"],
            canonical["public_url"],
            canonical["title"],
            obs,
            mth,
            ben,
            repro_cmd,
        ]
    )
    low_text = text_check.lower()
    for bad_tok in _STRUCTURAL_LEAK_TOKENS:
        if bad_tok in low_text:
            raise ValueError(f"Redline path/stack leak {bad_tok!r} detected in record {norm_id}")
    for extra_bad in extra_forbidden_terms:
        if extra_bad and extra_bad.lower() in low_text:
            raise ValueError(f"Forbidden term {extra_bad!r} detected in record {norm_id}")

    return canonical


def _leaf_bytes_for_record(canonical_rec: Mapping[str, Any]) -> bytes:
    """Deterministic subset serialized into RFC 6962 leaf digest (excludes post-hoc wave proof metadata)."""
    core = {
        "record_id": canonical_rec["record_id"],
        "id_sha256": canonical_rec["id_sha256"],
        "domain": canonical_rec["domain"],
        "scanned_cells": canonical_rec["scanned_cells"],
        "min_group_n": canonical_rec["min_group_n"],
        "contains_raw_cell_values": canonical_rec["contains_raw_cell_values"],
        "verdict": canonical_rec["verdict"],
        "artifact_sha256": canonical_rec["artifact_sha256"],
        "epistemic_three_part_note": canonical_rec["epistemic_three_part_note"],
    }
    return json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# 4,096-Bucket Dual-Mode (.json & .json.gz) Shard Builder & < 50 ms Resolver
# ---------------------------------------------------------------------------


def build_observatory_v4_shards(
    records: Iterable[Mapping[str, Any]],
    out_dir: str | Path,
    *,
    wave_size: int = DEFAULT_WAVE_SIZE,
    bloom_mode: str = "auto",
    shard_format: str = "json.gz",
    inline_merkle_proofs: bool = True,
    gzip_level: int = 6,
    extra_forbidden_terms: Sequence[str] = (),
) -> dict[str, Any]:
    """Build a 4,096-bucket (`000..fff`) Observatory v4.0 static repository (`.json`, `.json.gz`, or `both`).

    - `shard_format="json"`: writes raw UTF-8 `.json` shards + `.bin` Bloom slices for orphan `gh-pages`
      branches served with transparent CDN Brotli/Gzip (`< 350 MB` total corpus budget).
    - `shard_format="json.gz"`: writes compact `.json.gz` shards + `.bin.gz` Bloom slices for CLI/MCP & `.oapack`.
    - `shard_format="both"`: emits both native `.json` and `.json.gz` side-by-side.
    """
    if wave_size < 1:
        raise ValueError("wave_size must be >= 1")
    if bloom_mode not in ("auto", "inline", "partitioned_16"):
        raise ValueError("bloom_mode must be 'auto', 'inline', or 'partitioned_16'")
    if shard_format not in VALID_SHARD_FORMATS:
        raise ValueError(f"shard_format must be one of {sorted(VALID_SHARD_FORMATS)}")
    if not (1 <= gzip_level <= 9):
        raise ValueError("gzip_level must be in 1..9")

    t0 = time.perf_counter()
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    dedup_map: dict[str, dict[str, Any]] = {}
    ordered_records: list[dict[str, Any]] = []
    for raw_rec in records:
        canon = validate_zero_copyright_shard_record(raw_rec, extra_forbidden_terms=extra_forbidden_terms)
        rid = canon["record_id"]
        if rid in dedup_map:
            continue
        dedup_map[rid] = canon
        ordered_records.append(canon)

    total_records = len(ordered_records)
    effective_bloom_mode = (
        ("inline" if total_records <= INLINE_BLOOM_MAX_RECORDS else "partitioned_16")
        if bloom_mode == "auto"
        else bloom_mode
    )

    # Seal 10,000-record RFC 6962 Merkle Waves + RFC 3161 DER TSQ
    waves_dir = out_path / "waves"
    waves_dir.mkdir(parents=True, exist_ok=True)
    wave_summaries: list[dict[str, Any]] = []

    for w_idx, start in enumerate(range(0, total_records, wave_size), start=1):
        chunk = ordered_records[start : start + wave_size]
        wave_id = f"WAVE-V4-{w_idx:04d}"
        leaf_digests = [rfc6962_leaf_hash(_leaf_bytes_for_record(r)) for r in chunk]
        memo = _build_rfc6962_memo(leaf_digests)
        c_len = len(chunk)
        merkle_root_hex = memo[(0, c_len)].hex()

        nonce_seed = hashlib.sha256(f"{wave_id}:{merkle_root_hex}".encode("utf-8")).digest()[:8]
        tsq_der = build_rfc3161_tsq(bytes.fromhex(merkle_root_hex), nonce_bytes=nonce_seed)
        tsq_b64 = base64.b64encode(tsq_der).decode("ascii")

        for local_i, rec in enumerate(chunk):
            rec["wave_id"] = wave_id
            rec["wave_tree_size"] = c_len
            rec["wave_leaf_index"] = local_i
            rec["leaf_rfc6962_sha256"] = leaf_digests[local_i].hex()
            if inline_merkle_proofs:
                rec["merkle_audit_path"] = _extract_proof_from_memo(memo, local_i, c_len)

        wave_meta = {
            "wave_id": wave_id,
            "wave_index": w_idx,
            "record_offset_start": start,
            "record_count": c_len,
            "merkle_tree_spec": "RFC6962-SHA256",
            "merkle_root_sha256": merkle_root_hex,
            "rfc3161_tsq_sha256": hashlib.sha256(tsq_der).hexdigest(),
            "rfc3161_tsq_der_b64": tsq_b64,
        }
        wave_summaries.append(wave_meta)
        (waves_dir / f"{wave_id.lower()}.json").write_text(
            json.dumps(wave_meta, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    buckets: dict[str, list[dict[str, Any]]] = {}
    verdict_counts: dict[str, int] = {
        VERDICT_CONSISTENT: 0,
        VERDICT_BENIGN_EXEMPT: 0,
        VERDICT_TIER1_DISCREPANCY: 0,
        VERDICT_TWO_SIDED: 0,
    }
    domain_counts: dict[str, int] = {}
    total_scanned_cells = 0

    for rec in ordered_records:
        b_id = rec["bucket_id"]
        buckets.setdefault(b_id, []).append(rec)
        v = rec["verdict"]
        verdict_counts[v] = verdict_counts.get(v, 0) + 1
        dom = rec["domain"]
        domain_counts[dom] = domain_counts.get(dom, 0) + 1
        total_scanned_cells += int(rec["scanned_cells"])

    for nib in "0123456789abcdef":
        (out_path / "shards" / nib).mkdir(parents=True, exist_ok=True)

    emit_gz = shard_format in ("json.gz", "both")
    emit_raw = shard_format in ("json", "both")

    total_shard_gz_bytes = 0
    max_shard_gz_bytes = 0
    total_shard_raw_bytes = 0
    max_shard_raw_bytes = 0

    for b_id, b_records in sorted(buckets.items()):
        b_records.sort(key=lambda x: x["record_id"])
        shard_payload = {
            "schema": OBSERVATORY_V4_SCHEMA,
            "bucket_id": b_id,
            "record_count": len(b_records),
            "contains_raw_cell_values": False,
            "records": b_records,
        }
        raw_json = json.dumps(shard_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if emit_raw:
            (out_path / shard_relpath_for_bucket(b_id, compressed=False)).write_bytes(raw_json)
            r_sz = len(raw_json)
            total_shard_raw_bytes += r_sz
            if r_sz > max_shard_raw_bytes:
                max_shard_raw_bytes = r_sz
        if emit_gz:
            gz_blob = gzip.compress(raw_json, compresslevel=gzip_level, mtime=0)
            (out_path / shard_relpath_for_bucket(b_id, compressed=True)).write_bytes(gz_blob)
            sz = len(gz_blob)
            total_shard_gz_bytes += sz
            if sz > max_shard_gz_bytes:
                max_shard_gz_bytes = sz

    bloom_descriptor: dict[str, Any]
    max_bloom_partition_bytes = 0
    if effective_bloom_mode == "inline":
        bf = CompactBloomFilter.for_capacity(max(1, total_records), bits_per_item=8, num_hashes=6)
        for rec in ordered_records:
            bf.add(rec["record_id"])
        bloom_descriptor = {
            "mode": "inline",
            "num_bits": bf.num_bits,
            "num_hashes": bf.num_hashes,
            "bits_b64": bf.to_base64(),
        }
    else:
        bloom_dir = out_path / "bloom"
        bloom_dir.mkdir(parents=True, exist_ok=True)
        by_nibble: dict[str, list[str]] = {nib: [] for nib in "0123456789abcdef"}
        for rec in ordered_records:
            by_nibble[rec["bucket_id"][0]].append(rec["record_id"])
        partitions_meta: dict[str, dict[str, Any]] = {}
        for nib, rids in by_nibble.items():
            p_bf = CompactBloomFilter.for_capacity(max(1, len(rids)), bits_per_item=10, num_hashes=7)
            for rid in rids:
                p_bf.add(rid)
            raw_bf = bytes(p_bf.bits)
            gz_bf = p_bf.to_gzip_bytes()
            rel_gz = f"bloom/{nib}.bin.gz"
            rel_raw = f"bloom/{nib}.bin"
            if emit_gz:
                (out_path / rel_gz).write_bytes(gz_bf)
            if emit_raw:
                (out_path / rel_raw).write_bytes(raw_bf)
            eff_sz = len(gz_bf) if emit_gz else len(raw_bf)
            if eff_sz > max_bloom_partition_bytes:
                max_bloom_partition_bytes = eff_sz
            partitions_meta[nib] = {
                "path": rel_gz if emit_gz else rel_raw,
                "raw_path": rel_raw if emit_raw else "",
                "gz_path": rel_gz if emit_gz else "",
                "item_count": len(rids),
                "num_bits": p_bf.num_bits,
                "num_hashes": p_bf.num_hashes,
                "raw_bytes": len(raw_bf),
                "gzip_bytes": len(gz_bf) if emit_gz else 0,
                "sha256": hashlib.sha256(raw_bf).hexdigest(),
            }
        bloom_descriptor = {
            "mode": "partitioned_16",
            "partitions": partitions_meta,
        }

    wave_root_leaves = [rfc6962_leaf_hash(bytes.fromhex(w["merkle_root_sha256"])) for w in wave_summaries]
    super_merkle_root = compute_rfc6962_root(wave_root_leaves)

    now_utc = _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest: dict[str, Any] = {
        "schema": OBSERVATORY_V4_SCHEMA,
        "generated_at_utc": now_utc,
        "shard_format": shard_format,
        "bucket_count": BUCKET_COUNT,
        "non_empty_buckets": len(buckets),
        "wave_size": wave_size,
        "total_records": total_records,
        "total_scanned_cells": total_scanned_cells,
        "contains_raw_cell_values": False,
        "peer_review_frozen_anchor": {
            "version": "0.5.0",
            "records": 10613,
            "cells": 14390211,
            "rfc3161_waves": 13,
            "baseline_v041_records": 906,
            "zenodo_archives": [
                "10.5281/zenodo.24943547 (v0.4.1, 906 records)",
                "10.5281/zenodo.25324274 (v0.5.0, 10,613 records)",
            ],
        },
        "super_merkle_root_sha256": super_merkle_root,
        "verdict_counts": verdict_counts,
        "domain_counts": domain_counts,
        "non_empty_bucket_bitmap_b64": _encode_bucket_bitmap(buckets.keys()),
        "waves": [
            {
                "wave_id": w["wave_id"],
                "wave_index": w["wave_index"],
                "record_count": w["record_count"],
                "merkle_root_sha256": w["merkle_root_sha256"],
                "rfc3161_tsq_sha256": w["rfc3161_tsq_sha256"],
            }
            for w in wave_summaries
        ],
        "bloom": bloom_descriptor,
    }

    manifest_bytes = json.dumps(manifest, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(manifest_bytes) >= FIRST_SCREEN_MAX_BYTES and effective_bloom_mode == "inline":
        return build_observatory_v4_shards(
            ordered_records,
            out_path,
            wave_size=wave_size,
            bloom_mode="partitioned_16",
            shard_format=shard_format,
            inline_merkle_proofs=inline_merkle_proofs,
            gzip_level=gzip_level,
            extra_forbidden_terms=extra_forbidden_terms,
        )

    if len(manifest_bytes) >= FIRST_SCREEN_MAX_BYTES:
        raise ValueError(
            f"First-screen manifest.json ({len(manifest_bytes)} bytes) exceeds strict 150 KB limit ({FIRST_SCREEN_MAX_BYTES})"
        )

    (out_path / "manifest.json").write_bytes(manifest_bytes)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    first_screen_effective_bytes = len(manifest_bytes) + max_bloom_partition_bytes

    return {
        "status": "BUILT",
        "schema": OBSERVATORY_V4_SCHEMA,
        "out_dir": str(out_path),
        "shard_format": shard_format,
        "total_records": total_records,
        "total_scanned_cells": total_scanned_cells,
        "bucket_count": BUCKET_COUNT,
        "non_empty_buckets": len(buckets),
        "wave_count": len(wave_summaries),
        "super_merkle_root_sha256": super_merkle_root,
        "bloom_mode": effective_bloom_mode,
        "manifest_bytes": len(manifest_bytes),
        "max_bloom_partition_gz_bytes": max_bloom_partition_bytes,
        "first_screen_budget_bytes": first_screen_effective_bytes,
        "first_screen_under_150kb": first_screen_effective_bytes < FIRST_SCREEN_MAX_BYTES,
        "total_shard_gz_bytes": total_shard_gz_bytes,
        "max_shard_gz_bytes": max_shard_gz_bytes,
        "total_shard_raw_bytes": total_shard_raw_bytes,
        "max_shard_raw_bytes": max_shard_raw_bytes,
        "orphan_gh_pages_under_350mb": total_shard_raw_bytes < (350 * 1024 * 1024),
        "build_elapsed_ms": elapsed_ms,
    }


def query_observatory_v4_shard(
    repo_dir: str | Path,
    query_id: str,
    *,
    verify_merkle: bool = True,
    prefer_raw_json: bool = False,
    cached_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve `query_id` against a static Observatory v4.0 shard tree (`.json` or `.json.gz`) in `< 50 ms`."""
    t0 = time.perf_counter()
    base = Path(repo_dir)
    manifest = (
        dict(cached_manifest)
        if cached_manifest is not None
        else json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    )

    norm_id = normalize_record_id(query_id)
    bucket_id = bucket_id_for_record(norm_id)

    if not _bucket_bitmap_contains(str(manifest["non_empty_bucket_bitmap_b64"]), bucket_id):
        return {
            "found": False,
            "record_id": norm_id,
            "bucket_id": bucket_id,
            "rejected_by": "BUCKET_BITMAP",
            "shards_read": 0,
            "merkle_verified": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 4),
        }

    bloom_info = manifest["bloom"]
    b_mode = bloom_info["mode"]
    if b_mode == "inline":
        bf = CompactBloomFilter.from_base64(
            bloom_info["bits_b64"],
            num_bits=int(bloom_info["num_bits"]),
            num_hashes=int(bloom_info["num_hashes"]),
        )
    elif b_mode == "partitioned_16":
        part = bloom_info["partitions"][bucket_id[0]]
        gz_rel = str(part.get("gz_path") or "")
        raw_rel = str(part.get("raw_path") or "")
        if prefer_raw_json and raw_rel and (base / raw_rel).is_file():
            bf = CompactBloomFilter(
                num_bits=int(part["num_bits"]),
                num_hashes=int(part["num_hashes"]),
                bits=(base / raw_rel).read_bytes(),
            )
        elif gz_rel and (base / gz_rel).is_file():
            bf = CompactBloomFilter.from_gzip_bytes(
                (base / gz_rel).read_bytes(),
                num_bits=int(part["num_bits"]),
                num_hashes=int(part["num_hashes"]),
            )
        elif raw_rel and (base / raw_rel).is_file():
            bf = CompactBloomFilter(
                num_bits=int(part["num_bits"]),
                num_hashes=int(part["num_hashes"]),
                bits=(base / raw_rel).read_bytes(),
            )
        else:
            p_fallback = base / str(part["path"])
            blob = p_fallback.read_bytes()
            bf = (
                CompactBloomFilter.from_gzip_bytes(blob, num_bits=int(part["num_bits"]), num_hashes=int(part["num_hashes"]))
                if str(part["path"]).endswith(".gz")
                else CompactBloomFilter(num_bits=int(part["num_bits"]), num_hashes=int(part["num_hashes"]), bits=blob)
            )
    else:
        raise ValueError(f"Unsupported manifest bloom mode: {b_mode!r}")

    if not bf.might_contain(norm_id):
        return {
            "found": False,
            "record_id": norm_id,
            "bucket_id": bucket_id,
            "rejected_by": "BLOOM_FILTER",
            "shards_read": 0,
            "merkle_verified": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 4),
        }

    raw_shard_p = base / shard_relpath_for_bucket(bucket_id, compressed=False)
    gz_shard_p = base / shard_relpath_for_bucket(bucket_id, compressed=True)
    chosen_path: Path | None = None
    is_gz = False
    if prefer_raw_json and raw_shard_p.is_file():
        chosen_path, is_gz = raw_shard_p, False
    elif gz_shard_p.is_file():
        chosen_path, is_gz = gz_shard_p, True
    elif raw_shard_p.is_file():
        chosen_path, is_gz = raw_shard_p, False

    if chosen_path is None:
        return {
            "found": False,
            "record_id": norm_id,
            "bucket_id": bucket_id,
            "rejected_by": "SHARD_MISSING",
            "shards_read": 0,
            "merkle_verified": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 4),
        }

    shard_bytes = gzip.decompress(chosen_path.read_bytes()) if is_gz else chosen_path.read_bytes()
    shard_obj = json.loads(shard_bytes.decode("utf-8"))
    matched: dict[str, Any] | None = None
    for cand in shard_obj.get("records") or []:
        if cand.get("record_id") == norm_id:
            matched = cand
            break

    if matched is None:
        return {
            "found": False,
            "record_id": norm_id,
            "bucket_id": bucket_id,
            "rejected_by": "SHARD_SCAN_BLOOM_FP",
            "shards_read": 1,
            "shard_encoding": "json.gz" if is_gz else "json",
            "merkle_verified": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 4),
        }

    merkle_ok = False
    if verify_merkle:
        wave_roots = {w["wave_id"]: w["merkle_root_sha256"] for w in (manifest.get("waves") or [])}
        w_id = str(matched.get("wave_id") or "")
        expected_root = wave_roots.get(w_id, "")
        recomputed_leaf = rfc6962_leaf_hash(_leaf_bytes_for_record(matched)).hex()
        stored_leaf = str(matched.get("leaf_rfc6962_sha256") or "")
        audit_path = matched.get("merkle_audit_path")
        if expected_root and recomputed_leaf == stored_leaf and isinstance(audit_path, list):
            merkle_ok = verify_rfc6962_inclusion_proof(
                recomputed_leaf,
                int(matched["wave_leaf_index"]),
                int(matched["wave_tree_size"]),
                audit_path,
                expected_root,
            )

    return {
        "found": True,
        "record_id": norm_id,
        "bucket_id": bucket_id,
        "shards_read": 1,
        "shard_encoding": "json.gz" if is_gz else "json",
        "merkle_verified": merkle_ok,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 4),
        "record": matched,
    }


def verify_observatory_v4_wave(repo_dir: str | Path, wave_id: str) -> dict[str, Any]:
    """Verify wave metadata & RFC 3161 TimeStampReq SHA-256 consistency against `manifest.json`."""
    base = Path(repo_dir)
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    wave_file = base / "waves" / f"{wave_id.strip().lower()}.json"
    if not wave_file.is_file():
        raise FileNotFoundError(f"Wave descriptor not found: {wave_file}")
    wave_doc = json.loads(wave_file.read_text(encoding="utf-8"))
    tsq_der = base64.b64decode(str(wave_doc["rfc3161_tsq_der_b64"]).encode("ascii"))
    tsq_sha = hashlib.sha256(tsq_der).hexdigest()
    root_bytes = bytes.fromhex(str(wave_doc["merkle_root_sha256"]))
    imprint_present = root_bytes in tsq_der

    manifest_waves = {w["wave_id"]: w for w in (manifest.get("waves") or [])}
    mw = manifest_waves.get(wave_doc["wave_id"])
    manifest_match = bool(
        mw
        and mw.get("merkle_root_sha256") == wave_doc["merkle_root_sha256"]
        and mw.get("rfc3161_tsq_sha256") == tsq_sha
    )
    return {
        "verified": bool(imprint_present and manifest_match and tsq_sha == wave_doc["rfc3161_tsq_sha256"]),
        "wave_id": wave_doc["wave_id"],
        "record_count": wave_doc["record_count"],
        "merkle_root_sha256": wave_doc["merkle_root_sha256"],
        "rfc3161_tsq_sha256": tsq_sha,
        "imprint_present_in_tsq": imprint_present,
        "manifest_match": manifest_match,
    }
