# Add a `strict_default_map` context setting that rejects unknown `default_map` keys and suggests close matches

## Background

Applications often fill `default_map` from a config file so users can set option defaults without typing them. Today any key in that map that does not match a parameter or subcommand is silently ignored. A typo such as `verbos` instead of `verbose` therefore has no effect, and nothing tells the user. On the command line, Click already rejects unknown option and command names and suggests close matches. This task adds an opt-in context setting, `strict_default_map`, that applies the same check to `default_map`. When the setting is on, each context on the invoked path checks its own level of the map after its parameters are processed. An unknown key, or a subcommand key whose value is not a mapping, becomes a usage error that names the key and the command and offers "Did you mean" suggestions.

## Requirements

- **R1.** GIVEN a command or group whose context has `strict_default_map=True` (passed as a `Context` keyword argument or through `context_settings={"strict_default_map": True}`) AND a `default_map` whose every key is either the `name` of a parameter returned by the command's `get_params(ctx)` (this includes the automatically added help option, whose name is `help`) or, for a `Group`, a name for which `get_command(ctx, key)` returns a command and whose value is a mapping (an instance of `collections.abc.Mapping`) or `None` WHEN the command is invoked THEN no error is raised, the default values are used exactly as without the setting, and the output and exit code are the same as with the setting off. An empty or `None` `default_map` is never an error.
- **R2.** GIVEN `strict_default_map=True` AND the context's `default_map` contains a key that is neither a parameter name nor (for a `Group`) a resolvable subcommand name WHEN the command's arguments are parsed THEN a `click.UsageError` (exit code 2) is raised with `ctx` set to that command's context. Its message is `No such default {key!r} for {command_path!r}.`, where `command_path` is `ctx.command_path`. For example, `cli` with a `--verbose` option and `default_map={"verbos": True}` prints exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: No such default 'verbos' for 'cli'. Did you mean 'verbose'?\n`. Suggestions are computed as `difflib.get_close_matches(key, possibilities)` with default `n` and `cutoff`. `possibilities` are the non-`None` names of all parameters from `get_params(ctx)`, plus, for a `Group`, the names from `list_commands(ctx)`. Suggestions are formatted exactly as for an unknown option: one match appends ` Did you mean 'x'?`, several matches append ` (Did you mean one of: 'a', 'b'?)` with the names sorted, and no match appends nothing, so the message ends at `.`. The command's callback is not invoked.
- **R3.** GIVEN `strict_default_map=True` on a `Group` context AND that context's `default_map` has a key that resolves to a subcommand through `get_command(ctx, key)` but whose value is neither a `collections.abc.Mapping` nor `None` (for example `{"sync": 5}`), AND the key is not also a parameter name of the group WHEN the group's arguments are parsed THEN a `click.UsageError` (exit code 2) attached to the group's context is raised with the exact message `Invalid default map entry {key!r} for {command_path!r}: expected a mapping.`. For example, it prints `Usage: cli [OPTIONS] COMMAND [ARGS]...\nTry 'cli --help' for help.\n\nError: Invalid default map entry 'sync' for 'cli': expected a mapping.\n`. This is raised whether or not that subcommand is the one being invoked. If a key equals a parameter name of the group, it is accepted whatever its value.
- **R4.** GIVEN `strict_default_map=True` AND a `default_map` with several offending keys WHEN arguments are parsed THEN only the first offending key in the map's iteration order is reported, whether it is unknown (R2) or not a mapping (R3). Keys whose value is Click's internal `UNSET` sentinel (`click._utils.UNSET`) count as absent and are skipped, even if the key is unknown. Errors raised earlier during parsing take precedence over the default-map check: errors from parameter processing (such as a missing required option) and the `Got unexpected extra argument (...)` error. Keys are compared exactly, and `token_normalize_func` is not applied.
- **R5.** GIVEN `strict_default_map=True` AND an eager option whose callback assigns a new dict to `ctx.default_map` WHEN the command is invoked THEN the check uses the map as it is after all parameters are processed, so a bad key in the map assigned by the callback is reported per R2/R3. GIVEN the same broken map supplied up front (through `context_settings` or by a callback) WHEN the user passes an eager exit option such as `--help` or `--version` THEN the help or version text is printed with exit code 0 and no default-map error is raised.
- **R6.** GIVEN `strict_default_map=True` is set only on the top-level group's context WHEN a subcommand context is created THEN its `ctx.strict_default_map` is `True` (inherited from the parent when the keyword is `None`/not given). The subcommand checks its own sub-map (`parent.default_map[info_name]`) against its own parameters. For example, `default_map={"sync": {"dryrun": True}}` with a subcommand `sync` that has a `--dry-run` option prints `Usage: cli sync [OPTIONS]\nTry 'cli sync --help' for help.\n\nError: No such default 'dryrun' for 'cli sync'. Did you mean 'dry_run'?\n` with exit code 2, and the error's `ctx` is the subcommand's context. A subcommand whose own `context_settings` contain `"strict_default_map": False` gets `ctx.strict_default_map == False` and does not check its own level. When no context sets it, `Context.strict_default_map` is `False`.
- **R7.** GIVEN a `Group` with `chain=True` and `strict_default_map=True` WHEN several subcommands are invoked in one command line THEN the group checks its own level once (each key must name a group parameter or a subcommand holding a mapping or `None`), and every invoked subcommand checks its own sub-map. A bad key in the sub-map of any invoked subcommand raises the R2 error with that subcommand's command path, such as `cli b`. Sub-maps of subcommands that are not invoked are checked only at the group level (they must be a mapping or `None`); their contents are not checked.
- **R8.** GIVEN `strict_default_map=True` AND a `default_map` containing unknown keys or non-mapping subcommand entries WHEN a context is parsed with `resilient_parsing=True`, as during shell completion (for example `ShellComplete.get_completions` or `COMP_WORDS`/`COMP_CWORD` with the `_CLI_COMPLETE` environment variable) THEN no default-map check runs, no error is raised, and the completion results are the same as with the setting off.
- **R9.** GIVEN `strict_default_map` is not set anywhere or is `False` WHEN a command runs with a `default_map` containing unknown keys or non-mapping subcommand entries THEN behaviour is unchanged from before this feature: unknown keys are silently ignored, and no new error is raised.
- **R10.** GIVEN a `Context` constructed directly as `click.Context(cmd, strict_default_map=True)` WHEN reading `ctx.strict_default_map` THEN it is `True`. `click.Context(cmd)` with no parent gives `False`. `click.Context(cmd, parent=parent_ctx)` with the keyword omitted gives `parent_ctx.strict_default_map`. Calling `cmd.main(..., standalone_mode=False)` with a bad key raises the `click.UsageError` from R2 instead of printing it, and `str(exc)` is the message without the suggestion suffix (for example `No such default 'verbos' for 'cli'.`). `exc.format_message()` includes the suggestion (for example `No such default 'verbos' for 'cli'. Did you mean 'verbose'?`).

## Public interface

- `click.Context(command, parent=None, info_name=None, ..., show_default: bool | None = None, strict_default_map: bool | None = None)`: New keyword-only-in-practice argument added after `show_default`. When `None`, the value is inherited from the parent context, or is `False` if there is no parent. It can also be given through `context_settings={"strict_default_map": True}` on any command or group. Importable as `click.Context` (also `click.core.Context`).
- `Context.strict_default_map: bool`: Instance attribute holding the resolved setting. When `True`, after the command has processed its parameters (and unless `resilient_parsing` is set), every key of `ctx.default_map` must name a parameter of the command or, for a `Group`, a subcommand whose value is a mapping or `None`. Otherwise a `click.UsageError` is raised with the messages defined in the requirements.

## Examples

### Example 1: Unknown key in default_map is reported with a suggestion

```python
import click


@click.command(
    context_settings={"strict_default_map": True, "default_map": {"verbos": True}}
)
@click.option("--verbose", is_flag=True)
def cli(verbose):
    click.echo(f"verbose={verbose}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: No such default 'verbos' for 'cli'. Did you mean 'verbose'?
```

The exit code is 2.

### Example 2: Map loaded by an eager callback is validated at the subcommand level

```python
import click


def load_config(ctx, param, value):
    if value:
        ctx.default_map = {"sync": {"dryrun": True}}


@click.group(context_settings={"strict_default_map": True})
@click.option("--profile", is_flag=True, is_eager=True, expose_value=False, callback=load_config)
def cli():
    pass


@cli.command()
@click.option("--dry-run", is_flag=True)
def sync(dry_run):
    click.echo(f"dry_run={dry_run}")

```

Running `click.testing.CliRunner().invoke(cli, ["--profile", "sync"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli sync [OPTIONS]
Try 'cli sync --help' for help.

Error: No such default 'dryrun' for 'cli sync'. Did you mean 'dry_run'?
```

The exit code is 2.

### Example 3: Scalar value under a subcommand key is rejected at the group level

```python
import click


@click.group(context_settings={"strict_default_map": True, "default_map": {"sync": 5}})
def cli():
    pass


@cli.command()
def sync():
    click.echo("synced")

```

Running `click.testing.CliRunner().invoke(cli, ["sync"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS] COMMAND [ARGS]...
Try 'cli --help' for help.

Error: Invalid default map entry 'sync' for 'cli': expected a mapping.
```

The exit code is 2.

### Example 4: --version still works with a broken default_map

```python
import click


@click.command(
    context_settings={"strict_default_map": True, "default_map": {"nope": 1}}
)
@click.version_option("1.0", prog_name="cli")
@click.option("--name", default="x")
def cli(name):
    click.echo(name)

```

Running `click.testing.CliRunner().invoke(cli, ["--version"])` gives this `result.output` (the text ends with a newline):

```text
cli, version 1.0
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Checking the types or values stored under valid parameter keys. Only key names and the mapping shape of subcommand entries are checked.
- Checking the contents of sub-maps for subcommands that are not invoked, and recursing into nested groups that are not on the invoked path.
- Reporting more than one bad key in a single error.
- Applying `token_normalize_func` or case-insensitive matching to default_map keys.
- A new exception class. The error is a plain `click.UsageError`.
- Warnings instead of errors, or any change to behaviour when the setting is off.
- Checking keys that are not strings, and checking environment variables or other value sources.
- Loading or parsing config files.
