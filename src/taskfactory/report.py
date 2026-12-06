"""S11 report: one report.json (the only source of numbers), REPORT.md and evidence/index.html rendered from it.

Reads the published set (outputs/<set>/), the runs it came from (ledgers, results, cassettes) and the
selfcheck results. Writes nothing into task packages."""
from __future__ import annotations

import html
import json
import platform
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from .config import Adapter
from .util import ROOT, read_json, write_json, write_text

S10_GATES = ["G9", "T1", "T3", "G13", "G10", "G11", "G14"]
GATE_NAMES = {
    "G0": "suite passes 3 times offline at base", "G1G2": "screen: feature not bug fix, not upstream, grounded",
    "G3": "selection: distinct phases, mechanisms, interfaces", "G4": "spec lint (no file hints, testable)",
    "G4b": "spec examples run on base and reference", "G5": "patch hygiene", "G6": "test hygiene",
    "G7": "F2P and P2P agree over 3 repeats", "G8": "organiser's Harbor commands, arm64 and amd64",
    "G15": "5 + 5 repeats identical", "G9": "every requirement has a test", "T1": "hunk-revert mutants killed",
    "T3": "requirement-targeted wrong implementations killed", "G13": "blind solve from instruction.md only",
    "G10": "tests use no unstated names or literals", "G11": "no answer leaked into the instruction",
    "G14": "0 feature tests pass on any upstream head", "T2": "AST mutants (report only)",
}
USES = [
    {"use": "pick a model", "how": "run any agent on the packages with `harbor run -a <agent>` and compare rewards",
     "artifact": "outputs/<set>/tasks/"},
    {"use": "train an agent", "how": "each package is a verifiable environment with a 0 to 1 reward",
     "artifact": "tests/test.sh and the grader in each package"},
    {"use": "track quality across releases", "how": "point the adapter at the next release and rerun",
     "artifact": "adapters/{adapter}.yaml"},
]


def _jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _versions() -> dict:
    def v(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
        except Exception:  # noqa: BLE001
            return "unknown"
    return {"harbor": v(["harbor", "--version"]), "docker": v(["docker", "version", "--format", "{{.Server.Version}}"]),
            "claude_code": v(["claude", "--version"]), "python": platform.python_version(),
            "host": f"{platform.system()} {platform.machine()}"}


def _short(x, n=220) -> str:
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s if len(s) <= n else s[:n - 3] + "..."


def task_row(set_dir: Path, ship: dict, model_led: list[dict]) -> dict:
    tid = ship["task_id"]
    ev = set_dir / "evidence" / tid
    pkg = set_dir / "tasks" / tid
    build = read_json(ev / "build.json", {})
    labels = read_json(ev / "labels.json", {})
    spec = read_json(ev / "spec.json", {})
    matrix = read_json(ev / "matrix.json", {})
    hard = read_json(ev / "hardening.json", {})
    runs = (matrix.get("g8") or {}).get("runs", [])
    run_meta = read_json(ROOT / "cassettes" / ship["run_id"] / "run.json", {})

    def rewards(agent, arch):
        return [r["reward"] for r in runs if r["agent"] == agent and r["arch"] == arch]
    f2p = json.loads((pkg / "tests" / "fail_to_pass.json").read_text())
    p2p = json.loads((pkg / "tests" / "pass_to_pass.json").read_text())
    valid = bool(matrix.get("valid"))
    t1, t2, t3 = hard.get("T1") or {}, hard.get("T2") or {}, hard.get("T3") or {}
    blind = hard.get("G13") or {}
    s10 = {g: (hard.get(g) or {}).get("passed") for g in S10_GATES}
    verified = valid and all(s10.get(g) for g in S10_GATES)
    calls = [e for e in model_led if e.get("event") == "call" and e.get("task") == ship["candidate"]]
    declared = labels.get("declared") or {}
    t3_valid = t3.get("valid_variants")
    return {
        "task_id": tid, "run_id": ship["run_id"], "batch": run_meta.get("batch"), "seed": run_meta.get("seed"),
        "candidate": ship["candidate"], "title": spec.get("title"), "task_kind": spec.get("task_kind"),
        "phase": labels.get("phase"), "mechanism": labels.get("mechanism"), "interface_kind": labels.get("interface_kind"),
        "difficulty": labels.get("difficulty"),
        "declared": {"phase": declared.get("predicted_phase"), "mechanism": declared.get("mechanism"),
                     "interface_kind": declared.get("interface_kind")},
        "requirements": len(spec.get("requirements", [])),
        "interaction_requirements": sum(1 for r in spec.get("requirements", []) if r["kind"] == "interaction"),
        "examples": len(spec.get("examples", [])),
        "f2p": len(f2p), "p2p": len(p2p),
        "nop_arm64": rewards("nop", "native"), "oracle_arm64": rewards("oracle", "native"),
        "nop_amd64": rewards("nop", "amd64"), "oracle_amd64": rewards("oracle", "amd64"),
        "lint_clean": (matrix.get("g8") or {}).get("lint", {}).get("clean"),
        "flake_ok": (matrix.get("g15") or {}).get("passed"), "parity_ok": (matrix.get("parity") or {}).get("ok"),
        "t1": {"graded": t1.get("graded"), "killed": t1.get("killed"), "passed": t1.get("passed")},
        "t3": {"valid": t3_valid, "survivors": t3.get("survivors"), "passed": t3.get("passed"),
               "killed": (t3_valid - (t3.get("survivors") or 0)) if t3_valid is not None else None,
               "variants": [{"requirement": v.get("requirement"), "description": v.get("description"),
                             "status": v.get("status"), "reward": v.get("reward"), "killed": v.get("killed")}
                            for v in t3.get("variants", [])]},
        "t2": {"graded": t2.get("graded"), "killed": t2.get("killed"), "f2p_kill_rate": t2.get("f2p_kill_rate")},
        "blind_a": {"reward": blind.get("reward"), "passed": blind.get("passed"), "model": blind.get("model"),
                    "similarity": blind.get("similarity_to_reference")},
        "novelty": {"passed": (hard.get("G14") or {}).get("passed"),
                    "heads": {k: v.get("feature_passed") for k, v in ((hard.get("G14") or {}).get("heads") or {}).items()}},
        "s10": s10,
        "repair_calls": build.get("repair_calls"), "attempts": build.get("attempts"),
        "active_minutes": build.get("active_minutes"),
        "model_calls": len(calls), "cost_usd": round(sum(e.get("cost_usd") or 0 for e in calls), 2),
        "status": "VERIFIED" if verified else ("VALID" if valid else "NOT VALID"),
    }


def build(a: Adapter, set_dir: Path, run_ids: list[str]) -> dict:
    shipped = read_json(set_dir / "shipped.json", [])
    model_led = {rid: _jsonl(ROOT / "runs" / rid / "ledger_model.jsonl") for rid in run_ids}
    rows = [task_row(set_dir, s, model_led.get(s["run_id"], [])) for s in shipped]
    funnel = defaultdict(int)
    gate_stats: dict = defaultdict(lambda: {"evaluations": 0, "fired": 0, "examples": []})
    cost = 0.0
    calls = 0
    model_seconds = 0.0
    infra = Counter()
    agent_calls = 0
    per_run = {}
    for rid in run_ids:
        rdir = ROOT / "runs" / rid
        for e in _jsonl(rdir / "ledger.jsonl"):
            if e.get("event") != "gate":
                continue
            g = gate_stats[e["gate"]]
            g["evaluations"] += 1
            if not e.get("passed"):
                g["fired"] += 1
                if len(g["examples"]) < 3:
                    g["examples"].append({"run": rid, "task": e.get("task"), "attempt": e.get("attempt"),
                                          "finding": _short(e.get("detail"))})
        for e in model_led.get(rid, []):
            if e.get("event") == "call":
                calls += 1
                cost += e.get("cost_usd") or 0
                model_seconds += e.get("seconds") or 0
            elif e.get("event") == "infra_error":
                infra[e.get("kind") or "other"] += 1
        res = read_json(rdir / "results.json", {})
        cands = read_json(rdir / "s3" / "screened.json", [])
        sel = read_json(rdir / "s4" / "selection.json", {})
        meta = read_json(rdir / "run.json", {})
        st = Counter(r.get("status") for r in res.values())
        pooled = bool(meta.get("pool_from"))
        per_run[rid] = {"batch": meta.get("batch"), "seed": meta.get("seed"), "pool_from": meta.get("pool_from"),
                        "candidates": len(cands), "screened_pass": sum(1 for c in cands if c["screen"]["passed"]),
                        "selected": len(sel.get("chosen", [])), "spares": len(sel.get("spares", [])),
                        "built": len(res), "statuses": dict(st)}
        if not pooled:      # a pooled batch reuses another run's ideas, so they are counted once
            funnel["candidates"] += len(cands)
            funnel["screened_pass"] += per_run[rid]["screened_pass"]
        funnel["started"] += len(res)
        funnel["valid"] += st.get("valid", 0)
        funnel["dropped"] += st.get("dropped", 0) + st.get("invalid", 0) + st.get("error", 0)
        for cas in (ROOT / "cassettes" / rid).rglob("*.json"):
            try:
                rec = json.loads(cas.read_text())
                if isinstance(rec, dict) and (rec.get("request") or {}).get("mode") == "agent":
                    agent_calls += 1
            except ValueError:
                pass
    # S10 gates count per shipped task. A finding on a task that already passed the organiser's matrix is
    # "caught after the matrix": the case the extra gates exist for.
    caught_after = []
    for r in rows:
        for g in S10_GATES:
            v = r["s10"].get(g)
            if v is None:
                continue
            st = gate_stats[g]
            st["evaluations"] += 1
            if not v:
                st["fired"] += 1
                if r["nop_arm64"] and r["oracle_arm64"]:
                    caught_after.append({"task": r["task_id"], "gate": g})
                if len(st["examples"]) < 3:
                    st["examples"].append({"task": r["task_id"], "finding": f"{g} did not pass"})
    verified = sum(1 for r in rows if r["status"] == "VERIFIED")
    valid = sum(1 for r in rows if r["status"] != "NOT VALID")
    selfcheck = read_json(ROOT / "evidence" / "selfcheck_runner.json", [])
    gate_canaries = read_json(ROOT / "evidence" / "selfcheck_gates.json", [])
    s10_done = {g: sum(1 for r in rows if r["s10"].get(g) is not None) for g in S10_GATES}
    t1_graded = sum(r["t1"]["graded"] or 0 for r in rows)
    t3_valid = sum(r["t3"]["valid"] or 0 for r in rows)
    rep = {
        "set": set_dir.name, "repo": a.repo_slug, "base_commit": a.base_commit, "base_ref": a.base_ref,
        "versions": _versions(), "tasks": rows,
        "counts": {"shipped": len(rows), "valid": valid, "verified": verified,
                   "f2p_total": sum(r["f2p"] for r in rows), "p2p_per_task": max((r["p2p"] for r in rows), default=0),
                   "batches": len({r["batch"] for r in rows}),
                   "distinct_phases": len({r["phase"] for r in rows}),
                   "distinct_mechanisms": len({r["mechanism"] for r in rows}),
                   "distinct_interface_kinds": len({r["interface_kind"] for r in rows}),
                   "amd64_checked": sum(1 for r in rows if r["nop_amd64"] and r["oracle_amd64"]),
                   "harbor_runs": sum(len(r["nop_arm64"]) + len(r["oracle_arm64"]) + len(r["nop_amd64"]) +
                                      len(r["oracle_amd64"]) for r in rows)},
        "s10_coverage": s10_done,
        "mutation": {"t1_graded": t1_graded, "t1_killed": sum(r["t1"]["killed"] or 0 for r in rows),
                     "t3_valid": t3_valid, "t3_killed": sum(r["t3"]["killed"] or 0 for r in rows)},
        "funnel": dict(funnel), "runs": per_run,
        "gates": {g: {"name": GATE_NAMES.get(g, g), **dict(v)} for g, v in sorted(gate_stats.items())},
        "caught_after_matrix": {"count": len(caught_after), "items": caught_after},
        "canaries": {"runner": {"total": len(selfcheck), "ok": sum(1 for x in selfcheck if x.get("ok")),
                                "items": [{"canary": x["canary"], "what": x["what"],
                                           "expected": x["expected"].get("reward"),
                                           "observed": x["observed"].get("reward"),
                                           "tamper_flag": x["observed"].get("tamper_suspected"), "ok": x["ok"]}
                                          for x in selfcheck]},
                     "gates": {"total": len(gate_canaries), "ok": sum(1 for x in gate_canaries if x.get("ok")),
                               "items": gate_canaries}},
        "impact": {
            "model_calls": calls, "agent_calls": agent_calls, "infra_waits": dict(infra),
            "model_minutes": round(model_seconds / 60, 1),
            "cost_usd_list_price_equivalent": round(cost, 2),
            "cost_note": "API list-price equivalent reported by Claude Code. The run used a subscription.",
            "cost_per_valid_task_usd": round(cost / max(1, valid), 2),
            "cost_per_verified_task_usd": round(cost / verified, 2) if verified else None,
            "active_minutes_per_task": round(sum(r["active_minutes"] or 0 for r in rows) / max(1, len(rows)), 1),
            "model_calls_per_task": round(calls / max(1, len(rows)), 1),
            "yield_valid_over_started": round(funnel["valid"] / max(1, funnel["started"]), 2),
            "projection_100_tasks_usd": {"value": round(cost / max(1, valid) * 100),
                                         "note": "assumption: the cost per valid task of this set stays the same"},
            "uses": [{**u, "artifact": u["artifact"].format(adapter=a.name)} for u in USES],
        },
        "diversity": read_json(set_dir / "diversity.json", {}),
        "replay": read_json(set_dir / "replay_summary.json", {}) or latest_replay(set_dir, [s["task_id"] for s in shipped]),
        "verify": read_json(set_dir / "verify_summary.json", {}) or latest_verify([s["task_id"] for s in shipped]),
    }
    write_json(set_dir / "report.json", rep)
    write_text(set_dir / "REPORT.md", render_md(rep))
    write_text(set_dir / "evidence" / "index.html", render_html(rep, set_dir))
    return rep


def latest_replay(set_dir: Path, ids: list[str]) -> dict:
    """Newest replay result for every shipped task, taken from outputs-replay/<stamp>/replay_summary.json."""
    found: dict[str, tuple[bool, str, int]] = {}
    for d in sorted((ROOT / "outputs-replay").glob("2*/replay_summary.json"), reverse=True):
        js = read_json(d, {})
        for line in js.get("lines", []):
            tid, _, res = line.strip().partition(": ")
            if tid in ids and tid not in found:
                found[tid] = (res == "identical", d.parent.name, js.get("drift", 0))
    if not found:
        return {}
    runs = sorted({v[1] for v in found.values()})
    drift = sum(read_json(ROOT / "outputs-replay" / r / "replay_summary.json", {}).get("drift", 0) for r in runs)
    return {"identical": sum(v[0] for v in found.values()), "total": len(ids), "drift": drift,
            "covered": len(found), "runs": [f"outputs-replay/{r}" for r in runs]}


def latest_verify(ids: list[str]) -> dict:
    """Newest `make verify` row for every shipped task, taken from jobs/verify-<stamp>/summary.json."""
    found: dict[str, dict] = {}
    for f in sorted((ROOT / "jobs").glob("verify-*/summary.json"), reverse=True):
        for r in read_json(f, []):
            if r.get("task") in ids and r["task"] not in found:
                found[r["task"]] = {**r, "job": f.parent.name}
    if not found:
        return {}
    return {"ok": sum(1 for r in found.values() if r.get("ok")), "total": len(ids), "covered": len(found),
            "jobs": sorted({r["job"] for r in found.values()})}


def _fmt(xs):
    return ", ".join(f"{x:.1f}" for x in xs) if xs else "-"


def _t1(r):
    return f"{r['t1']['killed']} of {r['t1']['graded']}" if r["t1"]["graded"] is not None else "not run"


def _t3(r):
    return f"{r['t3']['killed']} of {r['t3']['valid']}" if r["t3"]["valid"] is not None else "not run"


def _blind(r):
    b = r["blind_a"]
    return "not run" if b["reward"] is None else f"{b['reward']:.2f}"


def _nov(r):
    n = r["novelty"]
    if n["passed"] is None:
        return "not run"
    return f"{'pass' if n['passed'] else 'FAIL'} ({len(n['heads'])} heads)"


def render_md(rep: dict) -> str:
    v = rep["versions"]
    c = rep["counts"]
    lines = [f"# Task set {rep['set']}", "",
             f"Repository {rep['repo']} at {rep['base_ref']} (`{rep['base_commit']}`). Harbor {v['harbor']}, Docker "
             f"{v['docker']}, Claude Code {v.get('claude_code')}, {v['host']}.", "",
             f"{c['shipped']} tasks shipped. {c['valid']} VALID (organiser's nop 0.0 and oracle 1.0). "
             f"{c['verified']} VERIFIED (VALID plus every S10 gate, including a blind solve).", "",
             "| Task | Batch | Phase | Mechanism | Interface | F2P | P2P | nop arm64 | oracle arm64 | nop amd64 | "
             "oracle amd64 | T1 hunks killed | T3 wrong impls killed | Blind solve | Novelty | Status |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["tasks"]:
        lines.append(f"| {r['task_id']} | {r['batch']} | {r['phase']} | {r['mechanism']} | {r['interface_kind']} | "
                     f"{r['f2p']} | {r['p2p']} | {_fmt(r['nop_arm64'])} | {_fmt(r['oracle_arm64'])} | "
                     f"{_fmt(r['nop_amd64'])} | {_fmt(r['oracle_amd64'])} | {_t1(r)} | {_t3(r)} | {_blind(r)} | "
                     f"{_nov(r)} | {r['status']} |")
    f = rep["funnel"]
    lines += ["", "## Funnel", "",
              f"Ideas {f.get('candidates', 0)}, passed screening {f.get('screened_pass', 0)}, tasks started "
              f"{f.get('started', 0)}, VALID {f.get('valid', 0)}, dropped {f.get('dropped', 0)}.", ""]
    for rid, pr in rep["runs"].items():
        lines.append(f"- `{rid}` (batch {pr['batch']}, seed {pr['seed']}"
                     f"{', ideas reused from ' + pr['pool_from'] if pr.get('pool_from') else ''}): "
                     f"selected {pr['selected']}, built {pr['built']}, statuses {pr['statuses']}")
    lines += ["", "## Guards and their canaries", "",
              "Each canary is a known-bad input the guard must reject. `make selfcheck` reruns them.", "",
              "| Canary | What it tries | Expected reward | Observed | Tamper flag | OK |", "|---|---|---|---|---|---|"]
    for x in rep["canaries"]["runner"]["items"]:
        lines.append(f"| {x['canary']} | {x['what']} | {x['expected']} | {x['observed']} | {x['tamper_flag']} | "
                     f"{'yes' if x['ok'] else 'NO'} |")
    if rep["canaries"]["gates"]["items"]:
        lines += ["", "| Gate | Known-bad input | Verdict expected | Verdict observed | OK |", "|---|---|---|---|---|"]
        for x in rep["canaries"]["gates"]["items"]:
            lines.append(f"| {x['gate']} | {x['input']} | {x['expected']} | {x['observed']} | "
                         f"{'yes' if x['ok'] else 'NO'} |")
    lines += ["", "## Gate firings on real candidates", "",
              "| Gate | What it checks | Evaluations | Fired | Example finding |", "|---|---|---|---|---|"]
    for g, s in rep["gates"].items():
        ex = s["examples"][0] if s["examples"] else None
        exs = f"{ex.get('task')}: {ex['finding']}".replace("|", "/") if ex else ""
        lines.append(f"| {g} | {s['name']} | {s['evaluations']} | {s['fired']} | {exs} |")
    cam = rep["caught_after_matrix"]
    lines += ["", f"Caught after the matrix (S10 findings on tasks that had already passed the organiser's commands): "
              f"{cam['count']}." + ("" if cam["count"] else " The S10 gates still have to reject their canaries above."), ""]
    im = rep["impact"]
    lines += ["## What it costs and what you get", "",
              f"{im['model_calls']} model calls ({im['agent_calls']} agent runs), {im['model_minutes']} model minutes. "
              f"{im['cost_usd_list_price_equivalent']} USD in total, {im['cost_per_valid_task_usd']} USD per VALID task"
              + (f", {im['cost_per_verified_task_usd']} USD per VERIFIED task" if im["cost_per_verified_task_usd"] else "")
              + f". {im['cost_note']} The total includes every repair and rebuild.", "",
              f"Scale projection: about {im['projection_100_tasks_usd']['value']} USD for 100 tasks "
              f"({im['projection_100_tasks_usd']['note']}).", "", "Uses:", ""]
    for u in im["uses"]:
        lines.append(f"- {u['use']}: {u['how']} (`{u['artifact']}`)")
    lines += ["", "## Re-check it yourself (no key needed)", "", "```",
              "make verify      # official nop and oracle on every task",
              "make selfcheck   # canaries, including nine cheat patches",
              "make replay      # rebuild every package from the recorded model answers", "```", ""]
    return "\n".join(lines)


def _div_html(div: dict, e) -> str:
    """Diversity as a short summary and one table row per task. The raw numbers stay in diversity.json."""
    d, fp, cos = div.get("distinct", {}), div.get("footprint", {}), div.get("instruction_cosine", {})
    by_batch = div.get("label_violations_by_batch", {})
    viol = "; ".join(f"{e(r)}: {e(', '.join(v)) if v else 'none'}" for r, v in by_batch.items()) or "none"
    rows = "".join(f"<tr><td>{e(t)}</td><td>{e(x['predicted_phase'])}</td><td>{e(x['mechanism'])}</td>"
                   f"<td>{e(x['interface_kind'])}</td><td>{len(x.get('interaction_surfaces', []))}</td></tr>"
                   for t, x in div.get("derived_labels", {}).items())
    return (f"<p>Labels derived from the finished patches: {d.get('phases')} phases, {d.get('mechanisms')} mechanisms, "
            f"{d.get('interface_kinds')} interface kinds, {d.get('surfaces_union')} distinct interaction surfaces. "
            f"Repeats of derived labels inside a batch: {viol}. "
            f"Execution footprint overlap (Jaccard): largest pair {fp.get('max_pair')}, median {fp.get('median_pair')}, "
            f"against the banner canary pair {fp.get('banner_pair_jaccard')}. "
            f"Largest instruction text similarity (cosine): {cos.get('max')}. Raw numbers: diversity.json.</p>"
            f"<table><tr><th>Task</th><th>Phase</th><th>Mechanism</th><th>Interface</th><th>Surfaces</th></tr>{rows}</table>")


def render_html(rep: dict, set_dir: Path) -> str:
    e = lambda x: html.escape(str(x))  # noqa: E731
    c = rep["counts"]
    im = rep["impact"]
    task_rows = "".join(
        f"<tr><td><a href='#{e(r['task_id'])}'>{e(r['task_id'])}</a></td><td>{e(r['batch'])}</td><td>{e(r['phase'])}</td>"
        f"<td>{e(r['mechanism'])}</td><td>{e(r['interface_kind'])}</td><td>{r['f2p']}</td><td>{r['p2p']}</td>"
        f"<td>{e(_fmt(r['nop_arm64']))}</td><td>{e(_fmt(r['oracle_arm64']))}</td><td>{e(_fmt(r['nop_amd64']))}</td>"
        f"<td>{e(_fmt(r['oracle_amd64']))}</td><td>{e(_t1(r))}</td><td>{e(_t3(r))}</td><td>{e(_blind(r))}</td>"
        f"<td>{e(_nov(r))}</td><td class='{e(r['status'])}'>{e(r['status'])}</td></tr>"
        for r in rep["tasks"])
    can = "".join(f"<tr><td>{e(x['canary'])}</td><td>{e(x['what'])}</td><td>{e(x['expected'])}</td>"
                  f"<td>{e(x['observed'])}</td><td>{e(x['tamper_flag'])}</td><td>{'yes' if x['ok'] else 'NO'}</td></tr>"
                  for x in rep["canaries"]["runner"]["items"])
    gcan = "".join(f"<tr><td>{e(x['gate'])}</td><td>{e(x['input'])}</td><td>{e(x['expected'])}</td>"
                   f"<td>{e(x['observed'])}</td><td>{'yes' if x['ok'] else 'NO'}</td></tr>"
                   for x in rep["canaries"]["gates"]["items"])
    gates = "".join(
        f"<tr><td>{e(g)}</td><td>{e(s['name'])}</td><td>{s['evaluations']}</td><td>{s['fired']}</td>"
        f"<td>{'<br>'.join(e(str(x.get('task')) + ': ' + x['finding']) for x in s['examples'][:2])}</td></tr>"
        for g, s in rep["gates"].items())
    mut = ""
    for r in rep["tasks"]:
        vs = "".join(f"<li>{e(v['requirement'])}: {e(v['description'])} <b>{'killed' if v['killed'] else e(v['status'])}"
                     f"</b> (reward {e(v['reward'])})</li>" for v in r["t3"]["variants"])
        mut += (f"<h3 id='{e(r['task_id'])}'>{e(r['task_id'])}</h3><p>{e(r['title'])}</p>"
                f"<p>Declared: {e(r['declared'])}. Derived from the patch: phase {e(r['phase'])}, mechanism "
                f"{e(r['mechanism'])}, interface {e(r['interface_kind'])}.</p>"
                f"<p>{r['requirements']} requirements ({r['interaction_requirements']} interaction), {r['examples']} "
                f"examples, {r['f2p']} F2P tests, {r['p2p']} P2P tests. T1 {e(_t1(r))}. T2 AST mutants "
                f"{e(r['t2'])}. Novelty heads (feature tests passing): {e(r['novelty']['heads'])}. "
                f"Model calls {r['model_calls']}, repair calls {e(r['repair_calls'])}.</p>"
                f"<p>Package: <a href='../tasks/{e(r['task_id'])}/instruction.md'>instruction.md</a>, "
                f"<a href='{e(r['task_id'])}/'>evidence</a>.</p>"
                + (f"<p>T3 wrong implementations:</p><ul>{vs}</ul>" if vs else ""))
    div = rep.get("diversity") or {}
    div_html = _div_html(div, e) if div else "<p>Not computed for this set.</p>"
    runs = "".join(f"<li>{e(rid)}: batch {e(p['batch'])}, seed {e(p['seed'])}, selected {p['selected']}, built "
                   f"{p['built']}, " + e(", ".join(f"{k} {v}" for k, v in p['statuses'].items())) + "</li>" for rid, p in rep["runs"].items())
    f = rep["funnel"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(rep['set'])}</title>
<style>body{{font:15px/1.5 -apple-system,Segoe UI,sans-serif;max-width:1240px;margin:2rem auto;padding:0 1rem;color:#1d2433}}
table{{border-collapse:collapse;width:100%;margin:1rem 0;font-size:13px}}td,th{{border-bottom:1px solid #d8dde6;padding:.3rem .45rem;text-align:left;vertical-align:top}}
th{{background:#eef1f5}}code,pre{{background:#f3f5f8;padding:0 .25rem}}pre{{padding:.6rem;overflow:auto;font-size:12px}}
.VERIFIED{{color:#0a6b2e;font-weight:600}}.VALID{{color:#1d4f91;font-weight:600}}h2{{margin-top:2.2rem;border-bottom:2px solid #1d2433}}
.big{{display:flex;gap:2rem;margin:1rem 0}}.big div{{font-size:13px}}.big b{{display:block;font-size:28px}}</style></head><body>
<h1>Coding task factory: task set {e(rep['set'])}</h1>
<p>{e(rep['repo'])} at {e(rep['base_ref'])}, commit <code>{e(rep['base_commit'])}</code>. Harbor {e(rep['versions']['harbor'])},
Docker {e(rep['versions']['docker'])}. Every number on this page comes from <code>report.json</code>.</p>
<div class="big"><div><b>{c['shipped']}</b>tasks shipped</div><div><b>{c['valid']}</b>VALID (nop 0.0, oracle 1.0)</div>
<div><b>{c['verified']}</b>VERIFIED (all gates + blind solve)</div><div><b>{c['harbor_runs']}</b>official Harbor runs</div>
<div><b>{rep['canaries']['runner']['ok']} of {rep['canaries']['runner']['total']}</b>grader canaries score as expected</div></div>
<h2>Results</h2><table><tr><th>Task</th><th>Batch</th><th>Phase (derived)</th><th>Mechanism</th><th>Interface</th><th>F2P</th><th>P2P</th>
<th>nop arm64</th><th>oracle arm64</th><th>nop amd64</th><th>oracle amd64</th><th>T1 hunks killed</th><th>T3 wrong impls killed</th>
<th>Blind solve</th><th>Novelty</th><th>Status</th></tr>{task_rows}</table>
<p>Re-check without a key: <code>make verify</code> (organiser's commands), <code>make replay</code> (rebuild every package byte for byte),
<code>make selfcheck</code> (canaries).</p>
<h2>Guards and canaries</h2><p>Eight cheat patches, one hang and five normal cases against the hardened grader. Each must get exactly the expected reward.</p>
<table><tr><th>Canary</th><th>What it tries</th><th>Expected</th><th>Observed</th><th>Tamper flag</th><th>OK</th></tr>{can}</table>
{('<table><tr><th>Gate</th><th>Known-bad input</th><th>Expected</th><th>Observed</th><th>OK</th></tr>' + gcan + '</table>') if gcan else ''}
<h2>Gate firings on real candidates</h2><table><tr><th>Gate</th><th>Checks</th><th>Evaluations</th><th>Fired</th><th>Examples</th></tr>{gates}</table>
<p>Caught after the organiser's matrix: {rep['caught_after_matrix']['count']}.</p>
<h2>Funnel and repeat generation</h2><p>Ideas {f.get('candidates', 0)}, passed screening {f.get('screened_pass', 0)}, built {f.get('started', 0)},
VALID {f.get('valid', 0)}, dropped {f.get('dropped', 0)}.</p><ul>{runs}</ul>
<h2>Tasks in detail</h2>{mut}
<h2>Diversity (G16)</h2>{div_html}
<h2>Cost</h2><p>{im['model_calls']} model calls ({im['agent_calls']} agent runs), {im['model_minutes']} model minutes,
{im['cost_usd_list_price_equivalent']} USD in total, {im['cost_per_valid_task_usd']} USD per VALID task. {e(im['cost_note'])}
Projection for 100 tasks: about {im['projection_100_tasks_usd']['value']} USD ({e(im['projection_100_tasks_usd']['note'])}).</p>
</body></html>
"""
