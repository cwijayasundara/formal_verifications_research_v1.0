"""Trusted boundary: parsing and normalization of external text inputs.

Mirrors Rust `src/boundary.rs`, including Rust `u64` parsing semantics: an
optional leading `+` followed by ASCII digits only, value <= 2**64 - 1.
"""

import re
from dataclasses import dataclass

from prooflab.pricing import MAX_SUBTOTAL_CENTS

U64_MAX = (1 << 64) - 1
_U64_RE = re.compile(r"\+?[0-9]+")


@dataclass
class PriceRule:
    threshold_cents: int
    fee_cents: int


def parse_u64(raw: str) -> int | None:
    if not _U64_RE.fullmatch(raw):
        return None
    # int() raises above 4300 digits, so drop leading zeros and bound the length first.
    digits = raw.lstrip("+").lstrip("0") or "0"
    if len(digits) > len(str(U64_MAX)):
        return None
    value = int(digits)
    if value > U64_MAX:
        return None
    return value


def encode_rule(rule: PriceRule) -> str:
    return f"{rule.threshold_cents}:{rule.fee_cents}"


# TRUSTED: persisted rule text is parsed outside the verified arithmetic core; malformed input must be rejected
# TRUSTED-TEST: python/tests/test_boundary.py::test_decode_rule_parses_valid_and_rejects_malformed
def decode_rule(raw: str) -> PriceRule | None:
    parts = raw.split(":")
    if len(parts) != 2:
        return None
    threshold = parse_u64(parts[0])
    fee = parse_u64(parts[1])
    if threshold is None or fee is None:
        return None
    return PriceRule(threshold, fee)


def normalize_coupon_code(raw: str) -> str:
    trimmed = raw.strip()
    return "".join(chr(ord(c) - 32) if "a" <= c <= "z" else c for c in trimmed)


# TRUSTED: coupon percent arrives as untrusted text; the boundary trims, strips an optional percent sign, and rejects values above 100
# TRUSTED-TEST: python/tests/test_boundary.py::test_parse_coupon_percent_accepts_values_in_range
def parse_coupon_percent(raw: str) -> int | None:
    trimmed = raw.strip()
    digits = trimmed[:-1] if trimmed.endswith("%") else trimmed
    digits = digits.strip()
    if digits == "":
        return None
    value = parse_u64(digits)
    if value is None or value > 100:
        return None
    return value


# TRUSTED: subtotal arrives as untrusted text; the boundary refuses values above the supported maximum before the verified core runs
# TRUSTED-TEST: python/tests/test_boundary.py::test_parse_subtotal_cents_accepts_only_the_supported_range
def parse_subtotal_cents(raw: str) -> int | None:
    # Trims exactly space, tab, CR and LF: the built-in trims differ between Rust, Python and JavaScript.
    value = parse_u64(raw.strip(" \t\r\n"))
    if value is None or value > MAX_SUBTOTAL_CENTS:
        return None
    return value
