"""Acceptance tests for the ``container=`` keyword on multi-value parameters."""

import collections

import pytest

import click


class _ListSubclass(list):
    pass


class _IntSubclass(int):
    pass


def _value(result):
    assert result.exception is None, (result.output, result.exception)
    assert result.exit_code == 0, result.output
    return result.return_value


def _param(cmd, name):
    for param in cmd.params:
        if param.name == name:
            return param
    raise AssertionError(f"no parameter named {name!r}")


@pytest.mark.parametrize(
    ("container", "cli_expected", "default_expected"),
    [
        (tuple, (2, 1, 2), ("b", "a", "b")),
        (list, [2, 1, 2], ["b", "a", "b"]),
        (set, {1, 2}, {"a", "b"}),
        (frozenset, frozenset({1, 2}), frozenset({"a", "b"})),
    ],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_option_multiple_values_use_container(
    runner, container, cli_expected, default_expected
):
    """R1: multiple=True option delivers command-line values and its own default
    in the exact container class, and exposes it as param.container."""

    @click.command()
    @click.option("--n", "n", multiple=True, type=int, container=container)
    @click.option(
        "--x", "xs", multiple=True, default=["b", "a", "b"], container=container
    )
    def cli(n, xs):
        return n, xs

    n, xs = _value(
        runner.invoke(
            cli, ["--n", "2", "--n", "1", "--n", "2"], standalone_mode=False
        )
    )
    assert type(n) is container
    assert n == cli_expected
    assert type(xs) is container
    assert xs == default_expected
    assert _param(cli, "n").container is container
    assert _param(cli, "xs").container is container


def test_container_omitted_or_none_keeps_tuple(runner):
    """R1, R5: without container or with container=None the attribute is None,
    container=None is accepted on any parameter, and tuples are delivered."""

    @click.command()
    @click.option("--a", "a", multiple=True, type=int)
    @click.option("--b", "b", multiple=True, type=int, container=None)
    @click.option("--c", "c", container=None)
    @click.argument("rest", nargs=-1, container=None)
    def cli(a, b, c, rest):
        return a, b, c, rest

    for name in ("a", "b", "c", "rest"):
        assert _param(cli, name).container is None

    a, b, c, rest = _value(
        runner.invoke(
            cli,
            ["--a", "2", "--a", "2", "--b", "1", "--c", "z", "x", "y"],
            standalone_mode=False,
        )
    )
    assert type(a) is tuple and a == (2, 2)
    assert type(b) is tuple and b == (1,)
    assert c == "z"
    assert type(rest) is tuple and rest == ("x", "y")

    assert click.Argument(["single"], container=None).container is None
    assert click.Option(["--single"], container=None).container is None


@pytest.mark.parametrize(
    ("container", "expected"),
    [
        (tuple, (3, 1, 3)),
        (list, [3, 1, 3]),
        (set, {1, 3}),
        (frozenset, frozenset({1, 3})),
    ],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_argument_nargs_minus_one_uses_container(runner, container, expected):
    """R2: nargs=-1 argument delivers converted positional values in the container."""

    @click.command()
    @click.argument("nums", nargs=-1, type=int, container=container)
    def cli(nums):
        return nums

    value = _value(runner.invoke(cli, ["3", "1", "3"], standalone_mode=False))
    assert type(value) is container
    assert value == expected
    assert _param(cli, "nums").container is container


@pytest.mark.parametrize(
    "container",
    [tuple, list, set, frozenset],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_no_value_gives_empty_container(runner, container):
    """R3: with no value from any source the command gets C(), and
    type_cast_value returns C() for None and converts items for a set."""

    @click.command()
    @click.option("--o", "o", multiple=True, container=container)
    @click.option("--d", "d", multiple=True, default=None, container=container)
    @click.argument("rest", nargs=-1, container=container)
    def cli(o, d, rest):
        return o, d, rest

    for value in _value(runner.invoke(cli, [], standalone_mode=False)):
        assert type(value) is container
        assert value == container()

    @click.command()
    @click.argument("rest", nargs=-1, default=None, container=container)
    def cli2(rest):
        return rest

    value = _value(runner.invoke(cli2, [], standalone_mode=False))
    assert type(value) is container
    assert value == container()

    opt = click.Option(["--n"], multiple=True, type=int, container=container)
    arg = click.Argument(["nums"], nargs=-1, type=int, container=container)
    ctx = click.Context(click.Command("tc", params=[opt, arg]))
    for param in (opt, arg):
        rv = param.type_cast_value(ctx, None)
        assert type(rv) is container
        assert rv == container()

    set_opt = click.Option(["--s"], multiple=True, type=int, container=set)
    rv = set_opt.type_cast_value(ctx, ["1", "2", "1"])
    assert type(rv) is set
    assert rv == {1, 2}


@pytest.mark.parametrize("container", [set, frozenset], ids=["set", "frozenset"])
def test_choice_values_collapse_after_conversion(runner, container):
    """R4, R1: values equal only after case-insensitive Choice conversion
    collapse to one element (Example 1)."""

    @click.command()
    @click.option(
        "--color",
        "colors",
        multiple=True,
        type=click.Choice(["red", "green"], case_sensitive=False),
        container=container,
    )
    def cli(colors):
        click.echo(f"{type(colors).__name__} {sorted(colors)}")
        return colors

    result = runner.invoke(
        cli,
        ["--color", "RED", "--color", "red", "--color", "Green"],
        standalone_mode=False,
    )
    value = _value(result)
    assert type(value) is container
    assert value == {"red", "green"}
    assert result.output == f"{container.__name__} ['green', 'red']\n"


@pytest.mark.parametrize(
    ("container", "expected"),
    [
        (tuple, (("a", 1), ("a", 1), ("b", 2))),
        (list, [("a", 1), ("a", 1), ("b", 2)]),
        (set, {("a", 1), ("b", 2)}),
        (frozenset, frozenset({("a", 1), ("b", 2)})),
    ],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_multiple_tuple_items_stay_tuples(runner, container, expected):
    """R4: with multiple=True and nargs=2 or a tuple type only the outer
    collection uses the container; each item stays a tuple."""

    @click.command()
    @click.option(
        "--pair", "pairs", multiple=True, type=(str, int), container=container
    )
    @click.option("--two", "twos", multiple=True, nargs=2, container=container)
    def cli(pairs, twos):
        return pairs, twos

    pairs, twos = _value(
        runner.invoke(
            cli,
            [
                "--pair", "a", "1",
                "--pair", "a", "1",
                "--pair", "b", "2",
                "--two", "x", "y",
                "--two", "x", "y",
            ],
            standalone_mode=False,
        )
    )
    assert type(pairs) is container
    assert pairs == expected
    assert all(type(item) is tuple for item in pairs)
    assert type(twos) is container
    assert twos == container([("x", "y"), ("x", "y")])
    assert all(type(item) is tuple for item in twos)


@pytest.mark.parametrize(
    "bad",
    [dict, collections.deque, _ListSubclass, "list", [], set(), str, object],
    ids=[
        "dict",
        "deque",
        "list-subclass",
        "string-name",
        "list-instance",
        "set-instance",
        "str-class",
        "object-class",
    ],
)
def test_invalid_container_value_rejected(bad):
    """R5: a container that is not exactly tuple/list/set/frozenset raises
    TypeError with the exact message, also taking precedence on single-value
    parameters and through the decorators."""
    message = "'container' must be tuple, list, set, or frozenset."

    def target(**kwargs):
        pass

    builders = [
        lambda: click.Option(["--a"], multiple=True, container=bad),
        lambda: click.Argument(["a"], nargs=-1, container=bad),
        lambda: click.Option(["--b"], container=bad),
        lambda: click.Argument(["b"], container=bad),
        lambda: click.option("--c", multiple=True, container=bad)(target),
        lambda: click.argument("c", nargs=-1, container=bad)(target),
    ]
    for build in builders:
        with pytest.raises(TypeError) as excinfo:
            build()
        assert str(excinfo.value) == message


@pytest.mark.parametrize(
    "container",
    [tuple, list, set, frozenset],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_container_requires_multi_value_parameter(container):
    """R5: a valid container on a parameter that is not multiple=True or
    nargs=-1 raises TypeError with the exact message."""
    message = "'container' is only valid with 'multiple=True' or 'nargs=-1'."

    def target(**kwargs):
        pass

    builders = [
        lambda: click.Option(["--a"], container=container),
        lambda: click.Option(["--a"], multiple=False, container=container),
        lambda: click.Option(["--a"], nargs=2, container=container),
        lambda: click.Option(["--a"], type=(str, int), container=container),
        lambda: click.Argument(["a"], container=container),
        lambda: click.Argument(["a"], nargs=2, container=container),
        lambda: click.option("--a", container=container)(target),
        lambda: click.argument("a", container=container)(target),
    ]
    for build in builders:
        with pytest.raises(TypeError) as excinfo:
            build()
        assert str(excinfo.value) == message

    assert click.Option(["--a"], multiple=True, container=container).container is (
        container
    )
    assert (
        click.Option(["--a"], multiple=True, nargs=2, container=container).container
        is container
    )
    assert click.Argument(["a"], nargs=-1, container=container).container is (
        container
    )


def test_set_default_infers_int_and_precedence_rules(runner):
    """R6: a set default infers INT (port example incl. error line), explicit
    type wins, flags use flag_value, list order is unspecified, and nothing
    changes without container."""
    opt = click.Option(["--port"], multiple=True, container=set, default={80, 443})
    assert opt.type is click.INT
    cli = click.Command("cli", params=[opt], callback=lambda port: port)

    value = _value(runner.invoke(cli, [], standalone_mode=False))
    assert type(value) is set
    assert value == {80, 443}

    value = _value(runner.invoke(cli, ["--port", "22"], standalone_mode=False))
    assert type(value) is set
    assert value == {22}

    result = runner.invoke(cli, ["--port", "x"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--port': 'x' is not a valid integer."
        in result.output.splitlines()
    )

    explicit = click.Option(
        ["--a"], multiple=True, container=set, default={1, 2}, type=click.FLOAT
    )
    assert explicit.type is click.FLOAT
    explicit_arg = click.Argument(
        ["b"], nargs=-1, container=list, default={1, 2}, type=click.STRING
    )
    assert explicit_arg.type is click.STRING

    flag = click.Option(
        ["-f"], multiple=True, flag_value=1.5, container=set, default={1, 2}
    )
    assert flag.type is click.FLOAT

    @click.command()
    @click.option("--n", "nums", multiple=True, container=list, default={3, 1, 2})
    def lcli(nums):
        return nums

    value = _value(runner.invoke(lcli, [], standalone_mode=False))
    assert type(value) is list
    assert sorted(value) == [1, 2, 3]

    assert click.Option(["-a"], default={1, 2}).type is click.STRING
    assert click.types.convert_type(None, {1, 2}) is click.STRING


@pytest.mark.parametrize(
    ("default", "expected"),
    [
        ({"a", "b"}, "STRING"),
        ({80, 443}, "INT"),
        ({1.5, 2.5}, "FLOAT"),
        ({True, False}, "BOOL"),
        (frozenset({1, 2}), "INT"),
        (frozenset({"x"}), "STRING"),
        (set(), "STRING"),
        ({1, "a"}, "STRING"),
        ({1, 2.5}, "STRING"),
        ({True, 2}, "STRING"),
        ({("a", 1), ("b", 2)}, "STRING"),
        ({_IntSubclass(1), _IntSubclass(2)}, "STRING"),
        ({1j, 2j}, "STRING"),
    ],
    ids=[
        "str-set",
        "int-set",
        "float-set",
        "bool-set",
        "int-frozenset",
        "str-frozenset",
        "empty-set",
        "int-and-str",
        "int-and-float",
        "bool-and-int",
        "tuples",
        "int-subclass",
        "complex",
    ],
)
def test_set_default_item_type_inference(default, expected):
    """R6: item type is inferred from set/frozenset default elements for
    options and arguments with any container; otherwise STRING."""
    expected_type = getattr(click, expected)
    for container in (tuple, list, set, frozenset):
        opt = click.Option(["--v"], multiple=True, container=container, default=default)
        assert opt.type is expected_type, (container, opt.type)
        arg = click.Argument(["vals"], nargs=-1, container=container, default=default)
        assert arg.type is expected_type, (container, arg.type)


@pytest.mark.parametrize(
    ("container", "expected"),
    [
        (tuple, ("b", "a", "b")),
        (list, ["b", "a", "b"]),
        (set, {"a", "b"}),
        (frozenset, frozenset({"a", "b"})),
    ],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_envvar_option_values_use_container(runner, container, expected):
    """R7: values split from an option's envvar are delivered in the container,
    and command-line values still take precedence."""

    @click.command()
    @click.option(
        "--tag",
        "tags",
        multiple=True,
        envvar="CLICK_CONTAINER_TAGS",
        container=container,
    )
    def cli(tags):
        return tags

    env = {"CLICK_CONTAINER_TAGS": "b a b"}
    value = _value(runner.invoke(cli, [], env=env, standalone_mode=False))
    assert type(value) is container
    assert value == expected

    value = _value(
        runner.invoke(cli, ["--tag", "z", "--tag", "z"], env=env, standalone_mode=False)
    )
    assert type(value) is container
    assert value == container(["z", "z"])


def test_envvar_argument_and_pairs_use_container(runner):
    """R7, R2, R11: envvar values for nargs=-1 arguments and nargs=2 options are
    delivered in the container (Example 4 included)."""

    @click.command()
    @click.argument(
        "nums", nargs=-1, type=int, envvar="CLICK_CONTAINER_NUMS", container=list
    )
    def arg_cli(nums):
        return nums

    env = {"CLICK_CONTAINER_NUMS": "3 1 3"}
    value = _value(runner.invoke(arg_cli, [], env=env, standalone_mode=False))
    assert type(value) is list
    assert value == [3, 1, 3]

    value = _value(runner.invoke(arg_cli, ["7"], env=env, standalone_mode=False))
    assert type(value) is list
    assert value == [7]

    @click.command()
    @click.option(
        "--pair",
        "pairs",
        multiple=True,
        nargs=2,
        envvar="CLICK_CONTAINER_PAIRS",
        container=set,
    )
    def pair_cli(pairs):
        return pairs

    value = _value(
        runner.invoke(
            pair_cli,
            [],
            env={"CLICK_CONTAINER_PAIRS": "a 1 a 1 b 2"},
            standalone_mode=False,
        )
    )
    assert type(value) is set
    assert value == {("a", "1"), ("b", "2")}

    def describe(ctx, param, value):
        return f"{type(value).__name__} {value!r} sum={sum(value)}"

    @click.command()
    @click.argument(
        "nums",
        nargs=-1,
        type=int,
        envvar="NUMS",
        container=list,
        callback=describe,
    )
    def cli(nums):
        click.echo(nums)

    result = runner.invoke(cli, [], env={"NUMS": "3 1 3"})
    assert result.exit_code == 0, result.output
    assert result.output == "list [3, 1, 3] sum=7\n"


@pytest.mark.parametrize(
    ("container", "entry", "expected"),
    [
        (set, ["b", "a", "b"], {"a", "b"}),
        (list, ["b", "a", "b"], ["b", "a", "b"]),
        (tuple, ("b", "a", "b"), ("b", "a", "b")),
        (frozenset, ("b", "a", "b"), frozenset({"a", "b"})),
        (set, frozenset({"a", "b"}), {"a", "b"}),
        (frozenset, {"a", "b"}, frozenset({"a", "b"})),
    ],
    ids=[
        "set-from-list",
        "list-from-list",
        "tuple-from-tuple",
        "frozenset-from-tuple",
        "set-from-frozenset",
        "frozenset-from-set",
    ],
)
def test_default_map_entry_uses_container(runner, container, entry, expected):
    """R8: a default_map entry is converted per item and delivered in the
    container, with source still DEFAULT_MAP."""
    from click.core import ParameterSource

    @click.command()
    @click.option("--tag", "tags", multiple=True, container=container)
    @click.option("--num", "nums", multiple=True, type=int, container=container)
    def cli(tags, nums):
        ctx = click.get_current_context()
        return tags, nums, ctx.get_parameter_source("tags")

    tags, nums, source = _value(
        runner.invoke(
            cli,
            [],
            default_map={"tags": entry, "nums": ["2", "1", "2"]},
            standalone_mode=False,
        )
    )
    assert type(tags) is container
    assert tags == expected
    assert source is ParameterSource.DEFAULT_MAP
    assert type(nums) is container
    assert nums == container([2, 1, 2])


@pytest.mark.parametrize(
    "container",
    [tuple, list, set, frozenset],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_required_empty_container_is_missing(runner, container):
    """R9: a required multi-value parameter whose result would be C() is
    missing; value_is_missing reports C() as missing and non-empty as not."""

    @click.command()
    @click.option("--tag", "tags", multiple=True, required=True, container=container)
    def opt_cli(tags):
        return tags

    @click.command()
    @click.argument("names", nargs=-1, required=True, container=container)
    def arg_cli(names):
        return names

    result = runner.invoke(opt_cli, [])
    assert result.exit_code == 2
    assert "Error: Missing option '--tag'." in result.output.splitlines()
    result = runner.invoke(opt_cli, [], standalone_mode=False)
    assert isinstance(result.exception, click.MissingParameter)

    result = runner.invoke(arg_cli, [])
    assert result.exit_code == 2
    assert "Error: Missing argument 'NAMES...'." in result.output.splitlines()
    result = runner.invoke(arg_cli, [], standalone_mode=False)
    assert isinstance(result.exception, click.MissingParameter)

    value = _value(runner.invoke(opt_cli, ["--tag", "x"], standalone_mode=False))
    assert type(value) is container
    assert value == container(["x"])
    value = _value(runner.invoke(arg_cli, ["x"], standalone_mode=False))
    assert type(value) is container
    assert value == container(["x"])

    for param in (_param(opt_cli, "tags"), _param(arg_cli, "names")):
        assert param.value_is_missing(container())
        assert not param.value_is_missing(container(["x"]))


def test_required_list_option_missing_example(runner):
    """R9: Example 3, a required list-container option with no value exits 2."""

    @click.command()
    @click.option("--tag", "tags", multiple=True, required=True, container=list)
    def cli(tags):
        click.echo(repr(tags))

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Missing option '--tag'.\n"
    )

    result = runner.invoke(cli, ["--tag", "a"])
    assert result.exit_code == 0
    assert result.output == "['a']\n"


def test_help_renders_set_default_sorted(runner):
    """R10: set/frozenset defaults with a container are shown sorted and
    comma-joined (str-key fallback for mixed items), empty sets show no
    default, string show_default stays verbatim, unchanged without container."""
    for container in (tuple, list, set, frozenset):

        @click.command(context_settings={"terminal_width": 80})
        @click.option(
            "--port",
            "ports",
            multiple=True,
            container=container,
            default={8080, 443, 80},
            show_default=True,
            help="Ports to scan.",
        )
        @click.option(
            "--name",
            "names",
            multiple=True,
            container=container,
            default=frozenset({"b", "a"}),
            show_default=True,
        )
        @click.option(
            "--mix",
            "mixes",
            multiple=True,
            container=container,
            default={"b", 10, 9},
            show_default=True,
        )
        @click.option(
            "--empty",
            "empties",
            multiple=True,
            container=container,
            default=set(),
            show_default=True,
        )
        @click.option(
            "--label",
            "labels",
            multiple=True,
            container=container,
            default={"q", "p"},
            show_default="all labels",
        )
        def cli(ports, names, mixes, empties, labels):
            pass

        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0, (container, result.output)
        out = result.output
        assert "[default: 80, 443, 8080]" in out, container
        assert "[default: a, b]" in out, container
        assert "[default: 10, 9, b]" in out, container
        assert "(all labels)" in out, container
        empty_lines = [line for line in out.splitlines() if "--empty" in line]
        assert len(empty_lines) == 1
        assert "default:" not in empty_lines[0]

        @click.command(
            context_settings={"terminal_width": 80, "show_default": True}
        )
        @click.option(
            "--port",
            "ports",
            multiple=True,
            container=container,
            default=frozenset({8080, 443, 80}),
        )
        def ctx_cli(ports):
            pass

        result = runner.invoke(ctx_cli, ["--help"])
        assert result.exit_code == 0, result.output
        assert "[default: 80, 443, 8080]" in result.output, container

        opt = click.Option(
            ["--port"],
            multiple=True,
            container=container,
            default={8080, 443, 80},
            show_default=True,
        )
        empty = click.Option(
            ["--empty"],
            multiple=True,
            container=container,
            default=set(),
            show_default=True,
        )
        ctx = click.Context(click.Command("cli", params=[opt, empty]))
        assert opt.get_help_extra(ctx)["default"] == "80, 443, 8080"
        assert "default" not in empty.get_help_extra(ctx)

    @click.command(context_settings={"terminal_width": 80})
    @click.option("--vcs", default={"git"}, type=set, show_default=True)
    def plain(vcs):
        pass

    result = runner.invoke(plain, ["--help"])
    assert result.exit_code == 0
    assert "[default: {'git'}]" in result.output


def test_port_help_example(runner):
    """R10, R6: Example 2, a set default infers INT and is shown sorted in help."""

    @click.command(context_settings={"terminal_width": 80})
    @click.option(
        "--port",
        "ports",
        multiple=True,
        container=set,
        default={8080, 443, 80},
        show_default=True,
        help="Ports to scan.",
    )
    def cli(ports):
        click.echo(sorted(ports))

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert (
        "  --port INTEGER  Ports to scan.  [default: 80, 443, 8080]"
        in result.output.splitlines()
    )

    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "[80, 443, 8080]\n"


@pytest.mark.parametrize(
    "container",
    [tuple, list, set, frozenset],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_callback_receives_container_and_result_not_rewrapped(runner, container):
    """R11: the callback gets the built container (C() when nothing is given)
    from every source, and its return value is passed on unchanged."""
    seen = []

    def to_sorted(ctx, param, value):
        seen.append(value)
        return sorted(value)

    @click.command()
    @click.option(
        "--tag",
        "tags",
        multiple=True,
        envvar="CLICK_CONTAINER_CB_TAGS",
        container=container,
        callback=to_sorted,
    )
    def cli(tags):
        return tags, click.get_current_context().params["tags"]

    expected = sorted(container(["b", "a", "b"]))

    tags, stored = _value(
        runner.invoke(
            cli,
            ["--tag", "b", "--tag", "a", "--tag", "b"],
            env={"CLICK_CONTAINER_CB_TAGS": None},
            standalone_mode=False,
        )
    )
    assert len(seen) == 1
    assert type(seen[0]) is container
    assert seen[0] == container(["b", "a", "b"])
    assert type(tags) is list and tags == expected
    assert type(stored) is list and stored == expected

    seen.clear()
    tags, stored = _value(
        runner.invoke(
            cli,
            [],
            env={"CLICK_CONTAINER_CB_TAGS": "b a b"},
            standalone_mode=False,
        )
    )
    assert len(seen) == 1
    assert type(seen[0]) is container
    assert seen[0] == container(["b", "a", "b"])
    assert type(tags) is list and tags == expected

    seen.clear()
    tags, stored = _value(
        runner.invoke(
            cli, [], env={"CLICK_CONTAINER_CB_TAGS": None}, standalone_mode=False
        )
    )
    assert len(seen) == 1
    assert type(seen[0]) is container
    assert seen[0] == container()
    assert type(tags) is list and tags == []
    assert type(stored) is list and stored == []


@pytest.mark.parametrize(
    ("container", "two_v", "two_f"),
    [
        (tuple, ("v", "v"), (True, True)),
        (list, ["v", "v"], [True, True]),
        (set, {"v"}, {True}),
        (frozenset, frozenset({"v"}), frozenset({True})),
    ],
    ids=["tuple", "list", "set", "frozenset"],
)
def test_multiple_flag_uses_container(runner, container, two_v, two_f):
    """R12: multiple flag options give C() when not passed and the repeated
    flag values in the container when passed twice."""

    @click.command()
    @click.option("-v", "levels", multiple=True, flag_value="v", container=container)
    @click.option("-f", multiple=True, is_flag=True, container=container)
    def cli(levels, f):
        return levels, f

    levels, f = _value(runner.invoke(cli, [], standalone_mode=False))
    assert type(levels) is container
    assert levels == container()
    assert type(f) is container
    assert f == container()

    levels, f = _value(
        runner.invoke(cli, ["-v", "-v", "-f", "-f"], standalone_mode=False)
    )
    assert type(levels) is container
    assert levels == two_v
    assert type(f) is container
    assert f == two_f
