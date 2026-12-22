export const MASK64 = (1n << 64n) - 1n;
const FNV_INIT = 0xcbf29ce484222325n;
const FNV_PRIME = 0x100000001b3n;

export class SplitMix64 {
  private state: bigint;

  constructor(seed: bigint) {
    this.state = seed & MASK64;
  }

  nextU64(): bigint {
    this.state = (this.state + 0x9e3779b97f4a7c15n) & MASK64;
    let z = this.state;
    z = ((z ^ (z >> 30n)) * 0xbf58476d1ce4e5b9n) & MASK64;
    z = ((z ^ (z >> 27n)) * 0x94d049bb133111ebn) & MASK64;
    return (z ^ (z >> 31n)) & MASK64;
  }

  below(n: number): number {
    if (!(n > 0)) {
      throw new RangeError("SplitMix64.below requires n > 0");
    }
    return Number(this.nextU64() % BigInt(n));
  }
}

export function fnv1a64Init(): bigint {
  return FNV_INIT;
}

export function fnv1a64Update(hash: bigint, bytes: Uint8Array): bigint {
  let h = hash;
  for (const b of bytes) {
    h ^= BigInt(b);
    h = (h * FNV_PRIME) & MASK64;
  }
  return h;
}

export function hex64(value: bigint): string {
  return (value & MASK64).toString(16).padStart(16, "0");
}
