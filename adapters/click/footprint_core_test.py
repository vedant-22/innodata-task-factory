import click
from click.testing import CliRunner


def test_core():
    r = CliRunner().invoke(click.Command("x", callback=lambda: None), [])
    assert r.exit_code == 0
