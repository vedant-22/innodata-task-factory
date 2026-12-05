"""Reward rule from the organiser's guide, applied to exact test node ids.

any regression (pass_to_pass) test not passing -> 0.0
all feature (fail_to_pass) tests passing       -> 1.0
otherwise                                      -> passing feature tests / all feature tests
No reward file is written only when the harness itself is broken (null = crash).
"""
import json
import sys
from pathlib import Path


def load_results(path):
    p = Path(path)
    if not p.exists():
        return {"results": {}, "collection_errors": [], "exitstatus": None, "missing_report": True}
    return json.loads(p.read_text())


def grade(f2p, p2p, feature, regression):
    reg_bad = sorted(t for t in p2p if regression["results"].get(t) != "passed")
    feat_ok = sorted(t for t in f2p if feature["results"].get(t) == "passed")
    feat_bad = sorted(set(f2p) - set(feat_ok))
    if reg_bad:
        reward = 0.0
    elif not feat_bad:
        reward = 1.0
    else:
        reward = len(feat_ok) / len(f2p)
    return reward, {
        "reward": reward,
        "feature_total": len(f2p),
        "feature_passed": len(feat_ok),
        "feature_not_passed": {t: feature["results"].get(t, "not_run") for t in feat_bad},
        "regression_total": len(p2p),
        "regression_not_passed": {t: regression["results"].get(t, "not_run") for t in reg_bad},
        "feature_collection_errors": feature.get("collection_errors", []),
        "regression_collection_errors": regression.get("collection_errors", []),
        "feature_exitstatus": feature.get("exitstatus"),
        "regression_exitstatus": regression.get("exitstatus"),
    }


def main(tests_dir, log_dir):
    tests_dir, log_dir = Path(tests_dir), Path(log_dir)
    f2p = json.loads((tests_dir / "fail_to_pass.json").read_text())
    p2p = json.loads((tests_dir / "pass_to_pass.json").read_text())
    if not f2p:
        print("harness error: empty fail_to_pass.json", file=sys.stderr)
        return 2
    reward, report = grade(
        f2p, p2p, load_results(log_dir / "feature.json"), load_results(log_dir / "regression.json")
    )
    (log_dir / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    (log_dir / "reward.txt").write_text(repr(float(reward)))
    print(json.dumps({k: v for k, v in report.items() if not isinstance(v, (dict, list))}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
