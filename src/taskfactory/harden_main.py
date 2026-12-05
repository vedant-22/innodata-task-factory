"""`factory harden --run <id>`: S10 on every VALID task of a run (resumable, step results cached)."""
from __future__ import annotations

import concurrent.futures as cf
import time
from pathlib import Path

from .config import load_adapter, load_factory
from .llm.claude_cli import ModelLayer
from .sandbox import image
from .stages import s10_harden
from .state import Run
from .util import ROOT, read_json, write_json


def main(args) -> int:
    a = load_adapter(args.repo)
    cfg = load_factory()
    run = Run(args.run)
    logf = open(run.dir / "harden.log", "a")

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    ml = ModelLayer(ROOT / "cassettes" / args.run, run.dir / "ledger_model.jsonl", mode=args.mode, log=log,
                    timeout_sec=cfg["caps"]["call_timeout_sec"], backoff_min=cfg["retry_backoff_min"])
    tag = image.ensure_image(a)
    results = read_json(run.dir / "results.json", {})
    steps = tuple(args.steps.split(",")) if args.steps else ("G9", "T1", "T3", "G13", "G10", "G11", "G14", "T2")
    todo = [(k, r) for k, r in sorted(results.items()) if r.get("status") == "valid"
            and (not args.only or r["build"]["task_id"] in args.only.split(","))]

    def one(item):
        key, r = item
        b = r["build"]
        pkg = run.dir / "packages" / b["task_id"]
        ev = run.dir / "evidence" / b["task_id"]
        issue = ((b.get("labels") or {}).get("declared") or {}).get("grounding_issue")
        cand = read_json(run.dir / "tasks" / key / "candidate.json", {}) or {}
        issue = issue or (cand.get("grounding") or {}).get("issue")
        log(f"[{b['task_id']}] S10 start")
        res = s10_harden.run(a, ml, cfg["roles"], run.run_id, key, tag, pkg, b["spec"], ev, issue=issue,
                             steps=steps, log=lambda m: log(f"[{b['task_id']}] {m}"))
        summary = {k: v.get("passed", v.get("f2p_kill_rate")) for k, v in res.items()}
        log(f"[{b['task_id']}] S10 done {summary}")
        return b["task_id"], summary

    with cf.ThreadPoolExecutor(cfg["caps"]["parallel_model_tasks"]) as ex:
        out = dict(ex.map(one, todo))
    write_json(run.dir / "harden_summary.json", out)
    return 0
