"""Writes one pure Harbor package: instruction.md, task.toml, environment/, solution/, tests/.
Cards and evidence never go inside the package. Everything written here is a function of the run's
artifacts, so `make replay` can rebuild it byte for byte."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import Adapter
from .sandbox import fast_lane
from .sandbox.image import TEMPLATES, dockerfile, render
from .util import dumps, sha256_bytes

TAG = re.compile(r"R\d+")


def task_id_for(a: Adapter, slug: str) -> str:
    return f"{a.name}-{slug.replace('_', '-')}"


def requirements_map(spec: dict, test_code: str, f2p: list[str]) -> dict:
    """{R-id: [node ids]} from the requirement tags in each test's docstring."""
    import ast
    tags = {}
    tree = ast.parse(test_code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            doc = ast.get_docstring(node) or ""
            tags[node.name] = TAG.findall(doc.split(":", 1)[0]) if ":" in doc else []
    out = {r["id"]: [] for r in spec["requirements"]}
    for nid in f2p:
        fn = nid.split("::")[-1].split("[")[0]
        for rid in tags.get(fn, []):
            out.setdefault(rid, []).append(nid)
    return {k: sorted(v) for k, v in out.items()}


def runner_sha(files: dict[str, bytes]) -> str:
    return sha256_bytes(b"".join(k.encode() + b"\0" + files[k] for k in sorted(files)))


def write(a: Adapter, dest: Path, *, task_id: str, spec: dict, instruction: str, patch: str, test_code: str,
          f2p: list[str], p2p: list[str], labels: dict, run_id: str, seed: int) -> dict:
    dest = Path(dest)
    files: dict[str, bytes] = {}
    files["instruction.md"] = instruction.encode()
    files["environment/Dockerfile"] = dockerfile(a).encode()
    files["environment/constraints.txt"] = a.constraints_txt().encode()
    files["solution/solution.patch"] = patch.encode()
    files["solution/solve.sh"] = (TEMPLATES / "solve.sh").read_bytes()
    runner = fast_lane.runner_files()
    for k, v in runner.items():
        files["tests/" + k] = v
    test_rel = a.feature_test_pattern.format(slug=spec["slug"])
    files["tests/" + Path(test_rel).name] = test_code.encode()
    files["tests/fail_to_pass.json"] = (json.dumps(sorted(f2p), indent=1) + "\n").encode()
    files["tests/pass_to_pass.json"] = (json.dumps(sorted(p2p), indent=1) + "\n").encode()
    files["tests/requirements_map.json"] = dumps(requirements_map(spec, test_code, f2p)).encode()
    hashes = {"spec": sha256_bytes(dumps(spec).encode()), "patch": sha256_bytes(patch.encode()),
              "tests": sha256_bytes(test_code.encode()), "runner": runner_sha(runner)}
    keywords = [a.name, "feature", labels["phase"], labels["mechanism"]]
    files["task.toml"] = render("task.toml.j2", a=a, task_id=task_id, description=spec["title"], keywords=keywords,
                                spec=spec, labels=labels, run_id=run_id, seed=seed, hashes=hashes,
                                f2p_count=len(f2p), p2p_count=len(p2p)).encode()
    for rel, data in files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        if rel.endswith(".sh"):
            p.chmod(0o755)
    return {"files": sorted(files), "hashes": hashes, "package_sha256": sha256_bytes(
        b"".join(k.encode() + b"\0" + files[k] for k in sorted(files)))}


def tests_of(dest: Path) -> dict[str, bytes]:
    """The package's tests/ folder as fast-lane input."""
    return {str(p.relative_to(dest / "tests")): p.read_bytes()
            for p in sorted((dest / "tests").rglob("*")) if p.is_file()}
