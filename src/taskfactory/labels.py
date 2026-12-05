"""Derived labels (architecture 7.3): phase from the patch hunks, interface kind from the AST diff of the
public surface, difficulty from the spec and patch. Declared labels from the ideator are only a guess."""
from __future__ import annotations

import ast
import fnmatch
import re
from collections import Counter
from pathlib import Path

import yaml

from .config import Adapter
from .gates.patch_hygiene import split_files
from .util import ROOT


def _phase_map(a: Adapter) -> dict:
    return yaml.safe_load((ROOT / a.phases).read_text())


def _qualname_spans(source: str) -> list[tuple[int, int, str]]:
    spans = []
    tree = ast.parse(source)

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = f"{prefix}{child.name}"
                spans.append((child.lineno, child.end_lineno or child.lineno, q))
                walk(child, q + ".")
    walk(tree, "")
    return spans


def phase_of(pm: dict, path: str, qualname: str | None) -> str:
    if qualname:
        for pat, ph in (pm.get("functions", {}).get(path) or {}).items():
            if fnmatch.fnmatchcase(qualname, pat):
                return ph
    return pm.get("files", {}).get(path, "other")


def changed_lines_new(file_diff: str) -> list[int]:
    """Line numbers in the new file that were added or sit next to a removal."""
    out, new = [], 0
    for ln in file_diff.splitlines():
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", ln)
        if m:
            new = int(m.group(1))
            continue
        if ln.startswith("+++") or ln.startswith("---"):
            continue
        if ln.startswith("+"):
            out.append(new)
            new += 1
        elif ln.startswith("-"):
            out.append(new)
        elif ln.startswith(" "):
            new += 1
    return out


def derive_phase(a: Adapter, patch: str, applied_tree: Path) -> dict:
    pm = _phase_map(a)
    counts: Counter = Counter()
    for path, fd in split_files(patch).items():
        fp = Path(applied_tree) / path
        spans = _qualname_spans(fp.read_text()) if fp.exists() and fp.suffix == ".py" else []
        for line in changed_lines_new(fd):
            inner = [s for s in spans if s[0] <= line <= s[1]]
            q = max(inner, key=lambda s: s[0])[2] if inner else None
            counts[phase_of(pm, path, q)] += 1
    dominant = counts.most_common(1)[0][0] if counts else "other"
    return {"phase": dominant, "profile": dict(counts)}


def _surface(source: str) -> dict:
    """{qualname: [arg names]} for public functions, methods and classes."""
    out = {}
    tree = ast.parse(source)

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef) and not child.name.startswith("_"):
                out[prefix + child.name] = ["<class>"]
                walk(child, prefix + child.name + ".")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not child.name.startswith("_") or child.name == "__init__"):
                args = child.args
                names = [x.arg for x in args.posonlyargs + args.args + args.kwonlyargs]
                out[prefix + child.name] = names
    walk(tree, "")
    return out


def derive_interface(a: Adapter, patch: str, base_tree: Path, applied_tree: Path, task_kind: str) -> dict:
    added = {"class": [], "context_setting": [], "kwarg": [], "method": [], "function": []}
    for path in split_files(patch):
        b, n = Path(base_tree) / path, Path(applied_tree) / path
        if n.suffix != ".py" or not n.exists():
            continue
        old = _surface(b.read_text()) if b.exists() else {}
        new = _surface(n.read_text())
        for q, args in new.items():
            if q not in old:
                if args == ["<class>"]:
                    added["class"].append(q)
                elif "." in q:
                    if q.rsplit(".", 1)[0] in old:
                        added["method"].append(q)
                else:
                    added["function"].append(q)
            elif args != ["<class>"]:
                extra = [x for x in args if x not in old[q]]
                if extra:
                    target = "context_setting" if q == "Context.__init__" else "kwarg"
                    added[target] += [f"{q}({x})" for x in extra]
    if added["class"]:
        kind = "new class"
    elif added["context_setting"]:
        kind = "new context setting"
    elif added["kwarg"]:
        kind = "new kwarg"
    elif added["method"]:
        kind = "new method"
    elif added["function"]:
        kind = "new function"
    elif task_kind == "opt_in_change":
        kind = "new semantics behind an opt-in"
    else:
        kind = "behaviour only"
    return {"interface_kind": kind, "added": {k: sorted(v) for k, v in added.items() if v}}


def difficulty(spec: dict, patch: str) -> str:
    reqs = len(spec["requirements"])
    inter = sum(1 for r in spec["requirements"] if r["kind"] == "interaction")
    files = len(split_files(patch))
    if reqs >= 9 or inter >= 4 or files >= 4:
        return "L"
    if reqs <= 5 and files <= 1 and inter <= 2:
        return "S"
    return "M"


def derive_task_kind(base_failures: dict) -> str:
    """additive when every F2P test fails on base for a missing name, opt_in_change otherwise (5.8 step 4)."""
    classes = {v["class"] for v in base_failures.values()}
    return "additive" if classes <= {"missing_surface"} else "opt_in_change"
