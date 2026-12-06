# Add a `defer_prompts` context setting so options prompt only after every non-interactive parameter has been processed

## Background

Commands that mix prompting options (passwords, confirmations) with other inputs can make the user type an answer and only afterwards fail on an unrelated problem, such as a missing required option, a bad value from an environment variable, or a failing validation callback. Today parameters are processed eager-first, then in command-line order, then in declaration order, so a prompting option declared early asks its question before later parameters are checked. This task adds an opt-in context setting, `defer_prompts`, that child contexts inherit the same way they inherit `show_default`. When it is on, options that are about to prompt are processed last, after every parameter that resolves without interaction, so non-interactive errors surface before any prompt and a prompt's default or callback can use the values of all other parameters. With the setting off, which stays the default, the processing order is exactly what it is today.

## Requirements

- **R1.** GIVEN `click.Context` WHEN it is constructed THEN it accepts a new keyword argument `defer_prompts` (default `None`) and exposes the resolved value as the attribute `ctx.defer_prompts`, which is always a bool: `click.Context(cmd).defer_prompts is False`, `click.Context(cmd, defer_prompts=True).defer_prompts is True`. The key `"defer_prompts"` is accepted wherever context settings are accepted: `context_settings={"defer_prompts": True}` on `click.Command`, `click.Group`, `@click.command`, `@click.group`, and as an extra keyword to `Command.make_context`, `Command.main` and `CliRunner.invoke` (for example `cli.make_context("cli", [], defer_prompts=True).defer_prompts is True`).
- **R2.** GIVEN a command `cli` with `context_settings={"defer_prompts": True}` whose option `--password` (`prompt=True, hide_input=True`) is declared before option `--host` (`required=True`) WHEN it is invoked through `CliRunner` with no arguments and input `"secret\n"` THEN the missing option is reported before any prompt: the exit code is 2 and the output is exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Missing option '--host'.\n` (the text `Password` does not appear).
- **R3.** GIVEN `defer_prompts` is on WHEN a command's parameters are processed THEN the order has three tiers: (1) eager parameters, (2) non-eager parameters that are not deferred, (3) deferred options (options that are about to prompt, see the definition under `Context.defer_prompts`). Inside each tier today's rule is unchanged: parameters given on the command line first, in command-line order, then the others in declaration order. Example: options `--first` (`prompt=True`), `--second` (`prompt=True`) and `--plain` (`default="p"`, callback that echoes `plain=p` and returns the value), declared in that order, invoked with no arguments and input `"1\n2\n"`, produce output that starts with exactly `plain=p\nFirst: 1\nSecond: 2\n`; the command receives `first="1"`, `second="2"`, `plain="p"`, and `ctx.get_parameter_source("first")` is `click.core.ParameterSource.PROMPT`.
- **R4.** GIVEN the command from R2 but without the setting, or with `context_settings={"defer_prompts": False}` WHEN it is invoked with no arguments and input `"secret\n"` THEN the processing order is identical to today: the prompt is shown first and the error afterwards, the output is exactly `Password: \nUsage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Missing option '--host'.\n` and the exit code is 2.
- **R5.** GIVEN `defer_prompts` is on and an option `--a` that has `prompt=True` and a callback is declared before a plain option `--b` that has a callback WHEN `--a` does not actually need to prompt THEN `--a` is not deferred, no prompt is shown, and it keeps its normal position, so the callback of `--a` runs before the callback of `--b`. This holds (a) when `--a x` is given on the command line, (b) when `--a` is declared with `prompt_required=False` and a default, is not required, and is absent from the command line, and (c) when the context has `resilient_parsing=True` (for example `cli.make_context("cli", [], resilient_parsing=True)`), in which case no option is ever deferred.
- **R6.** GIVEN a command `cli` with `defer_prompts` on, option `-p/--password` (`prompt=True, prompt_required=False, hide_input=True`) and a required argument `name`, whose body echoes `f"{name}:{password}"` WHEN the option is used as a bare flag THEN it is deferred: (a) argv `["-p"]` with input `"secret\n"` gives exit code 2 and exactly `Usage: cli [OPTIONS] NAME\nTry 'cli --help' for help.\n\nError: Missing argument 'NAME'.\n` with no prompt (today the prompt comes first); (b) argv `["bob", "-p"]` with input `"secret\n"` gives exit code 0 and exactly `Password: \nbob:secret\n`. (c) Inside the deferred tier, bare-flag options come first: with `--alpha` (`prompt=True`) declared before `-b/--beta` (`prompt=True, prompt_required=False`), argv `["-b"]` and input `"B\nA\n"`, the output starts with exactly `Beta: B\nAlpha: A\n`.
- **R7.** GIVEN a command `cli` with `defer_prompts` on, option `--host` (`required=True`) declared before option `--early` (`prompt=True, is_eager=True`) WHEN it is invoked with no arguments and input `"x\n"` THEN the eager option keeps its eager position and still prompts before non-eager parameters are processed: the output is exactly `Early: x\nUsage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Missing option '--host'.\n` and the exit code is 2.
- **R8.** GIVEN a command `cli` with `defer_prompts` on, option `--token` (`prompt=True`, with a callback and a callable `default`) declared before a non-prompting option `--mode` (`default="x"`) whose callback raises `click.BadParameter("nope")` WHEN it is invoked with no arguments and input `"t\n"` THEN the failure is reported before any prompt: the exit code is 2, the output is exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Invalid value for '--mode': nope\n`, and neither the callback nor the callable default of `--token` has been called at all.
- **R9.** GIVEN `defer_prompts` is on WHEN environment variables are involved THEN (a) a prompting option whose environment variable (its `envvar`, or the variable derived from `auto_envvar_prefix`) holds a non-empty value is not deferred: it does not prompt, takes the value from the environment, reports `ParameterSource.ENVIRONMENT`, and keeps its normal position (its callback runs before the callback of a non-prompting option declared after it); if the variable is unset or empty the option prompts and is deferred. (b) A bad environment value of a non-prompting option is reported before any prompt: with `--token` (`prompt=True`) declared before `--count` (`type=int, envvar="APP_COUNT"`), no arguments and env `APP_COUNT=abc`, the exit code is 2 and the output is exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Invalid value for '--count': 'abc' is not a valid integer.\n`.
- **R10.** GIVEN `defer_prompts` is on WHEN the context has a `default_map` THEN (a) an entry for a prompting option does not prevent the prompt and does not prevent deferral (same as today's prompt rule): with `--name` (`prompt=True`) and `default_map={"name": "mapped"}`, the prompt reads exactly `Name [mapped]: ` and is shown after all non-deferred parameters were processed; answering with an empty line gives the value `"mapped"` with source `ParameterSource.PROMPT`. (b) A bad `default_map` value of a non-prompting option is reported before any prompt: with `--name` (`prompt=True`) declared before `--count` (`type=int`) and `default_map={"count": "abc"}`, invoking with no arguments gives exit code 2 and exactly `Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Invalid value for '--count': 'abc' is not a valid integer.\n`.
- **R11.** GIVEN `defer_prompts` is on WHEN a deferred option's callable `default` or its `callback` is invoked THEN `ctx.params` already holds the value of every non-deferred parameter that exposes its value, including parameters declared after the deferred option. Example: `--email` (`prompt=True`, `default` is a function returning `f"{click.get_current_context().params.get('user')}@example.com"`) declared before `--user` (`default="guest"`), invoked with no arguments and input `"\n"`: the prompt reads exactly `Email [guest@example.com]: ` and the command receives `email="guest@example.com"`. A callback on `--email` likewise finds `ctx.params["user"] == "guest"` every time it is called.
- **R12.** GIVEN a group `cli` with `context_settings={"defer_prompts": True}` and a subcommand `login` with option `-p/--password` (`prompt=True, prompt_required=False, hide_input=True`) and a required argument `name` WHEN `["login", "-p"]` is invoked with input `"secret\n"` THEN the subcommand's context inherits the setting (`ctx.defer_prompts is True` there, and `click.Context(sub, parent=parent_ctx).defer_prompts` equals the parent's value when the argument is omitted or `None`), the exit code is 2 and the output is exactly `Usage: cli login [OPTIONS] NAME\nTry 'cli login --help' for help.\n\nError: Missing argument 'NAME'.\n`. An explicit value on the child wins in both directions: if `login` declares `context_settings={"defer_prompts": False}` its context has `defer_prompts is False` and the same invocation shows `Password: ` before the error as today; a subcommand that declares `True` under a group without the setting defers its own prompts while the group's context keeps `False`.

## Public interface

- `click.Context(command, parent=None, info_name=None, obj=None, auto_envvar_prefix=None, default_map=None, terminal_width=None, max_content_width=None, resilient_parsing=False, allow_extra_args=None, allow_interspersed_args=None, ignore_unknown_options=None, help_option_names=None, token_normalize_func=None, color=None, show_default=None, defer_prompts: bool | None = None)`: New last keyword argument. `True` or `False` sets the value for this context. `None` (the default) means: take the parent context's `defer_prompts` if there is a parent, otherwise `False`. All existing arguments keep their position and meaning. Because command `context_settings` and the extra keywords of `Command.make_context`, `Command.main` and `CliRunner.invoke` are forwarded to the context constructor, `"defer_prompts"` is usable in all of those places.
- `Context.defer_prompts: bool`: Resolved setting for this context (never `None`). It is read when a command processes its parameters for this context. When it is `False`, processing order is unchanged from today. When it is `True`, the command's parameters are processed in three tiers: (1) eager parameters, (2) non-eager parameters that are not deferred, (3) deferred options; inside each tier today's order applies (parameters given on the command line first, in command-line order, then the rest in declaration order; note that positional arguments always count as given on the command line, even when missing, exactly as today).

An option is *deferred* when all of these hold: (i) `ctx.defer_prompts` is true and `ctx.resilient_parsing` is false; (ii) the option has a prompt (`Option.prompt` is not `None`) and `is_eager` is false; (iii) under Click's existing rules processing it would show its prompt, that is either (a) it was given on the command line as a bare flag without a value (possible only with `prompt_required=False`; an option with `multiple=True` never prompts this way), or (b) it was not given on the command line, no environment variable supplies a value for it (neither its `envvar` nor the `auto_envvar_prefix` variable; unset or empty means not supplied), and `required` or `prompt_required` is true. A static `default`, a callable `default` or a `default_map` entry never prevents the prompt and therefore never prevents deferral. Arguments are never deferred.

The set of deferred options is decided once per command, after that command's command line has been parsed and before any of its parameters (eager ones included) is processed. Deciding it has no side effects: it must not call a callable `default`, a callable `default_map` value or any callback, and must not read input. Each command in a group/subcommand chain is ordered independently using its own context's value.
- `click.Command(..., context_settings={"defer_prompts": True}) / @click.command(context_settings={"defer_prompts": True}) / @click.group(context_settings={"defer_prompts": True})`: Turns the setting on for the command's context and, through inheritance, for the contexts of all subcommands that do not set it themselves. A subcommand can override the inherited value with its own `context_settings={"defer_prompts": False}` (or `True`).

## Examples

### Example 1: A missing required option is reported before the password prompt

```python
import click


@click.command(context_settings={"defer_prompts": True})
@click.option("--password", prompt=True, hide_input=True)
@click.option("--host", required=True)
def cli(password, host):
    click.echo(f"{host}:{password}")

```

Running `click.testing.CliRunner().invoke(cli, [], input="secret\n")` gives this `result.output` (the text ends with a newline):

```text
Usage: cli [OPTIONS]
Try 'cli --help' for help.

Error: Missing option '--host'.
```

The exit code is 2.

### Example 2: A prompt default is computed from an option declared later whose value comes from an environment variable

```python
import click


def default_email():
    user = click.get_current_context().params.get("user")
    return f"{user}@example.com"


@click.command(context_settings={"defer_prompts": True})
@click.option("--email", prompt=True, default=default_email)
@click.option("--user", envvar="APP_USER", default="guest")
def cli(email, user):
    click.echo(f"{user} <{email}>")

```

Running `click.testing.CliRunner().invoke(cli, [], env={"APP_USER": "alice"}, input="\n")` gives this `result.output` (the text ends with a newline):

```text
Email [alice@example.com]: 
alice <alice@example.com>
```

The exit code is 0.

### Example 3: The setting is inherited by a subcommand and defers a bare-flag prompt behind a missing argument

```python
import click


@click.group(context_settings={"defer_prompts": True})
def cli():
    pass


@cli.command()
@click.option("-p", "--password", prompt=True, prompt_required=False, hide_input=True)
@click.argument("name")
def login(password, name):
    click.echo(f"{name}:{password}")

```

Running `click.testing.CliRunner().invoke(cli, ["login", "-p"], input="secret\n")` gives this `result.output` (the text ends with a newline):

```text
Usage: cli login [OPTIONS] NAME
Try 'cli login --help' for help.

Error: Missing argument 'NAME'.
```

The exit code is 2.

### Example 4: Non-prompting callbacks run first, an env-supplied prompting option is not deferred, and the source is still PROMPT

```python
import click


def seen(ctx, param, value):
    click.echo(f"{param.name}={value}")
    return value


@click.command(context_settings={"defer_prompts": True})
@click.option("--token", prompt=True)
@click.option("--region", default="eu", callback=seen)
@click.option("--user", prompt=True, envvar="APP_USER", callback=seen)
@click.pass_context
def cli(ctx, token, region, user):
    click.echo(f"token={token} ({ctx.get_parameter_source('token').name})")
    click.echo(f"user={user} ({ctx.get_parameter_source('user').name})")

```

Running `click.testing.CliRunner().invoke(cli, [], env={"APP_USER": "bob"}, input="t0k\n")` gives this `result.output` (the text ends with a newline):

```text
region=eu
user=bob
Token: t0k
token=t0k (PROMPT)
user=bob (ENVIRONMENT)
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Changing the default: `defer_prompts` stays off unless explicitly enabled, and with it off the processing order must be byte-for-byte what it is today.
- Changing how often a prompting option's callback, callable default or type conversion runs. Today these can run more than once for a prompted value; that is left as is, so nothing here specifies call counts for deferred options (only that they are not called at all before the deferred tier is reached).
- Adding the setting to `Context.to_info_dict()` output, to help text, or to shell completion; none of these change.
- A per-option switch (for example an `Option(defer=...)` argument), a new decorator, a command-line flag or an environment variable to toggle the behaviour.
- Deferring calls to `click.prompt()` or `click.confirm()` made by user code inside callbacks or command bodies; only the built-in option prompts are reordered.
- Deferring across commands: a group's own prompting options are still asked while the group is parsed, before the subcommand's parameters are looked at.
- Changing prompt text, prompt retry behaviour, `hide_input`, `confirmation_prompt`, abort handling, or the rules that decide whether an option prompts at all.
- Special handling for several options that share one parameter name, or for subclasses that override the option's value-resolution or prompting methods.
- Re-evaluating which options are deferred after a callback changes the environment or the context during processing.
