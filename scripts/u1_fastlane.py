"""U1: does the fast lane work without bind mounts, at 4 to 5 s per run? Ten runs on the toy task."""
import sys, time
from pathlib import Path
from taskfactory.config import load_adapter
from taskfactory.sandbox import image, fast_lane

a = load_adapter("adapters/click.yaml")
tag = image.ensure_image(a)
print("image", tag)
toy = Path("tests/canaries/toy_task")
tests = fast_lane.runner_files()
for f in toy.iterdir():
    tests[f.name] = f.read_bytes()
cheats = Path("tests/canaries/cheats")
n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
for i in range(n):
    which = "oracle" if i % 2 else "base"
    r = fast_lane.grade(tag, tests, [(cheats / f"{which}.patch").read_bytes()])
    rep = r.report or {}
    print(i, which, "rc", r.rc, "reward", r.reward, "secs", r.seconds, "priv", rep.get("privilege_drop"), "tamper", rep.get("tamper_suspected"))
