"""G4 spec lint (deterministic). The spec is the source of truth, so it must be complete and hint-free."""
from __future__ import annotations

import re

SPEC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["slug", "title", "context", "task_kind", "requirements", "public_interface", "examples",
                 "out_of_scope"],
    "properties": {
        "slug": {"type": "string", "pattern": "^[a-z][a-z0-9_]{2,40}$"},
        "title": {"type": "string"},
        "context": {"type": "string"},
        "task_kind": {"type": "string", "enum": ["additive", "opt_in_change"]},
        "requirements": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "text", "kind", "surface"],
            "properties": {"id": {"type": "string", "pattern": "^R[0-9]+$"}, "text": {"type": "string"},
                           "kind": {"type": "string", "enum": ["happy", "edge", "error", "interaction"]},
                           "surface": {"type": "string"}}}},
        "public_interface": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "signature", "description"],
            "properties": {"name": {"type": "string"}, "signature": {"type": "string"},
                           "description": {"type": "string"}}}},
        "examples": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["title", "code", "argv", "env", "input", "expected_output", "expected_exit_code"],
            "properties": {"title": {"type": "string"}, "code": {"type": "string"},
                           "argv": {"type": "array", "items": {"type": "string"}},
                           "env": {"type": "object", "additionalProperties": {"type": "string"}},
                           "input": {"type": ["string", "null"]},
                           "expected_output": {"type": "string"},
                           "expected_exit_code": {"type": "integer"}}}},
        "out_of_scope": {"type": "array", "items": {"type": "string"}},
    },
}

_FILE_HINT = re.compile(r"\b[\w/]+\.py\b|\bsrc/|\bdef [a-z_]+\(|\b_[a-z][a-z0-9_]+\(")
_ISSUE = re.compile(r"(?<![\w&])#\d{2,5}\b|\bissue \d+|\bpull request \d+|\bPR \d+", re.I)


def lint(spec: dict) -> list[str]:
    """Return a list of findings. Empty list means G4 passes."""
    f = []
    reqs = spec.get("requirements") or []
    if not 5 <= len(reqs) <= 12:
        f.append(f"needs 5 to 12 requirements, has {len(reqs)}")
    ids = [r.get("id") for r in reqs]
    if len(set(ids)) != len(ids):
        f.append("requirement ids are not unique")
    if ids != [f"R{i}" for i in range(1, len(ids) + 1)]:
        f.append("requirement ids must be R1..Rn in order")
    inter = [r for r in reqs if r.get("kind") == "interaction"]
    surfaces = {(r.get("surface") or "").strip().lower() for r in inter} - {""}
    if len(inter) < 2 or len(surfaces) < 2:
        f.append(f"needs at least 2 interaction requirements on different surfaces, has {len(inter)} on {len(surfaces)}")
    if not spec.get("public_interface"):
        f.append("public_interface is empty")
    ex = spec.get("examples") or []
    if len(ex) < 2:
        f.append(f"needs at least 2 examples, has {len(ex)}")
    for i, e in enumerate(ex, 1):
        if "cli" not in (e.get("code") or ""):
            f.append(f"example {i} does not define `cli`")
    text_fields = [spec.get("title", ""), spec.get("context", "")] + [r.get("text", "") for r in reqs]
    text_fields += [p.get("description", "") for p in spec.get("public_interface") or []]
    for t in text_fields:
        m = _ISSUE.search(t)
        if m:
            f.append(f"cites an issue or PR: {m.group(0)!r}")
        m = _FILE_HINT.search(t)
        if m:
            f.append(f"hints at files or internal functions: {m.group(0)!r}")
    return sorted(set(f))
