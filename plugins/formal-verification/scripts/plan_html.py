"""PLAN.html: one offline, interactive page generated from PLAN.json.

A reader settles decisions, objects, comments and approves in the page, then exports
plan-responses.json for "plan.py apply". The page never writes the plan and makes no
network call: its content security policy allows only the one inline script below.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import textwrap

import plan as core
import plan_inputs
import plan_shape
import plan_steps

NODE_W, LINE_H, GAP_X, GAP_Y = 190, 17, 78, 26
FILLS = {"input": "in", "step": "st", "output": "ou", "external": "ex", "trusted": "tr", "state": "st",
         "start": "in", "end": "ou", "entity": "st", "service": "st", "store": "tr"}


def esc(value) -> str:
    return html.escape(plan_shape.visible(str(value if value is not None else "")), quote=True)


# --- diagrams ---------------------------------------------------------------

def _layers(ids: list, edges: list) -> tuple[dict, set]:
    """Longest-path layer of each node; edges that close a cycle are returned and ignored for layering."""
    out: dict = {i: [] for i in ids}
    for a, b in edges:
        if a != b:
            out[a].append(b)
    state: dict = {}
    back: set = set()
    order: list = []

    def visit(root) -> None:
        stack = [(root, iter(out[root]))]
        state[root] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                order.append(node)
                stack.pop()
            elif state.get(nxt) == 1:
                back.add((node, nxt))
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(out[nxt])))
    for i in ids:
        if i not in state:
            visit(i)
    layer = {i: 0 for i in ids}
    for a in reversed(order):
        for b in out[a]:
            if (a, b) not in back:
                layer[b] = max(layer[b], layer[a] + 1)
    return layer, back


def _wrap(text, width: int = 25) -> list[str]:
    return textwrap.wrap(str(text), width) or [""]


def _open(step: dict | None) -> str:
    """A step is a plain link to its panel, so it works by keyboard and without the script."""
    if not step:
        return ""
    says = step["line"] or "nothing checked is linked"
    return f'<a class="go" href="#{step["anchor"]}" aria-label="{esc(step["label"])}: {esc(says)}. Show details">'


def _graph(g: dict, badges: dict, steps: dict) -> str:
    nodes = [n for n in g.get("nodes") or [] if isinstance(n, dict)]
    ids = [n.get("id") for n in nodes]
    links = [e for e in g.get("edges") or [] if e.get("from") in ids and e.get("to") in ids]
    layer, back = _layers(ids, [(e["from"], e["to"]) for e in links])
    lines = {n["id"]: _wrap(n.get("label") or n["id"]) for n in nodes}
    fields = {n["id"]: [str(f) for f in n.get("fields") or []] for n in nodes}
    height = {i: 16 + LINE_H * (len(lines[i]) + len(fields[i])) + (6 if fields[i] else 0)
              + (LINE_H if (steps.get(i) or {}).get("line") else 0) for i in ids}
    # Edges that skip layers get invisible waypoints, so they route around boxes instead of through them.
    columns: dict[int, list] = {}
    for i in ids:
        columns.setdefault(layer[i], []).append(i)
    routes = []
    for k, e in enumerate(links):
        a, b = e["from"], e["to"]
        path = [a]
        if (a, b) not in back and a != b:
            for mid in range(layer[a] + 1, layer[b]):
                way = ("way", k, mid)
                height[way] = 10
                columns.setdefault(mid, []).append(way)
                path.append(way)
        routes.append((e, path + [b]))
    near: dict = {}
    for _, path in routes:
        for a, b in zip(path, path[1:]):
            near.setdefault(a, []).append(b)
            near.setdefault(b, []).append(a)
    for sweep in range(6):
        cols = sorted(columns) if sweep % 2 == 0 else sorted(columns, reverse=True)
        for c in cols:
            ref = columns.get(c - 1 if sweep % 2 == 0 else c + 1, [])
            rank = {n: r / max(len(ref) - 1, 1) for r, n in enumerate(ref)}
            now = {n: r / max(len(columns[c]) - 1, 1) for r, n in enumerate(columns[c])}

            def weight(n):
                hits = [rank[m] for m in near.get(n, []) if m in rank]
                return sum(hits) / len(hits) if hits else now[n]
            columns[c].sort(key=weight)
    total = {c: sum(height[n] + GAP_Y for n in col) - GAP_Y for c, col in columns.items()}
    tall = max(total.values(), default=40)
    loops = sum(1 for e, _ in routes if (e["from"], e["to"]) in back or e["from"] == e["to"])
    top = 26 + 24 * loops
    pos: dict = {}
    for c, col in columns.items():
        y = top + (tall - total[c]) / 2
        for n in col:
            pos[n] = (20 + c * (NODE_W + GAP_X), y)
            y += height[n] + GAP_Y
    gid = esc(g.get("id"))
    w = 40 + (max(columns, default=0) + 1) * (NODE_W + GAP_X) - GAP_X
    h = top + tall + 24
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" height="{h:.0f}" role="img" '
             f'aria-label="{esc(g.get("title") or g.get("id"))}"><defs><marker id="arrow-{gid}" markerWidth="8" markerHeight="8" '
             'refX="7" refY="4" orient="auto"><path class="head" d="M0,0 L8,4 L0,8 z"/></marker></defs>']
    labels = []
    lane = 0
    for e, path in routes:
        a, b = path[0], path[-1]
        ax, ay = pos[a][0], pos[a][1]
        bx, by = pos[b][0], pos[b][1]
        if (a, b) in back or a == b:
            up = 12 + 24 * lane
            lane += 1
            sx, tx = ax + NODE_W * .65, bx + NODE_W * .35
            d = f"M{sx:.1f},{ay:.1f} C{sx:.1f},{up:.1f} {tx:.1f},{up:.1f} {tx:.1f},{by:.1f}"
            mid = ((sx + tx) / 2, up + (min(ay, by) - up) * .25)
        else:
            points = [(ax + NODE_W, ay + height[a] / 2)]
            for p in path[1:-1]:
                points += [(pos[p][0], pos[p][1] + 5), (pos[p][0] + NODE_W, pos[p][1] + 5)]
            points.append((bx, by + height[b] / 2))
            d = f"M{points[0][0]:.1f},{points[0][1]:.1f}"
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                m = (x1 + x2) / 2
                d += f" C{m:.1f},{y1:.1f} {m:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            mid = ((points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2)
        parts.append(f'<path class="edge" d="{d}" marker-end="url(#arrow-{gid})"/>')
        if e.get("label"):
            labels.append(f'<text class="lab" x="{mid[0]:.1f}" y="{mid[1] - 5:.1f}">{esc(e["label"])}</text>')
    for n in nodes:
        i = n["id"]
        x, y = pos[i]
        cls = FILLS.get(n.get("kind"), "st")
        step = steps.get(i)
        parts.append(_open(step))
        parts.append(f'<rect class="node {cls}" x="{x:.1f}" y="{y:.1f}" width="{NODE_W}" height="{height[i]}" rx="7"/>')
        for k, line in enumerate(lines[i]):
            parts.append(f'<text x="{x + 12:.1f}" y="{y + 20 + LINE_H * k:.1f}">{esc(line)}</text>')
        if fields[i]:
            fy = y + 14 + LINE_H * len(lines[i])
            parts.append(f'<path class="edge" d="M{x:.1f},{fy:.1f} h{NODE_W}"/>')
            for k, f in enumerate(fields[i]):
                parts.append(f'<text class="field" x="{x + 12:.1f}" y="{fy + 16 + LINE_H * k:.1f}">{esc(f)}</text>')
        if step and step["line"]:
            parts.append(f'<text class="{step["cls"]}" x="{x + 12:.1f}" y="{y + height[i] - 9:.1f}">{esc(step["line"])}</text>')
        parts.append("</a>" if step else "")
        for k, (did, num, is_open) in enumerate(badges.get(i, [])):
            bx = x + NODE_W - 12 - k * 26
            parts.append(f'<a href="#card-{esc(did)}"><title>{esc(did)}</title><circle class="{"bo" if is_open else "bs"}" '
                         f'cx="{bx:.1f}" cy="{y:.1f}" r="11"/><text class="num" x="{bx:.1f}" y="{y + 4:.1f}">{num}</text></a>')
    return "".join(parts + labels) + "</svg>"


def _sequence(g: dict, steps: dict) -> str:
    nodes = [n for n in g.get("nodes") or [] if isinstance(n, dict)]
    x = {n["id"]: 100 + i * 210 for i, n in enumerate(nodes)}
    msgs = [e for e in g.get("edges") or [] if e.get("from") in x and e.get("to") in x]
    w, h = 210 * max(len(nodes), 1) + 10, 90 + 44 * len(msgs)
    gid = esc(g.get("id"))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
             f'aria-label="{esc(g.get("title") or g.get("id"))}"><defs><marker id="arrow-{gid}" markerWidth="8" markerHeight="8" '
             'refX="7" refY="4" orient="auto"><path class="head" d="M0,0 L8,4 L0,8 z"/></marker></defs>']
    for n in nodes:
        cx, step = x[n["id"]], steps.get(n["id"])
        line = step["line"] if step else ""
        parts.append(f'<path class="life" d="M{cx},52 V{h - 12}"/>{_open(step)}<rect class="node {FILLS.get(n.get("kind"), "st")}" x="{cx - 88}" '
                     f'y="{4 if line else 16}" width="176" height="{48 if line else 36}" rx="7"/>'
                     f'<text class="mid" x="{cx}" y="{23 if line else 39}">{esc(n.get("label") or n["id"])}</text>'
                     + (f'<text class="mid {step["cls"]}" x="{cx}" y="42">{esc(line)}</text>' if line else "") + ("</a>" if step else ""))
    for k, e in enumerate(msgs):
        y, a, b = 88 + 44 * k, x[e["from"]], x[e["to"]]
        dash = ' stroke-dasharray="5 4"' if e.get("reply") else ""
        d = f"M{a},{y} h34 v16 h-28" if a == b else f"M{a},{y} H{b - (6 if b > a else -6)}"
        tx = a + 90 if a == b else (a + b) / 2
        parts.append(f'<path class="edge" d="{d}"{dash} marker-end="url(#arrow-{gid})"/>'
                     f'<text class="lab" x="{tx}" y="{y - 7}">{k + 1}. {esc(e.get("label"))}</text>')
    return "".join(parts) + "</svg>"


# --- page -------------------------------------------------------------------

CSS = """
:root{--bg:#fbfbf9;--panel:#fff;--ink:#1c2024;--soft:#5b6470;--line:#d9dce0;--accent:#1f5fbf;--ok:#1b7a43;--warn:#a65300;--bad:#b3261e;
--in:#e7effb;--st:#fff;--ou:#e5f4ea;--ex:#fbe9e7;--tr:#fdf1dc}
@media(prefers-color-scheme:dark){:root{--bg:#15181b;--panel:#1d2125;--ink:#e8eaed;--soft:#a2abb5;--line:#3a4047;--accent:#8ab4f8;--ok:#7bd19b;
--warn:#f0b26b;--bad:#f2a19b;--in:#20304a;--st:#262b30;--ou:#1f3a2a;--ex:#43282a;--tr:#41341f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{max-width:1240px;margin:0 auto;padding:32px 20px 180px}h1{margin:0 0 4px;font-size:28px}h2{margin:40px 0 12px;font-size:20px}
.said{white-space:pre-wrap}h3{margin:0 0 6px;font-size:17px}a{color:var(--accent)}.soft{color:var(--soft)}.pill{display:inline-block;border:1px solid var(--line);border-radius:99px;
padding:1px 10px;font-size:13px;font-weight:400}.pill.approved,.pill.settled{color:var(--ok);border-color:currentColor}.pill.draft,.pill.open,.pill.reopened{color:var(--bad);
border-color:currentColor}.pill.ready{color:var(--warn);border-color:currentColor}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px;margin:14px 0}.scroll{overflow-x:auto}
table{border-collapse:collapse;font-size:14px;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 10px 6px 0;text-align:left;vertical-align:top}
.differs{color:var(--bad);font-weight:600}.opt{display:block;border:1px solid var(--line);border-radius:8px;padding:12px;margin:10px 0;cursor:pointer}
.opt:has(input:checked){outline:2px solid var(--accent)}.opt input{margin-right:8px}
textarea,input[type=text]{width:100%;font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:7px;padding:8px}
button{font:inherit;color:inherit;background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:6px 12px;cursor:pointer}
button[aria-pressed=true]{outline:2px solid var(--accent)}button.main{background:var(--accent);color:var(--bg);border-color:var(--accent)}
button:disabled{opacity:.5;cursor:default}
button:focus-visible,textarea:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px}.row>label{flex:1;min-width:180px}
details.say{margin-top:12px;font-size:14px}summary{cursor:pointer}
#bar{position:fixed;inset:auto 0 0;background:var(--panel);border-top:1px solid var(--line);padding:12px 20px;font-size:14px}
#bar>div{max-width:1240px;margin:0 auto}#msg{min-height:1.5em}
svg{max-width:100%;height:auto;min-width:680px}svg text{font:13px system-ui,sans-serif;fill:var(--ink)}svg .field{font-family:ui-monospace,monospace;font-size:12px}
svg .lab{font-size:12px;fill:var(--soft);text-anchor:middle;paint-order:stroke;stroke:var(--panel);stroke-width:4px}svg .mid{text-anchor:middle}
svg .num{text-anchor:middle;font-size:11px;fill:var(--bg)}.edge{fill:none;stroke:var(--soft);stroke-width:1.4}.head{fill:var(--soft)}
.life{stroke:var(--line);stroke-dasharray:4 4}.node{stroke:var(--soft);stroke-width:1}.in{fill:var(--in)}.st{fill:var(--st)}.ou{fill:var(--ou)}
.ex{fill:var(--ex)}.tr{fill:var(--tr)}.bo{fill:var(--bad)}.bs{fill:var(--ok)}
svg .sok{fill:var(--ok)}svg .swarn{fill:var(--warn)}svg a.go:hover .node,svg a.go:focus-visible .node{stroke:var(--accent);stroke-width:2.5}
.step{display:none;border-top:1px solid var(--line);margin-top:14px;padding-top:14px;scroll-margin-top:50vh}.step:target{display:block}
.step h4{margin:12px 0 4px;font-size:14px}.step ul{margin:0;padding-left:20px}.step li{margin:4px 0}
@media print{.step{display:block}#bar,.say,.act{display:none}main{padding-bottom:0}}
"""

JS = r"""
(function(){
"use strict";
/* "plan2": a page without answer ids saved under "plan", and what it saved may already be applied. */
var data=JSON.parse(document.getElementById("plan-data").textContent),key="plan2:"+data.name+":"+data.plan_sha256;
var state={by:"",role:"",d:{},c:{},t:{},ids:{},approve:false};
try{state=Object.assign(state,JSON.parse(localStorage.getItem(key)||"{}"));}catch(e){}
function $(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));}
function dec(id){return state.d[id]||(state.d[id]={});}
function tru(id){return state.t[id]||(state.t[id]={});}
function rows(){
  var out=[],bad=[];
  data.decisions.forEach(function(d){
    var a=state.d[d.id]||{};
    if(a.stance)out.push({event:"take",decision:d.id,stance:a.stance,note:a.note||""});
    if(a.option){
      if(!(a.why||"").trim())bad.push(d.id+" needs a reason");
      if(d.status==="settled")out.push({event:"reopen",decision:d.id});
      out.push({event:"settle",decision:d.id,option:a.option,why:(a.why||"").trim()});
    }
  });
  data.trust.forEach(function(id){
    var a=state.t[id]||{};if(!a.stance)return;
    if(a.stance==="rejects"&&!(a.note||"").trim())bad.push(id+" needs a reason");
    out.push({event:"sign-trust",trust:id,stance:a.stance,note:(a.note||"").trim()});
  });
  Object.keys(state.c).sort().forEach(function(k){
    if(k.indexOf("resolve:")===0){if(state.c[k])out.push({event:"resolve-comment",comment:k.slice(8)});}
    else if(state.c[k].trim())out.push({event:"comment",anchor:k,text:state.c[k].trim()});
  });
  if(state.approve){out.push({event:"mark-ready"});out.push({event:"approve"});}
  if(out.length&&!state.by.trim())bad.push("enter your name");
  if(out.length&&!state.role.trim())bad.push("enter your role");
  if(state.role.trim().toLowerCase()==="agent")bad.push("an agent cannot answer");
  return {out:out,bad:bad};
}
function save(){try{localStorage.setItem(key,JSON.stringify(state));}catch(e){}}
/* An answer keeps one id however often it is exported; "apply" records it, so it counts once. */
function ident(r){
  var k=JSON.stringify([state.by.trim(),state.role.trim(),r]);
  return state.ids[k]||(state.ids[k]=Array.prototype.map.call(crypto.getRandomValues(new Uint8Array(12)),function(b){return (256+b).toString(16).slice(1);}).join(""));
}
function forget(r){
  if(r.event==="take"){delete dec(r.decision).stance;delete dec(r.decision).note;}
  else if(r.event==="settle"){delete dec(r.decision).option;delete dec(r.decision).why;}
  else if(r.event==="sign-trust")delete state.t[r.trust];
  else if(r.event==="comment")delete state.c[r.anchor];
  else if(r.event==="resolve-comment")delete state.c["resolve:"+r.comment];
  else if(r.event==="approve")state.approve=false;
}
function drop(){
  var now=rows().out.map(function(r){return JSON.stringify(r);});
  Object.keys(state.ids).forEach(function(k){
    if(data.applied.indexOf(state.ids[k])<0)return;
    var r=JSON.parse(k)[2];
    var mine=state.ids[JSON.stringify([state.by.trim(),state.role.trim(),r])];
    if(now.indexOf(JSON.stringify(r))>=0&&(!mine||data.applied.indexOf(mine)>=0))forget(r);       /* somebody else's answer is not mine */
    delete state.ids[k];
  });
}
function draw(){
  save();
  $("[data-trust]").forEach(function(b){b.setAttribute("aria-pressed",String(tru(b.dataset.trust).stance===b.dataset.sign));});
  $("[data-stance]").forEach(function(b){b.setAttribute("aria-pressed",String(dec(b.dataset.decision).stance===b.dataset.stance));});
  $("[data-note]").forEach(function(t){t.hidden=!dec(t.dataset.note).stance;});
  $("[data-count]").forEach(function(s){s.textContent=300-(dec(s.dataset.count).why||"").length+" characters left";});
  var r=rows();
  document.getElementById("msg").textContent=r.bad.length?"To finish: "+r.bad.join("; ")+"."
    :r.out.length?"Ready to export "+r.out.length+" change"+(r.out.length>1?"s":"")+".":"No answers yet.";
  $("[data-export]").forEach(function(b){b.disabled=!r.out.length||r.bad.length>0;});
}
function text(){
  var out=rows().out.map(function(r){return Object.assign({id:ident(r)},r);});
  save();
  return JSON.stringify({schema:"plan-responses/v1",plan:data.name,plan_sha256:data.plan_sha256,by:state.by.trim(),
    role:state.role.trim(),responses:out},null,2)+"\n";
}
document.addEventListener("input",function(e){
  var t=e.target,ds=t.dataset;
  if(ds.why)dec(ds.why).why=t.value;
  else if(ds.trustnote)tru(ds.trustnote).note=t.value;
  else if(ds.note)dec(ds.note).note=t.value;
  else if(ds.comment)state.c[ds.comment]=t.value;
  else if(ds.resolve)state.c["resolve:"+ds.resolve]=t.checked;
  else if(ds.option)dec(ds.decision).option=t.value;
  else if(t.id==="by"||t.id==="role")state[t.id]=t.value;
  else if(t.id==="approve")state.approve=t.checked;
  draw();
});
document.addEventListener("click",function(e){
  var b=e.target.closest("button");if(!b)return;
  if(b.dataset.stance){var a=dec(b.dataset.decision);a.stance=a.stance===b.dataset.stance?"":b.dataset.stance;}
  if(b.dataset.trust){var s=tru(b.dataset.trust);s.stance=s.stance===b.dataset.sign?"":b.dataset.sign;}
  if(b.dataset.clear){delete state.d[b.dataset.clear];fill();}
  if(b.dataset.export==="file"){
    var u=URL.createObjectURL(new Blob([text()],{type:"application/json"})),l=document.createElement("a");
    l.href=u;l.download="plan-responses.json";l.click();setTimeout(function(){URL.revokeObjectURL(u);},1000);
  }
  draw();
  if(b.dataset.export==="copy"&&navigator.clipboard)navigator.clipboard.writeText(text()).then(function(){
    document.getElementById("msg").textContent="Copied. Save it as plan-responses.json.";},function(){
    document.getElementById("msg").textContent="The browser blocked copying. Use Download instead.";});
});
function fill(){
  document.getElementById("by").value=state.by;document.getElementById("role").value=state.role;
  var ap=document.getElementById("approve");if(ap)ap.checked=state.approve;
  $("[data-why]").forEach(function(t){t.value=dec(t.dataset.why).why||"";});
  $("textarea[data-note]").forEach(function(t){t.value=dec(t.dataset.note).note||"";});
  $("[data-trustnote]").forEach(function(t){t.value=tru(t.dataset.trustnote).note||"";});
  $("[data-comment]").forEach(function(t){t.value=state.c[t.dataset.comment]||"";});
  $("[data-resolve]").forEach(function(t){t.checked=!!state.c["resolve:"+t.dataset.resolve];});
  $("[data-option]").forEach(function(t){t.checked=dec(t.dataset.decision).option===t.value;});
}
drop();fill();draw();
})();
"""


def _comments(plan: dict, anchor: str) -> str:
    out = []
    for c in plan.get("comments") or []:
        if c.get("anchor") != anchor:
            continue
        done = c.get("resolved")
        tail = f' <span class="soft">(resolved by {esc(done.get("by"))})</span>' if done else \
            f' <label class="act"><input type="checkbox" data-resolve="{esc(c.get("id"))}"> Resolve</label>'
        out.append(f'<p><strong>{esc(c.get("by"))}</strong> {esc(c.get("text"))}{tail}</p>')
    count = f" ({len(out)})" if out else ""
    return (f'<details class="say"{" open" if out else ""}><summary>Comments{count}</summary>{"".join(out)}'
            f'<textarea rows="2" aria-label="Comment on {esc(anchor)}" placeholder="Add a comment" data-comment="{esc(anchor)}"></textarea></details>')


def _decision(plan: dict, d: dict, num: int) -> str:
    did, status = esc(d.get("id")), d.get("status")
    options = [o for o in d.get("options") or [] if isinstance(o, dict)]
    seen: dict[str, set] = {}
    for o in options:
        for ex in o.get("examples") or []:
            seen.setdefault(core._canonical(ex.get("input")), set()).add(core._canonical(ex.get("output")))
    body = [f'<section class="card" id="card-{did}"><h3>{num}. {esc(d.get("question"))} '
            f'<span class="pill {esc(status)}">{esc(status)}</span></h3>'
            f'<p class="soft">{did}. {esc(d.get("why_it_matters"))}</p>']
    settled = d.get("settled") if status == "settled" and isinstance(d.get("settled"), dict) else None
    for o in options:
        chosen = settled and settled.get("option") == o.get("id")
        mark = ' <span class="pill settled">chosen</span>' if chosen else \
            ' <span class="pill">agent suggests</span>' if d.get("recommended") == o.get("id") and not settled else ""
        rows = "".join(
            "<tr><td>{}</td><td{}>{}</td><td>{}</td></tr>".format(
                esc(core._fmt(ex.get("input"))),
                ' class="differs"' if len(seen[core._canonical(ex.get("input"))]) > 1 else "",
                "refused" if ex.get("outcome") == "rejects" else esc(core._fmt(ex.get("output"))), esc(ex.get("outcome") or "accepts"))
            for ex in o.get("examples") or [])
        body.append(f'<label class="opt"><input type="radio" name="opt-{did}" value="{esc(o.get("id"))}" data-option="1" data-decision="{did}">'
                    f'<strong>Option {esc(o.get("id"))}: {esc(o.get("label"))}</strong>{mark}<br><span class="soft">{esc(o.get("tradeoff"))}</span>'
                    f'<div class="scroll"><table><tr><th>Input</th><th>Output</th><th>Outcome</th></tr>{rows}</table></div></label>')
    if settled:
        body.append(f'<p>Settled: option {esc(settled.get("option"))} by {esc(settled.get("by"))} (role {esc(settled.get("role"))}) '
                    f'on {esc(settled.get("on"))}. Why: {esc(settled.get("why"))}</p>')
    for t in d.get("takes") or []:
        body.append(f'<p>{esc(t.get("by"))} <strong>{esc(t.get("stance"))}</strong>: {esc(t.get("note"))}</p>')
    verb = "To change this, pick an option and say why." if settled else "Why this option?"
    body.append(f'<div class="act"><label>{verb} <span class="soft" data-count="{did}"></span>'
                f'<textarea rows="2" maxlength="300" data-why="{did}"></textarea></label><div class="row">'
                f'<button type="button" data-stance="supports" data-decision="{did}">I support this</button>'
                f'<button type="button" data-stance="objects" data-decision="{did}">I object</button>'
                f'<button type="button" data-clear="{did}">Clear my answer</button></div>'
                f'<textarea rows="2" aria-label="Note" placeholder="What should the team know?" data-note="{did}" hidden></textarea></div>')
    body.append('<p class="soft">History: ' + "; ".join(
        f"{esc(h.get('event'))} by {esc(h.get('by'))} on {esc(h.get('on'))}" for h in d.get("history") or []) + "</p>")
    return "".join(body) + _comments(plan, f"decision:{d.get('id')}") + "</section>"


def _trust(plan: dict, t: dict) -> str:
    tid = esc(t["id"])
    kind = "open" if t["rejected_by"] else "settled" if t["accepted_by"] else ""
    said = "".join(f'<p>{esc(s.get("by"))} (role {esc(s.get("role"))}) <strong>{esc(s.get("stance"))}</strong> on {esc(s.get("on"))}'
                   + (f': {esc(s.get("note"))}' if s.get("note") else "") + "</p>" for s in t["signoffs"])
    return (f'<section class="card" id="trust-{tid}"><h3>{tid} <span class="pill {kind}">{esc(core.trust_mark(t))}</span></h3>'
            f'<p>{esc(t["text"])}</p>{said}<div class="act"><div class="row">'
            f'<button type="button" data-trust="{tid}" data-sign="accepts">I accept this</button>'
            f'<button type="button" data-trust="{tid}" data-sign="rejects">I reject this</button></div>'
            f'<textarea rows="2" aria-label="Reason for {tid}" placeholder="Reason (needed to reject)" data-trustnote="{tid}"></textarea></div>'
            + _comments(plan, f"trust:{t['id']}") + "</section>")


def _build_keys(r: dict) -> str:
    """What a build plan adds to a requirement. A value of the wrong shape is shown as it is."""
    def said(value) -> str:
        return esc(", ".join(core._fmt(v) for v in value) if isinstance(value, list) else core._fmt(value))

    out = [f"{title}: {said(r[key])}" for key, title in (("risk", "Risk"), ("checks", "Checks")) if key in r]
    examples = r.get("examples", [])
    for e in examples if isinstance(examples, list) else [examples]:
        out.append("Example: " + (esc("; ".join(f"{k} {core._fmt(e.get(k))}" for k in ("given", "when", "then")))
                                  if isinstance(e, dict) else said(e)))
    state = r.get("stateful")
    if isinstance(state, dict):
        out += [f"{esc(str(k).capitalize())}: {said(v)}" for k, v in state.items()]
    elif "stateful" in r:
        out.append(f"Stateful: {said(state)}")
    for key, title in (("ui", "Has a user interface"), ("existing", "Already there: its tests may pass before the build")):
        if r.get(key):
            out.append(title if r[key] is True else f"{title}: {said(r[key])}")
    return "".join(f"<p>{line}</p>" for line in out)


def render(plan: dict, status: dict | None = None) -> str:
    """status comes from plan_steps.load_status; without it no requirement counts as checked."""
    status = status or {"note": "No verdict was read for this page.", "rows": {}}
    name, state = str(plan.get("name") or "plan"), core.effective_state(plan)
    decisions = [d for d in plan.get("decisions") or [] if isinstance(d, dict)]
    live = [d for d in decisions if d.get("status") != "discarded"]
    open_ds = [d for d in live if d.get("status") in ("open", "reopened")]
    approved = [a for a in plan.get("approvals") or [] if a.get("event") == "approved"]
    findings = core.validate(plan)
    badges: dict = {}
    for num, d in enumerate(live, 1):
        node = (d.get("anchor") or {}).get("node")
        badges.setdefault(node, []).append((d.get("id"), num, d in open_ds))
    diagrams = []
    if (plan.get("flow") or {}).get("nodes"):
        diagrams.append({"id": "flow", "kind": "flow", "title": "Flow map", **plan["flow"]})
    diagrams += [g for g in plan.get("diagrams") or [] if isinstance(g, dict)]
    data = json.dumps({"name": name, "plan_sha256": core.plan_hash(plan),
                       "decisions": [{"id": d.get("id"), "status": d.get("status")} for d in live],
                       "trust": [t["id"] for t in core.trust_items(plan)],
                       "applied": plan.get("applied_responses") or []},
                      sort_keys=True).replace("<", chr(92) + "u003c")   # keeps "</script>" out of the data block
    digest = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    who = (f"approved by {esc(approved[-1].get('by'))} (role {esc(approved[-1].get('role'))}) on {esc(approved[-1].get('on'))}"
           if approved and state == "approved" else "not approved")
    out = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'sha256-{digest}\'">',
        f"<title>Plan: {esc(name)}</title><style>{CSS}</style></head><body><main>",
        f'<h1>Plan: {esc(name)}</h1><p><span class="pill {state}">{state}</span> {who}. '
        f'{len(live) - len(open_ds)} of {len(live)} decisions settled.</p>',
        f"<p>{esc(plan.get('intent'))}</p>",
    ]
    if "request" in plan:
        out.append(f'<h2>Request</h2><p class="said">{esc(plan["request"])}</p>')
    if findings:
        out.append('<section class="card"><h3>Fix before approval</h3><ul>' + "".join(f"<li>{esc(f)}</li>" for f in findings) + "</ul></section>")
    for number, g in enumerate(diagrams):
        found = plan_steps.steps(plan, g, number, status)
        svg = _sequence(g, found) if g.get("kind") == "sequence" else _graph(g, badges if g.get("id") == "flow" else {}, found)
        note = '<p class="soft">' + ("Click a step to see what it rests on. " if found else "") + \
            ("Numbers link to the decision cards. Red is open, green is settled." if g.get("id") == "flow" else "") + "</p>"
        out.append(f'<h2 id="diagram-{number}">{esc(g.get("title") or g.get("id"))}</h2><div class="card"><div class="scroll">{svg}</div>{note}'
                   + plan_steps.panels(found, status["note"], f"diagram-{number}")
                   + _comments(plan, f"diagram:{g.get('id')}") + "</div>")
    out.append("<h2>Decision cards</h2>")
    out += [_decision(plan, d, num) for num, d in enumerate(live, 1)] or ["<p>None.</p>"]
    out.append("<h2>What will be proved, tested and trusted</h2>")
    for r in plan.get("requirements") or []:
        entry = r.get("entrypoint") or {}
        where = "::".join(x for x in (entry.get("file"), entry.get("symbol")) if x)
        crit = ' <span class="pill">critical</span>' if r.get("critical") else ""
        cites = ". Decisions: " + esc(", ".join(r["decisions"])) if r.get("decisions") else ""
        out.append(f'<section class="card" id="req-{esc(r.get("id"))}"><h3>{esc(r.get("id"))} <span class="pill">plan: {esc(r.get("disposition"))}</span> '
                   f'{plan_steps.pill(status["rows"].get(str(r.get("id")), plan_steps.UNCHECKED))}{crit}</h3>'
                   f'<p>{esc(r.get("statement"))}</p><p class="soft">{esc(where or "no single entrypoint")}{cites}</p>'
                   + _build_keys(r)
                   + (f'<p>Input limits: {esc(plan_inputs.describe(r["inputs"]))}</p>' if "inputs" in r else "")
                   + _comments(plan, f"requirement:{r.get('id')}") + "</section>")
    out.append("<h2>Assumed, not yet approved</h2>")
    out += [f'<p><a href="#card-{esc(d.get("id"))}">{esc(d.get("id"))}</a>: {esc(d.get("question"))}</p>' for d in open_ds] or ["<p>None.</p>"]
    out.append("<h2>Trusted, not proved</h2><p class=\"soft\">The proof takes each of these as given. Accept or reject them one at a time.</p>")
    out += [_trust(plan, t) for t in core.trust_items(plan)] or ["<p>None.</p>"]
    for title, field in (("Out of scope", "out_of_scope"),):
        items = plan.get(field) or []
        out.append(f"<h2>{title}</h2>" + ("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>" if items else "<p>None.</p>"))
    out.append("<h2>Approval history</h2>" + "".join(
        f"<p>{esc(a.get('event'))} by {esc(a.get('by'))} (role {esc(a.get('role'))}) on {esc(a.get('on'))}, plan "
        f"<code>{esc(str(a.get('plan_sha256'))[:12])}</code></p>" for a in plan.get("approvals") or []) + _comments(plan, "plan"))
    approve = "" if state == "approved" else \
        '<label><input type="checkbox" id="approve"> I approve this plan, with my answers applied</label>'
    out.append('</main><div id="bar"><div><div id="msg" role="status"></div><div class="row">'
               '<label>Name <input type="text" id="by" autocomplete="name"></label><label>Role <input type="text" id="role"></label>'
               f'{approve}<button type="button" class="main" data-export="file">Download answers</button>'
               '<button type="button" data-export="copy">Copy</button></div>'
               '<div class="soft">Then run <code>plan.py --dir &lt;plan folder&gt; apply --responses plan-responses.json</code></div></div></div>'
               f'<script type="application/json" id="plan-data">{data}</script><script>{JS}</script></body></html>')
    return "\n".join(out) + "\n"
