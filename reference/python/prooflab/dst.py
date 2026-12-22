"""Deterministic simulation testing (DST) mirror of Rust `src/dst.rs`."""

import copy
import struct
from dataclasses import dataclass, field

from prooflab.auth import AuthError, Role, Token, TokenState
from prooflab.rng import FNV_INIT, SplitMix64, fnv1a64_update

INITIAL_CLOCK = 1000

STATE_CODES = {
    TokenState.ISSUED: 0,
    TokenState.ACTIVE: 1,
    TokenState.REVOKED: 2,
    TokenState.EXPIRED: 3,
}


@dataclass
class SimReport:
    seed: int
    steps: int
    trace_hash: int
    final_digest: int
    write_failures: int
    reloads: int
    violations: list[str] = field(default_factory=list)


@dataclass
class SweepReport:
    seeds: int
    steps_per_seed: int
    write_failures: int
    reloads: int
    violations: list[tuple[int, str]] = field(default_factory=list)


def _append_tokens(tokens: dict[int, Token]) -> bytes:
    out = bytearray()
    out.append(len(tokens))
    for token_id in sorted(tokens):
        tok = tokens[token_id]
        out.append(token_id)
        out.append(STATE_CODES[tok.state])
        out.extend(struct.pack("<Q", tok.expires_at))
    return bytes(out)


def _digest_tokens(tokens: dict[int, Token]) -> int:
    return fnv1a64_update(FNV_INIT, _append_tokens(tokens))


def run_seed(seed: int, steps: int) -> SimReport:
    rng = SplitMix64(seed)
    clock = INITIAL_CLOCK
    tokens: dict[int, Token] = {}
    disk: dict[int, Token] = {}
    write_failures = 0
    reloads = 0
    terminal_ids: set[int] = set()
    trace_hash = FNV_INIT
    violations: list[str] = []

    for step in range(steps):
        op = rng.below(8)
        persist = False

        if op == 0:
            token_id = rng.below(4)
            ttl = 1 + rng.below(5)
            try:
                tok = Token.issue(token_id, Role.USER, clock, ttl)
            except AuthError:
                tok = None
            if tok is not None:
                tokens[token_id] = tok
                terminal_ids.discard(token_id)
                persist = True
        elif op == 1:
            if tokens:
                idx = rng.below(len(tokens))
                token_id = sorted(tokens)[idx]
                try:
                    tokens[token_id].activate()
                    persist = True
                except AuthError:
                    pass
        elif op == 2:
            if tokens:
                idx = rng.below(len(tokens))
                ttl = 1 + rng.below(4)
                token_id = sorted(tokens)[idx]
                try:
                    tokens[token_id].refresh(clock, ttl)
                    persist = True
                except AuthError:
                    pass
        elif op == 3:
            if tokens:
                idx = rng.below(len(tokens))
                token_id = sorted(tokens)[idx]
                try:
                    tokens[token_id].revoke()
                    persist = True
                except AuthError:
                    pass
        elif op == 4:
            if tokens:
                idx = rng.below(len(tokens))
                token_id = sorted(tokens)[idx]
                if tokens[token_id].expire_if_due(clock):
                    persist = True
        elif op == 5:
            clock += 1 + rng.below(3)
        elif op == 6:
            tokens = copy.deepcopy(disk)
            terminal_ids.clear()
            reloads += 1
        else:
            persist = True

        if persist:
            if rng.below(10) == 0:
                write_failures += 1
            else:
                disk = copy.deepcopy(tokens)

        for token_id in sorted(tokens):
            tok = tokens[token_id]
            usable = tok.is_usable(clock)
            expected = tok.state == TokenState.ACTIVE and clock < tok.expires_at
            if usable != expected:
                violations.append(f"step {step}: usability mismatch for token {token_id}")
            if (
                op != 6
                and token_id in terminal_ids
                and tok.state not in (TokenState.REVOKED, TokenState.EXPIRED)
            ):
                violations.append(
                    f"step {step}: terminal token {token_id} resurrected to {tok.state.value}"
                )
        if op != 6:
            for token_id in tokens:
                if tokens[token_id].state in (TokenState.REVOKED, TokenState.EXPIRED):
                    terminal_ids.add(token_id)

        chunk = bytearray()
        chunk.append(op)
        chunk.extend(struct.pack("<Q", clock))
        chunk.extend(_append_tokens(tokens))
        trace_hash = fnv1a64_update(trace_hash, bytes(chunk))

    final_digest = _digest_tokens(tokens)
    return SimReport(
        seed=seed,
        steps=steps,
        trace_hash=trace_hash,
        final_digest=final_digest,
        write_failures=write_failures,
        reloads=reloads,
        violations=violations,
    )


def run_sweep(start_seed: int, count: int, steps: int) -> SweepReport:
    write_failures = 0
    reloads = 0
    violations: list[tuple[int, str]] = []
    for seed in range(start_seed, start_seed + count):
        report = run_seed(seed, steps)
        write_failures += report.write_failures
        reloads += report.reloads
        for v in report.violations:
            violations.append((seed, v))
    return SweepReport(
        seeds=count,
        steps_per_seed=steps,
        write_failures=write_failures,
        reloads=reloads,
        violations=violations,
    )
