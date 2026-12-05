"""S5 spec: one structured call (spec writer, read-only tools on the base checkout), then G4 lint.
instruction.md is rendered by code from spec.json, so the agent-visible text has a fixed shape."""
from __future__ import annotations

import json

from ..config import Adapter
from ..gates import spec_lint
from ..prompts import render
from ..sandbox.image import render as render_template
from ..util import dumps
from .. import workspace

ROLE = "spec_writer"


def instruction_md(a: Adapter, spec: dict) -> str:
    pc = a.extra.get("prompt_context", {})
    examples = []
    for e in spec["examples"]:
        argv = json.dumps(e["argv"])
        env = f", env={json.dumps(e['env'])}" if e.get("env") else ""
        inp = f", input={json.dumps(e['input'])}" if e.get("input") is not None else ""
        out = e["expected_output"]
        examples.append(dict(e, invocation=pc.get("example_invocation", "Running it gives").format(
            argv=argv, env=env, input=inp), trailing_newline=out.endswith("\n"),
            shown_output=out[:-1] if out.endswith("\n") else out))
    return render_template("instruction.md.j2", s=spec, examples=examples, rules=a.repository_rules).rstrip() + "\n"


def request(a: Adapter, roles: dict, candidate: dict, previous: dict | None, findings: list[str] | None) -> dict:
    prompt = render("spec_writer", repo_slug=a.repo_slug, base_ref=a.base_ref, base_commit=a.base_commit,
                    candidate_json=json.dumps(candidate, indent=2, sort_keys=True),
                    repository_rules=a.repository_rules, pc=a.extra.get("prompt_context", {}))
    if previous is not None:
        prompt += ("\n\n# Revision\nThis is a revision of your earlier spec. Keep everything that is not affected, "
                   "keep the slug, and fix exactly these points:\n" + "\n".join(f"- {x}" for x in findings or [])
                   + "\n\nYour earlier spec:\n```json\n" + dumps(previous) + "```\n")
    cfg = roles[ROLE]
    return {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Glob,Grep",
            "system": "You write precise, testable feature specifications. Answer only through the JSON schema.",
            "prompt": prompt, "schema": spec_lint.SPEC_SCHEMA}


def run(a: Adapter, ml, roles: dict, task_id: str, candidate: dict, attempt: int = 1,
        previous: dict | None = None, findings: list[str] | None = None) -> tuple[dict, list[str]]:
    req = request(a, roles, candidate, previous, findings)
    res = ml.call(ROLE, task_id, "spec", attempt, req, cwd=workspace.base_checkout(a))
    spec = res.output
    return spec, spec_lint.lint(spec)
