"""Acceptance tests for ``inherit_value=True`` on :class:`click.Option`."""

import pytest

import click

PS = click.ParameterSource
DEPRECATION_LINE = "DeprecationWarning: The option 'legacy' is deprecated."


def _make_cli(
    group_params,
    sub_params,
    *,
    sub_name="sub",
    context_settings=None,
    group_hook=None,
):
    """Build a group ``cli`` with one subcommand from ready-made parameter objects.

    Returns the group and a dict that collects what the callbacks received.
    """
    seen = {}

    def group_callback(**kwargs):
        ctx = click.get_current_context()
        seen["group"] = dict(kwargs)
        if group_hook is not None:
            group_hook(ctx)

    def sub_callback(**kwargs):
        ctx = click.get_current_context()
        seen["sub"] = dict(kwargs)
        seen["source"] = {key: ctx.get_parameter_source(key) for key in kwargs}
        seen["parent_params"] = dict(ctx.parent.params)
        click.echo("SUB-RAN")

    sub = click.Command(sub_name, params=list(sub_params), callback=sub_callback)
    cli = click.Group(
        "cli",
        params=list(group_params),
        callback=group_callback,
        commands=[sub],
        context_settings=dict(context_settings or {}),
    )
    return cli, seen


def test_inherit_value_attribute_and_decorator():
    """R1: the keyword is accepted by Option and click.option and stored as an attribute."""
    assert click.Option(["--name"], inherit_value=True).inherit_value is True
    assert click.Option(["--name"]).inherit_value is False
    assert click.Option(["--name"], inherit_value=False).inherit_value is False

    @click.command()
    @click.option("--name", inherit_value=True)
    @click.option("--verbose", is_flag=True, inherit_value=True)
    @click.option("--other")
    def cmd(name, verbose, other):
        pass

    params = {param.name: param for param in cmd.params}
    assert params["name"].inherit_value is True
    assert params["verbose"].inherit_value is True
    assert params["other"].inherit_value is False


@pytest.mark.parametrize(
    ("argv", "expected_sub", "expected_group"),
    [
        (["--name", "alice", "sub"], "alice", "alice"),
        (["sub", "--name", "bob"], "bob", None),
        (["--name", "alice", "sub", "--name", "bob"], "bob", "alice"),
    ],
    ids=["parent-only", "sub-only", "both"],
)
def test_value_before_or_after_subcommand(runner, argv, expected_sub, expected_group):
    """R1, R2: value before the subcommand is inherited, own command line wins, group value untouched."""
    cli, seen = _make_cli(
        [click.Option(["--name"])],
        [click.Option(["--name"], inherit_value=True)],
    )
    result = runner.invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert seen["sub"]["name"] == expected_sub
    assert seen["source"]["name"] == PS.COMMANDLINE
    assert seen["group"]["name"] == expected_group
    assert seen["parent_params"]["name"] == expected_group


def test_example_flag_before_subcommand_keeps_commandline_source(runner):
    """R1, R4: Example 1, a flag given to the group reaches the subcommand with source COMMANDLINE."""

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

    result = runner.invoke(cli, ["--verbose", "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True source=COMMANDLINE\n"


def test_matches_ancestor_by_parameter_name(runner):
    """R2: matching uses the parameter name, not option strings; ancestor may be an argument."""
    for group_decls in (["-v", "--verbose"], ["-l", "--loud", "verbose"]):
        cli, seen = _make_cli(
            [click.Option(group_decls, is_flag=True)],
            [click.Option(["--verbose"], is_flag=True, inherit_value=True)],
        )
        result = runner.invoke(cli, [group_decls[0], "sub"])
        assert result.exit_code == 0, (group_decls, result.output)
        assert seen["sub"]["verbose"] is True, group_decls
        assert seen["source"]["verbose"] == PS.COMMANDLINE, group_decls

    cli, seen = _make_cli(
        [click.Argument(["name"])],
        [click.Option(["--name"], inherit_value=True)],
    )
    result = runner.invoke(cli, ["alice", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["name"] == "alice"
    assert seen["source"]["name"] == PS.COMMANDLINE


def test_one_candidate_wins_whole_and_none_never_wins(runner):
    """R2: count values are not merged, and an ancestor value of None never wins."""
    for argv, expected in ((["-vv", "sub"], 2), (["-vv", "sub", "-v"], 1)):
        cli, seen = _make_cli(
            [click.Option(["-v"], count=True)],
            [click.Option(["-v"], count=True, inherit_value=True)],
        )
        result = runner.invoke(cli, argv)
        assert result.exit_code == 0, (argv, result.output)
        assert seen["sub"]["v"] == expected, argv

    def to_none(ctx, param, value):
        return None

    cli, seen = _make_cli(
        [click.Option(["--name"], callback=to_none)],
        [click.Option(["--name"], default="own", inherit_value=True)],
    )
    result = runner.invoke(cli, ["--name", "x", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["parent_params"]["name"] is None
    assert seen["sub"]["name"] == "own"
    assert seen["source"]["name"] == PS.DEFAULT

    cli, seen = _make_cli(
        [click.Option(["--name"], callback=to_none)],
        [click.Option(["--name"], inherit_value=True)],
    )
    result = runner.invoke(cli, ["--name", "x", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["name"] is None


def test_default_tie_prefers_declared_default_else_ancestor(runner):
    """R2, R3: with both sources DEFAULT, a declared own default wins, otherwise the ancestor."""
    for sub_kwargs, expected in (({"default": "child"}, "child"), ({}, "parent")):
        cli, seen = _make_cli(
            [click.Option(["--mode"], default="parent")],
            [click.Option(["--mode"], inherit_value=True, **sub_kwargs)],
        )
        result = runner.invoke(cli, ["sub"])
        assert result.exit_code == 0, (sub_kwargs, result.output)
        assert seen["sub"]["mode"] == expected, sub_kwargs
        assert seen["source"]["mode"] == PS.DEFAULT, sub_kwargs
        assert seen["parent_params"]["mode"] == "parent", sub_kwargs


def test_automatic_default_is_not_a_declared_default(runner):
    """R3: automatic flag default False and count default 0 lose to the ancestor's default."""
    cli, seen = _make_cli(
        [click.Option(["--color/--no-color"], default=True)],
        [click.Option(["--color/--no-color"], inherit_value=True)],
    )
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["color"] is True

    cli, seen = _make_cli(
        [click.Option(["-v"], count=True, default=2)],
        [click.Option(["-v"], count=True, inherit_value=True)],
    )
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["v"] == 2


def test_reported_source_is_the_ancestor_source(runner):
    """R4: an inherited value reports the ancestor's source, already inside the option callback."""
    cases = [
        ("commandline", {}, {}, ["--name", "x", "sub"], None, None, PS.COMMANDLINE),
        (
            "environment",
            {"envvar": "IV_PARENT_NAME"},
            {},
            ["sub"],
            None,
            "x",
            PS.ENVIRONMENT,
        ),
        (
            "default_map",
            {},
            {"default_map": {"name": "x"}},
            ["sub"],
            None,
            None,
            PS.DEFAULT_MAP,
        ),
        ("prompt", {"prompt": True}, {}, ["sub"], "x\n", None, PS.PROMPT),
    ]
    for label, group_kwargs, settings, argv, input_text, env_value, expected in cases:
        callback_sources = []

        def record(ctx, param, value, _sink=callback_sources):
            _sink.append(ctx.get_parameter_source(param.name))
            return value

        cli, seen = _make_cli(
            [click.Option(["--name"], **group_kwargs)],
            [click.Option(["--name"], inherit_value=True, callback=record)],
            context_settings=settings,
        )
        result = runner.invoke(
            cli, argv, input=input_text, env={"IV_PARENT_NAME": env_value}
        )
        assert result.exit_code == 0, (label, result.output)
        assert seen["sub"]["name"] == "x", label
        assert seen["source"]["name"] == expected, label
        assert callback_sources, label
        assert set(callback_sources) == {expected}, label


def test_ancestor_source_is_read_after_group_callback(runner):
    """R4: a source set by the group callback is the one the subcommand compares and reports."""

    def mark(ctx):
        ctx.set_parameter_source("region", click.ParameterSource.COMMANDLINE)

    cases = [
        (mark, "top", PS.COMMANDLINE),
        (None, "child-env", PS.ENVIRONMENT),
    ]
    for hook, expected_value, expected_source in cases:
        cli, seen = _make_cli(
            [click.Option(["--region"], default="top")],
            [click.Option(["--region"], envvar="REGION", inherit_value=True)],
            sub_name="deploy",
            group_hook=hook,
        )
        result = runner.invoke(cli, ["deploy"], env={"REGION": "child-env"})
        assert result.exit_code == 0, result.output
        assert seen["sub"]["region"] == expected_value
        assert seen["source"]["region"] == expected_source


def test_ancestor_value_without_recorded_source_ranks_as_default(runner):
    """R4: a value put into the parent's params by hand counts as DEFAULT."""

    def add_extra(ctx):
        ctx.params["extra"] = "x"

    for sub_kwargs, expected in (({}, "x"), ({"default": "own"}, "own")):
        cli, seen = _make_cli(
            [],
            [click.Option(["--extra"], inherit_value=True, **sub_kwargs)],
            group_hook=add_extra,
        )
        result = runner.invoke(cli, ["sub"])
        assert result.exit_code == 0, (sub_kwargs, result.output)
        assert seen["sub"]["extra"] == expected, sub_kwargs
        assert seen["source"]["extra"] == PS.DEFAULT, sub_kwargs


def test_auto_envvar_prefix_precedence(runner):
    """R2, R5: precedence between parent and own values with auto_envvar_prefix."""
    cases = [
        (
            "ancestor-env-beats-own-default",
            {"APP_REGION": "parent-env"},
            None,
            ["deploy"],
            "parent-env",
            PS.ENVIRONMENT,
        ),
        (
            "env-tie-own-wins",
            {"APP_REGION": "parent-env", "APP_DEPLOY_REGION": "child-env"},
            None,
            ["deploy"],
            "child-env",
            PS.ENVIRONMENT,
        ),
        (
            "ancestor-cli-beats-own-env",
            {"APP_DEPLOY_REGION": "child-env"},
            None,
            ["--region", "cli-value", "deploy"],
            "cli-value",
            PS.COMMANDLINE,
        ),
        (
            "own-env-beats-ancestor-default-map",
            {"APP_DEPLOY_REGION": "child-env"},
            {"region": "parent-map"},
            ["deploy"],
            "child-env",
            PS.ENVIRONMENT,
        ),
    ]
    for label, env, default_map, argv, expected_value, expected_source in cases:
        settings = {"auto_envvar_prefix": "APP"}
        if default_map is not None:
            settings["default_map"] = default_map
        full_env = {"APP_REGION": None, "APP_DEPLOY_REGION": None}
        full_env.update(env)
        cli, seen = _make_cli(
            [click.Option(["--region"])],
            [click.Option(["--region"], default="d", inherit_value=True)],
            sub_name="deploy",
            context_settings=settings,
        )
        result = runner.invoke(cli, argv, env=full_env)
        assert result.exit_code == 0, (label, result.output)
        assert seen["sub"]["region"] == expected_value, label
        assert seen["source"]["region"] == expected_source, label


def test_example_parent_envvar_beats_own_default_map(runner):
    """R4, R5: Example 2, the parent's environment variable beats the subcommand's default_map entry."""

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

    result = runner.invoke(
        cli, ["deploy"], env={"APP_REGION": "from-env", "APP_DEPLOY_REGION": None}
    )
    assert result.exit_code == 0, result.output
    assert result.output == "region=from-env source=ENVIRONMENT\n"


def test_default_map_precedence(runner):
    """R2, R6: precedence between parent and own values with default_map."""
    cases = [
        (
            "ancestor-cli-beats-own-map",
            {"deploy": {"region": "child-map"}},
            ["--region", "eu", "deploy"],
            "eu",
            PS.COMMANDLINE,
        ),
        (
            "ancestor-map-beats-own-default",
            {"region": "parent-map"},
            ["deploy"],
            "parent-map",
            PS.DEFAULT_MAP,
        ),
        (
            "map-tie-own-wins",
            {"region": "parent-map", "deploy": {"region": "child-map"}},
            ["deploy"],
            "child-map",
            PS.DEFAULT_MAP,
        ),
        (
            "own-map-beats-ancestor-default",
            {"deploy": {"region": "child-map"}},
            ["deploy"],
            "child-map",
            PS.DEFAULT_MAP,
        ),
    ]
    for label, default_map, argv, expected_value, expected_source in cases:
        cli, seen = _make_cli(
            [click.Option(["--region"], default="top")],
            [click.Option(["--region"], default="d", inherit_value=True)],
            sub_name="deploy",
            context_settings={"default_map": default_map},
        )
        result = runner.invoke(cli, argv)
        assert result.exit_code == 0, (label, result.output)
        assert seen["sub"]["region"] == expected_value, label
        assert seen["source"]["region"] == expected_source, label


def test_prompt_skipped_when_inherited_value_is_explicit(runner):
    """R7: an inherited PROMPT, COMMANDLINE or ENVIRONMENT value suppresses the subcommand prompt."""
    cases = [
        ("commandline", {}, ["--name", "alice", "greet"], None, None, "alice",
         PS.COMMANDLINE, 0),
        ("environment", {"envvar": "IV_GREET_NAME"}, ["greet"], None, "carol",
         "carol", PS.ENVIRONMENT, 0),
        ("prompt", {"prompt": True}, ["greet"], "bob\n", None, "bob",
         PS.PROMPT, 1),
    ]
    for (
        label,
        group_kwargs,
        argv,
        input_text,
        env_value,
        expected,
        expected_source,
        prompts,
    ) in cases:
        cli, seen = _make_cli(
            [click.Option(["--name"], **group_kwargs)],
            [click.Option(["--name"], prompt=True, inherit_value=True)],
            sub_name="greet",
        )
        result = runner.invoke(
            cli, argv, input=input_text, env={"IV_GREET_NAME": env_value}
        )
        assert result.exit_code == 0, (label, result.output)
        assert result.output.count("Name:") == prompts, (label, result.output)
        if prompts:
            assert result.output.count("Name: bob") == 1, (label, result.output)
        assert seen["sub"]["name"] == expected, label
        assert seen["source"]["name"] == expected_source, label


def test_example_prompted_value_is_asked_once(runner):
    """R4, R7: Example 3, a value the parent prompted for is inherited with source PROMPT."""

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

    result = runner.invoke(cli, ["greet"], input="bob\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Name: bob\nHello bob source=PROMPT\n"


def test_prompt_kept_when_winner_is_default_or_default_map(runner):
    """R7: with a DEFAULT/DEFAULT_MAP winner or nothing inherited, the prompt is unchanged."""
    cases = [
        ("group-default", {"default": "world"}, {}),
        ("group-default-map", {}, {"default_map": {"name": "mapped"}}),
        ("nothing-inherited", {}, {}),
    ]
    for label, group_kwargs, settings in cases:
        outputs = []
        for extra in ({}, {"inherit_value": True}):
            cli, seen = _make_cli(
                [click.Option(["--name"], **group_kwargs)],
                [click.Option(["--name"], prompt=True, **extra)],
                sub_name="greet",
                context_settings=settings,
            )
            result = runner.invoke(cli, ["greet"], input="typed\n")
            assert result.exit_code == 0, (label, extra, result.output)
            assert seen["sub"]["name"] == "typed", (label, extra)
            assert seen["source"]["name"] == PS.PROMPT, (label, extra)
            outputs.append(result.output)
        assert outputs[1] == outputs[0], label
        assert outputs[1].count("Name:") == 1, (label, outputs[1])
        assert "Name: typed" in outputs[1], (label, outputs[1])
        assert "Name [" not in outputs[1], (label, outputs[1])


def test_own_commandline_beats_value_parent_prompted_for(runner):
    """R7: the subcommand's own command line wins over a value the parent got by prompting."""
    cli, seen = _make_cli(
        [click.Option(["--name"], prompt=True)],
        [click.Option(["--name"], prompt=True, inherit_value=True)],
        sub_name="greet",
    )
    result = runner.invoke(cli, ["greet", "--name", "alice"], input="bob\n")
    assert result.exit_code == 0, result.output
    assert seen["group"]["name"] == "bob"
    assert seen["sub"]["name"] == "alice"
    assert seen["source"]["name"] == PS.COMMANDLINE


def test_inherited_value_goes_through_own_type_and_callback(runner):
    """R8: the stored ancestor value is converted by the option's type and passed to its callback."""

    def double(ctx, param, value):
        return value * 2

    cli, seen = _make_cli(
        [click.Option(["--level"])],
        [click.Option(["--level"], type=int, inherit_value=True, callback=double)],
    )
    result = runner.invoke(cli, ["--level", "3", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["level"] == 6
    assert type(seen["sub"]["level"]) is int
    assert seen["parent_params"]["level"] == "3"

    def shout(ctx, param, value):
        return value.upper() if value is not None else value

    def wrap(ctx, param, value):
        return f"<{value}>"

    cli, seen = _make_cli(
        [click.Option(["--tag"], callback=shout)],
        [click.Option(["--tag"], inherit_value=True, callback=wrap)],
    )
    result = runner.invoke(cli, ["--tag", "ab", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"]["tag"] == "<AB>"


def test_example_inherited_value_conversion_error(runner):
    """R8: Example 4, a failing conversion of the inherited value is a usage error of the subcommand."""

    @click.group()
    @click.option("--level")
    def cli(level):
        pass

    @cli.command()
    @click.option("--level", type=int, inherit_value=True)
    def sub(level):
        click.echo(f"level={level!r}")

    result = runner.invoke(cli, ["--level", "abc", "sub"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: Invalid value for '--level': 'abc' is not a valid integer.\n"
    )


def test_required_check_uses_inherited_value(runner):
    """R9: an inherited value satisfies required; with nothing inherited the option is missing."""

    @click.group()
    @click.option("--token")
    def cli(token):
        pass

    seen = {}

    @cli.command()
    @click.option("--token", required=True, inherit_value=True)
    def sub(token):
        seen["token"] = token

    result = runner.invoke(cli, ["--token", "abc", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["token"] == "abc"

    seen.clear()
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: Missing option '--token'.\n"
    )
    assert seen == {}

    cases = [
        ({"default": "dflt"}, {}, "dflt"),
        ({}, {"default_map": {"token": "mapped"}}, "mapped"),
    ]
    for group_kwargs, settings, expected in cases:
        cli2, seen2 = _make_cli(
            [click.Option(["--token"], **group_kwargs)],
            [click.Option(["--token"], required=True, inherit_value=True)],
            context_settings=settings,
        )
        result = runner.invoke(cli2, ["sub"])
        assert result.exit_code == 0, (expected, result.output)
        assert seen2["sub"]["token"] == expected


def test_deprecated_inheriting_option_silent_when_value_inherited(runner):
    """R10: no deprecation warning for the subcommand option when its value is inherited."""
    cases = [
        ({}, ["--legacy", "x", "sub"], None, "x"),
        ({"envvar": "IV_PARENT_LEGACY"}, ["sub"], "y", "y"),
    ]
    for group_kwargs, argv, env_value, expected in cases:
        cli, seen = _make_cli(
            [click.Option(["--legacy"], **group_kwargs)],
            [click.Option(["--legacy"], deprecated=True, inherit_value=True)],
        )
        result = runner.invoke(cli, argv, env={"IV_PARENT_LEGACY": env_value})
        assert result.exit_code == 0, (argv, result.output)
        assert "DeprecationWarning" not in result.output, (argv, result.output)
        assert seen["sub"]["legacy"] == expected, argv


def test_deprecated_group_option_warns_once_before_subcommand(runner):
    """R10: with a deprecated group option the warning is written once, for the group, first."""
    cli, seen = _make_cli(
        [click.Option(["--legacy"], deprecated=True)],
        [click.Option(["--legacy"], deprecated=True, inherit_value=True)],
    )
    result = runner.invoke(cli, ["--legacy", "x", "sub"])
    assert result.exit_code == 0, result.output
    assert result.output.count(DEPRECATION_LINE) == 1, result.output
    assert result.output.index(DEPRECATION_LINE) < result.output.index("SUB-RAN")
    assert seen["sub"]["legacy"] == "x"


def test_deprecated_inheriting_option_warns_for_own_value(runner):
    """R10: own command line or environment value of a deprecated option warns exactly once."""
    cases = [
        (["sub", "--legacy", "x"], None, "x"),
        (["sub"], "y", "y"),
    ]
    for argv, env_value, expected in cases:
        cli, seen = _make_cli(
            [click.Option(["--legacy"])],
            [
                click.Option(
                    ["--legacy"],
                    envvar="IV_SUB_LEGACY",
                    deprecated=True,
                    inherit_value=True,
                )
            ],
        )
        result = runner.invoke(cli, argv, env={"IV_SUB_LEGACY": env_value})
        assert result.exit_code == 0, (argv, result.output)
        assert result.output.count(DEPRECATION_LINE) == 1, (argv, result.output)
        assert seen["sub"]["legacy"] == expected, argv


def test_nested_groups_use_nearest_holder(runner):
    """R11: lookup skips ancestors without the name and stops at the nearest holder."""

    def build(mid_params):
        seen = {}

        def leaf_callback(region):
            ctx = click.get_current_context()
            seen["leaf"] = region
            seen["leaf_source"] = ctx.get_parameter_source("region")

        def mid_callback(**kwargs):
            seen["mid"] = kwargs.get("region", "<absent>")

        leaf = click.Command(
            "leaf",
            params=[click.Option(["--region"], inherit_value=True)],
            callback=leaf_callback,
        )
        mid = click.Group(
            "mid", params=list(mid_params), callback=mid_callback, commands=[leaf]
        )
        cli = click.Group(
            "cli",
            params=[click.Option(["--region"])],
            callback=lambda region: None,
            commands=[mid],
        )
        return cli, seen

    argv = ["--region", "eu", "mid", "leaf"]

    cli, seen = build([])
    result = runner.invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert seen["leaf"] == "eu"
    assert seen["leaf_source"] == PS.COMMANDLINE

    cli, seen = build([click.Option(["--region"], inherit_value=True)])
    result = runner.invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert seen["mid"] == "eu"
    assert seen["leaf"] == "eu"

    cli, seen = build([click.Option(["--region"], default="mid")])
    result = runner.invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert seen["leaf"] == "mid"
    assert seen["leaf_source"] == PS.DEFAULT

    cli, seen = build([click.Option(["--region"])])
    result = runner.invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert seen["mid"] is None
    assert seen["leaf"] is None


def test_chained_subcommands_inherit_from_group_independently(runner):
    """R11: each chained subcommand inherits from the group, never from a sibling."""

    def build():
        seen = {}

        def make(name):
            def callback(level):
                seen[name] = level

            return click.Command(
                name,
                params=[click.Option(["--level"], type=int, inherit_value=True)],
                callback=callback,
            )

        cli = click.Group(
            "cli",
            chain=True,
            params=[click.Option(["--level"], type=int)],
            callback=lambda level: None,
            commands=[make("a"), make("b")],
        )
        return cli, seen

    cli, seen = build()
    result = runner.invoke(cli, ["--level", "2", "a", "b", "--level", "5"])
    assert result.exit_code == 0, result.output
    assert seen == {"a": 2, "b": 5}

    cli, seen = build()
    result = runner.invoke(cli, ["a", "--level", "5", "b"])
    assert result.exit_code == 0, result.output
    assert seen == {"a": 5, "b": None}


def test_parent_option_with_expose_value_false_is_not_inherited(runner):
    """R12: a group option with expose_value=False is not in params, so nothing is inherited."""
    cli, seen = _make_cli(
        [click.Option(["--token"], expose_value=False)],
        [click.Option(["--token"], inherit_value=True)],
    )
    result = runner.invoke(cli, ["--token", "abc", "sub"])
    assert result.exit_code == 0, result.output
    assert "token" not in seen["parent_params"]
    assert seen["sub"]["token"] is None


def test_options_without_keyword_do_not_inherit(runner):
    """R12: only options that opt in inherit; a plain same-named option stays None."""
    cli, seen = _make_cli(
        [click.Option(["--name"]), click.Option(["--region"])],
        [click.Option(["--name"]), click.Option(["--region"], inherit_value=True)],
    )
    result = runner.invoke(cli, ["--name", "alice", "--region", "eu", "sub"])
    assert result.exit_code == 0, result.output
    assert seen["sub"] == {"name": None, "region": "eu"}


def test_without_ancestor_holder_behaves_like_without_keyword(runner):
    """R12: with no parent or no ancestor holding the name, behaviour equals the plain option."""
    scenarios = [
        ({"default": "d"}, [], None, None),
        ({"default": "d"}, ["--name", "x"], None, None),
        ({"envvar": "IV_ONLY_NAME"}, [], None, "e"),
        ({"prompt": True}, [], "typed\n", None),
        ({"required": True}, [], None, None),
        ({"deprecated": True}, ["--name", "x"], None, None),
    ]

    def run(layout, kwargs, argv, input_text, env_value, extra):
        def callback(name):
            ctx = click.get_current_context()
            source = ctx.get_parameter_source("name")
            click.echo(f"name={name!r} source={source.name}")

        cmd = click.Command(
            "sub",
            params=[click.Option(["--name"], **kwargs, **extra)],
            callback=callback,
        )
        if layout == "nested":
            root = click.Group(
                "cli",
                params=[click.Option(["--other"])],
                callback=lambda other: None,
                commands=[cmd],
            )
            args = ["--other", "z", "sub", *argv]
        else:
            root = cmd
            args = list(argv)
        result = runner.invoke(
            root, args, input=input_text, env={"IV_ONLY_NAME": env_value}
        )
        return result.exit_code, result.output

    for layout in ("top", "nested"):
        for kwargs, argv, input_text, env_value in scenarios:
            expected = run(layout, kwargs, argv, input_text, env_value, {})
            actual = run(
                layout, kwargs, argv, input_text, env_value, {"inherit_value": True}
            )
            assert actual == expected, (layout, kwargs, argv)


def test_info_dict_and_help_record_unchanged():
    """R12: to_info_dict() and the help record are identical with and without the keyword."""
    configs = [
        {},
        {"default": "x", "show_default": True, "help": "Some help."},
        {"is_flag": True},
        {"count": True},
        {"required": True, "envvar": "IV_ENV", "show_envvar": True},
        {"prompt": True},
        {"multiple": True, "type": int},
    ]
    command = click.Command("cmd", context_settings={"terminal_width": 80})
    ctx = click.Context(command, terminal_width=80)
    assert ctx.terminal_width == 80
    for kwargs in configs:
        plain = click.Option(["--name"], **kwargs)
        inheriting = click.Option(["--name"], inherit_value=True, **kwargs)
        assert inheriting.inherit_value is True, kwargs
        info = inheriting.to_info_dict()
        assert info == plain.to_info_dict(), kwargs
        assert "inherit_value" not in info, kwargs
        assert inheriting.get_help_record(ctx) == plain.get_help_record(ctx), kwargs
