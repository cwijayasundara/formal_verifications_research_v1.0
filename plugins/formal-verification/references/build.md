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
| a page | `browser` and `integration` | the browser check shows what a person sees, and the page is changed to see whether it notices; the integration test does the same for the server code. Without it, the server file counts as untested |
| a high-risk pure function, when a prover is installed | `proof` and `example` | it covers every input. The example ties the proved file to a test, which it also needs. Without a prover, use `property` |

- High risk needs at least one of `property`, `stateful`, `model` or `proof`.
- A model alone cannot carry a requirement: it checks the design, not the code. Give the requirement a test too, or the best result is `PARTLY VERIFIED`.
- Every Python and TypeScript file in the plan needs a test that runs it, whatever its checks are.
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

- **The examples are the contract.** The test writer sees no code, so `when` must give the exact call, address or click, and `then` the exact result. The lock looks for the numbers, quoted words and error names of both in the tests of that requirement, and the brief lists them, so write exact calls and exact results: `plan.py validate` warns about a number in prose, such as "2 visitors".
- `disposition` is `prove` when `checks` has `proof`, otherwise `test`. A `proof` also needs `entrypoint`.
- `inputs` lists the limits of whole-number inputs and the values where behaviour changes. The person sees them on the brief.
- `stateful` with only one actor needs `single_actor_reason`.
- `existing`: set it to `true` only when the behaviour works before the build, so its tests may pass early.
- **`files`** is on the brief as "May change". List every file the build changes. A changed file that no requirement lists is an error when it is code, and otherwise makes the result `PARTLY VERIFIED`. Documents (`.md`, `.txt`, a license) and dependency locks such as `package-lock.json` are only noted.
- Give code files no test-like name or folder, such as `test_mode.py` or `spec/`: the guard takes those for tests, so `plan-coder` could not write them.
- The brief does not show `entrypoint`. Put everything the person must agree to in the statement, the examples, the decisions or `out_of_scope`.
- **What can be `VERIFIED`:** the check on test strength works for Python and TypeScript (`.py` and `.ts`), and for the `.html` and `.js` files of a requirement with `"ui": true`. With another kind of code in the plan, such as `.css`, `.vue`, `.svelte` or `.rs`, the best result is `PARTLY VERIFIED`. The brief says which result is the best possible, and why. The result is also `PARTLY VERIFIED` when the check finds nothing to change in a file, or no page content in the files of a requirement with `"ui": true`. A page file in which the tests noticed the changes to the page needs no number or comparison to change, if a check of a result also fails when each of its other functions does nothing. A file with only types needs no test. A file with only constants needs a test that loads it.
- **A page** needs `"ui": true`. The check takes out one thing at a time, in `.html` files and in HTML that stands in strings of `.py`, `.ts` and `.js` files: a button, field, form or link; a `disabled`, `required`, `hidden`, `aria-label` or `aria-disabled` attribute; the text of an element with an `id` or a `role`; a script or an `addEventListener` call. In `.js` files and in scripts inside a page it also changes numbers and comparisons. Other `aria-` attributes, such as `aria-live`, are not measured. Then it runs the browser tests of that requirement.
  - **What counts as noticed:** a failed `expect`. A server that does not start or answers with an error (status 500 or more), a script that stops with an error it does not have without the change, or a click that finds nothing, does not. That a whole script is gone is never enough by itself.
  - **How much is needed:** the tests must notice 80% of the changes in each file, and each requirement needs at least one catch by a test that names it.
  - **In a page that was there before,** new and changed lines are tried first and only those must be noticed. What the tests miss on older lines is a note.
  - **Write each tag in one string.** HTML put together from pieces of a tag is not seen. A `.py` or `.ts` file that builds its whole page that way makes the result `PARTLY VERIFIED`. So does a new script that makes elements with `createElement`: no change takes those out.
- **TypeScript** runs directly in Node: put `"type": "module"` in `package.json` and write the ending in every import, such as `./pricing.ts`.
- **Time:** the check runs the tests again for each small change, at most 40 a file. Count on about (changes + 3) x the time of the test suite for each file, so keep the tests fast. For pages it is at most 12 changes for each page file, one after the other, each with a run of the browser tests. In those runs each browser test may take 10 seconds plus 3 x the time of the whole browser run, whatever `playwright.config.ts` says, and Playwright keeps a trace, which shows whether the server failed.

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

A `property` or `stateful` check needs a file that uses Hypothesis, fast-check, proptest or a seeded `random.Random(7)`. Keep tests, models and test data in a folder named `tests`.

- **Put property and example tests in separate files.** A file counts as property evidence when it makes up inputs, so a plain example in the same file would count as one too.
- **Every requirement needs a test that compares a result.** A test that only stops with an error when the code is wrong does not count.
- **A lock covers the whole `tests` folder,** because a helper can change what a test means. When a second plan adds tests there, lock the first plan again with that as the reason. Every data file in the plan's own folder is locked too (`.json`, `.csv`, `.txt`, `.yaml`), also `boundaries.json` and `oracles.json`, but not the plugin's other files. So write such a file before you lock. Other files below `verification/` are locked when a test names them or has a path into that folder. No test may read what the plugin writes there (`PLAN.json`, `LOCK.json`, `RESULT.*`, `app-test/`, `evidence/`): work out expected values by hand.

## Removing a test

Tests may change after the lock, with a reason. The full check then makes sure that nothing they noticed is lost. It takes the tests of every earlier lock from git, runs them on today's code, and gives them each small change that today's tests do not notice. In CI it does the same from the pull request's history. It also finds earlier locks of the same plan in a renamed plan folder and on a merged branch.

| What it finds | Result |
| --- | --- |
| The old tests notice a change that today's do not | `NOT VERIFIED`, and the result names each such change. Put the test back, or add one that notices the change, and lock again |
| Everything the old tests noticed is still noticed, as when a duplicate is removed | no effect on the result |
| An old test fails on today's code, for example because it contradicted the plan | `PARTLY VERIFIED`: that test is not compared. The other old tests are |
| Git does not have the old tests, a `.tla` or `.cfg` file of a model changed, or some changes were not tried | `PARTLY VERIFIED` |
| The plan changed since | requirements that still say the same are compared, by the tests that name them. The others are only noted, also when the plan folder was renamed |

**When the change was right,** for example because the old test was wrong or checked something the plan never asked for, a person can accept it. The result ends its list with a command such as `/formal-verification:formalize-accept seats 1a2b3c4d`. For each old test that is not compared, the list shows the lines that were removed or changed in it, and those in its helpers and data, so a check that was dropped along with a correction is seen. The person reads the list and types the command; no agent can. The next run shows each point as a note with the person's name and the date, and the result can be `VERIFIED` again. This is also the way back after a squash merge. It covers only that list: a new lock or another point on the list needs a new one. CI does not see it.

- **Commit right after each lock.** A lock that was replaced before it was committed cannot be compared any more. If the first lock was never committed and its file was deleted, nothing shows that it existed. Merging with squash also drops the earlier locks from the history.
- **A test that names no requirement of the plan** is noted. Put the requirement's id in its name, or remove it.
- **What is tried after a change of tests:** the small changes of the normal check, those it left out because of its limit (up to 200 more in a file, 40 for a page), each text in `.py` and `.ts` files made empty, and whole functions taken out. Texts in scripts of a page (`.js`) are not tried.
- **Time:** each earlier lock with other tests costs two runs of its tests, one more for each change that today's tests miss or that was left out, and one of today's tests for each of those that the old tests notice.

## The check in CI

A local result can be changed by hand. This workflow runs the same check on a pull request and also needs a GitHub review by the person who approved the plan. `verification/approvers.json` on the branch the pull request goes into says which GitHub login belongs to which name.

```yaml
name: verify
on: [pull_request, pull_request_review]
permissions: {contents: read, pull-requests: read}
jobs:
  verify:
    runs-on: ubuntu-latest
    env:
      GH_TOKEN: ${{ github.token }}
      REVIEWS: repos/${{ github.repository }}/pulls/${{ github.event.pull_request.number }}/reviews
      BASE: origin/${{ github.event.pull_request.base.ref }}
      HEAD: ${{ github.event.pull_request.head.sha }}
      AUTHOR: ${{ github.event.pull_request.user.login }}
    steps:
      - uses: actions/checkout@v4
        with: {ref: "${{ github.event.pull_request.head.sha }}", fetch-depth: 0}   # all history: the locks and the base branch are read from it
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      # install the project's own tools here, and put a copy of this plugin in $RUNNER_TEMP/plugin, outside the project
      - run: gh api "$REVIEWS" --paginate > "$RUNNER_TEMP/reviews.json"
      - run: python3 "$RUNNER_TEMP/plugin/scripts/verify.py" run --root . --name seats --ci --base "$BASE" --pr-reviews "$RUNNER_TEMP/reviews.json" --pr-head "$HEAD" --pr-author "$AUTHOR"
```

- `--base` is the branch the pull request goes into. Only what differs from it counts as changed, so work merged from it is not held against the pull request.
- A branch can be rewritten, so git cannot show that the tests came first. The reviewer reads the tests, and also any change to this workflow.
