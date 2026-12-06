# Add a param_processing_order context setting to process parameters in declaration order

## Background

Today Click handles a command's parameters in the order the user typed them on the command line: eager parameters first, then parameters that were typed, then the rest. Because of this, a callback cannot count on parameters declared above it already being in ctx.params, or on their source being known. For example, a check that `--high` is not less than `--low` breaks when the user types `--high` first. Authors who want a fixed, predictable order have to work around this by hand. This feature adds an opt-in context setting, `param_processing_order`, that switches parameter handling to declaration order. Eager parameters still run before non-eager ones. The default stays exactly as it is today.

## Requirements

- **R1.** GIVEN `click.Context(cmd)` created with no parent and without `param_processing_order` (or with `param_processing_order=None`) WHEN `ctx.param_processing_order` is read THEN it is the string "invocation". Parameter processing is exactly the same as before this feature: eager parameters first, then the other parameters in the order the user typed them, then parameters the user did not type, in declaration order. GIVEN `click.Context(cmd, param_processing_order="declaration")` THEN `ctx.param_processing_order == "declaration"`, and `"invocation"` can also be passed explicitly.
- **R2.** GIVEN a command whose context has `param_processing_order="declaration"` (for example through `context_settings={"param_processing_order": "declaration"}`) WHEN it is invoked THEN each parameter is fully processed one at a time, in declaration order, no matter where or whether the user typed it. Declaration order is the order of `Command.get_params(ctx)`: with decorators that is top-to-bottom decorator order, followed by the automatically added help option. Full processing means value source lookup, prompting, type conversion, the required check and the callback. So with options `--low` (declared first, `type=int`, default 0) and `--high` (declared second, `type=int`, default 10, with a callback that raises `click.BadParameter(f"must be at least {low}.")` when the value is less than `ctx.params["low"]`), invoking with `["--high", "3", "--low", "5"]` exits with code 2. The output ends with the line "Error: Invalid value for '--high': must be at least 5."
- **R3.** GIVEN declaration mode and a non-eager option `-a` declared before an `is_eager=True` option `-b`, each with a callback that echoes its own name WHEN invoked with `["-a", "-b"]` THEN `-b`'s callback runs before `-a`'s, so the output is "b\na\n" before the command body runs. Eager parameters still all run before non-eager ones. Within each group (eager or non-eager), parameters are ordered by declaration only.
- **R4.** GIVEN any value other than None, "invocation" or "declaration" (for example "random") WHEN it is passed as `param_processing_order` to `click.Context(...)` (directly or via `context_settings`) THEN `ValueError` is raised with exactly the message "Invalid param_processing_order 'random'. Expected 'invocation' or 'declaration'." The value inside the quotes is the repr of the value, so `5` gives "Invalid param_processing_order 5. Expected 'invocation' or 'declaration'." When this happens through `CliRunner.invoke`, the result has `exit_code == 1` and `result.exception` is that `ValueError`.
- **R5.** GIVEN a command decorated with `@click.version_option("1.0", prog_name="cli")` and with `context_settings={"param_processing_order": "declaration"}` WHEN invoked with `["--help", "--version"]` THEN the version option, which is declared before the automatically added help option, is processed first. The output is exactly "cli, version 1.0\n" and the exit code is 0. In the default invocation mode the same argv still prints the help page, as before.
- **R6.** GIVEN declaration mode, an option `--low` (`type=int`, `prompt=True`) declared first and an option `--high` (`type=int`) declared second with a callback that echoes `f"low seen by --high: {ctx.params.get('low')}"` WHEN invoked with argv `["--high", "9"]` and input "2\n" THEN the prompt for `--low` is shown and answered before `--high`'s callback runs. The output is exactly "Low: 2\nlow seen by --high: 2\n2..9\n" when the command body echoes `f"{low}..{high}"`.
- **R7.** GIVEN declaration mode, an option `--first` (default "a") declared before an option `--second` whose callback reads `ctx.get_parameter_source("first")` WHEN invoked with only `--second x` THEN inside the callback the source is `click.core.ParameterSource.DEFAULT`, not None, because `--first` has already been processed. If `--first` came from an environment variable or `default_map`, the callback sees `ENVIRONMENT` or `DEFAULT_MAP` in the same way.
- **R8.** GIVEN a group with `context_settings={"param_processing_order": "declaration"}` WHEN a subcommand's context is created without its own value for the setting THEN `ctx.param_processing_order` in the subcommand is "declaration" and its parameters are processed in declaration order. This also holds for every subcommand of a `chain=True` group. GIVEN a subcommand that sets `context_settings={"param_processing_order": "invocation"}` under such a group THEN that subcommand uses "invocation". The reverse also works: a subcommand can opt into "declaration" under a group that uses the default.
- **R9.** GIVEN declaration mode and an option `--tag` with `multiple=True` declared after an option `--name` WHEN invoked with `["--tag", "x", "--name", "n", "--tag", "y"]` THEN `--tag` is processed exactly once, after `--name`. Its value keeps command-line order: `("x", "y")`.
- **R10.** GIVEN `click.core.iter_params_for_processing(invocation_order, declaration_order)` called with two arguments THEN it returns exactly what it returned before this feature, and passing `order="invocation"` gives the same result. WHEN called with `order="declaration"` THEN it returns a new list of the parameters in `declaration_order`: all `is_eager` parameters first, then the rest, each group keeping its relative order in `declaration_order`. `invocation_order` is ignored. WHEN called with any other `order` value, for example "random", THEN `ValueError` is raised with exactly "Invalid param_processing_order 'random'. Expected 'invocation' or 'declaration'."

## Public interface

- `click.Context(command, parent=None, ..., show_default=None, param_processing_order: Literal['invocation', 'declaration'] | None = None)`: New keyword-only-in-practice argument added after the existing `show_default` argument, usable through `Command(context_settings={...})`. None means inherit from the parent context, or "invocation" for a root context. Any other value except "invocation" or "declaration" raises ValueError("Invalid param_processing_order {value!r}. Expected 'invocation' or 'declaration'.").
- `click.Context.param_processing_order: str`: Instance attribute holding the resolved order, always either "invocation" or "declaration".
- `click.core.iter_params_for_processing(invocation_order: Sequence[Parameter], declaration_order: Sequence[Parameter], order: Literal['invocation', 'declaration'] = 'invocation') -> list[Parameter]`: Gains an optional `order` argument. "invocation" keeps the existing behaviour. "declaration" sorts eager parameters first and otherwise keeps declaration order. Any other value raises the same ValueError message as Context.

## Examples

### Example 1: Cross-parameter validation independent of typed order

```python
import click


def check_high(ctx, param, value):
    low = ctx.params["low"]
    if value < low:
        raise click.BadParameter(f"must be at least {low}.")
    return value


@click.command(context_settings={"param_processing_order": "declaration"})
@click.option("--low", type=int, default=0)
@click.option("--high", type=int, default=10, callback=check_high)
def cli(low, high):
    click.echo(f"{low}..{high}")

```

Running `click.testing.CliRunner().invoke(cli, ["--high", "3", "--low", "5"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Invalid value for '--high': must be at least 5.
```

The exit code is 2.

### Example 2: Declared version option wins over automatic help

```python
import click


@click.command(context_settings={"param_processing_order": "declaration"})
@click.version_option("1.0", prog_name="cli")
def cli():
    click.echo("ran")

```

Running `click.testing.CliRunner().invoke(cli, ["--help", "--version"])` gives this `result.output` (the text ends with a newline):

```text
cli, version 1.0
```

The exit code is 0.

### Example 3: Prompt for an earlier option happens before a later callback

```python
import click


def check_high(ctx, param, value):
    click.echo(f"low seen by --high: {ctx.params.get('low')}")
    return value


@click.command(context_settings={"param_processing_order": "declaration"})
@click.option("--low", type=int, prompt=True)
@click.option("--high", type=int, callback=check_high)
def cli(low, high):
    click.echo(f"{low}..{high}")

```

Running `click.testing.CliRunner().invoke(cli, ["--high", "9"], input="2\n")` gives this `result.output` (the text ends with a newline):

```text
Low: 2
low seen by --high: 2
2..9
```

The exit code is 0.

### Example 4: Subcommand inherits the setting and sees parameter sources

```python
import click


@click.group(context_settings={"param_processing_order": "declaration"})
def cli():
    pass


def report(ctx, param, value):
    src = ctx.get_parameter_source("first")
    click.echo(f"order: {ctx.param_processing_order}")
    click.echo(f"first source: {src.name if src is not None else None}")
    return value


@cli.command()
@click.option("--first", default="a")
@click.option("--second", callback=report)
def sub(first, second):
    click.echo(f"{first} {second}")

```

Running `click.testing.CliRunner().invoke(cli, ["sub", "--second", "x"])` gives this `result.output` (the text ends with a newline):

```text
order: declaration
first source: DEFAULT
a x
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Changing the default processing order: "invocation" stays the default, and existing behaviour is unchanged when the setting is not used.
- Adding the setting to Context.to_info_dict() or showing it in help output.
- A per-command or per-parameter attribute for processing order; the setting is only a Context argument / context_settings key.
- Any order beyond "invocation" and "declaration" (for example custom sort keys or callables).
- Changing how the parser consumes tokens, how multiple=True values are collected, or how options sharing a name (feature switches) decide which value wins.
- Changing the order in which parameters are listed in help, usage or shell completion.
- Exporting iter_params_for_processing from the top-level click package.
