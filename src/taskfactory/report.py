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

GATES_P0 = ["G0", "G1G2", "G3", "G4", "G4b", "G5", "G6", "G7", "G8", "G15", "G9", "T1", "T3", "G14"]


def _ledger(run_dir: Path) -> list[dict]:
    out = []
    for name in ("ledger.jsonl", "ledger_model.jsonl"):
        p = run_dir / name
        if p.exists():
            out += [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
    return out


def _versions() -> dict:
    def v(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
        except Exception:  # noqa: BLE001
            return "unknown"
    return {"harbor": v(["harbor", "--version"]), "docker": v(["docker", "version", "--format", "{{.Server.Version}}"]),
            "python": platform.python_version(), "host": f"{platform.system()} {platform.machine()}"}


def task_row(set_dir: Path, tid: str) -> dict:
    ev = set_dir / "evidence" / tid
    pkg = set_dir / "tasks" / tid
    build = read_json(ev / "build.json", {})
    labels = read_json(ev / "labels.json", {})
    spec = read_json(ev / "spec.json", {})
    matrix = read_json(ev / "matrix.json", {})
    hard = read_json(ev / "hardening.json", {})
    runs = (matrix.get("g8") or {}).get("runs", [])

    def rewards(agent, arch):
        return [r["reward"] for r in runs if r["agent"] == agent and r["arch"] == arch]
    f2p = json.loads((pkg / "tests" / "fail_to_pass.json").read_text())
    p2p = json.loads((pkg / "tests" / "pass_to_pass.json").read_text())
    valid = bool(matrix.get("valid"))
    p0_s10 = all((hard.get(g) or {}).get("passed") for g in ("G9", "T1", "T3", "G14"))
    p1_s10 = all((hard.get(g) or {}).get("passed") for g in ("G10", "G11"))
    blind = hard.get("G13") or {}
    verified = valid and p0_s10 and p1_s10 and bool(blind.get("passed"))
    t2 = hard.get("T2") or {}
    t3 = hard.get("T3") or {}
    t1 = hard.get("T1") or {}
    return {
        "task_id": tid, "title": spec.get("title"), "task_kind": spec.get("task_kind"),
        "phase": labels.get("phase"), "mechanism": labels.get("mechanism"), "interface_kind": labels.get("interface_kind"),
        "difficulty": labels.get("difficulty"), "declared": labels.get("declared"),
        "requirements": len(spec.get("requirements", [])),
        "interaction_requirements": sum(1 for r in spec.get("requirements", []) if r["kind"] == "interaction"),
        "surfaces": sorted({r["surface"] for r in spec.get("requirements", []) if r["kind"] == "interaction"}),
        "f2p": len(f2p), "p2p": len(p2p),
        "nop_arm64": rewards("nop", "native"), "oracle_arm64": rewards("oracle", "native"),
        "nop_amd64": rewards("nop", "amd64"), "oracle_amd64": rewards("oracle", "amd64"),
        "lint_clean": (matrix.get("g8") or {}).get("lint", {}).get("clean"),
        "flake_ok": (matrix.get("g15") or {}).get("passed"), "parity_ok": (matrix.get("parity") or {}).get("ok"),
        "t1": {"graded": t1.get("graded"), "killed": t1.get("killed"), "passed": t1.get("passed")},
        "t3": {"valid": t3.get("valid_variants"), "survivors": t3.get("survivors"), "passed": t3.get("passed")},
        "t2": {"graded": t2.get("graded"), "f2p_kill_rate": t2.get("f2p_kill_rate"), "flag": t2.get("flag_below_70")},
        "blind_a": {"reward": blind.get("reward"), "passed": blind.get("passed"),
                    "similarity": blind.get("similarity_to_reference")},
        "novelty": {"passed": (hard.get("G14") or {}).get("passed"),
                    "heads": {k: v.get("feature_passed") for k, v in ((hard.get("G14") or {}).get("heads") or {}).items()}},
        "closure": (hard.get("G10") or {}).get("passed"), "leak": (hard.get("G11") or {}).get("passed"),
        "traceability": (hard.get("G9") or {}).get("passed"),
        "repair_calls": build.get("repair_calls"), "active_minutes": build.get("active_minutes"),
        "routes": Counter(r["route"] for r in build.get("routes", [])),
        "status": "MACHINE-VERIFIED" if verified else ("VALID" if valid else "NOT VALID"),
    }


def build(a: Adapter, set_dir: Path, run_ids: list[str]) -> dict:
    shipped = read_json(set_dir / "shipped.json", [])
    rows = [task_row(set_dir, s["task_id"]) for s in shipped]
    funnel = defaultdict(int)
    gate_stats = defaultdict(lambda: {"evaluations": 0, "fired": 0})
    cost = 0.0
    calls = 0
    infra_waits = 0
    agent_calls = 0
    per_run = {}
    for rid in run_ids:
        rdir = ROOT / "runs" / rid
        led = _ledger(rdir)
        for e in led:
            if e.get("event") == "gate":
                g = gate_stats[e["gate"]]
                g["evaluations"] += 1
                g["fired"] += 0 if e.get("passed") else 1
            elif e.get("event") == "call":
                calls += 1
                cost += e.get("cost_usd") or 0
            elif e.get("event") == "infra_error":
                infra_waits += 1
        res = read_json(rdir / "results.json", {})
        cands = read_json(rdir / "s3" / "screened.json", [])
        sel = read_json(rdir / "s4" / "selection.json", {})
        st = Counter(r.get("status") for r in res.values())
        per_run[rid] = {"candidates": len(cands), "screened_pass": sum(1 for c in cands if c["screen"]["passed"]),
                        "selected": len(sel.get("chosen", [])), "spares": len(sel.get("spares", [])),
                        "built": len(res), "statuses": dict(st)}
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
    verified = sum(1 for r in rows if r["status"] == "MACHINE-VERIFIED")
    selfcheck = read_json(ROOT / "evidence" / "selfcheck_runner.json", [])
    rep = {
        "set": set_dir.name, "repo": a.repo_slug, "base_commit": a.base_commit, "base_ref": a.base_ref,
        "versions": _versions(), "tasks": rows,
        "counts": {"shipped": len(rows), "valid": sum(1 for r in rows if r["status"] != "NOT VALID"),
                   "machine_verified": verified, "f2p_total": sum(r["f2p"] for r in rows)},
        "funnel": dict(funnel), "runs": per_run,
        "gates": {g: dict(v) for g, v in sorted(gate_stats.items())},
        "canaries": {"runner": {"total": len(selfcheck), "ok": sum(1 for x in selfcheck if x.get("ok"))}},
        "impact": {
            "model_calls": calls, "agent_calls": agent_calls, "infra_waits": infra_waits,
            "cost_usd_list_price_equivalent": round(cost, 2),
            "cost_note": "API list-price equivalent reported by Claude Code. The run used a subscription.",
            "cost_per_valid_task_usd": round(cost / max(1, funnel["valid"]), 2),
            "cost_per_verified_task_usd": round(cost / verified, 2) if verified else None,
            "active_minutes_per_task": round(sum(r["active_minutes"] or 0 for r in rows) / max(1, len(rows)), 1),
            "yield_valid_over_started": round(funnel["valid"] / max(1, funnel["started"]), 2),
        },
        "diversity": read_json(set_dir / "diversity.json", {}),
        "replay": read_json(set_dir / "replay_summary.json", {}),
    }
    write_json(set_dir / "report.json", rep)
    write_text(set_dir / "REPORT.md", render_md(rep))
    write_text(set_dir / "evidence" / "index.html", render_html(rep))
    return rep


def _fmt(xs):
    return ",".join(str(x) for x in xs) if xs else "-"


def render_md(rep: dict) -> str:
    v = rep["versions"]
    lines = [f"# Task set {rep['set']}", "",
             f"Repository {rep['repo']} at {rep['base_ref']} (`{rep['base_commit']}`). Harbor {v['harbor']}, Docker "
             f"{v['docker']}, {v['host']}.", "",
             "| Task | Phase | Mechanism | Interface | F2P | P2P | nop arm64 | oracle arm64 | nop amd64 | oracle amd64 | T1 | T3 | Solver A | Novelty | Status |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["tasks"]:
        lines.append(f"| {r['task_id']} | {r['phase']} | {r['mechanism']} | {r['interface_kind']} | {r['f2p']} | {r['p2p']} | "
                     f"{_fmt(r['nop_arm64'])} | {_fmt(r['oracle_arm64'])} | {_fmt(r['nop_amd64'])} | {_fmt(r['oracle_amd64'])} | "
                     f"{r['t1']['killed']}/{r['t1']['graded']} | {r['t3']['valid']} valid, {r['t3']['survivors']} survived | "
                     f"{r['blind_a']['reward']} | {r['novelty']['passed']} | {r['status']} |")
    f = rep["funnel"]
    lines += ["", "## Funnel", "",
              f"Candidates {f.get('candidates', 0)}, passed screening {f.get('screened_pass', 0)}, tasks started "
              f"{f.get('started', 0)}, VALID {f.get('valid', 0)}, dropped {f.get('dropped', 0)}.", "",
              "## Gate firings", "", "| Gate | Evaluations | Fired |", "|---|---|---|"]
    for g, s in rep["gates"].items():
        lines.append(f"| {g} | {s['evaluations']} | {s['fired']} |")
    im = rep["impact"]
    lines += ["", "## What it costs", "",
              f"{im['model_calls']} model calls ({im['agent_calls']} agent runs). {im['cost_usd_list_price_equivalent']} USD "
              f"in total, {im['cost_per_valid_task_usd']} USD per VALID task. {im['cost_note']}", "",
              "## Re-check it yourself (no key needed)", "", "```", "make verify      # official nop and oracle on every task",
              "make selfcheck   # canaries, including nine cheat patches", "make replay      # rebuild every package from the recorded model answers",
              "```", ""]
    return "\n".join(lines)


def render_html(rep: dict) -> str:
    e = html.escape
    rows = "".join(
        f"<tr><td>{e(r['task_id'])}</td><td>{e(str(r['phase']))}</td><td>{e(str(r['mechanism']))}</td>"
        f"<td>{r['f2p']}</td><td>{r['p2p']}</td><td>{e(_fmt(r['nop_arm64']))}</td><td>{e(_fmt(r['oracle_arm64']))}</td>"
        f"<td>{e(_fmt(r['nop_amd64']))}</td><td>{e(_fmt(r['oracle_amd64']))}</td><td>{e(r['status'])}</td></tr>"
        for r in rep["tasks"])
    gates = "".join(f"<tr><td>{e(g)}</td><td>{s['evaluations']}</td><td>{s['fired']}</td></tr>" for g, s in rep["gates"].items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(rep['set'])}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d2433}}
table{{border-collapse:collapse;width:100%;margin:1rem 0}}td,th{{border-bottom:1px solid #d8dde6;padding:.35rem .5rem;text-align:left}}
th{{background:#f3f5f8}}code{{background:#f3f5f8;padding:0 .25rem}}</style></head><body>
<h1>Task set {e(rep['set'])}</h1>
<p>{e(rep['repo'])} at {e(rep['base_ref'])}, commit <code>{e(rep['base_commit'])}</code>. Generated from report.json.</p>
<h2>Tasks</h2><table><tr><th>Task</th><th>Phase</th><th>Mechanism</th><th>F2P</th><th>P2P</th><th>nop arm64</th><th>oracle arm64</th><th>nop amd64</th><th>oracle amd64</th><th>Status</th></tr>{rows}</table>
<h2>Gate firings</h2><table><tr><th>Gate</th><th>Evaluations</th><th>Fired</th></tr>{gates}</table>
<h2>Cost</h2><p>{rep['impact']['model_calls']} model calls, {rep['impact']['cost_usd_list_price_equivalent']} USD. {e(rep['impact']['cost_note'])}</p>
</body></html>
"""
