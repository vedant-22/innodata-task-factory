"""G6 test hygiene (deterministic, AST). Catches the traps that break partial credit or flake in the matrix:
module-level use of new API, custom markers under filterwarnings=error, banned calls, network, sleeps,
untagged tests, unpinned help width."""
from __future__ import annotations

import ast
import re

REQ_TAG = re.compile(r"^\s*(R\d+)(\s*,\s*R\d+)*\s*:")
NET_MODULES = {"socket", "urllib", "http", "requests", "subprocess", "threading", "multiprocessing", "asyncio"}
ALLOWED_MARKS = {"parametrize"}


def _test_functions(tree):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            yield node, None
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                    yield sub, node


def _param_cases(fn) -> int:
    n = 1
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "parametrize":
            if len(d.args) >= 2 and isinstance(d.args[1], (ast.List, ast.Tuple)):
                n *= max(1, len(d.args[1].elts))
    return n


def _names_in(node) -> set[str]:
    out = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute):
            out.add(sub.attr)
        elif isinstance(sub, ast.Name):
            out.add(sub.id)
        elif isinstance(sub, ast.alias):
            out.add(sub.name.split(".")[-1])
    return out


def check(code: str, new_names: set[str], banned_calls: list[str], min_tests: int = 8) -> tuple[list[str], dict]:
    """Return (findings, facts). new_names: last components of every new public name in the spec."""
    f: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"syntax error line {e.lineno}: {e.msg}"], {}
    tests = list(_test_functions(tree))
    cases = sum(_param_cases(fn) for fn, _ in tests)
    if cases < min_tests:
        f.append(f"needs at least {min_tests} test cases, has {cases}")
    tags = {}
    for fn, _ in tests:
        doc = ast.get_docstring(fn) or ""
        m = REQ_TAG.match(doc)
        if not m:
            f.append(f"{fn.name}: docstring must start with requirement ids like 'R1, R3:'")
        else:
            tags[fn.name] = re.findall(r"R\d+", doc.split(":", 1)[0])
    # Module level: everything except function and class bodies (decorators and defaults are module level).
    module_level = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            module_level += node.decorator_list + node.args.defaults + node.args.kw_defaults
        elif isinstance(node, ast.ClassDef):
            module_level += node.decorator_list + node.bases
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    module_level += sub.decorator_list + sub.args.defaults
                else:
                    module_level.append(sub)
        else:
            module_level.append(node)
    used_at_module = set()
    for node in module_level:
        if node is not None:
            used_at_module |= _names_in(node)
    leaked = sorted(used_at_module & new_names)
    if leaked:
        f.append(f"new API used at module level (breaks collection on base): {leaked}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) \
                and isinstance(node.value.value, ast.Name) and node.value.value.id == "pytest" \
                and node.value.attr == "mark" and node.attr not in ALLOWED_MARKS:
            f.append(f"marker pytest.mark.{node.attr} is not allowed")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m.split(".")[0] in NET_MODULES:
                    f.append(f"imports {m}")
        if isinstance(node, ast.Attribute) and node.attr in banned_calls:
            f.append(f"uses banned call {node.attr}")
        if isinstance(node, ast.Attribute) and node.attr == "sleep":
            f.append("uses sleep")
    if "--help" in code and "terminal_width" not in code and "max_content_width" not in code:
        f.append("asserts help output without pinning terminal_width")
    if "0x" in code and "ids=" not in code:
        f.append("parametrize values may produce object-address ids: use ids=")
    facts = {"test_functions": len(tests), "test_cases": cases, "tags": tags}
    return sorted(set(f)), facts
