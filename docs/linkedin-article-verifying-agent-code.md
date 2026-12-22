# Verifying Coding-Agent Output at Scale: What Tests Catch, What Proofs Catch, and What Neither Can

**A white paper by Chaminda Wijayasundara · December 2026**

![Cover](figures/linkedin/cover.png)

Coding agents have made code cheap. They have not made it trustworthy. This paper looks at how to close that gap by combining empirical verification (running the code) with formal verification (proving properties of it). It draws on a reference harness I built and measured, ProofLab, and on a close reading of Rattle, the verified systems language Anthropic released as a research preview on 17 December 2026.

## Summary

- **Tests and proofs answer different questions.** A test says the code worked on the inputs you tried. A proof says it meets its specification on every input the specification allows. Neither tells you the specification is right.
- **In my benchmark, layering helped.** Of 12 seeded defects, the ordinary tests caught 8. The formal layer (proofs for pricing, tests replayed from a checked model for auth) also caught 8. Together they caught all 12.
- **The reason matters more than the score.** When I went back over the four defects my empirical suite missed, three could have been caught by a short example test. Only one was a case few people would think to try. In this benchmark, the formal layer mostly exposed weak tests rather than going beyond strong ones.
- **Rattle shows how far proof can reach.** Its theorems extend from contracts down to the bytes of an x86 executable. It also publishes a frank list of what it still trusts, and that list is the part most teams can use today.
- **My recommendation:** run empirical checks everywhere, use proofs where a mistake is expensive, write down everything you trust without proof, and keep people in charge of intent.

## 1. The bottleneck has moved from writing to trusting

Anthropic's Claude Code team reports that about 90% of its code is now written and reviewed by Claude. A second Anthropic post reports that from June to October 2026, across the Claude Code CLI and the Claude web, desktop and mobile apps, more than seven times as many changes landed while the revert rate fell by about two-thirds. Few teams work at that level, but the direction is familiar: agents produce changes faster than people can read them.

Our usual safeguards assume a human author who can explain their choices. When one agent writes both the code and its tests, both can carry the same misunderstanding, and the build still goes green.

Asking the agent to "formally verify" its work does not fix this by itself. PDD Kit, a project from GitHub Next and Microsoft Research, uses the term **vibe verification** for proofs that pass while saying little. Its example is a login rule: "you only get a token with the right password." A login that rejects everyone satisfies that rule perfectly.

So the useful question about any green check is: *what exactly did this establish, and what did it assume?*

## 2. Every green check covers one link in a chain

Between what a person wants and what a processor does, there are several translations. Each one can go wrong, and each kind of check covers only some of them.

![Figure 1](figures/linkedin/f1.png)
*Figure 1. The chain from intent to hardware. A proof about source code says nothing about the links on either side of it.*

Three consequences follow:

1. **The first link has no automatic check.** No solver can tell you that free shipping should start at exactly $50.00 rather than just above it. A person has to decide.
2. **A model is not the code.** Proving a protocol design correct leaves open whether the implementation follows it.
3. **Every proof rests on a trusted base:** the solver, the compiler, the libraries, the hardware. You can shrink that base and test it, but you cannot remove it.

## 3. Sampling versus proving

Take a simple rule: shipping is free when the discounted total is $50.00 or more. An agent writes "greater than" where it should have written "greater than or equal to." The code is now wrong for exactly one value.

![Figure 2](figures/linkedin/f2.png)
*Figure 2. Random tests almost never land on the one wrong value. A proof has to account for all of them. (Illustrative.)*

**Empirical methods** run the code. Example tests, property-based tests, differential tests against an older version, fuzzing and simulation all belong here. They exercise the real system, including the parts nobody has modelled. Their limit is coverage: they only see the cases they reach.

**Formal methods** reason about the code or a model of it. The two used in this paper are:

- **Deductive verification** (Verus, Dafny, Rattle): you attach a contract to a function, and a tool proves the body meets it for all permitted inputs.
- **Model checking** (TLA+): you describe a system as states and transitions, and a tool explores every reachable state of a bounded model.

Their limit is scope. They cover what you specified, under the assumptions you made.

## 4. ProofLab: a small harness that uses both

I wanted evidence rather than opinion, so I built a reference implementation. ProofLab has two deliberately different modules. **Pricing** is pure arithmetic: a coupon, a shipping fee and an order total. **Auth** is a state machine: a token is issued, activated, refreshed, and eventually revoked or expired.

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

The "ensures" clause is the promise. Verus turns the promise and the function body into a logical formula and asks a solver, Z3, whether any input could break it.

![Figure 4](figures/linkedin/f4.png)
*Figure 4. How a contract becomes a proof. The solver searches for a violation. If none can exist, the contract holds for every valid input.*

The coupon function accepts subtotals up to $1 billion and any whole percentage from 0 to 100. That is about ten trillion combinations, covered by one proof.

### Auth: a model, and a way to tie it to the code

For auth I wrote a TLA+ model and had the TLC model checker explore it completely: 49 distinct states, with no violation of rules such as "once revoked or expired, a token never becomes live again" and "a token's role never changes."

That result is about the model. To connect it to the Rust code, a script extracts every path of up to four steps from the model's state graph and replays each one against the real implementation, comparing state, expiry and role after every step. That gives 95 traces and 332 steps, with no divergence.

![Figure 5](figures/linkedin/f5.png)
*Figure 5. Trace replay turns a checked design into tests for the code. Its blind spot: it replays only moves the model allows, so it never checks that forbidden moves are refused.*

### Checking the checks

A verifier that never fails is not evidence. So ProofLab also attacks its own specifications. It makes nine deliberate changes to the contracts and the model, such as flipping a comparison or letting a revoked token be refreshed, and confirms that verification fails each time. All nine were rejected.

A separate gate fails the build if anyone adds a proof shortcut such as "assume," changes verified source without re-verifying it, or adds a trusted function without a written reason and a test.

## 5. What the benchmark showed

I seeded 12 single-edit defects, six per module. Each one was run against the empirical suite (the property, differential, auth and trusted-boundary tests) and against its module's formal check: Verus proofs for pricing, trace replay for auth. Trace replay is itself a test, but one generated from the checked model.

![Figure 6](figures/linkedin/f6.png)
*Figure 6. Which layer caught which defect. Each layer caught eight, but not the same eight.*

The headline is 8 of 12 with tests alone and 12 of 12 with both. It would be easy to stop there and call it a win for formal methods. While preparing this paper I examined each miss, and the fuller story is more useful.

**Why did the empirical suite miss four?**

- **P1, exclusive cutoff.** Random sampling did not hit $50.00. My differential test did include $50.00, but the "legacy" version it compares against calls the same shipping function, so both sides were wrong together. An earlier example test checked exactly this value. I had removed it because the proof made it redundant, and the benchmark's empirical suite never included that test file.
- **A1, revoking an unactivated token is refused.** No test in the suite tried it.
- **A6, refresh silently grants admin.** A test did check that the role survives a refresh, but it used an admin token, so becoming admin changed nothing.
- **P4, the discount is skipped at one value near the maximum.** One subtotal in a hundred billion is wrong. This is the case where proof earns its keep.

The first three are weak-test gaps that a short example test would close; only P4 is the case where proof earns its keep.

**Why did the formal layer miss four?**

- **A2, A3 and A4** are errors in the function that decides whether a token is usable. Trace replay never calls that function.
- **A5** lets an unactivated token become active through refresh. The model forbids that move, so replay never attempts it.

Ordinary unit tests caught all four.

I take three lessons from this:

1. **Agreement is only evidence when the checks are independent.** Two versions that share code also share bugs.
2. **Be careful about deleting tests a proof makes redundant.** The proof covers the current code, but the test still guards the day the proof is not run.
3. **A model is a good source of tests.** It listed "revoke an issued token" as a legal move, and replaying it showed that no test covered that move.

This is a small, synthetic benchmark that I designed myself. It shows how the layers complement each other. It does not predict detection rates on your codebase.

## 6. Extending beyond Rust

Most agent-written code is not Rust, so I explored how far the same ideas travel.

- **A small contract prover for Python and TypeScript.** It translates a restricted, pure subset of both languages into one shared representation and asks Z3 to check the contracts. It proves all three pricing functions in each language. Given the exclusive-cutoff bug, it answers with the exact failing input: total = 5000. It supports only integers and booleans, with no loops, strings or collections, and it rejects anything else instead of guessing.
- **Deterministic simulation.** The auth service runs under a seeded scheduler that injects failed writes and crashes. The same seed gives identical results in Rust, Python and TypeScript, so any failure can be replayed exactly. Across 200 seeds and 705 injected write failures, no invariant broke.
- **Maintainability sensors.** Following Birgitta Böckeler's work at Thoughtworks, simple checks on complexity and module boundaries return instructions an agent can act on, not just an error.

## 7. Rattle: how far can proof go?

ProofLab's proofs stop at source code. They trust the Rust compiler to translate it faithfully. Rattle asks what happens if you keep going.

Rattle is a Rust-like language in which functions carry contracts written in AnTT, a new proof assistant. Its compiler lowers source code to an intermediate form called MIR. Contracts are proved about the MIR, and a verified backend carries those guarantees down to an x86-64 Linux executable.

![Figure 7](figures/linkedin/f7.png)
*Figure 7. Rattle's chain of assurance. The middle is proved. Both ends are trusted or tested, and the project says so.*

The demonstrations are striking:

- **A verified zlib.** Three implementations meet one specification, a reference decoder of about 500 lines. It decompresses whole files about 1.5 times as fast as libdeflate, the fastest unverified library in the project's preliminary benchmark. Even its hand-written AVX-512 assembly is proved.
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

1. **Verify the check, not the search.** In Rattle's compressor, the planner that looks for good matches has no correctness contract at all. A later step confirms each match before emitting it. A bad plan can make the output larger, but never wrong. The same pattern suits agents: let them be creative, and put the guarantee on a small checker.
2. **Make contracts the unit of review.** All three zlib implementations meet the same contracts, so they can be swapped without re-reviewing the code that calls them. If agents rewrite code constantly, stable contracts give people something stable to read.
3. **Publish a threat model with every proof.** State what is proved, what is trusted, and which holes are known. I adapted this structure for my own prover, with attribution.

## 8. How this compares with PDD Kit

PDD Kit, the GitHub Next and Microsoft Research prototype mentioned earlier, is the closest published relative of ProofLab. It also combines both kinds of evidence. In its published walkthrough, Verus proves the code meets its specification, and what it calls empirical verification covers what a proof cannot reach.

**What ProofLab shares with it.** Decision cards came directly from PDD Kit. Three other practices in this paper closely follow its published workflow, and it deserves the credit:

- **Two-sided specifications.** Its login example settles on "both ways": only the right password gets a token, and the right password always does.
- **Pull requests as receipts.** Each requirement is marked as formally verified or empirically checked, and every trusted piece is listed with its test.
- **Testing the specification.** PDD Kit plants one bug per contract clause in a copy of the code, and Verus must reject each one. ProofLab mostly works from the other side, changing the specification and confirming that verification fails.

**Where PDD Kit goes further.** Its empirical layer is described as including checks that drive the running application: terminal automation, browser agents, and computer-use agents for anything a browser cannot drive. ProofLab has none of these. Its modules have no user interface, so my results say nothing about how well such checks find defects. If your product has a screen, add this kind of check. PDD Kit also has two reviewer agents challenge the formal specification before it comes back to the team, a step ProofLab did not run.

**Where ProofLab adds something.** It checks a design with TLA+ and replays the model against the code. It also measures which layer catches which seeded defect. I did not find a comparable measurement on PDD Kit's project page.

**Where I would be more cautious.** PDD Kit removes tests that only re-check what is already proved, and keeps those that guard the trusted boundary. That is reasonable while the proof runs in CI on every change, as PDD Kit intends. ProofLab pruned tests the same way, and one of the removed tests checks exactly the value that defect P1 breaks. With the proof left out of the run, nothing else in the suite caught it. My advice is to prune only when the proof is a required check, and to keep a few cheap boundary examples even then.

## 9. An operating model for teams

Verifying everything formally is neither affordable nor useful. What scales is matching the effort to the cost of being wrong.

![Figure 8](figures/linkedin/f8.png)
*Figure 8. An operating model: people set intent, checks run cheapest first, and proof effort rises with risk.*

**Tier 1, most code.** Types, linting, end-to-end tests and property-based tests, plus maintainability sensors.

**Tier 2, costly mistakes: billing, permissions, parsers, migrations.** Add differential tests against an independent oracle, mutation testing, and contracts proved on the pure core.

**Tier 3, critical state: ledgers, consensus, authentication protocols.** Add a model of the design, replay or conformance testing against the code, fault-injecting simulation, and a written threat model.

Four rules hold at every tier:

- **Authors do not grade themselves.** Review rules and gates live on the base branch, where the change under review cannot edit them.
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

## 10. Limitations

- ProofLab is a demonstration, not a production service. Its defects are synthetic, and I chose them.
- The TLA+ model is small and bounded, and replay covers paths of up to four steps.
- Text parsing and the clock are trusted and tested, not proved. So are Verus, Z3 and the Rust compiler.
- The mutation tool for Rust code generated nothing for the Verus-annotated pricing file, so that module's mutation coverage comes only from the specification mutations and seeded defects.
- I have not built or run Rattle. Everything here about it comes from its own documentation at the released commit.

## 11. Conclusion

As agents write more of our software, reading every line stops being a realistic form of assurance. Evidence has to take its place, and evidence is only as good as our understanding of what it covers.

Tests keep us honest about reality. Proofs keep us honest about the cases we did not think to try. A written trust boundary keeps us honest about everything else. And the first link in the chain, deciding what the software should do, remains ours.

When you next see a green check, ask what it proved. If nobody can say, that is the place to start.

**How do you decide which agent-written code deserves more than tests? I would like to hear what is working in your team.**

## Sources

- ProofLab code, proofs and recorded results: https://github.com/cwijayasundara/formal_verifications_research_v1.0
- Anthropic, Rattle, including its threat model and the zlib, ray tracer and x86 model documentation: https://github.com/anthropics/rattle
- Anthropic, How the Claude Code team thinks about verification: https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/
- Anthropic, Our PRs doubled every 45 days: https://claude.dev/blog/our-prs-doubled-every-45-days/
- GitHub Next and Microsoft Research, PDD Kit: https://githubnext.com/projects/pdd-kit/
- Birgitta Böckeler, Maintainability sensors for coding agents: https://martinfowler.com/articles/sensors-for-coding-agents.html
- Verus: https://github.com/verus-lang/verus
- TLA+: https://github.com/tlaplus/tlaplus

*Disclosure: ProofLab was implemented with an AI coding agent (pi, running a DeepSeek model) under my direction. This paper was drafted with Claude and fact-checked by a separate Claude model against the sources above. Rattle and Claude are both made by Anthropic. The figures are original.*
