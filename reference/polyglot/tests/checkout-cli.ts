// Reads [[rawPrices, rawPercent], ...] and prints the TypeScript answers, for the parity test.
import { readFileSync } from "node:fs";
import { checkout } from "../src/boundary.ts";

const requests = JSON.parse(readFileSync(0, "utf8")) as [string, string][];
console.log(JSON.stringify(requests.map(([prices, percent]) => checkout(prices, percent))));
