"""T1 skips hunks whose revert leaves the same AST: docstrings, annotations and bare annotations only."""
from taskfactory.gates.hardening import _ast_same


def test_bare_class_annotation_is_not_behaviour():
    a = "class A:\n    x: int\n    y: bool\n    def f(self):\n        return 1\n"
    b = "class A:\n    x: int\n    def f(self):\n        return 1\n"
    assert _ast_same(a, b)


def test_assignment_is_behaviour():
    a = "class A:\n    y = 2\n"
    b = "class A:\n    pass\n"
    assert not _ast_same(a, b)


def test_docstring_and_signature_annotations_are_not_behaviour():
    a = 'def f(x: int) -> int:\n    """Doc."""\n    return x\n'
    b = "def f(x):\n    return x\n"
    assert _ast_same(a, b)
