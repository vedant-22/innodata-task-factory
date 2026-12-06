import enum
import functools

import pytest

import click
from click.testing import CliRunner


class Color(enum.Enum):
    RED = "red"
    GREEN = "green"


def kind_item_fn(ctx):
    if ctx is not None and ctx.params.get("kind") == "veg":
        return ["leek", "kale"]
    return ["apple", "pear"]


def make_kind_item_cli(
    item_fn=kind_item_fn,
    kind_kwargs=None,
    item_kwargs=None,
    context_settings=None,
    store=None,
    choice_kwargs=None,
):
    if store is None:
        store = {}

    @click.command(context_settings=context_settings)
    @click.option("--kind", type=click.Choice(["fruit", "veg"]), **(kind_kwargs or {}))
    @click.option(
        "--item", type=click.Choice(item_fn, **(choice_kwargs or {})), **(item_kwargs or {})
    )
    def cli(kind, item):
        store["kind"] = kind
        store["item"] = item

    return cli


def make_env_group(seen=None, store=None):
    if store is None:
        store = {}

    def region_fn(ctx):
        if seen is not None:
            seen.append(ctx)
        if ctx is None or ctx.parent is None:
            return ["local"]
        if ctx.parent.params.get("env") == "prod":
            return ["eu", "us"]
        return ["local"]

    @click.group()
    @click.option("--env", type=click.Choice(["dev", "prod"]), default="dev")
    def cli(env):
        pass

    @cli.command()
    @click.option("--region", type=click.Choice(region_fn))
    def deploy(region):
        store["region"] = region

    return cli


EX_ITEMS = {"fruit": ["apple", "pear"], "veg": ["leek", "kale"]}


def ex_item_choices(ctx):
    kind = ctx.params.get("kind") if ctx is not None else None
    if kind in EX_ITEMS:
        return EX_ITEMS[kind]
    return [name for names in EX_ITEMS.values() for name in names]


def make_example_cli(prompt=False):
    item_kwargs = {"prompt": True} if prompt else {}

    @click.command(context_settings={"terminal_width": 80})
    @click.option(
        "--kind", type=click.Choice(list(EX_ITEMS)), default="fruit", is_eager=True
    )
    @click.option("--item", type=click.Choice(ex_item_choices), **item_kwargs)
    def cli(kind, item):
        click.echo(f"{kind}:{item}")

    return cli


# ---------------------------------------------------------------- R1


def test_get_choices_calls_callable_lazily_with_ctx_rules():
    """R1: callable is not called at construction, called once per get_choices
    with ctx / active context / None, not cached, result turned into a tuple."""
    calls = []

    def fn(ctx):
        calls.append(ctx)
        n = len(calls)
        return (v for v in [f"v{n}", "b", "a"])

    choice = click.Choice(fn)
    assert calls == []

    ctx = click.Context(click.Command("x"))
    first = choice.get_choices(ctx)
    assert isinstance(first, tuple)
    assert first == ("v1", "b", "a")
    assert len(calls) == 1 and calls[0] is ctx

    assert choice.get_choices(ctx) == ("v2", "b", "a")
    assert len(calls) == 2 and calls[1] is ctx

    assert click.get_current_context(silent=True) is None
    assert choice.get_choices() == ("v3", "b", "a")
    assert len(calls) == 3 and calls[2] is None
    assert choice.get_choices(None) == ("v4", "b", "a")
    assert len(calls) == 4 and calls[3] is None

    other = click.Context(click.Command("other"))
    with click.Context(click.Command("active")) as active:
        assert choice.get_choices() == ("v5", "b", "a")
        assert len(calls) == 5 and calls[4] is active
        assert choice.get_choices(None) == ("v6", "b", "a")
        assert len(calls) == 6 and calls[5] is active
        assert choice.get_choices(other) == ("v7", "b", "a")
        assert len(calls) == 7 and calls[6] is other


def test_get_choices_propagates_callable_exception():
    """R1: an exception raised by the callable propagates unchanged from
    get_choices, and construction does not call it."""

    class Boom(Exception):
        pass

    err = Boom("nope")
    calls = []

    def fn(ctx):
        calls.append(ctx)
        raise err

    choice = click.Choice(fn)
    assert calls == []
    with pytest.raises(Boom) as excinfo:
        choice.get_choices(click.Context(click.Command("x")))
    assert excinfo.value is err


def _make_function(record):
    def fn(ctx):
        record.append(ctx)
        return ["a", "b"]

    return fn


def _make_lambda(record):
    return lambda ctx: (record.append(ctx), ["a", "b"])[1]


def _make_bound_method(record):
    class Provider:
        def values(self, ctx):
            record.append(ctx)
            return ["a", "b"]

    return Provider().values


def _make_partial(record):
    def fn(prefix, ctx):
        record.append(ctx)
        return [prefix, "b"]

    return functools.partial(fn, "a")


def _make_callable_instance(record):
    class Caller:
        def __call__(self, ctx):
            record.append(ctx)
            return ["a", "b"]

    return Caller()


@pytest.mark.parametrize(
    "factory",
    [
        _make_function,
        _make_lambda,
        _make_bound_method,
        _make_partial,
        _make_callable_instance,
    ],
    ids=["function", "lambda", "bound_method", "partial", "callable_instance"],
)
def test_callable_kinds_are_called_with_ctx(factory):
    """R1: functions, lambdas, bound methods, partials and __call__ instances
    are called once with the context as the single positional argument."""
    record = []
    choice = click.Choice(factory(record))
    assert record == []
    ctx = click.Context(click.Command("x"))
    assert choice.get_choices(ctx) == ("a", "b")
    assert len(record) == 1
    assert record[0] is ctx


# ---------------------------------------------------------------- R2


class _CallableIterable:
    def __init__(self):
        self.called = False

    def __iter__(self):
        return iter(["p", "q"])

    def __call__(self, ctx):
        self.called = True
        return ["called"]


@pytest.mark.parametrize(
    ("factory", "expected"),
    [
        (lambda: ["a", "b"], ("a", "b")),
        (lambda: ("a", "b"), ("a", "b")),
        (lambda: (x for x in ["a", "b"]), ("a", "b")),
        (lambda: Color, tuple(Color)),
        (_CallableIterable, ("p", "q")),
    ],
    ids=["list", "tuple", "generator", "enum_class", "callable_and_iterable"],
)
def test_iterable_choices_keep_static_behaviour(factory, expected):
    """R2: iterables (including enum classes and callable iterables) are
    iterated at construction and get_choices returns choices for any ctx."""
    source = factory()
    choice = click.Choice(source)
    assert choice.choices == expected
    ctx = click.Context(click.Command("x"))
    assert choice.get_choices(ctx) == expected
    assert choice.get_choices(None) == expected
    assert choice.get_choices() == expected
    with click.Context(click.Command("active")) as active:
        assert choice.get_choices() == expected
        assert choice.get_choices(None) == expected
        assert choice.get_choices(active) == expected
    if isinstance(source, _CallableIterable):
        assert source.called is False


# ---------------------------------------------------------------- R3


def _make_fixed_class():
    class Fixed(click.Choice):
        def get_choices(self, ctx=None):
            return ("x", "y")

    return Fixed


def test_subclass_get_choices_used_for_convert_and_messages():
    """R3: convert, invalid message, missing message, completion and info dict
    all read values through get_choices."""
    Fixed = _make_fixed_class()
    t = Fixed(["a"])
    assert t.convert("x", None, None) == "x"
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert("a", None, None)
    assert excinfo.value.message == "'a' is not one of 'x', 'y'."

    param = click.Option(["--opt"], type=t)
    ctx = click.Context(click.Command("c", params=[param]))
    assert t.get_missing_message(param, ctx) == "Choose from:\n\tx,\n\ty"
    assert [c.value for c in t.shell_complete(ctx, param, "")] == ["x", "y"]
    assert t.to_info_dict()["choices"] == ("x", "y")


def test_subclass_get_choices_used_for_help_and_prompt():
    """R3: help metavar and click.prompt hint come from get_choices."""
    Fixed = _make_fixed_class()
    runner = CliRunner()

    @click.command(context_settings={"terminal_width": 80})
    @click.option("--opt", type=Fixed(["a"]))
    def cli(opt):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "  --opt [x|y]" in result.output.splitlines()

    store = {}

    @click.command()
    def ask():
        store["v"] = click.prompt("Pick", type=Fixed(["a"]))

    result = runner.invoke(ask, [], input="x\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Pick (x, y): ")
    assert store["v"] == "x"


# ---------------------------------------------------------------- R4


@pytest.mark.parametrize(
    ("argv", "ok", "item"),
    [
        (["--kind", "veg", "--item", "leek"], True, "leek"),
        (["--kind", "fruit", "--item", "pear"], True, "pear"),
        (["--kind", "fruit", "--item", "leek"], False, None),
    ],
    ids=["veg_leek", "fruit_pear", "fruit_leek"],
)
def test_value_validated_against_command_context(argv, ok, item):
    """R4: --item is validated against the values resolved for the command's
    context, where earlier processed --kind is in ctx.params."""
    store = {}
    cli = make_kind_item_cli(store=store)
    result = CliRunner().invoke(cli, argv)
    if ok:
        assert result.exit_code == 0, result.output
        assert store["item"] == item
    else:
        assert result.exit_code == 2
        assert "item" not in store


def test_normalisation_applies_to_resolved_values():
    """R4: case_sensitive, token_normalize_func and enum names apply to the
    resolved values and the original object is returned."""
    runner = CliRunner()

    store = {}
    cli = make_kind_item_cli(
        item_fn=lambda ctx: ["Leek", "Kale"],
        choice_kwargs={"case_sensitive": False},
        context_settings={"terminal_width": 80},
        store=store,
    )
    result = runner.invoke(cli, ["--item", "LEEK"])
    assert result.exit_code == 0, result.output
    assert store["item"] == "Leek"

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "  --item [leek|kale]" in result.output.splitlines()

    result = runner.invoke(cli, ["--item", "x"])
    assert result.exit_code == 2
    assert "'x' is not one of 'leek', 'kale'." in result.output

    store = {}
    cli = make_kind_item_cli(
        item_fn=lambda ctx: ["Leek"],
        context_settings={"token_normalize_func": str.lower},
        store=store,
    )
    result = runner.invoke(cli, ["--item", "LEEK"])
    assert result.exit_code == 0, result.output
    assert store["item"] == "Leek"

    store = {}
    cli = make_kind_item_cli(item_fn=lambda ctx: list(Color), store=store)
    result = runner.invoke(cli, ["--item", "RED"])
    assert result.exit_code == 0, result.output
    assert store["item"] is Color.RED


# ---------------------------------------------------------------- R5


@pytest.mark.parametrize(
    ("kind_kwargs", "argv", "ok"),
    [
        ({}, ["--item", "leek", "--kind", "veg"], False),
        ({"is_eager": True}, ["--item", "leek", "--kind", "veg"], True),
        ({"default": "veg"}, ["--item", "leek"], False),
        ({"default": "veg", "is_eager": True}, ["--item", "leek"], True),
    ],
    ids=["argv_not_eager", "argv_eager", "default_not_eager", "default_eager"],
)
def test_callable_sees_only_already_processed_params(kind_kwargs, argv, ok):
    """R5: the callable sees ctx.params filled in click's processing order
    (eager first, command line before absent parameters)."""
    store = {}
    cli = make_kind_item_cli(kind_kwargs=kind_kwargs, store=store)
    result = CliRunner().invoke(cli, argv)
    if ok:
        assert result.exit_code == 0, result.output
        assert store["item"] == "leek"
    else:
        assert result.exit_code == 2
        assert (
            "Error: Invalid value for '--item': 'leek' is not one of 'apple', 'pear'."
            in result.output
        )


# ---------------------------------------------------------------- R6


def test_subcommand_callable_sees_parent_params():
    """R6: the callable receives the subcommand context whose parent holds the
    group's processed params; singular error wording for one value."""
    runner = CliRunner()
    seen = []
    store = {}
    cli = make_env_group(seen=seen, store=store)

    result = runner.invoke(cli, ["--env", "prod", "deploy", "--region", "eu"])
    assert result.exit_code == 0, result.output
    assert store["region"] == "eu"
    assert any(
        c is not None
        and c.command.name == "deploy"
        and c.parent is not None
        and c.parent.params.get("env") == "prod"
        for c in seen
    )

    store.clear()
    result = runner.invoke(cli, ["deploy", "--region", "eu"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '--region': 'eu' is not 'local'.\n"
    )

    result = runner.invoke(cli, ["deploy", "--region", "local"])
    assert result.exit_code == 0, result.output
    assert store["region"] == "local"


# ---------------------------------------------------------------- R7


def test_invalid_and_missing_messages_list_resolved_values():
    """R7: invalid and missing error texts list the values resolved for the
    invocation."""
    runner = CliRunner()
    cli = make_kind_item_cli(item_kwargs={"required": True})

    result = runner.invoke(cli, ["--kind", "veg", "--item", "apple"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for '--item': 'apple' is not one of 'leek', 'kale'.\n"
    )

    result = runner.invoke(cli, ["--kind", "veg"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Missing option '--item'. Choose from:\n\tleek,\n\tkale\n"
    )


def test_invalid_choice_message_singular_and_empty():
    """R7: get_invalid_choice_message uses singular wording for one resolved
    value and rejects everything when none are resolved."""
    one = click.Choice(lambda ctx: ["leek"])
    ctx = click.Context(click.Command("x"))
    assert one.get_invalid_choice_message("apple", ctx) == "'apple' is not 'leek'."

    none = click.Choice(lambda ctx: [])
    assert none.get_invalid_choice_message("apple", ctx) == "'apple' is not one of ."
    with pytest.raises(click.BadParameter):
        none.convert("apple", None, ctx)


# ---------------------------------------------------------------- R8


@pytest.mark.parametrize("source", ["envvar", "default_map", "default"])
@pytest.mark.parametrize(
    ("argv", "value", "error"),
    [
        (["--kind", "veg"], "apple", "'apple' is not one of 'leek', 'kale'."),
        (["--kind", "veg"], "leek", None),
        ([], "apple", None),
        ([], "leek", "'leek' is not one of 'apple', 'pear'."),
    ],
    ids=["veg_apple", "veg_leek", "empty_apple", "empty_leek"],
)
def test_values_from_other_sources_are_validated(source, argv, value, error):
    """R8: values from envvar, default_map or default are validated against
    the values resolved at that moment."""
    store = {}
    item_kwargs = {}
    extra = {}
    if source == "envvar":
        item_kwargs["envvar"] = "ITEM"
        extra["env"] = {"ITEM": value}
    elif source == "default_map":
        extra["default_map"] = {"item": value}
    else:
        item_kwargs["default"] = value
    cli = make_kind_item_cli(
        kind_kwargs={"default": "fruit"}, item_kwargs=item_kwargs, store=store
    )
    result = CliRunner().invoke(cli, argv, **extra)
    if error is None:
        assert result.exit_code == 0, result.output
        assert store["item"] == value
    else:
        assert result.exit_code == 2
        assert result.output.endswith(
            f"Error: Invalid value for '--item': {error}\n"
        )


# ---------------------------------------------------------------- R9


def test_help_metavar_uses_rendering_context():
    """R9: the --item help metavar is resolved for the context rendering help;
    show_choices=False gives the type-name metavar."""
    runner = CliRunner()
    cli = make_kind_item_cli(
        kind_kwargs={"is_eager": True}, context_settings={"terminal_width": 80}
    )
    result = runner.invoke(cli, ["--kind", "veg", "--help"])
    assert result.exit_code == 0
    assert "  --item [leek|kale]" in result.output.splitlines()

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "  --item [apple|pear]" in result.output.splitlines()

    cli = make_kind_item_cli(
        kind_kwargs={"is_eager": True},
        item_kwargs={"show_choices": False},
        context_settings={"terminal_width": 80},
    )
    result = runner.invoke(cli, ["--kind", "veg", "--help"])
    assert result.exit_code == 0
    assert "  --item [TEXT]" in result.output.splitlines()


def test_argument_metavar_uses_resolved_values():
    """R9: a required Choice argument shows {leek|kale} in usage and errors."""
    runner = CliRunner()

    @click.command(context_settings={"terminal_width": 80})
    @click.option("--kind", type=click.Choice(["fruit", "veg"]), is_eager=True)
    @click.argument("item", type=click.Choice(kind_item_fn))
    def cli(kind, item):
        pass

    result = runner.invoke(cli, ["--kind", "veg", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("Usage: cli [OPTIONS] {leek|kale}\n")

    result = runner.invoke(cli, ["--kind", "veg", "apple"])
    assert result.exit_code == 2
    assert result.output.endswith(
        "Error: Invalid value for '{leek|kale}': 'apple' is not one of 'leek', 'kale'.\n"
    )


# ---------------------------------------------------------------- R10


def test_shell_completion_offers_resolved_values():
    """R10: completion of --item offers only values for the partially parsed
    command line and the callable gets the resilient completion context."""
    from click.shell_completion import ShellComplete

    seen = []

    def fn(ctx):
        seen.append(ctx)
        return kind_item_fn(ctx)

    cli = make_kind_item_cli(item_fn=fn)
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    values = [c.value for c in comp.get_completions(["--kind", "veg", "--item"], "")]
    assert values == ["leek", "kale"]
    assert any(
        c is not None and c.resilient_parsing and c.params.get("kind") == "veg"
        for c in seen
    )
    values = [c.value for c in comp.get_completions(["--kind", "veg", "--item"], "k")]
    assert values == ["kale"]
    values = [c.value for c in comp.get_completions(["--item"], "")]
    assert values == ["apple", "pear"]


def test_shell_completion_subcommand_uses_parent_params():
    """R10: completion for a subcommand option uses the parent's parsed
    params."""
    from click.shell_completion import ShellComplete

    cli = make_env_group()
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    values = [
        c.value
        for c in comp.get_completions(["--env", "prod", "deploy", "--region"], "")
    ]
    assert values == ["eu", "us"]
    values = [c.value for c in comp.get_completions(["deploy", "--region"], "")]
    assert values == ["local"]


def test_bash_completion_example():
    """R10: Example 3, bash completion lists only the veg items."""
    result = CliRunner().invoke(
        make_example_cli(),
        [],
        env={
            "COMP_CWORD": "4",
            "COMP_WORDS": "cli --kind veg --item ",
            "_CLI_COMPLETE": "bash_complete",
        },
    )
    assert result.exit_code == 0
    assert result.output == "plain,leek\nplain,kale\n"


# ---------------------------------------------------------------- R11


def test_option_prompt_hint_and_validation():
    """R11: prompt hint and re-prompt validation use the resolved values;
    show_choices=False omits the hint."""
    runner = CliRunner()
    store = {}
    cli = make_kind_item_cli(item_kwargs={"prompt": True}, store=store)
    result = runner.invoke(cli, ["--kind", "veg"], input="apple\nleek\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Item (leek, kale): apple\n"
        "Error: 'apple' is not one of 'leek', 'kale'.\n"
        "Item (leek, kale): leek\n"
    )
    assert store["item"] == "leek"

    store = {}
    cli = make_kind_item_cli(
        item_kwargs={"prompt": True, "show_choices": False}, store=store
    )
    result = runner.invoke(cli, ["--kind", "veg"], input="leek\n")
    assert result.exit_code == 0, result.output
    assert "(leek, kale)" not in result.output
    assert result.output.startswith("Item: ")
    assert store["item"] == "leek"


def test_direct_prompt_resolves_against_active_context():
    """R11: click.prompt with a callable Choice uses the active context for the
    hint and the validation, or fn(None) with no active context."""
    runner = CliRunner()
    store = {}

    @click.command()
    @click.option("--kind", type=click.Choice(["fruit", "veg"]))
    def cli(kind):
        store["v"] = click.prompt("Pick", type=click.Choice(kind_item_fn))

    result = runner.invoke(cli, ["--kind", "veg"], input="apple\nleek\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Pick (leek, kale): ")
    assert "'apple' is not one of 'leek', 'kale'." in result.output
    assert store["v"] == "leek"

    assert click.get_current_context(silent=True) is None
    with runner.isolation(input="pear\n") as (out, err, mixed):
        value = click.prompt("Pick", type=click.Choice(kind_item_fn))
        text = mixed.getvalue().decode()
    assert value == "pear"
    assert text.startswith("Pick (apple, pear): ")


def test_prompt_example():
    """R11: Example 4, prompt hint and re-prompt with an eager --kind."""
    result = CliRunner().invoke(
        make_example_cli(prompt=True), ["--kind", "veg"], input="apple\nleek\n"
    )
    assert result.exit_code == 0
    assert result.output == (
        "Item (leek, kale): apple\n"
        "Error: 'apple' is not one of 'leek', 'kale'.\n"
        "Item (leek, kale): leek\n"
        "veg:leek\n"
    )


# ---------------------------------------------------------------- R5 / R9 examples


def test_examples_error_and_help():
    """R5, R9: Example 1 (eager --kind after --item) and Example 2 (help
    metavar follows eager --kind)."""
    runner = CliRunner()
    cli = make_example_cli()
    result = runner.invoke(cli, ["--item", "apple", "--kind", "veg"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for '--item': 'apple' is not one of 'leek', 'kale'.\n"
    )

    result = runner.invoke(cli, ["--kind", "veg", "--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --kind [fruit|veg]\n"
        "  --item [leek|kale]\n"
        "  --help              Show this message and exit.\n"
    )


# ---------------------------------------------------------------- R12


def test_context_info_dict_resolves_choices():
    """R12: ctx.to_info_dict() resolves the callable against the context with
    empty params."""
    seen = []

    def fn(ctx):
        seen.append(ctx)
        return kind_item_fn(ctx)

    cli = make_kind_item_cli(item_fn=fn)
    with click.Context(cli) as ctx:
        info = ctx.to_info_dict()
    item_info = next(p for p in info["command"]["params"] if p["name"] == "item")
    assert item_info["type"] == {
        "param_type": "Choice",
        "name": "choice",
        "choices": ("apple", "pear"),
        "case_sensitive": True,
    }
    assert any(c is ctx for c in seen)


def test_group_info_dict_uses_sub_context():
    """R12: for a subcommand the callable receives the sub-context whose parent
    is the root context."""
    seen = []
    cli = make_env_group(seen=seen)
    with click.Context(cli) as ctx:
        info = ctx.to_info_dict()
    region = next(
        p
        for p in info["command"]["commands"]["deploy"]["params"]
        if p["name"] == "region"
    )
    assert region["type"]["choices"] == ("local",)
    assert any(
        c is not None
        and c is not ctx
        and c.parent is ctx
        and c.command.name == "deploy"
        for c in seen
    )


def test_type_info_dict_and_choices_attribute_follow_active_context():
    """R12: Choice.to_info_dict, Option.to_info_dict and the choices attribute
    equal get_choices() for the active context, or fn(None) without one."""
    choice = click.Choice(kind_item_fn)
    assert click.get_current_context(silent=True) is None
    assert choice.to_info_dict()["choices"] == ("apple", "pear")
    assert choice.choices == ("apple", "pear")
    assert choice.choices == choice.get_choices()

    cli = make_kind_item_cli()
    item_opt = next(p for p in cli.params if p.name == "item")
    with click.Context(cli) as ctx:
        ctx.params["kind"] = "veg"
        assert choice.get_choices() == ("leek", "kale")
        assert choice.choices == ("leek", "kale")
        assert choice.to_info_dict()["choices"] == ("leek", "kale")
        assert item_opt.to_info_dict()["type"]["choices"] == ("leek", "kale")
