# Add `skip_unchanged` to atomic file writes so that writing identical content leaves the target file untouched

## Background

Code generators and build helpers written with click often use atomic file output so that readers never see a half-written file. Today an atomic write always replaces the target when the file is closed, even when the newly written bytes are exactly what the file already contained, so the file gets a fresh modification time and downstream tools (make, ninja, file watchers) rebuild for nothing. There is no way to ask click to leave the file alone in that case. This task adds an opt-in keyword argument `skip_unchanged` to `click.File` and `click.open_file`: when it is set together with `atomic=True`, closing the file compares the newly written bytes with the bytes of the existing target and, if they are identical, discards the temporary file and does not replace the target. In every other case, and whenever the switch is not set, atomic writes behave exactly as they do now.

## Requirements

- **R1.** GIVEN a command with a parameter of type `click.File("w", atomic=True, skip_unchanged=True)` (or mode `"wb"`) and an existing regular file whose bytes are exactly the bytes the command writes to that parameter, WHEN the command is invoked with that path and finishes, THEN the exit code is 0, nothing is printed, and the target is "left untouched", which in this spec means all of: `os.stat(path).st_ino` is the same as before, `os.stat(path).st_mtime_ns` is the same as before (for example a modification time set to a past date with `os.utime` is still reported), the file's bytes and permission bits are unchanged, and the target's directory contains exactly the same entries as before (the temporary file has been removed). The comparison and the decision happen when the file is closed at context teardown; while the command body is still running the target is not modified, as with atomic writes today.
- **R2.** GIVEN the same `atomic=True, skip_unchanged=True` setup and a target path where either no file exists, or a regular file exists whose bytes differ in any way from the written bytes (including differing only in length, e.g. existing `b"abc"` vs written `b"abc\n"`), WHEN the file is closed, THEN the result is exactly that of an atomic write without `skip_unchanged`: the target contains exactly the written bytes, an existing file is replaced (a modification time previously set to a past date with `os.utime` is no longer reported), the permission bits of an existing file are kept, and no temporary file remains in the directory.
- **R3.** GIVEN an existing file containing `b"data"`, WHEN code runs `f = click.open_file(path, "wb", atomic=True, skip_unchanged=True); f.write(b"data"); f.close()`, or does the same write inside `with click.open_file(path, "wb", atomic=True, skip_unchanged=True) as f:`, THEN the target is left untouched as defined in R1, and calling `f.close()` a second time does nothing and raises nothing.
- **R4.** GIVEN a text-mode atomic file with `skip_unchanged=True`, WHEN it is closed, THEN the comparison is made between the raw bytes of the existing file and the raw bytes produced by the write after text encoding, never between decoded strings and never on metadata. Example: the target contains the 4 bytes `b"caf\xe9"`; `click.open_file(path, "w", encoding="latin-1", atomic=True, skip_unchanged=True)` followed by `write("café")` and `close()` leaves the target untouched, whereas the same call with `encoding="utf-8"` replaces the target, which then contains `b"caf\xc3\xa9"`.
- **R5.** GIVEN `f = click.open_file(path, "w", atomic=True, skip_unchanged=True)` that is closed without anything being written, WHEN the existing target is a 0-byte file THEN it is left untouched as defined in R1; WHEN the existing target is not empty THEN it is replaced by an empty file, exactly as an atomic write without `skip_unchanged` does.
- **R6.** GIVEN an atomic file opened with `skip_unchanged=True` (not lazy) while the target contains `b"old"`, and `b"new"` written to it, WHEN other code rewrites the target in place to `b"new"` before the atomic file is closed and then the atomic file is closed, THEN the target is left untouched, because the written bytes are compared with what the target contains at the moment of closing, not with what it contained when the file was opened. Conversely, if the target contained `b"new"` at open time and is changed to `b"other"` before closing, closing replaces it and it contains `b"new"`.
- **R7.** GIVEN `skip_unchanged` is omitted or `False` (`click.File("w", atomic=True)`, `click.open_file(path, "w", atomic=True)`), WHEN content byte-identical to the existing target is written and the file is closed, THEN the target is still replaced as before this feature: a modification time previously set to a past date with `os.utime` is not preserved. The value is stored on the type: `click.File().skip_unchanged is False`, `click.File("w", atomic=True).skip_unchanged is False` and `click.File("w", atomic=True, skip_unchanged=True).skip_unchanged is True`.
- **R8.** GIVEN `skip_unchanged=True` without `atomic=True`, WHEN `click.File(mode, skip_unchanged=True)` is constructed (any mode, any `lazy` value) THEN the constructor raises `ValueError` whose message is exactly `'skip_unchanged' requires 'atomic=True'.`; WHEN `click.open_file(filename, mode, skip_unchanged=True)` is called THEN it raises the same `ValueError` with the same message immediately, before any file is opened, created or truncated, for every filename including `"-"` and also when `lazy=True` (an existing file at `filename` keeps its content).
- **R9.** GIVEN lazily opened files, THEN `skip_unchanged` is carried through the lazy wrapper: (a) a parameter of type `click.File("w", atomic=True, skip_unchanged=True)` is lazy by default, so WHEN the command returns without writing to it, the target is never opened and a non-empty existing target is left untouched as defined in R1; (b) WHEN `f = click.open_file(path, "w", lazy=True, atomic=True, skip_unchanged=True)` is created, no temporary file exists in the directory until the first write, and after writing and `f.close()` the target is left untouched if the bytes are identical and replaced if they differ; (c) WHEN the parameter type is `click.File("w", lazy=False, atomic=True, skip_unchanged=True)` and the command writes identical content, the target is left untouched, and when the command writes nothing a non-empty existing target is replaced by an empty file.
- **R10.** GIVEN a parameter of type `click.File("w", atomic=True, skip_unchanged=True)`, WHEN the value is `-` and the command writes `"VERSION = 1\n"` to it, THEN both `atomic` and `skip_unchanged` are ignored, the text goes to standard output (`CliRunner().invoke(...).output == "VERSION = 1\n"`), the exit code is 0, no error is raised, and no file named `-` and no temporary file is created in the current directory. Likewise `with click.open_file("-", "w", atomic=True, skip_unchanged=True) as f: f.write("x\n")` writes `x` to standard output and does not close it, so a following `click.echo("after")` still prints `after`.
- **R11.** GIVEN `click.File("w", atomic=True, skip_unchanged=True)`, WHEN `to_info_dict()` is called on it, THEN the result is exactly `{"param_type": "File", "name": "filename", "mode": "w", "encoding": None}`: no `skip_unchanged` key is added (just as `lazy` and `atomic` are not reported), so the `type` entry in `Command.to_info_dict` output for a parameter using this type is the same as without the new argument.
- **R12.** GIVEN `@click.option("--output", envvar="GEN_OUTPUT", type=click.File("w", atomic=True, skip_unchanged=True))` on a command that writes fixed content to `output`, WHEN the command is invoked with no arguments and `GEN_OUTPUT` set to the path of an existing file, THEN the behaviour is the same as for a path given on the command line: the file is left untouched (R1) if its bytes equal the written content and is replaced (R2) otherwise; and WHEN `GEN_OUTPUT` is `-`, the content is written to standard output as in R10.

## Public interface

- `click.File(mode: str = "r", encoding: str | None = None, errors: str | None = "strict", lazy: bool | None = None, atomic: bool = False, skip_unchanged: bool = False)`: Existing parameter type, importable as `click.File` (also `click.types.File`). Gains the new keyword argument `skip_unchanged` (default `False`), placed after `atomic`; callers should pass it by keyword. With `atomic=True, skip_unchanged=True`, closing the file does not replace the target when the written bytes equal the target's current bytes. Raises `ValueError("'skip_unchanged' requires 'atomic=True'.")` at construction when `skip_unchanged=True` and `atomic` is not enabled.
- `skip_unchanged: bool`: New instance attribute on `click.File` holding the value passed to the constructor (`False` by default), alongside the existing `mode`, `encoding`, `errors`, `lazy` and `atomic` attributes.
- `click.open_file(filename: str | os.PathLike[str], mode: str = "r", encoding: str | None = None, errors: str | None = "strict", lazy: bool = False, atomic: bool = False, skip_unchanged: bool = False) -> IO[Any]`: Existing function, importable as `click.open_file` (also `click.utils.open_file`). Gains the new keyword argument `skip_unchanged` (default `False`), placed after `atomic`; callers should pass it by keyword. Same semantics as on `click.File`, also when combined with `lazy=True`. Raises `ValueError("'skip_unchanged' requires 'atomic=True'.")` immediately, before touching the filesystem, when `skip_unchanged=True` and `atomic` is not enabled.

## Examples

### Example 1: open_file: identical content keeps the file, new or different content writes it

```python
import os
import tempfile

import click


@click.command()
@click.argument("contents", nargs=-1)
def cli(contents):
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "config.h")

        for content in contents:
            if os.path.exists(target):
                os.utime(target, (1000000000, 1000000000))

            with click.open_file(target, "w", atomic=True, skip_unchanged=True) as f:
                f.write(content)

            kept = os.stat(target).st_mtime == 1000000000
            click.echo(f"{content}: {'kept' if kept else 'written'}")

        click.echo(sorted(os.listdir(folder)))

```

Running `click.testing.CliRunner().invoke(cli, ["a", "a", "b", "b"])` gives this `result.output` (the text ends with a newline):

```text
a: written
a: kept
b: written
b: kept
['config.h']
```

The exit code is 0.

### Example 2: click.File parameter (lazy by default): the target is only replaced when the generated content changed

```python
import os
import tempfile

import click


@click.command()
@click.argument("output", type=click.File("w", atomic=True, skip_unchanged=True))
@click.option("--value", default="1")
def generate(output, value):
    output.write(f"VERSION = {value}")


@click.command()
@click.argument("values", nargs=-1)
def cli(values):
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "version.py")

        with open(target, "w") as f:
            f.write("VERSION = 1")

        for value in values:
            os.utime(target, (1000000000, 1000000000))
            generate.main(
                [target, "--value", value],
                prog_name="generate",
                standalone_mode=False,
            )
            kept = os.stat(target).st_mtime == 1000000000

            with open(target) as f:
                click.echo(f"{f.read()} ({'kept' if kept else 'replaced'})")

        click.echo(sorted(os.listdir(folder)))

```

Running `click.testing.CliRunner().invoke(cli, ["1", "2", "2"])` gives this `result.output` (the text ends with a newline):

```text
VERSION = 1 (kept)
VERSION = 2 (replaced)
VERSION = 2 (kept)
['version.py']
```

The exit code is 0.

### Example 3: '-' from an environment variable still means stdout; atomic and skip_unchanged are ignored

```python
import click


@click.command()
@click.option(
    "--output",
    envvar="GEN_OUTPUT",
    type=click.File("w", atomic=True, skip_unchanged=True),
)
def cli(output):
    output.write("VERSION = 1\n")

```

Running `click.testing.CliRunner().invoke(cli, [], env={"GEN_OUTPUT": "-"})` gives this `result.output` (the text ends with a newline):

```text
VERSION = 1
```

The exit code is 0.

### Example 4: skip_unchanged without atomic=True is rejected with a ValueError

```python
import click


@click.command()
def cli():
    try:
        click.File("w", skip_unchanged=True)
    except ValueError as e:
        click.echo(f"File: {e}")

    try:
        click.open_file("-", "w", skip_unchanged=True)
    except ValueError as e:
        click.echo(f"open_file: {e}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
File: 'skip_unchanged' requires 'atomic=True'.
open_file: 'skip_unchanged' requires 'atomic=True'.
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Changing the default: atomic writes without `skip_unchanged=True` must keep replacing the target on every close, exactly as today.
- Any way to tell the caller whether the replacement was skipped (no return value, attribute, message or log output).
- Making `skip_unchanged` work for non-atomic writes; a plain `w` open truncates the file immediately, so the combination is an error instead.
- Comparing or preserving anything other than raw bytes: no normalisation of line endings, whitespace or encodings, and no comparison of permissions, ownership or timestamps.
- Targets that exist but are not regular files (directories, devices, FIFOs) or that cannot be read for comparison; their behaviour is not specified and should not be tested.
- Changes to other existing atomic-write behaviour: the mode checks (append, exclusive and read modes still raise the same `ValueError`s), temporary file naming and location, permission preservation, symlink resolution, and the fact that leaving a `with` block through an exception still closes and replaces the file.
- Adding `skip_unchanged`, `atomic` or `lazy` to `to_info_dict()` output, help output or shell completion.
- Support in `click.Path`, `click.edit` or any other API than `click.File` and `click.open_file`.
