import { AuthError, Token, type TokenState } from "./auth.ts";
import { fnv1a64Init, fnv1a64Update, SplitMix64 } from "./rng.ts";

const INITIAL_CLOCK = 1000n;

const STATE_CODES: Record<TokenState, number> = {
  issued: 0,
  active: 1,
  revoked: 2,
  expired: 3,
};

export interface SimReport {
  seed: bigint;
  steps: number;
  traceHash: bigint;
  finalDigest: bigint;
  writeFailures: number;
  reloads: number;
  violations: string[];
}

export interface SweepReport {
  seeds: number;
  stepsPerSeed: number;
  writeFailures: number;
  reloads: number;
  violations: Array<[bigint, string]>;
}

function cloneTokens(tokens: Map<number, Token>): Map<number, Token> {
  const copy = new Map<number, Token>();
  for (const [id, tok] of tokens) {
    copy.set(id, new Token(tok.id, tok.role, tok.state, tok.issuedAt, tok.expiresAt));
  }
  return copy;
}

function pushU64Le(out: number[], value: bigint): void {
  for (let i = 0; i < 8; i += 1) {
    out.push(Number((value >> BigInt(8 * i)) & 0xffn));
  }
}

function appendTokens(out: number[], tokens: Map<number, Token>): void {
  const ids = [...tokens.keys()].sort((a, b) => a - b);
  out.push(ids.length);
  for (const id of ids) {
    const tok = tokens.get(id)!;
    out.push(id);
    out.push(STATE_CODES[tok.state]);
    pushU64Le(out, tok.expiresAt);
  }
}

function digestTokens(tokens: Map<number, Token>): bigint {
  const out: number[] = [];
  appendTokens(out, tokens);
  return fnv1a64Update(fnv1a64Init(), Uint8Array.from(out));
}

export function runSeed(seed: bigint, steps: number): SimReport {
  const rng = new SplitMix64(seed);
  let clock = INITIAL_CLOCK;
  let tokens = new Map<number, Token>();
  let disk = new Map<number, Token>();
  let writeFailures = 0;
  let reloads = 0;
  const terminalIds = new Set<number>();
  let traceHash = fnv1a64Init();
  const violations: string[] = [];

  for (let step = 0; step < steps; step += 1) {
    const op = rng.below(8);
    let persist = false;

    if (op === 0) {
      const id = rng.below(4);
      const ttl = 1 + rng.below(5);
      try {
        const tok = Token.issue(id, "user", clock, BigInt(ttl));
        tokens.set(id, tok);
        terminalIds.delete(id);
        persist = true;
      } catch (error) {
        if (!(error instanceof AuthError)) throw error;
      }
    } else if (op === 1) {
      if (tokens.size > 0) {
        const idx = rng.below(tokens.size);
        const id = [...tokens.keys()].sort((a, b) => a - b)[idx];
        try {
          tokens.get(id)!.activate();
          persist = true;
        } catch (error) {
          if (!(error instanceof AuthError)) throw error;
        }
      }
    } else if (op === 2) {
      if (tokens.size > 0) {
        const idx = rng.below(tokens.size);
        const ttl = 1 + rng.below(4);
        const id = [...tokens.keys()].sort((a, b) => a - b)[idx];
        try {
          tokens.get(id)!.refresh(clock, BigInt(ttl));
          persist = true;
        } catch (error) {
          if (!(error instanceof AuthError)) throw error;
        }
      }
    } else if (op === 3) {
      if (tokens.size > 0) {
        const idx = rng.below(tokens.size);
        const id = [...tokens.keys()].sort((a, b) => a - b)[idx];
        try {
          tokens.get(id)!.revoke();
          persist = true;
        } catch (error) {
          if (!(error instanceof AuthError)) throw error;
        }
      }
    } else if (op === 4) {
      if (tokens.size > 0) {
        const idx = rng.below(tokens.size);
        const id = [...tokens.keys()].sort((a, b) => a - b)[idx];
        if (tokens.get(id)!.expireIfDue(clock)) {
          persist = true;
        }
      }
    } else if (op === 5) {
      clock += 1n + BigInt(rng.below(3));
    } else if (op === 6) {
      tokens = cloneTokens(disk);
      terminalIds.clear();
      reloads += 1;
    } else {
      persist = true;
    }

    if (persist) {
      if (rng.below(10) === 0) {
        writeFailures += 1;
      } else {
        disk = cloneTokens(tokens);
      }
    }

    const sortedIds = [...tokens.keys()].sort((a, b) => a - b);
    for (const id of sortedIds) {
      const tok = tokens.get(id)!;
      const usable = tok.isUsable(clock);
      const expected = tok.state === "active" && clock < tok.expiresAt;
      if (usable !== expected) {
        violations.push(`step ${step}: usability mismatch for token ${id}`);
      }
      if (
        op !== 6 &&
        terminalIds.has(id) &&
        tok.state !== "revoked" &&
        tok.state !== "expired"
      ) {
        violations.push(`step ${step}: terminal token ${id} resurrected to ${tok.state}`);
      }
    }
    if (op !== 6) {
      for (const id of sortedIds) {
        const tok = tokens.get(id)!;
        if (tok.state === "revoked" || tok.state === "expired") {
          terminalIds.add(id);
        }
      }
    }

    const out: number[] = [];
    out.push(op);
    pushU64Le(out, clock);
    appendTokens(out, tokens);
    traceHash = fnv1a64Update(traceHash, Uint8Array.from(out));
  }

  return {
    seed,
    steps,
    traceHash,
    finalDigest: digestTokens(tokens),
    writeFailures,
    reloads,
    violations,
  };
}

export function runSweep(startSeed: bigint, count: number, steps: number): SweepReport {
  let writeFailures = 0;
  let reloads = 0;
  const violations: Array<[bigint, string]> = [];
  for (let i = 0; i < count; i += 1) {
    const seed = startSeed + BigInt(i);
    const report = runSeed(seed, steps);
    writeFailures += report.writeFailures;
    reloads += report.reloads;
    for (const v of report.violations) {
      violations.push([seed, v]);
    }
  }
  return { seeds: count, stepsPerSeed: steps, writeFailures, reloads, violations };
}
