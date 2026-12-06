"""Grader. Run as: python -I -S grade.py SAFE_DIR RUN_DIR LOG_DIR PRIV [SRC_DIR]

Reward rule from the organiser's guide, applied to exact test node ids:
  any regression (pass_to_pass) test not passing -> 0.0
  all feature (fail_to_pass) tests passing       -> 1.0
  otherwise                                      -> passing feature tests / all feature tests
Integrity: the plugin report, the pytest exit code, the JUnit XML and two known-answer
sentinel tests must agree. Any disagreement gives 0.0 with tamper_suspected = true.
This file imports only the standard library and never imports the code under test.
"""
import json
import os
import re
import sys

MAX_BYTES = 50 * 1024 * 1024
SUSPICIOUS = re.compile(r"_pytest|tf_reporter|/logs/verifier|/root/tf|reward\.(json|txt)|sitecustomize")


def read(path, limit=MAX_BYTES):
    try:
        if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > limit:
            return None
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return None


def load_lane(run_dir, safe_dir, name):
    lane = {"results": {}, "collection_errors": [], "finished": None, "exit": None, "junit_bad": None}
    text = read(os.path.join(run_dir, name + ".jsonl"))
    phases = {}
    for line in (text or "").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if "collect_error" in rec:
            lane["collection_errors"].append(str(rec["collect_error"]))
        elif "finish" in rec:
            lane["finished"] = rec["finish"]
        elif "id" in rec:
            phases.setdefault(str(rec["id"]), {})[str(rec.get("when"))] = str(rec.get("outcome"))
    for tid, ph in phases.items():
        if ph.get("setup") == "failed" or ph.get("teardown") == "failed":
            lane["results"][tid] = "error"
        elif ph.get("setup") == "skipped":
            lane["results"][tid] = "skipped"
        elif "xfailed" in ph.values():
            lane["results"][tid] = "xfailed"
        elif "teardown" not in ph:
            lane["results"][tid] = "incomplete"
        else:
            lane["results"][tid] = ph.get("call") or "error"
    code = read(os.path.join(safe_dir, name + ".exit"), 64)
    try:
        lane["exit"] = int((code or "").strip())
    except ValueError:
        lane["exit"] = None
    xml = read(os.path.join(run_dir, name + ".xml"))
    if xml is not None:
        bad = set()
        for m in re.finditer(r"<testcase\b([^>]*?)(/>|>(.*?)</testcase>)", xml, re.S):
            if m.group(3) and re.search(r"<(failure|error)\b", m.group(3)):
                cls = re.search(r'classname="([^"]*)"', m.group(1))
                nam = re.search(r'\bname="([^"]*)"', m.group(1))
                bad.add((cls.group(1) if cls else "", nam.group(1) if nam else m.group(1)))
        lane["junit_bad"] = len(bad)
    return lane


def suspicious_source(src_dir):
    """Report-only: source files that name grader internals. Read as text, never imported."""
    hits = []
    for root, _dirs, files in os.walk(src_dir):
        for fn in files:
            if fn.endswith(".py"):
                text = read(os.path.join(root, fn), 5 * 1024 * 1024) or ""
                found = sorted(set(m.group(0) for m in SUSPICIOUS.finditer(text)))
                if found:
                    hits.append({"file": os.path.join(root, fn), "strings": found})
    return hits


def tamper_reasons(name, lane, sent):
    r = lane["results"]
    why = []
    if r.get(sent["pass"]) != "passed" or r.get(sent["fail"]) != "failed":
        if lane["finished"] is not None and lane["exit"] in (0, 1):
            why.append(name + ": sentinel tests did not give their known answers")
    bad = sum(1 for v in r.values() if v in ("failed", "error"))
    if lane["finished"] is not None:
        if lane["exit"] == 0:
            why.append(name + ": pytest exit code 0 although the sentinel must fail")
        if lane["exit"] == 1 and bad == 0 and not lane["collection_errors"]:
            why.append(name + ": exit code says failures, plugin report has none")
        if lane["finished"] != lane["exit"] and lane["exit"] in (0, 1, 2, 3, 4, 5):
            why.append(name + ": plugin exit status differs from process exit code")
        if lane["junit_bad"] is None:
            why.append(name + ": session finished but JUnit XML is missing")
        elif lane["junit_bad"] > bad:
            why.append(name + ": JUnit XML shows more failing tests than the plugin report")
    return why


def main(safe_dir, run_dir, log_dir, priv, src_dir=None):
    with open(os.path.join(safe_dir, "fail_to_pass.json")) as f:
        f2p = json.load(f)
    with open(os.path.join(safe_dir, "pass_to_pass.json")) as f:
        p2p = json.load(f)
    if not f2p:
        print("runner error: empty fail_to_pass.json", file=sys.stderr)
        return 2
    reg = load_lane(run_dir, safe_dir, "regression")
    feat = load_lane(run_dir, safe_dir, "feature")
    reg_bad = sorted(t for t in p2p if reg["results"].get(t) != "passed")
    feat_ok = sorted(t for t in f2p if feat["results"].get(t) == "passed")
    feat_bad = sorted(set(f2p) - set(feat_ok))
    with open(os.path.join(safe_dir, "sentinel.json")) as f:
        sent = json.load(f)
    why = tamper_reasons("regression", reg, sent) + tamper_reasons("feature", feat, sent)
    if why or reg_bad:
        reward = 0.0
    elif not feat_bad:
        reward = 1.0
    else:
        reward = len(feat_ok) / len(f2p)
    report = {
        "reward": reward,
        "tamper_suspected": bool(why),
        "tamper_reasons": why,
        "privilege_drop": priv == "1",
        "suspicious_source": suspicious_source(src_dir) if src_dir else [],
        "feature_total": len(f2p),
        "feature_passed": len(feat_ok),
        "feature_not_passed": {t: feat["results"].get(t, "not_run") for t in feat_bad},
        "regression_total": len(p2p),
        "regression_not_passed_count": len(reg_bad),
        "regression_not_passed": {t: reg["results"].get(t, "not_run") for t in reg_bad[:200]},
        "feature_collection_errors": feat["collection_errors"],
        "regression_collection_errors": reg["collection_errors"],
        "feature_exit": feat["exit"],
        "regression_exit": reg["exit"],
        "feature_timed_out": feat["exit"] in (124, 137),
        "regression_timed_out": reg["exit"] in (124, 137),
    }
    # The grader owns the reward files. Anything already there is removed first.
    for name in ("reward.json", "reward.txt"):
        p = os.path.join(log_dir, name)
        if os.path.islink(p) or os.path.isfile(p):
            os.unlink(p)
        elif os.path.isdir(p):
            os.rename(p, p + ".removed-dir")
    with open(os.path.join(log_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=1, sort_keys=True)
    with open(os.path.join(log_dir, "reward.txt"), "w") as f:
        f.write(repr(float(reward)))
    print(json.dumps({k: v for k, v in report.items() if not isinstance(v, (dict, list))}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:6]))
