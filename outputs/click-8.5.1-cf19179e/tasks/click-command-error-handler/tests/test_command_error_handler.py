"""Acceptance tests for ``Command.error_handler(*exc_types)``."""

import inspect

import pytest

import click

USAGE_ERROR_HINT = "Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\n"


def test_handler_called_once_with_failing_context_and_exception(runner):
    """R1: handler(ctx, exc) is called once positionally; its value replaces the callback's."""
    raised = []
    calls = []

    @click.command()
    def cli():
        exc = ValueError("boom")
        raised.append(exc)
        raise exc

    def on_error(*args, **kwargs):
        calls.append((args, kwargs, click.get_current_context()))
        return "fallback"

    assert cli.error_handler(ValueError)(on_error) is on_error

    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.exception is None
    assert result.output == ""
    assert len(calls) == 1
    args, kwargs, current = calls[0]
    assert kwargs == {}
    assert len(args) == 2
    ctx, exc = args
    assert isinstance(ctx, click.Context)
    assert ctx.command is cli
    assert current is ctx
    assert exc is raised[-1]

    calls.clear()
    assert cli.main([], prog_name="cli", standalone_mode=False) == "fallback"
    assert len(calls) == 1
    assert calls[0][0][1] is raised[-1]


def test_decorator_returns_plain_function_for_stacking_and_reuse():
    """R1, R2: the decorator returns the function unchanged, so it stacks and is reusable."""
    seen = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def one():
        raise KeyError("k")

    @cli.command()
    def two():
        raise ValueError("v")

    @cli.command()
    @click.argument("kind")
    def three(kind):
        if kind == "type":
            raise TypeError("t")
        raise ZeroDivisionError("z")

    def shared(ctx, exc):
        seen.append(("shared", ctx.command.name, type(exc)))
        return f"shared {ctx.command.name}"

    assert two.error_handler(ValueError)(shared) is shared
    assert one.error_handler(KeyError)(shared) is shared

    @three.error_handler(TypeError)
    @three.error_handler(ZeroDivisionError)
    def stacked(ctx, exc):
        seen.append(("stacked", ctx.command.name, type(exc)))
        return "stacked"

    assert inspect.isfunction(stacked)
    assert stacked.__name__ == "stacked"

    assert cli.main(["one"], prog_name="cli", standalone_mode=False) == "shared one"
    assert cli.main(["two"], prog_name="cli", standalone_mode=False) == "shared two"
    assert (
        cli.main(["three", "type"], prog_name="cli", standalone_mode=False)
        == "stacked"
    )
    assert (
        cli.main(["three", "zero"], prog_name="cli", standalone_mode=False)
        == "stacked"
    )
    assert seen == [
        ("shared", "one", KeyError),
        ("shared", "two", ValueError),
        ("stacked", "three", TypeError),
        ("stacked", "three", ZeroDivisionError),
    ]


@pytest.mark.parametrize("order", ["generic_first", "specific_first"])
@pytest.mark.parametrize(
    ("raised_name", "expected"),
    [
        ("KeyError", "KeyError"),
        ("IndexError", "LookupError"),
        ("ValueError", "Exception"),
    ],
)
def test_most_specific_class_in_mro_wins(raised_name, expected, order):
    """R2: the first class in type(exc).__mro__ with a handler wins, regardless of order."""
    exc_types = {"KeyError": KeyError, "IndexError": IndexError, "ValueError": ValueError}
    calls = []

    @click.command()
    def cli():
        raise exc_types[raised_name]("x")

    def make_handler(name):
        def handler(ctx, exc):
            calls.append(name)
            return name

        return handler

    classes = [Exception, LookupError, KeyError]
    if order == "specific_first":
        classes.reverse()

    for cls in classes:
        cli.error_handler(cls)(make_handler(cls.__name__))

    assert cli.main([], prog_name="cli", standalone_mode=False) == expected
    assert calls == [expected]


def test_example_most_specific_handler_sets_exit_code(runner):
    """R2, R6: Example 3, NotFound goes to its handler (exit 4); AppError becomes a ClickException."""

    class AppError(Exception):
        pass

    class NotFound(AppError):
        pass

    generic = []

    @click.group()
    def cli():
        pass

    @cli.error_handler(Exception)
    def on_any_error(ctx, exc):
        generic.append(exc)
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

    result = runner.invoke(cli, ["show", "missing"])
    assert result.output == "not found: missing\n"
    assert result.exit_code == 4

    result = runner.invoke(cli, ["show", "other"])
    assert result.output == "Error: app error: other\n"
    assert result.exit_code == 1
    assert generic == []


def test_multiple_classes_and_replacement():
    """R2: one call can register several classes; re-registering a class replaces it."""
    calls = []

    @click.command()
    @click.argument("kind")
    def cli(kind):
        raise {"key": KeyError, "value": ValueError, "type": TypeError}[kind]("x")

    @cli.error_handler(KeyError, ValueError)
    def both(ctx, exc):
        calls.append(("both", type(exc)))
        return "both"

    @cli.error_handler(TypeError)
    def first(ctx, exc):
        calls.append(("first", type(exc)))
        return "first"

    @cli.error_handler(TypeError)
    def second(ctx, exc):
        calls.append(("second", type(exc)))
        return "second"

    assert cli.main(["key"], prog_name="cli", standalone_mode=False) == "both"
    assert cli.main(["value"], prog_name="cli", standalone_mode=False) == "both"
    assert cli.main(["type"], prog_name="cli", standalone_mode=False) == "second"
    assert calls == [("both", KeyError), ("both", ValueError), ("second", TypeError)]

    @cli.error_handler(ValueError)
    def third(ctx, exc):
        calls.append(("third", type(exc)))
        return "third"

    calls.clear()
    assert cli.main(["value"], prog_name="cli", standalone_mode=False) == "third"
    assert cli.main(["key"], prog_name="cli", standalone_mode=False) == "both"
    assert calls == [("third", ValueError), ("both", KeyError)]


def test_group_handler_receives_failing_subcommand_context(runner):
    """R3: a group handler covers its subcommand and receives the subcommand's context."""
    seen = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        raise ValueError("x")

    @cli.error_handler(ValueError)
    def on_error(ctx, exc):
        seen.append(ctx)
        return "handled"

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert result.exception is None
    assert len(seen) == 1
    ctx = seen[0]
    assert ctx.info_name == "sub"
    assert ctx.command is sub
    assert ctx.parent.command is cli

    assert cli.main(["sub"], prog_name="cli", standalone_mode=False) == "handled"
    assert len(seen) == 2


def test_nearest_command_with_a_match_wins():
    """R3: sub's Exception handler beats a more specific ValueError handler on the parent."""
    calls = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        raise ValueError("x")

    @sub.error_handler(Exception)
    def on_sub(ctx, exc):
        calls.append("sub")
        return "sub handler"

    @cli.error_handler(ValueError)
    def on_cli(ctx, exc):
        calls.append("cli")
        return "cli handler"

    assert cli.main(["sub"], prog_name="cli", standalone_mode=False) == "sub handler"
    assert calls == ["sub"]


def test_lookup_walks_parent_contexts_up_to_the_root():
    """R2, R3: without a match on the failing command, lookup moves up parent by parent."""
    calls = []

    @click.group()
    def cli():
        pass

    @cli.group()
    def grp():
        pass

    @grp.command()
    @click.argument("kind")
    def leaf(kind):
        raise {"key": KeyError, "value": ValueError}[kind]("x")

    def make_handler(name):
        def handler(ctx, exc):
            calls.append((name, ctx))
            return name

        return handler

    leaf.error_handler(TypeError)(make_handler("leaf"))
    grp.error_handler(KeyError)(make_handler("grp"))
    cli.error_handler(ValueError)(make_handler("cli"))
    cli.error_handler(Exception)(make_handler("cli-any"))

    assert (
        cli.main(["grp", "leaf", "value"], prog_name="cli", standalone_mode=False)
        == "cli"
    )
    assert (
        cli.main(["grp", "leaf", "key"], prog_name="cli", standalone_mode=False)
        == "grp"
    )
    assert [name for name, _ in calls] == ["cli", "grp"]
    for _, ctx in calls:
        assert ctx.command is leaf
        assert ctx.info_name == "leaf"
        assert ctx.parent.command is grp
        assert ctx.parent.parent.command is cli


def test_subcommand_handler_not_used_for_sibling_or_parent_callback(runner):
    """R3: a handler on sub ignores failures of a sibling command and of the parent group."""
    calls = []
    raised = []

    @click.group()
    @click.option("--fail", is_flag=True)
    def cli(fail):
        if fail:
            exc = ValueError("group")
            raised.append(exc)
            raise exc

    @cli.command()
    def sub():
        return "sub"

    @cli.command()
    def other():
        exc = ValueError("other")
        raised.append(exc)
        raise exc

    @sub.error_handler(ValueError)
    def on_sub(ctx, exc):
        calls.append(exc)
        return "handled"

    result = runner.invoke(cli, ["other"])
    assert result.exit_code == 1
    assert result.exception is raised[-1]

    result = runner.invoke(cli, ["--fail", "sub"])
    assert result.exit_code == 1
    assert result.exception is raised[-1]

    assert calls == []


@pytest.mark.parametrize("where", ["subcommand", "group"])
def test_result_callback_receives_handler_value(where):
    """R4: the result callback gets the handler's value plus the group's parameters."""
    received = []

    @click.group()
    @click.option("--x", default="1")
    def cli(x):
        pass

    @cli.command()
    def sub():
        raise ValueError("x")

    @cli.result_callback()
    def process(value, x):
        received.append((value, x))
        return ("processed", value, x)

    target = sub if where == "subcommand" else cli

    @target.error_handler(ValueError)
    def on_error(ctx, exc):
        return "v"

    rv = cli.main(["--x", "2", "sub"], prog_name="cli", standalone_mode=False)
    assert received == [("v", "2")]
    assert rv == ("processed", "v", "2")


def test_group_callback_failure_is_handled_and_subcommand_still_runs(runner):
    """R3, R4: a group handler covers the group's own callback; the subcommand still runs."""
    calls = []

    @click.group()
    def cli():
        raise ValueError("group failed")

    @cli.command()
    def sub():
        click.echo("sub ran")
        return "sub value"

    @sub.error_handler(ValueError)
    def on_sub(ctx, exc):
        calls.append("sub handler")

    @cli.error_handler(ValueError)
    def on_cli(ctx, exc):
        calls.append(ctx.command)
        return "ignored"

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert result.exception is None
    assert result.output == "sub ran\n"
    assert calls == [cli]

    calls.clear()
    assert cli.main(["sub"], prog_name="cli", standalone_mode=False) == "sub value"
    assert calls == [cli]


@pytest.mark.parametrize(
    "with_result_callback",
    [True, False],
    ids=["result_callback", "no_result_callback"],
)
def test_invoke_without_command_uses_handler_value(with_result_callback):
    """R4: with invoke_without_command and no subcommand, the handler's value is the group's."""
    received = []

    @click.group(invoke_without_command=True)
    def cli():
        raise ValueError("x")

    @cli.command()
    def sub():
        received.append("sub ran")

    @cli.error_handler(ValueError)
    def on_error(ctx, exc):
        return "v"

    if with_result_callback:

        @cli.result_callback()
        def process(value):
            received.append(value)
            return ("processed", value)

    rv = cli.main([], prog_name="cli", standalone_mode=False)
    if with_result_callback:
        assert received == ["v"]
        assert rv == ("processed", "v")
    else:
        assert received == []
        assert rv == "v"


def test_result_callback_exception_is_not_dispatched(runner):
    """R4: an exception raised by the result callback itself reaches no handler."""
    calls = []
    raised = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        return "s"

    @cli.result_callback()
    def process(value):
        exc = ValueError("result callback failed")
        raised.append(exc)
        raise exc

    @cli.error_handler(Exception)
    def on_cli(ctx, exc):
        calls.append("cli")

    @sub.error_handler(Exception)
    def on_sub(ctx, exc):
        calls.append("sub")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 1
    assert result.exception is raised[-1]
    assert calls == []


def test_chain_example_handler_value_lands_in_result_list(runner):
    """R5: Example 2, chained b is recovered, c still runs, results hold the handler value."""
    seen = []
    invoked = []

    @click.group(chain=True)
    def cli():
        pass

    @cli.error_handler(Exception)
    def recover(ctx, exc):
        seen.append(ctx)
        click.echo(f"group caught {type(exc).__name__} from {ctx.info_name}")
        return "recovered"

    @cli.command()
    def a():
        invoked.append("a")
        return "a"

    @cli.command()
    def b():
        invoked.append("b")
        raise KeyError("k")

    @cli.command()
    def c():
        invoked.append("c")
        return "c"

    @cli.result_callback()
    def done(results):
        click.echo(f"results: {results!r}")
        return results

    result = runner.invoke(cli, ["a", "b", "c"])
    assert result.output == (
        "group caught KeyError from b\nresults: ['a', 'recovered', 'c']\n"
    )
    assert result.exit_code == 0
    assert invoked == ["a", "b", "c"]
    assert len(seen) == 1
    assert seen[0].command is b
    assert seen[0].info_name == "b"

    rv = cli.main(["a", "b", "c"], prog_name="cli", standalone_mode=False)
    assert rv == ["a", "recovered", "c"]


def test_chain_stops_when_handler_raises(runner):
    """R5, R6: if the handler raises, later chained commands and the result callback are skipped."""
    invoked = []
    results_seen = []

    @click.group(chain=True)
    def cli():
        pass

    @cli.error_handler(Exception)
    def stop(ctx, exc):
        raise click.ClickException("stop")

    @cli.command()
    def a():
        invoked.append("a")
        return "a"

    @cli.command()
    def b():
        invoked.append("b")
        raise KeyError("k")

    @cli.command()
    def c():
        invoked.append("c")
        return "c"

    @cli.result_callback()
    def done(results):
        results_seen.append(results)

    result = runner.invoke(cli, ["a", "b", "c"])
    assert result.exit_code == 1
    assert "Error: stop" in result.output
    assert invoked == ["a", "b"]
    assert results_seen == []


def test_handler_raising_click_exception_is_shown(runner):
    """R6: a ClickException from a handler prints 'Error: nope' (exit 1) or leaves main()."""
    raised = []

    @click.command()
    def cli():
        raise ValueError("boom")

    @cli.error_handler(ValueError)
    def on_error(ctx, exc):
        err = click.ClickException("nope")
        raised.append(err)
        raise err

    result = runner.invoke(cli, [])
    assert result.output == "Error: nope\n"
    assert result.exit_code == 1

    with pytest.raises(click.ClickException) as excinfo:
        cli.main([], prog_name="cli", standalone_mode=False)
    assert excinfo.value is raised[-1]


def test_handler_calling_ctx_exit_sets_exit_code(runner):
    """R6: ctx.exit(3) in a handler exits with code 3 and no extra output; main() returns 3."""

    @click.command()
    def cli():
        raise ValueError("boom")

    @cli.error_handler(ValueError)
    def on_error(ctx, exc):
        ctx.exit(3)

    result = runner.invoke(cli, [])
    assert result.exit_code == 3
    assert result.output == ""

    assert cli.main([], prog_name="cli", standalone_mode=False) == 3


def test_exception_raised_by_handler_is_not_dispatched_again(runner):
    """R6: an exception raised by a handler goes to no other handler, here or on parents."""
    calls = []
    raised = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        raise KeyError("k")

    @sub.error_handler(KeyError)
    def first(ctx, exc):
        calls.append("first")
        new = ValueError("from handler")
        raised.append(new)
        raise new

    def make_handler(label):
        def handler(ctx, exc):
            calls.append(label)
            return label

        return handler

    sub.error_handler(ValueError)(make_handler("sub ValueError"))
    sub.error_handler(Exception)(make_handler("sub Exception"))
    cli.error_handler(ValueError)(make_handler("cli ValueError"))
    cli.error_handler(Exception)(make_handler("cli Exception"))

    result = runner.invoke(cli, ["sub"])
    assert calls == ["first"]
    assert result.exit_code == 1
    assert result.exception is raised[-1]

    calls.clear()
    with pytest.raises(ValueError) as excinfo:
        cli.main(["sub"], prog_name="cli", standalone_mode=False)
    assert excinfo.value is raised[-1]
    assert calls == ["first"]


@pytest.mark.parametrize("kind", ["value_error", "click_exception", "usage_error"])
def test_reraising_handler_behaves_like_no_handler(runner, kind):
    """R6: a handler that does `raise exc` gives the same outcome as having no handler."""

    def build(with_handler):
        raised = []
        calls = []

        @click.group(context_settings={"terminal_width": 80})
        def cli():
            pass

        @cli.command()
        def sub():
            if kind == "value_error":
                exc = ValueError("boom")
            elif kind == "click_exception":
                exc = click.ClickException("boom")
            else:
                exc = click.UsageError("boom")
            raised.append(exc)
            raise exc

        if with_handler:

            @cli.error_handler(Exception)
            def on_error(ctx, exc):
                calls.append(exc)
                raise exc

        return cli, raised, calls

    baseline, _, _ = build(with_handler=False)
    expected = runner.invoke(baseline, ["sub"])

    cli, raised, calls = build(with_handler=True)
    result = runner.invoke(cli, ["sub"])

    assert len(calls) == 1
    assert calls[0] is raised[0]
    assert result.exit_code == expected.exit_code
    assert result.output == expected.output
    if kind == "value_error":
        assert result.exception is raised[0]
        assert result.exit_code == 1
    elif kind == "click_exception":
        assert result.output == "Error: boom\n"
        assert result.exit_code == 1
    else:
        assert result.output == USAGE_ERROR_HINT + "Error: boom\n"
        assert result.exit_code == 2


@pytest.mark.parametrize("where", ["subcommand", "group"])
def test_usage_error_from_handler_gets_failing_context(runner, where):
    """R6: a context-less UsageError raised by a handler gets the failing command's context."""

    @click.group(context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command()
    def sub():
        raise ValueError("x")

    target = sub if where == "subcommand" else cli

    @target.error_handler(ValueError)
    def on_error(ctx, exc):
        raise click.UsageError("bad input")

    result = runner.invoke(cli, ["sub"])
    assert result.output == (
        "Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\n"
        "Error: bad input\n"
    )
    assert result.exit_code == 2


@pytest.mark.parametrize(
    "action",
    [
        "ctx_exit",
        "exit_subclass",
        "raise_abort",
        "ctx_abort",
        "abort_subclass",
        "keyboard_interrupt",
        "system_exit",
    ],
)
def test_exit_abort_and_base_exceptions_bypass_handlers(runner, action):
    """R7: Exit, Abort, their subclasses and non-Exception BaseExceptions skip all handlers."""

    class MyExit(click.exceptions.Exit):
        pass

    class MyAbort(click.Abort):
        pass

    def build(with_handlers):
        calls = []

        @click.group()
        def cli():
            pass

        @cli.command()
        @click.pass_context
        def sub(ctx):
            if action == "ctx_exit":
                ctx.exit(3)
            elif action == "exit_subclass":
                raise MyExit(5)
            elif action == "raise_abort":
                raise click.Abort()
            elif action == "ctx_abort":
                ctx.abort()
            elif action == "abort_subclass":
                raise MyAbort()
            elif action == "keyboard_interrupt":
                raise KeyboardInterrupt()
            else:
                raise SystemExit(7)

        if with_handlers:

            def record(ctx, exc):
                calls.append(exc)
                return "handled"

            for command in (cli, sub):
                command.error_handler(Exception)(record)
                command.error_handler(RuntimeError)(record)

        return cli, calls

    baseline, _ = build(with_handlers=False)
    expected = runner.invoke(baseline, ["sub"])

    cli, calls = build(with_handlers=True)
    result = runner.invoke(cli, ["sub"])

    assert calls == []
    assert result.exit_code == expected.exit_code
    assert result.output == expected.output
    if action == "ctx_exit":
        assert result.exit_code == 3
    if action in ("raise_abort", "ctx_abort"):
        assert result.output == "Aborted!\n"
        assert result.exit_code == 1


def test_unmatched_exception_propagates_unchanged(runner):
    """R7: an exception no command on the chain handles propagates as the same object."""
    calls = []
    raised = []

    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        exc = ValueError("unhandled")
        raised.append(exc)
        raise exc

    @sub.error_handler(KeyError)
    def on_sub(ctx, exc):
        calls.append("sub")

    @cli.error_handler(KeyError, TypeError)
    def on_cli(ctx, exc):
        calls.append("cli")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 1
    assert result.exception is raised[-1]

    with pytest.raises(ValueError) as excinfo:
        runner.invoke(cli, ["sub"], catch_exceptions=False)
    assert excinfo.value is raised[-1]

    with pytest.raises(ValueError) as excinfo:
        cli.main(["sub"], prog_name="cli", standalone_mode=False)
    assert excinfo.value is raised[-1]

    assert calls == []


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--nope"], "Error: No such option '--nope'."),
        (["sub", "x", "--nope"], "Error: No such option '--nope'."),
        (["sub"], None),
        (
            ["sub", "x", "--i=x"],
            "Error: Invalid value for '--i': 'x' is not a valid integer.",
        ),
        (["sub", "x", "--cb=1"], None),
        (["unknown"], "No such command 'unknown'."),
        ([], None),
    ],
    ids=[
        "unknown_option",
        "unknown_sub_option",
        "missing_argument",
        "bad_int",
        "param_callback",
        "unknown_command",
        "missing_command",
    ],
)
def test_parse_errors_are_not_dispatched(runner, args, expected):
    """R8: errors raised while parsing the command line never reach a handler."""

    def build(with_handlers):
        calls = []
        raised = []

        def explode(ctx, param, value):
            if value is not None:
                exc = ValueError("param callback failed")
                raised.append(exc)
                raise exc
            return value

        @click.group(no_args_is_help=False, context_settings={"terminal_width": 80})
        def cli():
            pass

        @cli.command()
        @click.argument("name")
        @click.option("--i", type=int)
        @click.option("--cb", callback=explode)
        def sub(name, i, cb):
            calls.append("sub callback")

        if with_handlers:

            def make_handler(label):
                def handler(ctx, exc):
                    calls.append(label)
                    return label

                return handler

            for command in (cli, sub):
                command.error_handler(Exception)(make_handler("Exception"))
                command.error_handler(click.UsageError)(make_handler("UsageError"))

        return cli, calls, raised

    baseline, _, _ = build(with_handlers=False)
    before = runner.invoke(baseline, args)

    cli, calls, raised = build(with_handlers=True)
    result = runner.invoke(cli, args)

    assert calls == []
    assert result.exit_code == before.exit_code
    assert result.output == before.output
    assert result.exit_code != 0
    if expected is not None:
        assert expected in result.output
        assert result.exit_code == 2
    if raised:
        assert result.exception is raised[-1]
        assert result.exit_code == 1


def test_example_usage_error_carries_context_and_reraises(runner):
    """R9: Example 4, the UsageError already has the failing context; re-raise shows usage."""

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

    result = runner.invoke(cli, ["sub", "--n=-1"])
    assert result.output == (
        "usage problem in cli sub\n"
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: n must not be negative\n"
    )
    assert result.exit_code == 2


@pytest.mark.parametrize("handled_class", ["UsageError", "ClickException", "Exception"])
@pytest.mark.parametrize("mode", ["reraise", "return"])
def test_usage_error_from_callback_has_context_before_handler(
    runner, handled_class, mode
):
    """R9: exc.ctx is the failing context at handler time; UsageError matches by MRO."""
    classes = {
        "UsageError": click.UsageError,
        "ClickException": click.ClickException,
        "Exception": Exception,
    }
    seen = []

    @click.group(context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command()
    def sub():
        raise click.UsageError("bad")

    @cli.error_handler(classes[handled_class])
    def on_error(ctx, exc):
        seen.append((ctx, exc, exc.ctx, exc.ctx.command_path))
        if mode == "reraise":
            raise exc
        return None

    result = runner.invoke(cli, ["sub"])
    assert len(seen) == 1
    ctx, exc, exc_ctx, path = seen[0]
    assert isinstance(exc, click.UsageError)
    assert exc_ctx is ctx
    assert ctx.command is sub
    assert path == "cli sub"
    if mode == "reraise":
        assert result.output == (
            "Usage: cli sub [OPTIONS]\nTry 'cli sub --help' for help.\n\nError: bad\n"
        )
        assert result.exit_code == 2
    else:
        assert result.output == ""
        assert result.exit_code == 0


def test_example_handler_runs_before_context_is_closed(runner):
    """R1, R10: Example 1, the handler runs after the callback and before call_on_close."""

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.call_on_close(lambda: click.echo("closed"))
        click.echo("start")
        raise ValueError("boom")

    @cli.error_handler(ValueError)
    def on_value_error(ctx, exc):
        click.echo(f"handled {type(exc).__name__}: {exc} in {ctx.command_path}")

    result = runner.invoke(cli, [])
    assert result.output == "start\nhandled ValueError: boom in cli\nclosed\n"
    assert result.exit_code == 0


@pytest.mark.parametrize(
    "standalone", [True, False], ids=["standalone", "not_standalone"]
)
@pytest.mark.parametrize("where", ["subcommand", "group"])
def test_cleanup_runs_after_handler_returns(runner, standalone, where):
    """R10: call_on_close and with_resource run once after the handler; __exit__ sees no error."""
    events = []

    class Resource:
        def __enter__(self):
            events.append("enter")
            return self

        def __exit__(self, *exc_info):
            events.append(("exit", exc_info))
            return None

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.pass_context
    def sub(ctx):
        ctx.call_on_close(lambda: events.append("closed"))
        ctx.with_resource(Resource())
        raise ValueError("boom")

    target = sub if where == "subcommand" else cli

    @target.error_handler(ValueError)
    def on_error(ctx, exc):
        events.append("handler")
        return "handled"

    if standalone:
        result = runner.invoke(cli, ["sub"])
        assert result.exit_code == 0
        assert result.exception is None
    else:
        assert cli.main(["sub"], prog_name="cli", standalone_mode=False) == "handled"

    assert events[:2] == ["enter", "handler"]
    assert events.count("closed") == 1
    exits = [event for event in events if isinstance(event, tuple)]
    assert exits == [("exit", (None, None, None))]
    assert len(events) == 4


@pytest.mark.parametrize("how", ["click_exception", "ctx_exit", "other_exception"])
def test_cleanup_runs_once_when_handler_raises(runner, how):
    """R10: cleanup waits for the handler and still runs exactly once if the handler raises."""
    events = []

    class Resource:
        def __enter__(self):
            events.append("enter")
            return self

        def __exit__(self, *exc_info):
            events.append(("exit", exc_info))
            return None

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.pass_context
    def sub(ctx):
        ctx.call_on_close(lambda: events.append("closed"))
        ctx.with_resource(Resource())
        raise ValueError("boom")

    @cli.error_handler(ValueError)
    def on_error(ctx, exc):
        events.append("handler")
        if how == "click_exception":
            raise click.ClickException("nope")
        if how == "ctx_exit":
            ctx.exit(3)
        raise RuntimeError("handler failed")

    result = runner.invoke(cli, ["sub"])
    expected_code = {"click_exception": 1, "ctx_exit": 3, "other_exception": 1}[how]
    assert result.exit_code == expected_code
    assert events[:2] == ["enter", "handler"]
    assert events.count("closed") == 1
    assert len([event for event in events if isinstance(event, tuple)]) == 1


@pytest.mark.parametrize("how", ["invoke", "forward"])
@pytest.mark.parametrize("handler_on", ["caller", "parent"])
def test_failure_inside_ctx_invoke_belongs_to_the_caller(how, handler_on):
    """R11: an exception escaping ctx.invoke/forward(b) is handled as a's failure, not b's."""
    calls = []

    @click.command()
    def b():
        raise ValueError("from b")

    @b.error_handler(ValueError)
    def on_b(ctx, exc):
        calls.append(("b", ctx, str(exc)))
        return "b handled"

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.pass_context
    def a(ctx):
        getattr(ctx, how)(b)
        return "a finished"

    target = a if handler_on == "caller" else cli

    @target.error_handler(ValueError)
    def on_a(ctx, exc):
        calls.append(("a", ctx, str(exc)))
        return "a handled"

    assert cli.main(["a"], prog_name="cli", standalone_mode=False) == "a handled"
    assert len(calls) == 1
    name, ctx, message = calls[0]
    assert name == "a"
    assert ctx.command is a
    assert message == "from b"


@pytest.mark.parametrize("how", ["invoke", "forward"])
def test_failure_caught_by_caller_reaches_no_handler(runner, how):
    """R11: if a's callback catches the error from ctx.invoke/forward(b), no handler runs."""
    calls = []
    raised = []
    caught = []

    @click.command()
    def b():
        exc = ValueError("from b")
        raised.append(exc)
        raise exc

    @b.error_handler(ValueError)
    def on_b(ctx, exc):
        calls.append("b")
        return "b handled"

    @click.command()
    @click.pass_context
    def a(ctx):
        try:
            getattr(ctx, how)(b)
        except ValueError as e:
            caught.append(e)
            click.echo("caught")
        return "a finished"

    @a.error_handler(ValueError)
    def on_a(ctx, exc):
        calls.append("a")
        return "a handled"

    result = runner.invoke(a, [])
    assert result.exit_code == 0
    assert result.output == "caught\n"
    assert calls == []
    assert len(caught) == 1
    assert caught[0] is raised[0]

    assert a.main([], prog_name="a", standalone_mode=False) == "a finished"
    assert calls == []


@pytest.mark.parametrize(
    "case",
    [
        "no_arguments",
        "int",
        "string",
        "keyboard_interrupt",
        "base_exception",
        "exception_instance",
        "value_error_and_abort",
        "exit",
        "abort",
        "exit_subclass",
        "abort_subclass",
        "bare_decorator",
    ],
)
def test_error_handler_rejects_invalid_arguments(case):
    """R12: invalid error_handler() arguments raise TypeError at once and register nothing."""

    class MyExit(click.exceptions.Exit):
        pass

    class MyAbort(click.Abort):
        pass

    def handler(ctx, exc):
        return "handled"

    cases = {
        "no_arguments": (),
        "int": (int,),
        "string": ("ValueError",),
        "keyboard_interrupt": (KeyboardInterrupt,),
        "base_exception": (BaseException,),
        "exception_instance": (ValueError("x"),),
        "value_error_and_abort": (ValueError, click.Abort),
        "exit": (click.exceptions.Exit,),
        "abort": (click.Abort,),
        "exit_subclass": (MyExit,),
        "abort_subclass": (MyAbort,),
        "bare_decorator": (handler,),
    }
    if case == "no_arguments":
        expected = "error_handler() requires at least one exception class."
    else:
        expected = (
            "error_handler() only accepts Exception subclasses other than Exit and Abort."
        )

    @click.command()
    def cli():
        raise ValueError("boom")

    with pytest.raises(TypeError) as excinfo:
        cli.error_handler(*cases[case])
    assert str(excinfo.value) == expected

    with pytest.raises(ValueError, match="boom"):
        cli.main([], prog_name="cli", standalone_mode=False)


def test_registration_has_no_effect_until_a_callback_raises(runner):
    """R12: registering handlers is not validated further and changes nothing on success."""
    calls = []

    @click.group()
    @click.option("--x", default="1")
    def cli(x):
        click.echo(f"group {x}")

    @cli.command()
    def sub():
        click.echo("sub ran")
        return "sub value"

    def unusual():
        calls.append("unusual")

    assert cli.error_handler(Exception)(unusual) is unusual

    @sub.error_handler(ValueError, KeyError)
    def on_sub(ctx, exc):
        calls.append("sub")

    result = runner.invoke(cli, ["--x", "2", "sub"])
    assert result.exit_code == 0
    assert result.exception is None
    assert result.output == "group 2\nsub ran\n"
    assert calls == []

    assert cli.main(["sub"], prog_name="cli", standalone_mode=False) == "sub value"
    assert calls == []
