# Add a `container=` keyword to multi-value parameters to collect values into a list, set or frozenset

## Background

Multi-value parameters (options with `multiple=True` and arguments with `nargs=-1`) always hand the command a tuple. Authors who want a list, or a set with duplicates removed, must write a callback for every such parameter. A set or frozenset default is also not understood today: its item type is not inferred and the help page shows its `repr`. This task adds an opt-in `container` keyword on parameters that picks the collection type (`tuple`, `list`, `set` or `frozenset`) the converted values are delivered in, whatever source they come from. When `container` is given, a set or frozenset default also drives item-type inference and is shown in help as a sorted comma-separated list. Parameters that do not pass `container` behave exactly as before.

## Requirements

- **R1.** GIVEN an option created with `multiple=True` and `container=C`, where C is one of the builtin classes `list`, `set`, `frozenset` or `tuple`, WHEN values are given on the command line, THEN the command function receives a value whose exact type is C (`type(value) is C`) holding the per-item converted values. `list` and `tuple` keep command-line order and keep duplicates: `--n 2 --n 1 --n 2` with `type=int, container=list` gives `[2, 1, 2]`; with `container=set` it gives `{1, 2}`. The same holds for the parameter's own `default` (e.g. `default=["b", "a", "b"], container=set` with no arguments gives `{"a", "b"}`). The parameter exposes the class as `param.container`. When `container` is omitted or `None`, `param.container is None` and the result is a tuple exactly as before.
- **R2.** GIVEN an argument created with `nargs=-1` and `container=C` (C in `list`, `set`, `frozenset`, `tuple`), WHEN the command is invoked with positional values, THEN the command receives them, converted per item, in a value of exact type C. Example: `click.argument("nums", nargs=-1, type=int, container=list)` invoked with `3 1 3` gives `[3, 1, 3]`; with `container=frozenset` it gives `frozenset({1, 3})`.
- **R3.** GIVEN a multi-value parameter with `container=C` and no value from any source (no default, or `default=None`), WHEN the command is invoked without that parameter, THEN the command receives the empty container `C()`: `[]` for `list`, `set()` for `set`, `frozenset()` for `frozenset`, `()` for `tuple`. Calling `param.type_cast_value(ctx, None)` directly also returns `C()`, and `param.type_cast_value(ctx, ["1", "2", "1"])` on a `type=int, container=set` option returns `{1, 2}`.
- **R4.** GIVEN a `set` or `frozenset` container, WHEN several given values become equal only after type conversion, THEN they collapse to one element: `multiple=True, type=click.Choice(["red", "green"], case_sensitive=False), container=set` with `--color RED --color red --color Green` gives `{"red", "green"}`. GIVEN `multiple=True` with `nargs=2` (or a tuple type such as `type=(str, int)`), THEN only the outer collection uses the container and each item stays a tuple: `--pair a 1 --pair a 1 --pair b 2` with `type=(str, int)` gives `{("a", 1), ("b", 2)}` for `container=set` and `[("a", 1), ("a", 1), ("b", 2)]` for `container=list`.
- **R5.** GIVEN `container` is passed when constructing an `Option` or `Argument` (directly or through the `@click.option` / `@click.argument` decorators), WHEN the value is not `None` and is not exactly one of the four builtin classes `tuple`, `list`, `set`, `frozenset` (for example `dict`, `collections.deque`, a subclass of `list`, the string `"list"`, or an instance such as `[]`), THEN construction raises `TypeError` with the exact message `'container' must be tuple, list, set, or frozenset.` WHEN the value is one of the four classes but the parameter is not multi-value (`multiple` is false and `nargs` is not `-1`, including a fixed `nargs=2` without `multiple`), THEN construction raises `TypeError` with the exact message `'container' is only valid with 'multiple=True' or 'nargs=-1'.` The first check takes precedence when both apply. `container=None` is accepted on every parameter.
- **R6.** GIVEN a non-flag option or an argument created with `container` set to any of the four classes, with `type` omitted and a `default` that is a `set` or `frozenset` instance, WHEN the parameter is constructed, THEN its item type is inferred from the elements: if every element has exactly the same class (`type(x)`, no subclass matching) and that class is `str`, `int`, `float` or `bool`, `param.type` is `click.STRING`, `click.INT`, `click.FLOAT` or `click.BOOL` respectively; in every other case (empty set, elements of different classes such as `{1, "a"}` or `{1, 2.5}`, tuples, any other class) `param.type` is `click.STRING`. So `click.Option(["--port"], multiple=True, container=set, default={80, 443})` has `type is click.INT`, yields `{80, 443}` when nothing is passed, `{22}` for `--port 22`, and `--port x` exits with code 2 and prints the line `Error: Invalid value for '--port': 'x' is not a valid integer.` An explicit `type` always wins, and flag options keep taking their type from `flag_value`. With a `list` or `tuple` container the order of items coming from a set default is unspecified. Without `container` nothing changes: `click.Option(["-a"], default={1, 2}).type is click.STRING` and `click.types.convert_type(None, {1, 2}) is click.STRING`.
- **R7.** GIVEN a multi-value parameter with `envvar` and `container=C`, WHEN the value comes from the environment variable, THEN it is split exactly as today (on whitespace by default), converted per item, and delivered as C. `click.option("--tag", "tags", multiple=True, envvar="TAGS", container=set)` with `TAGS="b a b"` gives `{"a", "b"}`; with `container=list` it gives `["b", "a", "b"]`. `click.argument("nums", nargs=-1, type=int, envvar="NUMS", container=list)` with `NUMS="3 1 3"` gives `[3, 1, 3]`. `click.option("--pair", "pairs", multiple=True, nargs=2, envvar="PAIRS", container=set)` with `PAIRS="a 1 a 1 b 2"` gives `{("a", "1"), ("b", "2")}`. Command-line values still take precedence over the environment variable.
- **R8.** GIVEN a multi-value option with `container=C` and a context `default_map` entry for it that is a list, tuple, set or frozenset, WHEN the option is not given on the command line or by environment variable, THEN the entry is converted per item and delivered as C: `click.option("--tag", "tags", multiple=True, container=set)` with `default_map={"tags": ["b", "a", "b"]}` gives `{"a", "b"}`, and with `container=list` gives `["b", "a", "b"]`. `ctx.get_parameter_source("tags")` is still `ParameterSource.DEFAULT_MAP`.
- **R9.** GIVEN a multi-value parameter with `required=True` and `container=C` for any of the four classes, WHEN no value is supplied by any source so the result would be the empty container, THEN it is treated as missing: `MissingParameter` is raised, the command exits with code 2 and prints the usual message, e.g. `Error: Missing option '--tag'.` for `click.option("--tag", "tags", multiple=True, required=True, container=list)` and `Error: Missing argument 'NAMES...'.` for `click.argument("names", nargs=-1, required=True, container=set)`. `param.value_is_missing(C())` returns `True` and returns `False` for a non-empty instance of C. When at least one value is supplied the command runs normally.
- **R10.** GIVEN an option created with `container` set to any of the four classes whose default value is a `set` or `frozenset`, WHEN the default is shown in help (`show_default=True` on the option, or `show_default=True` on the context), THEN it is rendered like a list default: the elements ordered with `sorted(default)` and joined as `", ".join(str(x) for x in ...)`; if the elements cannot be compared with each other (`sorted` raises `TypeError`) they are ordered with `sorted(default, key=str)` instead. So `default={8080, 443, 80}` shows `[default: 80, 443, 8080]`, `default=frozenset({"b", "a"})` shows `[default: a, b]`, and `opt.get_help_extra(ctx)["default"]` is that same string (`"80, 443, 8080"`). An empty set default shows no `default:` entry at all and `get_help_extra` has no `"default"` key. A string `show_default` is still shown verbatim in parentheses. Without `container` the rendering is unchanged, e.g. `default={"git"}, type=set, show_default=True` still shows `[default: {'git'}]`.
- **R11.** GIVEN a multi-value parameter with `container=C` and a `callback`, WHEN the parameter is processed (for any source, including when nothing is given), THEN the callback is called with the already-built value of exact type C (the empty `C()` when nothing is given), after duplicates were collapsed for set containers. Whatever the callback returns is passed to the command function and stored in `ctx.params` unchanged; it is not re-wrapped into C (a callback returning `sorted(value)` for a set container makes the command receive a list).
- **R12.** GIVEN a flag option that is also `multiple=True` with `container=C`, e.g. `click.option("-v", "levels", multiple=True, flag_value="v", container=C)` or `click.option("-f", multiple=True, is_flag=True, container=C)`, WHEN the flag is not passed and no default is declared, THEN the command receives the empty container `C()` (`[]` for `list`, `set()` for `set`) instead of `()`. WHEN the flag is passed twice (`-v -v`), THEN `container=list` gives `["v", "v"]` and `container=set` gives `{"v"}`; for the boolean flag `-f -f` gives `[True, True]` with `list` and `{True}` with `set`.

## Public interface

- `Parameter(param_decls=None, type=None, required=False, default=UNSET, callback=None, nargs=None, multiple=False, metavar=None, expose_value=True, is_eager=False, envvar=None, shell_complete=None, deprecated=False, help=None, container: type[tuple] | type[list] | type[set] | type[frozenset] | None = None)`: New keyword argument `container` on the parameter base class, importable as `click.Parameter` / `click.core.Parameter`. It must be passed by keyword. Because `click.Option`, `click.Argument`, `@click.option(...)` and `@click.argument(...)` forward extra keyword arguments to the base class, all four accept `container=` as well. `None` (the default) keeps today's tuple result and today's handling of set defaults. One of the builtin classes `tuple`, `list`, `set`, `frozenset` selects the collection the converted values are delivered in; it is only allowed when `multiple=True` or `nargs=-1`.
- `container: type[tuple] | type[list] | type[set] | type[frozenset] | None`: New instance attribute on every `click.Option` and `click.Argument`. Holds the class passed as `container=` at construction, or `None` when it was not passed.

## Examples

### Example 1: Frozenset container collapses duplicates after case-insensitive Choice conversion

```python
import click


@click.command()
@click.option(
    "--color",
    "colors",
    multiple=True,
    type=click.Choice(["red", "green"], case_sensitive=False),
    container=frozenset,
)
def cli(colors):
    click.echo(f"{type(colors).__name__} {sorted(colors)}")

```

Running `click.testing.CliRunner().invoke(cli, ["--color", "RED", "--color", "red", "--color", "Green"])` gives this `result.output` (the text ends with a newline):

```text
frozenset ['green', 'red']
```

The exit code is 0.

### Example 2: Set default infers INT and is shown sorted in help

```python
import click


@click.command(context_settings={"terminal_width": 80})
@click.option(
    "--port",
    "ports",
    multiple=True,
    container=set,
    default={8080, 443, 80},
    show_default=True,
    help="Ports to scan.",
)
def cli(ports):
    click.echo(sorted(ports))

```

Running `click.testing.CliRunner().invoke(cli, ["--help"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]

Options:
  --port INTEGER  Ports to scan.  [default: 80, 443, 8080]
  --help          Show this message and exit.
```

The exit code is 0.

### Example 3: Required option with a list container is missing when empty

```python
import click


@click.command()
@click.option("--tag", "tags", multiple=True, required=True, container=list)
def cli(tags):
    click.echo(repr(tags))

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Missing option '--tag'.
```

The exit code is 2.

### Example 4: Variadic argument from an environment variable arrives as a list in the callback

```python
import click


def describe(ctx, param, value):
    return f"{type(value).__name__} {value!r} sum={sum(value)}"


@click.command()
@click.argument(
    "nums",
    nargs=-1,
    type=int,
    envvar="NUMS",
    container=list,
    callback=describe,
)
def cli(nums):
    click.echo(nums)

```

Running `click.testing.CliRunner().invoke(cli, [], env={"NUMS": "3 1 3"})` gives this `result.output` (the text ends with a newline):

```text
list [3, 1, 3] sum=7
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Any change for parameters that do not pass `container`: set and frozenset defaults still infer STRING, still produce a tuple of strings, and still show their `repr` in help.
- Changing `to_info_dict()` output: no `container` key is added and the reported `default` is unchanged.
- Other collection types: `dict`, `collections.deque`, subclasses of the four builtins, or arbitrary callables are rejected, not supported.
- `container` on single-value parameters or on fixed `nargs` greater than 1 without `multiple=True`; the inner tuples of `multiple=True, nargs=2` are never converted to the container.
- Inferring a `click.Tuple` type from a set default whose elements are tuples; such a default falls back to STRING.
- A friendly error for converted items that are not hashable with a set or frozenset container; no specific behaviour is required.
- A deterministic item order when a set or frozenset default is delivered in a `list` or `tuple` container.
- Prompt support for multi-value options, shell completion changes, and a context-wide or command-wide default for `container`.
- Documentation and changelog updates.
