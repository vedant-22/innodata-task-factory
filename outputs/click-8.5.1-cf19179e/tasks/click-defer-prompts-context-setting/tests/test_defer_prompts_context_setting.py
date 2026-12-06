"""Acceptance tests for the ``defer_prompts`` context setting."""

import pytest

import click
from click.core import ParameterSource

WIDTH = 80

MISSING_HOST = (
    "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: Missing option '--host'.\n"
)
MISSING_NAME = (
    "Usage: cli [OPTIONS] NAME\nTry 'cli --help' for help.\n\n"
    "Error: Missing argument 'NAME'.\n"
)
MISSING_LOGIN_NAME = (
    "Usage: cli login [OPTIONS] NAME\nTry 'cli login --help' for help.\n\n"
    "Error: Missing argument 'NAME'.\n"
)


def test_context_constructor_accepts_defer_prompts():
    """R1: Context takes a defer_prompts keyword and always exposes a bool."""
    cmd = click.Command("cli")
    assert click.Context(cmd).defer_prompts is False
    assert click.Context(cmd, defer_prompts=None).defer_prompts is False
    assert click.Context(cmd, defer_prompts=True).defer_prompts is True
    assert click.Context(cmd, defer_prompts=False).defer_prompts is False


@pytest.mark.parametrize(
    "way",
    [
        "Command",
        "Group",
        "command_decorator",
        "group_decorator",
        "make_context",
        "main",
        "invoke",
    ],
)
def test_defer_prompts_accepted_wherever_context_settings_are(runner, way):
    """R1: "defer_prompts" works in context_settings and as an extra keyword."""
    seen = []

    def record():
        seen.append(click.get_current_context().defer_prompts)

    settings = {"context_settings": {"defer_prompts": True, "terminal_width": WIDTH}}
    plain_settings = {"context_settings": {"terminal_width": WIDTH}}

    if way == "Command":
        cli = click.Command("cli", callback=record, **settings)
    elif way == "Group":
        cli = click.Group(
            "cli", callback=record, invoke_without_command=True, **settings
        )
    elif way == "command_decorator":
        cli = click.command("cli", **settings)(record)
    elif way == "group_decorator":
        cli = click.group("cli", invoke_without_command=True, **settings)(record)
    else:
        cli = click.Command("cli", callback=record, **plain_settings)

    if way == "make_context":
        ctx = cli.make_context("cli", [], defer_prompts=True)
        assert ctx.defer_prompts is True
        return

    if way == "main":
        cli.main([], prog_name="cli", standalone_mode=False, defer_prompts=True)
    elif way == "invoke":
        result = runner.invoke(cli, [], defer_prompts=True)
        assert result.exit_code == 0, result.output
    else:
        result = runner.invoke(cli, [])
        assert result.exit_code == 0, result.output
        assert cli.make_context("cli", []).defer_prompts is True

    assert seen == [True]


def test_child_context_inherits_defer_prompts():
    """R12: a child context takes the parent's value unless it sets its own."""
    group = click.Group("cli")
    sub = click.Command("login")

    for parent_value in (True, False):
        parent = click.Context(group, defer_prompts=parent_value)
        assert click.Context(sub, parent=parent).defer_prompts is parent_value
        assert (
            click.Context(sub, parent=parent, defer_prompts=None).defer_prompts
            is parent_value
        )
        override = not parent_value
        assert (
            click.Context(sub, parent=parent, defer_prompts=override).defer_prompts
            is override
        )
        assert sub.make_context("login", [], parent=parent).defer_prompts is (
            parent_value
        )


@pytest.mark.parametrize(
    "mode",
    ["on", "settings_false", "invoke_false", "absent"],
    ids=["on", "settings_false", "invoke_false", "absent"],
)
def test_missing_required_option_and_password_prompt(runner, mode):
    """R2, R4: with the setting on the missing option is reported before the
    prompt; with it off (or absent) the prompt comes first exactly as today."""
    settings = {"terminal_width": WIDTH}
    if mode == "on":
        settings["defer_prompts"] = True
    elif mode == "settings_false":
        settings["defer_prompts"] = False

    @click.command(context_settings=settings)
    @click.option("--password", prompt=True, hide_input=True)
    @click.option("--host", required=True)
    def cli(password, host):
        click.echo(f"{host}:{password}")

    extra = {"defer_prompts": False} if mode == "invoke_false" else {}
    result = runner.invoke(cli, [], input="secret\n", **extra)

    assert result.exit_code == 2
    if mode == "on":
        assert result.output == MISSING_HOST
        assert "Password" not in result.output
    else:
        assert result.output == "Password: \n" + MISSING_HOST

    if mode == "absent":
        assert click.Context(cli).defer_prompts is False


@pytest.mark.parametrize(
    ("setting", "expected_start"),
    [
        (True, "plain=p\nFirst: 1\nSecond: 2\n"),
        (False, "First: 1\nSecond: 2\nplain=p\n"),
    ],
    ids=["on", "off"],
)
def test_three_tier_example(runner, setting, expected_start):
    """R3, R4: prompting options go after the plain option when on; today's
    order is kept when the setting is False."""
    captured = {}

    def plain_callback(ctx, param, value):
        click.echo(f"plain={value}")
        return value

    @click.command(
        context_settings={"defer_prompts": setting, "terminal_width": WIDTH}
    )
    @click.option("--first", prompt=True)
    @click.option("--second", prompt=True)
    @click.option("--plain", default="p", callback=plain_callback)
    @click.pass_context
    def cli(ctx, first, second, plain):
        captured.update(
            first=first,
            second=second,
            plain=plain,
            source=ctx.get_parameter_source("first"),
        )

    result = runner.invoke(cli, [], input="1\n2\n")

    assert result.exit_code == 0, result.output
    assert result.output.startswith(expected_start)
    assert captured == {
        "first": "1",
        "second": "2",
        "plain": "p",
        "source": ParameterSource.PROMPT,
    }


def test_order_inside_each_tier(runner):
    """R3: eager first, then non-deferred (command line first, then declaration),
    then deferred options (command line first, then declaration)."""
    calls = []
    captured = {}

    def rec(ctx, param, value):
        calls.append(param.name)
        return value

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--p1", prompt=True, callback=rec)
    @click.option("--x", callback=rec)
    @click.option("--y", callback=rec)
    @click.option("--e", is_eager=True, default="e", callback=rec)
    @click.option("--p2", prompt=True, prompt_required=False, callback=rec)
    def cli(p1, x, y, e, p2):
        captured.update(p1=p1, x=x, y=y, e=e, p2=p2)

    result = runner.invoke(cli, ["--y", "Y", "--p2"], input="v2\nv1\n")

    assert result.exit_code == 0, result.output
    # Prompted values may run their callback more than once; compare the
    # order of first calls.
    assert list(dict.fromkeys(calls)) == ["e", "y", "x", "p2", "p1"]
    assert captured == {"p1": "v1", "x": None, "y": "Y", "e": "e", "p2": "v2"}


@pytest.mark.parametrize(
    "case", ["command_line", "prompt_not_required", "resilient_parsing"]
)
def test_option_that_does_not_prompt_is_not_deferred(runner, case):
    """R5: a prompt option that does not actually prompt keeps its normal
    position, so its callback runs before a later plain option's callback."""
    calls = []

    def rec(ctx, param, value):
        calls.append(param.name)
        return value

    a_kwargs = {"prompt": True, "callback": rec}
    if case == "prompt_not_required":
        a_kwargs.update(prompt_required=False, default="d")

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--a", **a_kwargs)
    @click.option("--b", callback=rec)
    def cli(a, b):
        click.echo(f"a={a}")

    if case == "resilient_parsing":
        cli.make_context("cli", [], resilient_parsing=True)
        assert calls == ["a", "b"]
        return

    args = ["--a", "x"] if case == "command_line" else []
    result = runner.invoke(cli, args, input="typed\n")

    assert result.exit_code == 0, result.output
    assert calls == ["a", "b"]
    expected = "x" if case == "command_line" else "d"
    assert result.output == f"a={expected}\n"


@pytest.mark.parametrize(
    ("args", "exit_code", "expected"),
    [
        (["-p"], 2, MISSING_NAME),
        (["bob", "-p"], 0, "Password: \nbob:secret\n"),
    ],
    ids=["missing_name", "name_given"],
)
def test_bare_flag_prompt_is_deferred(runner, args, exit_code, expected):
    """R6: an option used as a bare flag is deferred behind the argument."""

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option(
        "-p", "--password", prompt=True, prompt_required=False, hide_input=True
    )
    @click.argument("name")
    def cli(password, name):
        click.echo(f"{name}:{password}")

    result = runner.invoke(cli, args, input="secret\n")

    assert result.exit_code == exit_code
    assert result.output == expected


def test_bare_flag_options_come_first_in_deferred_tier(runner):
    """R6: inside the deferred tier the bare-flag option prompts first."""
    captured = {}

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--alpha", prompt=True)
    @click.option("-b", "--beta", prompt=True, prompt_required=False)
    def cli(alpha, beta):
        captured.update(alpha=alpha, beta=beta)

    result = runner.invoke(cli, ["-b"], input="B\nA\n")

    assert result.exit_code == 0, result.output
    assert result.output.startswith("Beta: B\nAlpha: A\n")
    assert captured == {"alpha": "A", "beta": "B"}


def test_eager_prompt_keeps_eager_position(runner):
    """R7: an eager prompting option is not deferred and still prompts first."""

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--host", required=True)
    @click.option("--early", prompt=True, is_eager=True)
    def cli(host, early):
        click.echo(f"{host}:{early}")

    result = runner.invoke(cli, [], input="x\n")

    assert result.exit_code == 2
    assert result.output == "Early: x\n" + MISSING_HOST


@pytest.mark.parametrize("where", ["default", "default_map"])
def test_failing_callback_reported_before_deferred_option_is_touched(runner, where):
    """R8, R10: a failing callback of a plain option is reported before the
    prompt, and the deferred option's callback and callable default (or
    callable default_map value) are never called."""
    calls = []

    def token_default():
        calls.append("default")
        return "dflt"

    def token_callback(ctx, param, value):
        calls.append("callback")
        return value

    def mode_callback(ctx, param, value):
        raise click.BadParameter("nope")

    token_kwargs = {"default": token_default} if where == "default" else {}

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--token", prompt=True, callback=token_callback, **token_kwargs)
    @click.option("--mode", default="x", callback=mode_callback)
    def cli(token, mode):
        click.echo(f"{token}:{mode}")

    extra = {"default_map": {"token": token_default}} if where == "default_map" else {}
    result = runner.invoke(cli, [], input="t\n", **extra)

    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Invalid value for '--mode': nope\n"
    )
    assert calls == []


@pytest.mark.parametrize("source", ["envvar", "auto_envvar_prefix"])
def test_env_supplied_prompt_option_is_not_deferred(runner, source):
    """R9: a prompt option supplied by its envvar or the auto_envvar_prefix
    variable is not deferred and reports ENVIRONMENT (Example 4)."""

    def seen(ctx, param, value):
        click.echo(f"{param.name}={value}")
        return value

    user_kwargs = {"envvar": "APP_USER"} if source == "envvar" else {}

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--token", prompt=True)
    @click.option("--region", default="eu", callback=seen)
    @click.option("--user", prompt=True, callback=seen, **user_kwargs)
    @click.pass_context
    def cli(ctx, token, region, user):
        click.echo(f"token={token} ({ctx.get_parameter_source('token').name})")
        click.echo(f"user={user} ({ctx.get_parameter_source('user').name})")

    extra = {"auto_envvar_prefix": "APP"} if source == "auto_envvar_prefix" else {}
    result = runner.invoke(
        cli,
        [],
        env={"APP_USER": "bob", "APP_TOKEN": None, "APP_REGION": None},
        input="t0k\n",
        **extra,
    )

    assert result.exit_code == 0, result.output
    assert result.output == (
        "region=eu\nuser=bob\nToken: t0k\ntoken=t0k (PROMPT)\nuser=bob (ENVIRONMENT)\n"
    )


@pytest.mark.parametrize(
    ("env_value", "expected_start"),
    [
        ("bob", "user=bob\nregion=eu\n"),
        ("", "region=eu\nUser: u\n"),
        (None, "region=eu\nUser: u\n"),
    ],
    ids=["set", "empty", "unset"],
)
def test_env_value_decides_whether_prompt_option_is_deferred(
    runner, env_value, expected_start
):
    """R9: a non-empty envvar keeps the option in its normal position; an unset
    or empty envvar makes it prompt in the deferred tier."""
    captured = {}

    def seen(ctx, param, value):
        click.echo(f"{param.name}={value}")
        return value

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--user", prompt=True, envvar="APP_USER", callback=seen)
    @click.option("--region", default="eu", callback=seen)
    @click.pass_context
    def cli(ctx, user, region):
        captured.update(user=user, source=ctx.get_parameter_source("user"))

    result = runner.invoke(cli, [], env={"APP_USER": env_value}, input="u\n")

    assert result.exit_code == 0, result.output
    assert result.output.startswith(expected_start)
    if env_value:
        assert "User:" not in result.output
        assert captured == {"user": "bob", "source": ParameterSource.ENVIRONMENT}
    else:
        assert captured == {"user": "u", "source": ParameterSource.PROMPT}


def test_bad_envvar_value_reported_before_prompt(runner):
    """R9: a bad environment value of a plain option fails before any prompt."""

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--token", prompt=True)
    @click.option("--count", type=int, envvar="APP_COUNT")
    def cli(token, count):
        click.echo(f"{token}:{count}")

    result = runner.invoke(cli, [], env={"APP_COUNT": "abc"}, input="t\n")

    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Invalid value for '--count': 'abc' is not a valid integer.\n"
    )


def test_default_map_entry_still_prompts_in_deferred_tier(runner):
    """R10: a default_map entry does not prevent the prompt or the deferral."""
    captured = {}

    def seen(ctx, param, value):
        click.echo(f"{param.name}={value}")
        return value

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--name", prompt=True)
    @click.option("--region", default="eu", callback=seen)
    @click.pass_context
    def cli(ctx, name, region):
        captured.update(name=name, source=ctx.get_parameter_source("name"))

    result = runner.invoke(cli, [], input="\n", default_map={"name": "mapped"})

    assert result.exit_code == 0, result.output
    assert result.output.startswith("region=eu\nName [mapped]: ")
    assert captured == {"name": "mapped", "source": ParameterSource.PROMPT}


def test_bad_default_map_value_reported_before_prompt(runner):
    """R10: a bad default_map value of a plain option fails before any prompt."""

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--name", prompt=True)
    @click.option("--count", type=int)
    def cli(name, count):
        click.echo(f"{name}:{count}")

    result = runner.invoke(cli, [], input="n\n", default_map={"count": "abc"})

    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Invalid value for '--count': 'abc' is not a valid integer.\n"
    )


@pytest.mark.parametrize(
    ("env_user", "expected_user"),
    [(None, "guest"), ("alice", "alice")],
    ids=["default", "envvar"],
)
def test_deferred_default_and_callback_see_later_params(
    runner, env_user, expected_user
):
    """R11, R9: a deferred option's callable default and callback see the value
    of an option declared after it (Example 2 for the envvar case)."""
    callback_users = []
    captured = {}

    def default_email():
        user = click.get_current_context().params.get("user")
        return f"{user}@example.com"

    def email_callback(ctx, param, value):
        callback_users.append(ctx.params.get("user"))
        return value

    @click.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option("--email", prompt=True, default=default_email, callback=email_callback)
    @click.option("--user", envvar="APP_USER", default="guest")
    def cli(email, user):
        captured.update(email=email, user=user)
        click.echo(f"{user} <{email}>")

    result = runner.invoke(cli, [], env={"APP_USER": env_user}, input="\n")

    expected_email = f"{expected_user}@example.com"
    assert result.exit_code == 0, result.output
    assert result.output == (
        f"Email [{expected_email}]: \n{expected_user} <{expected_email}>\n"
    )
    assert captured == {"email": expected_email, "user": expected_user}
    assert callback_users
    assert all(user == expected_user for user in callback_users)


def test_group_setting_inherited_by_subcommand(runner):
    """R12: a group's setting is inherited and defers the subcommand's bare-flag
    prompt behind its missing argument (Example 3)."""
    group_seen = []
    login_seen = []

    @click.group(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    def cli():
        group_seen.append(click.get_current_context().defer_prompts)

    @cli.command(context_settings={"terminal_width": WIDTH})
    @click.option(
        "-p", "--password", prompt=True, prompt_required=False, hide_input=True
    )
    @click.argument("name")
    def login(password, name):
        login_seen.append(click.get_current_context().defer_prompts)
        click.echo(f"{name}:{password}")

    result = runner.invoke(cli, ["login", "-p"], input="secret\n")
    assert result.exit_code == 2
    assert result.output == MISSING_LOGIN_NAME

    result = runner.invoke(cli, ["login", "bob"])
    assert result.exit_code == 0, result.output
    assert login_seen == [True]
    assert group_seen and all(value is True for value in group_seen)


def test_subcommand_false_overrides_group_true(runner):
    """R12: a subcommand declaring False keeps today's order under a group that
    turned the setting on."""
    login_seen = []

    @click.group(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    def cli():
        pass

    @cli.command(context_settings={"defer_prompts": False, "terminal_width": WIDTH})
    @click.option(
        "-p", "--password", prompt=True, prompt_required=False, hide_input=True
    )
    @click.argument("name")
    def login(password, name):
        login_seen.append(click.get_current_context().defer_prompts)
        click.echo(f"{name}:{password}")

    result = runner.invoke(cli, ["login", "-p"], input="secret\n")
    assert result.exit_code == 2
    output = result.output
    assert "Password: " in output
    assert "Error: Missing argument 'NAME'." in output
    assert output.index("Password: ") < output.index("Error: Missing argument 'NAME'.")

    result = runner.invoke(cli, ["login", "bob"])
    assert result.exit_code == 0, result.output
    assert login_seen == [False]


def test_subcommand_true_under_plain_group(runner):
    """R12: a subcommand declaring True defers its own prompts while the group's
    context keeps False."""
    group_seen = []

    @click.group(context_settings={"terminal_width": WIDTH})
    def cli():
        group_seen.append(click.get_current_context().defer_prompts)

    @cli.command(context_settings={"defer_prompts": True, "terminal_width": WIDTH})
    @click.option(
        "-p", "--password", prompt=True, prompt_required=False, hide_input=True
    )
    @click.argument("name")
    def login(password, name):
        click.echo(f"{name}:{password}")

    result = runner.invoke(cli, ["login", "-p"], input="secret\n")

    assert result.exit_code == 2
    assert result.output == MISSING_LOGIN_NAME
    assert group_seen == [False]
