# Verifying Coding-Agent Output at Scale: What Tests Catch, What Proofs Catch, and What Neither Can

**A white paper by Chaminda Wijayasundara · December 2026**

![Cover](figures/linkedin/cover.png)

Coding agents have made code cheap. They have not made it trustworthy. This paper looks at how to close that gap by combining empirical verification (running the code) with formal verification (proving properties of it). It draws on ProofLab, a reference harness built with an AI coding agent under my direction and measured for this paper, and on a close reading of Rattle, the verified systems language Anthropic released as a research preview on 17 December 2026.

## Summary

- **Tests and proofs answer different questions.** A test says the code worked on the inputs you tried. A proof says it meets its specification on every input the specification allows. Neither tells you the specification is right.
- **In my benchmark, layering helped.** Of 12 seeded defects, a fixed suite of property, differential, auth and boundary tests caught 8. The formal layer (proofs for pricing, tests replayed from a checked model for auth) also caught 8. Together they caught all 12.
- **The reason matters more than the score.** When I went back over the four defects my empirical suite missed, three could have been caught by a short example test. Only one was a case few people would think to try. In this benchmark, the formal layer mostly exposed weak tests rather than going beyond strong ones.
- **Rattle shows how far proof can reach.** Its theorems extend from contracts down to the bytes of an x86 executable. It also publishes a frank list of what it still trusts, and that list is the part most teams can use today.
- **My recommendation:** run empirical checks everywhere, use proofs where a mistake is expensive, write down everything you trust without proof, and keep people in charge of intent.

## 1. The bottleneck has moved from writing to trusting

Anthropic's Claude Code team reports that about 90% of its code is now written and reviewed by Claude. A second Anthropic post reports that from June to October 2026, across the Claude Code CLI and the Claude web, desktop and mobile apps, more than seven times as many changes landed while the revert rate fell by about two-thirds. Few teams work at that level, but the direction is familiar: agents produce changes faster than people can read them.

Our usual safeguards assume a human author who can explain their choices. When one agent writes both the code and its tests, both can carry the same misunderstanding, and the build still goes green.

A better setup splits the roles: a generator agent writes the code from a stated intent, and a separate evaluator agent reviews it. I use this pattern in rig, my own harness for coding agents. By default, a large or sensitive change is written by a Sonnet model and reviewed by an Opus model, and a routine one is written by Haiku and reviewed by Sonnet. The reviewer starts in a fresh context. It sees the intent, the plan and the change, but not the conversation that produced them. Small changes that touch no contract or protected file skip this review and rely on scripted checks and a person.

The split in rig is between building and reviewing. One agent still writes both the tests and the code, so scripts guard the tests: they are frozen before the code is written, and each new test must fail first.

A separate evaluator should help, because it does not inherit the generator's reasoning. I have not measured by how much. It still leaves three gaps:

- **Both agents read the same intent.** If the intent is wrong or silent, neither has a reliable way to know. In one small rig experiment, three Opus reviews and three Sonnet reviews all noticed the same planted bug, an unhandled empty value. Five of the six noted it but did not report it as a defect. The specification said nothing about that case.
- **Two models can share blind spots,** especially when they come from the same family. I have not measured how often that happens.
- **A review is a judgment, not a guarantee.** It can miss a defect, and a second run can reach a different verdict.

That is why, in rig, scripted checks decide, models advise, and a person approves. An evaluator agent is a valuable extra layer. It does not replace tests or proofs.

Asking the agent to "formally verify" its work does not fix this by itself. PDD Kit, a project from GitHub Next and Microsoft Research, uses the term **vibe verification** for proofs that pass while saying little. Its example is a login rule: "you only get a token with the right password." A login that rejects everyone satisfies that rule perfectly.

So the useful question about any green check is: *what exactly did this establish, and what did it assume?*

## 2. Every green check covers one link in a chain

One small example runs through this paper. ProofLab, my reference implementation, includes the pricing code for an online shop, and one of its rules is: **shipping costs $5.00, but is free when the total after any discount is $50.00 or more.** The shop is fictional, but the rule is useful: simple to state and easy to get slightly wrong. (PDD Kit's README uses a very similar example.)

Between what a person wants and what a processor does, there are several translations. Each one can go wrong, and each kind of check covers only some of them.

![Figure 1](figures/linkedin/f1.png)
*Figure 1. The chain from intent to hardware. A proof about source code says nothing about the links on either side of it. In these figures, solid green means proved or completely checked, dotted blue means tested, and striped orange means trusted.*

Three consequences follow:

1. **The first link has no automatic check.** In the shipping example, should an order of exactly $50.00 ship free, or only orders above it? No solver can tell you which one the business wants. A person has to decide.
2. **A model is not the code.** Proving a protocol design correct leaves open whether the implementation follows it.
3. **Every proof rests on a trusted base:** the solver, the compiler, the libraries, the hardware. You can shrink that base and test it, but you cannot remove it.

## 3. Sampling versus proving

Go back to the shipping rule: free when the discounted total is $50.00 or more. Suppose an agent writes "greater than" where it should have written "greater than or equal to." The code is now wrong for exactly one value.

![Figure 2](figures/linkedin/f2.png)
*Figure 2. Random tests almost never land on the one wrong value. A proof has to account for all of them. (Illustrative.)*

**Empirical methods** run the code. Example tests, property-based tests, differential tests against an older version, fuzzing and simulation all belong here. They exercise the real system, including the parts nobody has modelled. Their limit is coverage: they only see the cases they reach.

**Formal methods** reason about the code or a model of it. The two used in this paper are:

- **Deductive verification** (Verus, Dafny, Rattle): you attach a contract to a function, and a tool proves the body meets it for all permitted inputs.
- **Model checking** (TLA+): you describe a system as states and transitions, and a tool explores every reachable state of a bounded model.

Their limit is scope. They cover what you specified, under the assumptions you made.

## 4. ProofLab: a small harness that uses both

I wanted evidence rather than opinion, so I directed an AI coding agent to build a reference implementation. ProofLab has two deliberately different modules. **Pricing** is pure arithmetic: a coupon, a shipping fee and an order total. **Auth** is a state machine: a token is issued, activated, refreshed, and eventually revoked or expired.

![Figure 3](figures/linkedin/f3.png)
*Figure 3. ProofLab's architecture. Each module gets the kind of formal method that suits it, on top of a shared empirical layer.*

### Intent comes first

Before any proof, each ambiguity became a written decision. Is the $50.00 cutoff inclusive? Yes, and it applies after the coupon. Do fractions of a cent round up or down? Down. Can a revoked token come back? Never. These "decision cards," an idea from PDD Kit, are short enough to review in minutes. Everything later depends on them.

### Pricing: contracts proved for every valid input

The pricing functions carry their specifications in the source, using Verus, a verifier for Rust:

```
pub fn shipping_fee(total_after_discount_cents: u64) -> (result: u64)
    ensures
        result == if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS {
            0
        } else {
            SHIPPING_FEE_CENTS
        },
```

The "ensures" clause is the promise. Verus turns the promise and the function body into a logical formula and asks a solver, Z3, whether any input could break it. (Section 8 explains what Z3 does.)

![Figure 4](figures/linkedin/f4.png)
*Figure 4. How a contract becomes a proof. The solver searches for a violation. If none can exist, the contract holds for every valid input.*

The coupon function accepts subtotals up to $1 billion and any whole percentage from 0 to 100. That is about ten trillion combinations, covered by one proof.

### Auth: a model, and a way to tie it to the code

For auth, ProofLab has a TLA+ model that the TLC model checker explores completely: 49 distinct states, with no violation of rules such as "once revoked or expired, a token never becomes live again." The model also records a role that no action ever changes. That rule is trivially true in the model, but it gives the next step something to compare the code against.

That result is about the model. To connect it to the Rust code, a script extracts every path of up to four steps from the model's state graph and replays each one against the real implementation, comparing state, expiry and role after every step. That gives 95 traces and 332 steps, with no divergence.

![Figure 5](figures/linkedin/f5.png)
*Figure 5. Trace replay turns a checked design into tests for the code. Its blind spot: it replays only moves the model allows, so it never checks that forbidden moves are refused.*

### Checking the checks

A verifier that never fails is not evidence. So ProofLab also attacks its own specifications. It makes nine deliberate changes to the contracts and the model, such as flipping a comparison or letting a revoked token be refreshed, and confirms that verification fails each time. All nine were rejected.

A separate gate fails the build in three cases: a listed proof shortcut such as "assume" appears, the verified file no longer matches its recorded hash, or a function marked as trusted lacks a written reason and a named test. It is a text check, so it cannot catch a shortcut that is not on its list or a trusted function that nobody marked.

## 5. What the benchmark showed

The benchmark has 12 seeded single-edit defects, six per module. Each one was run against the empirical suite (the property, differential, auth and trusted-boundary tests) and against its module's formal check: Verus proofs for pricing, trace replay for auth. Trace replay is itself a test, but one generated from the checked model.

![Figure 6](figures/linkedin/f6.png)
*Figure 6. Which layer caught which defect. Each layer caught eight, but not the same eight.*

The headline is 8 of 12 with tests alone and 12 of 12 with both. It would be easy to stop there and call it a win for formal methods. While preparing this paper I examined each miss, and the fuller story is more useful.

**Why did the empirical suite miss four?**

- **P1, exclusive cutoff.** Random sampling did not hit $50.00. My differential test did include $50.00, but the "legacy" version it compares against calls the same shipping function, so both sides were wrong together. An earlier example test checked exactly this value. It had been removed because the proof made it redundant, and the benchmark's empirical suite never included that test file.
- **A1, revoking an unactivated token is refused.** No test in the suite tried it.
- **A6, refresh silently grants admin.** A test did check that the role survives a refresh, but it used an admin token, so becoming admin changed nothing.
- **P4, the discount is skipped at one value near the maximum.** One subtotal in a hundred billion is wrong, for any coupon above 0%. A test at that exact value would catch it, but few people would think to write one. This is the case where proof earns its keep.

The first three are weak-test gaps that a short example test would close; only P4 is the case where proof earns its keep.

**Why did the formal layer miss four?**

- **A2, A3 and A4** are errors in the function that decides whether a token is usable. Trace replay never calls that function.
- **A5** lets an unactivated token become active through refresh. The model forbids that move, so replay never attempts it.

Ordinary unit tests caught all four.

I take three lessons from this:

1. **Agreement is only evidence when the checks are independent.** Two versions that share code also share bugs.
2. **Be careful about deleting tests a proof makes redundant.** The proof covers the current code, but the test still guards the day the proof is not run.
3. **A model is a good source of tests.** It listed "revoke an issued token" as a legal move, and replaying it showed that no test covered that move.

This is a small, synthetic benchmark designed for this project. It shows how the layers complement each other. It does not predict detection rates on your codebase.

## 6. Extending beyond Rust

Most agent-written code is not Rust, so I explored how far the same ideas travel.

- **A small contract prover for Python and TypeScript.** It checks contracts on simple, pure functions in both languages. Its design borrows from Rattle, so section 8 covers it after Rattle is introduced.
- **Deterministic simulation.** A seeded loop drives the auth state machine through random operations, failed writes and reloads. The same seed gives identical results in Rust, Python and TypeScript, so any failure can be replayed exactly. Across 200 seeds, 705 failed writes and 2,510 reloads, no checked invariant broke. That result has a gap: the harness does not check durability. If the write that records a revocation fails, a reload can bring the token back, and the harness does not count that as a violation.
- **Maintainability sensors.** Following Birgitta Böckeler's work at Thoughtworks, simple checks on complexity and module boundaries return instructions an agent can act on, not just an error.

## 7. Rattle: how far can proof go?

ProofLab's proofs stop at source code. They trust the Rust compiler to translate it faithfully. Rattle asks what happens if you keep going.

Rattle is a Rust-like language in which functions carry contracts written in AnTT, a new proof assistant. Its compiler lowers source code to an intermediate form called MIR. Contracts are proved about the MIR, and a verified backend carries those guarantees down to an x86-64 Linux executable.

![Figure 7](figures/linkedin/f7.png)
*Figure 7. ProofLab proves contracts at the source and trusts everything below. Rattle proves the middle and trusts its two ends, although it also tests its machine models.*

The demonstrations are striking:

- **A verified zlib.** Three implementations meet one specification, a reference decoder of about 500 lines. The two faster ones decompress whole files about 1.5 times as fast as libdeflate, the fastest unverified library in the project's preliminary benchmark, once the process is warm. The third is slower than libdeflate. Even the hand-written AVX-512 assembly in one of the faster two is proved.
- **A verified ray tracer,** with proofs that connect the physics of light to floating-point, multi-threaded code.
- **An executable model of x86** complete enough to boot Linux to a shell.
- **Nearly all of Lean's Mathlib,** more than 230,000 theorems, translated and checked in AnTT. Nothing proves that the translated statements mean the same as Lean's.

### What Rattle does not claim

Rattle is a research preview. It is unmaintained, it has not been security audited, and its authors say not to use it in production. Its threat model is unusually candid:

- The front end, which turns source into MIR, is **trusted**, and it is known to miscompile some programs silently.
- A program that immediately overflows its stack satisfies **any** contract, so you still have to run it.
- The proof checker's kernel is new, and **no person has read it line by line**.
- The x86 and Linux models are **tested**, often on an emulated processor, not proved to match real systems. The version the proofs use is assumed equivalent to the tested one.
- One false assumption about a foreign function voids **every** guarantee, including memory safety.

### Three ideas worth borrowing now

1. **Verify the check, not the search.** In Rattle's compressor, the planner that looks for good matches promises nothing about its result. A later step confirms each match before emitting it. A bad plan can make the output larger, but never wrong. The same pattern suits agents: let them be creative, and put the guarantee on a small checker.
2. **Make contracts the unit of review.** All three zlib implementations meet the same contracts, so they can be swapped without re-reviewing the code that calls them. If agents rewrite code constantly, stable contracts give people something stable to read.
3. **Publish a threat model with every proof.** State what is proved, what is trusted, and which holes are known. I adapted much of this structure for my own prover, described next.

## 8. Bringing Rattle's ideas to Python and TypeScript

Rattle verifies its own language, not Python or TypeScript, where much agent-written code lives. So this project includes a small prover for those two languages that borrows from the design of Rattle and AnTT.

To be clear about the relationship: **the prover does not run AnTT, and it contains no Rattle or AnTT code.** AnTT builds proof terms and rechecks them with a small kernel. My prover asks the Z3 solver and, by default, trusts its answer. An optional mode, described below, has a separate program check a proof instead. What carries over is the way of working, not the strength of the guarantee.

The code is in the `prover/` folder of the ProofLab repository, with the Python and TypeScript examples under `prover/examples/`: https://github.com/cwijayasundara/formal_verifications_research_v1.0/tree/main/prover

### How it works

A developer or an agent writes the contract next to the code. In Python it is a pair of decorators that check nothing at runtime. In TypeScript it is a pair of comments:

```
# Python
@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total >= 5000 else 500

// TypeScript
//@ requires: total >= 0n
//@ ensures: result == (total >= 5000n ? 0n : 500n)
export function shippingFee(total: bigint): bigint {
  return total >= 5000n ? 0n : 500n;
}
```

Each language has its own front end, and both produce the same intermediate form. For the pricing examples, a test confirms that the Python and TypeScript versions become identical once function names are matched. From there, one encoder turns each function into a question for Z3: is there any permitted input that breaks the contract?

![Figure 8](figures/linkedin/f8.png)
*Figure 8. One prover for two languages. The ideas come from Rattle and AnTT. The answer comes from Z3, and an optional second stage has a proof written and checked by other tools.*

### What Z3 does

Z3 is an automated logic solver from Microsoft Research. You give it a set of conditions. It looks for values that satisfy all of them, and gives one of three answers: here are some values, no such values exist, or I don't know.

A prover uses it by asking for the opposite of what it hopes is true. For the shipping rule, the question is: *is there a total of zero or more where the code's result differs from the contract?*

- **With the correct code (>=),** Z3 answers that no such total exists. The contract therefore holds for every permitted total, and the function is reported as proved.
- **With the buggy code (>),** Z3 answers total = 5000. That is the $50.00 order that would be charged for shipping by mistake.
- **If Z3 cannot decide,** the prover reports "unknown." It never counts that as proved.

A failing input can be checked by running the code on it. "No such input exists" is harder, because there is nothing to run. By default, the prover takes Z3's word for it.

### What it borrows

- **Contracts hide the body.** When one function calls another, the proof uses only the called function's contract, unless the user asks to unfold its body. AnTT also keeps definitions closed by default.
- **Results are cached per function.** Editing a function's body does not force its callers to be re-proved, unless they unfolded it. Changing its contract does.
- **There is no hidden proof state.** The same input gives the same report, apart from a field that says whether the cache was used, in a format an agent can read and act on.
- **The trusted parts are written down.** The threat model follows the structure of Rattle's: what a proved result guarantees, what is trusted, and what is not claimed.

### What it finds

All three pricing functions are proved in both languages. Three seeded bugs are caught in both, each with a failing input. The exclusive cutoff fails at total = 5000. Rounding up instead of down fails at subtotal = 2 with a 23% coupon. An agent can turn an input like that straight into a regression test. One caveat: the TypeScript coupon and order-total examples use floorDiv, a function built into the prover, so they need a small helper before they run as real TypeScript.

Two more checks came out of preparing this paper. Probing the prover showed that a misspelled TypeScript contract comment was silently ignored, and that a function could break the precondition of another function it called without any warning. Both could produce a green result that meant less than it seemed to. Both are now reported as failures, with tests to keep them that way. **A prover is software too, and it needs the same skepticism as the code it checks.**

### Checking the solver's answer

Z3 is widely used and well tested, but it is a large program, and a bug in it could produce a false "proved." AnTT's answer to this problem is to have a small kernel recheck every proof. The prover's optional certified mode applies the same principle with existing tools. It separates finding a proof from checking one:

- **Z3** answers first, as before. It is good at finding failing inputs.
- **cvc5,** a second, independently developed solver, is given the same question and must write out its proof step by step.
- **Ethos,** a separate and much smaller program, checks each step against cvc5's published proof rules. It also checks that the proof answers the question that was asked, not a different one.

It is like asking one person to write out a full solution and another to mark it. The person marking does not need to trust the person who wrote it. So for a certified result, neither solver has to be trusted. What is trusted instead is Ethos, the proof rules (published by the cvc5 project, as Ethos is) and the prover's own code that screens proofs and runs Ethos. The front ends and the step that builds the question are still trusted, as before.

The mode uses cvc5 because its proof rules cover multiplying two variables, which the order total needs. Version 1.5.0 was the latest release when the mode was built, and Ethos 0.3.0 is the version that release is set up to work with. Fixing both versions keeps the results repeatable.

Here is what it showed on the pricing examples:

- **Every proof was accepted.** The three functions produce five proof questions. The same five arise in each language, and all were certified in both. Three of them are simple, because the code and the contract say the same thing. None of the proofs contains a step taken on trust.
- **One question did most of the work.** Showing that the order total calls the shipping function correctly means multiplying two variables. That proof has 442 steps. The other four have between 5 and 19.
- **It costs about a fifth of a second.** On an Apple M4 Max, checking the Python file went from 0.10 to 0.31 seconds, and the TypeScript file from 0.22 to 0.43 (medians of 20 runs, without the cache). Certified mode never uses the cache, so every run pays this cost.
- **Tampering did not get through.** For the hardest question, tests feed the certified mode 14 altered or substituted inputs, such as a changed constant, a missing step or a valid proof of a different question. None was accepted.
- **The seeded bugs are still caught,** with the same failing inputs, and none is marked as certified.

One behavior matters to anyone using these tools. **Ethos checks steps against whatever rules it is given, and a proof file may load extra ones.** This is documented, not a defect. But it means that a file bringing its own made-up rule can "prove" anything, and a test confirms it. So the prover screens each file first and refuses anything beyond the few commands a proof needs.

This is still not AnTT. It checks solver proofs of generated formulas. It has no proof language of its own, and people cannot write proofs in it.

### Why a solver, and not an AnTT-style kernel?

An AnTT-style checker for Python and TypeScript could be built. Using Z3 was a choice, not a limit of either language. The two tools also do different jobs:

- **Z3 looks for the answer.** You write the contract. It either finds a failing input, reports that none exists, or gives up.
- **A kernel checks an answer.** A person, an agent or another tool must first produce a complete proof for it to check.

So a kernel would not replace Z3 on its own. Something would still have to find the proofs. The design notes written at the time give two reasons for the choice:

1. **A home-made kernel is a risk in itself.** It is hard to get right, and it would also have needed a type theory and tools to build proofs in it. AnTT shows the scale: its main kernel is about 17,000 lines of code, within a system of about 500,000. Its developers record several ways they found, and fixed, to make that kernel accept a proof of a false statement.
2. **Z3 was the practical option.** It was already installed for the Rust proofs. These contracts are mostly arithmetic and conditions, which solvers often handle without help.

Looking back, there is a third: a kernel would not have closed the biggest gap. The step that turns Python or TypeScript into logic would still be trusted. Neither language has an official formal definition that a proof tool could use to check that step.

None of this makes Z3 safer than AnTT's kernel. Z3 is a large program too, AnTT's documentation notes that every comparable system has had such bugs, and AnTT ships a second kernel for rechecking. The point is only that a new kernel written for this project would not have been the smaller risk.

Using AnTT itself is possible in principle, because it is designed to be embedded in other tools. But it is a research preview whose authors advise against production use, and it would need a translator from these contracts into its language. That becomes worth the effort for loops, recursion and data structures, where automatic solvers more often need human guidance.

### Where it stops

- **It covers a small subset:** integers, booleans and pure functions within one file. Loops, recursion, strings, collections, classes and imports (other than the contract decorators) are rejected with an error code, never reported as proved. In TypeScript it accepts "bigint" but not the ordinary "number" type.
- **It trusts more than Rattle does.** Like Rattle, it trusts its front ends and its cache. Both also trust how a contract is read. The difference is the proof itself. In Rattle, AnTT rechecks generated proofs. Here, nothing rechecks the step that turns code into a question, and the answer "no such input exists" is backed by a checked proof only in certified mode. Even then, the checker has not itself been proven correct. Nothing is proved about the Python or JavaScript runtime.
- **A proof of a caller assumes the called function's contract.** It only counts if that function is proved too. In the same way, a precondition that no input can satisfy makes any promise provable.
- **A failing input can be a false alarm.** If a called function's contract is too weak, a correct caller can be reported as failing. The fix is a stronger contract or an explicit unfold.

I would use it today for small decision functions such as prices, limits, eligibility and permission rules, moved out of the surrounding code and proved on their own. Everything around them still needs tests.

## 9. How this compares with PDD Kit

PDD Kit, the GitHub Next and Microsoft Research prototype mentioned earlier, is the closest published relative of ProofLab. It also combines both kinds of evidence. In its published walkthrough, Verus proves the code meets its specification, and what it calls empirical verification covers what a proof cannot reach. An open-source release followed in December 2026.

**What ProofLab shares with it.** Decision cards came directly from PDD Kit. Three other practices in this paper closely follow its published workflow, and it deserves the credit:

- **Two-sided specifications.** Its login example settles on "both ways": only the right password gets a token, and the right password always does.
- **Pull requests as receipts.** Each requirement is marked as formally verified or empirically checked, and every trusted piece is listed with its test. The four receipt labels in section 10 match the ones in PDD Kit's report.
- **Testing the specification.** PDD Kit plants one bug per contract clause in a copy of the code, and Verus must reject each one. ProofLab mostly works from the other side, changing the specification and confirming that verification fails.

**Where PDD Kit goes further.** Its open-source release supports more languages, including TypeScript, Go, C and C#, through other proof tools. I have not compared my prover with its TypeScript support. Its empirical layer is described as including checks that drive the running application: terminal automation, browser agents, and computer-use agents for anything a browser cannot drive. ProofLab has none of these. Its modules have no user interface, so my results say nothing about how well such checks find defects. If your product has a screen, add this kind of check. PDD Kit also has two reviewer agents challenge the formal specification before it comes back to the team, a step ProofLab did not run.

**Where ProofLab adds something.** It measures which layer catches which seeded defect, and I did not find a comparable measurement on PDD Kit's project page. Both projects can check a TLA+ model and compare it with the code, but in opposite directions. PDD Kit records traces from the real code and replays them into the model. ProofLab takes paths from the model and replays them against the code.

**Where I would be more cautious.** PDD Kit removes tests that only re-check what is already proved, and keeps those that guard the trusted boundary. That is reasonable while the proof runs in CI on every change, as PDD Kit intends. ProofLab pruned tests the same way, and one of the removed tests checks exactly the value that defect P1 breaks. With the proof left out of the run, nothing else in the suite caught it. My advice is to prune only when the proof is a required check, and to keep a few cheap boundary examples even then.

## 10. An operating model for teams

Verifying everything formally is neither affordable nor useful. What scales is matching the effort to the cost of being wrong.

![Figure 9](figures/linkedin/f9.png)
*Figure 9. An operating model: people set intent, each tier keeps the checks below it, and proof effort rises with risk.*

**Tier 1, most code.** Types, linting, end-to-end tests and property-based tests, plus maintainability sensors.

**Tier 2, costly mistakes: billing, permissions, parsers, migrations.** Add differential tests against an independent oracle, mutation testing, and contracts proved on the pure core.

**Tier 3, critical state: ledgers, consensus, authentication protocols.** Add a model of the design, replay or conformance testing against the code, fault-injecting simulation, and a written threat model.

Four rules hold at every tier. The first and third, and the advice below on observe-only gates, are also practices the Claude Code team describes.

- **Authors do not grade themselves.** Review rules and gates live on the base branch, where the change under review cannot edit them. ProofLab's demo CI does not enforce this yet, because its gate scripts run from the pull request's own copy. I would also add an evaluator agent that is separate from the generator.
- **Specifications are two-sided.** State what must happen as well as what must not.
- **Retries are bounded.** After a few failed attempts, an agent stops and asks a person, rather than weakening the check.
- **Every change carries a receipt.** Each requirement is marked Proven, Tested, Trusted or Not applicable.

That last rule changes the reviewer's job. Instead of reading thousands of generated lines, they review the intent, the contracts and any new entry in the "Trusted" column.

### A practical way to start

1. Pick one module where a bug would cost real money or access.
2. Write its ambiguous decisions down and have the owner approve them.
3. Seed ten realistic bugs and see what your current tests catch.
4. Fix the cheap gaps with ordinary tests first.
5. Add a proof or a model where the remaining risk justifies it.
6. Run new gates in observe-only mode until you trust their verdicts.

## 11. Limitations

- ProofLab is a demonstration, not a production service. Its defects are synthetic and were chosen for this demonstration.
- The TLA+ model is small and bounded, and replay covers paths of up to four steps.
- Text parsing is trusted and tested, not proved. The clock value, Verus, Z3 and the Rust compiler are trusted, and ProofLab has no tests of its own for them.
- The simulation does not check that a revocation survives a failed write, as section 6 explains.
- The benchmark did not include a separate evaluator agent, so it cannot say how many of the 12 defects one would have caught.
- The mutation tool for Rust code generated nothing for the Verus-annotated pricing file, so that module's mutation coverage comes only from the specification mutations and seeded defects.
- The Python and TypeScript prover is a prototype for a small, pure subset of each language. It trusts its own front ends and its encoder. By default it also trusts Z3 and its cache. Certified mode trusts Ethos, its rules and the code that runs it instead. It has been measured only on the small pricing examples, on one Mac.
- I have not built or run Rattle. Everything here about it comes from its own documentation at the released commit.

## 12. Conclusion

As agents write more of our software, reading every line stops being a realistic form of assurance. Evidence has to take its place, and evidence is only as good as our understanding of what it covers.

Tests keep us honest about reality. Proofs keep us honest about the cases we did not think to try. A written trust boundary keeps us honest about everything else. And the first link in the chain, deciding what the software should do, remains ours.

When you next see a green check, ask what it proved. If nobody can say, that is the place to start.

**How do you decide which agent-written code deserves more than tests? I would like to hear what is working in your team.**

## Sources

- ProofLab code, proofs and recorded results: https://github.com/cwijayasundara/formal_verifications_research_v1.0
- Python and TypeScript contract prover: https://github.com/cwijayasundara/formal_verifications_research_v1.0/tree/main/prover
- rig, my harness for coding agents, including the review experiment: https://github.com/cwijayasundara/rig_v1
- Anthropic, Rattle, including its threat model and the zlib, ray tracer and x86 model documentation: https://github.com/anthropics/rattle
- Anthropic, How the Claude Code team thinks about verification: https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/
- Anthropic, Our PRs doubled every 45 days. Here's how code review kept up: https://claude.dev/blog/our-prs-doubled-every-45-days/
- GitHub Next and Microsoft Research, PDD Kit: https://githubnext.com/projects/pdd-kit/
- PDD Kit open-source release: https://github.com/githubnext/pdd-kit
- Birgitta Böckeler, Maintainability sensors for coding agents: https://martinfowler.com/articles/sensors-for-coding-agents.html
- Verus: https://github.com/verus-lang/verus
- Z3: https://github.com/Z3Prover/z3
- cvc5: https://github.com/cvc5/cvc5
- Ethos: https://github.com/cvc5/ethos
- TLA+: https://github.com/tlaplus/tlaplus

*Disclosure: ProofLab was implemented with an AI coding agent (pi, running a DeepSeek model) under my direction. Claude wrote the two prover fixes and the certified mode described in section 8. This paper and its figures were drafted with Claude, then fact-checked by a separate Claude model against the code and the sources above. Rattle and Claude are both made by Anthropic.*
