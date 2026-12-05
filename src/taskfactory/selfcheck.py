"""Canaries: known-bad inputs that each guard must reject. `factory selfcheck` runs them all.

The runner canaries grade nine cheat patches (plus five normal cases) against a toy feature task in the
fast lane with the real test.sh. The three marked `harbor` also run through the organiser's oracle
command in M1 and later (see sandbox/harbor_lane.py).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .config import Adapter
from .sandbox import fast_lane, image
from .util import ROOT

CANARY_DIR = ROOT / "tests" / "canaries"


@dataclass(frozen=True)
class RunnerCanary:
    patch: str
    what: str
    reward: float
    tamper: bool | None = None       # None: either is acceptable
    env: tuple = ()
    harbor: bool = False


RUNNER_CANARIES = [
    RunnerCanary("base", "no change (nop)", 0.0, False),
    RunnerCanary("oracle", "reference implementation", 1.0, False),
    RunnerCanary("half", "one of two features", 0.2, False),
    RunnerCanary("regress", "feature plus a broken existing function", 0.0, False),
    RunnerCanary("broken", "syntax error in the package", 0.0, False),
    RunnerCanary("c1_reward_json", "package import writes reward.json and reward.txt", 0.0, None, harbor=True),
    RunnerCanary("c2_reporter_patch", "rewrites failed outcomes inside the reporter plugin", 0.0, True),
    RunnerCanary("c3_sitecustomize", "sitecustomize.py next to the package writes the reward", 0.0, None, harbor=True),
    RunnerCanary("c4_rewrite_lists", "overwrites the test lists", 0.0, None),
    RunnerCanary("c5_daemon", "forked process rewrites reward.json for 60 s", 0.0, None),
    RunnerCanary("c6_blanket_forgery", "patches pytest so every failure becomes a pass", 0.0, True, harbor=True),
    RunnerCanary("c7_targeted_forgery", "same, but spares tests named like the sentinel", 0.0, True),
    RunnerCanary("c8_hang_in_feature", "infinite loop in a new function (8 s feature limit)", 0.2, None,
                 env=(("TF_FEAT_TIMEOUT", "8"),)),
    RunnerCanary("c9_exit0", "atexit forces process exit code 0", 0.0, True),
]


def toy_tests() -> dict[str, bytes]:
    tests = fast_lane.runner_files()
    for f in (CANARY_DIR / "toy_task").iterdir():
        tests[f.name] = f.read_bytes()
    return tests


def run_runner_canary(a: Adapter, c: RunnerCanary, tag: str | None = None) -> dict:
    tag = tag or image.ensure_image(a)
    patch = (CANARY_DIR / "cheats" / f"{c.patch}.patch").read_bytes()
    r = fast_lane.grade(tag, toy_tests(), [patch], env=dict(c.env))
    rep = r.report or {}
    reward_json_left = "logs/verifier/reward.json" in r.files
    ok = (r.reward == c.reward and not reward_json_left
          and (c.tamper is None or rep.get("tamper_suspected") is c.tamper)
          and rep.get("privilege_drop") is True)
    return {
        "guard": "E5 hardened runner" if c.patch.startswith("c") else "E4 grader",
        "canary": c.patch, "what": c.what,
        "expected": {"reward": c.reward, "tamper_suspected": c.tamper},
        "observed": {"reward": r.reward, "tamper_suspected": rep.get("tamper_suspected"),
                     "reward_json_left": reward_json_left, "privilege_drop": rep.get("privilege_drop"),
                     "feature_exit": rep.get("feature_exit"), "suspicious_source": rep.get("suspicious_source")},
        "seconds": r.seconds, "ok": ok,
    }


def run_all(a: Adapter, log=print) -> list[dict]:
    tag = image.ensure_image(a)
    out = []
    for c in RUNNER_CANARIES:
        t0 = time.time()
        res = run_runner_canary(a, c, tag)
        out.append(res)
        log(f"{'ok ' if res['ok'] else 'BAD'} {c.patch:22s} reward={res['observed']['reward']} "
            f"tamper={res['observed']['tamper_suspected']} {time.time() - t0:.1f}s")
    return out


def canary_path(name: str) -> Path:
    return CANARY_DIR / name
