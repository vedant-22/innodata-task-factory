"""S6 implement: one agent run (Read, Edit, Write, Glob, Grep, no shell) in a fresh scratch checkout.
The implementer sees instruction.md only. It never sees the tests. Then G5 patch hygiene.

A repair attempt starts from a checkout with the previous patch already committed, so the agent's
diff is incremental. The full patch against base is rebuilt in a fresh tree (also in replay)."""
from __future__ import annotations

import subprocess

from ..config import Adapter
from ..gates import patch_hygiene
from ..prompts import render
from ..util import sha256_bytes
from .. import workspace

ROLE = "implementer"


def request(a: Adapter, roles: dict, instruction: str, feedback: list[str] | None,
            previous_patch: str | None) -> dict:
    prompt = render("implementer", repo_slug=a.repo_slug, base_ref=a.base_ref,
                    source_paths=", ".join(a.source_paths), repository_rules=a.repository_rules,
                    instruction=instruction)
    if feedback:
        prompt += ("\n\n# Review findings on your earlier attempt\nYour earlier change is already applied in this "
                   "checkout. Fix these points and keep everything else:\n"
                   + "\n".join(f"- {x}" for x in feedback) + "\n")
    cfg = roles[ROLE]
    req = {"mode": "agent", "model": cfg["model"], "effort": cfg.get("effort"), "tools": "Read,Edit,Write,Glob,Grep",
           "system": "You are a careful senior Python maintainer. You edit files with your tools. No shell.",
           "prompt": prompt, "base_commit": a.base_commit}
    if previous_patch:
        req["previous_patch_sha256"] = sha256_bytes(previous_patch.encode())
    return req


def _commit_all(tree, msg):
    subprocess.run(["git", "-C", str(tree), "add", "-A"], capture_output=True)
    subprocess.run(["git", "-C", str(tree), "-c", "user.name=tf", "-c", "user.email=tf@localhost",
                    "commit", "-qm", msg, "--no-gpg-sign"], capture_output=True)


def _diff_cached(tree) -> str:
    subprocess.run(["git", "-C", str(tree), "add", "-A"], capture_output=True)
    return subprocess.run(["git", "-C", str(tree), "diff", "--cached", "--no-color", "--no-ext-diff"],
                          capture_output=True, text=True).stdout


def run(a: Adapter, ml, roles: dict, run_id: str, task_id: str, instruction: str, attempt: int = 1,
        previous_patch: str | None = None, feedback: list[str] | None = None) -> tuple[str, list[str], dict]:
    """Returns (patch against base restricted to source paths, G5 findings, meta)."""
    tree = workspace.fresh(a, run_id, task_id, "impl")
    if previous_patch:
        ok, err = workspace.apply_patch(tree, previous_patch)
        if not ok:
            raise RuntimeError("previous patch does not apply: " + err)
        _commit_all(tree, "previous attempt")
    req = request(a, roles, instruction, feedback, previous_patch)
    res = ml.call(ROLE, task_id, "implement", attempt, req, cwd=tree)
    # Rebuild the full patch in a fresh tree: previous patch plus the recorded incremental diff.
    merged = workspace.fresh(a, run_id, task_id, "impl-merge")
    findings = []
    for p in (previous_patch or "", res.output["diff"]):
        if p.strip():
            ok, err = workspace.apply_patch(merged, p)
            if not ok:
                findings.append("agent diff does not apply: " + err[:200])
    full = _diff_cached(merged)
    patch, dropped = patch_hygiene.restrict(full, a.source_paths)
    check_tree = workspace.fresh(a, run_id, task_id, "impl-check")
    okp, err = workspace.apply_patch(check_tree, patch) if patch.strip() else (False, "empty patch")
    findings += patch_hygiene.check(patch, workspace.base_checkout(a), check_tree if okp else None, a.source_paths)
    meta = dict(res.meta, dropped_files=dropped, replayed=res.replayed, final=res.output.get("final", "")[:2000])
    return patch, sorted(set(findings)), meta
