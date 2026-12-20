//! Small Proof-Oriented Tests (SPOTs): concrete scenarios proven directly from
//! the verified contracts, including both sides of the boundary and the
//! biconditional shipping rule.

#![allow(dead_code)]

use crate::pricing::{apply_coupon, order_total, shipping_fee};
use vstd::prelude::*;

verus! {

pub fn spot_shipping_at_exactly_5000_is_free() {
    let _fee = shipping_fee(5_000);
    assert(_fee == 0);
}

pub fn spot_shipping_at_4999_costs_500() {
    let _fee = shipping_fee(4_999);
    assert(_fee == 500);
}

pub fn spot_coupon_applied_before_cutoff_5000_at_10_percent_yields_5000() {
    let _total = order_total(5_000, 10);
    assert(_total == 5_000);
}

pub fn spot_shipping_at_5000_with_zero_percent_is_free() {
    let _total = order_total(5_000, 0);
    assert(_total == 5_000);
}

pub fn spot_coupon_100_percent_is_zero() {
    let _discounted = apply_coupon(1_234, 100);
    assert(_discounted == 0);
}

pub fn spot_coupon_floor_rounding_101_at_10_percent_is_90() {
    let _discounted = apply_coupon(101, 10);
    assert(_discounted == 90);
}

pub fn spot_apply_coupon_zero_percent_identity() {
    let _discounted = apply_coupon(1_234, 0);
    assert(_discounted == 1_234);
}

}
