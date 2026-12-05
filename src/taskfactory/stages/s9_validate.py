"""S9 validate: G8 Harbor matrix with the organiser's literal commands, lane parity, lint, runner hash,
and G15 flake (5 nop + 5 oracle in the fast lane with identical per-test outcomes).
A task that passes here is VALID."""
from __future__ import annotations

import re
from pathlib import Path

from ..sandbox import fast_lane, harbor_lane
from ..packager import runner_sha, tests_of
from ..util import write_json

ARM = None
AMD = "linux/amd64"


def _ok(res: dict, want: float) -> bool:
    rep = res.get("report") or {}
    return (res.get("reward") == want and not res.get("exception") and rep.get("privilege_drop") is True
            and rep.get("tamper_suspected") is False and not res.get("reward_json_on_host"))


def g8(task_dir: Path, out_root: Path, arm_runs: int = 3, amd_runs: int = 1, log=print) -> dict:
    lint = harbor_lane.lint(task_dir)
    runs = []
    plan = [("nop", ARM)] * arm_runs + [("oracle", ARM)] * arm_runs + [("nop", AMD)] * amd_runs + [("oracle", AMD)] * amd_runs
    counters = {}
    for agent, plat in plan:
        key = f"{agent}-{'amd64' if plat else 'arm64'}"
        counters[key] = counters.get(key, 0) + 1
        out = out_root / f"{key}-{counters[key]}"
        res = harbor_lane.run(task_dir, agent, out, platform=plat)
        res["ok"] = _ok(res, 0.0 if agent == "nop" else 1.0)
        res["arch"] = "amd64" if plat else "native"
        rep = res.pop("report", None) or {}
        res["report_summary"] = {k: rep.get(k) for k in ("feature_passed", "feature_total", "regression_total",
                                                       "regression_not_passed_count", "privilege_drop",
                                                       "tamper_suspected", "suspicious_source")}
        runs.append(res)
        log(f"    G8 {key}-{counters[key]}: reward={res['reward']} ok={res['ok']} {res['seconds']}s")
    passed = lint["clean"] and all(r["ok"] for r in runs)
    return {"passed": passed, "lint": lint, "runs": runs}


SENTINEL = re.compile(r"(^|/)test_s[0-9a-f]{12}\.py::")


def outcomes_of(res: fast_lane.LaneResult) -> dict:
    """Per-test outcomes of both lanes, without the random-named sentinel tests."""
    out = {}
    for lane in ("regression", "feature"):
        for k, v in fast_lane.parse_jsonl(res.text(f"logs/verifier/{lane}.jsonl")).items():
            if not SENTINEL.search(k):
                out[f"{lane}:{k}"] = v
    return out


def g15(image: str, task_dir: Path, runs: int = 5, log=print) -> dict:
    tests = tests_of(task_dir)
    patch = (task_dir / "solution" / "solution.patch").read_bytes()
    out = {}
    for name, patches, want in (("nop", [], 0.0), ("oracle", [patch], 1.0)):
        rewards, oc = [], []
        for _ in range(runs):
            r = fast_lane.grade(image, tests, patches)
            rewards.append(r.reward)
            oc.append(outcomes_of(r))
        same = all(x == oc[0] for x in oc[1:])
        out[name] = {"rewards": rewards, "identical_outcomes": same, "ok": same and all(x == want for x in rewards)}
        log(f"    G15 {name}: rewards={rewards} identical={same}")
    out["passed"] = out["nop"]["ok"] and out["oracle"]["ok"]
    return out


def run(image: str, task_dir: Path, ev_dir: Path, canonical_runner_sha: str, arm_runs=3, amd_runs=1,
        log=print) -> dict:
    task_dir = Path(task_dir)
    shipped = {k: v for k, v in tests_of(task_dir).items() if k == "test.sh" or k.startswith("runner/")}
    runner_ok = runner_sha(shipped) == canonical_runner_sha
    flake = g15(image, task_dir, log=log)
    matrix = g8(task_dir, ev_dir / "harbor", arm_runs, amd_runs, log=log)
    fast = {"nop": flake["nop"]["rewards"][0], "oracle": flake["oracle"]["rewards"][0]}
    harbor = {"nop": next((r["reward"] for r in matrix["runs"] if r["agent"] == "nop"), None),
              "oracle": next((r["reward"] for r in matrix["runs"] if r["agent"] == "oracle"), None)}
    parity = fast == harbor
    res = {"g8": matrix, "g15": flake, "parity": {"fast": fast, "harbor": harbor, "ok": parity},
           "runner_sha_ok": runner_ok,
           "valid": matrix["passed"] and flake["passed"] and parity and runner_ok}
    write_json(ev_dir / "matrix.json", res)
    return res
