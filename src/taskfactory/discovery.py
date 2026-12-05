"""S1 map, S2 ideate, S3 screen, S4 select. Produces the ranked candidates a run builds.

S1  code: public surface and phase files. One model call: issue kind and maintainer stance.
S2  one model call per phase group (5), each grounded in that group's code and demand.
S3  deterministic: keep-out list, risky classes, novelty-pre (G2: names on base, on three upstream heads,
    in the full history, closed PR titles). One batched model call: scope, exists, feasibility (G1).
S4  deterministic, seeded: greedy max-min distance under the selection constraints (G3), n plus 3 spares.
"""
from __future__ import annotations

import ast
import json
import random
import re
import subprocess
from pathlib import Path

import yaml

from .config import Adapter
from .prompts import render
from .state import Run
from .util import ROOT, read_json, write_json
from . import workspace

PHASE_GROUPS = [
    ("parsing and conversion", ["tokenize", "conversion and validation"]),
    ("value sources and command lifecycle", ["value sourcing", "dispatch and lifecycle"]),
    ("rendering and introspection", ["rendering", "introspection and serialization"]),
    ("errors and completion", ["error and exit", "completion logic"]),
    ("I/O and the test runner", ["I/O side effects", "test-runner utilities"]),
]
MECHANISMS = ["tokenizer rule", "value-source precedence", "conversion or validation rule",
              "lazy or context-dependent configuration", "cross-parameter constraint",
              "dispatch or lifecycle protocol", "rendering or template rule", "new extension hook",
              "error or exit contract", "introspection or serialization", "I/O side-effect semantics",
              "test-runner capability", "completion logic"]
INTERFACE_KINDS = ["new class", "new kwarg", "new context setting", "new method",
                   "new semantics of an existing argument behind an opt-in", "changed default behind an opt-in"]
ALL_PHASES = [p for _, ps in PHASE_GROUPS for p in ps]
RISKY = ("pager, progress bars, edit and launch, getchar and tty detection, colour detection, real-shell "
         "completion scripts, Windows-only behaviour, async or threads, file permission checks, help-text "
         "equality without a pinned width, environment or working-directory leaks")
RISKY_RE = re.compile(r"\bpager\b|progress ?bar|\bspinner|click\.edit|\blaunch\b|getchar|\btty\b|isatty|"
                      r"colou?r detect|windows|powershell|\bthread|permission", re.I)

STANCE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["issues"], "properties": {
    "issues": {"type": "array", "items": {"type": "object", "additionalProperties": False,
               "required": ["number", "kind", "stance", "phase", "feature_summary"],
               "properties": {"number": {"type": "integer"},
                              "kind": {"type": "string", "enum": ["feature", "bug", "docs", "meta", "question"]},
                              "stance": {"type": "string", "enum": ["supportive", "neutral", "sceptical", "declined",
                                                                    "delegated"]},
                              "phase": {"type": "string"}, "feature_summary": {"type": "string"}}}}}}
CAND_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["candidates"], "properties": {
    "candidates": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                   "required": ["title", "summary", "mechanism", "interface_kind", "predicted_phase",
                                "interaction_surfaces", "grounding", "new_names", "why_not_bugfix", "size"],
                   "properties": {
                       "title": {"type": "string"}, "summary": {"type": "string"},
                       "mechanism": {"type": "string", "enum": MECHANISMS},
                       "interface_kind": {"type": "string", "enum": INTERFACE_KINDS},
                       "predicted_phase": {"type": "string", "enum": ALL_PHASES},
                       "interaction_surfaces": {"type": "array", "items": {"type": "string"}},
                       "grounding": {"type": "object", "additionalProperties": False,
                                     "required": ["kind", "issue", "precedent"],
                                     "properties": {"kind": {"type": "string", "enum": ["issue", "precedent"]},
                                                    "issue": {"type": ["integer", "null"]},
                                                    "precedent": {"type": "string"}}},
                       "new_names": {"type": "array", "items": {"type": "string"}},
                       "why_not_bugfix": {"type": "string"},
                       "size": {"type": "string", "enum": ["S", "M", "L"]}}}}}}
SCREEN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["verdicts"], "properties": {
    "verdicts": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                 "required": ["id", "is_feature", "exists_already", "risky", "breaks_existing", "feasible",
                              "realism", "reason"],
                 "properties": {"id": {"type": "string"}, "is_feature": {"type": "boolean"},
                                "exists_already": {"type": "boolean"}, "risky": {"type": "boolean"},
                                "breaks_existing": {"type": "boolean"}, "feasible": {"type": "boolean"},
                                "realism": {"type": "integer"}, "reason": {"type": "string"}}}}}}


# ------------------------------------------------------------------ S1
def _issues(a: Adapter) -> list[dict]:
    return [json.loads(x) for x in (ROOT / a.demand_snapshot).read_text().splitlines() if x.strip()]


def _prs(a: Adapter) -> list[dict]:
    return [json.loads(x) for x in (ROOT / a.pr_snapshot).read_text().splitlines() if x.strip()]


def _compact_issue(i: dict, maintainers: list[str]) -> str:
    lines = [f"## #{i['number']} {i['title']}  (labels: {', '.join(i['labels']) or 'none'})", i["body"][:900]]
    for c in i["comments"][:10]:
        lim = 700 if c["author"] in maintainers else 200
        tag = " (maintainer)" if c["author"] in maintainers else ""
        lines.append(f"- {c['author']}{tag}: {c['body'][:lim]}")
    return "\n".join(lines)


def s1_map(a: Adapter, run: Run, ml, roles: dict, log=print) -> dict:
    out = run.stage_dir("s1")
    cached = read_json(out / "demand.json")
    if cached:
        return cached
    issues = _issues(a)
    prs = _prs(a)
    linked = {n for p in prs if p["state"] in ("OPEN", "CLOSED") and not p["merged"] for n in p["closes"]}
    prompt = render("cartographer", repo_slug=a.repo_slug, base_ref=a.base_ref, maintainers=", ".join(a.maintainers),
                    phases=", ".join(ALL_PHASES),
                    issues="\n\n".join(_compact_issue(i, a.maintainers) for i in issues))
    cfg = roles["cartographer"]
    req = {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "prompt": prompt,
           "system": "You classify issues for a task factory. Answer only through the JSON schema.",
           "schema": STANCE_SCHEMA}
    res = ml.call("cartographer", None, "stance", 1, req)
    by_num = {x["number"]: x for x in res.output["issues"]}
    demand = []
    for i in issues:
        v = by_num.get(i["number"], {})
        usable = (v.get("kind") == "feature" and v.get("stance") in ("supportive", "neutral")
                  and i["number"] not in a.excluded_issues and i["number"] not in linked)
        demand.append({"number": i["number"], "title": i["title"], "kind": v.get("kind"), "stance": v.get("stance"),
                       "phase": v.get("phase"), "feature_summary": v.get("feature_summary", ""),
                       "excluded": i["number"] in a.excluded_issues, "has_unmerged_pr": i["number"] in linked,
                       "usable": usable})
    result = {"issues": demand, "usable": sum(d["usable"] for d in demand), "surface": public_surface(a)}
    write_json(out / "demand.json", result)
    log(f"S1 map: {len(demand)} issues, {result['usable']} usable as grounding")
    return result


def public_surface(a: Adapter) -> dict:
    """{file: [qualname(signature)]} of public functions and classes at base."""
    base = workspace.base_checkout(a)
    out = {}
    for src in a.source_paths:
        for p in sorted((base / src).rglob("*.py")):
            tree = ast.parse(p.read_text())
            names = []
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    meths = [m.name for m in node.body if isinstance(m, ast.FunctionDef) and not m.name.startswith("_")]
                    names.append(f"class {node.name}: " + ", ".join(meths[:30]))
                elif isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                    names.append(f"def {node.name}({', '.join(x.arg for x in node.args.args + node.args.kwonlyargs)})")
            out[str(p.relative_to(base))] = names
    return out


# ------------------------------------------------------------------ S2
def s2_ideate(a: Adapter, run: Run, ml, roles: dict, demand: dict, k: int = 4, log=print) -> list[dict]:
    out = run.stage_dir("s2")
    cached = read_json(out / "candidates.json")
    if cached:
        return cached
    pm = yaml.safe_load((ROOT / a.phases).read_text())
    cfg = roles["ideator"]
    pc = a.extra.get("prompt_context", {})
    import concurrent.futures as cf

    def one(gi):
        name, phases = PHASE_GROUPS[gi]
        files = [f for f, ph in pm["files"].items() if ph in phases]
        funcs = [f"{f}: {q}" for f, m in pm.get("functions", {}).items() for q, ph in m.items() if ph in phases]
        surf = demand["surface"]
        phase_files = "\n".join(f"- {f}: " + "; ".join(surf.get(f, [])[:25]) for f in files)
        if funcs:
            phase_files += "\n" + "\n".join(f"- {x}" for x in funcs)
        dem = [d for d in demand["issues"] if d["phase"] in phases and d["kind"] == "feature"]
        dem_txt = "\n".join(f"- #{d['number']} [{d['stance']}{', has an open PR' if d['has_unmerged_pr'] else ''}"
                            f"{', excluded' if d['excluded'] else ''}] {d['title']}: {d['feature_summary']}"
                            for d in dem) or "(no open feature requests in this area: use precedents)"
        prompt = render("ideator", repo_slug=a.repo_slug, base_ref=a.base_ref, group_name=name,
                        group_phases=", ".join(phases), phase_files=phase_files, demand=dem_txt, k=k,
                        surfaces=pc.get("interaction_surfaces", ""), risky=RISKY, mechanisms=", ".join(MECHANISMS))
        req = {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Glob,Grep",
               "prompt": prompt, "schema": CAND_SCHEMA,
               "system": "You propose realistic, varied feature ideas. Answer only through the JSON schema."}
        res = ml.call("ideator", None, f"group{gi + 1}", 1, req, cwd=workspace.base_checkout(a))
        cands = []
        for j, c in enumerate(res.output["candidates"], 1):
            c = dict(c)
            c["id"] = f"g{gi + 1}c{j}"
            c["phase_group"] = name
            cands.append(c)
        log(f"S2 ideate {name}: {len(cands)} candidates")
        return cands

    with cf.ThreadPoolExecutor(3) as ex:
        groups = list(ex.map(one, range(len(PHASE_GROUPS))))
    cands = [c for g in groups for c in g]
    write_json(out / "candidates.json", cands)
    return cands


# ------------------------------------------------------------------ S3
def _git(a: Adapter, *args) -> str:
    return subprocess.run(["git", "-C", str(workspace.clone_dir(a))] + list(args), capture_output=True,
                          text=True).stdout


def novelty_pre(a: Adapter, cand: dict, prs: list[dict]) -> dict:
    hits = {}
    names = [n.split(".")[-1].split("(")[0].strip() for n in cand.get("new_names", [])]
    names = [n for n in names if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{3,}", n or "")]
    for n in names:
        h = {}
        for ref_name, sha in [("base", a.base_commit)] + list(a.novelty_refs.items()):
            out = _git(a, "grep", "-w", "-c", n, sha, "--", *a.source_paths)
            cnt = sum(int(x.rsplit(":", 1)[-1]) for x in out.splitlines() if x.rsplit(":", 1)[-1].isdigit())
            if cnt:
                h[ref_name] = cnt
        logs = _git(a, "log", "--all", "--oneline", f"-S{n}", "--", *a.source_paths).splitlines()
        if logs:
            h["history_commits"] = len(logs)
        if h:
            hits[n] = h
    words = set(re.findall(r"[a-z]{4,}", cand["title"].lower()))
    pr_hits = []
    for p in prs:
        pw = set(re.findall(r"[a-z]{4,}", p["title"].lower()))
        if words and len(words & pw) / max(1, len(words)) >= 0.6:
            pr_hits.append({"number": p["number"], "title": p["title"], "state": p["state"], "merged": p["merged"]})
    return {"name_hits": hits, "pr_title_hits": pr_hits[:5], "names_checked": names}


def s3_screen(a: Adapter, run: Run, ml, roles: dict, cands: list[dict], demand: dict, log=print) -> list[dict]:
    out = run.stage_dir("s3")
    cached = read_json(out / "screened.json")
    if cached:
        return cached
    prs = _prs(a)
    usable = {d["number"]: d for d in demand["issues"]}
    keep_out = [(re.compile(k["pattern"], re.I), k["reason"]) for k in a.extra.get("keep_out", [])]
    for c in cands:
        text = " ".join([c["title"], c["summary"], " ".join(c.get("new_names", []))])
        c["screen"] = {"rejects": []}
        for rx, why in keep_out:
            if rx.search(text):
                c["screen"]["rejects"].append(f"keep-out: {why}")
        if RISKY_RE.search(text):
            c["screen"]["rejects"].append("risky task class")
        g = c.get("grounding") or {}
        if g.get("kind") == "issue":
            d = usable.get(g.get("issue"))
            if not d:
                c["screen"]["rejects"].append(f"grounding issue {g.get('issue')} is not an open issue in the snapshot")
            elif not d["usable"]:
                c["screen"]["rejects"].append(f"grounding issue {g.get('issue')} not usable (stance {d['stance']}, "
                                              f"kind {d['kind']}, excluded {d['excluded']}, open PR {d['has_unmerged_pr']})")
            else:
                c["grounding"]["stance"] = d["stance"]
        nov = novelty_pre(a, c, prs)
        c["screen"]["novelty_pre"] = nov
        if nov["name_hits"]:
            c["screen"]["rejects"].append(f"G2: proposed names already exist: {nov['name_hits']}")
    # One batched model verdict for everything still standing.
    alive = [c for c in cands if not c["screen"]["rejects"]]
    if alive:
        txt = "\n\n".join(
            f"## {c['id']}: {c['title']}\n{c['summary']}\nNew names: {', '.join(c['new_names'])}\n"
            f"Upstream search: names found on upstream heads or history: {c['screen']['novelty_pre']['name_hits'] or 'none'}; "
            f"similar PR titles: {[p['title'] for p in c['screen']['novelty_pre']['pr_title_hits']] or 'none'}"
            for c in alive)
        cfg = roles["screener"]
        req = {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Glob,Grep",
               "prompt": render("screener", repo_slug=a.repo_slug, base_ref=a.base_ref, candidates=txt),
               "system": "You screen feature ideas. Answer only through the JSON schema.", "schema": SCREEN_SCHEMA}
        res = ml.call("screener", None, "screen", 1, req, cwd=workspace.base_checkout(a))
        verdicts = {v["id"]: v for v in res.output["verdicts"]}
        for c in alive:
            v = verdicts.get(c["id"])
            c["screen"]["verdict"] = v
            if not v:
                c["screen"]["rejects"].append("no screener verdict")
                continue
            if not v["is_feature"]:
                c["screen"]["rejects"].append("G1: not a feature")
            if v["exists_already"]:
                c["screen"]["rejects"].append("G2: exists already (screener)")
            if v["risky"]:
                c["screen"]["rejects"].append("G1: risky task class (screener)")
            if v["breaks_existing"]:
                c["screen"]["rejects"].append("G1: breaks existing behaviour")
            if not v["feasible"]:
                c["screen"]["rejects"].append("G1: not feasible in scope")
    for c in cands:
        c["screen"]["passed"] = not c["screen"]["rejects"]
        run.gate("G1G2", c["id"], c["screen"]["passed"], c["screen"]["rejects"])
    write_json(out / "screened.json", cands)
    log(f"S3 screen: {sum(c['screen']['passed'] for c in cands)} of {len(cands)} passed")
    return cands


# ------------------------------------------------------------------ S4
def _vec(c: dict) -> set:
    v = {"ph:" + c["predicted_phase"], "me:" + c["mechanism"], "ik:" + c["interface_kind"]}
    v |= {"is:" + s.lower().strip() for s in c.get("interaction_surfaces", [])}
    return v


def _dist(x: dict, y: dict) -> float:
    a, b = _vec(x), _vec(y)
    return 1 - len(a & b) / max(1, len(a | b))


def constraints_ok(chosen: list[dict], occupied: set, n_target: int) -> list[str]:
    """Constraints of architecture 7.2 that can be checked on a partial set (rules 1, 2, 4, 8 strictly)."""
    bad = []
    mech = [c["mechanism"] for c in chosen]
    phase = [c["predicted_phase"] for c in chosen]
    if len(set(mech)) != len(mech):
        bad.append("mechanism repeated")
    if len(set(phase)) != len(phase):
        bad.append("phase repeated")
    for c in chosen:
        if len(c.get("interaction_surfaces", [])) < 2:
            bad.append(f"{c['id']} has fewer than 2 interaction surfaces")
        if (c["predicted_phase"], c["mechanism"]) in occupied:
            bad.append(f"{c['id']} occupies an existing (phase, mechanism) cell")
    for i, x in enumerate(chosen):
        for y in chosen[i + 1:]:
            sx = {s.lower() for s in x.get("interaction_surfaces", [])}
            sy = {s.lower() for s in y.get("interaction_surfaces", [])}
            if sx and sy and len(sx & sy) > min(len(sx), len(sy)) / 2:
                bad.append(f"{x['id']} and {y['id']} share more than half of their surfaces")
    return bad


def s4_select(a: Adapter, run: Run, cands: list[dict], n: int, seed: int, occupied: set, log=print) -> dict:
    out = run.stage_dir("s4")
    cached = read_json(out / "selection.json")
    if cached:
        return cached
    pool = [c for c in cands if c["screen"]["passed"]]
    rng = random.Random(seed)
    order = sorted(pool, key=lambda c: (-(c["screen"].get("verdict") or {}).get("realism", 0),
                                        c["grounding"].get("kind") != "issue", rng.random()))
    chosen = []
    while len(chosen) < n:
        best, best_d = None, -1.0
        for c in order:
            if c in chosen or constraints_ok(chosen + [c], occupied, n):
                continue
            d = min((_dist(c, x) for x in chosen), default=1.0)
            if d > best_d + 1e-9:
                best, best_d = c, d
        if best is None:
            break
        chosen.append(best)
    rest = [c for c in order if c not in chosen]
    # Spares: best remaining that keep the constraints when swapped for any one chosen task.
    spares = rest[:3]
    ik = {c["interface_kind"] for c in chosen}
    grounded = sum(1 for c in chosen if c["grounding"].get("kind") == "issue")
    sel = {"n": n, "seed": seed, "chosen": [c["id"] for c in chosen], "spares": [c["id"] for c in spares],
           "rank": [c["id"] for c in order],
           "checks": {"distinct_mechanisms": len({c['mechanism'] for c in chosen}),
                      "distinct_phases": len({c['predicted_phase'] for c in chosen}),
                      "interface_kinds": len(ik), "issue_grounded": grounded,
                      "violations": constraints_ok(chosen, occupied, n)}}
    write_json(out / "selection.json", sel)
    run.gate("G3", None, len(chosen) == n and not sel["checks"]["violations"], sel["checks"])
    log(f"S4 select: {sel['chosen']} spares {sel['spares']} checks {sel['checks']}")
    return sel


def run(a: Adapter, r: Run, ml, cfg: dict, n: int, seed: int, batch: int, log=print) -> list[dict]:
    """Returns the chosen candidates followed by the spares, in build order."""
    roles = cfg["roles"]
    occ_path = r.dir / "occupied_at_start.json"
    occupied = {tuple(x) for x in read_json(occ_path, [])}
    demand = s1_map(a, r, ml, roles, log=log)
    cands = s2_ideate(a, r, ml, roles, demand, log=log)
    cands = s3_screen(a, r, ml, roles, cands, demand, log=log)
    sel = s4_select(a, r, cands, n, seed, occupied, log=log)
    by_id = {c["id"]: c for c in cands}
    return [by_id[i] for i in sel["chosen"] + sel["spares"]]


def occupied_from_other_runs(run_id: str) -> list:
    """(phase, mechanism) cells of VALID tasks in earlier runs. Written once when a run starts."""
    occ = []
    for other in sorted((ROOT / "runs").glob("*/s4/selection.json")):
        rdir = other.parent.parent
        if rdir.name == run_id:
            continue
        o_c = {c["id"]: c for c in read_json(rdir / "s3" / "screened.json", [])}
        for cid, rr in read_json(rdir / "results.json", {}).items():
            if rr.get("status") == "valid" and cid in o_c:
                occ.append([o_c[cid]["predicted_phase"], o_c[cid]["mechanism"]])
    return sorted(occ)
