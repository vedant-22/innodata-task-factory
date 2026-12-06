# Let click.Choice take a callable that resolves its choices from the context, exposed through Choice.get_choices(ctx)

## Background

Command line tools often have an option whose valid values depend on another option, on an option of the parent command, or on state that is only known when the command runs. Today `click.Choice` needs the complete list of values when the command is declared (passing a function fails at construction), so such tools fall back to plain strings plus hand-written callbacks and lose the help metavar, the error text, the prompt hint and the shell completion that `Choice` provides. This task lets `Choice` accept a function instead of a list: the function receives the current context and returns the values that are valid right now. A new public method `Choice.get_choices(ctx)` returns the resolved values and is the one place every part of click reads them from, so validation, help, error messages, prompts, completion and introspection all show the same context-dependent set. A `Choice` built from a list, tuple, enum class or any other iterable behaves exactly as before.

## Requirements

- **R1.** GIVEN `choice = click.Choice(fn)` where `fn` is callable and not iterable (a function, lambda, bound method, `functools.partial`, or an instance with `__call__` and no `__iter__`), WHEN `choice.get_choices(ctx)` is called THEN `fn` is called exactly once with a single positional argument and the method returns `tuple(...)` of the iterable that `fn` returned, order preserved. That argument is `ctx` itself whenever a `click.Context` is passed (even if another context is active); when `ctx` is `None` or omitted it is `click.get_current_context(silent=True)`, i.e. the active context, or `None` when no context is active. `fn` is not called while the Choice is constructed, nothing is cached (every `get_choices` call calls `fn` again and may return a different tuple), and an exception raised by `fn` propagates unchanged.
- **R2.** GIVEN a `choices` argument that is iterable (a list, tuple, generator, or an `enum.Enum` subclass, which is callable but also iterable), WHEN `click.Choice(choices)` is constructed THEN it behaves exactly as before this feature: the object is never called, it is iterated once at construction into the tuple attribute `choices` (for an enum class `choice.choices == tuple(TheEnum)`), and `choice.get_choices(ctx) == choice.choices` for every `ctx` (a context, `None`, or omitted, with or without an active context). The callable behaviour is selected only when `callable(choices)` is true and `isinstance(choices, collections.abc.Iterable)` is false; an object that is both callable and iterable is iterated, not called.
- **R3.** GIVEN `class Fixed(click.Choice)` whose `get_choices(self, ctx=None)` returns `("x", "y")`, instantiated as `Fixed(["a"])`, WHEN click needs the values of that type THEN it obtains them only through `get_choices`: `convert("x", None, None)` returns `"x"`; `convert("a", None, None)` raises `click.BadParameter` whose `message` is `'a' is not one of 'x', 'y'.`; an option of that type shows the metavar `[x|y]` in help; `get_missing_message(param, ctx)` returns `Choose from:\n\tx,\n\ty`; `shell_complete(ctx, param, "")` returns completion items with the values `x` and `y`; `click.prompt("Pick", type=Fixed(["a"]))` shows the prompt `Pick (x, y): `; and `to_info_dict()["choices"] == ("x", "y")`.
- **R4.** GIVEN the kind/item command: `cli` has option `--kind` of type `click.Choice(["fruit", "veg"])` declared before option `--item` of type `click.Choice(fn)`, and `fn(ctx)` returns `["leek", "kale"]` when `ctx is not None and ctx.params.get("kind") == "veg"` and `["apple", "pear"]` in every other case, WHEN it is invoked with `--kind veg --item leek` THEN `--item` is checked against `get_choices(ctx)` for the command's context (in which `ctx.params["kind"] == "veg"`), is accepted, and the callback receives `item == "leek"`; `--kind fruit --item pear` is accepted and `--kind fruit --item leek` exits with code 2. For any `ctx`, a Choice built from a callable converts a value exactly as `click.Choice(choice.get_choices(ctx), case_sensitive=choice.case_sensitive)` would, so the usual normalisation applies to the resolved values and the converted value is the matching original object from the resolved tuple: with `fn` returning `["Leek", "Kale"]` and `case_sensitive=False`, `--item LEEK` gives the callback `"Leek"`, the help metavar is `[leek|kale]` and `--item x` fails with `'x' is not one of 'leek', 'kale'.`; with the context setting `token_normalize_func=str.lower` and `fn` returning `["Leek"]`, `--item LEEK` gives `"Leek"`; with `fn` returning the members of an enum, a member is selected by its name (for example `--item RED`) and the callback receives the enum member.
- **R5.** GIVEN the kind/item command (`fn` returns `["leek", "kale"]` only when `ctx.params.get("kind") == "veg"`, otherwise `["apple", "pear"]`), WHEN `--item` is validated THEN `fn` sees a `ctx.params` that contains only the parameters click has already processed, in click's existing order (eager parameters before non-eager ones; within each group those given on the command line in command-line order, then the others in declaration order). With no eager parameter, argv `--item leek --kind veg` validates `--item` first (`"kind" not in ctx.params`) and exits with code 2 and `Error: Invalid value for '--item': 'leek' is not one of 'apple', 'pear'.`; if `--kind` is declared with `is_eager=True` the same argv succeeds with `item == "leek"`. Likewise, when `--kind` has `default="veg"` and is not on the command line, argv `--item leek` fails with that same error if `--kind` is not eager (a parameter absent from the command line is processed after those present) and succeeds if `--kind` is eager.
- **R6.** GIVEN a group `cli` with option `--env` (type `click.Choice(["dev", "prod"])`, `default="dev"`) and a subcommand `deploy` with option `--region` of type `click.Choice(fn)`, where `fn(ctx)` returns `["eu", "us"]` when `ctx.parent.params["env"] == "prod"` and `["local"]` otherwise, WHEN `cli --env prod deploy --region eu` runs THEN `fn` receives the subcommand's context, whose `parent.params` already holds the group's fully processed parameters, and the callback receives `region == "eu"`. `cli deploy --region eu` exits with code 2 and its output ends with `Error: Invalid value for '--region': 'eu' is not 'local'.\n` (singular wording because exactly one value was resolved), and `cli deploy --region local` succeeds.
- **R7.** GIVEN the kind/item command (`fn` returns `["leek", "kale"]` only when `ctx.params.get("kind") == "veg"`, otherwise `["apple", "pear"]`) with `--item` also declared `required=True`, WHEN the value is invalid or missing THEN the existing Choice error texts list the values resolved for that invocation. Argv `--kind veg --item apple` exits with code 2 and prints exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Invalid value for '--item': 'apple' is not one of 'leek', 'kale'.\n`; argv `--kind veg` alone exits with code 2 and its output ends with `Error: Missing option '--item'. Choose from:\n\tleek,\n\tkale\n`. `get_invalid_choice_message("apple", ctx)` returns the singular wording `'apple' is not 'leek'.` when the callable resolves to exactly one value, and `'apple' is not one of .` when it resolves to no value (every value is then rejected).
- **R8.** GIVEN the kind/item command where `--kind` has `default="fruit"` (not eager, declared first) and `--item` can take its value from the environment variable `ITEM` (`envvar="ITEM"`), from `default_map={"item": ...}` or from its own `default`, WHEN `--item` is not on the command line and its value comes from one of those sources THEN that value is validated against the values resolved at that moment, exactly like a command-line value. With argv `--kind veg` and the value `apple` coming from any of the three sources, the command exits with code 2 and its output ends with `Error: Invalid value for '--item': 'apple' is not one of 'leek', 'kale'.\n`; with the value `leek` it succeeds. With an empty argv (`--kind` is processed first because it is declared first and takes its default `fruit`) the value `apple` is accepted and the value `leek` is rejected with `'leek' is not one of 'apple', 'pear'.`.
- **R9.** GIVEN the kind/item command created with `context_settings={"terminal_width": 80}`, `--kind` declared `is_eager=True`, no option having help text and `--item` not required, WHEN the help page is rendered THEN the `--item` metavar comes from `get_choices(ctx)` for the context that renders the help: argv `--kind veg --help` prints the line `  --item [leek|kale]`, and argv `--help` alone (where `--kind` has not been processed yet, so `"kind" not in ctx.params`) prints the line `  --item [apple|pear]`. The other metavar forms follow the resolved values in the same way: with `show_choices=False` on the option the line is `  --item [TEXT]`; and if `item` is instead a required `click.argument("item", type=click.Choice(fn))`, the output of `--kind veg --help` starts with `Usage: cli [OPTIONS] {leek|kale}\n` and the output of `--kind veg apple` ends with `Error: Invalid value for '{leek|kale}': 'apple' is not one of 'leek', 'kale'.\n`.
- **R10.** GIVEN the kind/item command and `comp = click.shell_completion.ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")`, WHEN completions for the value of `--item` are requested THEN only the values resolved for the partially parsed command line are offered, and the callable receives the completion context (its `resilient_parsing` is true): `[c.value for c in comp.get_completions(["--kind", "veg", "--item"], "")]` is `["leek", "kale"]`, with the incomplete value `"k"` it is `["kale"]`, and `comp.get_completions(["--item"], "")` yields the values `["apple", "pear"]`. For the group of R6 (same `ShellComplete` construction with that group), `get_completions(["--env", "prod", "deploy", "--region"], "")` yields `["eu", "us"]` and `get_completions(["deploy", "--region"], "")` yields `["local"]`.
- **R11.** GIVEN the kind/item command with `--item` declared `prompt=True` and a callback that prints nothing, WHEN it is invoked with argv `--kind veg` and the input lines `apple` then `leek` THEN the prompt hint lists the values resolved against the active context and the typed text is validated against the same values; the output is exactly `Item (leek, kale): apple\nError: 'apple' is not one of 'leek', 'kale'.\nItem (leek, kale): leek\n` and the callback receives `item == "leek"`. The hint keeps its existing format (a space, then `", ".join(map(str, values))` in parentheses, placed right after the prompt text) and `show_choices=False` still omits it. A direct `click.prompt("Pick", type=click.Choice(fn))` call resolves both its hint and the validation of the typed text against the active context: inside the callback of a command invoked with `--kind veg` the prompt is `Pick (leek, kale): ` and `apple` is rejected, while with no active context `fn(None)` is used and the prompt is `Pick (apple, pear): `.
- **R12.** GIVEN the kind/item command, WHEN `to_info_dict()` is called on the type, the option or a context THEN the type's `"choices"` entry equals what `get_choices()` without an argument returns at that moment, i.e. it is resolved against the active context. Inside `with click.Context(cli) as ctx: info = ctx.to_info_dict()` the callable receives `ctx` (whose `params` is empty because nothing was parsed) and the `--item` entry of `info["command"]["params"]` has `"type": {"param_type": "Choice", "name": "choice", "choices": ("apple", "pear"), "case_sensitive": True}`; for a subcommand of a group the callable receives the sub-context click creates for that subcommand (its `parent` is `ctx`). With no active context, `click.Choice(fn).to_info_dict()["choices"] == tuple(fn(None))`. Reading the `choices` attribute of a Choice built from a callable returns the same tuple as `get_choices()` without an argument.

## Public interface

- `def get_choices(self, ctx: click.Context | None = None) -> tuple[Any, ...]`: New public method on `click.Choice` (the class is importable as `click.Choice` and `click.types.Choice`). Returns the values that are valid for `ctx` as a tuple. For a Choice built from an iterable it returns the `choices` tuple regardless of `ctx`. For a Choice built from a callable it calls the callable once per call, with `ctx`, or with `click.get_current_context(silent=True)` when `ctx` is `None`/omitted (which is `None` if no context is active), and returns `tuple(result)` without caching. It is the single access point click itself uses to read a Choice's values (conversion, metavar, missing/invalid messages, shell completion, prompt hint, `to_info_dict`), so subclasses may override it.
- `click.Choice(choices: Iterable[T] | Callable[[click.Context | None], Iterable[T]], case_sensitive: bool = True)`: Existing class and constructor signature; the `choices` argument additionally accepts a callable. An argument for which `callable(choices)` is true and `isinstance(choices, collections.abc.Iterable)` is false is stored and called lazily as `choices(ctx)` every time the values are needed; it must accept one positional argument (a `click.Context` or `None`) and return an iterable of choice values. Any iterable argument, including an `enum.Enum` class, keeps today's behaviour.

## Examples

### Example 1: Invalid value: the error lists the choices of this invocation (eager --kind given after --item)

```python
import click

ITEMS = {"fruit": ["apple", "pear"], "veg": ["leek", "kale"]}


def item_choices(ctx):
    kind = ctx.params.get("kind") if ctx is not None else None
    if kind in ITEMS:
        return ITEMS[kind]
    return [name for names in ITEMS.values() for name in names]


@click.command(context_settings={"terminal_width": 80})
@click.option("--kind", type=click.Choice(list(ITEMS)), default="fruit", is_eager=True)
@click.option("--item", type=click.Choice(item_choices))
def cli(kind, item):
    click.echo(f"{kind}:{item}")

```

Running `click.testing.CliRunner().invoke(cli, ["--item", "apple", "--kind", "veg"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--item': 'apple' is not one of 'leek', 'kale'.
```

The exit code is 2.

### Example 2: Help metavar follows the eager option given before --help

```python
import click

ITEMS = {"fruit": ["apple", "pear"], "veg": ["leek", "kale"]}


def item_choices(ctx):
    kind = ctx.params.get("kind") if ctx is not None else None
    if kind in ITEMS:
        return ITEMS[kind]
    return [name for names in ITEMS.values() for name in names]


@click.command(context_settings={"terminal_width": 80})
@click.option("--kind", type=click.Choice(list(ITEMS)), default="fruit", is_eager=True)
@click.option("--item", type=click.Choice(item_choices))
def cli(kind, item):
    click.echo(f"{kind}:{item}")

```

Running `click.testing.CliRunner().invoke(cli, ["--kind", "veg", "--help"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]

Options:
  --kind [fruit|veg]
  --item [leek|kale]
  --help              Show this message and exit.
```

The exit code is 0.

### Example 3: Bash completion offers only the choices that match the already parsed --kind

```python
import click

ITEMS = {"fruit": ["apple", "pear"], "veg": ["leek", "kale"]}


def item_choices(ctx):
    kind = ctx.params.get("kind") if ctx is not None else None
    if kind in ITEMS:
        return ITEMS[kind]
    return [name for names in ITEMS.values() for name in names]


@click.command(context_settings={"terminal_width": 80})
@click.option("--kind", type=click.Choice(list(ITEMS)), default="fruit", is_eager=True)
@click.option("--item", type=click.Choice(item_choices))
def cli(kind, item):
    click.echo(f"{kind}:{item}")

```

Running `click.testing.CliRunner().invoke(cli, [], env={"COMP_CWORD": "4", "COMP_WORDS": "cli --kind veg --item ", "_CLI_COMPLETE": "bash_complete"})` gives this `result.output` (the text ends with a newline):

```text
plain,leek
plain,kale
```

The exit code is 0.

### Example 4: Prompt hint and re-prompt use the choices resolved against the active context

```python
import click

ITEMS = {"fruit": ["apple", "pear"], "veg": ["leek", "kale"]}


def item_choices(ctx):
    kind = ctx.params.get("kind") if ctx is not None else None
    if kind in ITEMS:
        return ITEMS[kind]
    return [name for names in ITEMS.values() for name in names]


@click.command(context_settings={"terminal_width": 80})
@click.option("--kind", type=click.Choice(list(ITEMS)), default="fruit", is_eager=True)
@click.option("--item", type=click.Choice(item_choices), prompt=True)
def cli(kind, item):
    click.echo(f"{kind}:{item}")

```

Running `click.testing.CliRunner().invoke(cli, ["--kind", "veg"], input="apple\nleek\n")` gives this `result.output` (the text ends with a newline):

```text
Item (leek, kale): apple
Error: 'apple' is not one of 'leek', 'kale'.
Item (leek, kale): leek
veg:leek
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Caching or memoising the callable's result. How many times click itself calls the callable while handling one command line is not specified; only the rule that each `get_choices` call invokes it exactly once is.
- Validating the callable's signature or return value (a non-iterable result fails with whatever `tuple()` raises), and support for async callables.
- Changing the order in which click processes parameters, or any way to declare that one parameter depends on another. Parameters that have not been processed yet are simply absent from `ctx.params` when the callable runs.
- What the callable finds in `ctx.params` for a parameter that was already processed but ended up without any value (no command-line value, environment variable, default_map entry or default). Tests and examples give such dependencies a value or a default.
- The `repr()` of a Choice built from a callable, and assigning to its `choices` attribute.
- Which `ctx` argument (`None` or the active context) an overriding `get_choices` receives from the call sites that have no context of their own (prompt hint, `to_info_dict()`, the `choices` attribute).
- Passing a context to other parameter types from `click.prompt`, and lazy or context-dependent configuration of anything else (a callable `case_sensitive`, DateTime formats, number ranges, other types).
- New error wording: every message is the existing Choice text, only the listed values change.
- Documentation pages and changelog wording.
