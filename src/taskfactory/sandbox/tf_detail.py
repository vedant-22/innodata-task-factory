"""Factory-only pytest plugin (never shipped in a package): the exception line of every failing test phase.

S8 uses it to classify why a feature test fails on the base commit (missing surface or behaviour
difference) and to give the arbiter short, path-free evidence. Standard library only.
"""
import json
import re

_path = None
_ADDR = re.compile(r"0x[0-9a-fA-F]+")


def pytest_addoption(parser):
    parser.addoption("--tf-detail", default=None, help="path of the JSONL detail report")


def pytest_configure(config):
    global _path
    _path = config.getoption("--tf-detail")


def _last_exc(report):
    text = getattr(report, "longreprtext", "") or ""
    lines = [ln for ln in text.splitlines() if ln.startswith("E ")]
    head = lines[:12]
    crash = getattr(getattr(report, "longrepr", None), "reprcrash", None)
    msg = getattr(crash, "message", "") if crash else ""
    return _ADDR.sub("0x?", msg)[:600], [_ADDR.sub("0x?", x)[:300] for x in head]


def pytest_runtest_logreport(report):
    if _path and report.failed:
        msg, lines = _last_exc(report)
        with open(_path, "a") as f:
            f.write(json.dumps({"id": report.nodeid, "when": report.when, "message": msg, "e_lines": lines}) + "\n")


def pytest_collectreport(report):
    if _path and report.failed:
        text = getattr(report, "longreprtext", "") or ""
        with open(_path, "a") as f:
            f.write(json.dumps({"collect_error": report.nodeid, "message": _ADDR.sub("0x?", text[-1500:])}) + "\n")
