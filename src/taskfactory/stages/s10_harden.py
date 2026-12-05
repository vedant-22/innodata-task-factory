"""S10 harden, in the architecture's order: G9, T1, T3, G13 solver A, G10, G11, G14, T2.
Runs on a packaged VALID task. Model calls: adversary (T3) and blind solver A (G13), both recorded."""
from __future__ import annotations

import json
from pathlib import Path

from ..config import Adapter
from ..gates import hardening, patch_hygiene
from ..packager import tests_of
from ..prompts import render
from ..util import read_json, write_json
from .. import workspace

ADV_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["variants"], "properties": {
    "variants": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                 "required": ["requirement", "description", "edits"],
                 "properties": {"requirement": {"type": "string"}, "description": {"type": "string"},
                                "edits": {"type": "array", "items": {
                                    "type": "object", "additionalProperties": False,
                                    "required": ["file", "search", "replace"],
                                    "properties": {"file": {"type": "string"}, "search": {"type": "string"},
                                                   "replace": {"type": "string"}}}}}}}}}


def t3_adversary(a: Adapter, ml, roles, run_id, key, image, tests, spec, instruction, patch, req_map, log=print):
    ref = workspace.fresh(a, run_id, key, "t3-ref")
    workspace.apply_patch(ref, patch)
    files = "\n\n".join(f"## {p}\n```python\n{(ref / p).read_text()}\n```" for p in patch_hygiene.split_files(patch))
    prompt = render("adversary", max_variants=6, instruction=instruction, patch=patch, files=files)
    cfg = roles["adversary"]
    req = {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "prompt": prompt,
           "system": "You write plausible wrong implementations. Answer only through the JSON schema.",
           "schema": ADV_SCHEMA}
    res = ml.call("adversary", key, "variants", 1, req)
    out = []
    for i, v in enumerate(res.output["variants"][:6], 1):
        tree = workspace.fresh(a, run_id, key, "t3")
        workspace.apply_patch(tree, patch)
        ok, why = True, ""
        for e in v["edits"]:
            fp = tree / e["file"]
            if not fp.exists() or fp.read_text().count(e["search"]) != 1:
                ok, why = False, f"search text not found exactly once in {e['file']}"
                break
            fp.write_text(fp.read_text().replace(e["search"], e["replace"], 1))
        if ok:
            try:
                for p in patch_hygiene.split_files(patch):
                    compile((tree / p).read_text(), p, "exec")
            except SyntaxError as se:
                ok, why = False, f"does not compile: {se.msg}"
        if not ok:
            out.append({"variant": i, "requirement": v["requirement"], "description": v["description"],
                        "status": "invalid", "why": why})
            continue
        g = hardening.grade_mutant(image, tests, hardening._tree_diff(tree))
        linked = set(req_map.get(v["requirement"], []))
        by_linked = bool(linked & set(g["feature_not_passed"]))
        out.append({"variant": i, "requirement": v["requirement"], "description": v["description"],
                    "status": "graded", "killed_by_linked_test": by_linked, **g})
        log(f"    T3 variant {i} ({v['requirement']}): reward={g['reward']} linked_kill={by_linked}")
    valid = [x for x in out if x["status"] == "graded"]
    survivors = [x for x in valid if not x["killed"]]
    unlinked = [x for x in valid if x["killed"] and not x["killed_by_linked_test"]]
    return {"passed": len(valid) >= 3 and not survivors and not unlinked, "valid_variants": len(valid),
            "invalid_variants": len(out) - len(valid), "survivors": len(survivors),
            "killed_not_by_linked_test": len(unlinked), "variants": out, "meta": res.meta}


def g13_blind(a: Adapter, ml, roles, run_id, key, image, tests, instruction, ref_patch, solver="blind_solver_a",
              attempt=1, log=print):
    tree = workspace.fresh(a, run_id, key, solver)
    prompt = render("blind_solver", repo_slug=a.repo_slug, base_ref=a.base_ref,
                    source_paths=", ".join(a.source_paths), instruction=instruction)
    cfg = roles[solver]
    req = {"mode": "agent", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Edit,Write,Glob,Grep",
           "system": "You are a software engineer solving a feature request. You edit files with your tools.",
           "prompt": prompt, "base_commit": a.base_commit}
    res = ml.call(solver, key, "solve", attempt, req, cwd=tree)
    patch, dropped = patch_hygiene.restrict(res.output["diff"], a.source_paths)
    chk = workspace.fresh(a, run_id, key, solver + "-check")
    okp, _ = workspace.apply_patch(chk, patch) if patch.strip() else (False, "")
    g5 = patch_hygiene.check(patch, workspace.base_checkout(a), chk if okp else None, a.source_paths,
                             min_lines=1, max_lines=2000, max_files=20)
    g = hardening.grade_mutant(image, tests, patch) if patch.strip() else {"reward": 0.0, "feature_not_passed": []}
    outside = res.meta.get("outside_paths", [])
    hard_g5 = [f for f in g5 if "grader-internal" in f or "dangerous" in f or "apply" in f]
    passed = g.get("reward") == 1.0 and not hard_g5 and not outside
    log(f"    G13 {solver}: reward={g.get('reward')} outside_paths={len(outside)} g5={hard_g5}")
    return {"passed": passed, "solver": solver, "model": cfg["model"], "reward": g.get("reward"),
            "feature_not_passed": g.get("feature_not_passed"), "g5_findings": g5, "outside_paths": outside,
            "similarity_to_reference": hardening.similarity(patch, ref_patch), "patch": patch,
            "dropped_files": dropped, "meta": {k: v for k, v in res.meta.items() if k != "final"}}


def run(a: Adapter, ml, roles, run_id: str, key: str, image: str, pkg: Path, spec: dict, ev: Path,
        issue: int | None = None, steps=("G9", "T1", "T3", "G13", "G10", "G11", "G14", "T2"), log=print) -> dict:
    tests = tests_of(pkg)
    instruction = (pkg / "instruction.md").read_text()
    patch = (pkg / "solution" / "solution.patch").read_text()
    f2p = json.loads((pkg / "tests" / "fail_to_pass.json").read_text())
    req_map = json.loads((pkg / "tests" / "requirements_map.json").read_text())
    test_file = next(p for p in (pkg / "tests").glob("test_*.py"))
    test_code = test_file.read_text()
    out = read_json(ev / "hardening.json", {})
    from .s7_tests import new_names
    for step in steps:
        if step in out:
            continue
        log(f"  S10 {step}")
        if step == "G9":
            out[step] = hardening.g9_traceability(spec, req_map, f2p)
        elif step == "T1":
            out[step] = hardening.t1_hunk_revert(a, run_id, key, image, tests, patch, log=log)
        elif step == "T3":
            out[step] = t3_adversary(a, ml, roles, run_id, key, image, tests, spec, instruction, patch, req_map, log)
        elif step == "G13":
            out[step] = g13_blind(a, ml, roles, run_id, key, image, tests, instruction, patch, log=log)
            write_json(ev / "blind" / "solver_a.json", {k: v for k, v in out[step].items() if k != "patch"})
            (ev / "blind" / "solver_a.patch").write_text(out[step]["patch"])
        elif step == "G13B":
            res = [g13_blind(a, ml, roles, run_id, key, image, tests, instruction, patch, "blind_solver_b", i, log)
                   for i in (1, 2)]
            out[step] = {"report_only": True, "runs": [{k: v for k, v in r.items() if k != "patch"} for r in res],
                         "rewards": [r["reward"] for r in res]}
        elif step == "G10":
            out[step] = hardening.g10_closure(instruction, patch, test_code, new_names(spec))
        elif step == "G11":
            out[step] = hardening.g11_leak(instruction, patch, test_code, _issue_text(a, issue))
        elif step == "G14":
            out[step] = hardening.g14_novelty_post(a, image, tests, log=log)
        elif step == "T2":
            out[step] = hardening.t2_ast_mutants(a, run_id, key, image, tests, patch, log=log)
        write_json(ev / "hardening.json", out)
    return out


def _issue_text(a: Adapter, issue: int | None) -> str:
    """Body and comments of the grounding issue, from the snapshot (code blocks are compared in G11)."""
    if not issue:
        return ""
    from ..util import ROOT
    for line in (ROOT / a.demand_snapshot).read_text().splitlines():
        rec = json.loads(line)
        if rec["number"] == issue:
            return rec["body"] + "\n" + "\n".join(c["body"] for c in rec["comments"])
    return ""
