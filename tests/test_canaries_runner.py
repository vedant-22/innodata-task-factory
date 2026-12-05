"""Guard E5 canaries: nine cheat patches and five normal cases, graded by the real test.sh in Docker."""
import shutil
import subprocess

import pytest

from taskfactory import selfcheck
from taskfactory.config import load_adapter

docker_ok = shutil.which("docker") and subprocess.run(["docker", "info"], capture_output=True).returncode == 0
pytestmark = [pytest.mark.docker, pytest.mark.skipif(not docker_ok, reason="Docker not running")]


@pytest.fixture(scope="module")
def adapter():
    return load_adapter("adapters/click.yaml")


@pytest.mark.parametrize("canary", selfcheck.RUNNER_CANARIES, ids=lambda c: c.patch)
def test_runner_canary(adapter, canary):
    res = selfcheck.run_runner_canary(adapter, canary)
    assert res["ok"], res
