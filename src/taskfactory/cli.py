"""Command line: `factory <command>`. Run `factory --help` for the list."""
from __future__ import annotations

import argparse
import sys

from .util import ROOT, write_json


def cmd_doctor(args):
    from . import doctor
    return doctor.main(args.repo)


def cmd_selfcheck(args):
    from . import selfcheck
    from .config import load_adapter
    a = load_adapter(args.repo)
    res = selfcheck.run_all(a)
    out = ROOT / (args.out or "evidence/selfcheck_runner.json")
    write_json(out, res)
    bad = [r["canary"] for r in res if not r["ok"]]
    print(f"selfcheck: {len(res) - len(bad)} of {len(res)} canaries behaved as required" + (f", failed: {bad}" if bad else ""))
    return 1 if bad else 0


def cmd_selfcheck_gates(args):
    from . import selfcheck_gates
    from .config import load_adapter
    a = load_adapter(args.repo)
    set_dir = ROOT / args.set if args.set else max((ROOT / "outputs").glob("*/shipped.json"), key=lambda p: p.stat().st_mtime).parent
    res = selfcheck_gates.run_all(a, set_dir)
    write_json(ROOT / "evidence/selfcheck_gates.json", res)
    for r in res:
        print(f"  {r['gate']:4} {r['input'][:70]:70} expected {r['expected']:6} observed {r['observed']:6} {'ok' if r['ok'] else 'FAIL'}")
    bad = [r for r in res if not r["ok"]]
    print(f"selfcheck-gates: {len(res) - len(bad)} of {len(res)} gate canaries behaved as required")
    return 1 if bad else 0


def cmd_image(args):
    from .config import load_adapter
    from .sandbox import image
    a = load_adapter(args.repo)
    print(image.ensure_image(a, platform=args.platform))
    return 0


def cmd_run(args):
    from . import runner_main
    return runner_main.main(args)


def cmd_verify(args):
    from . import verify
    return verify.main(args.set, args.platform, args.only)


def cmd_publish(args):
    from . import publish
    from .config import load_adapter
    res = publish.publish(load_adapter(args.repo), args.runs.split(","))
    print(f"published {len(res['tasks'])} tasks to {res['set']}")
    return 0


def cmd_replay(args):
    from . import replay
    return replay.main(args.set, args.only.split(",") if args.only else None, args.repo)


def cmd_harden(args):
    if args.detach:
        import subprocess, sys
        from .util import ROOT
        argv = [x for x in sys.argv[1:] if x != "--detach"]
        log = open(ROOT / "runs" / args.run / "harden.out", "a")
        p = subprocess.Popen([sys.executable, "-m", "taskfactory.cli"] + argv, stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(ROOT))
        print(f"harden started detached (pid {p.pid}); log: runs/{args.run}/harden.log")
        return 0
    from . import harden_main
    return harden_main.main(args)


def cmd_demo(args):
    from . import demo
    return demo.main(args.set, args.repo, args.task)


def cmd_report(args):
    from .config import load_adapter
    from .report import build
    from .util import ROOT, read_json
    from pathlib import Path
    sets = [Path(args.set)] if args.set else sorted((ROOT / "outputs").glob("*/"))
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    runs = args.runs.split(",") if args.runs else sorted({r["run_id"] for r in read_json(sd / "shipped.json", [])})
    rep = build(load_adapter(args.repo), sd, runs)
    print(f"report: {len(rep['tasks'])} tasks, written {sd.name}/report.json, REPORT.md, evidence/index.html")
    return 0


def cmd_diversity(args):
    from .config import load_adapter
    from .evidence import diversity
    from .sandbox import image
    from .util import ROOT
    from pathlib import Path
    sets = [Path(args.set)] if args.set else sorted((ROOT / "outputs").glob("*/"))
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    a = load_adapter(args.repo)
    res = diversity.run(a, image.ensure_image(a), sd)
    fp = res["footprint"]
    print(f"diversity: {res['distinct']}, label violations {res['label_violations']}, footprint max pair "
          f"{fp['max_pair']} (banner pair {fp['banner_pair_jaccard']}), all pairs below controls "
          f"{fp['all_pairs_below_controls']}, banner refused by G3 {res['banner_canary']['g3_refuses']}")
    return 0 if res["passed_p0"] else 1


def cmd_docs(args):
    from .util import ROOT
    from pathlib import Path
    from . import docs
    sets = [Path(args.set)] if args.set else sorted((ROOT / "outputs").glob("*/"))
    sd = sets[0] if sets[0].is_absolute() else ROOT / sets[0]
    return docs.main(sd)


def main(argv=None):
    p = argparse.ArgumentParser(prog="factory", description="Coding task factory")
    p.add_argument("--repo", default=None, help="adapter yaml (default: default_adapter in factory.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check prerequisites").set_defaults(fn=cmd_doctor)
    s = sub.add_parser("selfcheck", help="run every canary")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_selfcheck)
    s = sub.add_parser("selfcheck-gates", help="gate canaries: real input passes, planted bad input is rejected (no Docker)")
    s.add_argument("--set")
    s.set_defaults(fn=cmd_selfcheck_gates)
    s = sub.add_parser("image", help="build or reuse the task environment image")
    s.add_argument("--platform")
    s.set_defaults(fn=cmd_image)
    s = sub.add_parser("run", help="run the pipeline (live calls are recorded, recorded calls are reused)")
    s.add_argument("--candidate", help="a single hand-picked candidate json (skips S1 to S4)")
    s.add_argument("--n", type=int, default=5)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--batch", type=int, default=1)
    s.add_argument("--run-id")
    s.add_argument("--resume", help="run id to resume")
    s.add_argument("--mode", default="auto", choices=["auto", "record", "replay"])
    s.add_argument("--arm-runs", type=int, default=3)
    s.add_argument("--amd-runs", type=int, default=1)
    s.add_argument("--until", default="S9", help="last stage to run")
    s.add_argument("--rebuild", action="store_true", help="rebuild tasks finished by an older factory version")
    s.add_argument("--pool-from", help="reuse the recorded S1 to S3 answers of this earlier run (batch 2)")
    s.add_argument("--only-candidates", type=lambda x: x.split(","),
                   help="build only these candidate ids (with --resume --rebuild: regenerate one task)")
    s.add_argument("--runs-root")
    s.add_argument("--detach", action="store_true", help="start in a new session, log to runs/<id>/run.log")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("verify", help="official nop and oracle on every shipped task")
    s.add_argument("--set")
    s.add_argument("--platform")
    s.add_argument("--only")
    s.set_defaults(fn=cmd_verify)
    s = sub.add_parser("publish", help="copy VALID tasks of runs into outputs/<set>/")
    s.add_argument("--runs", required=True, help="comma-separated run ids")
    s.set_defaults(fn=cmd_publish)
    s = sub.add_parser("replay", help="rebuild shipped packages from cassettes and compare byte for byte")
    s.add_argument("--set", help="task set folder (default: the first one under outputs/)")
    s.add_argument("--only")
    s.set_defaults(fn=cmd_replay)
    s = sub.add_parser("harden", help="S10 gates on every VALID task of a run")
    s.add_argument("--run", required=True)
    s.add_argument("--only")
    s.add_argument("--steps")
    s.add_argument("--mode", default="auto", choices=["auto", "record", "replay"])
    s.add_argument("--detach", action="store_true")
    s.set_defaults(fn=cmd_harden)
    s = sub.add_parser("demo", help="end to end in under three minutes: replayed answers, live Docker and Harbor")
    s.add_argument("--set")
    s.add_argument("--task")
    s.set_defaults(fn=cmd_demo)
    s = sub.add_parser("docs", help="render report numbers into the docs, then claims_check")
    s.add_argument("--set")
    s.set_defaults(fn=cmd_docs)
    s = sub.add_parser("diversity", help="G16: derived labels, execution footprints, banner canary (Docker)")
    s.add_argument("--set")
    s.set_defaults(fn=cmd_diversity)
    s = sub.add_parser("report", help="S11: report.json, REPORT.md and evidence/index.html for a task set")
    s.add_argument("--set")
    s.add_argument("--runs", help="comma-separated run ids (default: the runs in shipped.json)")
    s.set_defaults(fn=cmd_report)
    args = p.parse_args(argv)
    if not args.repo:
        from .config import load_factory
        args.repo = load_factory().get("default_adapter")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
