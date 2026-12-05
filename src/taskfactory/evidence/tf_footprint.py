"""Evidence-lane pytest plugin: which functions of the package does each test execute? No deps."""
import json
import os
import sys

import pytest

SRC = os.environ.get("TF_FOOTPRINT_SRC", "/app/src/")
_data = {}


def pytest_addoption(parser):
    parser.addoption("--tf-footprint", default=None)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    seen = set()

    def prof(frame, event, arg):
        if event == "call":
            co = frame.f_code
            if co.co_filename.startswith(SRC):
                seen.add(co.co_filename[len(SRC):] + ":" + co.co_qualname)

    sys.setprofile(prof)
    try:
        yield
    finally:
        sys.setprofile(None)
        _data[item.nodeid] = sorted(seen)


def pytest_sessionfinish(session, exitstatus):
    path = session.config.getoption("--tf-footprint")
    if path:
        with open(path, "w") as f:
            json.dump(_data, f)
