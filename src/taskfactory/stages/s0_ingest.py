"""S0 ingest: build the task image and run the whole existing suite three times offline (gate G0).

G0 passes when all three runs have 0 failed, 0 errors and identical per-test outcomes. The stable set
of passing ids is what every later stage calls "the existing suite". Lists always come from the
container, never from the host (the counts differ by one test).
"""
from __future__ import annotations

from collections import Counter

from ..config import Adapter
from ..sandbox import fast_lane, image
from ..state import Run
from ..util import read_json, write_json

RUNS = 3


def run(a: Adapter, r: Run, log=print) -> dict:
    out = r.stage_dir("s0") / "baseline.json"
    cached = read_json(out)
    tag = image.ensure_image(a, log=log)
    if cached and cached.get("image") == tag and cached.get("g0", {}).get("passed"):
        log(f"S0 ingest  G0 pass (cached)  {cached['counts']}")
        return cached
    runs = []
    for i in range(RUNS):
        outcomes, res = fast_lane.run_suite(tag)
        runs.append(outcomes)
        log(f"S0 ingest  run {i + 1}/{RUNS}: {dict(Counter(outcomes.values()))}  {res.seconds}s")
    first = runs[0]
    same = all(x == first for x in runs[1:])
    counts = dict(Counter(first.values()))
    bad = [t for t, o in first.items() if o in ("failed", "error", "incomplete")]
    hex_ids = [t for t in first if "0x" in t]
    # Ids with '0x' are only a problem when they change between runs, which `same` already checks.
    passed = same and not bad and bool(first)
    stable_pass = sorted(t for t in first if all(x.get(t) == "passed" for x in runs))
    baseline = {
        "image": tag, "base_commit": a.base_commit, "runs": RUNS, "counts": counts,
        "identical_runs": same, "bad": bad[:50], "hex_ids": hex_ids[:20],
        "g0": {"passed": passed, "rule": "3 offline runs, 0 failed, 0 errors, identical outcomes"},
        "outcomes": dict(sorted(first.items())), "stable_pass": stable_pass,
    }
    write_json(out, baseline)
    r.gate("G0", None, passed, {"counts": counts, "identical": same, "bad": len(bad)})
    log(f"S0 ingest  G0 {'pass' if passed else 'FAIL'}  {counts}  identical={same}")
    if not passed:
        raise SystemExit("G0 failed: the existing suite is not green and stable in the task image")
    return baseline
