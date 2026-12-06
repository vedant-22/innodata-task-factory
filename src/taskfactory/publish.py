"""Publishes the VALID tasks of one or more runs into outputs/<set>/: pure Harbor packages under tasks/,
everything else under evidence/<task_id>/. Copies only, so the shipped bytes are the run's bytes."""
from __future__ import annotations

import shutil
from pathlib import Path

from .config import Adapter
from .util import ROOT, read_json, rel, write_json


def set_name(a: Adapter) -> str:
    return f"{a.name}-{a.base_ref}-{a.base8}"


def _copy_tree(src: Path, dst: Path):
    for p in sorted(src.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            q = dst / p.relative_to(src)
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)


def publish(a: Adapter, run_ids: list[str], out_root: Path | None = None, statuses=("valid",)) -> dict:
    out = (out_root or ROOT / "outputs") / set_name(a)
    shipped = []
    for rid in run_ids:
        rdir = ROOT / "runs" / rid
        results = read_json(rdir / "results.json", {})
        for key, r in sorted(results.items()):
            if r.get("status") not in statuses:
                continue
            b = r["build"]
            tid = b["task_id"]
            pkg = rdir / "packages" / tid
            dst = out / "tasks" / tid
            if dst.exists():
                for p in sorted(dst.rglob("*"), reverse=True):
                    p.unlink() if p.is_file() else p.rmdir()
            _copy_tree(pkg, dst)
            ev = out / "evidence" / tid
            ev.mkdir(parents=True, exist_ok=True)
            tdir = rdir / "tasks" / key
            for name in ("spec.json", "labels.json", "package.json"):
                if (tdir / name).exists():
                    shutil.copy2(tdir / name, ev / name)
            rounds = sorted(tdir.glob("s8_round*.json"))
            if rounds:
                shutil.copy2(rounds[-1], ev / "s8_final.json")
            evsrc = rdir / "evidence" / tid
            if (evsrc / "matrix.json").exists():
                shutil.copy2(evsrc / "matrix.json", ev / "matrix.json")
                for res in sorted((evsrc / "harbor").glob("*/*/*/result.json")):
                    run_name = res.parents[2].name
                    d = ev / "matrix" / run_name
                    d.mkdir(parents=True, exist_ok=True)
                    # Harbor writes absolute host paths. Shipped evidence uses repo-relative ones.
                    txt = res.read_text().replace(f"file://{ROOT}/", "file://./").replace(f"{ROOT}/", "./")
                    (d / "result.json").write_text(txt)
                    for f in ("report.json", "reward.txt", "test-stdout.txt", "regression.log", "feature.log"):
                        src = res.parent / "verifier" / f
                        if src.exists():
                            shutil.copy2(src, d / f)
                    cmd = res.parents[2] / "command.txt"
                    if cmd.exists():
                        shutil.copy2(cmd, d / "command.txt")
            # S10 hardening evidence, when the run has it.
            if (evsrc / "hardening.json").exists():
                shutil.copy2(evsrc / "hardening.json", ev / "hardening.json")
            if (evsrc / "blind").exists():
                _copy_tree(evsrc / "blind", ev / "blind")
            write_json(ev / "build.json", {k: (rel(v) if k == "package_dir" else v) for k, v in b.items() if k != "spec"})
            shipped.append({"task_id": tid, "run_id": rid, "candidate": key})
        # The run manifest travels with the cassettes, so `make replay` works from a fresh clone.
        meta = read_json(rdir / "run.json", {})
        sel = read_json(rdir / "s4" / "selection.json", {})
        meta["n"] = sel.get("n", 1)
        write_json(ROOT / "cassettes" / rid / "run.json", meta)
    write_json(out / "shipped.json", shipped)
    return {"set": str(out.relative_to(ROOT)), "tasks": shipped}
