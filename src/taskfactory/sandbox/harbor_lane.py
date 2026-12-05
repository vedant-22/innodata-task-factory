"""Harbor lane: the organiser's literal commands. G8 and every headline number come from here.

    harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y
    harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y

amd64 runs add DOCKER_DEFAULT_PLATFORM=linux/amd64 to the environment and change nothing else.
The result sits at <out>/<job>/<trial>/result.json, key verifier_result.rewards.reward, with the grader's
report.json in verifier/ beside it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from ..util import docker_lock, rel

HARBOR = os.environ.get("TF_HARBOR") or shutil.which("harbor") or "harbor"


def command(task_dir: Path, agent: str, out_dir: Path) -> list[str]:
    return [HARBOR, "run", "-p", str(task_dir), "-a", agent, "-k", "1", "-o", str(out_dir), "--no-delete", "-y"]


def run(task_dir: Path, agent: str, out_dir: Path, platform: str | None = None, timeout: int = 1800) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    if platform:
        env["DOCKER_DEFAULT_PLATFORM"] = platform
    cmd = command(task_dir, agent, out_dir)
    shown = (f"DOCKER_DEFAULT_PLATFORM={platform} " if platform else "") + " ".join(
        ["harbor"] + [rel(Path(c)) if os.path.sep in c else c for c in cmd[1:]])
    t0 = time.time()
    with docker_lock():
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
            rc, tail = p.returncode, (p.stdout + p.stderr)[-3000:]
        except subprocess.TimeoutExpired:
            rc, tail = None, "timeout"
    secs = round(time.time() - t0, 1)
    (out_dir / "command.txt").write_text(shown + "\n")
    (out_dir / "harbor_output.txt").write_text(tail)
    results = sorted(out_dir.glob("*/*/result.json"), key=lambda p: p.stat().st_mtime)
    res = {"agent": agent, "platform": platform or "native", "command": shown, "exit_code": rc, "seconds": secs,
           "reward": None, "exception": None, "report": None, "result_path": None}
    if results:
        rp = results[-1]
        data = json.loads(rp.read_text())
        vr = (data.get("verifier_result") or {}).get("rewards") or {}
        res["reward"] = vr.get("reward")
        res["exception"] = bool(data.get("exception_info"))
        res["result_path"] = rel(rp)
        rep = rp.parent / "verifier" / "report.json"
        if rep.exists():
            res["report"] = json.loads(rep.read_text())
        res["reward_json_on_host"] = (rp.parent / "verifier" / "reward.json").exists()
    return res


def lint(task_dir: Path) -> dict:
    p = subprocess.run([HARBOR, "lint", str(task_dir)], capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    return {"exit_code": p.returncode, "output": out, "clean": p.returncode == 0 and not out}
