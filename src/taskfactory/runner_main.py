"""`factory run`: drives a whole run. Detached runs start in their own session, so a dying parent
(for example a terminal or an agent session) does not kill them. One writer per run (lock)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from .config import load_adapter, load_factory
from .llm.claude_cli import ModelLayer, cli_version
from .packager import runner_sha
from .sandbox import fast_lane, image
from .stages import s0_ingest
from .state import Run, factory_version
from .util import ROOT, read_json, write_json
from . import pipeline


def _detach(args, run: Run) -> int:
    argv = [a for a in sys.argv[1:] if a != "--detach"]
    if "--run-id" not in argv and not args.resume:
        argv += ["--run-id", run.run_id]
    log = open(run.dir / "run.log", "a")
    p = subprocess.Popen([sys.executable, "-m", "taskfactory.cli"] + argv, stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(ROOT))
    (run.dir / "detached.pid").write_text(str(p.pid))
    print(f"started run {run.run_id} detached (pid {p.pid}); log: runs/{run.run_id}/run.log")
    return 0


def main(args) -> int:
    a = load_adapter(args.repo)
    cfg = load_factory()
    run_id = args.resume or args.run_id or Run.make_id(a, args.seed, args.batch)
    runs_root = Path(args.runs_root) if getattr(args, "runs_root", None) else None
    run = Run(run_id, root=runs_root)
    if args.detach:
        return _detach(args, run)
    run.acquire()
    logf = open(run.dir / "progress.log", "a")

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    meta = read_json(run.dir / "run.json", {})
    if not meta:
        meta = {"run_id": run_id, "adapter": str(Path(args.repo)), "repo": a.repo_slug, "base_commit": a.base_commit,
                "seed": args.seed, "batch": args.batch, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                "factory_version": factory_version(), "claude_cli": cli_version(), "candidate_file": args.candidate}
        write_json(run.dir / "run.json", meta)
    else:  # a resumed run keeps its own seed and batch, whatever the command line says
        args.seed, args.batch = meta.get("seed", args.seed), meta.get("batch", args.batch)
        args.candidate = args.candidate or meta.get("candidate_file")
    cassettes = ROOT / "cassettes" / run_id
    pool_from = getattr(args, "pool_from", None) or meta.get("pool_from")
    if pool_from and args.mode != "replay":
        # Batch 2 and later reuse the recorded S1 to S3 answers of an earlier run (same prompts, so the same
        # request hashes): no new ideation calls, and replay works from the committed cassettes alone.
        import shutil
        for role in ("cartographer", "ideator", "screener"):
            src, dst = ROOT / "cassettes" / pool_from / role, cassettes / role
            if src.exists() and not dst.exists():
                shutil.copytree(src, dst)
        if meta.get("pool_from") != pool_from:
            meta["pool_from"] = pool_from
            write_json(run.dir / "run.json", meta)
    occ = cassettes / "occupied_at_start.json"
    if args.mode != "replay" and not occ.exists() and not args.candidate:
        from .discovery import occupied_from_other_runs
        write_json(occ, occupied_from_other_runs(run_id))
    if occ.exists() and not (run.dir / "occupied_at_start.json").exists():
        write_json(run.dir / "occupied_at_start.json", read_json(occ))
    elif (run.dir / "occupied_at_start.json").exists() and not occ.exists() and args.mode != "replay":
        write_json(occ, read_json(run.dir / "occupied_at_start.json"))
    ml = ModelLayer(cassettes, run.dir / "ledger_model.jsonl", mode=args.mode, log=log,
                    timeout_sec=cfg["caps"]["call_timeout_sec"], backoff_min=cfg["retry_backoff_min"])
    log(f"run {run_id} mode={args.mode} factory={meta['factory_version']}")
    baseline = s0_ingest.run(a, run, log=log)
    tag = image.ensure_image(a, log=log)
    canonical = runner_sha(fast_lane.runner_files())

    if args.candidate:
        candidates = [json.loads((ROOT / args.candidate).read_text())]
    else:
        from . import discovery  # S1 to S4
        candidates = discovery.run(a, run, ml, cfg, n=args.n, seed=args.seed, batch=args.batch, log=log)
        if args.until == "S4":
            log("stopping after S4 as asked")
            return 0

    only = getattr(args, "only_candidates", None)
    if only:  # replay of shipped tasks: build exactly those
        candidates = [c for c in candidates if c["id"] in only]
    results = read_json(run.dir / "results.json", {})
    current = factory_version()  # --rebuild redoes tasks built by any other factory version
    target = len(candidates) if only else 1 if args.candidate else args.n
    lock = threading.Lock()
    queue = list(candidates)

    def is_done(key):
        r = results.get(key, {})
        return r.get("status") in ("valid", "dropped", "invalid") and (not args.rebuild or r.get("factory") == current)

    def n_valid():
        return sum(1 for k, r in results.items() if r.get("status") == "valid" and is_done(k))

    def build_one(cand):
        key = cand["id"]
        try:
            b = pipeline.TaskBuild(a, run, ml, cfg, cand, tag, baseline, args.seed, log=log).build()
            with lock:
                results[key] = {"status": "built", "build": b, "factory": current}
                write_json(run.dir / "results.json", results)
            if args.until == "S8":
                return
            v = pipeline.validate(a, run, tag, b, canonical, args.arm_runs, args.amd_runs, log=log)
            with lock:
                results[key] = {"status": "valid" if v["valid"] else "invalid", "build": b,
                                "validation": {"valid": v["valid"], "parity": v["parity"], "g15": v["g15"]["passed"],
                                               "g8": v["g8"]["passed"], "lint": v["g8"]["lint"]},
                                "factory": current}
            log(f"[{key}] {'VALID' if v['valid'] else 'NOT VALID'}")
        except pipeline.Dropped as e:
            with lock:
                results[key] = {"status": "dropped", "stage": e.stage, "gate": e.gate, "detail": e.detail,
                                "factory": current}
            run.ledger(event="drop", task=key, stage=e.stage, gate=e.gate, detail=e.detail)
            log(f"[{key}] DROPPED at {e.stage}/{e.gate}: {str(e.detail)[:300]}")
        except Exception as e:  # noqa: BLE001 - one task's crash must not stop the run
            with lock:
                results[key] = {"status": "error", "error": repr(e), "trace": traceback.format_exc()[-3000:]}
            log(f"[{key}] ERROR {e!r}")
        with lock:
            write_json(run.dir / "results.json", results)

    running = set()

    def worker():
        while True:
            with lock:
                if n_valid() + len(running) >= target:
                    return
                nxt = next((c for c in queue if not is_done(c["id"]) and c["id"] not in running), None)
                if nxt is None:
                    return
                queue.remove(nxt)
                running.add(nxt["id"])
            try:
                build_one(nxt)
            finally:
                with lock:
                    running.discard(nxt["id"])

    workers = [threading.Thread(target=worker) for _ in range(cfg["caps"]["parallel_model_tasks"])]
    for w in workers:
        w.start()
        time.sleep(2)
    for w in workers:
        w.join()
    log(f"done: {sum(1 for r in results.values() if r.get('status') == 'valid')} valid of {len(results)}; "
        f"model calls this process {ml.calls}, drift {ml.drift_count}")
    return 0
