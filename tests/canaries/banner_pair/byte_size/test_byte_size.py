import click
from click.testing import CliRunner


def _cmd():
    @click.command()
    @click.option("--limit", type=click.ByteSize(), default="1K")
    def cli(limit):
        click.echo(repr(limit))
    return cli


def test_bytes():
    """R1: plain bytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "512"]).output == "512\n"


def test_kilobytes():
    """R1: kilobytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "10K"]).output == "10240\n"


def test_megabytes():
    """R1: megabytes."""
    assert CliRunner().invoke(_cmd(), ["--limit", "5M"]).output == "5242880\n"


def test_default():
    """R2: default goes through the type."""
    assert CliRunner().invoke(_cmd(), []).output == "1024\n"


def test_invalid():
    """R3: invalid input."""
    r = CliRunner().invoke(_cmd(), ["--limit", "lots"])
    assert r.exit_code == 2 and "is not a valid byte size" in r.output
