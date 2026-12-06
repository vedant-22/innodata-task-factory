# Add `inherit_value=True` to options so a subcommand option falls back to the same-named value of an ancestor context

## Background

CLI authors often want a flag such as `--verbose` or `--region` to work both before and after the subcommand name (`cli --verbose sub` and `cli sub --verbose`). Today an option only looks at its own command line, environment variable, default map and default; a value given to a parent group is reachable only by hand through `ctx.parent.params`, and every project has to re-invent the precedence between the two levels. Click already inherits context settings from the parent context and already ranks value sources from most to least explicit. This feature adds an opt-in `inherit_value` keyword to options: an option declared with it also considers the same-named value of its nearest ancestor context and takes it when that value comes from a more explicit source than its own. The inherited value is then treated like any other value of the option (type conversion, callback, required check, prompt, reported source). Options that do not use the keyword behave exactly as before.

## Requirements

- **R1.** GIVEN the option class and the `click.option` decorator WHEN an option is declared with the new keyword `inherit_value=True` (`click.Option(["--name"], inherit_value=True)` or `@click.option("--name", inherit_value=True)`) THEN construction succeeds and the option's public attribute `inherit_value` is `True`; WHEN the keyword is omitted THEN `inherit_value` is `False`. GIVEN a group `cli` with option `--name` and a subcommand `sub` whose `--name` option is declared with `inherit_value=True` WHEN `cli --name alice sub` runs THEN `sub`'s callback receives `name == "alice"` (exit code 0); WHEN `cli sub --name bob` runs THEN it receives `"bob"`; WHEN `cli --name alice sub --name bob` runs THEN it receives `"bob"`. The group's own value is never changed by the subcommand.
- **R2.** GIVEN an option declared with `inherit_value=True` on a command that runs under one or more parent contexts WHEN the command's parameters are processed THEN two candidates compete. The OWN candidate is the value and `ParameterSource` the option would resolve to without the keyword and before any prompt: its command line, else its environment variable, else its context's `default_map` entry, else its default (with no value at all, the own source counts as `DEFAULT`). The ANCESTOR candidate is `anc.params[name]` together with `anc.get_parameter_source(name)`, where `anc` is the nearest ancestor context (`ctx.parent`, then its parent, ...) whose `params` dict contains the option's `name` as a key; matching is by parameter name (the key in `ctx.params`), not by option strings, so a parent `-v/--verbose` matches a child `--verbose`, and the ancestor entry may come from an option or an argument. The ancestor candidate wins if and only if ALL of these hold: (a) the own source is not `COMMANDLINE`; (b) the ancestor value is not `None`; (c) the ancestor source is strictly more explicit than the own source in the existing order `PROMPT < COMMANDLINE < ENVIRONMENT < DEFAULT_MAP < DEFAULT`, or both sources are `DEFAULT` and the option was declared without a `default` argument. In every other case (including every other tie) the own candidate wins and the option behaves exactly as without the keyword. Values are never merged: with `count=True` options named `-v` on both levels, `cli -vv sub` gives `sub` the value `2` and `cli -vv sub -v` gives `1`.
- **R3.** GIVEN a group option `--mode` declared with `default="parent"` and a subcommand option `--mode` declared with `inherit_value=True` WHEN `cli sub` runs (both candidates have source `DEFAULT`) THEN the subcommand receives `"child"` if its option was declared with `default="child"`, and `"parent"` if it was declared without a `default` argument; in both cases `ctx.get_parameter_source("mode")` in the subcommand is `ParameterSource.DEFAULT`. An automatically derived default does not count as a declared `default`: a subcommand boolean flag `--color/--no-color` declared with `inherit_value=True` and no `default` (automatic `False`) receives `True` on `cli sub` when the group declares `--color/--no-color` with `default=True`; and a subcommand `count=True` option declared without `default` (automatic `0`) receives `2` on `cli sub` when the group declares the same-named `count=True` option with `default=2`.
- **R4.** GIVEN an inheriting option WHEN the ancestor candidate wins THEN `ctx.get_parameter_source(name)` on the subcommand's context returns the ancestor's source, not `DEFAULT`: `ParameterSource.COMMANDLINE` for `cli --name x sub`, `ENVIRONMENT` when the parent read the value from an environment variable, `DEFAULT_MAP` when the parent took it from its default map, `PROMPT` when the parent prompted for it. This source is already reported when the option's own `callback` runs. WHEN the own candidate wins THEN the own source is reported as before. The ancestor's source is read at the moment the subcommand's parameters are processed (after the group's callback has run): GIVEN a group option `--region` with `default="top"` whose group callback calls `ctx.set_parameter_source("region", click.ParameterSource.COMMANDLINE)`, and a subcommand option `--region` declared with `envvar="REGION", inherit_value=True`, WHEN `cli deploy` runs with env `REGION=child-env` THEN the subcommand receives `"top"` and reports `COMMANDLINE` (without that `set_parameter_source` call it receives `"child-env"` and reports `ENVIRONMENT`). If the ancestor's `params` holds the name but no source is recorded for it (`get_parameter_source` returns `None`, for example the group callback executed `ctx.params["extra"] = "x"`), the ancestor candidate is ranked as `DEFAULT`: a subcommand `--extra` with `inherit_value=True` and no `default` receives `"x"` with source `DEFAULT`, and one declared with `default="own"` receives `"own"`.
- **R5.** GIVEN a group created with `context_settings={"auto_envvar_prefix": "APP"}` and option `--region`, and a subcommand `deploy` with option `--region` declared with `default="d", inherit_value=True` (so the group reads `APP_REGION` and the subcommand reads `APP_DEPLOY_REGION`) THEN: (1) env `APP_REGION=parent-env`, argv `deploy` -> the subcommand receives `"parent-env"` with source `ENVIRONMENT` (ancestor environment beats own default); (2) env `APP_REGION=parent-env` and `APP_DEPLOY_REGION=child-env`, argv `deploy` -> `"child-env"` with source `ENVIRONMENT` (tie, own wins); (3) env `APP_DEPLOY_REGION=child-env`, argv `--region cli-value deploy` -> `"cli-value"` with source `COMMANDLINE` (ancestor command line beats own environment variable); (4) env `APP_DEPLOY_REGION=child-env` and the group additionally has `default_map={"region": "parent-map"}`, argv `deploy` -> `"child-env"` with source `ENVIRONMENT` (own environment variable beats ancestor default map).
- **R6.** GIVEN a group `cli` with option `--region` declared with `default="top"`, a subcommand `deploy` with option `--region` declared with `default="d", inherit_value=True`, and a `default_map` set on the group through `context_settings` (the subcommand's own map is the sub-mapping under the key `"deploy"`) THEN: (1) map `{"deploy": {"region": "child-map"}}`, argv `--region eu deploy` -> the subcommand receives `"eu"` with source `COMMANDLINE` (ancestor command line beats own default_map entry); (2) map `{"region": "parent-map"}`, argv `deploy` -> `"parent-map"` with source `DEFAULT_MAP` (ancestor default_map entry beats own default); (3) map `{"region": "parent-map", "deploy": {"region": "child-map"}}`, argv `deploy` -> `"child-map"` with source `DEFAULT_MAP` (tie, own wins); (4) map `{"deploy": {"region": "child-map"}}`, argv `deploy` -> `"child-map"` with source `DEFAULT_MAP` (own default_map entry beats ancestor default).
- **R7.** GIVEN a subcommand option `--name` declared with `prompt=True, inherit_value=True` under a group that has an option `--name` WHEN the ancestor candidate wins with a source more explicit than `DEFAULT_MAP` (`PROMPT`, `COMMANDLINE` or `ENVIRONMENT`) THEN the subcommand option does not prompt and receives the inherited value: `cli --name alice greet` produces no `Name:` prompt and `greet` receives `"alice"`; if the group's option also has `prompt=True` and `cli greet` is run with input `bob`, the text `Name: bob` appears exactly once in the output, `greet` receives `"bob"` and reports source `PROMPT`. WHEN the winning candidate has source `DEFAULT_MAP` or `DEFAULT` (for example the group's value came only from `default="world"`), or nothing is inherited, THEN the subcommand option prompts exactly as it would without `inherit_value`: same prompt text and same offered default (the option's own default_map/default, never the inherited value, so the prompt is `Name: ` and not `Name [world]: `), the typed value is used and the source is `PROMPT`. A value given on the subcommand's own command line always wins, even over a value the parent obtained by prompting: with a prompting group option answered `bob`, `cli greet --name alice` gives `greet` the value `"alice"` with source `COMMANDLINE`.
- **R8.** GIVEN the ancestor candidate wins THEN the inherited value (the value stored in the ancestor's `params`, i.e. after the ancestor's own type conversion and callback) is processed by the inheriting option like any other value: it is converted by the option's own `type` and then passed to the option's own `callback(ctx, param, value)`, whose return value is what the command receives. Example: group option `--level` (plain string), subcommand option `--level` declared with `type=int, inherit_value=True, callback=lambda ctx, param, value: value * 2`; `cli --level 3 sub` gives `sub` the integer `6`. WHEN conversion of the inherited value fails THEN the normal usage error for the subcommand's option is raised: `cli --level abc sub` exits with code 2 and prints `Usage: cli sub [OPTIONS]`, then `Try 'cli sub --help' for help.`, an empty line, and `Error: Invalid value for '--level': 'abc' is not a valid integer.`
- **R9.** GIVEN a group option `--token` (no default) and a subcommand option `--token` declared with `required=True, inherit_value=True` WHEN `cli --token abc sub` runs THEN the required check is satisfied by the inherited value, `sub` receives `"abc"` and the exit code is 0 (any inherited value satisfies `required`, including one whose source is `DEFAULT_MAP` or `DEFAULT`). WHEN `cli sub` runs (the group's stored value is `None`, so nothing is inherited) THEN the command fails with exit code 2 and the output is exactly `Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\nError: Missing option '--token'.\n`.
- **R10.** GIVEN a subcommand option `--legacy` declared with `deprecated=True, inherit_value=True` WHEN its value is inherited (the ancestor candidate wins, whatever its source) THEN no deprecation warning is written for the subcommand's option: with a non-deprecated group option `--legacy`, the output of `cli --legacy x sub` does not contain `DeprecationWarning`; if the group option is itself `deprecated=True`, the line `DeprecationWarning: The option 'legacy' is deprecated.` appears exactly once in the output of `cli --legacy x sub` (written for the group's option, before the subcommand's output). WHEN the own candidate wins from the subcommand's own command line or environment variable (for example `cli sub --legacy x` with a non-deprecated group option) THEN `DeprecationWarning: The option 'legacy' is deprecated.` is written exactly once, as it is today.
- **R11.** GIVEN nested groups `cli` -> `mid` -> command `leaf`, where `leaf` has `--region` declared with `inherit_value=True` and no default THEN: (1) if only `cli` declares `--region`, `cli --region eu mid leaf` gives `leaf` the value `"eu"` with source `COMMANDLINE` (ancestor contexts whose `params` do not hold the name are skipped); (2) if `mid` also declares `--region` with `inherit_value=True`, the same command line gives both `mid`'s callback and `leaf`'s callback `"eu"`; (3) if `mid` declares `--region` with `default="mid"` and without `inherit_value`, `cli --region eu mid leaf` gives `leaf` the value `"mid"` with source `DEFAULT`, because `mid` is the nearest context holding the name and more distant ancestors are not consulted; (4) if `mid` declares `--region` without a default and without `inherit_value` (its stored value is `None`), `cli --region eu mid leaf` gives `leaf` the value `None`: the lookup stops at the nearest holder even when its value is `None`. GIVEN a group `cli` created with `chain=True` and option `--level` (`type=int`), with subcommands `a` and `b` that each declare `--level` with `type=int, inherit_value=True` THEN `cli --level 2 a b --level 5` gives `a` the value `2` and `b` the value `5`, and `cli a --level 5 b` gives `a` the value `5` and `b` the value `None` (every chained subcommand inherits from the group independently; sibling subcommands are not ancestors).
- **R12.** GIVEN a group option `--token` declared with `expose_value=False` (it is therefore not stored in the group context's `params`) and a subcommand option `--token` declared with `inherit_value=True` WHEN `cli --token abc sub` runs THEN nothing is inherited and `sub` receives `None`. GIVEN an option declared with `inherit_value=True` on a command that has no parent context, or whose ancestors' `params` never hold its name WHEN the command runs THEN the option's value, source, prompt, required check and deprecation warning are exactly what they are without the keyword. GIVEN a subcommand option declared without `inherit_value` WHEN `cli --name alice sub` runs THEN `sub` receives `None` as today (no option inherits unless it opts in). GIVEN any option declared with `inherit_value=True` THEN its `to_info_dict()` result has exactly the same keys and values as the same option declared without the keyword (no `inherit_value` key is added), and its help record is identical too.

## Public interface

- `click.Option(param_decls=None, show_default=None, prompt=False, confirmation_prompt=False, prompt_required=True, hide_input=False, is_flag=None, flag_value=UNSET, multiple=False, count=False, allow_from_autoenv=True, type=None, help=None, hidden=False, show_choices=True, show_envvar=False, deprecated=False, inherit_value: bool = False, **attrs)`: Importable as `click.Option` (defined in `click.core`). `inherit_value` is a new keyword argument, default `False`, added after the existing named parameters (their order is unchanged); callers pass it by keyword. When `True`, the option competes with the same-named value of its nearest ancestor context as described in the requirements.
- `inherit_value: bool`: Public instance attribute on every `click.Option`. Holds the value passed to the constructor; `False` when the keyword was not given.
- `click.option(*param_decls: str, cls: type[Option] | None = None, inherit_value: bool = False, **attrs) -> decorator`: The existing decorator, importable as `click.option`. It forwards `inherit_value` unchanged to the option class like every other keyword, so `@click.option("--verbose", is_flag=True, inherit_value=True)` works.

## Examples

### Example 1: A flag given before the subcommand reaches the subcommand and keeps its real source

```python
import click


@click.group()
@click.option("--verbose", is_flag=True)
def cli(verbose):
    pass


@cli.command()
@click.option("--verbose", is_flag=True, inherit_value=True)
@click.pass_context
def sub(ctx, verbose):
    source = ctx.get_parameter_source("verbose")
    click.echo(f"verbose={verbose} source={source.name}")

```

Running `click.testing.CliRunner().invoke(cli, ["--verbose", "sub"])` gives this `result.output` (the text ends with a newline):

```text
verbose=True source=COMMANDLINE
```

The exit code is 0.

### Example 2: The parent's environment variable beats the subcommand's default_map entry

```python
import click


@click.group(
    context_settings={
        "auto_envvar_prefix": "APP",
        "default_map": {"deploy": {"region": "from-map"}},
    }
)
@click.option("--region")
def cli(region):
    pass


@cli.command()
@click.option("--region", inherit_value=True)
@click.pass_context
def deploy(ctx, region):
    source = ctx.get_parameter_source("region")
    click.echo(f"region={region} source={source.name}")

```

Running `click.testing.CliRunner().invoke(cli, ["deploy"], env={"APP_REGION": "from-env"})` gives this `result.output` (the text ends with a newline):

```text
region=from-env source=ENVIRONMENT
```

The exit code is 0.

### Example 3: A value the parent prompted for is inherited, so the user is asked only once

```python
import click


@click.group()
@click.option("--name", prompt=True)
def cli(name):
    pass


@cli.command()
@click.option("--name", prompt=True, inherit_value=True)
@click.pass_context
def greet(ctx, name):
    source = ctx.get_parameter_source("name")
    click.echo(f"Hello {name} source={source.name}")

```

Running `click.testing.CliRunner().invoke(cli, ["greet"], input="bob\n")` gives this `result.output` (the text ends with a newline):

```text
Name: bob
Hello bob source=PROMPT
```

The exit code is 0.

### Example 4: The inherited value goes through the subcommand option's own type and fails there

```python
import click


@click.group()
@click.option("--level")
def cli(level):
    pass


@cli.command()
@click.option("--level", type=int, inherit_value=True)
def sub(level):
    click.echo(f"level={level!r}")

```

Running `click.testing.CliRunner().invoke(cli, ["--level", "abc", "sub"])` gives this `result.output` (the text ends with a newline):

```text
Usage: cli sub [OPTIONS]
Try 'cli sub --help' for help.

Error: Invalid value for '--level': 'abc' is not a valid integer.
```

The exit code is 2.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Support for `click.Argument`: the keyword is an option keyword only, and what happens when it is passed to an argument is not part of this task.
- Merging values across levels: `multiple` values are not concatenated and `count` values are not added; one candidate wins as a whole.
- Inheriting from a differently named parameter, from sibling subcommands, or from any ancestor other than the nearest one whose `params` holds the name.
- `Context.invoke(other_command)` and `Context.forward`: they keep filling missing parameters from the invoked command's own defaults and do not apply `inherit_value`.
- Offering the inherited value as the default shown in a prompt; the prompt keeps using the option's own default.
- Any change to help output, `to_info_dict()` keys, usage lines or shell completion; behaviour of inheriting options during shell completion (resilient parsing) is not specified.
- Combining `inherit_value` with several options that share one parameter name inside the same command (feature-switch groups) is not specified.
- A context-wide or command-wide switch that turns inheritance on for all options at once.
- Reshaping inherited values between incompatible declarations (for example a `multiple` parent value inherited by a single-value option); the value is handed to the inheriting option's type as it is.
- Documentation pages and changelog entries.
