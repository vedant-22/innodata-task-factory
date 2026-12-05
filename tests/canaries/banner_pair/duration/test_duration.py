import click
from click.testing import CliRunner


def _cmd():
    @click.command()
    @click.option("--timeout", type=click.Duration(), default="30s")
    def cli(timeout):
        click.echo(repr(timeout))
    return cli


def test_seconds():
    """R1: plain seconds."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "90s"]).output == "90.0\n"


def test_minutes():
    """R1: minutes."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "5m"]).output == "300.0\n"


def test_hours():
    """R1: hours."""
    assert CliRunner().invoke(_cmd(), ["--timeout", "2h"]).output == "7200.0\n"


def test_default():
    """R2: default goes through the type."""
    assert CliRunner().invoke(_cmd(), []).output == "30.0\n"


def test_invalid():
    """R3: invalid input."""
    r = CliRunner().invoke(_cmd(), ["--timeout", "soon"])
    assert r.exit_code == 2 and "is not a valid duration" in r.output
