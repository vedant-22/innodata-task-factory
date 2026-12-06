"""Acceptance tests for ``skip_unchanged`` on atomic file writes."""

import os
import stat

import pytest

import click

PAST_SECONDS = 1_000_000_000
PAST_NS = PAST_SECONDS * 1_000_000_000
PERMS = 0o640
MESSAGE = "'skip_unchanged' requires 'atomic=True'."


def _prepare(path, data):
    """Create ``path`` holding ``data`` with distinctive perms and an old mtime."""
    path.write_bytes(data)
    if os.name != "nt":
        os.chmod(path, PERMS)
    os.utime(path, ns=(PAST_NS, PAST_NS))


def _state(path):
    st = os.stat(path)
    with open(path, "rb") as f:
        data = f.read()
    return {
        "ino": st.st_ino,
        "mtime_ns": st.st_mtime_ns,
        "perms": stat.S_IMODE(st.st_mode),
        "data": data,
    }


def _entries(directory):
    return sorted(os.listdir(directory))


def _assert_untouched(path, before_state, before_entries):
    assert _state(path) == before_state
    assert _entries(path.parent) == before_entries


def _assert_replaced(path, expected, perms, entries):
    st = os.stat(path)
    assert path.read_bytes() == expected
    assert st.st_mtime_ns != PAST_NS
    if perms is not None:
        assert stat.S_IMODE(st.st_mode) == perms
    assert _entries(path.parent) == entries


@pytest.mark.parametrize(
    ("mode", "payload", "existing"),
    [
        ("w", "VERSION = 1", b"VERSION = 1"),
        ("wb", b"\x00\x01binary\r\n\xff", b"\x00\x01binary\r\n\xff"),
        ("wb", b"0123456789" * 50000, b"0123456789" * 50000),
    ],
    ids=["text", "binary", "large"],
)
def test_file_param_identical_content_leaves_target_untouched(
    runner, tmp_path, mode, payload, existing
):
    """R1: identical bytes written through a File param leave the target untouched
    (inode, mtime, bytes, perms, directory entries), and nothing changes while the
    command body is still running."""
    target = tmp_path / "out.txt"
    _prepare(target, existing)
    before = _state(target)
    entries = _entries(tmp_path)
    during = []

    @click.command()
    @click.argument("output", type=click.File(mode, atomic=True, skip_unchanged=True))
    def cli(output):
        output.write(payload)
        output.flush()
        during.append(_state(target))

    result = runner.invoke(cli, [str(target)])
    assert result.exception is None
    assert result.exit_code == 0
    assert result.output == ""
    assert during == [before]
    _assert_untouched(target, before, entries)


@pytest.mark.parametrize(
    ("mode", "existing", "payload", "expected"),
    [
        ("wb", None, b"fresh\n", b"fresh\n"),
        ("wb", b"old content", b"new content", b"new content"),
        ("wb", b"abc", b"abc\n", b"abc\n"),
        ("wb", b"abc\n", b"abc", b"abc"),
        (
            "wb",
            b"x" * 300000 + b"a",
            b"x" * 300000 + b"b",
            b"x" * 300000 + b"b",
        ),
        ("w", b"VERSION = 1", "VERSION = 2", b"VERSION = 2"),
    ],
    ids=["missing", "different", "longer", "shorter", "large-tail", "text"],
)
def test_file_param_missing_or_different_target_is_written(
    runner, tmp_path, mode, existing, payload, expected
):
    """R2: a missing target or one whose bytes differ in any way is written exactly
    like a plain atomic write: new bytes, fresh mtime, perms kept, no temp file."""
    target = tmp_path / "out.txt"
    perms = None
    if existing is not None:
        _prepare(target, existing)
        perms = _state(target)["perms"]

    @click.command()
    @click.argument("output", type=click.File(mode, atomic=True, skip_unchanged=True))
    def cli(output):
        output.write(payload)

    result = runner.invoke(cli, [str(target)])
    assert result.exception is None
    assert result.exit_code == 0
    _assert_replaced(target, expected, perms, ["out.txt"])


@pytest.mark.parametrize("style", ["explicit_close", "with_block"])
def test_open_file_identical_bytes_untouched_and_second_close_is_noop(
    tmp_path, style
):
    """R3: open_file(..., "wb", atomic=True, skip_unchanged=True) writing the same
    bytes leaves the target untouched; a second close() does nothing."""
    target = tmp_path / "data.bin"
    _prepare(target, b"data")
    before = _state(target)
    entries = _entries(tmp_path)

    if style == "explicit_close":
        f = click.open_file(str(target), "wb", atomic=True, skip_unchanged=True)
        f.write(b"data")
        f.close()
    else:
        with click.open_file(
            str(target), "wb", atomic=True, skip_unchanged=True
        ) as f:
            f.write(b"data")

    _assert_untouched(target, before, entries)
    f.close()
    _assert_untouched(target, before, entries)


@pytest.mark.parametrize(
    ("encoding", "keep", "expected"),
    [("latin-1", True, b"caf\xe9"), ("utf-8", False, b"caf\xc3\xa9")],
    ids=["latin-1", "utf-8"],
)
def test_text_mode_compares_encoded_bytes(tmp_path, encoding, keep, expected):
    """R4: text-mode comparison uses the bytes produced after encoding, not the
    decoded strings."""
    target = tmp_path / "word.txt"
    _prepare(target, b"caf\xe9")
    before = _state(target)
    entries = _entries(tmp_path)

    f = click.open_file(
        str(target), "w", encoding=encoding, atomic=True, skip_unchanged=True
    )
    f.write("café")
    f.close()

    if keep:
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, expected, before["perms"], entries)


@pytest.mark.parametrize("existing", [b"", b"not empty\n"], ids=["empty", "non-empty"])
def test_close_without_writing(tmp_path, existing):
    """R5: closing without writing keeps a 0-byte target untouched and replaces a
    non-empty target with an empty file."""
    target = tmp_path / "out.txt"
    _prepare(target, existing)
    before = _state(target)
    entries = _entries(tmp_path)

    f = click.open_file(str(target), "w", atomic=True, skip_unchanged=True)
    f.close()

    if existing == b"":
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, b"", before["perms"], entries)


@pytest.mark.parametrize(
    ("at_open", "before_close", "keep"),
    [(b"old", b"new", True), (b"new", b"other", False)],
    ids=["changed-to-match", "changed-to-differ"],
)
def test_comparison_uses_target_content_at_close_time(
    tmp_path, at_open, before_close, keep
):
    """R6: the written bytes are compared with what the target contains when the
    atomic file is closed, not when it was opened."""
    target = tmp_path / "data.bin"
    _prepare(target, at_open)
    entries = _entries(tmp_path)

    f = click.open_file(str(target), "wb", atomic=True, skip_unchanged=True)
    try:
        f.write(b"new")
        # Rewrite the target in place (same inode) before the atomic file closes.
        with open(target, "r+b") as g:
            g.write(before_close)
            g.truncate()
        os.utime(target, ns=(PAST_NS, PAST_NS))
        before = _state(target)
    finally:
        f.close()

    if keep:
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, b"new", before["perms"], entries)


def test_skip_unchanged_attribute_on_file_type():
    """R7: the value is stored on the File type and defaults to False."""
    assert click.File().skip_unchanged is False
    assert click.File("w", atomic=True).skip_unchanged is False
    assert click.File("w", atomic=True, skip_unchanged=True).skip_unchanged is True


@pytest.mark.parametrize("surface", ["file_param", "open_file"])
def test_false_or_omitted_still_replaces_identical_content(runner, tmp_path, surface):
    """R7: with skip_unchanged=False or omitted, identical content still replaces
    the target (a past mtime is not preserved)."""
    target = tmp_path / "out.txt"

    for kwargs in ({"skip_unchanged": False}, {}):
        _prepare(target, b"same")
        perms = _state(target)["perms"]

        if surface == "file_param":

            @click.command()
            @click.argument("output", type=click.File("w", atomic=True, **kwargs))
            def cli(output):
                output.write("same")

            result = runner.invoke(cli, [str(target)])
            assert result.exception is None
            assert result.exit_code == 0
        else:
            f = click.open_file(str(target), "w", atomic=True, **kwargs)
            f.write("same")
            f.close()

        _assert_replaced(target, b"same", perms, ["out.txt"])


@pytest.mark.parametrize(
    ("mode", "kwargs"),
    [
        ("w", {}),
        ("w", {"lazy": True}),
        ("w", {"lazy": False}),
        ("wb", {}),
        ("r", {}),
        ("r", {"lazy": True}),
        ("w", {"atomic": False}),
        ("a", {"atomic": False, "lazy": False}),
    ],
    ids=[
        "w-default",
        "w-lazy",
        "w-eager",
        "wb-default",
        "r-default",
        "r-lazy",
        "w-atomic-false",
        "a-atomic-false-eager",
    ],
)
def test_file_type_rejects_skip_unchanged_without_atomic(mode, kwargs):
    """R8: click.File(..., skip_unchanged=True) without atomic=True raises the
    quoted ValueError at construction."""
    with pytest.raises(ValueError) as excinfo:
        click.File(mode, skip_unchanged=True, **kwargs)
    assert str(excinfo.value) == MESSAGE


@pytest.mark.parametrize(
    ("kind", "lazy"),
    [
        ("existing", False),
        ("existing", True),
        ("missing", False),
        ("missing", True),
        ("dash", False),
        ("dash", True),
    ],
    ids=[
        "existing-eager",
        "existing-lazy",
        "missing-eager",
        "missing-lazy",
        "dash-eager",
        "dash-lazy",
    ],
)
def test_open_file_rejects_skip_unchanged_without_atomic(
    tmp_path, monkeypatch, kind, lazy
):
    """R8: open_file(..., skip_unchanged=True) without atomic raises the quoted
    ValueError before any file is opened, created or truncated."""
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "existing.txt"
    before = None

    if kind == "existing":
        _prepare(target, b"keep me")
        before = _state(target)
        filename = str(target)
    elif kind == "missing":
        filename = str(tmp_path / "missing.txt")
    else:
        filename = "-"

    entries = _entries(tmp_path)

    with pytest.raises(ValueError) as excinfo:
        click.open_file(filename, "w", lazy=lazy, skip_unchanged=True)

    assert str(excinfo.value) == MESSAGE
    assert _entries(tmp_path) == entries

    if before is not None:
        assert _state(target) == before


def test_lazy_param_not_written_leaves_target_untouched(runner, tmp_path):
    """R9: a lazy (default) File("w", atomic=True, skip_unchanged=True) param that
    is never written leaves a non-empty target untouched."""
    target = tmp_path / "out.txt"
    _prepare(target, b"existing content\n")
    before = _state(target)
    entries = _entries(tmp_path)

    @click.command()
    @click.argument(
        "output", type=click.File("w", atomic=True, skip_unchanged=True)
    )
    def cli(output):
        pass

    result = runner.invoke(cli, [str(target)])
    assert result.exception is None
    assert result.exit_code == 0
    _assert_untouched(target, before, entries)


@pytest.mark.parametrize(
    ("payload", "keep"),
    [("VERSION = 1", True), ("VERSION = 2", False)],
    ids=["identical", "different"],
)
def test_lazy_open_file_carries_skip_unchanged(tmp_path, payload, keep):
    """R9: open_file(lazy=True, atomic=True, skip_unchanged=True) creates no temp
    file before the first write, then keeps identical / replaces different."""
    target = tmp_path / "version.py"
    _prepare(target, b"VERSION = 1")
    before = _state(target)
    entries = _entries(tmp_path)

    f = click.open_file(
        str(target), "w", lazy=True, atomic=True, skip_unchanged=True
    )
    assert _entries(tmp_path) == entries
    f.write(payload)
    f.close()

    if keep:
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, payload.encode("ascii"), before["perms"], entries)


@pytest.mark.parametrize("case", ["identical", "nothing"])
def test_non_lazy_param(runner, tmp_path, case):
    """R9: File("w", lazy=False, atomic=True, skip_unchanged=True) keeps the target
    for identical content and replaces a non-empty target with an empty file when
    nothing is written."""
    target = tmp_path / "out.txt"
    _prepare(target, b"VERSION = 1")
    before = _state(target)
    entries = _entries(tmp_path)

    @click.command()
    @click.argument(
        "output",
        type=click.File("w", lazy=False, atomic=True, skip_unchanged=True),
    )
    def cli(output):
        if case == "identical":
            output.write("VERSION = 1")

    result = runner.invoke(cli, [str(target)])
    assert result.exception is None
    assert result.exit_code == 0

    if case == "identical":
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, b"", before["perms"], entries)


def test_dash_param_writes_to_stdout(runner, tmp_path, monkeypatch):
    """R10: a File("w", atomic=True, skip_unchanged=True) param given '-' writes to
    stdout and creates no file in the current directory."""
    monkeypatch.chdir(tmp_path)

    @click.command()
    @click.argument(
        "output", type=click.File("w", atomic=True, skip_unchanged=True)
    )
    def cli(output):
        output.write("VERSION = 1\n")

    result = runner.invoke(cli, ["-"])
    assert result.exception is None
    assert result.exit_code == 0
    assert result.output == "VERSION = 1\n"
    assert _entries(tmp_path) == []


def test_open_file_dash_writes_to_stdout_and_keeps_it_open(
    runner, tmp_path, monkeypatch
):
    """R10: open_file('-', 'w', atomic=True, skip_unchanged=True) writes to stdout
    and does not close it, so a later click.echo still prints."""
    monkeypatch.chdir(tmp_path)

    @click.command()
    def cli():
        with click.open_file("-", "w", atomic=True, skip_unchanged=True) as f:
            f.write("x\n")
        click.echo("after")

    result = runner.invoke(cli, [])
    assert result.exception is None
    assert result.exit_code == 0
    assert "x\n" in result.output
    assert "after\n" in result.output
    assert _entries(tmp_path) == []


def test_to_info_dict_does_not_report_skip_unchanged():
    """R11: File.to_info_dict() and the Command.to_info_dict type entry are the
    same as without skip_unchanged."""
    expected = {"param_type": "File", "name": "filename", "mode": "w", "encoding": None}
    assert click.File("w", atomic=True, skip_unchanged=True).to_info_dict() == expected

    @click.command()
    @click.option(
        "--output", type=click.File("w", atomic=True, skip_unchanged=True)
    )
    def with_flag(output):
        pass

    @click.command()
    @click.option("--output", type=click.File("w", atomic=True))
    def without_flag(output):
        pass

    def type_info(cmd):
        params = cmd.to_info_dict(click.Context(cmd))["params"]
        return next(p["type"] for p in params if p["name"] == "output")

    assert type_info(with_flag) == expected
    assert type_info(with_flag) == type_info(without_flag)


@pytest.mark.parametrize("case", ["identical", "different", "dash"])
def test_envvar_value_behaves_like_command_line(runner, tmp_path, monkeypatch, case):
    """R12: a path or '-' from the GEN_OUTPUT envvar behaves like the same value
    on the command line (keep / replace / stdout)."""
    monkeypatch.chdir(tmp_path)
    written = "VERSION = 1\n".replace("\n", os.linesep).encode("ascii")

    @click.command()
    @click.option(
        "--output",
        envvar="GEN_OUTPUT",
        type=click.File("w", atomic=True, skip_unchanged=True),
    )
    def cli(output):
        output.write("VERSION = 1\n")

    if case == "dash":
        result = runner.invoke(cli, [], env={"GEN_OUTPUT": "-"})
        assert result.exception is None
        assert result.exit_code == 0
        assert result.output == "VERSION = 1\n"
        assert _entries(tmp_path) == []
        return

    target = tmp_path / "version.py"
    _prepare(target, written if case == "identical" else b"VERSION = 0\n")
    before = _state(target)
    entries = _entries(tmp_path)

    result = runner.invoke(cli, [], env={"GEN_OUTPUT": str(target)})
    assert result.exception is None
    assert result.exit_code == 0

    if case == "identical":
        assert result.output == ""
        _assert_untouched(target, before, entries)
    else:
        _assert_replaced(target, written, before["perms"], entries)


def test_example_open_file_kept_or_written(runner, tmp_path):
    """R1, R2, R3: Example 1 - repeated open_file writes keep identical content and
    write new or different content, leaving only the target in the folder."""
    folder = str(tmp_path)

    @click.command()
    @click.argument("contents", nargs=-1)
    def cli(contents):
        target = os.path.join(folder, "config.h")

        for content in contents:
            if os.path.exists(target):
                os.utime(target, (PAST_SECONDS, PAST_SECONDS))

            with click.open_file(target, "w", atomic=True, skip_unchanged=True) as f:
                f.write(content)

            kept = os.stat(target).st_mtime == PAST_SECONDS
            click.echo(f"{content}: {'kept' if kept else 'written'}")

        click.echo(sorted(os.listdir(folder)))

    result = runner.invoke(cli, ["a", "a", "b", "b"])
    assert result.exception is None
    assert result.exit_code == 0
    assert result.output == (
        "a: written\na: kept\nb: written\nb: kept\n['config.h']\n"
    )
