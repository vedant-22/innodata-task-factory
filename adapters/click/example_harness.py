"""Runs the spec's examples inside the task image (gate G4b). Usage: python example_harness.py IN.json OUT.json

Each example defines a command named `cli`. It is invoked through click's own test runner and the
user-visible output and exit code are recorded. Run once on the base commit and once on the reference.
"""
import json
import sys

from click.testing import CliRunner

examples = json.load(open(sys.argv[1]))
out = []
for e in examples:
    ns = {"__name__": "example"}
    try:
        exec(compile(e["code"], "<example>", "exec"), ns)
        r = CliRunner().invoke(ns["cli"], e["argv"], env=e.get("env") or None, input=e.get("input"))
        exc = r.exception if r.exception and not isinstance(r.exception, SystemExit) else None
        out.append({"output": r.output, "exit_code": r.exit_code,
                    "exception": f"{type(exc).__name__}: {exc}"[:300] if exc else None})
    except BaseException as exc:  # noqa: BLE001 - a broken example on base is an expected outcome
        out.append({"output": None, "exit_code": None, "exception": f"{type(exc).__name__}: {exc}"[:300]})
with open(sys.argv[2], "w") as f:
    json.dump(out, f)
