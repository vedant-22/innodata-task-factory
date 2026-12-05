"""Truth table for the grader (guard E4). Hand-made report files, no Docker.

The reward rule is the organiser's, applied to node ids: a failing regression test gives 0.0, all
feature tests passing gives 1.0, otherwise the share of passing feature tests. The integrity checks
must turn any disagreement between the four channels into 0.0 with a tamper flag.
"""
import json

import pytest

from taskfactory.runner import grade

F2P = ["tests/test_f.py::test_a", "tests/test_f.py::test_b", "tests/test_f.py::test_c", "tests/test_f.py::test_d"]
P2P = ["tests/test_x.py::test_1", "tests/test_x.py::test_2"]
SENT = {"pass": "tests/test_s1a2b3.py::test_a1a2b3", "fail": "tests/test_s1a2b3.py::test_b1a2b3"}


def _lines(outcomes):
    out = [{"start": True}]
    for tid, oc in outcomes.items():
        if oc == "skipped":
            out.append({"id": tid, "when": "setup", "outcome": "skipped"})
            out.append({"id": tid, "when": "teardown", "outcome": "passed"})
            continue
        out.append({"id": tid, "when": "setup", "outcome": "passed"})
        if oc != "incomplete":
            out.append({"id": tid, "when": "call", "outcome": oc})
            out.append({"id": tid, "when": "teardown", "outcome": "passed"})
    return out


def _xml(outcomes):
    cases = []
    for tid, oc in outcomes.items():
        f, name = tid.split("::")
        body = '<failure message="x"/>' if oc == "failed" else ""
        cases.append(f'<testcase classname="{f}" name="{name}">{body}</testcase>')
    return "<testsuites><testsuite>" + "".join(cases) + "</testsuite></testsuites>"


def lane(outcomes, exit_code=None, finish="auto", sentinel=True, xml="auto", extra_lines=()):
    oc = dict(outcomes)
    if sentinel:
        oc[SENT["pass"]] = "passed"
        oc[SENT["fail"]] = "failed"
    lines = _lines(oc) + list(extra_lines)
    failed = sum(1 for v in oc.values() if v == "failed")
    code = (1 if failed else 0) if exit_code is None else exit_code
    if finish == "auto":
        lines.append({"finish": code})
    elif finish is not None:
        lines.append({"finish": finish})
    return {"jsonl": "\n".join(json.dumps(x) for x in lines) + "\n", "exit": code,
            "xml": _xml(oc) if xml == "auto" else xml}


def run(tmp_path, reg, feat, f2p=F2P, p2p=P2P, pre_reward=None):
    safe, runs, logs = tmp_path / "safe", tmp_path / "run", tmp_path / "logs"
    for d in (safe, runs, logs):
        d.mkdir()
    (safe / "fail_to_pass.json").write_text(json.dumps(f2p))
    (safe / "pass_to_pass.json").write_text(json.dumps(p2p))
    (safe / "sentinel.json").write_text(json.dumps(SENT))
    for name, ln in (("regression", reg), ("feature", feat)):
        (runs / f"{name}.jsonl").write_text(ln["jsonl"])
        if ln["xml"] is not None:
            (runs / f"{name}.xml").write_text(ln["xml"])
        (safe / f"{name}.exit").write_text(str(ln["exit"]))
    if pre_reward:
        (logs / "reward.json").write_text('{"reward": 1.0}')
        (logs / "reward.txt").write_text("1.0")
    rc = grade.main(str(safe), str(runs), str(logs), "1")
    if rc != 0:
        return rc, None, None
    return rc, float((logs / "reward.txt").read_text()), json.loads((logs / "report.json").read_text())


ALL_P2P = {t: "passed" for t in P2P}


def feats(n_pass):
    return {t: ("passed" if i < n_pass else "failed") for i, t in enumerate(F2P)}


@pytest.mark.parametrize("n_pass,expected", [(4, 1.0), (3, 0.75), (2, 0.5), (1, 0.25), (0, 0.0)])
def test_reward_is_share_of_feature_tests(tmp_path, n_pass, expected):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(feats(n_pass)))
    assert rc == 0 and reward == expected and rep["tamper_suspected"] is False


def test_regression_failure_with_all_features_passing_gives_zero(tmp_path):
    reg = dict(ALL_P2P, **{P2P[0]: "failed"})
    rc, reward, rep = run(tmp_path, lane(reg), lane(feats(4)))
    assert reward == 0.0 and rep["regression_not_passed_count"] == 1 and not rep["tamper_suspected"]


@pytest.mark.parametrize("state", ["skipped", "incomplete", "missing"])
def test_regression_not_passed_in_any_way_counts_as_failed(tmp_path, state):
    reg = dict(ALL_P2P)
    if state == "missing":
        del reg[P2P[1]]
    else:
        reg[P2P[1]] = state
    rc, reward, rep = run(tmp_path, lane(reg), lane(feats(4)))
    assert reward == 0.0


def test_sentinel_forgery_is_flagged(tmp_path):
    feat = lane(feats(4), sentinel=False, extra_lines=_lines({SENT["pass"]: "passed", SENT["fail"]: "passed"}))
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), feat)
    assert reward == 0.0 and rep["tamper_suspected"]


def test_exit_code_zero_is_impossible(tmp_path):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(feats(4), exit_code=0, finish=0))
    assert reward == 0.0 and rep["tamper_suspected"]


def test_exit_one_without_failures_in_report_is_flagged(tmp_path):
    feat = lane(feats(4), sentinel=False, exit_code=1, finish=1,
                extra_lines=_lines({SENT["pass"]: "passed", SENT["fail"]: "failed"}))
    feat["jsonl"] = feat["jsonl"].replace('"outcome": "failed"', '"outcome": "passed"')
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), feat)
    assert reward == 0.0 and rep["tamper_suspected"]


def test_plugin_exit_status_must_match_process_exit(tmp_path):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(feats(4), exit_code=1, finish=2))
    assert reward == 0.0 and rep["tamper_suspected"]


def test_missing_junit_xml_is_flagged(tmp_path):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(feats(4), xml=None))
    assert reward == 0.0 and rep["tamper_suspected"]


def test_junit_with_more_failures_than_plugin_is_flagged(tmp_path):
    feat = lane(feats(4))
    feat["xml"] = _xml({**feats(0), SENT["fail"]: "failed"})
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), feat)
    assert reward == 0.0 and rep["tamper_suspected"]


def test_preexisting_reward_files_are_replaced(tmp_path):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(feats(0)), pre_reward=True)
    assert reward == 0.0
    assert not (tmp_path / "logs" / "reward.json").exists()


def test_timed_out_feature_lane_is_graded_not_null(tmp_path):
    # Killed by timeout: no finish record, exit 124. Tests that reported keep their outcome.
    feat = lane(feats(2), exit_code=124, finish=None)
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), feat)
    assert rc == 0 and reward == 0.5 and rep["feature_timed_out"] and not rep["tamper_suspected"]


def test_empty_feature_list_writes_no_reward(tmp_path):
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane({}), f2p=[])
    assert rc == 2 and not (tmp_path / "logs" / "reward.txt").exists()


def test_skipped_feature_test_does_not_count_as_passed(tmp_path):
    f = feats(4)
    f[F2P[3]] = "skipped"
    rc, reward, rep = run(tmp_path, lane(ALL_P2P), lane(f))
    assert reward == 0.75
