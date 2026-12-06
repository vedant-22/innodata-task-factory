# Add `Command.error_handler(*exc_types)` decorator to dispatch command callback exceptions to handlers along the context chain

## Background

Authors of larger command line tools want one place to turn application exceptions raised by command callbacks into friendly messages, exit codes or fallback results, instead of wrapping every callback in try/except. Today there is no hook between a callback raising and the top-level entry point handling the exception: anything that is not a Click exception simply propagates as a traceback. This feature adds a decorator on commands and groups that registers a handler function, called as `handler(ctx, exc)`, for one or more exception classes. When a command callback raises, Click looks for a handler on that command and then on the commands of its parent contexts, picks the most specific class match, and uses the handler's return value in place of the callback's return value. Handlers may also raise (for example a `ClickException` or `ctx.exit(3)`), and when nothing matches, behaviour is exactly what it is today.

## Requirements

- **R1.** GIVEN a command `cli` whose callback raises `ValueError("boom")` and a function `on_error` taking the two parameters `(ctx, exc)` that is registered by decorating it with `@cli.error_handler(ValueError)`, WHEN the command is run through `main()` (for example `CliRunner().invoke(cli)`), THEN `on_error` is called exactly once with two positional arguments: `ctx` is the `click.Context` of the command whose callback raised (`ctx.command is cli`, and `click.get_current_context()` called inside the handler returns that same object) and `exc` is the very exception instance that was raised. After the handler returns normally Click continues exactly as if the callback itself had returned the handler's return value: in standalone mode the exit code is 0, `result.exception is None` and Click prints nothing about the error; with `cli.main([], standalone_mode=False)` the call returns the handler's return value. The decorator returns the decorated function object unchanged (`on_error` is still the plain function, so decorators can be stacked and the same function can be registered on several commands).
- **R2.** GIVEN several handlers registered on the same command, WHEN its callback raises `exc`, THEN the handler is chosen by walking `type(exc).__mro__` in order and taking the first class that has a handler registered on that command. Example: with handlers for `Exception`, `LookupError` and `KeyError` on one command, `KeyError` goes to the `KeyError` handler, `IndexError` goes to the `LookupError` handler and `ValueError` goes to the `Exception` handler, regardless of registration order; only that one handler is called. `@cmd.error_handler(KeyError, ValueError)` registers the same function for both classes. Registering a handler for a class that already has one on the same command replaces the earlier handler (only the later one is called).
- **R3.** GIVEN nested commands (root group `cli`, optional sub-groups, leaf command `sub`), WHEN a callback raises, THEN lookup starts at the command whose callback raised and, only if that command has no matching handler, continues with `ctx.parent.command`, then its parent, up to the root; the first command that has any match (per R2) supplies the handler, and no other handler is called. The nearer command wins even when a farther one has a more specific class: if `sub` has a handler for `Exception` and `cli` has one for `ValueError`, a `ValueError` raised by `sub`'s callback goes to `sub`'s handler. A handler registered on a group therefore covers the callbacks of all commands invoked beneath it as well as the group's own callback, and it always receives the context of the failing command (for a failure in `sub`: `ctx.info_name == "sub"`, `ctx.command is sub`, `ctx.parent.command is cli`). A handler registered on `sub` is never used for exceptions raised by a sibling command's callback or by the parent group's own callback.
- **R4.** GIVEN a group with a result callback and a subcommand whose callback raises an exception that a handler (on the subcommand or on the group) handles by returning a value `v`, WHEN the group is run, THEN the result callback is called with `v` in place of the subcommand's return value (plus the group's parameters as usual) and `cli.main([...], standalone_mode=False)` returns what the result callback returns. When the failing callback is the group's own callback and the handler returns normally, processing continues as if the group callback had returned: the subcommand named on the command line is still invoked afterwards; with `invoke_without_command=True` and no subcommand given, the handler's return value is used as the group callback's return value (passed to the result callback, or returned by `main(standalone_mode=False)` when there is none). An exception raised by the result callback function itself is not dispatched to any handler and propagates as it does today.
- **R5.** GIVEN a group created with `chain=True`, a handler on the group that returns `"recovered"`, and subcommands `a` (returns `"a"`), `b` (raises a handled exception) and `c` (returns `"c"`), WHEN `cli a b c` is run, THEN the handler is called once with `b`'s context, `c` is still invoked afterwards, and the result list passed to the result callback (and returned by `main(standalone_mode=False)`) is `["a", "recovered", "c"]`. If the handler raises instead of returning, the chain stops: `c` is not invoked and the result callback is not called.
- **R6.** GIVEN a handler that raises, WHEN it is dispatched, THEN the exception raised by the handler propagates through Click's normal top-level handling and is never passed to another handler for that failure, neither to another handler on the same command nor to handlers on parent commands (for example a `ValueError` raised by `sub`'s handler is not given to a `ValueError` or `Exception` handler on the parent group). In standalone mode: a handler doing `raise click.ClickException("nope")` produces exactly `Error: nope\n` and exit code 1; a handler calling `ctx.exit(3)` produces exit code 3 and no additional output; any other exception propagates (with `CliRunner`, `result.exception` is that exception and `result.exit_code == 1`). With `standalone_mode=False` the `ClickException` is raised out of `main()` and `ctx.exit(3)` makes `main()` return `3`. A handler that re-raises the exception it received (`raise exc`) yields the same outcome as if no handler existed. If a handler raises a `click.UsageError` whose `ctx` is `None`, the failing command's context is attached to it just as for callbacks, so for a failing command `cli sub` a handler doing `raise click.UsageError("bad input")` produces `Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\nError: bad input\n` with exit code 2.
- **R7.** GIVEN handlers registered for `Exception` and `RuntimeError` on a command and on its parent group, WHEN the callback raises `click.exceptions.Exit` (for example via `ctx.exit(3)`), `click.Abort` (for example via `ctx.abort()`), a subclass of either, or a `BaseException` that is not an `Exception` (for example `KeyboardInterrupt` or `SystemExit`), THEN no handler is called and the outcome is identical to today: `ctx.exit(3)` gives exit code 3, `raise click.Abort()` prints `Aborted!\n` with exit code 1 in standalone mode. Likewise, WHEN the callback raises an `Exception` for which no command on the context chain has a matching handler (or no handlers are registered at all), THEN the original exception object propagates unchanged: `CliRunner().invoke(cli)` gives `result.exception` being that same instance and `result.exit_code == 1`, `CliRunner().invoke(cli, catch_exceptions=False)` and `cli.main([], standalone_mode=False)` raise it.
- **R8.** GIVEN handlers for `Exception` and `click.UsageError` registered on a command and on its parent groups, WHEN an error occurs outside a command callback while Click parses the command line (unknown option, missing argument, failed type conversion, an exception raised by a parameter's `callback=` function, an unknown subcommand, or a missing subcommand), THEN no handler is called and output and exit code are exactly as today, for example `cli --nope` still ends with `Error: No such option '--nope'.` and exit code 2, `--i=x` on an `int` option still ends with `Error: Invalid value for '--i': 'x' is not a valid integer.` and exit code 2, an unknown subcommand still reports `No such command 'unknown'.` with exit code 2, and a `ValueError` raised by a parameter callback still propagates as the original exception.
- **R9.** GIVEN a subcommand `sub` of group `cli` whose callback raises `click.UsageError("bad")` created without a context, and a handler registered for `click.UsageError` on `cli`, WHEN `cli sub` is run, THEN at the time the handler is called `exc.ctx` is already set to the context of the failing command (`exc.ctx is ctx`, `exc.ctx.command_path == "cli sub"`). If the handler re-raises it (`raise exc`), the standalone output is the standard usage error for the failing command: `Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\nError: bad\n` with exit code 2. If the handler returns normally instead, nothing of that is printed and the exit code is 0. `click.UsageError` and its subclasses raised by a callback are matched by the same MRO rule as any other exception (a handler for `click.ClickException` or `Exception` also receives them).
- **R10.** GIVEN a callback that registers a function with `ctx.call_on_close(f)` and a context manager with `ctx.with_resource(cm)` and then raises a handled exception, WHEN the command is run through `main()` (standalone or not, directly or as a subcommand, with the handler registered on the command itself or on a parent group), THEN the handler runs before the failing command's context is closed: while the handler executes neither `f` nor `cm.__exit__` has been called yet. After the handler returns normally both are called exactly once, and `cm.__exit__` receives `(None, None, None)` because the exception was handled. Example: a callback that registers `lambda: click.echo("closed")`, echoes `start` and raises, with a handler that echoes `handled`, prints `start\nhandled\nclosed\n`. If the handler raises instead, the cleanup functions still run exactly once.
- **R11.** GIVEN command `a` whose callback calls `ctx.invoke(b)` or `ctx.forward(b)` for another command `b` whose callback raises `ValueError`, with `ValueError` handlers registered on both `a` and `b`, WHEN `a` is run, THEN `b`'s handler is not called: the exception propagates out of `ctx.invoke(b)` / `ctx.forward(b)` into `a`'s callback like an ordinary function call. If `a`'s callback catches it with `try/except`, no handler is called at all. If it escapes `a`'s callback, it is dispatched once as a failure of `a`: lookup starts at `a` (then `a`'s parent contexts), the handler receives `a`'s context, and its return value replaces `a`'s return value.
- **R12.** GIVEN any command, WHEN `cmd.error_handler()` is called with no arguments, THEN it immediately raises `TypeError("error_handler() requires at least one exception class.")`. WHEN any argument is not a class deriving from `Exception`, or is `click.exceptions.Exit`, `click.Abort` or a subclass of either (examples: `cmd.error_handler(int)`, `cmd.error_handler("ValueError")`, `cmd.error_handler(KeyboardInterrupt)`, `cmd.error_handler(ValueError, click.Abort)`, and the bare form `@cmd.error_handler` applied directly to a function without parentheses), THEN the call immediately raises `TypeError("error_handler() only accepts Exception subclasses other than Exit and Abort.")`. The error is raised by the `error_handler(...)` call itself, before any function is decorated, and nothing is registered. Registration performs no other validation and has no effect on a command until one of its callbacks raises.

## Public interface

- `Command.error_handler(self, *exc_types: type[Exception]) -> Callable[[F], F]`: New method on `click.Command` (and therefore available on `click.Group` and `click.CommandCollection` and on objects created by `@click.command()` / `@click.group()`). Called with one or more `Exception` subclasses, it returns a decorator that registers the decorated function as the handler for those classes on this command and returns the function unchanged. The handler is called as `handler(ctx, exc)` with the `click.Context` of the command whose callback raised and the exception instance; its return value replaces the failing callback's return value, or it may raise. Usage: place `@cli.error_handler(ValueError, KeyError)` above a function that accepts the two positional parameters `(ctx, exc)`. Raises `TypeError` for no arguments or for arguments that are not `Exception` subclasses or are `Exit`/`Abort` (sub)classes.

## Examples

### Example 1: Handler on a single command runs before the context is closed and the command exits 0

```python
import click


@click.command()
@click.pass_context
def cli(ctx):
    ctx.call_on_close(lambda: click.echo("closed"))
    click.echo("start")
    raise ValueError("boom")


@cli.error_handler(ValueError)
def on_value_error(ctx, exc):
    click.echo(f"handled {type(exc).__name__}: {exc} in {ctx.command_path}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
start
handled ValueError: boom in cli
closed
```

The exit code is 0.

### Example 2: Group handler covers chained subcommands and its return value lands in the result list

```python
import click


@click.group(chain=True)
def cli():
    pass


@cli.error_handler(Exception)
def recover(ctx, exc):
    click.echo(f"group caught {type(exc).__name__} from {ctx.info_name}")
    return "recovered"


@cli.command()
def a():
    return "a"


@cli.command()
def b():
    raise KeyError("k")


@cli.command()
def c():
    return "c"


@cli.result_callback()
def done(results):
    click.echo(f"results: {results!r}")

```

Running `click.testing.CliRunner().invoke(cli, ["a", "b", "c"])` gives this `result.output` (the text ends with a newline):

```text
group caught KeyError from b
results: ['a', 'recovered', 'c']
```

The exit code is 0.

### Example 3: Most specific class in the exception's MRO wins and the handler sets the exit code

```python
import click


class AppError(Exception):
    pass


class NotFound(AppError):
    pass


@click.group()
def cli():
    pass


@cli.error_handler(Exception)
def on_any_error(ctx, exc):
    click.echo("generic handler")


@cli.error_handler(AppError)
def on_app_error(ctx, exc):
    raise click.ClickException(f"app error: {exc}")


@cli.error_handler(NotFound)
def on_not_found(ctx, exc):
    click.echo(f"not found: {exc}", err=True)
    ctx.exit(4)


@cli.command()
@click.argument("name")
def show(name):
    if name == "missing":
        raise NotFound(name)
    raise AppError(name)

```

Running `click.testing.CliRunner().invoke(cli, ["show", "missing"])` gives this `result.output` (the text ends with a newline):

```text
not found: missing
```

The exit code is 4.

### Example 4: UsageError from a callback already carries its context; re-raising gives the standard usage error

```python
import click


@click.group(context_settings={"terminal_width": 80})
def cli():
    pass


@cli.error_handler(click.UsageError)
def on_usage_error(ctx, exc):
    click.echo(f"usage problem in {exc.ctx.command_path}")
    raise exc


@cli.command()
@click.option("--n", type=int, default=0)
def sub(n):
    if n < 0:
        raise click.UsageError("n must not be negative")
    click.echo(n)

```

Running `click.testing.CliRunner().invoke(cli, ["sub", "--n=-1"])` gives this `result.output` (the text ends with a newline):

```text
usage problem in cli sub
Usage: cli sub [OPTIONS]
Try 'cli sub --help' for help.

Error: n must not be negative
```

The exit code is 2.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Dispatching errors that do not come from a command callback: errors raised while parsing the command line, by parameter callbacks or type conversion, by a group's result callback, or by functions registered with call_on_close / with_resource.
- Any other way to register handlers: no constructor argument on Command or Group, no keyword on @click.command / @click.group, no module-level click.error_handler decorator, no API to remove or list handlers, and no new public attribute exposing the registry.
- Changes to how main() treats exceptions that reach it (ClickException display, Exit, Abort, EOFError / KeyboardInterrupt handling and exit codes stay as they are).
- Showing handlers in help output, to_info_dict() or shell completion; these are unchanged.
- Matching by isinstance or virtual subclasses (abc registration); matching uses only the classes in type(exc).__mro__.
- Consulting handlers registered on the source groups of a CommandCollection or on any command that is not on the failing context's parent chain.
- Behaviour when Command.invoke(ctx) is called manually on a context that Click's main() did not enter, and support for async handlers.
- Documentation pages and changelog wording.
