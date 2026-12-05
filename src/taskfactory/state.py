"""Run folder, state machine and ledger.

runs/<run_id>/
  run.json           adapter, seed, batch, factory version, start time
  state.json         status per (stage, task)
  ledger.jsonl       one line per stage attempt, gate verdict, model call and infrastructure wait
  lock               fcntl lock: one writer per run
  s0/ ...            stage outputs; per task under tasks/<task_id>/<stage>/
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from .config import Adapter
from .util import ROOT, read_json, write_json

_lock = threading.Lock()


def factory_version() -> str:
    """git tree hash of src/, prompts/ and templates: changes whenever the factory logic changes."""
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD:src", "HEAD:prompts"],
                             capture_output=True, text=True).stdout.split()
        return "-".join(x[:10] for x in out) or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


class Run:
    def __init__(self, run_id: str, root: Path | None = None):
        self.run_id = run_id
        self.dir = (root or ROOT / "runs") / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lockfh = None

    # --- identity ---
    @staticmethod
    def make_id(a: Adapter, seed: int, batch: int) -> str:
        return f"{a.name}-{a.base8}-s{seed}-b{batch}"

    def acquire(self):
        self._lockfh = open(self.dir / "lock", "a+")
        try:
            fcntl.flock(self._lockfh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"run {self.run_id} is locked by another process")
        (self.dir / "pid").write_text(str(os.getpid()))

    # --- paths ---
    def stage_dir(self, stage: str, task_id: str | None = None) -> Path:
        d = self.dir / ("tasks/" + task_id if task_id else "") / stage
        d.mkdir(parents=True, exist_ok=True)
        return d

    def task_dir(self, task_id: str) -> Path:
        d = self.dir / "tasks" / task_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    # --- state ---
    def state(self) -> dict:
        return read_json(self.dir / "state.json", {})

    def set_state(self, key: str, **values):
        with _lock:
            st = self.state()
            cur = st.get(key, {})
            cur.update(values)
            st[key] = cur
            write_json(self.dir / "state.json", st)

    def get(self, key: str) -> dict:
        return self.state().get(key, {})

    # --- ledger ---
    def ledger(self, **rec):
        rec.setdefault("at", time.strftime("%Y-%m-%dT%H:%M:%S"))
        with _lock, open(self.dir / "ledger.jsonl", "a") as f:
            f.write(json.dumps(rec, sort_keys=True, default=str) + "\n")

    def gate(self, gate: str, task_id: str | None, passed: bool, detail=None, attempt: int = 1, route=None):
        self.ledger(event="gate", gate=gate, task=task_id, passed=passed, attempt=attempt, route=route,
                    detail=detail)
        return passed
