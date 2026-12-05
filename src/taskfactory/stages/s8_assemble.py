"""S8 assemble: run base and reference states with the feature tests (3 runs each), derive F2P and P2P by
running, classify why each feature test fails on base, run the examples (G7 agreement, G4b examples).

Nothing here comes from a model. The lists are what the container says.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import Adapter
from ..sandbox import fast_lane
from ..util import ROOT

RUNS = 3
MISSING_SURFACE = re.compile(
    r"AttributeError|ImportError|ModuleNotFoundError|NameError|unexpected keyword argument|"
    r"got an unexpected|takes \d+ positional argument|No such option|NoSuchOption|has no attribute|"
    r"cannot import name", re.I)

EXAMPLES_SCRIPT = r"""
cd /app
for p in /tf_in/patches/*.patch; do [ -s "$p" ] && git apply --whitespace=nowarn "$p"; done
install -d -m 777 /tmp/tfex
DROP=""
if command -v setpriv >/dev/null 2>&1; then DROP="setpriv --reuid=4242 --regid=4242 --clear-groups"; fi
$DROP env -i PATH="$PATH" HOME=/tmp/tfex LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC TERM=dumb PYTHONHASHSEED=0 \
  PYTHONDONTWRITEBYTECODE=1 timeout -k 5 120 python /tf_in/harness.py /tf_in/examples.json /tmp/tfex/out.json \
  > /tmp/tfex/log.txt 2>&1
cp /tmp/tfex/out.json /tmp/tfex/log.txt /logs/verifier/ 2>/dev/null
true
"""


def node_function(node_id: str) -> str:
    return node_id.split("::")[-1].split("[")[0]


def classify_base_failure(detail: dict | None, outcome: str) -> str:
    text = ""
    if detail:
        text = (detail.get("message") or "") + "\n" + "\n".join(detail.get("e_lines") or [])
    return "missing_surface" if MISSING_SURFACE.search(text) else "behaviour_diff"


def run_examples(a: Adapter, image: str, examples: list[dict], patch: str | None) -> list[dict]:
    harness = (ROOT / a.extra["example_harness"]).read_bytes()
    inputs = {"tf_in/harness.py": harness, "tf_in/examples.json": json.dumps(examples).encode()}
    if patch:
        inputs["tf_in/patches/00.patch"] = patch.encode()
    res = fast_lane.run_script(image, EXAMPLES_SCRIPT, inputs, timeout=300)
    try:
        return json.loads(res.text("logs/verifier/out.json"))
    except ValueError:
        return [{"output": None, "exit_code": None, "exception": "harness failed: " + res.text("logs/verifier/log.txt")[-300:]}
                for _ in examples]


def check_examples(spec: dict, base_out: list[dict], ref_out: list[dict]) -> list[dict]:
    res = []
    for i, (e, b, r) in enumerate(zip(spec["examples"], base_out, ref_out), 1):
        match_ref = r.get("output") == e["expected_output"] and r.get("exit_code") == e["expected_exit_code"]
        differs_base = not (b.get("output") == e["expected_output"] and b.get("exit_code") == e["expected_exit_code"])
        res.append({"example": i, "title": e["title"], "matches_on_reference": match_ref, "differs_on_base": differs_base,
                    "reference": r, "base": b, "expected_output": e["expected_output"],
                    "expected_exit_code": e["expected_exit_code"]})
    return res


def derive(a: Adapter, image: str, baseline: dict, spec: dict, patch: str, test_code: str, log=print) -> dict:
    test_rel = a.feature_test_pattern.format(slug=spec["slug"])
    test_name = Path(test_rel).name
    prefix = test_rel + "::"
    states = {}
    for state, patches in (("base", []), ("reference", [patch.encode()])):
        runs, details, collect = [], [], []
        for i in range(RUNS):
            outcomes, res = fast_lane.run_suite(image, patches, {test_name: test_code.encode()})
            runs.append(outcomes)
            det = fast_lane.parse_detail(res.text("logs/verifier/detail.jsonl"))
            details.append(det)
            collect += [c for c in det["__collect__"] if test_name in str(c.get("collect_error", ""))]
            log(f"    S8 {state} run {i + 1}: {sum(1 for t, o in outcomes.items() if t.startswith(prefix) and o == 'passed')}"
                f"/{sum(1 for t in outcomes if t.startswith(prefix))} feature passed, {res.seconds}s")
        states[state] = {"runs": runs, "details": details, "collect": collect}

    base_runs, ref_runs = states["base"]["runs"], states["reference"]["runs"]
    feat_sets = [frozenset(t for t in r if t.startswith(prefix)) for r in base_runs + ref_runs]
    feature_ids = sorted(feat_sets[-1]) if feat_sets else []
    findings = {"tests": [], "patch": [], "spec": [], "disagreements": []}

    if states["base"]["collect"] or not all(feat_sets[:RUNS]):
        findings["tests"].append("the test module does not collect on the original code (new API used at import "
                                 "time or a syntax error): " + str(states["base"]["collect"][:1])[:600])
    if len(set(feat_sets)) > 1:
        findings["tests"].append("the set of collected test ids differs between runs; parametrize ids must be stable")
    hexids = [t for t in feature_ids if "0x" in t]
    if hexids:
        findings["tests"].append(f"test ids contain object addresses, use explicit ids=: {hexids[:3]}")

    passes_on_base = sorted(t for t in feature_ids if any(r.get(t) == "passed" for r in base_runs))
    if passes_on_base:
        findings["tests"].append("these tests pass on the original code, so they do not test the new feature: "
                                 + ", ".join(passes_on_base))
    ref_not_passed = sorted(t for t in feature_ids if not all(r.get(t) == "passed" for r in ref_runs))
    ref_flaky = sorted(t for t in ref_not_passed if any(r.get(t) == "passed" for r in ref_runs))
    if ref_flaky:
        findings["tests"].append("these tests are flaky (pass in some runs only): " + ", ".join(ref_flaky))
    for t in ref_not_passed:
        if t in ref_flaky:
            continue
        det = next((d.get(t) for d in states["reference"]["details"] if d.get(t)), None)
        findings["disagreements"].append({"test": t, "outcome": ref_runs[0].get(t, "not_run"),
                                          "message": (det or {}).get("message", ""),
                                          "e_lines": (det or {}).get("e_lines", [])[:8]})

    existing = lambda runs: {t for t in runs[0] if not t.startswith(prefix)}  # noqa: E731
    base_pass = {t for t in existing(base_runs) if all(r.get(t) == "passed" for r in base_runs)}
    ref_pass = {t for t in existing(ref_runs) if all(r.get(t) == "passed" for r in ref_runs)}
    broken = sorted(base_pass - ref_pass)
    if broken:
        msgs = []
        for t in broken[:15]:
            det = next((d.get(t) for d in states["reference"]["details"] if d.get(t)), None)
            msgs.append(f"{t}: {(det or {}).get('message', ref_runs[0].get(t, 'not_run'))[:300]}")
        findings["patch"].append("existing tests that pass on the original code fail with the change "
                                 f"({len(broken)} in total):\n" + "\n".join(msgs))
    p2p = sorted(base_pass & ref_pass & set(baseline["stable_pass"]))
    quarantined = sorted(set(baseline["stable_pass"]) - set(p2p) - set(broken))

    base_class = {}
    for t in feature_ids:
        det = next((d.get(t) for d in states["base"]["details"] if d.get(t)), None)
        base_class[t] = {"class": classify_base_failure(det, base_runs[0].get(t, "not_run")),
                         "outcome": base_runs[0].get(t, "not_run"), "message": (det or {}).get("message", "")[:300]}
    if spec.get("task_kind") == "additive":
        bd = [t for t, c in base_class.items() if c["class"] != "missing_surface" and t not in passes_on_base]
        if bd:
            findings["spec"].append("the task is declared additive but these tests fail on the original code for a "
                                    "behaviour reason, not a missing name: " + ", ".join(bd[:10]))

    ex = check_examples(spec, run_examples(a, image, spec["examples"], None),
                        run_examples(a, image, spec["examples"], patch))
    for e in ex:
        if not e["differs_on_base"]:
            findings["spec"].append(f"example {e['example']} gives the same output on the original code, so it does "
                                    "not show the feature")
    ex_bad_ref = [e for e in ex if not e["matches_on_reference"]]

    return {
        "test_file": test_rel, "feature_ids": feature_ids, "f2p": feature_ids, "p2p": p2p,
        "quarantined": quarantined, "broken_existing": broken, "passes_on_base": passes_on_base,
        "ref_not_passed": ref_not_passed, "base_failures": base_class, "examples": ex,
        "examples_bad_on_reference": [e["example"] for e in ex_bad_ref],
        "findings": findings,
        "agree": not any(findings[k] for k in findings) and not ex_bad_ref and len(feature_ids) >= 8,
        "counts": {"f2p": len(feature_ids), "p2p": len(p2p)},
    }

