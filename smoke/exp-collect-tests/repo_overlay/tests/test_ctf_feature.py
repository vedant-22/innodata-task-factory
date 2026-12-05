import pytest

import click
from click.utils import smoke_double


def test_answer():
    assert click.utils.smoke_answer() == 42


def test_double():
    assert click.utils.smoke_double(4) == 8


@pytest.mark.parametrize("x", [0, 1, -3])
def test_double_param(x):
    assert click.utils.smoke_double(x) == 2 * x
