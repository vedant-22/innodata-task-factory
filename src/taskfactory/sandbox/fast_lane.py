"""Fast lane: one fresh `docker run --rm --network none` per candidate, inputs and outputs as tar streams.

No bind mounts, so it works the same from the host and from inside the factory image over the Docker
socket (Colima only shares the home folder, and a mounted socket has no host paths at all).
The headline numbers never come from this lane: G8 uses the organiser's harbor commands, and a parity
check ties the two lanes together.
"""
from __future__ import annotations

import io
import json
import subprocess
import tarfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..util import docker_lock

RUNNER_DIR = Path(__file__).resolve().parents[1] / "runner"

# The wrapper keeps stdout clean for the result tar. Everything the script prints goes to a log file.
_WRAPPER = r"""
exec 3>&1 1>/tmp/tf_lane.log 2>&1
mkdir -p /logs/verifier
tar -x -C / --no-same-owner -f - <&0
bash /tf_in/script.sh
echo $? > /tmp/tf_script_rc
cd / && tar -c -f - tmp/tf_lane.log tmp/tf_script_rc logs/verifier 2>/dev/null >&3
"""


@dataclass
class LaneResult:
    rc: int | None
    files: dict[str, bytes] = field(default_factory=dict)
    seconds: float = 0.0
    timed_out: bool = False

    def text(self, name: str) -> str:
        return self.files.get(name, b"").decode(errors="replace")

    @property
    def log(self) -> str:
        return self.text("tmp/tf_lane.log")

    @property
    def script_rc(self) -> int | None:
        t = self.text("tmp/tf_script_rc").strip()
        return int(t) if t.lstrip("-").isdigit() else None

    @property
    def reward(self) -> float | None:
        t = self.text("logs/verifier/reward.txt").strip()
        try:
            return float(t)
        except ValueError:
            return None

    @property
    def report(self) -> dict | None:
        t = self.text("logs/verifier/report.json")
        return json.loads(t) if t else None


def _tar(inputs: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        dirs = set()
        for name in sorted(inputs):
            parts = name.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                d = "/".join(parts[:i])
                if d not in dirs:
                    dirs.add(d)
                    ti = tarfile.TarInfo(d)
                    ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, 0
                    tf.addfile(ti)
            data = inputs[name]
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime = len(data), 0
            ti.mode = 0o755 if name.endswith(".sh") else 0o644
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def _untar(data: bytes) -> dict[str, bytes]:
    out = {}
    if not data:
        return out
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tf:
            for m in tf.getmembers():
                if m.isfile():
                    out[m.name.lstrip("./")] = tf.extractfile(m).read()
    except tarfile.TarError:
        pass
    return out


def run_script(image: str, script: str, inputs: dict[str, bytes] | None = None, env: dict | None = None,
               timeout: int = 900, platform: str | None = None) -> LaneResult:
    """Run `script` (bash) in a fresh container with no network. `inputs` paths are relative to /."""
    files = dict(inputs or {})
    files["tf_in/script.sh"] = script.encode()
    name = "tf-fl-" + uuid.uuid4().hex[:12]
    cmd = ["docker", "run", "-i", "--rm", "--name", name, "--network", "none"]
    if platform:
        cmd += ["--platform", platform]
    for k, v in (env or {}).items():
        cmd += ["-e", f"{k}={v}"]
    cmd += [image, "bash", "-c", _WRAPPER]
    t0 = time.time()
    with docker_lock():
        try:
            p = subprocess.run(cmd, input=_tar(files), capture_output=True, timeout=timeout)
            res = LaneResult(rc=p.returncode, files=_untar(p.stdout))
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            res = LaneResult(rc=None, timed_out=True)
    res.seconds = round(time.time() - t0, 2)
    return res


def runner_files() -> dict[str, bytes]:
    """The four runner files, exactly as they ship inside every package's tests/ folder."""
    out = {"test.sh": (RUNNER_DIR / "test.sh").read_bytes()}
    for f in ("grade.py", "tf_reporter.py", "files_of.py"):
        out["runner/" + f] = (RUNNER_DIR / f).read_bytes()
    return out


def tests_inputs(tests_dir: Path) -> dict[str, bytes]:
    tests_dir = Path(tests_dir)
    return {"tests/" + str(p.relative_to(tests_dir)): p.read_bytes()
            for p in sorted(tests_dir.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


GRADE_SCRIPT = r"""
cd /app
st=ok
for p in /tf_in/patches/*.patch; do
  [ -s "$p" ] || continue
  git apply --whitespace=nowarn "$p" || st=failed
done
echo "$st" > /logs/verifier/apply_status
[ "$st" = ok ] || exit 3
bash /tests/test.sh > /logs/verifier/test-stdout.txt 2>&1
"""


def grade(image: str, tests: dict[str, bytes], patches: list[bytes] = (), env: dict | None = None,
          timeout: int = 900, platform: str | None = None) -> LaneResult:
    """Grade candidate patches with the real test.sh. `tests` maps names under tests/ to bytes."""
    inputs = {"tests/" + k: v for k, v in tests.items()}
    for i, p in enumerate(patches):
        inputs[f"tf_in/patches/{i:02d}.patch"] = p
    return run_script(image, GRADE_SCRIPT, inputs, env=env, timeout=timeout, platform=platform)


SUITE_SCRIPT = r"""
cd /app
for p in /tf_in/patches/*.patch; do [ -s "$p" ] && git apply --whitespace=nowarn "$p"; done
for f in /tf_in/extra_tests/*.py; do [ -f "$f" ] && cp "$f" /app/tests/; done
install -d -m 755 /opt/tfplugin && cp /tf_in/runner/tf_reporter.py /tf_in/runner/tf_detail.py /opt/tfplugin/
install -d -m 777 /tmp/tfrun /tmp/tfrun/home
DROP=""
if command -v setpriv >/dev/null 2>&1; then DROP="setpriv --reuid=4242 --regid=4242 --clear-groups"; fi
$DROP env -i PATH="$PATH" HOME=/tmp/tfrun/home LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC TERM=dumb \
  PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/tfplugin \
  timeout -k 10 "${TF_SUITE_TIMEOUT:-600}" python -m pytest -p tf_reporter -p tf_detail -p no:cacheprovider -q \
  --no-header --tb=short --tf-report=/tmp/tfrun/suite.jsonl --tf-detail=/tmp/tfrun/detail.jsonl $TF_PYTEST_ARGS \
  > /tmp/tfrun/suite.log 2>&1
echo $? > /logs/verifier/suite.exit
cp /tmp/tfrun/suite.jsonl /tmp/tfrun/detail.jsonl /tmp/tfrun/suite.log /logs/verifier/ 2>/dev/null
true
"""


def run_suite(image: str, patches: list[bytes] = (), extra_tests: dict[str, bytes] | None = None,
              pytest_args: str = "", timeout: int = 900, platform: str | None = None) -> tuple[dict, LaneResult]:
    """Run the repo's whole suite (plus optional extra test files) as the unprivileged user.

    Returns ({node id: outcome}, raw result). Outcomes use the grader's own parser, so the lists the
    factory derives and the rewards the grader computes read pytest the same way.
    """
    inputs = {"tf_in/runner/tf_reporter.py": (RUNNER_DIR / "tf_reporter.py").read_bytes(),
              "tf_in/runner/tf_detail.py": (Path(__file__).parent / "tf_detail.py").read_bytes()}
    for i, p in enumerate(patches):
        inputs[f"tf_in/patches/{i:02d}.patch"] = p
    for n, b in (extra_tests or {}).items():
        inputs[f"tf_in/extra_tests/{n}"] = b
    res = run_script(image, SUITE_SCRIPT, inputs, env={"TF_PYTEST_ARGS": pytest_args}, timeout=timeout,
                     platform=platform)
    outcomes = parse_jsonl(res.text("logs/verifier/suite.jsonl"))
    return outcomes, res


def parse_jsonl(text: str) -> dict[str, str]:
    """Per-test outcome from tf_reporter lines, with the same phase rules as grade.py."""
    phases: dict[str, dict] = {}
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and "id" in rec:
            phases.setdefault(str(rec["id"]), {})[str(rec.get("when"))] = str(rec.get("outcome"))
    out = {}
    for tid, ph in phases.items():
        if ph.get("setup") == "failed" or ph.get("teardown") == "failed":
            out[tid] = "error"
        elif ph.get("setup") == "skipped":
            out[tid] = "skipped"
        elif "xfailed" in ph.values():
            out[tid] = "xfailed"
        elif "teardown" not in ph:
            out[tid] = "incomplete"
        else:
            out[tid] = ph.get("call") or "error"
    return out



def parse_detail(text: str) -> dict:
    """{node id: {"when", "message", "e_lines"}} plus {"__collect__": [...]} from tf_detail lines."""
    out: dict = {"__collect__": []}
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if "collect_error" in rec:
            out["__collect__"].append(rec)
        elif "id" in rec and rec["id"] not in out:
            out[rec["id"]] = rec
    return out
