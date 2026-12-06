"""`make verify`: the organiser's two commands on every shipped task. No model, no key.
Prints one line per task and exits non-zero on any mismatch (nop must be 0.0, oracle must be 1.0)."""
from __future__ import annotations

import time
from pathlib import Path

from .sandbox import harbor_lane
from .util import ROOT, write_json


def main(set_dir: str | None, platform: str | None = None, only: str | None = None) -> int:
    sets = [Path(set_dir)] if set_dir else sorted((ROOT / "outputs").glob("*/"))
    if not sets:
        print("no task set under outputs/")
        return 2
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    tasks = sorted(p for p in (sd / "tasks").iterdir() if (p / "task.toml").exists())
    if only:
        tasks = [t for t in tasks if t.name in only.split(",")]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_root = ROOT / "jobs" / f"verify-{stamp}"
    rows, bad = [], 0
    print(f"verify: {len(tasks)} tasks in {sd.relative_to(ROOT)}, platform {platform or 'native'}")
    print(f"{'task':42s} {'nop':>5s} {'oracle':>7s}  result")
    for t in tasks:
        r = {}
        for agent in ("nop", "oracle"):
            r[agent] = harbor_lane.run(t, agent, out_root / t.name / agent, platform=platform)
        ok = r["nop"]["reward"] == 0.0 and r["oracle"]["reward"] == 1.0
        # The grader's own report must agree: no crash, privileges dropped, no tamper signal.
        notes = []
        for ag in ("nop", "oracle"):
            rep = r[ag].get("report") or {}
            if r[ag].get("exception"):
                notes.append(f"{ag}: harbor exception")
            if not rep:
                notes.append(f"{ag}: no grader report")
            elif not rep.get("privilege_drop") or rep.get("tamper_suspected"):
                notes.append(f"{ag}: privilege_drop={rep.get('privilege_drop')} tamper={rep.get('tamper_suspected')}")
        ok = ok and not notes
        bad += not ok
        rows.append({"task": t.name, "nop": r["nop"]["reward"], "oracle": r["oracle"]["reward"], "ok": ok, "notes": notes,
                     "seconds": r["nop"]["seconds"] + r["oracle"]["seconds"],
                     "commands": [r["nop"]["command"], r["oracle"]["command"]]})
        print(f"{t.name:42s} {str(r['nop']['reward']):>5s} {str(r['oracle']['reward']):>7s}  {'ok' if ok else 'MISMATCH'}"
              + (f"  ({'; '.join(notes)})" if notes else ""), flush=True)
        for ag in ("nop", "oracle"):
            print(f"    $ {r[ag]['command']}", flush=True)
    write_json(out_root / "summary.json", rows)
    print(f"verify: {len(rows) - bad} of {len(rows)} tasks give nop 0.0 and oracle 1.0"
          + ("" if not bad else f", {bad} MISMATCH"))
    return 1 if bad else 0
