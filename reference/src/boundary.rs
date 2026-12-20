//! Trusted boundary: parsing and normalization of external text inputs.
//! These functions sit outside the verified arithmetic core and are covered by
//! empirical tests named in their `TRUSTED-TEST` annotations.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PriceRule {
    pub threshold_cents: u64,
    pub fee_cents: u64,
}

pub fn encode_rule(rule: PriceRule) -> String {
    format!("{}:{}", rule.threshold_cents, rule.fee_cents)
}

// TRUSTED: persisted rule text is parsed outside the verified arithmetic core; malformed input must be rejected
// TRUSTED-TEST: tests/trusted_boundary.rs::decode_rule_parses_valid_and_rejects_malformed
pub fn decode_rule(raw: &str) -> Option<PriceRule> {
    let mut parts = raw.split(':');
    let threshold = parts.next()?.parse::<u64>().ok()?;
    let fee = parts.next()?.parse::<u64>().ok()?;
    if parts.next().is_some() {
        return None;
    }
    Some(PriceRule {
        threshold_cents: threshold,
        fee_cents: fee,
    })
}

pub fn normalize_coupon_code(raw: &str) -> String {
    raw.trim().to_ascii_uppercase()
}

// TRUSTED: coupon percent arrives as untrusted text; the boundary trims, strips an optional percent sign, and rejects values above 100
// TRUSTED-TEST: tests/trusted_boundary.rs::parse_coupon_percent_accepts_values_in_range
pub fn parse_coupon_percent(raw: &str) -> Option<u64> {
    let trimmed = raw.trim();
    let digits = trimmed.strip_suffix('%').unwrap_or(trimmed).trim();
    if digits.is_empty() {
        return None;
    }
    let percent = digits.parse::<u64>().ok()?;
    if percent <= 100 {
        Some(percent)
    } else {
        None
    }
}
