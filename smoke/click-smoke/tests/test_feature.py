def test_smoke_answer():
    from click.utils import smoke_answer
    assert smoke_answer() == 42
