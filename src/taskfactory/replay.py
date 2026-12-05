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

from .util import CACHE, ROOT, read_json, write_json


def compare_dirs(a: Path, b: Path) -> list[str]:
    fa = {str(p.relative_to(a)) for p in a.rglob("*") if p.is_file()}
    fb = {str(p.relative_to(b)) for p in b.rglob("*") if p.is_file()}
    diffs = sorted(fa ^ fb)
    for f in sorted(fa & fb):
        if not filecmp.cmp(a / f, b / f, shallow=False):
            diffs.append(f)
    return diffs


def main(run_ids: list[str], only: list[str] | None, repo: str) -> int:
    from . import runner_main
    stamp = time.strftime("%Y%m%d-%H%M%S")
    root = ROOT / "outputs-replay" / stamp
    os.environ["TF_SCRATCH"] = str(CACHE / f"scratch-replay-{stamp}")
    from . import workspace
    workspace.SCRATCH = Path(os.environ["TF_SCRATCH"])
    total, same, drift = 0, 0, 0
    lines = []
    for rid in run_ids:
        orig = ROOT / "runs" / rid
        meta = read_json(orig / "run.json", {})
        args = argparse.Namespace(repo=repo, candidate=meta.get("candidate_file"), n=_n(orig), seed=meta.get("seed", 42),
                                  batch=meta.get("batch", 1), run_id=rid, resume=None, mode="replay",
                                  arm_runs=0, amd_runs=0, until="S8", detach=False, rebuild=False,
                                  runs_root=str(root))
        runner_main.main(args)
        res = read_json(root / rid / "results.json", {})
        drift += sum(1 for ln in (root / rid / "ledger_model.jsonl").read_text().splitlines()
                     if '"drift": true' in ln) if (root / rid / "ledger_model.jsonl").exists() else 0
        orig_res = read_json(orig / "results.json", {})
        for key, r in sorted(orig_res.items()):
            if r.get("status") != "valid":
                continue
            tid = r["build"]["task_id"]
            if only and tid not in only:
                continue
            total += 1
            a, b = orig / "packages" / tid, root / rid / "packages" / tid
            if not b.exists():
                lines.append(f"  {tid}: NOT REBUILT ({res.get(key, {}).get('status')})")
                continue
            d = compare_dirs(a, b)
            same += not d
            lines.append(f"  {tid}: {'identical' if not d else 'DIFFERS in ' + ', '.join(d[:5])}")
    print("\n".join(lines))
    summary = f"replay: {same} of {total} packages identical, request drift {drift}"
    print(summary)
    write_json(root / "replay_summary.json", {"identical": same, "total": total, "drift": drift, "lines": lines})
    return 0 if same == total and drift == 0 and total > 0 else 1


def _n(orig: Path) -> int:
    sel = read_json(orig / "s4" / "selection.json")
    return sel["n"] if sel else 1
