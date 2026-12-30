use prooflab::pricing::{apply_coupon, order_total, MAX_SUBTOTAL_CENTS};
use prooflab::pricing_legacy::{is_allowlisted_difference, legacy_order_total};

struct Lcg(u64);

impl Lcg {
    fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        self.0
    }
}

#[test]
fn differential_legacy_vs_new_respects_allowlist() {
    let seed = 0xC0FFEE_u64;
    let mut rng = Lcg(seed);

    let boundary_cases: &[(u64, u64)] = &[
        (0, 0),
        (101, 10),
        (4_999, 0),
        (5_000, 0),
        (5_001, 0),
        (5_000, 10),
        (5_500, 10),
        (6_000, 10),
        (MAX_SUBTOTAL_CENTS, 0),
        (MAX_SUBTOTAL_CENTS, 100),
    ];

    let mut samples = 0u64;
    let mut matches = 0u64;
    let mut allowlisted = 0u64;
    let mut mismatches = 0u64;

    for &(subtotal, percent) in boundary_cases {
        samples += 1;
        let new_value = order_total(subtotal, percent);
        let old_value = legacy_order_total(subtotal, percent);
        if new_value == old_value {
            matches += 1;
        } else if is_allowlisted_difference(subtotal, percent) {
            allowlisted += 1;
        } else {
            mismatches += 1;
        }
    }

    for _ in 0..4_990 {
        let subtotal = rng.next() % (MAX_SUBTOTAL_CENTS + 1);
        let percent = rng.next() % 101;
        samples += 1;
        let new_value = order_total(subtotal, percent);
        let old_value = legacy_order_total(subtotal, percent);
        if new_value == old_value {
            matches += 1;
        } else if is_allowlisted_difference(subtotal, percent) {
            allowlisted += 1;
        } else {
            mismatches += 1;
        }
    }

    println!(
        "differential: seed={seed:#x} samples={samples} matches={matches} allowlisted={allowlisted} mismatches={mismatches}"
    );
    assert_eq!(mismatches, 0);
    assert!(
        allowlisted > 0,
        "expected at least one intended allowlisted difference"
    );
    assert!(samples >= 5_000);
    let _ = apply_coupon(0, 0);
}

#[test]
fn legacy_oracle_does_not_use_the_new_pricing_code() {
    let source = include_str!("../src/pricing_legacy.rs");
    for path in ["crate::", "super::"] {
        assert!(!source.contains(path), "pricing_legacy.rs uses {path}");
    }
}
