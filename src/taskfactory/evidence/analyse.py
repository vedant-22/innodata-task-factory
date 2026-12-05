import json, itertools, sys
d = json.load(open(sys.argv[1]))
core = set(d.get("tests/test_fp_core.py::test_core", []))
def fp(pred):
    s = set()
    for k, v in d.items():
        if pred(k): s |= set(v)
    return s - core
groups = {
 "formatting": lambda k: k.startswith("tests/test_formatting.py"),
 "completion": lambda k: k.startswith("tests/test_shell_completion.py"),
 "termui": lambda k: k.startswith("tests/test_termui.py"),
 "testing": lambda k: k.startswith("tests/test_testing.py"),
 "types": lambda k: k.startswith("tests/test_types/"),
 "parser": lambda k: k.startswith("tests/test_parser.py"),
 "chain": lambda k: k.startswith("tests/test_chain.py"),
}
opts = sorted(k for k in d if k.startswith("tests/test_options.py"))
h = len(opts)//2
groups["options_A"] = lambda k, s=set(opts[0::2]): k in s
groups["options_B"] = lambda k, s=set(opts[1::2]): k in s
ty = sorted(k for k in d if k.startswith("tests/test_types/"))
groups["types_A"] = lambda k, s=set(ty[0::2]): k in s
groups["types_B"] = lambda k, s=set(ty[1::2]): k in s
F = {g: fp(p) for g, p in groups.items()}
print("core size", len(core), "| sizes", {g: len(s) for g, s in F.items()})
names = list(F)
print("pairwise Jaccard (core removed):")
rows = []
for a, b in itertools.combinations(names, 2):
    j = len(F[a] & F[b]) / max(1, len(F[a] | F[b]))
    rows.append((j, a, b))
for j, a, b in sorted(rows, reverse=True)[:6]: print(f"  HIGH {j:.2f} {a} ~ {b}")
for j, a, b in sorted(rows)[:8]: print(f"  LOW  {j:.2f} {a} ~ {b}")
import statistics
diff = [j for j, a, b in rows if a.split('_')[0] != b.split('_')[0]]
print("different-area pairs: n", len(diff), "median", round(statistics.median(diff), 2), "max", round(max(diff), 2))
