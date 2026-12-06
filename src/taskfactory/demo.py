"""`make demo`: the whole factory end to end in under three minutes, with no key.

Replayed from cassettes/: every model answer (ideas, screening verdicts, spec, patch, tests).
Live: every Docker run (the suite at base, the S8 state runs) and the organiser's two Harbor commands.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from .util import CACHE, ROOT, read_json


def _say(msg: str = ""):
    print(msg, flush=True)


def main(set_dir: str | None, repo: str, task: str | None = None) -> int:
    from . import runner_main, workspace
    from .sandbox import harbor_lane
    t0 = time.time()
    sets = [Path(set_dir)] if set_dir else sorted((ROOT / "outputs").glob("*/"))
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    shipped = read_json(sd / "shipped.json", [])
    # The demo task comes from a run that went through S1 to S4, so the discovery part is real.
    batch = [r for r in shipped if read_json(ROOT / "cassettes" / r["run_id"] / "run.json", {}).get("n", 1) > 1]
    pick = next((r for r in shipped if r["task_id"] == task), None) or (batch or shipped)[0]
    rid = pick["run_id"]
    meta = read_json(ROOT / "cassettes" / rid / "run.json", {})
    stamp = time.strftime("%Y%m%d-%H%M%S")
    root = ROOT / "outputs-replay" / f"demo-{stamp}"
    os.environ["TF_SCRATCH"] = str(CACHE / f"scratch-demo-{stamp}")
    workspace.SCRATCH = Path(os.environ["TF_SCRATCH"])

    _say("=" * 78)
    _say("make demo: model answers are REPLAYED from cassettes/ (no key needed).")
    _say("Docker runs and the two Harbor commands are LIVE on this machine.")
    _say(f"Repository {meta.get('repo')} at {meta.get('base_commit')}, run {rid}")
    _say("=" * 78)

    def args(**kw):
        base = dict(repo=repo, candidate=meta.get("candidate_file"), n=meta.get("n", 1), seed=meta.get("seed", 42),
                    batch=meta.get("batch", 1), run_id=rid, resume=None, mode="replay", arm_runs=0, amd_runs=0,
                    detach=False, rebuild=False, runs_root=str(root))
        base.update(kw)
        return argparse.Namespace(**base)

    if not meta.get("candidate_file"):
        _say("\n[1/4] S0 to S4: ingest, map, ideate, screen, select")
        runner_main.main(args(until="S4"))
        scr = read_json(root / rid / "s3" / "screened.json", [])
        rej = [c for c in scr if not c["screen"]["passed"]]
        for c in rej[:6]:
            _say(f"  rejected {c['id']}: {c['title'][:55]} -> {c['screen']['rejects'][0][:70]}")
    _say(f"\n[2/4] S5 to S8 for one task: {pick['task_id']} (spec, patch and tests replayed, states run live)")
    runner_main.main(args(until="S8", only_candidates=[pick["candidate"]]))
    tdir = sd / "tasks" / pick["task_id"]
    _say(f"\n[3/4] The organiser's two commands on the shipped package {tdir.relative_to(ROOT)}")
    out = ROOT / "jobs" / f"demo-{stamp}"
    for agent in ("nop", "oracle"):
        r = harbor_lane.run(tdir, agent, out / agent)
        _say(f"  $ {r['command']}")
        rep = r.get("report") or {}
        _say(f"    reward {r['reward']}   feature tests passed {rep.get('feature_passed')}/{rep.get('feature_total')}"
             f"   regressions failed {rep.get('regression_not_passed_count')}/{rep.get('regression_total')}"
             f"   ({r['seconds']} s)")
    _say("\n[4/4] Every shipped task (from report.json, re-check with `make verify`)")
    rep = read_json(sd / "report.json", {})
    for t in rep.get("tasks", []):
        _say(f"  {t['task_id']:44s} {str(t['phase'])[:26]:26s} nop {t['nop_arm64'][:1]} oracle {t['oracle_arm64'][:1]}"
             f"  {t['status']}")
    _say(f"\ndemo finished in {round(time.time() - t0)} s")
    return 0
