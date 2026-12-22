//! Deterministic simulation testing (DST) harness for a small stateful token
//! service built on the [`crate::auth`] state machine.
//!
//! Clock, RNG, disk persistence, and fault injection are deterministic and
//! seeded: the same `(seed, steps)` always produces the same trace hash and
//! final digest, and any violation prints the seed needed to replay it.

use std::collections::{BTreeMap, BTreeSet};

use crate::auth::{Role, Token, TokenState};
use crate::rng::{fnv1a64_init, fnv1a64_update, SplitMix64};

const INITIAL_CLOCK: u64 = 1000;

pub struct SimReport {
    pub seed: u64,
    pub steps: u64,
    pub trace_hash: u64,
    pub final_digest: u64,
    pub write_failures: u64,
    pub reloads: u64,
    pub violations: Vec<String>,
}

pub struct SweepReport {
    pub seeds: u64,
    pub steps_per_seed: u64,
    pub write_failures: u64,
    pub reloads: u64,
    pub violations: Vec<(u64, String)>,
}

fn state_code(state: TokenState) -> u8 {
    match state {
        TokenState::Issued => 0,
        TokenState::Active => 1,
        TokenState::Revoked => 2,
        TokenState::Expired => 3,
    }
}

fn push_u64(bytes: &mut Vec<u8>, value: u64) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn append_tokens(bytes: &mut Vec<u8>, tokens: &BTreeMap<u8, Token>) {
    bytes.push(tokens.len() as u8);
    for (id, tok) in tokens {
        bytes.push(*id);
        bytes.push(state_code(tok.state));
        push_u64(bytes, tok.expires_at);
    }
}

fn digest_tokens(tokens: &BTreeMap<u8, Token>) -> u64 {
    let mut bytes = Vec::new();
    append_tokens(&mut bytes, tokens);
    fnv1a64_update(fnv1a64_init(), &bytes)
}

pub fn run_seed(seed: u64, steps: u64) -> SimReport {
    let mut rng = SplitMix64::new(seed);
    let mut clock = INITIAL_CLOCK;
    let mut tokens: BTreeMap<u8, Token> = BTreeMap::new();
    let mut disk: BTreeMap<u8, Token> = BTreeMap::new();
    let mut write_failures: u64 = 0;
    let mut reloads: u64 = 0;
    let mut terminal_ids: BTreeSet<u8> = BTreeSet::new();
    let mut trace_hash = fnv1a64_init();
    let mut violations: Vec<String> = Vec::new();

    for step in 0..steps {
        let op = rng.below(8);

        let mut persist = false;
        match op {
            0 => {
                let id = rng.below(4) as u8;
                let ttl = 1 + rng.below(5);
                if let Ok(tok) = Token::issue(id, Role::User, clock, ttl) {
                    tokens.insert(id, tok);
                    terminal_ids.remove(&id);
                    persist = true;
                }
            }
            1 => {
                if !tokens.is_empty() {
                    let idx = rng.below(tokens.len() as u64) as usize;
                    let id = *tokens.keys().nth(idx).expect("idx in range");
                    if tokens
                        .get_mut(&id)
                        .expect("token exists")
                        .activate()
                        .is_ok()
                    {
                        persist = true;
                    }
                }
            }
            2 => {
                if !tokens.is_empty() {
                    let idx = rng.below(tokens.len() as u64) as usize;
                    let ttl = 1 + rng.below(4);
                    let id = *tokens.keys().nth(idx).expect("idx in range");
                    if tokens
                        .get_mut(&id)
                        .expect("token exists")
                        .refresh(clock, ttl)
                        .is_ok()
                    {
                        persist = true;
                    }
                }
            }
            3 => {
                if !tokens.is_empty() {
                    let idx = rng.below(tokens.len() as u64) as usize;
                    let id = *tokens.keys().nth(idx).expect("idx in range");
                    if tokens.get_mut(&id).expect("token exists").revoke().is_ok() {
                        persist = true;
                    }
                }
            }
            4 => {
                if !tokens.is_empty() {
                    let idx = rng.below(tokens.len() as u64) as usize;
                    let id = *tokens.keys().nth(idx).expect("idx in range");
                    if tokens
                        .get_mut(&id)
                        .expect("token exists")
                        .expire_if_due(clock)
                    {
                        persist = true;
                    }
                }
            }
            5 => {
                clock += 1 + rng.below(3);
            }
            6 => {
                tokens = disk.clone();
                terminal_ids.clear();
                reloads += 1;
            }
            _ => {
                persist = true;
            }
        }

        if persist {
            if rng.below(10) == 0 {
                write_failures += 1;
            } else {
                disk = tokens.clone();
            }
        }

        for (id, tok) in &tokens {
            let usable = tok.is_usable(clock);
            let expected = tok.state == TokenState::Active && clock < tok.expires_at;
            if usable != expected {
                violations.push(format!("step {step}: usability mismatch for token {id}"));
            }
            if op != 6
                && terminal_ids.contains(id)
                && !matches!(tok.state, TokenState::Revoked | TokenState::Expired)
            {
                violations.push(format!(
                    "step {step}: terminal token {id} resurrected to {:?}",
                    tok.state
                ));
            }
        }
        if op != 6 {
            for (id, tok) in &tokens {
                if matches!(tok.state, TokenState::Revoked | TokenState::Expired) {
                    terminal_ids.insert(*id);
                }
            }
        }

        let mut bytes = Vec::new();
        bytes.push(op as u8);
        push_u64(&mut bytes, clock);
        append_tokens(&mut bytes, &tokens);
        trace_hash = fnv1a64_update(trace_hash, &bytes);
    }

    let final_digest = digest_tokens(&tokens);

    SimReport {
        seed,
        steps,
        trace_hash,
        final_digest,
        write_failures,
        reloads,
        violations,
    }
}

pub fn run_sweep(start_seed: u64, count: u64, steps: u64) -> SweepReport {
    let mut write_failures = 0;
    let mut reloads = 0;
    let mut violations = Vec::new();
    for seed in start_seed..start_seed + count {
        let report = run_seed(seed, steps);
        write_failures += report.write_failures;
        reloads += report.reloads;
        for v in report.violations {
            violations.push((seed, v));
        }
    }
    SweepReport {
        seeds: count,
        steps_per_seed: steps,
        write_failures,
        reloads,
        violations,
    }
}
