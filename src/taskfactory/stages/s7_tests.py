"""S7 tests: one structured call (test author, a different model from the implementer, read-only tools on
the base checkout). It never sees the reference patch. Then G6 test hygiene."""
from __future__ import annotations

from ..config import Adapter
from ..gates import test_hygiene
from ..prompts import render
from .. import workspace

ROLE = "test_author"
MIN_TESTS = 8
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["test_code", "notes"],
          "properties": {"test_code": {"type": "string"}, "notes": {"type": "string"}}}


def test_file(a: Adapter, slug: str) -> str:
    return a.feature_test_pattern.format(slug=slug)


def new_names(spec: dict) -> set[str]:
    out = set()
    for p in spec.get("public_interface") or []:
        name = p.get("name", "")
        out.add(name.split(".")[-1].split("(")[0])
    return {n for n in out if n}


def request(a: Adapter, roles: dict, spec: dict, instruction: str, previous: str | None,
            feedback: list[str] | None) -> dict:
    prompt = render("test_author", repo_slug=a.repo_slug, base_ref=a.base_ref, test_dir=a.test_dir,
                    test_file=test_file(a, spec["slug"]), min_tests=MIN_TESTS, instruction=instruction,
                    pc=a.extra.get("prompt_context", {}))
    if previous is not None:
        prompt += ("\n\n# Revision\nRevise your earlier test module. Keep every test that is not affected and fix "
                   "exactly these points:\n" + "\n".join(f"- {x}" for x in feedback or [])
                   + "\n\nYour earlier module:\n```python\n" + previous + "\n```\n")
    cfg = roles[ROLE]
    return {"mode": "structured", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Glob,Grep",
            "system": "You write precise, fair pytest acceptance tests. Answer only through the JSON schema.",
            "prompt": prompt, "schema": SCHEMA}


def run(a: Adapter, ml, roles: dict, task_id: str, spec: dict, instruction: str, attempt: int = 1,
        previous: str | None = None, feedback: list[str] | None = None) -> tuple[str, list[str], dict]:
    req = request(a, roles, spec, instruction, previous, feedback)
    res = ml.call(ROLE, task_id, "tests", attempt, req, cwd=workspace.base_checkout(a))
    code = res.output["test_code"].rstrip() + "\n"
    findings, facts = test_hygiene.check(code, new_names(spec), a.banned_test_calls, MIN_TESTS)
    return code, findings, dict(res.meta, facts=facts, notes=res.output.get("notes", "")[:1500])
