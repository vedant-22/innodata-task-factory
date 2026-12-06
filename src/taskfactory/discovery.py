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
RISKY_RE = re.compile(r"\bpager\b|progress ?bar|\bspinner|\bedit\(|\blaunch\b|getchar|\btty\b|isatty|"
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


_DECLS: dict = {}


def _decls(a: Adapter, sha: str) -> dict:
    """Declared identifiers in the source paths at one commit, from the AST (cached per commit).
    top: module-level def, class and assignment names. members: "Class.member" for methods, class attributes and
    self.x assignments. params: callable ("func", "Class" for __init__, "Class.meth") to its parameter names."""
    if sha in _DECLS:
        return _DECLS[sha]
    top, members, params = set(), set(), {}
    files = _git(a, "ls-tree", "-r", "--name-only", sha, "--", *a.source_paths).split()
    for f in files:
        if not f.endswith(".py"):
            continue
        try:
            tree = ast.parse(_git(a, "show", f"{sha}:{f}"))
        except SyntaxError:
            continue

        def args_of(fn):
            x = fn.args
            return {v.arg for v in x.posonlyargs + x.args + x.kwonlyargs}

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top.add(node.name)
                params[node.name] = args_of(node)
            elif isinstance(node, ast.ClassDef):
                top.add(node.name)
                for m in node.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        members.add(f"{node.name}.{m.name}")
                        params[f"{node.name}.{m.name}"] = args_of(m)
                        if m.name == "__init__":
                            params[node.name] = args_of(m)
                        for sub in ast.walk(m):
                            if isinstance(sub, ast.Attribute) and isinstance(sub.ctx, ast.Store) \
                                    and isinstance(sub.value, ast.Name) and sub.value.id == "self":
                                members.add(f"{node.name}.{sub.attr}")
                    elif isinstance(m, (ast.Assign, ast.AnnAssign)):
                        for t in (m.targets if isinstance(m, ast.Assign) else [m.target]):
                            if isinstance(t, ast.Name):
                                members.add(f"{node.name}.{t.id}")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    if isinstance(t, ast.Name):
                        top.add(t.id)
    leaves = {m.split(".", 1)[1] for m in members}
    all_params = {x for v in params.values() for x in v}
    _DECLS[sha] = {"top": top, "members": members, "params": params, "any": top | leaves | all_params}
    return _DECLS[sha]


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _probes(a: Adapter, raw: str) -> list[tuple[str, str]]:
    """Turns one proposed name into checks: ("kw", "Callable:kw"), ("member", "Class.attr") or ("bare", "name")."""
    n = raw.strip().strip("`")
    for pre in (a.package + ".",):
        if n.startswith(pre):
            n = n[len(pre):]
    m = re.fullmatch(r"([A-Za-z_][\w.]*)\s*\((.*)\)", n, re.S)
    if m:
        path, inside = m.group(1), m.group(2)
        kws = re.findall(r"([A-Za-z_]\w*)\s*=", inside)
        owner = ".".join(path.split(".")[-2:])
        if kws:
            return [("kw", f"{owner}:{k}") for k in kws]
        n = path
    parts = [x for x in n.split(".") if _IDENT.fullmatch(x)]
    if len(parts) >= 2:
        return [("member", ".".join(parts[-2:]))]
    if parts and len(parts[0]) >= 4:
        return [("bare", parts[0])]
    return []


def _hit(d: dict, kind: str, probe: str) -> str | None:
    if kind == "kw":
        owner, kw = probe.split(":")
        return "parameter" if kw in d["params"].get(owner, set()) else None
    if kind == "member":
        return "member" if probe in d["members"] else None
    if probe in d["top"]:
        return "top-level name"
    return "declared name" if probe in d["any"] else None


def novelty_pre(a: Adapter, cand: dict, prs: list[dict]) -> dict:
    """G2 before building. Rejects when the proposed API exists at base, or when upstream (any novelty head) adds it.
    Qualified names are checked as qualified definitions (Class.member, Callable(kw=...)), from the AST of each commit.
    A bare name that is declared at base only as some other parameter or attribute, and any hit in the history only,
    is passed to the screener as information instead of a rejection."""
    hits, info = {}, {}
    refs = [("base", a.base_commit)] + list(a.novelty_refs.items())
    probes = [pr for raw in cand.get("new_names", []) for pr in _probes(a, raw)]
    for kind, probe in probes:
        found = {}
        for ref_name, sha in refs:
            h = _hit(_decls(a, sha), kind, probe)
            if h:
                found[ref_name] = h
        if not found:
            continue
        on_base = found.get("base")
        if kind != "bare" or on_base == "top-level name" or not on_base:
            hits[probe] = found
        else:
            info[probe] = found
    for kind, probe in probes:
        leaf = probe.split(":")[-1].split(".")[-1]
        if len(leaf) >= 4:
            logs = _git(a, "log", "--all", "--oneline", f"-S{leaf}", "--", *a.source_paths).splitlines()
            if logs:
                info.setdefault(probe, {})["history_commits"] = len(logs)
    words = set(re.findall(r"[a-z]{4,}", cand["title"].lower()))
    pr_hits = []
    for p in prs:
        pw = set(re.findall(r"[a-z]{4,}", p["title"].lower()))
        if words and len(words & pw) / max(1, len(words)) >= 0.6:
            pr_hits.append({"number": p["number"], "title": p["title"], "state": p["state"], "merged": p["merged"]})
    return {"name_hits": hits, "info": info, "pr_title_hits": pr_hits[:5], "names_checked": [p for _, p in probes]}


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
            f"Upstream search (for your judgement, not a verdict): {c['screen']['novelty_pre']['info'] or 'nothing found'}; "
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
def surface_terms(a: Adapter, c: dict) -> list[str]:
    """Maps the candidate's free-text interaction surfaces onto the adapter's surface vocabulary."""
    kw = {t: re.compile(rx, re.I) for t, rx in a.extra.get("surface_keywords", {}).items()}
    text = " ; ".join(c.get("interaction_surfaces", []))
    return sorted(t for t, rx in kw.items() if rx.search(text)) if kw else \
        sorted({x.lower().strip() for x in c.get("interaction_surfaces", [])})


def _terms(c: dict) -> set:
    return set(c.get("surface_terms", c.get("interaction_surfaces", [])))


def _vec(c: dict) -> set:
    v = {"ph:" + c["predicted_phase"], "me:" + c["mechanism"], "ik:" + c["interface_kind"]}
    v |= {"is:" + t for t in _terms(c)}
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
        if len(_terms(c)) < 2:
            bad.append(f"{c['id']} has fewer than 2 interaction surfaces")
        if (c["predicted_phase"], c["mechanism"]) in occupied:
            bad.append(f"{c['id']} occupies an existing (phase, mechanism) cell")
        if ("idea", c.get("title")) in occupied:
            bad.append(f"{c['id']} was already built by an earlier run")
        if ("issue", (c.get("grounding") or {}).get("issue")) in occupied:
            bad.append(f"{c['id']} is grounded in an issue an earlier task already used")
    for i, x in enumerate(chosen):
        for y in chosen[i + 1:]:
            sx, sy = _terms(x), _terms(y)
            if sx and sy and len(sx & sy) > len(sx | sy) / 2:
                bad.append(f"{x['id']} and {y['id']} share more than half of their surfaces")
    return bad


def s4_select(a: Adapter, run: Run, cands: list[dict], n: int, seed: int, occupied: set, log=print) -> dict:
    out = run.stage_dir("s4")
    cached = read_json(out / "selection.json")
    if cached:
        return cached
    # Copies: the surface vocabulary is for selection only. The candidates handed to S5 must be the same
    # whether S4 ran now or came from its cache, or the recorded spec requests drift on replay.
    pool = [dict(c, surface_terms=surface_terms(a, c)) for c in cands if c["screen"]["passed"]]
    rng = random.Random(seed)
    tie = {c["id"]: rng.random() for c in pool}
    order = sorted(pool, key=lambda c: (-(c["screen"].get("verdict") or {}).get("realism", 0),
                                        c["grounding"].get("kind") != "issue", tie[c["id"]]))
    # Exhaustive over all n-subsets of the screened pool (a pool of 20 gives 15,504 subsets, well under a second).
    # Hard: the constraints of constraints_ok. Then, in order: at least 4 interface kinds (rule 3), at least 3
    # issue-grounded tasks (rule 7), the largest minimum pairwise distance, the highest total realism, the seed.
    import itertools

    def key(S):
        ik_n = len({c["interface_kind"] for c in S})
        gr = sum(1 for c in S if c["grounding"].get("kind") == "issue")
        md = min((_dist(x, y) for x, y in itertools.combinations(S, 2)), default=1.0)
        real = sum((c["screen"].get("verdict") or {}).get("realism", 0) for c in S)
        return (-min(4, ik_n), -min(3, gr), -round(md, 6), -real, sum(tie[c["id"]] for c in S))

    chosen = []
    for size in range(min(n, len(order)), 0, -1):
        feas = [S for S in itertools.combinations(order, size) if not constraints_ok(list(S), occupied, n)]
        if feas:
            chosen = list(min(feas, key=key))
            break
    # An idea an earlier run already built is never a spare either, so a backfill cannot build it twice.
    rest = [c for c in order if c not in chosen and ("idea", c.get("title")) not in occupied]
    # Spares, in rank order: a spare must keep every constraint when it replaces at least one chosen task,
    # so a drop can be backfilled without breaking the set. Fallback: the best remaining ones.
    def swappable(c):
        return any(not constraints_ok([x for x in chosen if x is not y] + [c], occupied, n) for y in chosen)
    spares = [c for c in rest if swappable(c)][:3]
    spares += [c for c in rest if c not in spares][:3 - len(spares)]
    ik = {c["interface_kind"] for c in chosen}
    grounded = sum(1 for c in chosen if c["grounding"].get("kind") == "issue")
    sel = {"n": n, "seed": seed, "chosen": [c["id"] for c in chosen], "spares": [c["id"] for c in spares],
           "rank": [c["id"] for c in order],
           "checks": {"distinct_mechanisms": len({c['mechanism'] for c in chosen}),
                      "distinct_phases": len({c['predicted_phase'] for c in chosen}),
                      "interface_kinds": len(ik), "issue_grounded": grounded,
                      "surface_union": sorted({t for c in chosen for t in _terms(c)}),
                      "surfaces": {c["id"]: c["surface_terms"] for c in chosen},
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
    """What earlier runs already shipped, written once when a run starts: the (phase, mechanism) cell of every
    VALID task (derived labels when present, else the candidate's) and its grounding issue as ["issue", n].
    Covers runs built from a hand-picked candidate file too."""
    occ = set()
    for rdir in sorted((ROOT / "runs").glob("*/")):
        if rdir.name == run_id:
            continue
        meta = read_json(rdir / "run.json", {})
        cands = {c["id"]: c for c in read_json(rdir / "s3" / "screened.json", [])}
        if meta.get("candidate_file") and (ROOT / meta["candidate_file"]).exists():
            c = read_json(ROOT / meta["candidate_file"])
            cands[c["id"]] = c
        for cid, rr in read_json(rdir / "results.json", {}).items():
            title = (cands.get(cid) or {}).get("title")
            if title and rr.get("status") in ("valid", "dropped", "invalid", "error"):
                occ.add(("idea", title))  # an idea an earlier run already built (or dropped) is not built again
            if rr.get("status") != "valid":
                continue
            lab = (rr.get("build") or {}).get("labels") or {}
            c = cands.get(cid, {})
            phase = lab.get("phase") or c.get("predicted_phase")
            mech = lab.get("mechanism") or c.get("mechanism")
            if phase and mech:
                occ.add((phase, mech))
            issue = (c.get("grounding") or {}).get("issue")
            if issue:
                occ.add(("issue", issue))
    return [list(x) for x in sorted(occ, key=str)]
