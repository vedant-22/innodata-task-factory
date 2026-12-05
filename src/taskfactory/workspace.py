"""Scratch checkouts of the target repo at the base commit, outside the project tree.

Each model role that reads or edits code gets its own fresh copy made with `git archive | tar -x`,
then `git init` with a fixed author and date so `git diff --cached` gives a clean patch.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .config import Adapter
from .util import CACHE, ROOT

SCRATCH = Path(os.environ.get("TF_SCRATCH") or (CACHE / "scratch"))
_GIT_ENV = {"GIT_AUTHOR_NAME": "base", "GIT_AUTHOR_EMAIL": "base@localhost", "GIT_COMMITTER_NAME": "base",
            "GIT_COMMITTER_EMAIL": "base@localhost", "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
            "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z"}


def clone_dir(a: Adapter) -> Path:
    return ROOT / "work" / a.name


def checkout(a: Adapter, dest: Path, ref: str | None = None) -> Path:
    """Fresh copy of the repo at `ref` (default: base commit) in dest, as a one-commit git repo."""
    dest = Path(dest)
    if (dest / ".git").exists():
        raise FileExistsError(f"{dest} already exists: use a new folder per attempt")
    dest.mkdir(parents=True, exist_ok=True)
    arch = subprocess.run(["git", "-C", str(clone_dir(a)), "archive", "--format=tar", ref or a.base_commit],
                          capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=arch, check=True)
    env = dict(os.environ, **_GIT_ENV)
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "base", "--no-gpg-sign"]):
        subprocess.run(["git", "-C", str(dest)] + cmd, check=True, env=env, capture_output=True)
    return dest


def base_checkout(a: Adapter) -> Path:
    """Shared read-only copy at the base commit (roles with Read, Glob, Grep only)."""
    d = SCRATCH / f"base-{a.name}-{a.base8}"
    if not (d / ".git").exists():
        checkout(a, d)
    return d


def fresh(a: Adapter, run_id: str, task_id: str, name: str) -> Path:
    """New scratch checkout for one attempt of one role. Never reused."""
    base = SCRATCH / run_id / task_id
    i = 1
    while (base / f"{name}.{i}").exists():
        i += 1
    return checkout(a, base / f"{name}.{i}")


def apply_patch(tree: Path, patch: str) -> tuple[bool, str]:
    p = subprocess.run(["git", "-C", str(tree), "apply", "--whitespace=nowarn", "-"], input=patch,
                       capture_output=True, text=True)
    return p.returncode == 0, p.stderr
