//! Deterministic SplitMix64 PRNG and FNV-1a 64-bit hash helpers.
//!
//! Shared by the DST simulator and boundary fuzzer, and mirrored exactly in
//! the Python and TypeScript harnesses so seeds replay identically.

pub struct SplitMix64 {
    state: u64,
}

impl SplitMix64 {
    pub fn new(seed: u64) -> Self {
        SplitMix64 { state: seed }
    }

    pub fn next_u64(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    pub fn below(&mut self, n: u64) -> u64 {
        assert!(n > 0, "SplitMix64::below requires n > 0");
        self.next_u64() % n
    }
}

pub fn fnv1a64_init() -> u64 {
    0xcbf2_9ce4_8422_2325
}

pub fn fnv1a64_update(hash: u64, bytes: &[u8]) -> u64 {
    let mut h = hash;
    for &b in bytes {
        h ^= b as u64;
        h = h.wrapping_mul(0x0000_0100_0000_01b3);
    }
    h
}
