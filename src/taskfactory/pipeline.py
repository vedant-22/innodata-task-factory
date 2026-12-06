"""Per-task pipeline: S5 spec -> (S6 implement || S7 tests) -> S8 assemble with arbiter routing -> package -> S9.

Repair budgets (architecture 4): spec lint 2, patch hygiene 3, test hygiene 3, agreement 3 rounds,
at most 10 repair model calls and 90 active minutes per task. Infrastructure waits do not count.
Every attempt has a fixed number, so replay asks for exactly the same calls in the same order.
"""
from __future__ import annotations

import concurrent.futures as cf
import re
import time
from pathlib import Path

from . import labels, packager, workspace
from .config import Adapter
from .stages import arbiter, s5_spec, s6_implement, s7_tests, s8_assemble, s9_validate
from .state import Run
from .util import ROOT, dumps, rel, write_json, write_text

SPEC_TRIES, PATCH_TRIES, TEST_TRIES, AGREE_ROUNDS = 3, 3, 3, 3


class Dropped(Exception):
    def __init__(self, stage, gate, detail):
        super().__init__(f"{stage}/{gate}: {detail}")
        self.stage, self.gate, self.detail = stage, gate, detail


class TaskBuild:
    def __init__(self, a: Adapter, run: Run, ml, cfg: dict, candidate: dict, image: str, baseline: dict,
                 seed: int, log=print):
        self.a, self.run, self.ml, self.cfg = a, run, ml, cfg
        self.roles = cfg["roles"]
        self.cand, self.image, self.baseline, self.seed = candidate, image, baseline, seed
        self.key = candidate["id"]
        self.log = lambda m: log(f"[{self.key}] {m}")
        self.n = {"spec": 0, "implement": 0, "tests": 0, "route": 0}
        self.repair_calls = 0
        self.active = 0.0
        self.routes = []
        self.easing = []

    # ---------------- helpers ----------------
    def _gate(self, gate, passed, detail=None):
        return self.run.gate(gate, self.key, passed, detail, attempt=max(self.n.values()) or 1)

    def _budget(self, what):
        self.repair_calls += 1
        caps = self.cfg["caps"]
        if self.repair_calls > caps["repair_calls_per_task"]:
            raise Dropped(what, "budget", f"more than {caps['repair_calls_per_task']} repair calls")
        if self.active / 60 > caps["active_minutes_per_task"]:
            raise Dropped(what, "budget", f"more than {caps['active_minutes_per_task']} active minutes")

    def _timed(self, fn, *args, **kw):
        t0 = time.time()
        try:
            return fn(*args, **kw)
        finally:
            self.active += time.time() - t0

    # ---------------- stages ----------------
    def spec(self, previous=None, findings=None):
        tries = 0
        while True:
            tries += 1
            self.n["spec"] += 1
            if previous is not None:
                self._budget("S5")
            spec, f = self._timed(s5_spec.run, self.a, self.ml, self.roles, self.key, self.cand, self.n["spec"],
                                  previous, findings)
            self._gate("G4", not f, f)
            self.log(f"S5 spec attempt {self.n['spec']}: {len(spec.get('requirements', []))} requirements, G4 "
                     + ("pass" if not f else f"fail {f}"))
            if not f:
                return spec
            if tries >= SPEC_TRIES:
                raise Dropped("S5", "G4", f)
            previous, findings = spec, f

    def implement(self, instruction, previous_patch=None, feedback=None):
        tries = 0
        while True:
            tries += 1
            self.n["implement"] += 1
            if previous_patch is not None or tries > 1:
                self._budget("S6")
            patch, f, meta = self._timed(s6_implement.run, self.a, self.ml, self.roles, self.run.run_id, self.key,
                                         instruction, self.n["implement"], previous_patch, feedback)
            self._gate("G5", not f, f)
            self.log(f"S6 implement attempt {self.n['implement']}: {s6_patch_size(patch)} changed lines, G5 "
                     + ("pass" if not f else f"fail {f}"))
            if not f:
                return patch
            if tries >= PATCH_TRIES:
                raise Dropped("S6", "G5", f)
            previous_patch = patch if patch.strip() else previous_patch
            feedback = f

    def tests(self, spec, instruction, previous=None, feedback=None):
        tries = 0
        while True:
            tries += 1
            self.n["tests"] += 1
            if previous is not None or tries > 1:
                self._budget("S7")
            code, f, meta = self._timed(s7_tests.run, self.a, self.ml, self.roles, self.key, spec, instruction,
                                        self.n["tests"], previous, feedback)
            self._gate("G6", not f, f)
            self.log(f"S7 tests attempt {self.n['tests']}: {meta.get('facts', {}).get('test_cases')} cases, G6 "
                     + ("pass" if not f else f"fail {f}"))
            if not f:
                return code
            if tries >= TEST_TRIES:
                raise Dropped("S7", "G6", f)
            previous, feedback = code, f

    # ---------------- main ----------------
    def build(self) -> dict:
        a, key = self.a, self.key
        tdir = self.run.task_dir(key)
        write_json(tdir / "candidate.json", self.cand)
        self.log(f"start: {self.cand['title']}")
        spec = self.spec()
        instruction = s5_spec.instruction_md(a, spec)
        with cf.ThreadPoolExecutor(2) as ex:
            fp = ex.submit(self.implement, instruction)
            ft = ex.submit(self.tests, spec, instruction)
            patch, test_code = fp.result(), ft.result()
        removed_reqs = 0
        for rnd in range(1, AGREE_ROUNDS + 2):
            write_json(tdir / "spec.json", spec)
            write_text(tdir / "instruction.md", instruction)
            write_text(tdir / "solution.patch", patch)
            write_text(tdir / "test_feature.py", test_code)
            d = self._timed(s8_assemble.derive, a, self.image, self.baseline, spec, patch, test_code, self.log)
            write_json(tdir / f"s8_round{rnd}.json", d)
            self._gate("G7", d["agree"], {k: v for k, v in d["findings"].items() if v} or d["counts"])
            self._gate("G4b", not d["examples_bad_on_reference"] and all(e["differs_on_base"] for e in d["examples"]),
                       [{k: e[k] for k in ("example", "matches_on_reference", "differs_on_base")} for e in d["examples"]])
            self.log(f"S8 round {rnd}: f2p={d['counts']['f2p']} p2p={d['counts']['p2p']} agree={d['agree']} "
                     f"disagreements={len(d['findings']['disagreements'])} examples_bad={d['examples_bad_on_reference']}")
            if d["agree"]:
                break
            if rnd > AGREE_ROUNDS:
                raise Dropped("S8", "G7", {k: v for k, v in d["findings"].items() if v})
            spec, instruction, patch, test_code, removed = self.repair(rnd, d, spec, instruction, patch, test_code)
            removed_reqs += removed
        labels_ = self.labels(spec, patch, d["base_failures"])
        task_id = packager.task_id_for(a, spec["slug"])
        pkg_dir = self.run.dir / "packages" / task_id
        info = packager.write(a, pkg_dir, task_id=task_id, spec=spec, instruction=instruction, patch=patch,
                              test_code=test_code, f2p=d["f2p"], p2p=d["p2p"], labels=labels_,
                              run_id=self.run.run_id, seed=self.seed)
        write_json(tdir / "package.json", info)
        write_json(tdir / "labels.json", labels_)
        self.log(f"packaged {task_id} ({info['package_sha256'][:12]})")
        return {"task_id": task_id, "candidate": key, "package_dir": rel(pkg_dir), "spec": spec,
                "labels": labels_, "counts": d["counts"], "repair_calls": self.repair_calls,
                "active_minutes": round(self.active / 60, 1), "routes": self.routes, "attempts": dict(self.n),
                "base_failures": d["base_failures"], "examples": d["examples"], "quarantined": d["quarantined"]}

    def labels(self, spec, patch, base_failures):
        tree = workspace.fresh(self.a, self.run.run_id, self.key, "labels")
        workspace.apply_patch(tree, patch)
        ph = labels.derive_phase(self.a, patch, tree)
        kind = labels.derive_task_kind(base_failures)
        itf = labels.derive_interface(self.a, patch, workspace.base_checkout(self.a), tree, kind)
        return {"phase": ph["phase"], "phase_profile": ph["profile"], "interface_kind": itf["interface_kind"],
                "task_kind": kind, "task_kind_declared": spec["task_kind"],
                "interface_added": itf["added"], "mechanism": self.cand.get("mechanism", "unknown"),
                "difficulty": labels.difficulty(spec, patch),
                "declared": {k: self.cand.get(k) for k in ("mechanism", "interface_kind", "predicted_phase",
                                                           "interaction_surfaces")}}

    def repair(self, rnd, d, spec, instruction, patch, test_code):
        """One agreement round: deterministic routes first, then the arbiter for real disagreements."""
        f = d["findings"]
        to_tests = list(f["tests"])
        to_patch = list(f["patch"])
        to_spec = list(f["spec"])
        other = []
        for e in d["examples"]:
            if not e["matches_on_reference"]:
                r = e["reference"]
                other.append(f"example {e['example']} ({e['title']}) does not match on the reference: expected exit "
                             f"{e['expected_exit_code']} and output {e['expected_output']!r}, got exit "
                             f"{r.get('exit_code')} and output {r.get('output')!r} {r.get('exception') or ''}")
        drop = []
        if f["disagreements"] or other:
            self.n["route"] += 1
            decisions = self._timed(arbiter.run, self.ml, self.roles, self.key, self.n["route"], instruction,
                                    test_code, patch, f["disagreements"], other)
            self.repair_calls += 1
            for dec in decisions:
                self.routes.append({"round": rnd, "route": dec["route"], "tests": dec["tests"], "reason": dec["reason"]})
                self.run.ledger(event="route", task=self.key, round=rnd, **dec)
                msg = dec["instructions"]
                if dec["route"] == "tests":
                    if arbiter.leaks_reference(msg, patch, f["disagreements"]):
                        msg = re.sub(r"'[^']{12,}'|\"[^\"]{12,}\"", "<withheld>", msg)
                    to_tests.append(f"{', '.join(dec['tests'])}: {msg}")
                elif dec["route"] == "patch":
                    to_patch.append(msg)
                elif dec["route"] == "spec":
                    to_spec.append(msg)
                else:
                    drop.append(dec["reason"])
        if drop:
            raise Dropped("S8", "arbiter", drop)
        self.log(f"  route round {rnd}: spec={len(to_spec)} tests={len(to_tests)} patch={len(to_patch)}")
        removed = 0
        if to_spec:
            old_ids = {r["id"] for r in spec["requirements"]}
            spec = self.spec(previous=spec, findings=to_spec)
            removed = len(old_ids - {r["id"] for r in spec["requirements"]})
            if removed:
                self.easing.append({"round": rnd, "requirements_removed": removed})
            instruction = s5_spec.instruction_md(self.a, spec)
            to_patch.append("The specification was revised. Re-read every requirement and make the code match it.")
            to_tests.append("The specification was revised. Re-read every requirement and make the tests match it.")
        with cf.ThreadPoolExecutor(2) as ex:
            fp = ex.submit(self.implement, instruction, patch, to_patch) if to_patch else None
            ft = ex.submit(self.tests, spec, instruction, test_code, to_tests) if to_tests else None
            if fp:
                patch = fp.result()
            if ft:
                test_code = ft.result()
        return spec, instruction, patch, test_code, removed


def s6_patch_size(patch: str) -> int:
    from .gates.patch_hygiene import changed_count
    return changed_count(patch)


def validate(a: Adapter, run: Run, image: str, build: dict, runner_sha: str, arm_runs=3, amd_runs=1, log=print):
    pkg = ROOT / build["package_dir"]
    ev = run.dir / "evidence" / build["task_id"]
    res = s9_validate.run(image, pkg, ev, runner_sha, arm_runs, amd_runs, log=lambda m: log(f"[{build['task_id']}] {m}"))
    run.gate("G8", build["candidate"], res["g8"]["passed"], {"lint": res["g8"]["lint"]["clean"]})
    run.gate("G15", build["candidate"], res["g15"]["passed"], None)
    return res


def dumps_build(b) -> str:
    return dumps(b)
