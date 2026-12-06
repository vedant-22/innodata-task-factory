import re

import pytest

import click
from click.testing import CliRunner


DECL = {"param_processing_order": "declaration"}


def _recorder(calls):
    def rec(ctx, param, value):
        calls.append(param.name)
        return value

    return rec


def test_context_attribute_values_and_default_unchanged():
    """R1: root context defaults to "invocation"; explicit values are stored; default
    processing still follows typed order."""
    cmd = click.Command("cmd")
    assert click.Context(cmd).param_processing_order == "invocation"
    assert (
        click.Context(cmd, param_processing_order=None).param_processing_order
        == "invocation"
    )
    assert (
        click.Context(cmd, param_processing_order="invocation").param_processing_order
        == "invocation"
    )
    assert (
        click.Context(cmd, param_processing_order="declaration").param_processing_order
        == "declaration"
    )

    calls = []
    seen = []

    def rec(ctx, param, value):
        calls.append(param.name)
        seen.append(ctx.param_processing_order)
        return value

    @click.command()
    @click.option("--a", callback=rec)
    @click.option("--b", callback=rec)
    @click.option("--c", callback=rec)
    def cli(a, b, c):
        pass

    result = CliRunner().invoke(cli, ["--c", "1", "--a", "2"])
    assert result.exit_code == 0, result.output
    assert calls == ["c", "a", "b"]
    assert seen == ["invocation"] * 3


def test_example_cross_validation_declaration_order():
    """R2: --low is processed before --high regardless of typed order (Example 1)."""

    def check_high(ctx, param, value):
        low = ctx.params["low"]
        if value < low:
            raise click.BadParameter(f"must be at least {low}.")
        return value

    @click.command(context_settings=DECL)
    @click.option("--low", type=int, default=0)
    @click.option("--high", type=int, default=10, callback=check_high)
    def cli(low, high):
        click.echo(f"{low}..{high}")

    result = CliRunner().invoke(cli, ["--high", "3", "--low", "5"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--high': must be at least 5.\n"
    )

    ok = CliRunner().invoke(cli, ["--high", "7", "--low", "5"])
    assert ok.exit_code == 0, ok.output
    assert ok.output == "5..7\n"


def test_declaration_order_includes_arguments_and_untyped_params():
    """R2: every parameter, typed or not and including arguments, is processed in
    declaration order."""
    calls = []
    rec = _recorder(calls)

    @click.command(context_settings=DECL)
    @click.option("--a", callback=rec)
    @click.argument("x", callback=rec)
    @click.option("--b", callback=rec)
    @click.option("--c", callback=rec)
    def cli(a, x, b, c):
        click.echo(f"{a} {x} {b} {c}")

    result = CliRunner().invoke(cli, ["--c", "1", "X", "--b", "2"])
    assert result.exit_code == 0, result.output
    assert calls == ["a", "x", "b", "c"]
    assert result.output == "None X 2 1\n"


def test_required_check_of_earlier_param_happens_before_later_callback():
    """R2: the required check of an earlier declared option runs before a later
    option's callback, even if the later option was typed."""

    def second_cb(ctx, param, value):
        click.echo("second-callback-ran")
        return value

    @click.command(context_settings=DECL)
    @click.option("--first", required=True)
    @click.option("--second", callback=second_cb)
    def cli(first, second):
        click.echo("body")

    result = CliRunner().invoke(cli, ["--second", "x"])
    assert result.exit_code == 2
    assert "second-callback-ran" not in result.output
    assert "body" not in result.output


def test_type_conversion_of_earlier_param_happens_before_later_callback():
    """R2: type conversion of an earlier declared option happens before a later
    typed option's callback."""

    def high_cb(ctx, param, value):
        click.echo("high-callback-ran")
        return value

    @click.command(context_settings=DECL)
    @click.option("--low", type=int)
    @click.option("--high", type=int, callback=high_cb)
    def cli(low, high):
        click.echo("body")

    result = CliRunner().invoke(cli, ["--high", "1", "--low", "notanint"])
    assert result.exit_code == 2
    assert "high-callback-ran" not in result.output


def test_eager_first_then_declaration_order_within_groups():
    """R3: eager parameters run first, each group ordered by declaration only."""
    calls = []

    def echo_name(ctx, param, value):
        if value:
            click.echo(param.name)
        return value

    @click.command(context_settings=DECL)
    @click.option("-a", is_flag=True, callback=echo_name)
    @click.option("-b", is_flag=True, is_eager=True, callback=echo_name)
    def simple(a, b):
        click.echo("body")

    result = CliRunner().invoke(simple, ["-a", "-b"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("b\na\n")

    rec = _recorder(calls)

    @click.command(context_settings=DECL)
    @click.option("-a", is_flag=True, callback=rec)
    @click.option("-b", is_flag=True, is_eager=True, callback=rec)
    @click.option("-c", is_flag=True, is_eager=True, callback=rec)
    @click.option("-d", is_flag=True, callback=rec)
    def cli(a, b, c, d):
        pass

    result = CliRunner().invoke(cli, ["-d", "-c", "-a", "-b"])
    assert result.exit_code == 0, result.output
    assert calls == ["b", "c", "a", "d"]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (
            "random",
            "Invalid param_processing_order 'random'. "
            "Expected 'invocation' or 'declaration'.",
        ),
        (
            5,
            "Invalid param_processing_order 5. "
            "Expected 'invocation' or 'declaration'.",
        ),
    ],
    ids=["random", "int5"],
)
def test_invalid_value_on_context_raises(value, message):
    """R4: an invalid param_processing_order passed to Context raises ValueError with
    the exact message."""
    cmd = click.Command("cmd")
    with pytest.raises(ValueError, match=re.escape(message)) as exc_info:
        click.Context(cmd, param_processing_order=value)
    assert str(exc_info.value) == message


def test_invalid_value_via_context_settings_in_runner():
    """R4: invalid value via context_settings gives exit code 1 and the ValueError as
    result.exception."""

    @click.command(context_settings={"param_processing_order": "random"})
    def cli():
        click.echo("ran")

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 1
    assert isinstance(result.exception, ValueError)
    assert str(result.exception) == (
        "Invalid param_processing_order 'random'. "
        "Expected 'invocation' or 'declaration'."
    )


def test_version_option_wins_over_auto_help_in_declaration_mode():
    """R5, R2: declared version option is processed before the automatic help option;
    default mode still prints help."""

    @click.command(context_settings=DECL)
    @click.version_option("1.0", prog_name="cli")
    def cli():
        click.echo("ran")

    result = CliRunner().invoke(cli, ["--help", "--version"])
    assert result.exit_code == 0, result.output
    assert result.output == "cli, version 1.0\n"

    @click.command(context_settings={"terminal_width": 80})
    @click.version_option("1.0", prog_name="cli")
    def default_cli():
        click.echo("ran")

    result = CliRunner().invoke(default_cli, ["--help", "--version"])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output
    assert "cli, version 1.0" not in result.output


def test_prompt_for_earlier_option_before_later_callback():
    """R6, R2: prompting for an earlier declared option happens before a later
    option's callback (Example 3)."""

    def check_high(ctx, param, value):
        click.echo(f"low seen by --high: {ctx.params.get('low')}")
        return value

    @click.command(context_settings=DECL)
    @click.option("--low", type=int, prompt=True)
    @click.option("--high", type=int, callback=check_high)
    def cli(low, high):
        click.echo(f"{low}..{high}")

    result = CliRunner().invoke(cli, ["--high", "9"], input="2\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Low: 2\nlow seen by --high: 2\n2..9\n"


def test_example_subcommand_inherits_and_sees_default_source():
    """R7, R8: subcommand inherits declaration order and sees DEFAULT source of an
    earlier option (Example 4)."""

    @click.group(context_settings=DECL)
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

    result = CliRunner().invoke(cli, ["sub", "--second", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "order: declaration\nfirst source: DEFAULT\na x\n"


@pytest.mark.parametrize("kind", ["default", "envvar", "default_map"])
def test_callback_sees_source_of_earlier_option(kind):
    """R7: a later callback sees the source of an earlier declared option
    (DEFAULT, ENVIRONMENT or DEFAULT_MAP)."""
    from click.core import ParameterSource

    seen = []

    def second_cb(ctx, param, value):
        seen.append(ctx.get_parameter_source("first"))
        return value

    @click.command(context_settings=DECL)
    @click.option("--first", default="a", envvar="PPO_TEST_FIRST_VAR")
    @click.option("--second", callback=second_cb)
    def cli(first, second):
        click.echo(f"{first} {second}")

    runner = CliRunner()
    if kind == "default":
        result = runner.invoke(cli, ["--second", "x"], env={"PPO_TEST_FIRST_VAR": None})
        expected_src, expected_out = ParameterSource.DEFAULT, "a x\n"
    elif kind == "envvar":
        result = runner.invoke(cli, ["--second", "x"], env={"PPO_TEST_FIRST_VAR": "e"})
        expected_src, expected_out = ParameterSource.ENVIRONMENT, "e x\n"
    else:
        result = runner.invoke(
            cli,
            ["--second", "x"],
            env={"PPO_TEST_FIRST_VAR": None},
            default_map={"first": "m"},
        )
        expected_src, expected_out = ParameterSource.DEFAULT_MAP, "m x\n"

    assert result.exit_code == 0, result.output
    assert seen == [expected_src]
    assert result.output == expected_out


def test_chain_group_subcommands_inherit_declaration_order():
    """R8: every subcommand of a chain=True group inherits declaration order."""
    calls = []

    def rec(ctx, param, value):
        calls.append((ctx.info_name, param.name, ctx.param_processing_order))
        return value

    @click.group(chain=True, context_settings=DECL)
    def cli():
        pass

    @cli.command("s1")
    @click.option("--a", callback=rec)
    @click.option("--b", callback=rec)
    def s1(a, b):
        click.echo(f"s1 {a} {b}")

    @cli.command("s2")
    @click.option("--a", callback=rec)
    @click.option("--b", callback=rec)
    def s2(a, b):
        click.echo(f"s2 {a} {b}")

    result = CliRunner().invoke(
        cli, ["s1", "--b", "1", "--a", "2", "s2", "--b", "3", "--a", "4"]
    )
    assert result.exit_code == 0, result.output
    assert calls == [
        ("s1", "a", "declaration"),
        ("s1", "b", "declaration"),
        ("s2", "a", "declaration"),
        ("s2", "b", "declaration"),
    ]
    assert "s1 2 1" in result.output
    assert "s2 4 3" in result.output


def test_subcommand_overrides_inherited_setting_both_ways():
    """R8, R1: a subcommand can opt into "invocation" under a declaration group and
    into "declaration" under a default group; child Context inherits from parent."""
    parent_ctx = click.Context(click.Command("p"), param_processing_order="declaration")
    child_ctx = click.Context(click.Command("c"), parent=parent_ctx)
    assert child_ctx.param_processing_order == "declaration"

    calls = []

    def rec(ctx, param, value):
        calls.append((ctx.info_name, param.name, ctx.param_processing_order))
        return value

    @click.group(context_settings=DECL)
    def decl_group():
        pass

    @decl_group.command(context_settings={"param_processing_order": "invocation"})
    @click.option("--a", callback=rec)
    @click.option("--b", callback=rec)
    def inv(a, b):
        pass

    result = CliRunner().invoke(decl_group, ["inv", "--b", "1", "--a", "2"])
    assert result.exit_code == 0, result.output
    assert calls == [("inv", "b", "invocation"), ("inv", "a", "invocation")]

    calls.clear()
    group_orders = []

    def group_rec(ctx, param, value):
        group_orders.append(ctx.param_processing_order)
        return value

    @click.group()
    @click.option("--g", callback=group_rec)
    def default_group(g):
        pass

    @default_group.command(context_settings=DECL)
    @click.option("--a", callback=rec)
    @click.option("--b", callback=rec)
    def dec(a, b):
        pass

    result = CliRunner().invoke(default_group, ["dec", "--b", "1", "--a", "2"])
    assert result.exit_code == 0, result.output
    assert group_orders == ["invocation"]
    assert calls == [("dec", "a", "declaration"), ("dec", "b", "declaration")]


def test_multiple_option_processed_once_after_earlier_option():
    """R9: a multiple=True option is processed exactly once, in declaration position,
    keeping command-line value order."""
    calls = []

    def rec(ctx, param, value):
        calls.append((param.name, value))
        return value

    @click.command(context_settings=DECL)
    @click.option("--name", callback=rec)
    @click.option("--tag", multiple=True, callback=rec)
    def cli(name, tag):
        click.echo(f"{name} {tag!r}")

    result = CliRunner().invoke(cli, ["--tag", "x", "--name", "n", "--tag", "y"])
    assert result.exit_code == 0, result.output
    assert calls == [("name", "n"), ("tag", ("x", "y"))]
    assert result.output == "n ('x', 'y')\n"


def test_iter_params_for_processing_order_argument():
    """R10: iter_params_for_processing keeps old behaviour for "invocation", sorts eager
    first by declaration for "declaration", and rejects other values."""
    from click.core import iter_params_for_processing

    a = click.Option(["-a"])
    b = click.Option(["-b"], is_eager=True)
    c = click.Option(["-c"])
    d = click.Option(["-d"], is_eager=True)
    e = click.Argument(["e"])
    declaration = [a, b, c, d, e]
    invocation = [e, c, d]

    old = iter_params_for_processing(invocation, declaration)
    assert old == [d, b, e, c, a]
    assert iter_params_for_processing(invocation, declaration, order="invocation") == old

    result = iter_params_for_processing(invocation, declaration, order="declaration")
    assert isinstance(result, list)
    assert result == [b, d, a, c, e]
    assert result is not declaration
    assert declaration == [a, b, c, d, e]

    # invocation_order is ignored in declaration mode
    assert iter_params_for_processing([], declaration, order="declaration") == [
        b,
        d,
        a,
        c,
        e,
    ]

    with pytest.raises(ValueError) as exc_info:
        iter_params_for_processing(invocation, declaration, order="random")
    assert str(exc_info.value) == (
        "Invalid param_processing_order 'random'. "
        "Expected 'invocation' or 'declaration'."
    )
