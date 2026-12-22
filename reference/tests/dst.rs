use prooflab::dst::{run_seed, run_sweep};

#[test]
fn same_seed_replays_identically() {
    let a = run_seed(42, 200);
    let b = run_seed(42, 200);
    assert_eq!(a.seed, 42);
    assert_eq!(a.steps, 200);
    assert_eq!(a.trace_hash, b.trace_hash);
    assert_eq!(a.final_digest, b.final_digest);
    assert_eq!(a.write_failures, b.write_failures);
    assert_eq!(a.reloads, b.reloads);
    assert!(a.violations.is_empty());
}

#[test]
fn bounded_seed_sweep_exercises_faults_without_violations() {
    let r = run_sweep(0, 200, 100);
    assert_eq!(r.seeds, 200);
    assert!(r.violations.is_empty(), "violations: {:?}", r.violations);
    assert!(r.write_failures > 0, "expected injected write failures");
    assert!(r.reloads > 0, "expected crash/reload steps");
}

#[test]
fn different_seeds_diverge() {
    let a = run_seed(1, 100);
    let b = run_seed(2, 100);
    assert!(a.trace_hash != b.trace_hash || a.final_digest != b.final_digest);
}
