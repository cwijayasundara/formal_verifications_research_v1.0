# Scenarios: invariants that span services

The main benchmark in [`../evaluation/`](../evaluation/README.md) checks single modules. A scenario checks a **business invariant that no single service owns**, and records which verification layer catches which seeded defect.

| Scenario | Invariant | Local | Simulation | Exhaustive |
| --- | --- | --- | --- | --- |
| [`order_payment`](order_payment/README.md) | No order is cancelled while its payment is kept | 3/6 | 6/6 | 6/6 |

## Run

You need Python 3.10 or later and nothing else. From the repository root:

```bash
python3 reference/scripts/eval-scenarios.py                 # all scenarios; rewrites results.json
python3 reference/scripts/eval-scenarios.py order_payment   # one scenario
python3 reference/scripts/eval-scenarios.py --check         # what CI runs
```

## Add a scenario

Create `reference/scenarios/<name>/`. The runner finds any directory with a `scenario.json`, so you do not need to edit its code.

```json
{
  "title": "Stock reservation",
  "invariant": "Reserved stock is always either shipped or released.",
  "origin": "Synthetic, or a public source. Never an invented incident.",
  "layers": [
    {"id": "local", "description": "each service alone", "command": ["{python}", "-m", "unittest", "test_local"]}
  ],
  "defects": [
    {
      "id": "S1-release-lost",
      "file": "services.py",
      "find": "text that appears exactly once",
      "replace": "the buggy version",
      "description": "what goes wrong, in one line"
    }
  ]
}
```

- **Layers** are commands run inside a temporary copy of your directory. `{python}` means the current interpreter; any other language or tool works too. If it needs installing, say so in your README and add it to CI.
- **A layer passes** by exiting 0. **It reports a defect** by exiting non-zero and printing a line that starts with `VIOLATION: `. Any other failure stops the run, so a typo is never counted as a catch.
- **Clean code must pass every layer.**
- **Output must be deterministic.** Fix your seeds, because CI compares `results.json` exactly.

## What makes a scenario useful

1. **The local layer is a fair opponent.** Write down each service's contract and test it properly. A weak local layer makes the system layers look better than they are.
2. **Some defects are caught locally.** That shows where the boundary lies.
3. **Faults are part of the environment, not the defect.** Reordering, duplication and crashes happen to correct code as well. The defect is failing to handle them.
4. **A defect that no layer catches is welcome.** The runner reports it as an open gap and does not fail.
