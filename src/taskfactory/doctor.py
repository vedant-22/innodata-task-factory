"""`factory doctor`: versions and prerequisites, one line each. Exit code 1 when a required check fails."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys

from .config import load_adapter
from .llm.claude_cli import CLAUDE, child_env
from .sandbox import image
from .util import ROOT


def _run(cmd, **kw):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, **kw)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return 127, str(e)


def checks(adapter_path):
    a = load_adapter(adapter_path)
    out = []

    def add(name, ok, detail, required=True):
        out.append({"check": name, "ok": bool(ok), "detail": detail, "required": required})

    add("python", sys.version_info[:2] == (3, 12), platform.python_version())
    rc, v = _run(["harbor", "--version"]) if shutil.which("harbor") else (1, "not on PATH")
    add("harbor 0.25.0", rc == 0 and v.strip().startswith("0.25"), v.splitlines()[-1] if v else v)
    rc, v = _run(["docker", "version", "--format", "{{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}"])
    add("docker daemon", rc == 0, v.splitlines()[-1] if v else v)
    rc, v = _run(["docker", "compose", "version", "--short"])
    add("docker compose v2+", rc == 0, v)
    rc, v = _run(["git", "--version"])
    add("git", rc == 0, v)
    free = shutil.disk_usage(ROOT).free / 2**30
    add("disk free >= 5 GiB", free >= 5, f"{free:.1f} GiB")
    work = ROOT / "work" / a.name
    rc, head = _run(["git", "-C", str(work), "rev-parse", "HEAD"])
    add(f"local clone work/{a.name} at base", rc == 0 and head == a.base_commit, head[:40] if rc == 0 else "missing (make setup)")
    refs_ok = all(_run(["git", "-C", str(work), "cat-file", "-e", sha])[0] == 0 for sha in a.novelty_refs.values())
    add("novelty refs fetched", refs_ok, ", ".join(f"{k}={v[:8]}" for k, v in a.novelty_refs.items()))
    tag = image.image_tag(a)
    add("task image cached", image.image_exists(tag), tag, required=False)
    # Model access is optional: everything except a live run works without it.
    key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"))
    rc, v = _run([CLAUDE, "--version"], env=child_env(), stdin=subprocess.DEVNULL) if os.path.exists(CLAUDE) or shutil.which(CLAUDE) else (1, "not installed")
    add("claude CLI (live runs only)", rc == 0, v, required=False)
    logged = False
    if rc == 0:
        rc2, s = _run([CLAUDE, "auth", "status"], env=child_env(), stdin=subprocess.DEVNULL)
        try:
            logged = json.loads(s).get("loggedIn", False)
        except ValueError:
            logged = False
    add("model access: key or login (live runs only)", key or logged,
        "key in env" if key else ("logged in" if logged else "none: replay and verify still work"), required=False)
    return out


def main(adapter_path) -> int:
    res = checks(adapter_path)
    bad = 0
    for r in res:
        mark = "ok  " if r["ok"] else ("FAIL" if r["required"] else "warn")
        bad += (not r["ok"]) and r["required"]
        print(f"{mark} {r['check']:45s} {r['detail']}")
    print("doctor:", "green" if not bad else f"{bad} required check(s) failed")
    return 1 if bad else 0
