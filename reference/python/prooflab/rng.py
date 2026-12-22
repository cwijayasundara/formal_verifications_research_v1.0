"""Deterministic SplitMix64 PRNG and FNV-1a 64-bit hash helpers (mirrors Rust `src/rng.rs`)."""

MASK64 = (1 << 64) - 1
FNV_INIT = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


class SplitMix64:
    def __init__(self, seed: int):
        self.state = seed & MASK64

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return (z ^ (z >> 31)) & MASK64

    def below(self, n: int) -> int:
        if n <= 0:
            raise ValueError("SplitMix64.below requires n > 0")
        return self.next_u64() % n


def fnv1a64_update(hash_value: int, data: bytes) -> int:
    h = hash_value
    for b in data:
        h ^= b
        h = (h * FNV_PRIME) & MASK64
    return h
