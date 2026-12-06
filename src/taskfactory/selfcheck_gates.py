"""Gate canaries: each S10 text gate (and the G2 novelty screen) gets one real input it must pass and one
planted bad input it must reject. No Docker and no model calls, so a judge can run it in seconds:
`make selfcheck-gates`. Results go to evidence/selfcheck_gates.json and into report.json.

The real input is a shipped task that passed every gate (VERIFIED). The bad inputs are built from it:
- G9: the spec gains a requirement that no test covers.
- G10: a test asserts an exit code (and, when the patch has one, a message) the instruction never states.
- G11: four lines of the reference patch are pasted into the instruction.
- G2: an API that already exists on an upstream head (named in the adapter).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .gates import hardening
from .gates.patch_hygiene import added_lines



def _load(pkg: Path) -> dict:
    tests = pkg / "tests"
    return {"instruction": (pkg / "instruction.md").read_text(),
            "patch": (pkg / "solution" / "solution.patch").read_text(),
            "f2p": json.loads((tests / "fail_to_pass.json").read_text()),
            "req_map": json.loads((tests / "requirements_map.json").read_text()),
            "test_code": next(tests.glob("test_*.py")).read_text()}


def _row(gate, inp, expected, res):
    observed = "pass" if res.get("passed") else "reject"
    return {"gate": gate, "input": inp, "expected": expected, "observed": observed, "ok": observed == expected}


def _unstated_message(patch: str, instruction: str) -> str | None:
    """A string literal the patch adds that the instruction never states."""
    for line in added_lines(patch):
        for lit in re.findall(r"\"([^\"\\]{12,})\"|'([^'\\]{12,})'", line):
            s = (lit[0] or lit[1]).strip()
            if s and s not in instruction and "{" not in s:
                return s
    return None


def run_all(a, set_dir: Path) -> list[dict]:
    cfg = a.extra["gate_canaries"]
    task = cfg["task"]
    pkg = set_dir / "tasks" / task
    d = _load(pkg)
    out = []
    # G9: requirement traceability. The real spec is rebuilt from the shipped requirement map.
    spec = {"requirements": [{"id": r, "kind": "behaviour"} for r in d["req_map"]]}
    out.append(_row("G9", f"{task}: shipped requirements and tests", "pass",
                    hardening.g9_traceability(spec, d["req_map"], d["f2p"])))
    bad = {"requirements": spec["requirements"] + [{"id": "R99", "kind": "behaviour"}]}
    out.append(_row("G9", "spec with a requirement no test covers", "reject",
                    hardening.g9_traceability(bad, d["req_map"], d["f2p"])))
    # G10: spec closure.
    out.append(_row("G10", f"{task}: shipped tests", "pass",
                    hardening.g10_closure(d["instruction"], d["patch"], d["test_code"], set())))
    msg = _unstated_message(d["patch"], d["instruction"])
    if msg:
        planted = d["test_code"] + f"\n\ndef test_planted_unstated():\n    assert out == {msg!r}\n"
        out.append(_row("G10", "test asserting a message the instruction never states", "reject",
                        hardening.g10_closure(d["instruction"], d["patch"], planted, set())))
    planted = d["test_code"] + "\n\ndef test_planted_exit_code(result):\n    assert result.exit_code == 7\n"
    out.append(_row("G10", "test asserting exit code 7, which the instruction never mentions", "reject",
                    hardening.g10_closure(d["instruction"], d["patch"], planted, set())))
    # G11: answer leak.
    out.append(_row("G11", f"{task}: shipped instruction", "pass",
                    hardening.g11_leak(d["instruction"], d["patch"], d["test_code"])))
    lines = [x for x in added_lines(d["patch"]) if len(x.strip()) >= 20][:6]
    leaked = d["instruction"] + "\n\n```python\n" + "\n".join(lines) + "\n```\n"
    out.append(_row("G11", "instruction with six reference patch lines pasted in", "reject",
                    hardening.g11_leak(leaked, d["patch"], d["test_code"])))
    # G2: novelty before building, against the base commit and the three upstream heads.
    from .discovery import novelty_pre
    res = novelty_pre(a, {"title": "canary", "new_names": [cfg["novel_api"]]}, [])
    out.append(_row("G2", f"{cfg['novel_api']}, a shipped task's new API", "pass", {"passed": not res["name_hits"]}))
    res = novelty_pre(a, {"title": "canary", "new_names": [cfg["upstream_api"]]}, [])
    out.append(_row("G2", f"{cfg['upstream_api']}, already on an upstream head", "reject",
                    {"passed": not res["name_hits"]}))
    return out
