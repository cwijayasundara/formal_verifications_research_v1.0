import { runSeed, runSweep } from "./dst.ts";
import { hex64 } from "./rng.ts";

function main(): number {
  const args = process.argv.slice(2);
  let seed = 42n;
  let steps = 100;
  let sweep: [bigint, number] | null = null;
  let i = 0;
  while (i < args.length) {
    const arg = args[i];
    if (arg === "--seed") {
      seed = BigInt(args[i + 1]);
      i += 2;
    } else if (arg === "--steps") {
      steps = Number(args[i + 1]);
      i += 2;
    } else if (arg === "--sweep") {
      sweep = [BigInt(args[i + 1]), Number(args[i + 2])];
      i += 3;
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }

  if (sweep !== null) {
    const [start, count] = sweep;
    const r = runSweep(start, count, steps);
    console.log(
      `dst-sweep seeds=${r.seeds} steps=${r.stepsPerSeed} write_failures=${r.writeFailures} reloads=${r.reloads} violations=${r.violations.length}`,
    );
    for (const [s, v] of r.violations) {
      console.error(`violation seed=${s}: ${v}`);
    }
    return r.violations.length > 0 ? 1 : 0;
  }

  const r = runSeed(seed, steps);
  console.log(
    `dst-replay seed=${r.seed} steps=${r.steps} trace_hash=${hex64(r.traceHash)} final_digest=${hex64(r.finalDigest)} write_failures=${r.writeFailures} reloads=${r.reloads} violations=${r.violations.length}`,
  );
  for (const v of r.violations) {
    console.error(`violation seed=${seed}: ${v}`);
  }
  return r.violations.length > 0 ? 1 : 0;
}

process.exit(main());
