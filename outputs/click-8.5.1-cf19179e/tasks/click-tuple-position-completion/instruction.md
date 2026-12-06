# Opt-in per-position shell completion for tuple-typed parameters: `Tuple(complete_items=True)` and `Context.partial_values`

## Background

CLI authors often declare a parameter that takes several values of different kinds, for example an option whose first value is one of a fixed set of names and whose second value is a path. Today such tuple-typed parameters offer no shell completions at all, and a custom completion function cannot learn which of the values the user is typing or what was typed before it, because a half-typed multi-value parameter is dropped by the tolerant parsing used during completion. This feature adds an opt-in switch to the tuple type, `complete_items=True`, that makes it complete each position with the completions of that position's own element type; tuple types that do not set the switch keep returning no completions, exactly as today. To make the position known, shell completion records the raw values already typed for the current occurrence of the parameter on the context, in a new `partial_values` attribute that is an empty tuple outside completion. Custom completion callbacks keep precedence and can read the same attribute, for example to suggest a second value that depends on the first.

## Requirements

- **R1.** Convention for all requirements: "completing args=A, incomplete=I" means asking Click for completions with the list of complete words A (program name excluded) and the word under the cursor I, for example `click.shell_completion.ShellComplete(cli, {}, "cli", "_CLI_COMPLETE").get_completions(A, I)`; "words" are the `value` attributes of the returned items, in order; "ctx" is the context object handed to the completion function (the context of the innermost command); `PAIR` is shorthand for a freshly created `click.Tuple([click.Choice(["a", "b"]), click.Choice(["x", "y"])], complete_items=True)`. GIVEN `cli = click.Command("cli", params=[click.Option(["--pair"], type=PAIR)])` WHEN completing args=["--pair"], incomplete="" THEN the words are ["a", "b"]; WHEN completing args=["--pair", "a"], incomplete="" THEN the words are ["x", "y"]; WHEN completing args=["--pair", "a"], incomplete="y" THEN the words are ["y"]; WHEN completing args=["--pair", "a", "x"], incomplete="" THEN the result is [] (the option is complete and is no longer the completion target, as before).
- **R2.** GIVEN `t = click.Tuple([click.Choice(["a", "b"]), click.Choice(["x", "y"])], complete_items=True)` (so `t.complete_items is True`), `param = click.Option(["--pair"], type=t)` and `ctx = click.Context(click.Command("cli"))` WHEN `t.shell_complete(ctx, param, incomplete)` is called directly THEN, with `i = len(ctx.partial_values)`, it returns exactly what `t.types[i].shell_complete(ctx, param, incomplete)` returns, passing the same ctx, the same param and the same incomplete through to the element type: with `ctx.partial_values == ()` and incomplete "" the words are ["a", "b"]; after `ctx.partial_values = ("a",)` and incomplete "x" the words are ["x"]. Element types that provide no completions (for example `str` or `int`) give []. If `i >= len(t.types)` (for example `ctx.partial_values = ("a", "x")` or `("a", "x", "q")`) the method returns [] and raises nothing.
- **R3.** GIVEN a context on which no multi-value parameter is being completed WHEN `ctx.partial_values` is read THEN it is the empty tuple `()`. Outside completion this holds for any `click.Context`: constructed directly (`click.Context(click.Command("cli"))`), returned by `Command.make_context`, or received by a command callback during a normal invocation; for example a command decorated with `@click.option("--pair", nargs=2)` and `@click.pass_context` whose body is `click.echo(repr(ctx.partial_values))`, invoked through `CliRunner` with ["--pair", "a", "b"], prints exactly `()` followed by a newline and exits with code 0. During completion it holds when the target is an argument with nargs=1 (for `params=[click.Argument(["x"]), click.Argument(["y"], shell_complete=cb)]`, where `cb` is a custom completion callback, completing args=["v"], incomplete="" calls `cb` with `ctx.partial_values == ()`), an argument with nargs=-1 however many values were already typed (for `click.Argument(["files"], nargs=-1, shell_complete=cb)`, completing args=["f1", "f2"], incomplete="" calls `cb` with `ctx.partial_values == ()`), or the command itself (option names or subcommand names, for example incomplete="--"; observable through a `click.Command` subclass that overrides `shell_complete(ctx, incomplete)`). The attribute is an ordinary writable instance attribute (`ctx.partial_values = ("a",)` works and is read back unchanged) and is per context: a child context created with `parent=ctx` starts with `()` whatever the parent holds.
- **R4.** GIVEN a tuple type that did not opt in, i.e. `click.Tuple([click.Choice(["a", "b"]), click.Choice(["x", "y"])])`, the same call with `complete_items=False`, or the tuple literal `type=(click.Choice(["a", "b"]), click.Choice(["x", "y"]))`, used as the type of `click.Option(["--pair"], ...)` on a command WHEN completing args=["--pair"], incomplete="" or args=["--pair", "a"], incomplete="" THEN the result is [] exactly as before this feature. The type's `complete_items` attribute is `False` (also for tuple types that Click creates from a tuple literal or infers from a default value), and calling its `shell_complete(ctx, param, "")` directly returns [] whatever `ctx.partial_values` holds. The switch affects completion only; conversion, `name`, `arity` and `to_info_dict()` are identical with and without it: `click.Tuple([str, int], complete_items=True).to_info_dict() == click.Tuple([str, int]).to_info_dict()` (no new key), and a command decorated with `@click.option("--pair", type=click.Tuple([str, int], complete_items=True))` whose body is `click.echo(pair)`, invoked through `CliRunner` with ["--pair", "a", "1"], prints exactly `('a', 1)` followed by a newline and exits with code 0.
- **R5.** GIVEN an option that takes values and is the completion target (one of its names is among the complete args and fewer than `nargs` values follow it) WHEN its completions are requested THEN, before any completion function is called, `ctx.partial_values` is set to a tuple of the complete args that follow the last occurrence of the option's name, in order, as raw strings that are neither converted nor validated. With the `--pair` option of R1: completing args=["--pair"] gives `()`; completing args=["--pair", "zzz"], incomplete="" gives `("zzz",)` and the words are ["x", "y"] although "zzz" is not a valid first choice. For an option with nargs=1 the value is always `()`. The recording does not depend on the option's type or on the `complete_items` switch: for `click.Option(["-c"], type=click.Choice(["a", "b"]), nargs=2)`, completing args=["-c", "a"], incomplete="" still returns the words ["a", "b"] exactly as before this feature, while `ctx.partial_values == ("a",)` during that completion.
- **R6.** GIVEN `click.Option(["--pair"], multiple=True, type=PAIR)` (PAIR as defined in R1) WHEN completing args=["--pair", "a", "x", "--pair"], incomplete="" THEN `ctx.partial_values == ()` and the words are ["a", "b"]; WHEN completing args=["--pair", "a", "x", "--pair", "b"], incomplete="" THEN `ctx.partial_values == ("b",)` and the words are ["x", "y"]. Every occurrence of the option starts again at position 0; values of earlier, already complete occurrences are never part of `partial_values`.
- **R7.** GIVEN the `--pair` option of R1 WHEN completing args=[], incomplete="--pair=a" THEN the option name is treated as the last complete word, `ctx.partial_values == ()`, the first element type receives the incomplete value "a", and the words are ["a"]; WHEN completing args=["--pair"], incomplete="=" THEN the words are ["a", "b"]. GIVEN the multiple=True option of R6 WHEN completing args=["--pair", "a", "x"], incomplete="--pair=b" THEN `ctx.partial_values == ()` and the words are ["b"].
- **R8.** GIVEN `cli = click.Command("cli", params=[click.Argument(["name"]), click.Argument(["pair"], type=PAIR)])` (PAIR as defined in R1) WHEN an argument with nargs > 1 is the completion target THEN `ctx.partial_values` is the tuple of raw positional tokens already typed for that argument: the positional tokens of the command's complete args, after every argument declared before the target has removed its own `nargs` tokens from the front. Completing args=["n"], incomplete="" gives `ctx.partial_values == ()` and the words ["a", "b"]; completing args=["n", "a"], incomplete="" gives `ctx.partial_values == ("a",)` and the words ["x", "y"]; completing args=["n", "a", "x"], incomplete="" gives [] (the argument is complete); completing args=[], incomplete="" gives [] (the target is `name`, which has no completions).
- **R9.** GIVEN `cli = click.Command("cli", params=[click.Option(["-z", "--zone"]), click.Option(["--verbose"], is_flag=True), click.Option(["--size"], nargs=2), click.Argument(["pair"], type=PAIR)])` (PAIR as defined in R1) WHEN the `pair` argument is the completion target THEN only positional tokens count, classified left to right like normal parsing does: the first `--` token is dropped and every token after it is positional even if it starts with `-`; before `--`, the name of a flag option is skipped, the name of a value-taking option is skipped together with the `nargs` tokens after it, and a single `--name=value` token of an option with nargs=1 is skipped; every other token is positional. With incomplete="", each of these complete-arg lists gives `ctx.partial_values == ("a",)` and the words ["x", "y"]: ["a", "-z", "1"], ["-z", "1", "a"], ["--verbose", "a"], ["a", "--verbose"], ["--size", "1", "2", "a"], ["--zone=1", "a"], ["--", "a"], ["a", "--"]. args=["--", "-a"] gives `ctx.partial_values == ("-a",)` and the words ["x", "y"]. args=["-z", "1"] gives `ctx.partial_values == ()` and the words ["a", "b"].
- **R10.** GIVEN `cli = click.Group("cli", params=[click.Option(["--region"])], commands=[click.Command("book", params=[click.Argument(["route"], type=PAIR)])])` (PAIR as defined in R1) WHEN completing args=["--region", "eu", "book", "a"], incomplete="" THEN only the tokens that belong to the `book` subcommand are counted (tokens consumed by parent groups, i.e. their options, option values and the subcommand name, are not): `ctx.partial_values == ("a",)` on the `book` context, the words are ["x", "y"], and the parent group's context keeps `ctx.parent.partial_values == ()`. WHEN completing args=["--region", "eu", "book"], incomplete="" THEN `ctx.partial_values == ()` and the words are ["a", "b"].
- **R11.** GIVEN a parameter with nargs > 1 that was created with a custom `shell_complete=` callback, whatever its type (including a Tuple with `complete_items=True`) WHEN its completions are requested THEN the callback's result is used as before (the Tuple element types are not consulted) and `ctx.partial_values` is already populated when the callback runs. Let `cb` be a user-written completion callback that takes `(ctx, param, incomplete)` and returns the one-element list `[",".join(ctx.partial_values) + "|" + incomplete]`. For `click.Option(["--route"], nargs=2, shell_complete=cb)`, completing args=["--route"], incomplete="p" gives the words ["|p"] and completing args=["--route", "rome"], incomplete="m" gives ["rome|m"]; for `click.Argument(["pts"], nargs=3, shell_complete=cb)`, completing args=["1", "2"], incomplete="" gives ["1,2|"]; for `click.Option(["--pair"], type=PAIR, shell_complete=cb)` (PAIR as defined in R1), completing args=["--pair", "a"], incomplete="" gives ["a|"].
- **R12.** GIVEN a command named `cli` with `click.Option(["--job"], type=click.Tuple([click.Choice(["build", "test"]), click.Path()], complete_items=True))` WHEN completing args=["--job", "build"], incomplete="sr" THEN the result is exactly one item with `value == "sr"` and `type == "file"`, i.e. the element type keeps its own marker behaviour; with `click.Path(file_okay=False)` as the second element the item's type is "dir", and with `click.File()` it is "file". Completing args=["--job"], incomplete="" returns the two items "build" and "test" with `type == "plain"`. Through the bash completion protocol (invoking the command via `CliRunner` with env `_CLI_COMPLETE=bash_complete`, `COMP_WORDS="cli --job build sr"`, `COMP_CWORD="3"`) the output is exactly `file,sr` followed by a newline, with exit code 0.

## Public interface

- `Tuple(types: Sequence[type | click.ParamType], complete_items: bool = False)`: Existing tuple parameter type (importable as `click.Tuple` and `click.types.Tuple`). Its constructor gains a second, positional-or-keyword parameter `complete_items`, default `False`. This is the opt-in switch for per-position completion. Tuple types that Click creates itself (from a Python tuple literal passed as `type=`, or inferred from a default value) are created without it. The switch has no effect on conversion, `name`, `arity` or `to_info_dict()`.
- `Tuple.complete_items: bool  # instance attribute, default False`: New plain writable instance attribute holding the value passed to the constructor, unchanged. It is read each time `Tuple.shell_complete` is called, so setting it to `True` on an existing instance (for example `param.type.complete_items = True` on a parameter declared with a tuple literal) also switches item completion on. It is not included in `to_info_dict()`.
- `Tuple.shell_complete(self, ctx: click.Context, param: click.Parameter, incomplete: str) -> list[click.shell_completion.CompletionItem]`: New method override on the tuple type. When `self.complete_items` is false it returns `[]` (the behaviour before this feature). When it is true it delegates to the element type at position `len(ctx.partial_values)`, i.e. returns `self.types[len(ctx.partial_values)].shell_complete(ctx, param, incomplete)`, and returns `[]` when that position is not smaller than `len(self.types)`.
- `Context.partial_values: tuple[str, ...]  # instance attribute, default ()`: New attribute on every `click.Context` (importable as `click.Context` and `click.core.Context`). During shell completion it holds the raw strings already typed for the current occurrence of the multi-value parameter being completed (an option awaiting values, or an argument with nargs > 1); it is set on the context passed to the completion function before that function is called, whatever the parameter's type and whether or not a Tuple type opted in with `complete_items`. It is `()` by default, outside completion, on parent contexts, and when the completion target is a command, an nargs=1 argument or an nargs=-1 argument. It is a plain writable attribute: not a constructor argument or context setting, not inherited from the parent context, and not included in `to_info_dict()`.

## Examples

### Example 1: Second value of an opted-in tuple option completes from the second element type

```python
import click


@click.command()
@click.option(
    "--pair",
    type=click.Tuple(
        [click.Choice(["a", "b"]), click.Choice(["x", "y"])],
        complete_items=True,
    ),
)
def cli(pair):
    click.echo(pair)

```

Running `click.testing.CliRunner().invoke(cli, [], env={"COMP_CWORD": "3", "COMP_WORDS": "cli --pair a", "_CLI_COMPLETE": "bash_complete"})` gives this `result.output` (the text ends with a newline):

```text
plain,x
plain,y
```

The exit code is 0.

### Example 2: Opted-in tuple argument with an interspersed flag: the Path slot returns a file marker

```python
import click


@click.command()
@click.option("-v", "--verbose", is_flag=True)
@click.argument(
    "job",
    type=click.Tuple(
        [click.Choice(["build", "test"]), click.Path()],
        complete_items=True,
    ),
)
def cli(verbose, job):
    click.echo(job)

```

Running `click.testing.CliRunner().invoke(cli, [], env={"COMP_CWORD": "3", "COMP_WORDS": "cli build -v sr", "_CLI_COMPLETE": "bash_complete"})` gives this `result.output` (the text ends with a newline):

```text
file,sr
```

The exit code is 0.

### Example 3: Custom callback in a subcommand completes the second value from the first via ctx.partial_values

```python
import click

ROUTES = {"paris": ["lyon", "nice"], "rome": ["milan", "turin"]}


def complete_route(ctx, param, incomplete):
    if not ctx.partial_values:
        names = list(ROUTES)
    else:
        names = ROUTES.get(ctx.partial_values[0], [])
    return [name for name in names if name.startswith(incomplete)]


@click.group()
@click.option("--region")
def cli(region):
    pass


@cli.command()
@click.argument("route", nargs=2, shell_complete=complete_route)
def book(route):
    click.echo(route)

```

Running `click.testing.CliRunner().invoke(cli, [], env={"COMP_CWORD": "5", "COMP_WORDS": "cli --region eu book rome", "_CLI_COMPLETE": "bash_complete"})` gives this `result.output` (the text ends with a newline):

```text
plain,milan
plain,turin
```

The exit code is 0.

### Example 4: A new occurrence of a multiple opted-in tuple option written as --pair=<incomplete> restarts at position 0

```python
import click


@click.command()
@click.option(
    "--pair",
    multiple=True,
    type=click.Tuple(
        [click.Choice(["a", "b"]), click.Choice(["x", "y"])],
        complete_items=True,
    ),
)
def cli(pair):
    click.echo(pair)

```

Running `click.testing.CliRunner().invoke(cli, [], env={"COMP_CWORD": "4", "COMP_WORDS": "cli --pair a x --pair=b", "_CLI_COMPLETE": "bash_complete"})` gives this `result.output` (the text ends with a newline):

```text
plain,b
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Turning item completion on by default, or automatically for tuple literals (`type=(A, B)`) and tuple types inferred from defaults, and any other way to switch it on (context setting, command or parameter argument, environment variable). Only a Tuple whose `complete_items` is true completes its items; every other tuple type keeps returning no completions.
- Changing which object is chosen as the completion target. The existing decisions stay as they are, including their limits: a `--opt=value` token among the complete args is still not recognised as an option awaiting more values, and a typed value that starts with an option prefix character still stops an option from being recognised as awaiting values.
- Changing what tolerant (resilient) parsing stores: a partially typed multi-value parameter keeps its current `ctx.params` value (`None`, or only the complete occurrences for a multiple option); the typed values are exposed only through `ctx.partial_values`.
- Exact positional counting for an nargs > 1 argument when the complete args contain grouped short options (`-vz`), a short option with an attached value (`-z1`), a `--name=value` token for an option with nargs > 1, option-like tokens that match no option, options whose value may be omitted (`is_flag=False` with `flag_value`, or `prompt_required=False`), a `token_normalize_func`, or when the command disables interspersed arguments (including subcommands of chain groups). These cases are unspecified and not tested.
- Partial values for variadic (nargs=-1) arguments: they stay `()`; their typed values are already available in `ctx.params`.
- Position-aware completion for multi-value parameters that do not use an opted-in Tuple type (for example `Choice` with nargs=2 keeps returning the same list at every position), and nested tuple types.
- A constructor argument, context setting or `to_info_dict()` entry for `partial_values`, and a `to_info_dict()` entry or custom `repr` for `complete_items`; `Context.to_info_dict()` and `Tuple.to_info_dict()` are unchanged.
- Changes to the generated shell scripts or to the completion output format of any shell.
- Documentation and changelog entries (welcome, but not checked).
