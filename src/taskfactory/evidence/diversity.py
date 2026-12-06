"""G16 diversity on the final artifacts (architecture 7.3): derived-label constraints, execution-footprint
overlap against two controls (the banner pair and each task's own two halves), and a copy-paste tripwire
on the instruction text. The banner pair also checks that G3 refuses to select it."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from ..config import Adapter
from ..discovery import constraints_ok
from ..util import ROOT, write_json
from . import footprint

BANNER = ROOT / "tests" / "canaries" / "banner_pair"


def _banner_footprints(a: Adapter, image: str, base_fns, core) -> dict:
    out = {}
    for d in sorted(p for p in BANNER.iterdir() if p.is_dir()):
        test = next(d.glob("test_*.py"))
        data = footprint.run_footprint(a, image, (d / "solution.patch").read_text(), {test.name: test.read_bytes()},
                                       f"tests/{test.name}")
        out[d.name] = sorted({f for v in data.values() for f in v} & base_fns - core)
    return out


def _tfidf_cos(docs: dict[str, str]) -> list[dict]:
    toks = {k: re.findall(r"[a-z_]{3,}", v.lower()) for k, v in docs.items()}
    df = Counter(w for t in toks.values() for w in set(t))
    n = len(docs)
    vec = {k: {w: c * math.log((1 + n) / (1 + df[w])) for w, c in Counter(t).items()} for k, t in toks.items()}
    out = []
    keys = sorted(docs)
    for i, x in enumerate(keys):
        for y in keys[i + 1:]:
            a, b = vec[x], vec[y]
            dot = sum(a[w] * b.get(w, 0) for w in a)
            na = math.sqrt(sum(v * v for v in a.values()))
            nb = math.sqrt(sum(v * v for v in b.values()))
            out.append({"a": x, "b": y, "cosine": round(dot / (na * nb), 3) if na and nb else 0.0})
    return out


def _strip_template(md: str) -> str:
    keep = []
    skip = False
    for line in md.splitlines():
        if line.startswith("## Repository rules"):
            skip = True
        elif line.startswith("## ") and skip:
            skip = False
        if not skip and not line.startswith("#"):
            keep.append(line)
    return "\n".join(keep)


def run(a: Adapter, image: str, set_dir: Path, log=print) -> dict:
    tasks = sorted(p for p in (set_dir / "tasks").iterdir() if (p / "task.toml").exists())
    base_fns = footprint.base_functions(a)
    core = footprint.core_set(a, image)
    fps, halves, profiles = {}, {}, {}
    for t in tasks:
        f = footprint.task_footprint(a, image, t, base_fns, core)
        fps[t.name] = f["union"]
        halves[t.name] = f["self_halves_jaccard"]
        profiles[t.name] = footprint.phase_profile(a, f["union"])
        log(f"  footprint {t.name}: {f['size']} functions, halves {f['self_halves_jaccard']}")
    banner = _banner_footprints(a, image, base_fns, core)
    banner_j = footprint.jaccard(*banner.values()) if len(banner) == 2 else None
    pairs = footprint.pairwise(fps)
    min_halves = min(halves.values()) if halves else None
    for p in pairs:
        p["below_banner"] = banner_j is not None and p["jaccard"] < banner_j
        p["below_halves"] = min_halves is not None and p["jaccard"] < min_halves
    # Derived labels must still satisfy the selection constraints.
    labels = {}
    for t in tasks:
        lab = json.loads((set_dir / "evidence" / t.name / "labels.json").read_text())
        spec = json.loads((set_dir / "evidence" / t.name / "spec.json").read_text())
        labels[t.name] = {"id": t.name, "mechanism": lab["mechanism"], "predicted_phase": lab["phase"],
                          "interface_kind": lab["interface_kind"],
                          "interaction_surfaces": sorted({r["surface"] for r in spec["requirements"]
                                                          if r["kind"] == "interaction"})}
    # G3 asks for distinct phases and mechanisms inside one batch, so check each batch (run) on its own.
    ship = {x["task_id"]: x["run_id"] for x in json.loads((set_dir / "shipped.json").read_text())}
    batches: dict[str, list] = {}
    for tid, lab in labels.items():
        batches.setdefault(ship.get(tid, "?"), []).append(lab)
    by_batch = {rid: constraints_ok(labs, set(), len(labs)) for rid, labs in sorted(batches.items())}
    violations = [f"{rid}: {v}" for rid, vs in by_batch.items() for v in vs]
    set_repeats = constraints_ok(list(labels.values()), set(), len(labels))
    banner_cands = [json.loads((d / "candidate.json").read_text()) for d in sorted(BANNER.iterdir()) if d.is_dir()]
    banner_g3 = constraints_ok(banner_cands, set(), 2)
    docs = {t.name: _strip_template((t / "instruction.md").read_text()) for t in tasks}
    cos = _tfidf_cos(docs)
    res = {
        "derived_labels": labels,
        "distinct": {"phases": len({x["predicted_phase"] for x in labels.values()}),
                     "mechanisms": len({x["mechanism"] for x in labels.values()}),
                     "interface_kinds": len({x["interface_kind"] for x in labels.values()}),
                     "surfaces_union": len({s for x in labels.values() for s in x["interaction_surfaces"]})},
        "label_violations": violations,
        "label_violations_by_batch": by_batch,
        "set_level_repeats": set_repeats,
        "footprint": {"sizes": {k: len(v) for k, v in fps.items()}, "core_size": len(core), "pairs": pairs,
                      "max_pair": max((p["jaccard"] for p in pairs), default=None),
                      "median_pair": sorted(p["jaccard"] for p in pairs)[len(pairs) // 2] if pairs else None,
                      "banner_pair_jaccard": banner_j, "self_halves": halves, "phase_profiles": profiles,
                      "all_pairs_below_controls": all(p["below_banner"] and p["below_halves"] for p in pairs)},
        "banner_canary": {"g3_refuses": bool(banner_g3), "g3_reasons": banner_g3, "jaccard": banner_j},
        "instruction_cosine": {"pairs": cos, "max": max((c["cosine"] for c in cos), default=None),
                               "tripwire_ok": all(c["cosine"] <= 0.6 for c in cos)},
    }
    res["passed_p0"] = not violations
    write_json(set_dir / "diversity.json", res)
    write_json(set_dir / "footprint.json", {"core": sorted(core), "tasks": fps, "banner": banner})
    return res
