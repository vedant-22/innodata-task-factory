"""`make docs`: render the number blocks of the human-facing docs from outputs/<set>/report.json, then run
claims_check. claims_check fails when a number in prose is not a value of report.json, of docs/sources.yaml
(quoted outside sources) or of docs/claims_allow.yaml (design constants, each with a reason).
Ignored: code blocks and inline code, headings, versions, dates, times, and identifiers such as G14 or x86_64."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .util import ROOT, read_json

DOCS = [d for d in ["README.md", "docs/TECHNICAL.md", "docs/VIDEO_SCRIPT.md", "ops/VIDEO_BRIEF.md", "ops/PORTAL.md",
        "docs/DATASET_CARD.md"] if (ROOT / d).exists()]
NUM = re.compile(r"(?<![\w.\-/:#])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(%?)(?![\w\-/]|\.\d)")


def _numbers(obj, out: set):
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(_canon(obj))
        if isinstance(obj, float) and 0 < obj <= 1:
            out.add(_canon(round(obj * 100, 1)))  # rates shown as percentages
            out.add(_canon(round(obj * 100)))
        if isinstance(obj, float):
            out.add(_canon(round(obj)))
            out.add(_canon(round(obj, 1)))
            out.add(_canon(round(obj, 2)))  # rewards shown with two decimals
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers(v, out)
    elif isinstance(obj, str):
        for m in re.finditer(r"\d+(?:\.\d+)?", obj):
            out.add(_canon(float(m.group())))


def _canon(x) -> str:
    x = float(x)
    return str(int(x)) if x == int(x) else repr(round(x, 4))


def allowed_numbers(set_dir: Path) -> set:
    nums: set = set()
    _numbers(read_json(set_dir / "report.json", {}), nums)
    for extra in ("docs/sources.yaml", "docs/claims_allow.yaml"):
        p = ROOT / extra
        if p.exists():
            data = yaml.safe_load(p.read_text()) or {}
            for item in data.get("numbers", []):
                _numbers(item.get("value"), nums)
    return nums


def _prose_lines(text: str):
    fence = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if fence or line.lstrip().startswith("#") or "<!--" in line:
            continue
        line = re.sub(r"`[^`]*`", " ", line)                       # inline code
        line = re.sub(r"\]\([^)]*\)", "]", line)                    # link targets
        line = re.sub(r"https?://\S+", " ", line)
        line = re.sub(r"\b\d+\.\d+\.\d+\b", " ", line)              # versions like 8.5.1
        line = re.sub(r"\b\d{1,2}:\d{2}\b", " ", line)              # times
        line = re.sub(r"\b\d{1,2} (Dec|Nov|Jan|Feb|Mar)\w* \d{4}\b|\b(Dec|Nov)\w* \d{1,2}\b|\b\d{1,2} Dec\b", " ", line)
        line = re.sub(r"\b(19|20)\d\d\b", " ", line)                 # years
        line = re.sub(r"\b(Fable|Opus|Sonnet|Haiku|Python|Harbor|Docker|harbor|python|Code)\s+\d+(\.\d+)*", " ", line)
        line = re.sub(r"^\s*(\d+\.|-|\*|\|)\s", " ", line)          # list numbering
        line = re.sub(r"arXiv:? ?\d+\.\d+|\b\d{4}\.\d{4,5}\b", " ", line)
        yield i, line


def claims_check(set_dir: Path, files: list[str] | None = None) -> list[str]:
    allowed = allowed_numbers(set_dir)
    bad = []
    for f in files or DOCS:
        p = ROOT / f
        if not p.exists():
            continue
        for i, line in _prose_lines(p.read_text()):
            for m in NUM.finditer(line):
                whole, frac, pct = m.group(1), m.group(2), m.group(3)
                val = float(whole.replace(",", "") + ("." + frac if frac else ""))
                if _canon(val) not in allowed:
                    bad.append(f"{f}:{i}: {m.group(0)} is not in report.json or the allow lists")
    return bad


def _fmt_rewards(xs):
    return ", ".join(f"{x:.1f}" for x in xs) if xs else "n/a"


def results_block(rep: dict) -> str:
    rows = ["| Task | Area (derived phase) | Mechanism | nop | oracle | T1 hunks killed | T3 wrong impls killed | "
            "Blind solve | Status |", "|---|---|---|---|---|---|---|---|---|"]
    for t in rep["tasks"]:
        t1, t3, b = t["t1"], t["t3"], t["blind_a"]
        t1s = f"{t1['killed']} of {t1['graded']}" if t1.get("graded") is not None else "not run"
        t3s = (f"{(t3['valid'] or 0) - (t3['survivors'] or 0)} of {t3['valid']}" if t3.get("valid") is not None
               else "not run")
        bs = "not run" if b.get("reward") is None else f"{b['reward']:.2f}"
        rows.append(f"| `{t['task_id']}` | {t['phase']} | {t['mechanism']} | {_fmt_rewards(t['nop_arm64'])} | "
                    f"{_fmt_rewards(t['oracle_arm64'])} | {t1s} | {t3s} | {bs} | {t['status']} |")
    return "\n".join(rows)


def headline_block(rep: dict) -> str:
    c, imp, fun = rep["counts"], rep["impact"], rep["funnel"]
    lines = [f"- {c['shipped']} tasks shipped, {c['valid']} pass the organiser's nop and oracle commands, "
             f"{c['verified']} are VERIFIED (every gate plus a blind solve).",
             f"- {fun['candidates']} ideas generated, {fun['screened_pass']} passed screening, "
             f"{fun['started']} built, {fun['dropped']} dropped by a gate.",
             f"- {imp['cost_usd_list_price_equivalent']} USD of model calls in total "
             f"({imp['cost_per_valid_task_usd']} USD per valid task). {imp['cost_note']}"]
    return "\n".join(lines)


def cue_block(rep: dict) -> str:
    """Numbers cue card for the video and the portal. Every value comes from report.json."""
    c, imp, fun, mut = rep["counts"], rep["impact"], rep["funnel"], rep["mutation"]
    can = rep.get("canaries", {})
    blind = [t["blind_a"]["reward"] for t in rep["tasks"] if t["blind_a"].get("reward") is not None]
    solved = sum(1 for x in blind if x == 1.0)
    rp = rep.get("replay") or {}
    cheats = [i for i in can.get("runner", {}).get("items", []) if re.match(r"c\d+_", i["canary"])]
    caught = rep.get("caught_after_matrix", {})
    lines = [
        f"- Tasks shipped: {c['shipped']}. VALID (organiser's nop 0.0 and oracle 1.0): {c['valid']}. "
        f"VERIFIED (every extra gate and the blind solve): {c['verified']}.",
        f"- Batches: {c['batches']}. Distinct phases: {c['distinct_phases']}. "
        f"Distinct mechanisms: {c['distinct_mechanisms']}. Interface kinds: {c['distinct_interface_kinds']}.",
        f"- Funnel: {fun['candidates']} ideas, {fun['screened_pass']} passed screening, {fun['started']} built, "
        f"{fun['dropped']} dropped by a gate.",
        f"- Feature tests in total: {c['f2p_total']}. Regression tests per task: {c['p2p_per_task']}. "
        f"Official Harbor runs: {c['harbor_runs']}. Tasks also checked on amd64: {c['amd64_checked']}.",
        f"- Hunk reverts killed (T1): {mut['t1_killed']} of {mut['t1_graded']}. "
        f"Targeted wrong implementations killed (T3): {mut['t3_killed']} of {mut['t3_valid']}.",
        f"- Blind solves at reward 1.0: {solved} of {len(blind)} tried.",
        f"- Grader canaries with the expected reward: {can.get('runner', {}).get('ok', 0)} of "
        f"{can.get('runner', {}).get('total', 0)}. Cheat patches among them: {len(cheats)}, "
        f"each scored {'at most the honest partial reward' if any(i['expected'] for i in cheats) else '0.0'}.",
        f"- Findings by the extra gates on tasks that already passed the official matrix: {caught.get('count', 0)}.",
        f"- Model cost: {imp['cost_usd_list_price_equivalent']} USD in total, {imp['cost_per_valid_task_usd']} USD "
        f"per valid task, {imp['model_calls_per_task']} model calls per task. {imp['cost_note']}",
    ]
    if rp:
        lines.append(f"- Replay: {rp.get('identical')} of {rp.get('total')} packages byte-identical, "
                     f"request drift {rp.get('drift')}.")
    vf = rep.get("verify") or {}
    if vf:
        lines.append(f"- make verify: {vf.get('ok')} of {vf.get('total')} tasks give nop 0.0 and oracle 1.0.")
    return "\n".join(lines)


def render_blocks(path: Path, blocks: dict[str, str]) -> bool:
    text = path.read_text()
    new = text
    for name, body in blocks.items():
        # The body may be empty on the first render, so the open and close markers can be adjacent.
        pat = re.compile(rf"(<!-- tf:{name} -->\n)(?:.*?\n)?(<!-- /tf:{name} -->)", re.S)
        new = pat.sub(lambda m: m.group(1) + body + "\n" + m.group(2), new)
    if new != text:
        path.write_text(new)
    return new != text


def main(set_dir: Path) -> int:
    rep = read_json(set_dir / "report.json", {})
    if not rep:
        print("docs: no report.json, run `factory report` first")
        return 2
    blocks = {"results": results_block(rep), "headline": headline_block(rep), "cue": cue_block(rep)}
    for f in DOCS:
        p = ROOT / f
        if p.exists() and render_blocks(p, blocks):
            print(f"docs: rendered {f}")
    bad = claims_check(set_dir)
    for b in bad:
        print("claims_check:", b)
    print(f"claims_check: {'OK' if not bad else str(len(bad)) + ' unbacked numbers'}")
    return 0 if not bad else 1
