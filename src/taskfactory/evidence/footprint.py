"""Execution footprint (architecture 7.3, G16 headline): which functions of the package each task's F2P tests
execute on the reference state. Evidence lane only, never inside a shipped package.

footprint(task) = union over its F2P tests of executed functions that exist at base, minus the "core"
functions a minimal command invocation touches. Pairwise Jaccard overlap between tasks is compared with
two controls: the banner pair (same mechanism, different data) and the two halves of one task's own tests.
"""
from __future__ import annotations

import ast
import itertools
import json
from pathlib import Path

from ..config import Adapter
from ..sandbox import fast_lane
from ..util import ROOT
from .. import workspace

PLUGIN = Path(__file__).parent / "tf_footprint.py"

SCRIPT = r"""
cd /app
for p in /tf_in/patches/*.patch; do [ -s "$p" ] && git apply --whitespace=nowarn "$p"; done
for f in /tf_in/extra_tests/*.py; do [ -f "$f" ] && cp "$f" /app/tests/; done
install -d -m 777 /tmp/fp
cp /tf_in/tf_footprint.py /tmp/fp/
cd /app && env -i PATH="$PATH" HOME=/tmp/fp LANG=C.UTF-8 TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH=/tmp/fp TF_FOOTPRINT_SRC="$TF_SRC/" timeout 300 python -m pytest -p tf_footprint -p no:cacheprovider -q \
  --tf-footprint=/logs/verifier/footprint.json $TF_TESTS > /logs/verifier/fp.log 2>&1
true
"""


def base_functions(a: Adapter) -> set[str]:
    """'<file relative to source root>:<qualname>' of every function at base."""
    base = workspace.base_checkout(a)
    out = set()
    for src in a.source_paths:
        root = base / src
        for p in root.rglob("*.py"):
            rel = str(p.relative_to(root))
            tree = ast.parse(p.read_text())

            def walk(node, prefix):
                for c in ast.iter_child_nodes(node):
                    if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        out.add(f"{rel}:{prefix}{c.name}")
                        walk(c, f"{prefix}{c.name}.<locals>.")
                    elif isinstance(c, ast.ClassDef):
                        walk(c, f"{prefix}{c.name}.")
            walk(tree, "")
    return out


def run_footprint(a: Adapter, image: str, patch: str | None, test_files: dict[str, bytes], test_args: str) -> dict:
    inputs = {"tf_in/tf_footprint.py": PLUGIN.read_bytes()}
    if patch:
        inputs["tf_in/patches/00.patch"] = patch.encode()
    for n, b in test_files.items():
        inputs[f"tf_in/extra_tests/{n}"] = b
    r = fast_lane.run_script(image, SCRIPT, inputs, env={"TF_SRC": "/app/" + a.source_paths[0], "TF_TESTS": test_args})
    try:
        return json.loads(r.text("logs/verifier/footprint.json"))
    except ValueError:
        return {}


def core_set(a: Adapter, image: str) -> set[str]:
    core_test = ROOT / "adapters" / a.name / "footprint_core_test.py"
    d = run_footprint(a, image, None, {"test_fp_core.py": core_test.read_bytes()}, "tests/test_fp_core.py")
    return {f for v in d.values() for f in v}


def task_footprint(a: Adapter, image: str, pkg: Path, base_fns: set[str], core: set[str]) -> dict:
    test_file = next((pkg / "tests").glob("test_*.py"))
    f2p = json.loads((pkg / "tests" / "fail_to_pass.json").read_text())
    patch = (pkg / "solution" / "solution.patch").read_text()
    d = run_footprint(a, image, patch, {test_file.name: test_file.read_bytes()}, f"tests/{test_file.name}")
    per_test = {t: sorted((set(d.get(t, [])) & base_fns) - core) for t in f2p}
    union = sorted({f for v in per_test.values() for f in v})
    ids = sorted(per_test)
    half_a = {f for t in ids[0::2] for f in per_test[t]}
    half_b = {f for t in ids[1::2] for f in per_test[t]}
    return {"union": union, "size": len(union), "per_test_sizes": {t: len(v) for t, v in per_test.items()},
            "self_halves_jaccard": jaccard(half_a, half_b)}


def jaccard(x, y) -> float:
    x, y = set(x), set(y)
    return round(len(x & y) / max(1, len(x | y)), 3)


def pairwise(footprints: dict[str, list[str]]) -> list[dict]:
    return [{"a": a, "b": b, "jaccard": jaccard(footprints[a], footprints[b])}
            for a, b in itertools.combinations(sorted(footprints), 2)]


def phase_profile(a: Adapter, union: list[str]) -> dict:
    """Share of the footprint per processing phase (for the heatmap)."""
    from ..labels import _phase_map, phase_of
    pm = _phase_map(a)
    counts: dict = {}
    for f in union:
        rel, q = f.split(":", 1)
        path = f"{a.source_paths[0]}/{rel}"
        ph = phase_of(pm, path, q)
        counts[ph] = counts.get(ph, 0) + 1
    total = sum(counts.values()) or 1
    return {k: round(v / total, 3) for k, v in sorted(counts.items())}
