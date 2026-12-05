"""Tiny pytest plugin: writes exact node id -> outcome as JSON. No third-party deps."""
import json

_results = {}
_collect_errors = []


def pytest_addoption(parser):
    parser.addoption("--ctf-report", default=None, help="path of the JSON report")


def pytest_collectreport(report):
    if report.failed:
        _collect_errors.append(report.nodeid)


def pytest_runtest_logreport(report):
    rec = _results.setdefault(report.nodeid, {"setup": None, "call": None, "teardown": None})
    outcome = report.outcome
    if hasattr(report, "wasxfail"):
        outcome = "xfailed" if report.skipped else "xpassed"
    rec[report.when] = outcome


def _final(rec):
    if rec["setup"] == "failed" or rec["teardown"] == "failed":
        return "error"
    if rec["setup"] == "skipped":
        return "skipped"
    if rec["setup"] == "xfailed" or rec["call"] == "xfailed":
        return "xfailed"
    return rec["call"] or "error"


def pytest_sessionfinish(session, exitstatus):
    path = session.config.getoption("--ctf-report")
    if not path:
        return
    out = {
        "exitstatus": int(exitstatus),
        "collection_errors": _collect_errors,
        "results": {k: _final(v) for k, v in _results.items()},
    }
    with open(path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
