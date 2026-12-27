# Contributing

Coding agents produce changes faster than people can read them. This project measures what different kinds of verification catch, and what they miss. The most useful contributions add evidence, including evidence that a method does not work.

## Three ways to help

**1. Describe an invariant you have seen break.** No code needed. [Open a scenario issue](https://github.com/cwijayasundara/formal_verifications_research_v1.0/issues/new?template=scenario.yml) with the rule, the services involved and the order of events. Leave out anything confidential.

**2. Add a scenario.** Python 3.10 or later is enough. Copy [`reference/scenarios/order_payment`](reference/scenarios/order_payment/README.md) and follow [the scenario guide](reference/scenarios/README.md).

**3. Add a verification layer.** Bring TLA+, P, Alloy, Verus, Dafny or another tool to an existing scenario, and see whether it catches what the others miss.

## Good places to start

- **Permanent message loss:** add a timeout to `order_payment`, and defects in how it is handled.
- **A declined payment:** add the failure path and its invariant.
- **A TLA+ model of `order_payment`,** with its traces replayed against the Python services. The auth module does this for a single service.
- **A three-service saga,** such as order, payment and stock, where compensation can itself fail.
- **Durability of token revocation:** in the existing auth simulation, a failed write followed by a reload can bring a revoked token back, and no check reports it.
- **An evaluator-agent layer:** can a reviewing agent find X1 to X3 from the code and the contracts alone?

## Before you open a pull request

```bash
python3 reference/scripts/eval-scenarios.test.py
python3 reference/scripts/eval-scenarios.py --check
```

That is enough for a scenario. If you change the Rust, Python or TypeScript harness, the proofs or the prover, follow [How to test](README.md#how-to-test) and read [`REVIEW.md`](REVIEW.md).

## Ground rules

- **Report what you measured,** misses included. Say what is synthetic, and never present an invented incident as real.
- **Keep tests deterministic.** Use fixed seeds; no sleeps, skips or blind retries.
- **Do not weaken a check to make it pass.** New proof escapes or `// TRUSTED:` assumptions need a test and the maintainer's approval.
- **AI-assisted work is welcome.** Say which tool you used, and make sure you understand what you submit.

Contributions are accepted under the [Apache License 2.0](LICENSE).
