#!/usr/bin/env python3
"""Compute PROVEN / PARTLY PROVEN / NOT PROVEN from current verification evidence."""
from __future__ import annotations

import argparse
import html
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import md_table, read_json, sha256_file, write_json  # noqa: E402
import plan as plan_mod  # noqa: E402
from runners import RUNNERS, TEST_RUNNERS, recognise  # noqa: E402

OLDER = "captured by an older version; run it again"
TOOLS = {"proof": {t for t, kinds in RUNNERS.items() if "proof" in kinds}, "model_check": {"tlc"},
         "trace_replay": TEST_RUNNERS, "oracles": TEST_RUNNERS}        # evidence kind -> the tools that can give it
VALID_STATUS = {"proven", "tested", "trusted", "not_applicable"}


def normalize_status(value: str) -> str:
    return str(value or "").strip().lower().replace(" ", "_").replace("-", "_")


def check_tool(kind: str, data: dict) -> list[str]:
    """Evidence counts only when a known tool ran and reported that something passed."""
    command, functions = data.get("command"), data.get("functions")
    if "tool" in data:
        tool, counts, problem = data["tool"], data.get("counts"), data.get("problem")
    elif kind.startswith("proof.") and command and command[0] == "prove.py" and isinstance(functions, list):
        tool, passed = "prove", sum(f.get("status") in ("proved", "confirmed") for f in functions)         # it reads its verifiers itself
        counts, problem = {"passed": passed}, "" if passed else "no function was proved"
    else:
        return [f"{kind} evidence was {OLDER}"]
    if tool is None:
        return [f"{kind} evidence: {problem or recognise(command, '', 0)['problem']}"]
    if str(tool) not in TOOLS[kind.split(".")[0]]:
        return [f"{kind} evidence: {tool} cannot give {kind} evidence; use {' or '.join(sorted(TOOLS[kind.split('.')[0]]))}"]
    counts = counts if isinstance(counts, dict) else {}
    if counts.get("failed"):
        return [f"{kind} evidence: {tool} reported {counts['failed']} failed"]
    return [f"{kind} evidence: {problem or 'nothing passed'}"] if problem or not counts.get("passed") else []


def check_formal_file(kind: str, data: dict | None) -> list[str]:
    if not isinstance(data, dict):
        return [f"{kind} evidence missing"]
    problems = check_tool(kind, data)
    if data.get("exit_code", 1) != 0:
        problems.append(f"{kind} command exited {data.get('exit_code')}")
    if kind.split(".")[0] == "proof" and data.get("errors", 0) not in (0, None):
        problems.append(f"proof reported {data.get('errors')} errors")
    if kind == "model_check" and data.get("violations", 0) not in (0, None):
        problems.append(f"model check reported {data.get('violations')} violations")
    if kind == "trace_replay" and data.get("divergences", 0) not in (0, None):
        problems.append(f"trace replay reported {data.get('divergences')} divergences")
    return problems


def passing_evidence(formal_files: dict) -> list[str]:
    """The formal evidence that counts. Trace replay ties the code to a model, so it counts only beside a model check that passed."""
    passing = [k for k, data in formal_files.items() if isinstance(data, dict) and not check_formal_file(k, data)]
    return passing if "model_check" in passing else [k for k in passing if k != "trace_replay"]


def unbound_examples(plan: dict | None) -> list[str]:
    """Decisions behind a Python or TypeScript entrypoint whose worked examples never reach the code."""
    out = set()
    decisions = {d.get("id"): d for d in (plan or {}).get("decisions") or [] if isinstance(d, dict)}
    for r in (plan or {}).get("requirements") or []:
        if str((r.get("entrypoint") or {}).get("file")).endswith((".py", ".ts", ".tsx")):
            out |= {i for i in r.get("decisions") or [] if i in decisions and not decisions[i].get("binding")}
    return sorted(out)


def compute_evidence(verification_dir: pathlib.Path, root: pathlib.Path, base: str | None = None,
                     pr: dict | None = None, require_identity: bool = False) -> dict:
    evidence = verification_dir / "evidence"
    requirements = read_json(evidence / "requirements.json", [])
    failures: list[str] = []
    partial: list[str] = []

    if not isinstance(requirements, list) or not requirements:
        failures.append("requirements evidence missing or empty")

    proof = read_json(evidence / "proof.json")
    model = read_json(evidence / "model_check.json")
    replay = read_json(evidence / "trace_replay.json")
    formal_files = {"proof": proof, "model_check": model, "trace_replay": replay}
    for path in sorted(evidence.glob("proof.*.json")):          # one per language, written by prove.py
        formal_files[path.stem] = read_json(path)
    formal_present = [k for k, v in formal_files.items() if isinstance(v, dict)]
    passing_formal = passing_evidence(formal_files)
    if not formal_present:
        failures.append("no formal evidence (proof.json, model_check.json, or trace_replay.json)")
    for kind in formal_present:
        failures.extend(check_formal_file(kind, formal_files[kind]))
    if formal_present and not passing_formal and isinstance(replay, dict):
        failures.append("trace replay counts only beside a passing model check; run the model check too")

    # Freshness: any recorded source hash must still match the working tree.
    checked_hashes: dict[str, str] = {}
    for kind in formal_present:
        for rel, recorded in (formal_files[kind].get("source_hashes") or {}).items():
            target = root / rel
            if not target.exists():
                failures.append(f"stale evidence: tracked source missing {rel}")
                continue
            current = sha256_file(target)
            checked_hashes[rel] = current
            if current != recorded:
                failures.append(f"stale evidence: {rel} changed after {kind} evidence was captured")

    trust = read_json(evidence / "trust.json")
    trust_summary = {}
    if not isinstance(trust, dict):
        failures.append("trust gate evidence missing (evidence/trust.json)")
    else:
        trust_ok = bool(trust.get("ok"))
        escapes = trust.get("escapes") or []
        findings = trust.get("findings") or []
        boundaries = trust.get("trusted_boundaries") or []
        untested = [b for b in boundaries if not b.get("test_exists")]
        if not trust_ok:
            failures.append("trust gate failed" + (f": {findings[0]}" if findings else ""))
        if escapes:
            failures.append(f"proof escapes present: {len(escapes)}")
        if untested:
            failures.append(f"trusted boundaries without passing empirical test: {len(untested)}")
        for entry in trust.get("verified_sources") or []:
            rel = entry.get("path")
            if not rel:
                continue
            target = root / rel
            if not target.exists():
                failures.append(f"stale trust evidence: verified source missing {rel}")
                continue
            current = sha256_file(target)
            checked_hashes[rel] = current
            if entry.get("current_sha256") and entry["current_sha256"] != current:
                failures.append(f"stale evidence: {rel} changed after trust gate ran")
        trust_summary = {
            "escapes": len(escapes),
            "trusted_boundaries": len(boundaries),
            "findings": len(findings),
        }

    mutation = read_json(evidence / "spec_mutation.json")
    mutation_summary = {}
    if not isinstance(mutation, dict):
        failures.append("spec mutation evidence missing (evidence/spec_mutation.json)")
    else:
        summary = mutation.get("summary", {})
        killed, older = 0, False
        for m in mutation.get("mutants", []):
            by_prove = str(m.get("id")).startswith("PM-")            # written by prove.py, which reads its verifiers itself
            if "tool" in m and str(m["tool"]) not in RUNNERS:
                failures.append(f"spec mutation {m.get('id')}: {m.get('reason') or 'no known tool checked it'}")
            elif "tool" not in m and not by_prove and m.get("status") in ("killed", "survived"):
                older = True
            elif m.get("status") == "killed":
                killed += 1
        if older:
            failures.append(f"spec mutation evidence was {OLDER}")
        survivors = [
            m.get("id") for m in mutation.get("mutants", []) if m.get("status") == "survived"
        ]
        if summary.get("survived", len(survivors)) > 0 or survivors:
            approved = read_json(verification_dir / "approved_equivalents.json", [])
            approved_by_id = {
                a.get("id"): a for a in approved if isinstance(a, dict)
            } if isinstance(approved, list) else {}
            for sid in survivors:
                approval = approved_by_id.get(sid)
                if (
                    approval
                    and str(approval.get("approved_by", "")).strip()
                    and str(approval.get("reviewer_model_family", "")).strip()
                    and str(approval.get("reason", "")).strip()
                ):
                    partial.append(f"spec mutant {sid} accepted by human as equivalent")
                else:
                    failures.append(f"spec mutant survived without human approval: {sid}")
        mutation_summary = {
            "total": summary.get("total", len(mutation.get("mutants", []))),
            "killed": killed,
            "survived": summary.get("survived", len(survivors)),
            "unviable": summary.get("unviable", 0),
        }
        if not mutation_summary["killed"]:
            failures.append("spec mutation killed nothing, so it shows nothing about the contract")

    # Worked examples: the approved answers, run against the code and proved from the contract.
    examples = read_json(evidence / "examples.json")
    if isinstance(examples, dict):
        for row in examples.get("runtime") or []:
            if not row.get("ok"):
                failures.append(f"worked example of {row.get('decision')} fails on the code: {row.get('symbol')}({row.get('args')})")
        for row in examples.get("contract") or []:
            if not row.get("ok"):
                failures.append(f"worked example {row.get('id')} is {row.get('state')} by the verifier")

    # Plan gate: an approved, traced, independently reviewed plan (spec §5).
    plan_summary: dict = {}
    try:
        plan_data = plan_mod.load_plan(verification_dir)
    except plan_mod.PlanError:
        plan_data, plan_findings = None, []
    else:
        plan_findings = plan_mod.validate(plan_data)
    head = None
    if plan_data is not None and plan_data.get("source_commit"):
        head = plan_mod._git_head(root)
    gate = plan_mod.plan_gate(plan_data, plan_findings, requirements if isinstance(requirements, list) else [],
                              [formal_files[k] for k in passing_formal], root, head, base=base, pr=pr,
                              require_identity=require_identity,
                              plan_rel=(verification_dir / "PLAN.json").relative_to(root).as_posix())
    failures.extend(gate["failures"])
    partial.extend(gate["partial"])
    for did in unbound_examples(plan_data):
        partial.append(f"plan: worked examples of {did} have no binding, so they were not checked against the code")
    if any(isinstance(d, dict) and d.get("binding") for d in (plan_data or {}).get("decisions") or []) and not isinstance(examples, dict):
        failures.append("bound worked examples were not run (evidence/examples.json missing); run prove.py")
    plan_summary = gate["summary"]

    # "Tested" needs a captured passing test run on the current source, not a typed status.
    oracles = read_json(evidence / "oracles.json")
    if isinstance(oracles, dict):
        failures.extend(check_tool("oracles", oracles))
    if any(normalize_status(r.get("status")) == "tested" for r in requirements if isinstance(r, dict)) \
            if isinstance(requirements, list) else False:
        if not isinstance(oracles, dict):
            failures.append("a requirement is marked tested but no test run was captured (evidence/oracles.json)")
        else:
            if oracles.get("exit_code", 1) != 0:
                failures.append(f"captured test run exited {oracles.get('exit_code')}")
            for rel, recorded in (oracles.get("source_hashes") or {}).items():
                target = root / rel
                if target.name != "PLAN.json" and (not target.exists() or sha256_file(target) != recorded):
                    failures.append(f"stale evidence: {rel} changed after the tests ran")

    # Requirements grouped by module.
    modules: dict[str, list[dict]] = {}
    for req in requirements if isinstance(requirements, list) else []:
        if not isinstance(req, dict):
            failures.append("invalid requirement entry")
            continue
        module = str(req.get("module", "main"))
        modules.setdefault(module, []).append(req)

    verdicts = []
    for module, reqs in sorted(modules.items()):
        mod_failures = list(failures)
        mod_partial = list(partial)
        for req in reqs:
            rid = req.get("id", "?")
            status = normalize_status(req.get("status"))
            critical = bool(req.get("critical"))
            if status not in VALID_STATUS:
                mod_failures.append(f"{rid}: invalid or missing status '{req.get('status')}'")
                continue
            if status == "proven" and not passing_formal:
                mod_failures.append(f"{rid}: marked proven but no passing formal evidence")
            if critical and status in {"tested", "trusted"}:
                mod_partial.append(f"critical requirement {rid} is {status}, not proven")
        if mod_failures:
            verdict = "NOT PROVEN"
            reasons = mod_failures
        elif mod_partial:
            verdict = "PARTLY PROVEN"
            reasons = mod_partial
        else:
            verdict = "PROVEN"
            reasons = []
        verdicts.append({
            "module": module,
            "verdict": verdict,
            "reasons": reasons,
            "checks": {
                "formal_evidence": passing_formal,
                "trust": trust_summary,
                "spec_mutation": mutation_summary,
                "requirements": len(reqs),
                "critical_requirements": sum(1 for r in reqs if r.get("critical")),
            },
            "requirements": reqs,
            "source_hashes": checked_hashes,
            "plan": plan_summary,
        })

    if not verdicts:
        verdicts = [{
            "module": "main",
            "verdict": "NOT PROVEN",
            "reasons": failures or ["no requirements judged"],
            "checks": {},
            "requirements": [],
            "plan": plan_summary,
        }]

    order = {"NOT PROVEN": 0, "PARTLY PROVEN": 1, "PROVEN": 2}
    overall = min((v["verdict"] for v in verdicts), key=lambda x: order[x])
    tools = [f"{kind}: {data['tool']} ran from {data.get('tool_path') or 'an unrecorded place'}"
             for kind, data in {**formal_files, "oracles": oracles}.items() if isinstance(data, dict) and data.get("tool")]
    return {"overall": overall, "verdicts": verdicts, "tools": tools}


def render_html(name: str, result: dict) -> str:
    def esc(value) -> str:
        return html.escape(str(value))

    cards = []
    for v in result["verdicts"]:
        color = {"PROVEN": "#15803d", "PARTLY PROVEN": "#b45309", "NOT PROVEN": "#b91c1c"}[v["verdict"]]
        bg = {"PROVEN": "#dcfce7", "PARTLY PROVEN": "#fef3c7", "NOT PROVEN": "#fee2e2"}[v["verdict"]]
        reasons = "".join(f"<li>{esc(r)}</li>" for r in v["reasons"]) or "<li>All gates clean.</li>"
        reasons += "".join(f"<li>{esc(t)}</li>" for t in result.get("tools") or [])
        req_rows = "".join(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                esc(r.get("id", "")),
                esc(r.get("statement", "")),
                "critical" if r.get("critical") else "normal",
                esc(r.get("status", "")),
            )
            for r in v["requirements"]
        )
        cards.append(f"""
<section class="card">
  <div class="banner" style="background:{bg};border-color:{color}">
    <span class="badge" style="color:{color}">{esc(v['verdict'])}</span>
    <span class="module">{esc(v['module'])}</span>
  </div>
  <p class="sub">Formal evidence: {esc(', '.join(v['checks'].get('formal_evidence', [])) or 'none')} ·
     Spec mutants killed: {esc(v['checks'].get('spec_mutation', {}).get('killed', '—'))}/{esc(v['checks'].get('spec_mutation', {}).get('total', '—'))} ·
     Escapes: {esc(v['checks'].get('trust', {}).get('escapes', '—'))}</p>
  <ul class="reasons">{reasons}</ul>
  <table>
    <thead><tr><th>Requirement</th><th>Statement</th><th>Priority</th><th>Status</th></tr></thead>
    <tbody>{req_rows or '<tr><td colspan="4">No requirements recorded.</td></tr>'}</tbody>
  </table>
</section>""")
    plan0 = (result["verdicts"][0].get("plan") or {}) if result["verdicts"] else {}
    color = {"PROVEN": "#15803d", "PARTLY PROVEN": "#b45309", "NOT PROVEN": "#b91c1c"}[result["overall"]]
    bg = {"PROVEN": "#dcfce7", "PARTLY PROVEN": "#fef3c7", "NOT PROVEN": "#fee2e2"}[result["overall"]]
    plan_section = (
        f'<section class="card"><h2>Plan</h2><p>State: <strong>{esc(plan0.get("state") or "missing")}</strong>'
        + (f'; approved by {esc(plan0["approver"])} on {esc(plan0["approved_on"])}</p>' if plan0.get("approver") else "</p>")
        + f'<p>Requirements traced: {esc(plan0.get("traced", 0))}/{esc(plan0.get("requirements", 0))} · '
          f'Independent review: {esc(plan0.get("review") or "none")} · '
          f'Open decisions: {esc(", ".join(plan0.get("open_decisions") or []) or "none")}</p></section>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Verification report — {esc(name)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; margin: 0; background: #f8fafc; color: #0f172a; }}
  main {{ max-width: 980px; margin: 0 auto; padding: 32px 24px; }}
  h1 {{ margin: 0 0 4px; font-size: 26px; }}
  .meta {{ color: #475569; font-size: 13px; margin-bottom: 20px; }}
  .overall {{ padding: 18px; border-radius: 12px; border: 1px solid {color}; background: {bg}; margin-bottom: 22px; }}
  .overall strong {{ color: {color}; font-size: 20px; }}
  .card {{ background: white; border: 1px solid #cbd5e1; border-radius: 12px; padding: 18px; margin-bottom: 18px; }}
  .banner {{ display: flex; gap: 12px; align-items: center; border: 1px solid; border-radius: 8px; padding: 10px 14px; }}
  .badge {{ font-weight: 800; }}
  .module {{ font-family: ui-monospace, Menlo, monospace; font-weight: 600; }}
  .sub {{ color: #475569; font-size: 13px; }}
  ul.reasons {{ color: #334155; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 12px; }}
  th, td {{ text-align: left; padding: 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ color: #475569; font-weight: 600; }}
  code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; }}
  footer {{ color: #64748b; font-size: 12px; margin-top: 20px; }}
</style>
</head>
<body>
<main>
{plan_section}
  <h1>Verification report — {esc(name)}</h1>
  <div class="meta">Computed by <code>proof_pack.py</code> from current evidence files. A model's claim is never counted; only recorded evidence and live source hashes are.</div>
  <div class="overall"><strong>Overall: {esc(result['overall'])}</strong><br><span class="sub">Next step: <code>/formal-verification:formalize-verify {esc(name)}</code> to re-run evidence from clean and recompute.</span></div>
  {''.join(cards)}
  <footer>No network calls. Offline report generated by the formal-verification plugin.</footer>
</main>
</body>
</html>
"""


def render_markdown(name: str, result: dict) -> str:
    lines = [
        f"# Verification — {name}",
        "",
        f"**Overall verdict: {result['overall']}**",
        "",
        "Computed by `proof_pack.py` from current evidence files; model claims are not counted.",
        "",
    ]
    for v in result["verdicts"]:
        lines += [
            f"## Module `{v['module']}` — {v['verdict']}",
            "",
            f"- Formal evidence: {', '.join(v['checks'].get('formal_evidence', [])) or 'none'}",
            f"- Spec mutation: {v['checks'].get('spec_mutation', {}).get('killed', '—')}/{v['checks'].get('spec_mutation', {}).get('total', '—')} killed",
            f"- Trust gate: {v['checks'].get('trust', {}).get('escapes', '—')} escapes, {v['checks'].get('trust', {}).get('trusted_boundaries', '—')} trusted boundaries",
            f"- Plan: {v.get('plan', {}).get('state') or 'missing'}"
            + (f", approved by {v['plan']['approver']} on {v['plan']['approved_on']}" if v.get("plan", {}).get("approver") else "")
            + (f", open decisions: {', '.join(v['plan']['open_decisions'])}" if v.get("plan", {}).get("open_decisions") else "")
            + f", independent review: {v.get('plan', {}).get('review') or 'none'}",
            "",
            "### Reasons",
            "",
            *( [f"- {r}" for r in v["reasons"]] or ["- All gates clean."] ),
            *(f"- {t}" for t in result.get("tools") or []),
            "",
            "### Requirements",
            "",
            md_table(
                ["ID", "Statement", "Critical", "Status", "Evidence"],
                [[r.get("id", ""), r.get("statement", ""), "yes" if r.get("critical") else "no", r.get("status", ""), r.get("evidence", "")] for r in v["requirements"]],
            ) if v["requirements"] else "No requirements recorded.",
            "",
        ]
    lines += [
        "## Plan", "",
        f"- State: {result['verdicts'][0].get('plan', {}).get('state') or 'missing'}",
        f"- Requirements traced: {result['verdicts'][0].get('plan', {}).get('traced', 0)}/{result['verdicts'][0].get('plan', {}).get('requirements', 0)}",
        f"- Independent review: {result['verdicts'][0].get('plan', {}).get('review') or 'none'}",
        "",
        "## Next step",
        "",
        f"`/formal-verification:formalize-verify {name}`",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--base", help="git ref to compare with: every changed code file in scope must be planned, "
                                       "and approvers.json is read from this ref")
    parser.add_argument("--pr-reviews", help="JSON from: gh api repos/OWNER/REPO/pulls/N/reviews --paginate")
    parser.add_argument("--pr-head", default="", help="head commit of the pull request")
    parser.add_argument("--pr-author", default="", help="login that opened the pull request")
    parser.add_argument("--require-identity", action="store_true", help="the approver must have approved the pull request")
    parser.add_argument("--fail-under", choices=("PROVEN", "PARTLY"), help="exit 1 below this verdict")
    args = parser.parse_args()
    if args.pr_reviews and not (args.pr_head and args.pr_author):
        parser.error("--pr-reviews needs --pr-head and --pr-author")

    root = pathlib.Path(args.root).resolve()
    verification_dir = root / "verification" / args.name
    verification_dir.mkdir(parents=True, exist_ok=True)
    pr = None
    if args.pr_reviews:
        pr = {"reviews": json.loads(pathlib.Path(args.pr_reviews).read_text()), "head": args.pr_head, "author": args.pr_author}
    result = compute_evidence(verification_dir, root, args.base, pr, args.require_identity)
    result["name"] = args.name
    try:
        plan_data = plan_mod.load_plan(verification_dir)
    except plan_mod.PlanError:
        plan_data = None
    result["plan_sha256"] = plan_mod.plan_hash(plan_data) if plan_data else None
    write_json(verification_dir / "VERDICT.json", result)
    (verification_dir / "VERIFICATION.md").write_text(render_markdown(args.name, result))
    (verification_dir / "REPORT.html").write_text(render_html(args.name, result))
    page = verification_dir / "PLAN.html"
    if plan_data and page.exists():        # its diagrams show the verdict, so keep it current
        page.write_text(plan_mod.render_html(plan_data, verification_dir))
    print(f"overall verdict: {result['overall']}")
    for v in result["verdicts"]:
        print(f"module {v['module']}: {v['verdict']}" + (f" ({'; '.join(v['reasons'])})" if v["reasons"] else ""))
    if args.fail_under == "PROVEN" and result["overall"] != "PROVEN":
        return 1
    if args.fail_under == "PARTLY" and result["overall"] == "NOT PROVEN":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
