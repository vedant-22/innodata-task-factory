"""S10 deterministic gates: G9 traceability, G10 spec closure, G11 leak, T1 hunk-revert mutation,
T2 AST mutants (report-only), G14 novelty-post. Each returns a dict with `passed` and its evidence."""
from __future__ import annotations

import ast
import difflib
import json
import random
import re
import subprocess
from pathlib import Path

from ..config import Adapter
from ..sandbox import fast_lane
from .. import workspace
from .patch_hygiene import added_lines, split_files

# ------------------------------------------------------------------ G9


def g9_traceability(spec: dict, req_map: dict, f2p: list[str]) -> dict:
    reqs = {r["id"]: r for r in spec["requirements"]}
    untested = sorted(r for r in reqs if not req_map.get(r))
    tagged = {t for ids in req_map.values() for t in ids}
    untagged = sorted(t for t in f2p if t not in tagged)
    unknown = sorted(r for r in req_map if r not in reqs and req_map[r])
    inter_untested = sorted(r for r, x in reqs.items() if x["kind"] == "interaction" and not req_map.get(r))
    return {"passed": not untested and not untagged and not unknown, "untested_requirements": untested,
            "untagged_tests": untagged, "unknown_ids": unknown, "interaction_untested": inter_untested,
            "tests_per_requirement": {r: len(req_map.get(r, [])) for r in reqs}}


# ------------------------------------------------------------------ G10


def _assert_literals(test_code: str) -> tuple[set[str], set[int]]:
    lits, codes = set(), set()
    tree = ast.parse(test_code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub.value.strip():
                    lits.add(sub.value)
                if isinstance(sub, ast.Compare) and isinstance(sub.left, ast.Attribute) \
                        and sub.left.attr == "exit_code":
                    for c in sub.comparators:
                        if isinstance(c, ast.Constant) and isinstance(c.value, int):
                            codes.add(c.value)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "raises":
            for kw in node.keywords:
                if kw.arg == "match" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    lits.add(re.sub(r"\\(.)", r"\1", kw.value.value))
    return lits, codes


def _test_identifiers(test_code: str) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(test_code)):
        if isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, ast.keyword) and node.arg:
            out.add(node.arg)
        elif isinstance(node, ast.Name):
            out.add(node.id)
    return out


def g10_closure(instruction: str, patch: str, test_code: str, new_names: set[str]) -> dict:
    added = "\n".join(added_lines(patch))
    used_new = sorted(n for n in new_names & _test_identifiers(test_code) if n not in instruction)
    lits, codes = _assert_literals(test_code)
    # A literal counts when only the new code can produce it: it occurs in the added lines of the patch.
    unstated = []
    for lit in sorted(lits):
        frag = lit.strip()
        if not frag or frag in instruction:
            continue
        if frag in added or any(part and part in added for part in frag.split("\n") if len(part) > 3):
            unstated.append(lit)
    bad_codes = sorted(c for c in codes if c != 0 and not re.search(rf"exit code[^.\n]{{0,60}}\b{c}\b|\b{c}\b[^.\n]{{0,30}}exit",
                                                                     instruction, re.I))
    return {"passed": not used_new and not unstated and not bad_codes, "unstated_names": used_new,
            "unstated_literals": unstated[:20], "unstated_exit_codes": bad_codes,
            "literals_checked": len(lits), "limits": "lexical: unstated semantics and ordering are not detected"}


# ------------------------------------------------------------------ G11


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+|\S", text)


def _ngrams(tokens: list[str], n: int = 8) -> set[tuple]:
    return {tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def _code_blocks(md: str) -> str:
    return "\n".join(re.findall(r"```[a-z]*\n(.*?)```", md, re.S))


def g11_leak(instruction: str, patch: str, test_code: str, issue_text: str = "") -> dict:
    lines = [_norm(x) for x in added_lines(patch)]
    sig = re.compile(r"^(def |class |@|\)|\]|\}|\"\"\"|''')")
    meaningful = [x for x in lines if len(x) >= 12 and not sig.match(x)]
    instr_lines = {_norm(x) for x in instruction.splitlines()}
    # Longest run of consecutive patch lines that appear verbatim in the instruction.
    run = best = 0
    for x in meaningful:
        run = run + 1 if x in instr_lines else 0
        best = max(best, run)
    # String literals are masked before the n-gram test: user-visible messages must be stated in the
    # instruction (G10 requires it), so a shared message is not leaked code.
    masked = [re.sub(r"([rbfu]{0,2})(['\"])(?:\\.|(?!\2).)*\2", '"S"', x) for x in meaningful]
    patch_tokens = _tokens("\n".join(masked))
    instr_tokens = _tokens(instruction)
    shared_patch = _ngrams(patch_tokens) & _ngrams(instr_tokens)
    private = sorted({m for x in added_lines(patch) for m in re.findall(r"\b_[a-z][a-z0-9_]{3,}\b", x)
                      if not m.startswith("__")})
    private_leaked = [p for p in private if p in instruction]
    test_tokens = _tokens(test_code)
    shared_tests = _ngrams(test_tokens, 12) & _ngrams(_tokens(_code_blocks(instruction)), 12)
    issue_blocks = _code_blocks(issue_text)
    shared_issue = _ngrams(patch_tokens) & _ngrams(_tokens(issue_blocks)) if issue_blocks else set()
    passed = best < 3 and len(shared_patch) <= 2 and not private_leaked and len(shared_issue) <= 2
    return {"passed": passed, "max_consecutive_patch_lines": best, "shared_8grams_patch": len(shared_patch),
            "private_names_leaked": private_leaked, "shared_12grams_tests_vs_examples": len(shared_tests),
            "shared_8grams_issue_code": len(shared_issue),
            "limits": "paraphrased leaks are not detected"}


# ------------------------------------------------------------------ mutants (shared)


def _hunks(file_diff: str) -> tuple[str, list[str]]:
    head, hunks, cur = [], [], None
    for line in file_diff.splitlines(keepends=True):
        if line.startswith("@@"):
            cur = [line]
            hunks.append(cur)
        elif cur is None:
            head.append(line)
        else:
            cur.append(line)
    return "".join(head), ["".join(h) for h in hunks]


def _strip_doc(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None),
                                                                                ast.Constant) \
                    and isinstance(node.body[0].value.value, str):
                node.body = node.body[1:] or [ast.Pass()]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.returns = None
            for arg in node.args.args + node.args.kwonlyargs + node.args.posonlyargs:
                arg.annotation = None
        if isinstance(node, ast.AnnAssign):
            node.annotation = ast.Constant(None)
        # A bare annotation (`x: bool` with no value) only fills __annotations__. Its hunk is non-behavioural.
        for field in ("body", "orelse", "finalbody"):
            body = getattr(node, field, None)
            if isinstance(body, list) and any(isinstance(x, ast.AnnAssign) and x.value is None for x in body):
                setattr(node, field, [x for x in body if not (isinstance(x, ast.AnnAssign) and x.value is None)]
                        or [ast.Pass()])
    return tree


def _ast_same(a: str, b: str) -> bool:
    try:
        return ast.dump(_strip_doc(ast.parse(a))) == ast.dump(_strip_doc(ast.parse(b)))
    except SyntaxError:
        return False


def _tree_diff(tree: Path) -> str:
    subprocess.run(["git", "-C", str(tree), "add", "-A"], capture_output=True)
    return subprocess.run(["git", "-C", str(tree), "diff", "--cached", "--no-color"], capture_output=True,
                          text=True).stdout


def grade_mutant(image: str, tests: dict, mutant_patch: str) -> dict:
    r = fast_lane.grade(image, tests, [mutant_patch.encode()])
    rep = r.report or {}
    killed = r.reward is None or r.reward < 1.0
    by = "none"
    if killed:
        if rep.get("feature_passed", 0) < rep.get("feature_total", 1):
            by = "f2p"
        elif rep.get("regression_not_passed_count"):
            by = "p2p_only"
        else:
            by = "other"
    return {"reward": r.reward, "killed": killed, "killed_by": by,
            "feature_not_passed": sorted((rep.get("feature_not_passed") or {}).keys()),
            "regression_not_passed_count": rep.get("regression_not_passed_count"), "seconds": r.seconds}


# ------------------------------------------------------------------ T1


def t1_hunk_revert(a: Adapter, run_id: str, task_id: str, image: str, tests: dict, patch: str, log=print) -> dict:
    ref = workspace.fresh(a, run_id, task_id, "t1-ref")
    workspace.apply_patch(ref, patch)
    mutants = []
    for path, fd in split_files(patch).items():
        head, hunks = _hunks(fd)
        for i, h in enumerate(hunks):
            tree = workspace.fresh(a, run_id, task_id, "t1")
            workspace.apply_patch(tree, patch)
            p = subprocess.run(["git", "-C", str(tree), "apply", "-R", "--whitespace=nowarn", "-"], input=head + h,
                               capture_output=True, text=True)
            if p.returncode != 0:
                mutants.append({"file": path, "hunk": i + 1, "status": "not_applicable", "error": p.stderr[:200]})
                continue
            if (tree / path).exists() and (ref / path).exists() and _ast_same((tree / path).read_text(),
                                                                              (ref / path).read_text()):
                mutants.append({"file": path, "hunk": i + 1, "status": "non_behavioural"})
                continue
            m = grade_mutant(image, tests, _tree_diff(tree))
            mutants.append({"file": path, "hunk": i + 1, "status": "graded", **m})
            log(f"    T1 {path} hunk {i + 1}: reward={m['reward']} killed_by={m['killed_by']}")
    graded = [m for m in mutants if m["status"] == "graded"]
    survivors = [m for m in graded if not m["killed"]]
    return {"passed": not survivors and bool(graded), "graded": len(graded),
            "killed": sum(m["killed"] for m in graded), "killed_by_f2p": sum(m["killed_by"] == "f2p" for m in graded),
            "non_behavioural": sum(m["status"] == "non_behavioural" for m in mutants), "mutants": mutants}


# ------------------------------------------------------------------ T2


class _Mutator(ast.NodeTransformer):
    """Applies exactly one mutation, the k-th applicable site on the target lines."""

    def __init__(self, lines: set[int], k: int):
        self.lines, self.k, self.seen, self.done = lines, k, -1, None

    def _hit(self, node, desc):
        if getattr(node, "lineno", None) in self.lines and self.done is None:
            self.seen += 1
            if self.seen == self.k:
                self.done = desc
                return True
        return False

    def visit_Compare(self, node):
        self.generic_visit(node)
        flips = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
                 ast.LtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}
        if type(node.ops[0]) in flips and self._hit(node, f"flip comparison line {node.lineno}"):
            node.ops = [flips[type(node.ops[0])]()] + node.ops[1:]
        return node

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        if self._hit(node, f"and/or swap line {node.lineno}"):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and self._hit(node, f"remove not line {node.lineno}"):
            return node.operand
        return node

    def visit_If(self, node):
        self.generic_visit(node)
        if self._hit(node, f"force if true line {node.lineno}"):
            node.test = ast.Constant(True)
        elif self._hit(node, f"force if false line {node.lineno}"):
            node.test = ast.Constant(False)
        return node

    def visit_Constant(self, node):
        if isinstance(node.value, bool) and self._hit(node, f"flip bool constant line {node.lineno}"):
            return ast.copy_location(ast.Constant(not node.value), node)
        if isinstance(node.value, int) and not isinstance(node.value, bool) and \
                self._hit(node, f"int constant +1 line {node.lineno}"):
            return ast.copy_location(ast.Constant(node.value + 1), node)
        return node

    def visit_Raise(self, node):
        self.generic_visit(node)
        if self._hit(node, f"remove raise line {node.lineno}"):
            return ast.Pass()
        return node

    def visit_Return(self, node):
        self.generic_visit(node)
        if node.value is not None and self._hit(node, f"return None line {node.lineno}"):
            node.value = ast.Constant(None)
        return node


def t2_ast_mutants(a: Adapter, run_id: str, task_id: str, image: str, tests: dict, patch: str, seed: int = 42,
                   cap: int = 40, log=print) -> dict:
    from ..labels import changed_lines_new
    ref = workspace.fresh(a, run_id, task_id, "t2-ref")
    workspace.apply_patch(ref, patch)
    sites = []
    for path, fd in split_files(patch).items():
        fp = ref / path
        if fp.suffix != ".py":
            continue
        lines = {ln for ln in changed_lines_new(fd)}
        src = fp.read_text()
        k = 0
        while True:
            m = _Mutator(lines, k)
            m.visit(ast.parse(src))
            if m.done is None:
                break
            sites.append((path, k, m.done))
            k += 1
    rng = random.Random(seed)
    sample = sites if len(sites) <= cap else rng.sample(sites, cap)
    sample = sorted(sample)
    results = []
    for path, k, desc in sample:
        tree = workspace.fresh(a, run_id, task_id, "t2")
        workspace.apply_patch(tree, patch)
        fp = tree / path
        m = _Mutator({ln for ln in changed_lines_new(split_files(patch)[path])}, k)
        new = m.visit(ast.parse(fp.read_text()))
        ast.fix_missing_locations(new)
        try:
            fp.write_text(ast.unparse(new))
        except Exception as e:  # noqa: BLE001
            results.append({"file": path, "site": k, "mutation": desc, "status": "unparse_failed", "error": str(e)})
            continue
        g = grade_mutant(image, tests, _tree_diff(tree))
        results.append({"file": path, "site": k, "mutation": desc, "status": "graded", **g})
    graded = [r for r in results if r["status"] == "graded"]
    f2p = sum(r["killed_by"] == "f2p" for r in graded)
    rate = round(f2p / len(graded), 3) if graded else None
    log(f"    T2 {len(graded)} mutants, F2P kill rate {rate}")
    return {"report_only": True, "sites": len(sites), "graded": len(graded), "killed": sum(r["killed"] for r in graded),
            "killed_by_f2p": f2p, "f2p_kill_rate": rate, "flag_below_70": rate is not None and rate < 0.7,
            "mutants": results}


# ------------------------------------------------------------------ G14

NOVELTY_SCRIPT = r"""
cd /app
SRC="$TF_SRC_PATH"
mv "$SRC" /tmp/base_src_moved
mkdir -p "$(dirname "$SRC")"
tar -x -C /app -f /tf_in/head.tar
python -c "import importlib, sys; sys.path.insert(0, '/app/src'); importlib.import_module('$TF_PKG')" > /logs/verifier/import_check.txt 2>&1
echo $? > /logs/verifier/import_rc
bash /tests/test.sh > /logs/verifier/test-stdout.txt 2>&1
"""


def g14_novelty_post(a: Adapter, image: str, tests: dict, log=print) -> dict:
    heads = {}
    for name, sha in a.novelty_refs.items():
        tar = subprocess.run(["git", "-C", str(workspace.clone_dir(a)), "archive", "--format=tar", sha] + a.source_paths,
                             capture_output=True).stdout
        inputs = {"tests/" + k: v for k, v in tests.items()}
        inputs["tf_in/head.tar"] = tar
        r = fast_lane.run_script(image, NOVELTY_SCRIPT, inputs,
                                 env={"TF_SRC_PATH": "/app/" + a.source_paths[0], "TF_PKG": a.package})
        rep = r.report or {}
        heads[name] = {"sha": sha, "import_ok": r.text("logs/verifier/import_rc").strip() == "0",
                       "feature_passed": rep.get("feature_passed"), "feature_total": rep.get("feature_total"),
                       "reward": r.reward}
        log(f"    G14 {name}: {rep.get('feature_passed')}/{rep.get('feature_total')} F2P pass, import ok "
            f"{heads[name]['import_ok']}")
    passed = all(h["feature_passed"] == 0 and h["import_ok"] for h in heads.values())
    return {"passed": passed, "heads": heads, "rule": "0 F2P tests pass on every upstream head"}


def similarity(p1: str, p2: str) -> float:
    a1, a2 = added_lines(p1), added_lines(p2)
    return round(difflib.SequenceMatcher(None, a1, a2).ratio(), 3)


def dumps(o) -> str:
    return json.dumps(o, indent=1)
