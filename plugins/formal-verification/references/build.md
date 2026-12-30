# Building from a plan

How to write `PLAN.json` and `checks.json` for `/formal-verification:formalize-build`. The scripts check both files and say what is wrong.

## Match the check to the need

| The requirement is about | Use | Because |
| --- | --- | --- |
| any behaviour | `example` | a person can check the exact values in the plan |
| a calculation or a rule over many inputs | `example` and `property` | made-up inputs reach cases nobody listed |
| several users, or anything that changes over time | `stateful` | problems hide in the order of actions |
| the same, at high risk and with a design that is hard to follow | `stateful` and `model` | the model tries every order within its bounds; the stateful test ties that to the code |
| parts working together: server, database, files | `integration` | it uses the real parts |
| a page | `browser` and `integration` | the browser check shows what a person sees; the integration test shows that tests notice changes in the server code |
| a high-risk pure function, when a prover is installed | `proof` and `example` | it covers every input. Without a prover, use `property` |

- High risk needs at least one of `property`, `stateful`, `model` or `proof`.
- A model alone cannot carry a requirement: it passes before the code exists and says nothing about the code. Give the requirement a test too.
- A prover is installed when `.tools/polyglot` exists in the project or above it. Proofs in this path cover Python and TypeScript functions. For Rust, build first and prove afterwards with `/formal-verification:formalize-spec`.

## The plan

This example still has an open decision, so its brief says "Not ready".

```json
{
  "schema": "plan/v1",
  "name": "seats",
  "profile": "build",
  "request": "Let people book seats for a show on a web page. Children pay half.",
  "source_commit": "the commit from git rev-parse HEAD",
  "requirements": [
    {
      "id": "R1",
      "statement": "A child pays half of the ticket price, rounded down to a whole cent",
      "disposition": "test",
      "risk": "medium",
      "checks": ["example", "property"],
      "entrypoint": {"file": "src/pricing.py", "symbol": "ticket_cents"},
      "files": ["src/pricing.py"],
      "decisions": ["DC-CUTOFF-1"],
      "inputs": {"age": {"min": 0, "max": 130, "at": [12]}, "full_cents": {"min": 0, "max": 100000}},
      "examples": [
        {"given": "a full price of 1501 cents", "when": "ticket_cents(age=11, full_cents=1501) is called", "then": "it returns 750"},
        {"given": "a full price of 1501 cents", "when": "ticket_cents(age=40, full_cents=1501) is called", "then": "it returns 1501"},
        {"given": "any price", "when": "ticket_cents(age=-1, full_cents=1501) is called", "then": "it raises ValueError"}
      ]
    },
    {
      "id": "R2",
      "statement": "A seat is never sold to two people",
      "disposition": "test",
      "risk": "high",
      "checks": ["stateful", "model"],
      "entrypoint": {"file": "src/seats.py", "symbol": "Seats"},
      "files": ["src/seats.py"],
      "stateful": {
        "actors": ["first visitor", "second visitor"],
        "actions": ["hold a seat", "pay", "let the hold expire"],
        "invariants": ["a seat has at most one owner", "only the visitor who holds a seat can pay for it"],
        "bounds": "tests: 200 series of 30 actions; model: 2 visitors, 2 seats, 3 clock steps"
      },
      "examples": [
        {"given": "the first visitor holds seat A1", "when": "the second visitor calls Seats.hold('second', 'A1', now=5)", "then": "it returns False and the first visitor keeps the seat"}
      ]
    },
    {
      "id": "R3",
      "statement": "The page shows which seats are free and lets a visitor book one",
      "disposition": "test",
      "risk": "medium",
      "ui": true,
      "checks": ["browser", "integration"],
      "files": ["src/app.py"],
      "examples": [
        {"given": "seat A1 is free", "when": "a visitor opens / and clicks the button A1, then Pay", "then": "the page shows 'A1 is yours' and the button A1 is disabled"}
      ]
    }
  ],
  "decisions": [
    {
      "id": "DC-CUTOFF-1",
      "question": "Does a child who is exactly 12 pay half?",
      "why_it_matters": "It changes the price for every 12-year-old.",
      "status": "open",
      "recommended": "b",
      "options": [
        {"id": "a", "label": "Yes, 12 is still a child", "examples": [{"input": {"age": 12, "full_cents": 1500}, "output": {"cents": 750}}]},
        {"id": "b", "label": "No, half price ends at 12", "examples": [{"input": {"age": 12, "full_cents": 1500}, "output": {"cents": 1500}}]}
      ],
      "history": [{"event": "opened", "question": "Does a child who is exactly 12 pay half?"}]
    }
  ],
  "out_of_scope": ["Refunds"],
  "trusted_inputs": ["clock: the server's clock is right"],
  "approvals": []
}
```

- **The examples are the contract.** The test writer sees no code, so `when` must give the exact call, address or click, and `then` the exact result.
- `disposition` is `prove` when `checks` has `proof`, otherwise `test`. A `proof` also needs `entrypoint`.
- `inputs` lists the limits of whole-number inputs and the values where behaviour changes. The person sees them on the brief.
- `stateful` with only one actor needs `single_actor_reason`.
- `existing`: set it to `true` only when the behaviour works before the build, so its tests may pass early.
- The brief does not show `files` or `entrypoint`. Put everything the person must agree to in the statement, the examples, the decisions or `out_of_scope`.
- **What can be `VERIFIED`:** the check on test strength works for Python and TypeScript (`.py` and `.ts`). With another kind of code in the plan, such as `.html`, `.js` or `.rs`, the best result is `PARTLY VERIFIED`. Tell the person before they approve. A listed file with only constants or only types cannot pass that check, so put those beside the code that uses them.

## The checks

`plan-test-writer` writes `verification/<name>/checks.json`. A check names a tool and its files, never a command.

```json
{
  "schema": "checks/v1",
  "checks": [
    {"id": "examples", "runner": "unittest", "kinds": ["example"], "paths": ["tests/test_pricing.py"]},
    {"id": "properties", "runner": "unittest", "kinds": ["property"], "paths": ["tests/test_pricing_properties.py"]},
    {"id": "bookings", "runner": "unittest", "kinds": ["stateful"], "paths": ["tests/test_seats_stateful.py"]},
    {"id": "server", "runner": "unittest", "kinds": ["integration"], "paths": ["tests/test_app.py"]},
    {"id": "design", "runner": "tlc", "kinds": ["model"], "paths": ["tests/model/Seats.tla", "tests/model/Seats.cfg"]},
    {"id": "page", "runner": "playwright", "kinds": ["browser"], "paths": ["tests/e2e/booking.spec.ts"]}
  ]
}
```

| Runner | Kinds | Good to know |
| --- | --- | --- |
| `unittest`, `pytest`, `node-test`, `cargo-test` | `example`, `property`, `stateful`, `integration` | Python tests can import from the project folder and from `src/` |
| `playwright` | also `browser` | needs `playwright.config.ts` in the project folder, committed before the tests are locked, with a `webServer` that starts the app |
| `tlc` | `model` | one `.tla` file that names the requirement, and a `.cfg` with at least one `INVARIANT` or `PROPERTY` |
| `prove` | `proof` | its only path is `verification/<name>/PLAN.json`; the coder writes the contract beside the function |

A `property` or `stateful` check needs a file that uses Hypothesis, fast-check, proptest or a seeded `random.Random(7)`. Keep tests and models in a folder named `tests`.
