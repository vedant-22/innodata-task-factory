"""pytest plugin: appends one JSON line per test phase, so results survive a kill. No third-party deps."""
import json

_path = None


def _emit(obj):
    if _path:
        with open(_path, "a") as f:
            f.write(json.dumps(obj) + "\n")


def pytest_addoption(parser):
    parser.addoption("--tf-report", default=None, help="path of the JSONL report")


def pytest_configure(config):
    global _path
    _path = config.getoption("--tf-report")
    _emit({"start": True})


def pytest_collectreport(report):
    if report.failed:
        _emit({"collect_error": report.nodeid})


def pytest_runtest_logreport(report):
    outcome = report.outcome
    if hasattr(report, "wasxfail"):
        outcome = "xfailed" if report.skipped else "xpassed"
    _emit({"id": report.nodeid, "when": report.when, "outcome": outcome})


def pytest_sessionfinish(session, exitstatus):
    _emit({"finish": int(exitstatus)})
