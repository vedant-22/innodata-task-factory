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


def cmd_image(args):
    from .config import load_adapter
    from .sandbox import image
    a = load_adapter(args.repo)
    print(image.ensure_image(a, platform=args.platform))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="factory", description="Coding task factory")
    p.add_argument("--repo", default=None, help="adapter yaml (default: default_adapter in factory.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check prerequisites").set_defaults(fn=cmd_doctor)
    s = sub.add_parser("selfcheck", help="run every canary")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_selfcheck)
    s = sub.add_parser("image", help="build or reuse the task environment image")
    s.add_argument("--platform")
    s.set_defaults(fn=cmd_image)
    args = p.parse_args(argv)
    if not args.repo:
        from .config import load_factory
        args.repo = load_factory().get("default_adapter")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
