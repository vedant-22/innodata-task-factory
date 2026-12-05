"""Writes the two banner-pair canary fixtures (architecture 7.4): a Duration type and a ByteSize type.
Hand-written once, no model call, never shipped. They are the organiser's "Black Friday banner vs
Christmas banner" example in click terms: same mechanism, same phase, same interface kind."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from taskfactory.config import load_adapter  # noqa: E402
from taskfactory import workspace  # noqa: E402

TYPES = {
    "duration": ('''

class Duration(ParamType[float]):
    """Converts a duration such as ``90s``, ``5m`` or ``2h`` into seconds as a float."""

    name = "duration"
    _units = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}

    def convert(self, value, param, ctx):
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().lower()
        unit = text[-1:] if text[-1:] in self._units else "s"
        number = text[:-1] if text[-1:] in self._units else text
        try:
            return float(number) * self._units[unit]
        except ValueError:
            self.fail(f"{value!r} is not a valid duration.", param, ctx)
''', "Duration"),
    "byte_size": ('''

class ByteSize(ParamType[int]):
    """Converts a size such as ``512``, ``10K``, ``5M`` or ``1G`` into a number of bytes."""

    name = "byte_size"
    _units = {"k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}

    def convert(self, value, param, ctx):
        if isinstance(value, int):
            return value
        text = str(value).strip().lower().removesuffix("b")
        unit = text[-1:] if text[-1:] in self._units else ""
        number = text[:-1] if unit else text
        try:
            return int(float(number) * self._units.get(unit, 1))
        except ValueError:
            self.fail(f"{value!r} is not a valid byte size.", param, ctx)
''', "ByteSize"),
}
TESTS = {
    "duration": '''import click
from click.testing import CliRunner


def _cmd():
    @click.command()
    @click.option("--timeout", type=click.Duration(), default="30s")
    def cli(timeout):
        click.echo(repr(timeout))
    return cli


def test_seconds():
    """R1: plain seconds."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "90s"]).output == "90.0\\n"


def test_minutes():
    """R1: minutes."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "5m"]).output == "300.0\\n"


def test_hours():
    """R1: hours."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "2h"]).output == "7200.0\\n"


def test_default():
    """R2: default goes through the type."""
    assert CliRunner().invoke(_cmd(), []).output == "30.0\\n"


def test_invalid():
    """R3: invalid input."""
    r = CliRunner().invoke(_cmd(), ["--timeout", "soon"])
    assert r.exit_code == 2 and "is not a valid duration" in r.output
''',
    "byte_size": '''import click
from click.testing import CliRunner


def _cmd():
    @click.command()
    @click.option("--limit", type=click.ByteSize(), default="1K")
    def cli(limit):
        click.echo(repr(limit))
    return cli


def test_bytes():
    """R1: plain bytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "512"]).output == "512\\n"


def test_kilobytes():
    """R1: kilobytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "10K"]).output == "10240\\n"


def test_megabytes():
    """R1: megabytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "5M"]).output == "5242880\\n"


def test_default():
    """R2: default goes through the type."""
    assert CliRunner().invoke(_cmd(), []).output == "1024\\n"


def test_invalid():
    """R3: invalid input."""
    r = CliRunner().invoke(_cmd(), ["--limit", "lots"])
    assert r.exit_code == 2 and "is not a valid byte size" in r.output
''',
}

a = load_adapter("adapters/click.yaml")
for slug, (code, cls) in TYPES.items():
    d = ROOT / "work" / f"banner-{slug}"
    if not (d / ".git").exists():
        workspace.checkout(a, d)
    types_py = d / "src/click/types.py"
    src = types_py.read_text()
    if f"class {cls}(" not in src:
        marker = "\nclass BoolParamType(ParamType[bool]):"
        src = src.replace(marker, code + "\n" + marker, 1)
        types_py.write_text(src)
        init = d / "src/click/__init__.py"
        t = init.read_text()
        t = t.replace("from .types import DateTime as DateTime\n",
                      f"from .types import DateTime as DateTime\nfrom .types import {cls} as {cls}\n", 1)
        init.write_text(t)
    subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
    patch = subprocess.run(["git", "-C", str(d), "diff", "--cached", "--no-color"], capture_output=True, text=True).stdout
    out = ROOT / "tests" / "canaries" / "banner_pair" / slug
    out.mkdir(parents=True, exist_ok=True)
    (out / "solution.patch").write_text(patch)
    (out / f"test_{slug}.py").write_text(TESTS[slug])
    (out / "candidate.json").write_text(
        '{"id": "banner-%s", "title": "%s parameter type", "mechanism": "conversion or validation rule", '
        '"interface_kind": "new class", "predicted_phase": "conversion and validation", '
        '"interaction_surfaces": ["default values", "error messages"]}\n' % (slug, cls))
    print(slug, len(patch.splitlines()), "patch lines")
