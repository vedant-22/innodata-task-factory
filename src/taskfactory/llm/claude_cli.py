"""Model layer: headless Claude Code (`claude -p`) with a scrubbed environment, recording and replay.

Every call goes through `ModelLayer.call(role, task_id, call_name, attempt, request)`.
- record mode: run the CLI, write cassettes/<set>/<role>/<task_id>/<call_name>.<attempt>.json
- replay mode: read that file, compare the request hash (a mismatch is counted as drift), never run a model
- auto mode: replay when a recording exists, otherwise record (this is how `--resume` reuses every call)
Structured calls return the JSON object. Agent calls run in a scratch checkout and return its `git diff`.
Infrastructure errors (usage limit, auth, CLI crash, timeout, malformed reply) are retried with backoff
and written to the ledger. They never count as a repair attempt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ROOT, dumps, sha256_bytes, write_json
from . import errors

CLAUDE = os.environ.get("TF_CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude")
AGENT_TOOLS = "Read,Edit,Write,Glob,Grep"
_ledger_lock = threading.Lock()
_concurrency = threading.BoundedSemaphore(int(os.environ.get("TF_MAX_MODEL_CALLS", "4")))
_LIVE: set = set()  # process groups of `claude -p` children that are still running


def kill_children(*_):
    """Kills every live model child. Each child runs in its own process group (so a wall-clock expiry can kill
    the whole group), which also means a signal to the factory does not reach it. So the factory does it here."""
    import signal as _s
    for pid in list(_LIVE):
        try:
            os.killpg(pid, _s.SIGKILL)
        except OSError:
            pass


def install_child_reaper():
    """On SIGTERM, SIGINT, SIGHUP and normal exit, no `claude -p` child is left behind."""
    import atexit
    import signal as _s
    atexit.register(kill_children)
    if threading.current_thread() is not threading.main_thread():
        return

    def handler(signum, frame):
        kill_children()
        _s.signal(signum, _s.SIG_DFL)
        os.kill(os.getpid(), signum)

    for sig in (_s.SIGTERM, _s.SIGINT, _s.SIGHUP):
        _s.signal(sig, handler)


def child_env() -> dict:
    """Built from scratch. USER is required: without it the CLI answers 'Not logged in' (measured)."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", str(Path.home())),
        "USER": os.environ.get("USER") or os.environ.get("LOGNAME") or "user",
        "LANG": "C.UTF-8",
        "DISABLE_AUTOUPDATER": "1",
    }
    for k in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def cli_version() -> str:
    try:
        return subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, env=child_env(),
                              stdin=subprocess.DEVNULL, timeout=60).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return f"unavailable ({e})"


def request_hash(request: dict) -> str:
    """Hash of everything that decides the answer. Paths that differ per machine are not part of it."""
    keep = {k: v for k, v in request.items() if k not in ("cwd",)}
    return sha256_bytes(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode())


@dataclass
class CallResult:
    output: object                    # dict for structured calls, {"diff": str, "final": str} for agent calls
    meta: dict = field(default_factory=dict)
    replayed: bool = False
    drift: bool = False


class ModelLayer:
    def __init__(self, cassette_dir: Path, ledger_path: Path, mode: str = "auto", log=print,
                 timeout_sec: int = 2400, backoff_min=(1, 2, 5, 15, 30), pause_file: Path | None = None):
        assert mode in ("record", "replay", "auto")
        self.cassettes = Path(cassette_dir)
        self.ledger_path = Path(ledger_path)
        self.mode = mode
        self.log = log
        self.timeout = timeout_sec
        self.backoff = list(backoff_min)
        self.pause_file = pause_file or (ROOT / "ops" / "PAUSE")
        self.drift_count = 0
        self.calls = 0
        if mode != "replay":
            install_child_reaper()

    # ----- bookkeeping -----
    def cassette_path(self, role, task_id, call_name, attempt) -> Path:
        return self.cassettes / role / (task_id or "_run") / f"{call_name}.{attempt}.json"

    def ledger(self, **rec):
        rec.setdefault("at", time.strftime("%Y-%m-%dT%H:%M:%S"))
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with _ledger_lock, open(self.ledger_path, "a") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")

    # ----- public entry -----
    def call(self, role: str, task_id: str | None, call_name: str, attempt: int, request: dict,
             cwd: Path | None = None) -> CallResult:
        path = self.cassette_path(role, task_id, call_name, attempt)
        h = request_hash(request)
        if self.mode in ("replay", "auto") and path.exists():
            rec = json.loads(path.read_text())
            # The cassette names the model and effort that answered. When the factory settings move a role to
            # another model later (6 Dec: every role moved to Opus 5.5 at high under usage limits), a recorded call
            # still replays under the model it was recorded with. Any other change to the request is still drift.
            rr = rec.get("request") or {}
            pinned = dict(request, **{k: rr[k] for k in ("model", "effort") if k in rr})
            if request_hash(pinned) == rec.get("request_hash"):
                request, h = pinned, rec.get("request_hash")
            drift = rec.get("request_hash") != h
            if drift:
                self.drift_count += 1
                # Keep the new request next to the ledger so the change can be diffed against the cassette.
                write_json(self.ledger_path.parent / "drift" / role / (task_id or "_run") / f"{call_name}.{attempt}.json",
                           {"request_hash": h, "request": request})
            self.ledger(event="replay", role=role, task=task_id, call=call_name, attempt=attempt, drift=drift)
            if drift and self.mode == "auto":
                self.log(f"  [model] {role}/{call_name}.{attempt}: request changed since recording, re-recording")
            else:
                return CallResult(rec["response"], rec.get("meta", {}), replayed=True, drift=drift)
        if self.mode == "replay":
            raise errors.ReplayMissing(str(path.relative_to(self.cassettes)))
        with _concurrency:
            out, meta = self._run_with_retries(role, task_id, call_name, attempt, request, cwd)
        write_json(path, {"role": role, "task_id": task_id, "call": call_name, "attempt": attempt,
                          "request": request, "request_hash": h, "response": out, "meta": meta})
        # Hand back what the cassette holds (sorted keys), not the live object, so a live build and its
        # replay see the same dict order (the env of an example once rendered differently).
        rec = json.loads(path.read_text())
        return CallResult(rec["response"], rec.get("meta", {}))

    # ----- live calls -----
    def _wait_pause(self):
        while self.pause_file.exists():
            self.log("  [model] ops/PAUSE present, waiting")
            time.sleep(60)

    def _run_with_retries(self, role, task_id, call_name, attempt, request, cwd):
        tries = 0
        while True:
            self._wait_pause()
            t0 = time.time()
            try:
                if request.get("mode") == "agent":
                    out, meta = self._agent(request, cwd)
                else:
                    out, meta = self._structured(request, cwd)
                meta["seconds"] = round(time.time() - t0, 1)
                self.calls += 1
                self.ledger(event="call", role=role, task=task_id, call=call_name, attempt=attempt,
                            model=request.get("model"), effort=request.get("effort"),
                            seconds=meta["seconds"], cost_usd=meta.get("cost_usd"),
                            input_tokens=meta.get("input_tokens"), output_tokens=meta.get("output_tokens"))
                return out, meta
            except errors.InfraError as e:
                wait = self.backoff[min(tries, len(self.backoff) - 1)] * 60
                if isinstance(e, errors.UsageLimit):
                    # Sleep until the reset time the CLI names, when it names one.
                    wait = errors.reset_wait_sec(str(e)) or max(wait, 300)
                tries += 1
                self.ledger(event="infra_error", kind=e.kind, role=role, task=task_id, call=call_name,
                            attempt=attempt, try_no=tries, wait_sec=wait, detail=str(e)[:300])
                self.log(f"  [model] {role}/{call_name}: {e.kind}, waiting {wait // 60} min (try {tries})")
                if tries >= 12 and not isinstance(e, errors.UsageLimit):
                    raise
                time.sleep(wait)

    def _base_cmd(self, request) -> list[str]:
        cmd = [CLAUDE, "-p", "--model", request["model"]]
        if request.get("effort"):
            cmd += ["--effort", request["effort"]]
        cmd += ["--setting-sources", "", "--no-session-persistence", "--strict-mcp-config",
                "--system-prompt", request.get("system", "")]
        return cmd

    def _exec(self, cmd, prompt, cwd=None):
        """Runs one CLI call under a wall-clock deadline. subprocess timeouts use the monotonic clock,
        which stops while the Mac sleeps, so a call cut by a sleep used to hang for hours (measured
        6 Dec). Here the deadline is checked against time.time() and the whole process group is killed."""
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=child_env(), cwd=str(cwd) if cwd else None,
                             start_new_session=True)
        _LIVE.add(p.pid)
        try:
            return self._wait(p, cmd, prompt)
        finally:
            _LIVE.discard(p.pid)

    def _wait(self, p, cmd, prompt):
        deadline = time.time() + self.timeout
        box: dict = {}

        def pump():
            box["out"], box["err"] = p.communicate(input=prompt)

        th = threading.Thread(target=pump, daemon=True)
        th.start()
        while th.is_alive():
            th.join(15)
            if th.is_alive() and time.time() > deadline:
                try:
                    os.killpg(p.pid, 9)
                except OSError:
                    p.kill()
                th.join(30)
                raise errors.CallTimeout(f"no answer in {self.timeout} s (wall clock)")
        return subprocess.CompletedProcess(cmd, p.returncode, box.get("out", ""), box.get("err", ""))

    def _structured(self, request, cwd=None):
        # Read-only tools (Read, Glob, Grep) are allowed for roles that study the base checkout.
        cmd = self._base_cmd(request) + ["--output-format", "json", "--tools", request.get("tools", "")]
        if request.get("schema"):
            cmd += ["--json-schema", json.dumps(request["schema"])]
        p = self._exec(cmd, request["prompt"], cwd=cwd)
        try:
            res = json.loads(p.stdout)
        except ValueError:
            err = errors.classify(p.stdout + p.stderr, p.returncode)
            raise err or errors.Malformed(f"not JSON: {p.stdout[-300:]} {p.stderr[-300:]}")
        if res.get("is_error"):
            raise errors.classify(str(res.get("result")) + p.stderr, 1) or errors.CliCrash(str(res)[:300])
        obj = res.get("structured_output")
        if request.get("schema") and not isinstance(obj, dict):
            # Some replies put the JSON in `result` instead.
            try:
                obj = json.loads(res.get("result") or "")
            except ValueError:
                raise errors.Malformed("no structured_output in reply")
        if not request.get("schema"):
            obj = {"text": res.get("result", "")}
        return obj, _meta(res)

    def _agent(self, request, cwd):
        if cwd is None:
            raise ValueError("agent call needs a scratch checkout as cwd")
        cmd = self._base_cmd(request) + ["--output-format", "stream-json", "--verbose",
                                         "--tools", request.get("tools", AGENT_TOOLS),
                                         "--permission-mode", "acceptEdits"]
        p = self._exec(cmd, request["prompt"], cwd=cwd)
        events, final = [], None
        for line in p.stdout.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            events.append(ev)
            if ev.get("type") == "result":
                final = ev
        if final is None:
            raise errors.classify(p.stdout[-3000:] + p.stderr, p.returncode) or errors.Malformed("no result event")
        if final.get("is_error"):
            raise errors.classify(str(final.get("result")) + p.stderr, 1) or errors.CliCrash(str(final)[:300])
        subprocess.run(["git", "-C", str(cwd), "add", "-A"], capture_output=True)
        diff = subprocess.run(["git", "-C", str(cwd), "diff", "--cached", "--no-color", "--no-ext-diff"],
                              capture_output=True, text=True).stdout
        tool_paths = audit_paths(events)
        meta = _meta(final)
        meta["tool_calls"] = len(tool_paths)
        meta["outside_paths"] = sorted({p for p in tool_paths if not _inside(p, cwd)})
        return {"diff": diff, "final": final.get("result", "")}, meta


def _inside(path: str, cwd: Path) -> bool:
    try:
        p = Path(path)
        if not p.is_absolute():
            return True
        p.resolve().relative_to(Path(cwd).resolve())
        return True
    except ValueError:
        return False


def audit_paths(events: list[dict]) -> list[str]:
    """Every file path a tool call touched, read from the stream-json transcript."""
    out = []
    for ev in events:
        msg = ev.get("message") or {}
        for part in msg.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                inp = part.get("input") or {}
                for k in ("file_path", "path", "notebook_path"):
                    if isinstance(inp.get(k), str):
                        out.append(inp[k])
    return out


def _meta(res: dict) -> dict:
    u = res.get("usage") or {}
    return {
        "cost_usd": res.get("total_cost_usd"),
        "duration_ms": res.get("duration_ms"),
        "input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
        + (u.get("cache_creation_input_tokens") or 0),
        "output_tokens": u.get("output_tokens"),
        "num_turns": res.get("num_turns"),
        "models": sorted((res.get("modelUsage") or {}).keys()),
    }


def dump_request(request: dict) -> str:
    return dumps(request)
