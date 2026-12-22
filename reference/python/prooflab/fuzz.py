"""Deterministic seeded boundary fuzzer mirroring Rust `src/fuzz.rs`."""

from dataclasses import dataclass, field

from prooflab.boundary import (
    PriceRule,
    decode_rule,
    encode_rule,
    normalize_coupon_code,
    parse_coupon_percent,
    parse_u64,
)
from prooflab.rng import SplitMix64

ALPHABET = list("0123456789:%")


@dataclass
class FuzzFailure:
    iteration: int
    input: str
    invariant: str


@dataclass
class FuzzReport:
    seed: int
    iterations: int
    failures: list[FuzzFailure] = field(default_factory=list)


def check_decode_rule(raw: str) -> str | None:
    parts = raw.split(":")
    expected = None
    if len(parts) == 2:
        a = parse_u64(parts[0])
        b = parse_u64(parts[1])
        if a is not None and b is not None:
            expected = PriceRule(a, b)
    actual = decode_rule(raw)
    if actual != expected:
        return f"decode_rule({raw!r}) = {actual!r}, expected {expected!r}"
    if actual is not None and decode_rule(encode_rule(actual)) != actual:
        return f"encode/decode round-trip failed for {actual!r}"
    return None


def check_parse_coupon_percent(raw: str) -> str | None:
    actual = parse_coupon_percent(raw)
    if actual is not None and actual > 100:
        return f"parse_coupon_percent({raw!r}) = {actual} > 100"
    trimmed = raw.strip()
    digits = trimmed[:-1] if trimmed.endswith("%") else trimmed
    digits = digits.strip()
    expected = None
    if digits != "":
        value = parse_u64(digits)
        if value is not None and value <= 100:
            expected = value
    if actual != expected:
        return f"parse_coupon_percent({raw!r}) = {actual!r}, expected {expected!r}"
    return None


def check_normalize(raw: str) -> str | None:
    actual = normalize_coupon_code(raw)
    expected = "".join(chr(ord(c) - 32) if "a" <= c <= "z" else c for c in raw.strip())
    if actual != expected:
        return f"normalize_coupon_code({raw!r}) = {actual!r}, expected {expected!r}"
    if normalize_coupon_code(actual) != actual:
        return f"normalize_coupon_code not idempotent for {raw!r}"
    return None


def check_all(raw: str) -> str | None:
    return check_decode_rule(raw) or check_parse_coupon_percent(raw) or check_normalize(raw)


def shrink(input_text: str) -> str:
    current = list(input_text)
    while True:
        changed = False
        for i in range(len(current)):
            candidate = current[:i] + current[i + 1 :]
            if check_all("".join(candidate)) is not None:
                current = candidate
                changed = True
                break
        if not changed:
            break
    return "".join(current)


def generate(rng: SplitMix64) -> str:
    mode = rng.below(10)
    if mode < 6:
        length = rng.below(25)
        return "".join(ALPHABET[rng.below(len(ALPHABET))] for _ in range(length))
    if mode < 8:
        return f"{rng.next_u64() % 100_000}:{rng.next_u64() % 100_000}"
    if mode == 8:
        suffix = "%" if rng.below(2) == 0 else ""
        return f"{rng.below(120)}{suffix}"
    return f"{rng.next_u64()}:{rng.below(5000)}:{rng.below(500)}"


def run_boundary_fuzz(seed: int, iterations: int) -> FuzzReport:
    rng = SplitMix64(seed)
    failures: list[FuzzFailure] = []
    for iteration in range(iterations):
        input_text = generate(rng)
        invariant = check_all(input_text)
        if invariant is not None:
            failures.append(FuzzFailure(iteration, shrink(input_text), invariant))
    return FuzzReport(seed=seed, iterations=iterations, failures=failures)
