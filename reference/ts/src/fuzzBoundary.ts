import { runBoundaryFuzz } from "./fuzz.ts";

function main(): number {
  const args = process.argv.slice(2);
  let seed = 1n;
  let iterations = 10_000;
  let i = 0;
  while (i < args.length) {
    const arg = args[i];
    if (arg === "--seed") {
      seed = BigInt(args[i + 1]);
      i += 2;
    } else if (arg === "--iterations") {
      iterations = Number(args[i + 1]);
      i += 2;
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }

  const report = runBoundaryFuzz(seed, iterations);
  console.log(
    `fuzz-boundary seed=${report.seed} iterations=${report.iterations} failures=${report.failures.length}`,
  );
  for (const failure of report.failures) {
    console.log(
      `failure iteration=${failure.iteration} invariant="${failure.invariant}" input=${JSON.stringify(failure.input)}`,
    );
  }
  return report.failures.length > 0 ? 1 : 0;
}

process.exit(main());
