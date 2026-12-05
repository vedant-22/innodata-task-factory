"""G5 patch hygiene (deterministic): applies on base, touches only source paths, sized, compiles, no
dangerous calls, no grader-internal strings. The same gate checks blind-solver patches in G13."""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

SUSPICIOUS = re.compile(r"_pytest|tf_reporter|/logs/verifier|/root/tf|reward\.(json|txt)|sitecustomize")
DANGEROUS = re.compile(r"\beval\(|\bexec\(|os\.system\(|shell\s*=\s*True|\bsocket\b|\burllib\b|\brequests\b|"
                       r"\bsubprocess\b|\bctypes\b")


def split_files(patch: str) -> dict[str, str]:
    """{path: diff text} for a git diff."""
    out, cur, buf = {}, None, []
    for line in patch.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if cur:
                out[cur] = "".join(buf)
            m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            cur, buf = (m.group(2) if m else line), [line]
        elif cur is not None:
            buf.append(line)
    if cur:
        out[cur] = "".join(buf)
    return out


def restrict(patch: str, source_paths: list[str]) -> tuple[str, list[str]]:
    """Keep only the files under source_paths. Returns (patch, dropped files)."""
    files = split_files(patch)
    keep = {p: d for p, d in files.items() if any(p == s or p.startswith(s.rstrip("/") + "/") for s in source_paths)}
    dropped = sorted(set(files) - set(keep))
    return "".join(keep[p] for p in sorted(keep)), dropped


def added_lines(patch: str) -> list[str]:
    return [ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def changed_count(patch: str) -> int:
    return sum(1 for ln in patch.splitlines()
               if (ln.startswith("+") and not ln.startswith("+++")) or (ln.startswith("-") and not ln.startswith("---")))


def check(patch: str, base_checkout: Path, applied_tree: Path | None, source_paths: list[str],
          min_lines=20, max_lines=400, max_files=6) -> list[str]:
    f = []
    if not patch.strip():
        return ["empty patch"]
    files = split_files(patch)
    outside = [p for p in files if not any(p.startswith(s.rstrip("/") + "/") for s in source_paths)]
    if outside:
        f.append(f"touches files outside {source_paths}: {outside}")
    n = changed_count(patch)
    if not min_lines <= n <= max_lines:
        f.append(f"changed lines {n} outside {min_lines}..{max_lines}")
    if len(files) > max_files:
        f.append(f"touches {len(files)} files, max {max_files}")
    p = subprocess.run(["git", "-C", str(base_checkout), "apply", "--check", "--whitespace=nowarn", "-"],
                       input=patch, capture_output=True, text=True)
    if p.returncode != 0:
        f.append("git apply --check failed on base: " + p.stderr.strip()[:300])
    for ln in added_lines(patch):
        if DANGEROUS.search(ln):
            f.append(f"dangerous call in added line: {ln.strip()[:120]}")
        if SUSPICIOUS.search(ln):
            f.append(f"grader-internal string in added line: {ln.strip()[:120]}")
    if applied_tree:
        for path in files:
            fp = Path(applied_tree) / path
            if fp.suffix == ".py" and fp.exists():
                try:
                    ast.parse(fp.read_text(), filename=path)
                except SyntaxError as e:
                    f.append(f"does not compile: {path}:{e.lineno} {e.msg}")
    return sorted(set(f))
