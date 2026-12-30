//! Deterministic seeded fuzzer for the trusted-boundary parsers.
//!
//! Runs a mutation-style input generator and checks parser invariants. On a
//! failure the input is shrunk and the seed/input are reported so the failure
//! can be replayed deterministically.

use crate::boundary::{
    decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, parse_subtotal_cents,
    PriceRule,
};
use crate::pricing::MAX_SUBTOTAL_CENTS;
use crate::rng::SplitMix64;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FuzzFailure {
    pub iteration: u64,
    pub input: String,
    pub invariant: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FuzzReport {
    pub seed: u64,
    pub iterations: u64,
    pub failures: Vec<FuzzFailure>,
}

const ALPHABET: [char; 12] = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', ':', '%'];
// Letters, whitespace and non-ASCII, so the normalizer's trim and upper-casing are exercised.
const TEXT_ALPHABET: [char; 16] = [
    'a', 'z', 'm', 'A', 'Z', 'M', '0', '9', '-', '_', '%', ' ', '\t', '\n', 'é', 'ß',
];

fn check_decode_rule(raw: &str) -> Result<(), String> {
    let parts: Vec<&str> = raw.split(':').collect();
    let expected = if parts.len() == 2 {
        match (parts[0].parse::<u64>(), parts[1].parse::<u64>()) {
            (Ok(a), Ok(b)) => Some(PriceRule {
                threshold_cents: a,
                fee_cents: b,
            }),
            _ => None,
        }
    } else {
        None
    };
    let actual = decode_rule(raw);
    if actual != expected {
        return Err(format!(
            "decode_rule({raw:?}) = {actual:?}, expected {expected:?}"
        ));
    }
    if let Some(rule) = actual {
        if decode_rule(&encode_rule(rule)) != Some(rule) {
            return Err(format!("encode/decode round-trip failed for {rule:?}"));
        }
    }
    Ok(())
}

fn check_parse_coupon_percent(raw: &str) -> Result<(), String> {
    let actual = parse_coupon_percent(raw);
    if let Some(v) = actual {
        if v > 100 {
            return Err(format!("parse_coupon_percent({raw:?}) = {v} > 100"));
        }
    }
    let trimmed = raw.trim();
    let digits = trimmed.strip_suffix('%').unwrap_or(trimmed).trim();
    let expected = if digits.is_empty() {
        None
    } else {
        match digits.parse::<u64>() {
            Ok(v) if v <= 100 => Some(v),
            _ => None,
        }
    };
    if actual != expected {
        return Err(format!(
            "parse_coupon_percent({raw:?}) = {actual:?}, expected {expected:?}"
        ));
    }
    Ok(())
}

fn check_normalize(raw: &str) -> Result<(), String> {
    let actual = normalize_coupon_code(raw);
    let expected = raw.trim().to_ascii_uppercase();
    if actual != expected {
        return Err(format!(
            "normalize_coupon_code({raw:?}) = {actual:?}, expected {expected:?}"
        ));
    }
    if normalize_coupon_code(&actual) != actual {
        return Err(format!("normalize_coupon_code not idempotent for {raw:?}"));
    }
    Ok(())
}

fn check_parse_subtotal_cents(raw: &str) -> Result<(), String> {
    // Worked out digit by digit, so it shares no parser with the code under test.
    let text = raw.trim_matches([' ', '\t', '\r', '\n']);
    let digits = text.strip_prefix('+').unwrap_or(text);
    let significant = digits.trim_start_matches('0');
    // The length bound keeps the sum below from overflowing.
    let expected = if digits.is_empty()
        || !digits.bytes().all(|b| b.is_ascii_digit())
        || significant.len() > 12
    {
        None
    } else {
        Some(
            significant
                .bytes()
                .fold(0u64, |v, b| v * 10 + u64::from(b - b'0')),
        )
        .filter(|&v| v <= MAX_SUBTOTAL_CENTS)
    };
    let actual = parse_subtotal_cents(raw);
    if actual != expected {
        return Err(format!(
            "parse_subtotal_cents({raw:?}) = {actual:?}, expected {expected:?}"
        ));
    }
    Ok(())
}

fn check_all(raw: &str) -> Result<(), String> {
    check_decode_rule(raw)?;
    check_parse_coupon_percent(raw)?;
    check_parse_subtotal_cents(raw)?;
    check_normalize(raw)
}

fn shrink(input: &str) -> String {
    let mut current: Vec<char> = input.chars().collect();
    loop {
        let mut changed = false;
        for i in 0..current.len() {
            let mut candidate = current.clone();
            candidate.remove(i);
            let candidate_str: String = candidate.iter().collect();
            if check_all(&candidate_str).is_err() {
                current = candidate;
                changed = true;
                break;
            }
        }
        if !changed {
            break;
        }
    }
    current.into_iter().collect()
}

fn generate(rng: &mut SplitMix64) -> String {
    let mode = rng.below(12);
    if mode < 6 {
        let len = rng.below(25) as usize;
        let mut s = String::new();
        for _ in 0..len {
            let idx = rng.below(ALPHABET.len() as u64) as usize;
            s.push(ALPHABET[idx]);
        }
        s
    } else if mode < 8 {
        format!("{}:{}", rng.next_u64() % 100_000, rng.next_u64() % 100_000)
    } else if mode == 8 {
        let suffix = if rng.below(2) == 0 { "%" } else { "" };
        format!("{}{}", rng.below(120), suffix)
    } else if mode == 9 {
        format!("{}:{}:{}", rng.next_u64(), rng.below(5000), rng.below(500))
    } else {
        let len = rng.below(25);
        (0..len)
            .map(|_| TEXT_ALPHABET[rng.below(TEXT_ALPHABET.len() as u64) as usize])
            .collect()
    }
}

/// The first `count` inputs the fuzzer generates for `seed`.
pub fn sample_inputs(seed: u64, count: u64) -> Vec<String> {
    let mut rng = SplitMix64::new(seed);
    (0..count).map(|_| generate(&mut rng)).collect()
}

pub fn run_boundary_fuzz(seed: u64, iterations: u64) -> FuzzReport {
    let mut rng = SplitMix64::new(seed);
    let mut failures = Vec::new();
    for iteration in 0..iterations {
        let input = generate(&mut rng);
        if let Err(invariant) = check_all(&input) {
            failures.push(FuzzFailure {
                iteration,
                input: shrink(&input),
                invariant,
            });
        }
    }
    FuzzReport {
        seed,
        iterations,
        failures,
    }
}
