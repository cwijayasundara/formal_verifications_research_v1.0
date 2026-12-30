---
description: Prove or model-check the approved specification, run the trust gate, and record evidence
argument-hint: <name>
arguments: name
---

Prove or model-check the approved specification for `$name`, then record reproducible evidence. You never weaken a contract, add `assume`/`admit`/`sorry`/`external_body`, or claim a proof that did not run. Read `verification/$name/SPEC.md` and `INTENT_ARTIFACT.md` first; if the spec is unapproved, stop and point to `/formal-verification:formalize-spec $name`.

**Precondition:** the plan must be `approved` (`plan.py --dir "verification/$name" validate` prints `state: "approved"`). `capture_evidence.py` tracks `PLAN.json`, so evidence captured before a plan edit is stale and the verdict is **NOT PROVEN** until it is re-run.

## 1 — Implement and verify

Follow the approved contracts/model and SPOTs. If the permission setup denies source edits, or the change touches production source, write a proposed patch under `verification/$name/patches/` and ask the person to review/apply it; never silently edit protected source. Keep the verified source and the shipped source the same bytes (if you use a separate proof file, the trust gate's verified-source hash must cover what ships; prefer in-place contracts where the toolchain supports it).

Run the verifier or model checker:

- Rust deductive: `cargo verus verify` (or the project's pinned Verus command).
- **Python and TypeScript:** run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/prove.py" --root "<workspace>" --name "$name" --tests "<test command>"`. It writes the proof, worked-example, mutation, trust, oracle and `requirements.json` evidence itself, so skip steps 2-4 for these files. If a verifier is missing, show the person the output of `fetch_provers.py --root "<workspace>"` and wait for a yes before `--yes`. Read "Python and TypeScript with `prove.py`" in `${CLAUDE_PLUGIN_ROOT}/references/toolchains.md` first.
- Protocols/state machines: TLC (`tla2tools.jar`), with an `INVARIANT` or `PROPERTY` in the `.cfg`.
- Trace replay: run the replay harness that checks the model's traces against the implementation. It counts as formal evidence only beside a passing model check.
- Kani, Pulse, Apalache, Quint, and Dafny or Lean run directly: useful to find bugs, but the plugin cannot read their output, so they give no evidence. Tell the person before you rely on one.

Loop on failures for at most **3 rounds**. On persistent failure, stop and escalate to the person with the exact command, output, and your hypothesis; do not patch a symptom or weaken the specification. A proof failure may reveal a code bug or a spec bug; spec bugs return to `/formal-verification:formalize-spec $name` and a human.

## 2 — Capture formal evidence

Record every real command with `capture_evidence.py` (counts come from the tool's own output, never typed by the model):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/capture_evidence.py" \
  --root "<workspace>" --kind proof \
  --out "verification/$name/evidence/proof.json" \
  --track "<verified source file>" -- <verifier command...>
```

Give the installed tool itself after `--`, not a shell or script around it: the counts are read from its output, and a command the plugin cannot read is **NOT PROVEN** (`${CLAUDE_PLUGIN_ROOT}/references/verdict-rules.md`, "Which tools count").

Use `--kind model_check` for TLC/model-checker output and `--kind trace_replay` for replay output, writing `evidence/model_check.json` and `evidence/trace_replay.json`. If a verifier writes its own JSON summary, keep it beside the evidence and copy only values the tool reported. For a model check, capture the output showing invariant violations (if any); for replay, divergences (if any).

## 3 — Trust gate (explicit trusted base)

Write `verification/$name/trust-config.json` using `${CLAUDE_PLUGIN_ROOT}/references/templates.md`: `verified_sources` (paths whose bytes were checked, with current sha256), `scan_files` (verified/proof/spot files to scan for escapes), `trusted_roots` (where `// TRUSTED:` comments live), and optional `escape_patterns`. Every `// TRUSTED:` comment in the target needs a non-empty justification (at least 20 characters) and the next line(s) need `// TRUSTED-TEST: <test file>::<test fn>` pointing to an existing empirical test.

Only after the verifier succeeds, record the hashes and run the gate:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/trust_gate.py" --root "<workspace>" --config "verification/$name/trust-config.json" --update-hashes
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/trust_gate.py" --root "<workspace>" --config "verification/$name/trust-config.json" --out "verification/$name/evidence/trust.json"
```

If the gate fails (escape, missing justification/test, stale hash), fix the real issue; never remove a finding from the JSON or add a test name that does not exist. If a new `// TRUSTED:` assumption is needed, ask a human to approve it explicitly.

## 4 — Record requirements and evidence map

Write `verification/$name/evidence/requirements.json` from the approved spec landscape: `[{id, module, statement, critical, status, evidence, notes}]`, where `status` is exactly `proven`, `tested`, `trusted`, or `not_applicable`. A requirement is `proven` only when a passing formal command covers it; `tested` for empirical oracles only; `trusted` for an explicit trusted boundary with an empirical test. Keep every human approval in `SPEC.md`/`INTENT_ARTIFACT.md`; never invent approval.

## 5 — Compute the receipt

The verdict is computed only by `proof_pack.py`, not by you. Run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/proof_pack.py" --root "<workspace>" --name "$name"
```

Read the verdict and reasons. Do not hand-edit `VERDICT.json`, `VERIFICATION.md`, or `REPORT.html`. Then generate the receipt:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receipt.py" --root "<workspace>" --name "$name"
```

## 6 — Finish

End with three lines:

- **Evidence:** files captured and whether the command passed.
- **Current verdict:** from `VERDICT.json` (or why no verdict could be computed).
- **Next command:** `/formal-verification:formalize-verify $name` (independent re-check from clean).
