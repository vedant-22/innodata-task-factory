import collections.abc
import types

import pytest

import click
from click.testing import CliRunner


def _make_group(strict, default_map=None, chain=False):
    settings = {}
    if strict is not None:
        settings["strict_default_map"] = strict
    if default_map is not None:
        settings["default_map"] = default_map

    @click.group(context_settings=settings, chain=chain)
    @click.option("--name", default="n")
    def cli(name):
        click.echo(f"name={name}")

    @cli.command()
    @click.option("--dry-run", is_flag=True)
    def sync(dry_run):
        click.echo(f"dry_run={dry_run}")

    @cli.command()
    @click.option("--level", default=0, type=int)
    def other(level):
        click.echo(f"level={level}")

    return cli


def test_example1_unknown_key_with_suggestion():
    """R2: unknown key gives the exact usage error with one suggestion, callback not run."""
    called = []

    @click.command(
        context_settings={"strict_default_map": True, "default_map": {"verbos": True}}
    )
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        called.append(verbose)
        click.echo(f"verbose={verbose}")

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: No such default 'verbos' for 'cli'. Did you mean 'verbose'?\n"
    )
    assert called == []


@pytest.mark.parametrize(
    ("key", "expected_line"),
    [
        (
            "alpha",
            "Error: No such default 'alpha' for 'cli'. "
            "(Did you mean one of: 'alpha1', 'alpha2'?)\n",
        ),
        ("zzzzz", "Error: No such default 'zzzzz' for 'cli'.\n"),
    ],
    ids=["several_matches", "no_match"],
)
def test_suggestion_formats(key, expected_line):
    """R2: several matches use the 'one of' form sorted; no match ends at '.'."""

    @click.command(
        context_settings={"strict_default_map": True, "default_map": {key: 1}}
    )
    @click.option("--alpha2", default=0)
    @click.option("--alpha1", default=0)
    def cli(alpha1, alpha2):
        click.echo("ran")

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert result.output.endswith(expected_line)
    assert "ran" not in result.output


def test_group_unknown_key_suggests_subcommand():
    """R2: for a Group, subcommand names are possibilities for suggestions."""
    cli = _make_group(True, {"synk": {}})
    result = CliRunner().invoke(cli, ["sync"])
    assert result.exit_code == 2
    assert "Error: No such default 'synk' for 'cli'. Did you mean 'sync'?\n" in (
        result.output
    )
    assert "dry_run=" not in result.output


@pytest.mark.parametrize(
    "default_map",
    [
        {
            "name": "cfg",
            "help": False,
            "sync": {"dry_run": True},
            "other": None,
        },
        {"name": "cfg", "sync": types.MappingProxyType({"dry_run": True})},
        {},
        None,
    ],
    ids=["params_help_and_subcommands", "mapping_proxy_submap", "empty", "none"],
)
def test_valid_default_map_same_as_setting_off(default_map):
    """R1: valid keys (params, help, subcommands with mapping/None) behave like setting off."""
    if default_map is not None:
        assert all(
            v is None or not isinstance(v, dict) or isinstance(v, collections.abc.Mapping)
            for v in default_map.values()
        )
    runner = CliRunner()
    on = runner.invoke(_make_group(True, default_map), ["sync"])
    off = runner.invoke(_make_group(False, default_map), ["sync"])
    assert on.exception is None, on.output
    assert on.exit_code == 0
    assert on.exit_code == off.exit_code
    assert on.output == off.output
    if default_map and "name" in default_map:
        assert "name=cfg" in on.output
        assert "dry_run=True" in on.output


def test_example3_scalar_subcommand_entry():
    """R3: a scalar value under a subcommand key is rejected at the group level."""

    @click.group(
        context_settings={"strict_default_map": True, "default_map": {"sync": 5}}
    )
    def cli():
        pass

    @cli.command()
    def sync():
        click.echo("synced")

    result = CliRunner().invoke(cli, ["sync"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS] COMMAND [ARGS]...\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid default map entry 'sync' for 'cli': expected a mapping.\n"
    )
    assert "synced" not in result.output


def test_non_mapping_entry_for_subcommand_not_invoked():
    """R3: the non-mapping error is raised even when another subcommand is invoked."""
    cli = _make_group(True, {"sync": [1, 2]})
    result = CliRunner().invoke(cli, ["other"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid default map entry 'sync' for 'cli': expected a mapping.\n"
        in result.output
    )
    assert "level=" not in result.output


def test_key_matching_group_param_accepted_whatever_value():
    """R3: a key equal to a group parameter name is accepted even if it is also a subcommand."""

    @click.group(
        context_settings={"strict_default_map": True, "default_map": {"sync": 5}}
    )
    @click.option("--sync", "sync", default=0, type=int)
    def cli(sync):
        click.echo(f"group_sync={sync}")

    @cli.command("sync")
    def sync_cmd():
        click.echo("synced")

    @cli.command()
    def other():
        click.echo("other ran")

    result = CliRunner().invoke(cli, ["other"])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "group_sync=5" in result.output
    assert "other ran" in result.output


@pytest.mark.parametrize(
    ("default_map", "expected", "unexpected"),
    [
        (
            {"zzz": 1, "sync": 5},
            "No such default 'zzz' for 'cli'.",
            "Invalid default map entry",
        ),
        (
            {"sync": 5, "zzz": 1},
            "Invalid default map entry 'sync' for 'cli': expected a mapping.",
            "No such default",
        ),
        (
            {"aaa": 1, "zzz": 2},
            "No such default 'aaa' for 'cli'.",
            "'zzz'",
        ),
    ],
    ids=["unknown_first", "non_mapping_first", "two_unknown"],
)
def test_only_first_offending_key_reported(default_map, expected, unexpected):
    """R4: only the first offending key in iteration order is reported."""
    cli = _make_group(True, default_map)
    result = CliRunner().invoke(cli, ["other"])
    assert result.exit_code == 2
    assert expected in result.output
    assert unexpected not in result.output


def test_unset_values_are_skipped():
    """R4: keys whose value is click._utils.UNSET count as absent."""
    from click._utils import UNSET

    @click.command(
        context_settings={
            "strict_default_map": True,
            "default_map": {"bogus": UNSET, "name": "cfg"},
        }
    )
    @click.option("--name", default="x")
    def cli(name):
        click.echo(f"name={name}")

    result = CliRunner().invoke(cli, [])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "name=cfg" in result.output


def test_earlier_parse_errors_take_precedence():
    """R4: missing required option and extra-argument errors win over the default-map check."""

    @click.command(
        context_settings={"strict_default_map": True, "default_map": {"bogus": 1}}
    )
    @click.option("--req", required=True)
    def cli(req):
        click.echo("ran")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "No such default" not in result.output

    result = runner.invoke(cli, ["--req", "x", "extra"])
    assert result.exit_code == 2
    assert "Got unexpected extra argument (extra)" in result.output
    assert "No such default" not in result.output


def test_token_normalize_func_not_applied_to_keys():
    """R4: keys are compared exactly; token_normalize_func is not applied."""

    @click.command(
        context_settings={
            "strict_default_map": True,
            "default_map": {"VERBOSE": True},
            "token_normalize_func": lambda t: t.lower(),
        }
    )
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert "Error: No such default 'VERBOSE' for 'cli'." in result.output


def test_example2_eager_callback_map_checked_at_subcommand():
    """R5, R6: map assigned by an eager callback is validated at the subcommand level."""

    def load_config(ctx, param, value):
        if value:
            ctx.default_map = {"sync": {"dryrun": True}}

    @click.group(context_settings={"strict_default_map": True})
    @click.option(
        "--profile",
        is_flag=True,
        is_eager=True,
        expose_value=False,
        callback=load_config,
    )
    def cli():
        pass

    @cli.command()
    @click.option("--dry-run", is_flag=True)
    def sync(dry_run):
        click.echo(f"dry_run={dry_run}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--profile", "sync"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli sync [OPTIONS]\n"
        "Try 'cli sync --help' for help.\n"
        "\n"
        "Error: No such default 'dryrun' for 'cli sync'. Did you mean 'dry_run'?\n"
    )

    ok = runner.invoke(cli, ["sync"])
    assert ok.exception is None, ok.output
    assert ok.exit_code == 0
    assert "dry_run=False" in ok.output


def test_eager_callback_map_checked_on_same_command():
    """R5: a bad key in a map assigned by an eager callback on the command is reported."""

    def load_config(ctx, param, value):
        if value:
            ctx.default_map = {"nope": 1}

    @click.command(context_settings={"strict_default_map": True})
    @click.option(
        "--profile",
        is_flag=True,
        is_eager=True,
        expose_value=False,
        callback=load_config,
    )
    @click.option("--name", default="x")
    def cli(name):
        click.echo(name)

    result = CliRunner().invoke(cli, ["--profile"])
    assert result.exit_code == 2
    assert "Error: No such default 'nope' for 'cli'." in result.output


def test_example4_version_with_broken_map():
    """R5: --version still works with a broken default_map."""

    @click.command(
        context_settings={"strict_default_map": True, "default_map": {"nope": 1}}
    )
    @click.version_option("1.0", prog_name="cli")
    @click.option("--name", default="x")
    def cli(name):
        click.echo(name)

    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert result.output == "cli, version 1.0\n"


@pytest.mark.parametrize("source", ["settings", "callback"])
def test_help_with_broken_map(source):
    """R5: --help prints help with exit code 0 despite a broken map."""

    def load_config(ctx, param, value):
        if value:
            ctx.default_map = {"nope": 1, "sync": 5}

    settings = {"strict_default_map": True, "terminal_width": 80}
    if source == "settings":
        settings["default_map"] = {"nope": 1, "sync": 5}

    @click.group(context_settings=settings)
    @click.option(
        "--profile",
        is_flag=True,
        is_eager=True,
        expose_value=False,
        callback=load_config,
    )
    def cli():
        pass

    @cli.command()
    def sync():
        click.echo("synced")

    args = ["--help"] if source == "settings" else ["--profile", "--help"]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0
    assert "Usage: cli [OPTIONS]" in result.output
    assert "No such default" not in result.output
    assert "Invalid default map entry" not in result.output


def test_subcommand_inherits_and_error_ctx_is_subcommand():
    """R6, R10: subcommand inherits the setting; error ctx is the subcommand's context."""
    seen = {}

    @click.group(
        context_settings={
            "strict_default_map": True,
            "default_map": {"sync": {"dryrun": True}, "other": {"level": 3}},
        }
    )
    def cli():
        pass

    @cli.command()
    @click.option("--dry-run", is_flag=True)
    def sync(dry_run):
        click.echo("synced")

    @cli.command()
    @click.option("--level", default=0, type=int)
    @click.pass_context
    def other(ctx, level):
        seen["strict"] = ctx.strict_default_map
        click.echo(f"level={level}")

    result = CliRunner().invoke(cli, ["other"])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "level=3" in result.output
    assert seen["strict"] is True

    with pytest.raises(click.UsageError) as exc_info:
        cli.main(["sync"], prog_name="cli", standalone_mode=False)
    exc = exc_info.value
    assert exc.exit_code == 2
    assert exc.ctx is not None
    assert exc.ctx.command is sync
    assert exc.ctx.command_path == "cli sync"
    assert str(exc) == "No such default 'dryrun' for 'cli sync'."


def test_subcommand_can_opt_out():
    """R6: a subcommand with strict_default_map False does not check its own level."""
    seen = {}

    @click.group(
        context_settings={
            "strict_default_map": True,
            "default_map": {"sync": {"bogus": 1}},
        }
    )
    def cli():
        pass

    @cli.command(context_settings={"strict_default_map": False})
    @click.pass_context
    def sync(ctx):
        seen["strict"] = ctx.strict_default_map
        click.echo("synced")

    result = CliRunner().invoke(cli, ["sync"])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "synced" in result.output
    assert seen["strict"] is False


def _make_chain(default_map):
    @click.group(
        chain=True,
        context_settings={"strict_default_map": True, "default_map": default_map},
    )
    @click.option("--g", default=0)
    def cli(g):
        pass

    @cli.command()
    @click.option("--x", default=0)
    def a(x):
        click.echo(f"a x={x}")

    @cli.command()
    @click.option("--y", default=0)
    def b(y):
        click.echo(f"b y={y}")

    @cli.command()
    @click.option("--z", default=0)
    def c(z):
        click.echo(f"c z={z}")

    return cli


def test_chain_invoked_subcommand_bad_key():
    """R7: a bad key in the sub-map of any invoked chained subcommand is reported."""
    cli = _make_chain({"g": 1, "a": {"x": 1}, "b": {"bogus": 2}})
    result = CliRunner().invoke(cli, ["a", "b"])
    assert result.exit_code == 2
    assert "No such default 'bogus' for 'cli b'." in result.output


def test_chain_uninvoked_submap_contents_not_checked():
    """R7: contents of sub-maps of chained subcommands that are not invoked are not checked."""
    cli = _make_chain({"g": 1, "a": {"x": 1}, "b": {"y": 2}, "c": {"bogus": 3}})
    result = CliRunner().invoke(cli, ["a", "b"])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "a x=1" in result.output
    assert "b y=2" in result.output


def test_chain_group_level_checks_uninvoked_shape():
    """R7, R3: the chained group checks that uninvoked subcommand entries are mappings."""
    cli = _make_chain({"a": {"x": 1}, "c": 5})
    result = CliRunner().invoke(cli, ["a", "b"])
    assert result.exit_code == 2
    assert (
        "Invalid default map entry 'c' for 'cli': expected a mapping." in result.output
    )


def test_shell_completion_get_completions_skips_check():
    """R8: ShellComplete.get_completions runs no check and matches the setting off."""
    from click.shell_completion import ShellComplete

    default_map = {"nope": 1, "other": 5, "sync": {"dryrun": True}}

    def words(strict, args, incomplete):
        cli = _make_group(strict, default_map)
        comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
        return [c.value for c in comp.get_completions(args, incomplete)]

    on_top = words(True, [], "")
    assert on_top == words(False, [], "")
    assert "sync" in on_top

    on_sub = words(True, ["sync"], "--")
    assert on_sub == words(False, ["sync"], "--")
    assert "--dry-run" in on_sub


def test_shell_completion_env_vars_skip_check():
    """R8: completion through COMP_WORDS/COMP_CWORD and _CLI_COMPLETE raises no error."""
    default_map = {"nope": 1, "other": 5, "sync": {"dryrun": True}}
    env = {
        "COMP_WORDS": "cli sync --",
        "COMP_CWORD": "2",
        "_CLI_COMPLETE": "zsh_complete",
    }
    runner = CliRunner()
    on = runner.invoke(_make_group(True, default_map), env=env)
    off = runner.invoke(_make_group(False, default_map), env=env)
    assert on.exit_code == 0
    assert on.output == off.output
    assert "--dry-run" in on.output
    assert "No such default" not in on.output


def test_setting_off_ignores_unknown_keys():
    """R9, R6: without the setting unknown keys and non-mapping entries are ignored."""
    seen = {}

    @click.group(context_settings={"default_map": {"bogus": 1, "sync": 5}})
    @click.option("--name", default="n")
    @click.pass_context
    def cli(ctx, name):
        seen["group"] = ctx.strict_default_map
        click.echo(f"name={name}")

    @cli.command()
    def other():
        click.echo("other ran")

    @click.command(
        context_settings={"strict_default_map": False, "default_map": {"verbos": True}}
    )
    @click.option("--verbose", is_flag=True)
    @click.pass_context
    def single(ctx, verbose):
        seen["single"] = ctx.strict_default_map
        click.echo(f"verbose={verbose}")

    runner = CliRunner()
    result = runner.invoke(cli, ["other"])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert "other ran" in result.output
    assert seen["group"] is False

    result = runner.invoke(single, [])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert result.output == "verbose=False\n"
    assert seen["single"] is False


def test_context_constructor_and_inheritance():
    """R10, R6: Context keyword, default False, and inheritance from the parent."""
    cmd = click.Command("cmd")
    group = click.Group("grp")

    assert click.Context(cmd, strict_default_map=True).strict_default_map is True
    assert click.Context(cmd).strict_default_map is False

    parent_on = click.Context(group, strict_default_map=True)
    assert click.Context(cmd, parent=parent_on).strict_default_map is True
    assert (
        click.Context(cmd, parent=parent_on, strict_default_map=False)
        .strict_default_map
        is False
    )

    parent_off = click.Context(group)
    assert click.Context(cmd, parent=parent_off).strict_default_map is False
    assert (
        click.Context(cmd, parent=parent_off, strict_default_map=True)
        .strict_default_map
        is True
    )


def test_main_standalone_false_raises_usage_error():
    """R10, R2: standalone_mode=False raises UsageError; str has no suggestion, format_message has it."""

    @click.command(
        context_settings={"strict_default_map": True, "default_map": {"verbos": True}}
    )
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    with pytest.raises(click.UsageError) as exc_info:
        cli.main([], prog_name="cli", standalone_mode=False)
    exc = exc_info.value
    assert exc.exit_code == 2
    assert exc.ctx is not None
    assert exc.ctx.command is cli
    assert str(exc) == "No such default 'verbos' for 'cli'."
    assert exc.format_message() == (
        "No such default 'verbos' for 'cli'. Did you mean 'verbose'?"
    )
