"""`make replay`: rebuild every shipped package from the recorded model answers, with no key, and compare
byte for byte. Read from the cassette: every model output, including agent diffs. Recomputed for real:
every Docker run, the F2P and P2P lists, the example checks, labels and the package files.
Exit code 1 on any differing byte or any request drift."""
from __future__ import annotations

import argparse
import filecmp
import os
import time
from pathlib import Path

from .util import CACHE, ROOT, read_json, rel, write_json


def compare_dirs(a: Path, b: Path) -> list[str]:
    fa = {str(p.relative_to(a)) for p in a.rglob("*") if p.is_file()}
    fb = {str(p.relative_to(b)) for p in b.rglob("*") if p.is_file()}
    diffs = sorted(fa ^ fb)
    for f in sorted(fa & fb):
        if not filecmp.cmp(a / f, b / f, shallow=False):
            diffs.append(f)
    return diffs


def main(set_dir: str | None, only: list[str] | None, repo: str) -> int:
    """Driven by outputs/<set>/shipped.json and the run manifests committed under cassettes/<run_id>/run.json,
    so it works from a fresh clone. Compares the rebuilt packages with the shipped ones in outputs/<set>/tasks/."""
    from . import runner_main
    sets = [Path(set_dir)] if set_dir else sorted((ROOT / "outputs").glob("*/"))
    if not sets:
        print("replay: no task set under outputs/")
        return 2
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    shipped = [r for r in read_json(sd / "shipped.json", []) if not only or r["task_id"] in only]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    root = ROOT / "outputs-replay" / stamp
    os.environ["TF_SCRATCH"] = str(CACHE / f"scratch-replay-{stamp}")
    from . import workspace
    workspace.SCRATCH = Path(os.environ["TF_SCRATCH"])
    total, same, drift = 0, 0, 0
    lines = []
    for rid in sorted({r["run_id"] for r in shipped}):
        mine = [r for r in shipped if r["run_id"] == rid]
        meta = read_json(ROOT / "cassettes" / rid / "run.json", {})
        if not meta:
            lines += [f"  {r['task_id']}: NO RUN MANIFEST (cassettes/{rid}/run.json)" for r in mine]
            total += len(mine)
            continue
        args = argparse.Namespace(repo=repo, candidate=meta.get("candidate_file"), n=meta.get("n", 1),
                                  seed=meta.get("seed", 42), batch=meta.get("batch", 1), run_id=rid, resume=None,
                                  mode="replay", arm_runs=0, amd_runs=0, until="S8", detach=False, rebuild=False,
                                  runs_root=str(root), only_candidates=[r["candidate"] for r in mine])
        runner_main.main(args)
        led = root / rid / "ledger_model.jsonl"
        drift += sum(1 for ln in led.read_text().splitlines() if '"drift": true' in ln) if led.exists() else 0
        for r in mine:
            tid = r["task_id"]
            total += 1
            a, b = sd / "tasks" / tid, root / rid / "packages" / tid
            if not b.exists():
                st = read_json(root / rid / "results.json", {}).get(r["candidate"], {}).get("status")
                lines.append(f"  {tid}: NOT REBUILT ({st})")
                continue
            d = compare_dirs(a, b)
            same += not d
            lines.append(f"  {tid}: {'identical' if not d else 'DIFFERS in ' + ', '.join(d[:5])}")
    print("\n".join(lines))
    summary = f"replay: {same} of {total} packages identical, request drift {drift}"
    print(summary)
    write_json(root / "replay_summary.json", {"identical": same, "total": total, "drift": drift, "lines": lines,
                                              "set": rel(sd)})
    return 0 if same == total and drift == 0 and total > 0 else 1
