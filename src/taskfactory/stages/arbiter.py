"""Arbiter: routes each disagreement between reference and tests to spec, tests, patch or drop.
It never rewrites. The test author never receives reference output values (prompted and audited)."""
from __future__ import annotations

import json

from ..prompts import render

ROLE = "arbiter"
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["decisions"],
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["tests", "route", "reason", "instructions"],
        "properties": {"tests": {"type": "array", "items": {"type": "string"}},
                       "route": {"type": "string", "enum": ["spec", "tests", "patch", "drop"]},
                       "reason": {"type": "string"}, "instructions": {"type": "string"}}}}}}


def run(ml, roles: dict, task_id: str, attempt: int, instruction: str, test_code: str, patch: str,
        disagreements: list[dict], other: list[str]) -> list[dict]:
    dis = "\n".join(f"- `{d['test']}`: outcome {d['outcome']}. {d.get('message', '')}\n  "
                    + "\n  ".join(d.get("e_lines") or []) for d in disagreements) or "(none)"
    prompt = render("arbiter", instruction=instruction, test_code=test_code, patch=patch, disagreements=dis,
                    other="\n".join(f"- {o}" for o in other) or "(none)")
    cfg = roles[ROLE]
    req = {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"),
           "system": "You route disagreements in a task factory. Answer only through the JSON schema.",
           "prompt": prompt, "schema": SCHEMA}
    res = ml.call(ROLE, task_id, "route", attempt, req)
    return res.output.get("decisions", [])


def leaks_reference(instructions: str, patch: str, disagreements: list[dict]) -> bool:
    """True when text meant for the test author quotes a reference-only string (audit of the routing rule)."""
    quoted = []
    for d in disagreements:
        for ln in d.get("e_lines") or []:
            for q in __import__("re").findall(r"'([^']{12,})'|\"([^\"]{12,})\"", ln):
                quoted += [x for x in q if x]
    return any(q in instructions for q in quoted)


def dumps_decisions(decisions) -> str:
    return json.dumps(decisions, indent=1)
