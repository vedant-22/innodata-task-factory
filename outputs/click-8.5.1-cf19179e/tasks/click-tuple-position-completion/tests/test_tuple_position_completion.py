"""Acceptance tests for opt-in per-position shell completion of tuple-typed
parameters: ``Tuple(complete_items=True)`` and ``Context.partial_values``.
"""

import pytest

import click
import click.shell_completion

_MISSING = "<context has no partial_values attribute>"


def _complete(cli, args, incomplete):
    comp = click.shell_completion.ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return comp.get_completions(list(args), incomplete)


def _words(cli, args, incomplete):
    return [item.value for item in _complete(cli, args, incomplete)]


def _pv(ctx):
    return getattr(ctx, "partial_values", _MISSING)


class _RecordingChoice(click.Choice):
    """A Choice that records what the completion machinery hands to it."""

    def __init__(self, choices, log):
        super().__init__(choices)
        self.log = log

    def shell_complete(self, ctx, param, incomplete):
        parent = ctx.parent
        self.log.append(
            {
                "partial_values": _pv(ctx),
                "parent_partial_values": None if parent is None else _pv(parent),
                "command": ctx.command.name,
                "incomplete": incomplete,
            }
        )
        return super().shell_complete(ctx, param, incomplete)


class _EchoType(click.ParamType):
    """A type that returns its own sentinel items and records its inputs."""

    name = "echo"

    def __init__(self, label, log):
        self.label = label
        self.log = log

    def shell_complete(self, ctx, param, incomplete):
        items = [click.shell_completion.CompletionItem(f"{self.label}:{incomplete}")]
        self.log.append((self.label, ctx, param, incomplete, items))
        return items


class _RecordingCommand(click.Command):
    def shell_complete(self, ctx, incomplete):
        self.completion_log.append(_pv(ctx))
        return super().shell_complete(ctx, incomplete)


class _RecordingGroup(click.Group):
    def shell_complete(self, ctx, incomplete):
        self.completion_log.append(_pv(ctx))
        return super().shell_complete(ctx, incomplete)


def _pair():
    """PAIR of the specification: a fresh opted-in tuple of two choices."""
    return click.Tuple(
        [click.Choice(["a", "b"]), click.Choice(["x", "y"])], complete_items=True
    )


def _rec_pair(log):
    """Like PAIR, but the element types record their calls into ``log``."""
    return click.Tuple(
        [_RecordingChoice(["a", "b"], log), _RecordingChoice(["x", "y"], log)],
        complete_items=True,
    )


def _non_opted_pair(kind):
    choices = (click.Choice(["a", "b"]), click.Choice(["x", "y"]))
    if kind == "default":
        return click.Tuple(list(choices))
    if kind == "explicit-false":
        return click.Tuple(list(choices), complete_items=False)
    return choices  # tuple literal


def _bash_env(words, cword):
    return {
        "_CLI_COMPLETE": "bash_complete",
        "COMP_WORDS": words,
        "COMP_CWORD": cword,
    }


# --------------------------------------------------------------------- R1


@pytest.mark.parametrize(
    ("args", "incomplete", "expect"),
    [
        (["--pair"], "", ["a", "b"]),
        (["--pair", "a"], "", ["x", "y"]),
        (["--pair", "a"], "y", ["y"]),
    ],
    ids=["first-position", "second-position", "second-position-prefix"],
)
def test_tuple_option_completes_each_position(args, incomplete, expect):
    """R1: each position of an opted-in tuple option completes from its own type."""
    cli = click.Command("cli", params=[click.Option(["--pair"], type=_pair())])
    assert _words(cli, args, incomplete) == expect


def test_tuple_option_complete_after_last_value():
    """R1: the second value completes, and a fully typed option gives []."""
    cli = click.Command("cli", params=[click.Option(["--pair"], type=_pair())])
    assert _words(cli, ["--pair", "a"], "") == ["x", "y"]
    assert _words(cli, ["--pair", "a", "x"], "") == []


def test_bash_protocol_tuple_option_second_value(runner):
    """R1, R5: Example 1, bash protocol completes the second tuple value."""

    @click.command()
    @click.option(
        "--pair",
        type=click.Tuple(
            [click.Choice(["a", "b"]), click.Choice(["x", "y"])],
            complete_items=True,
        ),
    )
    def cli(pair):
        click.echo(pair)

    result = runner.invoke(cli, [], env=_bash_env("cli --pair a", "3"))
    assert result.exit_code == 0
    assert result.output == "plain,x\nplain,y\n"


# --------------------------------------------------------------------- R2


def test_tuple_shell_complete_direct_call():
    """R2: Tuple.shell_complete delegates to the type at len(ctx.partial_values)."""
    t = click.Tuple(
        [click.Choice(["a", "b"]), click.Choice(["x", "y"])], complete_items=True
    )
    assert t.complete_items is True
    param = click.Option(["--pair"], type=t)
    ctx = click.Context(click.Command("cli"))
    assert [c.value for c in t.shell_complete(ctx, param, "")] == ["a", "b"]
    ctx.partial_values = ("a",)
    assert [c.value for c in t.shell_complete(ctx, param, "x")] == ["x"]


def test_tuple_shell_complete_passes_ctx_param_incomplete_through():
    """R2: the element type gets the same ctx, param and incomplete; its result is returned."""
    log = []
    t = click.Tuple(
        [_EchoType("first", log), _EchoType("second", log), _EchoType("third", log)],
        complete_items=True,
    )
    param = click.Option(["--trip"], type=t)
    ctx = click.Context(click.Command("cli"))
    for partial, label in [((), "first"), (("p",), "second"), (("p", "q"), "third")]:
        ctx.partial_values = partial
        log.clear()
        result = t.shell_complete(ctx, param, "inc")
        assert log, f"element type {label!r} was not called"
        got_label, got_ctx, got_param, got_incomplete, items = log[-1]
        assert got_label == label
        assert got_ctx is ctx
        assert got_param is param
        assert got_incomplete == "inc"
        assert result == items


def test_tuple_shell_complete_no_completion_types_and_out_of_range():
    """R2: str/int elements give [], a position past the end gives [] without error."""
    ctx = click.Context(click.Command("cli"))

    mixed = click.Tuple([str, int, click.Choice(["p", "q"])], complete_items=True)
    mixed_param = click.Option(["--mixed"], type=mixed)
    ctx.partial_values = ("s", "1")
    assert [c.value for c in mixed.shell_complete(ctx, mixed_param, "")] == ["p", "q"]
    ctx.partial_values = ()
    assert mixed.shell_complete(ctx, mixed_param, "") == []
    ctx.partial_values = ("s",)
    assert mixed.shell_complete(ctx, mixed_param, "") == []

    t = _pair()
    param = click.Option(["--pair"], type=t)
    ctx.partial_values = ("a",)
    assert [c.value for c in t.shell_complete(ctx, param, "")] == ["x", "y"]
    ctx.partial_values = ("a", "x")
    assert t.shell_complete(ctx, param, "") == []
    ctx.partial_values = ("a", "x", "q")
    assert t.shell_complete(ctx, param, "") == []


# --------------------------------------------------------------------- R3


def test_partial_values_default_on_new_contexts():
    """R3: direct and make_context contexts have partial_values == (), not in info dict."""
    ctx = click.Context(click.Command("cli"))
    assert ctx.partial_values == ()
    assert "partial_values" not in ctx.to_info_dict()

    cmd = click.Command("cli", params=[click.Option(["--pair"], nargs=2)])
    with cmd.make_context("cli", ["--pair", "a", "b"]) as made:
        assert made.partial_values == ()


def test_partial_values_is_writable_and_per_context():
    """R3: plain writable attribute; a child context starts with ()."""
    parent = click.Context(click.Command("cli"))
    assert parent.partial_values == ()
    parent.partial_values = ("a",)
    assert parent.partial_values == ("a",)
    child = click.Context(click.Command("sub"), parent=parent, info_name="sub")
    assert child.partial_values == ()
    assert parent.partial_values == ("a",)


def test_partial_values_empty_in_normal_invocation(runner):
    """R3: a callback in a normal invocation sees ctx.partial_values == ()."""

    @click.command()
    @click.option("--pair", nargs=2)
    @click.pass_context
    def cli(ctx, pair):
        click.echo(repr(ctx.partial_values))

    result = runner.invoke(cli, ["--pair", "a", "b"])
    assert result.exit_code == 0
    assert result.output == "()\n"


def test_single_value_argument_target_has_empty_partial_values():
    """R3: an nargs=1 argument callback sees ctx.partial_values == ()."""
    log = []

    def cb(ctx, param, incomplete):
        log.append(_pv(ctx))
        return []

    cli = click.Command(
        "cli", params=[click.Argument(["x"]), click.Argument(["y"], shell_complete=cb)]
    )
    _complete(cli, ["v"], "")
    assert log, "callback was not called"
    assert log[-1] == ()


def test_variadic_argument_target_has_empty_partial_values():
    """R3: an nargs=-1 argument callback sees () however many values were typed."""
    log = []

    def cb(ctx, param, incomplete):
        log.append(_pv(ctx))
        return []

    cli = click.Command(
        "cli", params=[click.Argument(["files"], nargs=-1, shell_complete=cb)]
    )
    _complete(cli, ["f1", "f2"], "")
    assert log, "callback was not called"
    assert log[-1] == ()


@pytest.mark.parametrize(
    ("args", "incomplete"),
    [([], "--"), (["--pair", "a", "x"], "")],
    ids=["option-names", "after-complete-tuple-option"],
)
def test_command_target_has_empty_partial_values(args, incomplete):
    """R3, R1: when the command completes, ctx.partial_values == ()."""
    cli = _RecordingCommand("cli", params=[click.Option(["--pair"], type=_pair())])
    cli.completion_log = []
    _complete(cli, args, incomplete)
    assert cli.completion_log, "Command.shell_complete was not called"
    assert cli.completion_log[-1] == ()


def test_group_subcommand_names_have_empty_partial_values():
    """R3: when a group completes subcommand names, ctx.partial_values == ()."""
    cli = _RecordingGroup(
        "cli",
        commands=[click.Command("sub", params=[click.Option(["--pair"], type=_pair())])],
    )
    cli.completion_log = []
    assert _words(cli, [], "") == ["sub"]
    assert cli.completion_log, "Group.shell_complete was not called"
    assert cli.completion_log[-1] == ()


# --------------------------------------------------------------------- R4


@pytest.mark.parametrize(
    "kind",
    ["default", "explicit-false", "literal"],
    ids=["default", "explicit-false", "literal"],
)
def test_non_opted_in_tuple_gives_no_completions(kind):
    """R4: a tuple type that did not opt in returns [] and has complete_items False."""
    param = click.Option(["--pair"], type=_non_opted_pair(kind))
    cli = click.Command("cli", params=[param])
    assert _words(cli, ["--pair"], "") == []
    assert _words(cli, ["--pair", "a"], "") == []
    assert isinstance(param.type, click.Tuple)
    assert param.type.complete_items is False
    ctx = click.Context(click.Command("cli"))
    for partial in [(), ("a",)]:
        ctx.partial_values = partial
        assert param.type.shell_complete(ctx, param, "") == []


def test_inferred_tuple_types_do_not_opt_in():
    """R4: tuple types Click creates from a literal or a default have complete_items False."""
    literal = click.Option(
        ["--pair"], type=(click.Choice(["a", "b"]), click.Choice(["x", "y"]))
    )
    assert isinstance(literal.type, click.Tuple)
    assert literal.type.complete_items is False

    inferred = click.Option(["--pt"], multiple=True, default=[("a", "x")])
    assert isinstance(inferred.type, click.Tuple)
    assert inferred.type.complete_items is False


def test_complete_items_does_not_change_info_dict_name_or_arity():
    """R4: to_info_dict, name and arity are identical with and without the switch."""
    on = click.Tuple([str, int], complete_items=True)
    off = click.Tuple([str, int])
    assert on.to_info_dict() == off.to_info_dict()
    assert "complete_items" not in on.to_info_dict()
    assert on.name == off.name
    assert on.arity == off.arity == 2


def test_complete_items_does_not_change_conversion(runner):
    """R4: with complete_items=True conversion still yields ('a', 1)."""

    @click.command()
    @click.option("--pair", type=click.Tuple([str, int], complete_items=True))
    def cli(pair):
        click.echo(pair)

    result = runner.invoke(cli, ["--pair", "a", "1"])
    assert result.exit_code == 0
    assert result.output == "('a', 1)\n"


def test_complete_items_is_writable_and_positional():
    """R4, R2: complete_items is read on each call; setting it True switches completion on."""
    param = click.Option(
        ["--pair"], type=(click.Choice(["a", "b"]), click.Choice(["x", "y"]))
    )
    cli = click.Command("cli", params=[param])
    assert _words(cli, ["--pair"], "") == []
    param.type.complete_items = True
    assert param.type.complete_items is True
    assert _words(cli, ["--pair"], "") == ["a", "b"]
    assert _words(cli, ["--pair", "a"], "") == ["x", "y"]

    positional = click.Tuple([click.Choice(["a", "b"]), click.Choice(["x", "y"])], True)
    assert positional.complete_items is True
    ctx = click.Context(click.Command("cli"))
    pos_param = click.Option(["--pos"], type=positional)
    assert [c.value for c in positional.shell_complete(ctx, pos_param, "")] == [
        "a",
        "b",
    ]


# --------------------------------------------------------------------- R5


@pytest.mark.parametrize(
    ("args", "expect_pv", "expect_words"),
    [
        (["--pair"], (), ["a", "b"]),
        (["--pair", "zzz"], ("zzz",), ["x", "y"]),
    ],
    ids=["no-values-yet", "unvalidated-first-value"],
)
def test_option_partial_values_are_raw_typed_values(args, expect_pv, expect_words):
    """R5: partial_values holds the raw values after the option name, unvalidated."""
    log = []
    cli = click.Command("cli", params=[click.Option(["--pair"], type=_rec_pair(log))])
    assert _words(cli, args, "") == expect_words
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == expect_pv


def test_option_partial_values_are_not_converted():
    """R5: typed values stay raw strings (an int element is not converted)."""
    log = []
    t = click.Tuple([int, _RecordingChoice(["x", "y"], log)], complete_items=True)
    cli = click.Command("cli", params=[click.Option(["--num"], type=t)])
    assert _words(cli, ["--num", "007"], "") == ["x", "y"]
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == ("007",)


def test_option_partial_values_keep_order_for_three_values():
    """R5, R2: two typed values of a 3-tuple are kept in order; third type completes."""
    log = []
    trip = click.Tuple(
        [
            _RecordingChoice(["p"], log),
            _RecordingChoice(["q"], log),
            _RecordingChoice(["c", "d"], log),
        ],
        complete_items=True,
    )
    cli = click.Command("cli", params=[click.Option(["--trip"], type=trip)])
    assert _words(cli, ["--trip", "1", "2"], "") == ["c", "d"]
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == ("1", "2")


def test_single_value_option_has_empty_partial_values():
    """R5: for an option with nargs=1 partial_values is ()."""
    log = []
    cli = click.Command(
        "cli", params=[click.Option(["--name"], type=_RecordingChoice(["p", "q"], log))]
    )
    assert _words(cli, ["--name"], "") == ["p", "q"]
    assert log, "type was not asked for completions"
    assert log[-1]["partial_values"] == ()


def test_choice_with_nargs_two_keeps_words_and_sets_partial_values():
    """R5: a non-Tuple nargs=2 option completes as before but partial_values is set."""
    log = []
    cli = click.Command(
        "cli",
        params=[click.Option(["-c"], type=_RecordingChoice(["a", "b"], log), nargs=2)],
    )
    assert _words(cli, ["-c", "a"], "") == ["a", "b"]
    assert log, "type was not asked for completions"
    assert log[-1]["partial_values"] == ("a",)


# --------------------------------------------------------------------- R6


@pytest.mark.parametrize(
    ("args", "expect_pv", "expect_words"),
    [
        (["--pair", "a", "x", "--pair"], (), ["a", "b"]),
        (["--pair", "a", "x", "--pair", "b"], ("b",), ["x", "y"]),
    ],
    ids=["new-occurrence-empty", "new-occurrence-one-value"],
)
def test_multiple_option_restarts_each_occurrence(args, expect_pv, expect_words):
    """R6: each occurrence of a multiple tuple option starts again at position 0."""
    log = []
    cli = click.Command(
        "cli",
        params=[click.Option(["--pair"], multiple=True, type=_rec_pair(log))],
    )
    assert _words(cli, args, "") == expect_words
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == expect_pv


# --------------------------------------------------------------------- R7


def test_joined_option_value_completes_first_position():
    """R7: --pair=a completes the first position with incomplete 'a'."""
    log = []
    cli = click.Command("cli", params=[click.Option(["--pair"], type=_rec_pair(log))])
    assert _words(cli, [], "--pair=a") == ["a"]
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == ()
    assert log[-1]["incomplete"] == "a"


def test_lone_equals_completes_first_position():
    """R7: an incomplete '=' after the option name completes the first position."""
    cli = click.Command("cli", params=[click.Option(["--pair"], type=_pair())])
    assert _words(cli, ["--pair"], "=") == ["a", "b"]


def test_joined_value_new_occurrence_of_multiple_option():
    """R7, R6: --pair=b after a complete occurrence restarts at position 0."""
    log = []
    cli = click.Command(
        "cli",
        params=[click.Option(["--pair"], multiple=True, type=_rec_pair(log))],
    )
    assert _words(cli, ["--pair", "a", "x"], "--pair=b") == ["b"]
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == ()


def test_bash_protocol_joined_value_multiple_option(runner):
    """R7, R6: Example 4, bash protocol for --pair=b on a multiple tuple option."""

    @click.command()
    @click.option(
        "--pair",
        multiple=True,
        type=click.Tuple(
            [click.Choice(["a", "b"]), click.Choice(["x", "y"])],
            complete_items=True,
        ),
    )
    def cli(pair):
        click.echo(pair)

    result = runner.invoke(cli, [], env=_bash_env("cli --pair a x --pair=b", "4"))
    assert result.exit_code == 0
    assert result.output == "plain,b\n"


# --------------------------------------------------------------------- R8


def _r8_cli(log):
    return click.Command(
        "cli",
        params=[click.Argument(["name"]), click.Argument(["pair"], type=_rec_pair(log))],
    )


@pytest.mark.parametrize(
    ("args", "expect_pv", "expect_words"),
    [
        (["n"], (), ["a", "b"]),
        (["n", "a"], ("a",), ["x", "y"]),
    ],
    ids=["first-position", "second-position"],
)
def test_tuple_argument_after_other_argument(args, expect_pv, expect_words):
    """R8: earlier arguments remove their tokens; the rest are the partial values."""
    log = []
    cli = _r8_cli(log)
    assert _words(cli, args, "") == expect_words
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == expect_pv


def test_tuple_argument_complete_or_not_yet_target():
    """R8: complete tuple argument gives []; before `name` is typed, [] as well."""
    log = []
    cli = _r8_cli(log)
    assert _words(cli, ["n", "a"], "") == ["x", "y"]
    assert _words(cli, ["n", "a", "x"], "") == []
    assert _words(cli, [], "") == []


# --------------------------------------------------------------------- R9


_R9_CASES = [
    (["a", "-z", "1"], ("a",), ["x", "y"]),
    (["-z", "1", "a"], ("a",), ["x", "y"]),
    (["--verbose", "a"], ("a",), ["x", "y"]),
    (["a", "--verbose"], ("a",), ["x", "y"]),
    (["--size", "1", "2", "a"], ("a",), ["x", "y"]),
    (["--zone=1", "a"], ("a",), ["x", "y"]),
    (["--", "a"], ("a",), ["x", "y"]),
    (["a", "--"], ("a",), ["x", "y"]),
    (["--", "-a"], ("-a",), ["x", "y"]),
    (["-z", "1"], (), ["a", "b"]),
]

_R9_IDS = [
    "value-then-short-option",
    "short-option-then-value",
    "flag-then-value",
    "value-then-flag",
    "nargs2-option-then-value",
    "equals-option-then-value",
    "double-dash-then-value",
    "value-then-double-dash",
    "dash-value-after-double-dash",
    "only-option-tokens",
]


@pytest.mark.parametrize(("args", "expect_pv", "expect_words"), _R9_CASES, ids=_R9_IDS)
def test_tuple_argument_counts_only_positional_tokens(args, expect_pv, expect_words):
    """R9: option names, their values, flags and the first `--` are not counted."""
    log = []
    cli = click.Command(
        "cli",
        params=[
            click.Option(["-z", "--zone"]),
            click.Option(["--verbose"], is_flag=True),
            click.Option(["--size"], nargs=2),
            click.Argument(["pair"], type=_rec_pair(log)),
        ],
    )
    assert _words(cli, args, "") == expect_words
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == expect_pv


def test_bash_protocol_tuple_argument_with_flag_path_marker(runner):
    """R9, R12: Example 2, a flag between tuple argument values; Path gives file marker."""

    @click.command()
    @click.option("-v", "--verbose", is_flag=True)
    @click.argument(
        "job",
        type=click.Tuple(
            [click.Choice(["build", "test"]), click.Path()],
            complete_items=True,
        ),
    )
    def cli(verbose, job):
        click.echo(job)

    result = runner.invoke(cli, [], env=_bash_env("cli build -v sr", "3"))
    assert result.exit_code == 0
    assert result.output == "file,sr\n"


# --------------------------------------------------------------------- R10


def _r10_cli(log):
    return click.Group(
        "cli",
        params=[click.Option(["--region"])],
        commands=[
            click.Command("book", params=[click.Argument(["route"], type=_rec_pair(log))])
        ],
    )


def test_subcommand_counts_only_its_own_tokens():
    """R10: parent group tokens are not counted; parent context keeps ()."""
    log = []
    cli = _r10_cli(log)
    assert _words(cli, ["--region", "eu", "book", "a"], "") == ["x", "y"]
    assert log, "element type was not asked for completions"
    entry = log[-1]
    assert entry["command"] == "book"
    assert entry["partial_values"] == ("a",)
    assert entry["parent_partial_values"] == ()


def test_subcommand_first_position_after_parent_tokens():
    """R10: right after the subcommand name the first position is completed."""
    log = []
    cli = _r10_cli(log)
    assert _words(cli, ["--region", "eu", "book"], "") == ["a", "b"]
    assert log, "element type was not asked for completions"
    assert log[-1]["partial_values"] == ()


def test_bash_protocol_subcommand_callback_uses_first_value(runner):
    """R10, R11: Example 3, a subcommand callback completes from ctx.partial_values."""
    routes = {"paris": ["lyon", "nice"], "rome": ["milan", "turin"]}

    def complete_route(ctx, param, incomplete):
        if not ctx.partial_values:
            names = list(routes)
        else:
            names = routes.get(ctx.partial_values[0], [])
        return [name for name in names if name.startswith(incomplete)]

    @click.group()
    @click.option("--region")
    def cli(region):
        pass

    @cli.command()
    @click.argument("route", nargs=2, shell_complete=complete_route)
    def book(route):
        click.echo(route)

    result = runner.invoke(cli, [], env=_bash_env("cli --region eu book rome", "5"))
    assert result.exit_code == 0
    assert result.output == "plain,milan\nplain,turin\n"


# --------------------------------------------------------------------- R11


@pytest.mark.parametrize(
    ("kind", "args", "incomplete", "expect"),
    [
        ("route", ["--route"], "p", ["|p"]),
        ("route", ["--route", "rome"], "m", ["rome|m"]),
        ("pts", ["1", "2"], "", ["1,2|"]),
        ("pair", ["--pair", "a"], "", ["a|"]),
    ],
    ids=[
        "option-nargs2-first",
        "option-nargs2-second",
        "argument-nargs3",
        "opted-in-tuple-option",
    ],
)
def test_custom_callback_wins_and_sees_partial_values(kind, args, incomplete, expect):
    """R11: a custom shell_complete callback is used and sees populated partial_values."""
    log = []

    def cb(ctx, param, incomplete):
        return [",".join(ctx.partial_values) + "|" + incomplete]

    if kind == "route":
        param = click.Option(["--route"], nargs=2, shell_complete=cb)
    elif kind == "pts":
        param = click.Argument(["pts"], nargs=3, shell_complete=cb)
    else:
        param = click.Option(["--pair"], type=_rec_pair(log), shell_complete=cb)

    cli = click.Command("cli", params=[param])
    assert _words(cli, args, incomplete) == expect
    # The Tuple element types are not consulted when a callback is given.
    assert log == []


# --------------------------------------------------------------------- R12


def _job_cli(second):
    return click.Command(
        "cli",
        params=[
            click.Option(
                ["--job"],
                type=click.Tuple(
                    [click.Choice(["build", "test"]), second], complete_items=True
                ),
            )
        ],
    )


@pytest.mark.parametrize(
    ("kind", "expect_type"),
    [("path", "file"), ("dir", "dir"), ("file", "file")],
    ids=["path", "dir-only-path", "file"],
)
def test_path_like_element_keeps_marker(kind, expect_type):
    """R12: a Path/File element position returns its own file/dir marker item."""
    if kind == "path":
        second = click.Path()
    elif kind == "dir":
        second = click.Path(file_okay=False)
    else:
        second = click.File()
    items = _complete(_job_cli(second), ["--job", "build"], "sr")
    assert len(items) == 1
    assert items[0].value == "sr"
    assert items[0].type == expect_type


def test_choice_position_items_are_plain():
    """R12: the Choice position of the job tuple returns plain items."""
    items = _complete(_job_cli(click.Path()), ["--job"], "")
    assert sorted((item.value, item.type) for item in items) == [
        ("build", "plain"),
        ("test", "plain"),
    ]


def test_bash_protocol_path_element_marker(runner):
    """R12: through bash_complete the Path position outputs exactly 'file,sr'."""
    cli = _job_cli(click.Path())
    result = runner.invoke(cli, [], env=_bash_env("cli --job build sr", "3"))
    assert result.exit_code == 0
    assert result.output == "file,sr\n"
