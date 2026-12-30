//! Every case generated from the approved plan's input limits (boundaries.json),
//! checked against a formula written out here rather than taken from the library.

use std::any::Any;
use std::io::Write;
use std::panic::catch_unwind;

use prooflab::pricing::{apply_coupon, order_total, shipping_fee};
use serde_json::Value;

const CASES: &str = include_str!("../verification/plan/pricing/boundaries.json");

fn payable(subtotal: u64, percent: u64) -> u128 {
    u128::from(subtotal) * (100 - u128::from(percent)) / 100
}

fn fee(total: u128) -> u128 {
    if total >= 5000 {
        0
    } else {
        500
    }
}

#[derive(Debug, Clone, Copy)]
enum Call {
    Coupon(u64, u64),
    Fee(u64),
    Total(u64, u64),
}

impl Call {
    /// None for a case with a negative value, which u64 cannot hold.
    fn from_case(symbol: &str, case: &Value) -> Option<Call> {
        match symbol {
            "apply_coupon" => {
                let [s, p] = values(case, ["subtotal_cents", "percent"])?;
                Some(Call::Coupon(s, p))
            }
            "shipping_fee" => {
                let [t] = values(case, ["total_after_discount_cents"])?;
                Some(Call::Fee(t))
            }
            "order_total" => {
                let [s, p] = values(case, ["subtotal_cents", "percent"])?;
                Some(Call::Total(s, p))
            }
            other => panic!("boundaries.json names a symbol this test does not know: {other}"),
        }
    }

    fn actual(self) -> u64 {
        match self {
            Call::Coupon(s, p) => apply_coupon(s, p),
            Call::Fee(t) => shipping_fee(t),
            Call::Total(s, p) => order_total(s, p),
        }
    }

    /// The message of the limit assertion that must refuse this call.
    fn refusal(self) -> &'static str {
        match self {
            Call::Coupon(s, _) | Call::Total(s, _) if s > 100_000_000_000 => {
                "subtotal exceeds supported maximum"
            }
            Call::Coupon(_, p) | Call::Total(_, p) if p > 100 => "coupon percent must be <= 100",
            _ => panic!("{self:?} is inside every limit the library asserts"),
        }
    }

    fn expected(self) -> u128 {
        match self {
            Call::Coupon(s, p) => payable(s, p),
            Call::Fee(t) => fee(t.into()),
            Call::Total(s, p) => payable(s, p) + fee(payable(s, p)),
        }
    }
}

fn panic_message(payload: &(dyn Any + Send)) -> Option<&str> {
    payload
        .downcast_ref::<&str>()
        .copied()
        .or_else(|| payload.downcast_ref::<String>().map(String::as_str))
}

fn values<const N: usize>(case: &Value, names: [&str; N]) -> Option<[u64; N]> {
    let given = case.as_object().expect("a case is an object");
    assert_eq!(given.len(), N, "unexpected inputs in {case}");
    let signed = names.map(|name| {
        given
            .get(name)
            .and_then(Value::as_i64)
            .unwrap_or_else(|| panic!("no integer {name} in {case}"))
    });
    if signed.iter().any(|v| *v < 0) {
        return None;
    }
    Some(signed.map(i64::unsigned_abs))
}

fn requirements() -> Vec<Value> {
    let file: Value = serde_json::from_str(CASES).expect("boundaries.json is JSON");
    file["requirements"]
        .as_array()
        .expect("requirements")
        .clone()
}

/// (symbol, case) for every "accept" or "refuse" case in the file.
fn cases(kind: &str) -> Vec<(String, Value)> {
    requirements()
        .iter()
        .flat_map(|r| {
            let symbol = r["symbol"].as_str().expect("symbol");
            let cases = r[kind].as_array().expect("cases");
            cases
                .iter()
                .map(|c| (symbol.to_owned(), c.clone()))
                .collect::<Vec<_>>()
        })
        .collect()
}

#[test]
fn accepted_cases_match_the_formula() {
    let accepted = cases("accept");
    assert!(
        !accepted.is_empty(),
        "boundaries.json holds no accepted cases"
    );
    for r in requirements() {
        let accept = r["accept"].as_array().expect("cases");
        assert!(!accept.is_empty(), "{} has no accepted cases", r["id"]);
    }
    for (symbol, case) in accepted {
        let call = Call::from_case(&symbol, &case).expect("an accepted case is not negative");
        assert_eq!(u128::from(call.actual()), call.expected(), "{call:?}");
    }
}

#[test]
fn refused_cases_panic() {
    let refused = cases("refuse");
    assert!(
        !refused.is_empty(),
        "boundaries.json holds no refused cases"
    );
    let mut checked = 0;
    let mut skipped = 0;
    for (symbol, case) in refused {
        let Some(call) = Call::from_case(&symbol, &case) else {
            skipped += 1;
            continue;
        };
        let expected = call.refusal();
        let payload = catch_unwind(|| call.actual()).expect_err("a refused case must panic");
        assert_eq!(panic_message(payload.as_ref()), Some(expected), "{call:?}");
        checked += 1;
    }
    assert!(checked > 0, "no refused case could be checked");
    // written to stderr directly, which cargo test does not capture
    let note = format!("boundaries: skipped {skipped} refused cases with negative values\n");
    std::io::stderr()
        .write_all(note.as_bytes())
        .expect("stderr is writable");
}

#[test]
fn values_worked_by_hand() {
    assert_eq!(apply_coupon(101, 10), 90);
    assert_eq!(shipping_fee(4999), 500);
    assert_eq!(shipping_fee(5000), 0);
    assert_eq!(order_total(5000, 0), 5000);
    assert_eq!(order_total(5000, 1), 5450);
    assert_eq!(apply_coupon(99_999_999_999, 1), 98_999_999_999);
}
