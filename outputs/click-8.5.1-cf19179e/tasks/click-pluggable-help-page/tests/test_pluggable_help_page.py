"""Acceptance tests for the pluggable help page (custom_help / custom_help_settings)."""

import pytest

import click


def test_keywords_are_stored_as_plain_attributes():
    """R1: custom_help / custom_help_settings are stored by every constructor and
    decorator, default to None / {} and are never modified by registration."""

    class Page(click.HelpPage):
        pass

    settings = {"title": "T", "count": 3}

    built = {
        "Command": click.Command(
            "a", custom_help=Page, custom_help_settings=settings
        ),
        "Group": click.Group("b", custom_help=Page, custom_help_settings=settings),
        "CommandCollection": click.CommandCollection(
            "c", custom_help=Page, custom_help_settings=settings
        ),
    }

    @click.command(custom_help=Page, custom_help_settings=settings)
    def d():
        pass

    @click.group(custom_help=Page, custom_help_settings=settings)
    def e():
        pass

    @click.group()
    def parent():
        pass

    @parent.command(custom_help=Page, custom_help_settings=settings)
    def f():
        pass

    @parent.group(custom_help=Page, custom_help_settings=settings)
    def g():
        pass

    built.update({"command": d, "group": e, "group.command": f, "group.group": g})

    for how, cmd in built.items():
        assert cmd.custom_help is Page, how
        assert cmd.custom_help_settings == settings, how

    base = click.Command("h", custom_help=click.HelpPage)
    assert base.custom_help is click.HelpPage
    assert base.custom_help_settings == {}

    omitted = click.Command("i")
    assert omitted.custom_help is None
    assert omitted.custom_help_settings == {}

    explicit_none = click.Group("j", custom_help=None, custom_help_settings=None)
    assert explicit_none.custom_help is None
    assert explicit_none.custom_help_settings == {}

    assert parent.custom_help is None
    assert parent.custom_help_settings == {}

    @click.group(custom_help=Page, custom_help_settings={"x": 1})
    def root():
        pass

    @root.command()
    def sub():
        pass

    @root.command(custom_help_settings={"y": 2})
    def own():
        pass

    added = click.Command("added")
    root.add_command(added)

    assert sub.custom_help is None
    assert sub.custom_help_settings == {}
    assert own.custom_help is None
    assert own.custom_help_settings == {"y": 2}
    assert added.custom_help is None
    assert added.custom_help_settings == {}
    assert root.custom_help is Page
    assert root.custom_help_settings == {"x": 1}


def test_each_get_help_and_get_usage_call_builds_one_new_page():
    """R2: get_help/get_usage build P(cmd, ctx, **settings) once per call, use the
    formatter from ctx.make_formatter() and return its value with trailing
    newlines stripped; base __init__ stores command, ctx and settings."""
    made = []

    class RecordingContext(click.Context):
        def make_formatter(self):
            formatter = super().make_formatter()
            made.append(formatter)
            return formatter

    pages = []

    class Page(click.HelpPage):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.init_args = args
            self.init_kwargs = kwargs
            self.help_formatters = []
            self.usage_formatters = []
            pages.append(self)

        def format_help(self, formatter):
            self.help_formatters.append(formatter)
            formatter.write("page help body\n\n\n")

        def format_usage(self, formatter):
            self.usage_formatters.append(formatter)
            formatter.write("page usage line\n\n")

    cmd = click.Command(
        "cli", custom_help=Page, custom_help_settings={"a": 1, "b": 2}
    )
    ctx = RecordingContext(cmd, info_name="cli", terminal_width=80)

    def check_page(page):
        assert len(page.init_args) == 2
        assert page.init_args[0] is cmd
        assert page.init_args[1] is ctx
        assert page.init_kwargs == {"a": 1, "b": 2}
        assert page.command is cmd
        assert page.ctx is ctx
        assert page.settings == {"a": 1, "b": 2}

    assert ctx.get_help() == "page help body"
    assert len(pages) == 1
    check_page(pages[0])
    assert len(pages[0].help_formatters) == 1
    assert any(pages[0].help_formatters[0] is fmt for fmt in made)

    assert cmd.get_help(ctx) == "page help body"
    assert len(pages) == 2
    check_page(pages[1])
    assert len(pages[1].help_formatters) == 1
    assert any(pages[1].help_formatters[0] is fmt for fmt in made)

    assert ctx.get_usage() == "page usage line"
    assert len(pages) == 3
    check_page(pages[2])
    assert len(pages[2].usage_formatters) == 1
    assert any(pages[2].usage_formatters[0] is fmt for fmt in made)

    assert cmd.get_usage(ctx) == "page usage line"
    assert len(pages) == 4
    check_page(pages[3])
    assert len(pages[3].usage_formatters) == 1
    assert any(pages[3].usage_formatters[0] is fmt for fmt in made)

    assert len({id(page) for page in pages}) == 4

    bare = click.Command("bare", custom_help=Page)
    bare_ctx = RecordingContext(bare, info_name="bare", terminal_width=80)
    bare_ctx.get_help()
    assert len(pages) == 5
    assert len(pages[4].init_args) == 2
    assert pages[4].init_args[0] is bare
    assert pages[4].init_args[1] is bare_ctx
    assert pages[4].init_kwargs == {}
    assert pages[4].settings == {}

    direct = click.HelpPage(cmd, ctx, a=1, b=2)
    assert direct.command is cmd
    assert direct.ctx is ctx
    assert direct.settings == {"a": 1, "b": 2}
    assert click.HelpPage(cmd, ctx).settings == {}


@pytest.mark.parametrize(
    "args",
    [
        ["--help"],
        [],
        ["copy", "--help"],
        ["copy"],
        ["copy", "a", "--count", "x"],
        ["remote", "add"],
        ["nope"],
    ],
    ids=[
        "group-help",
        "group-no-args",
        "sub-help",
        "sub-missing-arg",
        "sub-bad-value",
        "nested-no-args",
        "no-such-command",
    ],
)
def test_base_page_renders_identically_to_default(runner, args):
    """R3: a tree using custom_help=click.HelpPage renders help, no-args help and
    usage lines above errors exactly like the same tree without it."""

    def build(**extra):
        @click.group(
            context_settings={"terminal_width": 80},
            epilog="Group epilog text.",
            **extra,
        )
        @click.option("--verbose", is_flag=True, help="Be loud.")
        def cli(verbose):
            """Top level tool.

            A longer description of the tool that keeps going for a while so
            that it needs to be wrapped by the formatter.
            """

        @cli.command(epilog="Copy epilog text.")
        @click.argument("src", help="Source file.")
        @click.option(
            "--count", type=int, default=1, show_default=True, help="How many."
        )
        def copy(src, count):
            """Copy a file."""

        @cli.group()
        def remote():
            """Manage remotes."""

        @remote.command(no_args_is_help=True)
        @click.option("--url", help="Remote URL.")
        def add(url):
            """Add a remote."""

        return cli

    paged = runner.invoke(build(custom_help=click.HelpPage), args)
    plain = runner.invoke(build(), args)
    assert paged.exit_code == plain.exit_code
    assert paged.output == plain.output


def test_base_page_delegates_each_section_to_the_command_in_order():
    """R3, R2: base format_help calls usage, help text, arguments, options and
    epilog in order with one formatter, each delegating to the command's method,
    and never calls the command's format_help; get_usage only uses format_usage."""
    events = []
    names = [
        "format_usage",
        "format_help_text",
        "format_arguments",
        "format_options",
        "format_epilog",
    ]

    def command_spy(name):
        def method(self, ctx, formatter):
            events.append(("command", name, ctx, formatter))
            getattr(click.Command, name)(self, ctx, formatter)

        return method

    def page_spy(name):
        def method(self, formatter):
            events.append(("page", name, self.ctx, formatter))
            getattr(click.HelpPage, name)(self, formatter)

        return method

    spy_command_cls = type(
        "SpyCommand",
        (click.Command,),
        {n: command_spy(n) for n in [*names, "format_help"]},
    )
    spy_page_cls = type(
        "SpyPage",
        (click.HelpPage,),
        {n: page_spy(n) for n in [*names, "format_help"]},
    )

    def params():
        return [
            click.Argument(["src"], help="Source file."),
            click.Option(["--count"], type=int, help="How many."),
        ]

    cmd = spy_command_cls(
        "cli",
        params=params(),
        help="Copy things.",
        epilog="Bye now.",
        custom_help=spy_page_cls,
    )
    ctx = click.Context(cmd, info_name="cli", terminal_width=80)
    plain = click.Command("cli", params=params(), help="Copy things.", epilog="Bye now.")
    plain_ctx = click.Context(plain, info_name="cli", terminal_width=80)

    text = ctx.get_help()
    assert events
    formatter = events[0][3]
    expected = [("page", "format_help", ctx, formatter)]
    for name in names:
        expected.append(("page", name, ctx, formatter))
        expected.append(("command", name, ctx, formatter))
    assert events == expected
    assert text == plain_ctx.get_help()

    events.clear()
    usage = ctx.get_usage()
    assert events
    formatter = events[0][3]
    assert events == [
        ("page", "format_usage", ctx, formatter),
        ("command", "format_usage", ctx, formatter),
    ]
    assert usage == plain_ctx.get_usage()

    events.clear()
    page = click.HelpPage(cmd, ctx)
    fmt = ctx.make_formatter()
    page.format_options(fmt)
    assert events == [("command", "format_options", ctx, fmt)]


def test_group_commands_listing_belongs_to_page_format_options(runner):
    """R3, R4: a group's Commands: listing is written by the page's format_options,
    so it appears only when the page's format_options runs."""

    class OptionsOnly(click.HelpPage):
        def format_help(self, formatter):
            self.format_options(formatter)

    class NoOptions(click.HelpPage):
        def format_options(self, formatter):
            pass

    def build(page):
        @click.group(custom_help=page, context_settings={"terminal_width": 80})
        def cli():
            """Manage things."""

        @cli.command()
        def init():
            """Create a project."""

        return cli

    only = runner.invoke(build(OptionsOnly), ["--help"])
    assert only.exit_code == 0
    assert "Commands:" in only.output
    assert "Create a project." in only.output
    assert "Usage:" not in only.output
    assert "Manage things." not in only.output

    none = runner.invoke(build(NoOptions), ["--help"])
    assert none.exit_code == 0
    assert "Usage: cli" in none.output
    assert "Manage things." in none.output
    assert "Commands:" not in none.output
    assert "Options:" not in none.output
    assert "Create a project." not in none.output


def test_help_output_is_exactly_what_the_page_wrote(runner):
    """R4: --help prints what the page's format_help wrote (trailing newlines
    stripped, one appended); reordered sections example; uncalled sections vanish."""

    class Page(click.HelpPage):
        def format_help(self, formatter):
            self.format_help_text(formatter)
            formatter.write_paragraph()
            self.format_usage(formatter)
            self.format_options(formatter)

    @click.command(custom_help=Page, context_settings={"terminal_width": 80})
    @click.option("--name", help="Who to greet.")
    def cli(name):
        """Greet someone."""

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "  Greet someone.\n"
        "\n"
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --name TEXT  Who to greet.\n"
        "  --help       Show this message and exit.\n"
    )

    class LiteralPage(click.HelpPage):
        def format_help(self, formatter):
            formatter.write("A custom page.\n\n\n")

    @click.command(custom_help=LiteralPage, context_settings={"terminal_width": 80})
    @click.option("--name", help="Who to greet.")
    def literal(name):
        """Greet someone."""

    result = runner.invoke(literal, ["--help"])
    assert result.exit_code == 0
    assert result.output == "A custom page.\n"

    class UsageOnly(click.HelpPage):
        def format_help(self, formatter):
            self.format_usage(formatter)

    @click.command(custom_help=UsageOnly, context_settings={"terminal_width": 80})
    @click.option("--name", help="Who to greet.")
    def short(name):
        """Greet someone."""

    result = runner.invoke(short, ["--help"])
    assert result.exit_code == 0
    assert "Usage: short" in result.output
    assert "Greet someone." not in result.output
    assert "Options:" not in result.output
    assert "Who to greet." not in result.output


def test_group_page_supplies_usage_line_above_errors_and_in_help(runner):
    """R5: a group's page and settings produce the usage line above a
    subcommand's usage error and the first line of its help page."""

    class Page(click.HelpPage):
        def format_usage(self, formatter):
            formatter.write(f"{self.settings['label']}: {self.ctx.command_path}\n")

    @click.group(
        custom_help=Page,
        custom_help_settings={"label": "USAGE"},
        context_settings={"terminal_width": 80},
    )
    def cli():
        pass

    @cli.command()
    @click.argument("name")
    def greet(name):
        click.echo(f"Hello {name}")

    result = runner.invoke(cli, ["greet"])
    assert result.exit_code == 2
    assert result.output == (
        "USAGE: cli greet\n"
        "Try 'cli greet --help' for help.\n"
        "\n"
        "Error: Missing argument 'NAME'.\n"
    )

    result = runner.invoke(cli, ["greet", "--help"])
    assert result.exit_code == 0
    assert result.output == (
        "USAGE: cli greet\n\nOptions:\n  --help  Show this message and exit.\n"
    )


@pytest.mark.parametrize("kind", ["command", "group"])
def test_no_args_help_is_page_rendered(runner, kind):
    """R6: no-arguments help of a no_args_is_help command or a group prints the
    page-rendered help, identical to --help, with exit code 2."""

    class Page(click.HelpPage):
        def format_usage(self, formatter):
            formatter.write_usage(self.ctx.command_path, "<thing>", prefix="Run: ")

        def format_epilog(self, formatter):
            formatter.write_paragraph()
            formatter.write_text("Page footer.")

    if kind == "command":

        @click.command(
            no_args_is_help=True,
            custom_help=Page,
            context_settings={"terminal_width": 80},
        )
        @click.option("--name", help="Who to greet.")
        def cli(name):
            """Greet someone."""

    else:

        @click.group(custom_help=Page, context_settings={"terminal_width": 80})
        def cli():
            """Manage things."""

        @cli.command()
        def init():
            """Create a project."""

    no_args = runner.invoke(cli, [])
    helped = runner.invoke(cli, ["--help"])
    assert helped.exit_code == 0
    assert no_args.exit_code == 2
    assert no_args.output == helped.output
    assert no_args.output.startswith("Run: cli <thing>\n")
    assert "Page footer." in no_args.output


def test_group_without_arguments_example(runner):
    """R6: a group with a custom page called without arguments prints the
    page-rendered help (Example 4) and exits with code 2."""

    class Page(click.HelpPage):
        def format_usage(self, formatter):
            formatter.write_usage(self.ctx.command_path, "<command>", prefix="Run: ")

        def format_epilog(self, formatter):
            formatter.write_paragraph()
            formatter.write_text("See the manual for more.")

    @click.group(custom_help=Page, context_settings={"terminal_width": 80})
    def cli():
        """Manage things."""

    @cli.command()
    def init():
        """Create a project."""

    @cli.command()
    def status():
        """Show the status."""

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert result.output == (
        "Run: cli <command>\n"
        "\n"
        "  Manage things.\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
        "\n"
        "Commands:\n"
        "  init    Create a project.\n"
        "  status  Show the status.\n"
        "\n"
        "See the manual for more.\n"
    )


def test_subcommand_without_own_page_uses_group_page_everywhere(runner):
    """R7: a subcommand without custom_help is rendered with the group's page on
    --help, usage errors, no-args help and the context helpers, and the page is
    built for the subcommand and its own context."""
    pages = []

    class Page(click.HelpPage):
        def __init__(self, command, ctx, **settings):
            super().__init__(command, ctx, **settings)
            pages.append(self)

        def format_usage(self, formatter):
            formatter.write(f"PAGE {self.ctx.command_path} ({self.command.name})\n")

    @click.group(custom_help=Page, context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command()
    @click.argument("name")
    def sub(name):
        """Do the thing."""

    @cli.command(no_args_is_help=True)
    @click.option("--flag", is_flag=True)
    def lazy(flag):
        """Do nothing."""

    helped = runner.invoke(cli, ["sub", "--help"])
    assert helped.exit_code == 0
    assert helped.output.startswith("PAGE cli sub (sub)\n")
    sub_pages = [p for p in pages if p.command is sub]
    assert sub_pages
    assert all(p.ctx.command is sub for p in sub_pages)
    assert all(p.ctx.command_path == "cli sub" for p in sub_pages)

    failed = runner.invoke(cli, ["sub"])
    assert failed.exit_code == 2
    assert failed.output.startswith("PAGE cli sub (sub)\n")

    no_args = runner.invoke(cli, ["lazy"])
    lazy_help = runner.invoke(cli, ["lazy", "--help"])
    assert no_args.exit_code == 2
    assert no_args.output == lazy_help.output
    assert no_args.output.startswith("PAGE cli lazy (lazy)\n")

    root_ctx = click.Context(cli, info_name="cli", terminal_width=80)
    sub_ctx = click.Context(sub, parent=root_ctx, info_name="sub", terminal_width=80)

    pages.clear()
    text = sub_ctx.get_help()
    assert text.startswith("PAGE cli sub (sub)\n")
    assert len(pages) == 1
    assert pages[0].command is sub
    assert pages[0].ctx is sub_ctx

    pages.clear()
    assert sub_ctx.get_usage() == "PAGE cli sub (sub)"
    assert len(pages) == 1
    assert pages[0].command is sub
    assert pages[0].ctx is sub_ctx


def test_nearest_context_with_page_class_wins(runner):
    """R7: the page class comes from the nearest context whose command sets
    custom_help, so a subgroup's class beats the root group's class."""

    def make_page(tag):
        class Page(click.HelpPage):
            def format_usage(self, formatter):
                formatter.write(f"{tag} {self.ctx.command_path}\n")

        return Page

    page_a = make_page("PAGE-A")
    page_b = make_page("PAGE-B")

    @click.group(custom_help=page_a, context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.group(custom_help=page_b)
    def db():
        pass

    @db.command()
    @click.argument("target")
    def migrate(target):
        pass

    @cli.group()
    def mid():
        pass

    @mid.command()
    def leaf():
        pass

    result = runner.invoke(cli, ["db", "migrate", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE-B cli db migrate\n")
    assert "PAGE-A" not in result.output

    result = runner.invoke(cli, ["db", "migrate"])
    assert result.exit_code == 2
    assert result.output.startswith("PAGE-B cli db migrate\n")

    result = runner.invoke(cli, ["db", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE-B cli db\n")

    result = runner.invoke(cli, ["mid", "leaf", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE-A cli mid leaf\n")

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE-A cli\n")


def test_page_class_is_resolved_at_render_time(runner):
    """R7: assigning group.custom_help after registration affects the next render,
    and one command attached to two groups uses each group's page."""

    def make_page(tag):
        class Page(click.HelpPage):
            def format_usage(self, formatter):
                formatter.write(f"{tag} {self.ctx.command_path}\n")

        return Page

    page_a = make_page("PAGE-A")
    page_b = make_page("PAGE-B")

    @click.group(context_settings={"terminal_width": 80})
    def cli():
        pass

    @cli.command()
    def sub():
        """Do sub."""

    before = runner.invoke(cli, ["sub", "--help"])
    assert before.exit_code == 0
    assert "PAGE-A" not in before.output

    cli.custom_help = page_a
    after = runner.invoke(cli, ["sub", "--help"])
    assert after.exit_code == 0
    assert after.output.startswith("PAGE-A cli sub\n")
    assert sub.custom_help is None

    shared = click.Command("shared", help="Shared command.")
    first = click.Group(
        "first",
        commands=[shared],
        custom_help=page_a,
        context_settings={"terminal_width": 80},
    )
    second = click.Group(
        "second",
        commands=[shared],
        custom_help=page_b,
        context_settings={"terminal_width": 80},
    )

    r1 = runner.invoke(first, ["shared", "--help"])
    r2 = runner.invoke(second, ["shared", "--help"])
    r3 = runner.invoke(first, ["shared", "--help"])
    assert r1.exit_code == r2.exit_code == r3.exit_code == 0
    assert r1.output.startswith("PAGE-A first shared\n")
    assert "PAGE-B" not in r1.output
    assert r2.output.startswith("PAGE-B second shared\n")
    assert "PAGE-A" not in r2.output
    assert r3.output == r1.output
    assert shared.custom_help is None


def test_without_any_page_on_the_chain_output_is_unchanged(runner, monkeypatch):
    """R7: with no custom_help anywhere on the chain, custom_help_settings are
    ignored, no page is constructed and output matches the plain tree."""
    constructed = []
    original_init = click.HelpPage.__init__

    def recording_init(self, *args, **kwargs):
        constructed.append(type(self))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(click.HelpPage, "__init__", recording_init)

    def build(with_settings):
        group_kw = {"custom_help_settings": {"title": "Main"}} if with_settings else {}
        sub_kw = {"custom_help_settings": {"style": "fancy"}} if with_settings else {}

        @click.group(context_settings={"terminal_width": 80}, **group_kw)
        def cli():
            """Root group."""

        @cli.command(**sub_kw)
        @click.argument("name")
        @click.option("--loud", is_flag=True, help="Shout.")
        def sub(name, loud):
            """Greet NAME."""

        return cli

    for args in ([], ["--help"], ["sub", "--help"], ["sub"]):
        with_settings = runner.invoke(build(True), args)
        plain = runner.invoke(build(False), args)
        assert with_settings.exit_code == plain.exit_code, args
        assert with_settings.output == plain.output, args

    assert constructed == []


def test_settings_are_merged_from_page_owner_down_to_rendered_command(runner):
    """R8: settings start empty and are updated from the command owning the
    resolved page class down to the rendered command; nearer keys win, no deep
    merge, and settings above the owner are not passed."""
    built = []

    class Page(click.HelpPage):
        def __init__(self, command, ctx, **settings):
            super().__init__(command, ctx, **settings)
            built.append(self)

        def format_help(self, formatter):
            title = self.settings["title"]
            style = self.settings["style"]
            formatter.write(f"== {title} ({style}) ==\n")
            self.format_usage(formatter)
            self.format_options(formatter)

    @click.group(
        custom_help=Page,
        custom_help_settings={"title": "Main", "style": "plain"},
        context_settings={"terminal_width": 80},
    )
    def cli():
        pass

    @cli.group(custom_help_settings={"title": "Database"})
    def db():
        pass

    @db.command(custom_help_settings={"style": "fancy"})
    @click.option("--force", is_flag=True, help="Overwrite.")
    def migrate(force):
        pass

    def settings_for(command):
        found = [p.settings for p in built if p.command is command]
        assert found
        return found

    result = runner.invoke(cli, ["db", "migrate", "--help"])
    assert result.exit_code == 0
    assert result.output == (
        "== Database (fancy) ==\n"
        "Usage: cli db migrate [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --force  Overwrite.\n"
        "  --help   Show this message and exit.\n"
    )
    assert all(
        s == {"title": "Database", "style": "fancy"} for s in settings_for(migrate)
    )

    result = runner.invoke(cli, ["db", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("== Database (plain) ==\n")
    assert all(s == {"title": "Database", "style": "plain"} for s in settings_for(db))

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output.startswith("== Main (plain) ==\n")
    assert all(s == {"title": "Main", "style": "plain"} for s in settings_for(cli))

    assert cli.custom_help_settings == {"title": "Main", "style": "plain"}
    assert db.custom_help_settings == {"title": "Database"}
    assert migrate.custom_help_settings == {"style": "fancy"}

    others = []

    class Other(click.HelpPage):
        def __init__(self, command, ctx, **settings):
            super().__init__(command, ctx, **settings)
            others.append(self)

    @click.group(
        "cli",
        custom_help=Page,
        custom_help_settings={"title": "Main", "style": "plain"},
        context_settings={"terminal_width": 80},
    )
    def cli2():
        pass

    @cli2.group("db", custom_help=Other, custom_help_settings={"title": "Database"})
    def db2():
        pass

    @db2.command("migrate")
    def migrate2():
        pass

    built.clear()
    result = runner.invoke(cli2, ["db", "migrate", "--help"])
    assert result.exit_code == 0
    other_pages = [p for p in others if p.command is migrate2]
    assert other_pages
    assert all(p.settings == {"title": "Database"} for p in other_pages)
    assert not [p for p in built if p.command is migrate2]

    recs = []

    class Rec(click.HelpPage):
        def __init__(self, command, ctx, **settings):
            super().__init__(command, ctx, **settings)
            recs.append(self)

    root = click.Group(
        "root", custom_help=Rec, custom_help_settings={"opts": {"a": 1}, "keep": 1}
    )
    child = click.Command("child", custom_help_settings={"opts": {"b": 2}})
    root.add_command(child)
    root_ctx = click.Context(root, info_name="root", terminal_width=80)
    child_ctx = click.Context(child, parent=root_ctx, info_name="child")
    child_ctx.get_help()
    assert recs
    assert recs[-1].command is child
    assert recs[-1].settings == {"opts": {"b": 2}, "keep": 1}


def test_subcommand_with_base_page_restores_default_layout(runner, monkeypatch):
    """R9: a subcommand with custom_help=click.HelpPage under a custom group page
    gets the default layout and only its own settings; siblings keep the
    group's page."""
    created = []
    original_init = click.HelpPage.__init__

    def recording_init(self, *args, **kwargs):
        created.append((type(self), args[0].name, dict(kwargs)))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(click.HelpPage, "__init__", recording_init)

    class BrandPage(click.HelpPage):
        def format_help(self, formatter):
            formatter.write(f"*** {self.settings['brand']} ***\n")
            self.format_usage(formatter)

    @click.group(
        custom_help=BrandPage,
        custom_help_settings={"brand": "ACME"},
        context_settings={"terminal_width": 80},
    )
    def cli():
        pass

    @cli.command(custom_help=click.HelpPage)
    def status():
        """Show the status."""

    @cli.command(custom_help=click.HelpPage, custom_help_settings={"own": 1})
    def audit():
        """Audit things."""

    @cli.command()
    def other():
        """Other things."""

    result = runner.invoke(cli, ["status", "--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli status [OPTIONS]\n"
        "\n"
        "  Show the status.\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
    )
    status_pages = [c for c in created if c[1] == "status"]
    assert status_pages
    assert all(c == (click.HelpPage, "status", {}) for c in status_pages)

    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "*** ACME ***" not in result.output
    audit_pages = [c for c in created if c[1] == "audit"]
    assert audit_pages
    assert all(c == (click.HelpPage, "audit", {"own": 1}) for c in audit_pages)

    result = runner.invoke(cli, ["other", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("*** ACME ***\n")
    other_pages = [c for c in created if c[1] == "other"]
    assert other_pages
    assert all(c == (BrandPage, "other", {"brand": "ACME"}) for c in other_pages)


def test_page_receives_formatter_from_context(runner):
    """R10: the formatter given to the page's methods is the one built by
    ctx.make_formatter(), honouring the context's formatter_class and width."""

    class UpperFormatter(click.HelpFormatter):
        def write_heading(self, heading):
            super().write_heading(heading.upper())

    class UpperContext(click.Context):
        formatter_class = UpperFormatter

    class UpperCommand(click.Command):
        context_class = UpperContext

    @click.command(
        cls=UpperCommand,
        custom_help=click.HelpPage,
        context_settings={"terminal_width": 60},
    )
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output == (
        "Usage: cli [OPTIONS]\n\nOPTIONS:\n  --help  Show this message and exit.\n"
    )

    seen = []
    names = [
        "format_help",
        "format_usage",
        "format_help_text",
        "format_arguments",
        "format_options",
        "format_epilog",
    ]

    def spy(name):
        def method(self, formatter):
            seen.append((name, formatter))
            getattr(click.HelpPage, name)(self, formatter)

        return method

    spy_page_cls = type("SpyPage", (click.HelpPage,), {n: spy(n) for n in names})

    @click.command(
        cls=UpperCommand,
        custom_help=spy_page_cls,
        context_settings={"terminal_width": 60},
        epilog="The end.",
    )
    @click.argument("src", required=False, help="Source.")
    @click.option("--count", help="How many.")
    def tool(src, count):
        """Do a thing."""

    result = runner.invoke(tool, ["--help"])
    assert result.exit_code == 0
    assert {name for name, _ in seen} == set(names)
    for name, formatter in seen:
        assert isinstance(formatter, UpperFormatter), name
        assert formatter.width == 60, name

    seen.clear()
    ctx = tool.make_context("tool", [])
    ctx.get_usage()
    assert [name for name, _ in seen] == ["format_usage"]
    assert isinstance(seen[0][1], UpperFormatter)
    assert seen[0][1].width == 60


def test_command_section_override_is_used_by_page(runner):
    """R11: a Command subclass's section override is still used by a page that
    does not override that section."""

    class CustomOptionsCommand(click.Command):
        def format_options(self, ctx, formatter):
            formatter.write("CUSTOM OPTIONS\n")

    @click.command(
        cls=CustomOptionsCommand,
        custom_help=click.HelpPage,
        context_settings={"terminal_width": 80},
    )
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert result.output == "Usage: cli [OPTIONS]\nCUSTOM OPTIONS\n"

    class UsagePage(click.HelpPage):
        def format_usage(self, formatter):
            formatter.write(f"PAGE {self.ctx.command_path}\n")

    @click.group(custom_help=UsagePage, context_settings={"terminal_width": 80})
    def grp():
        pass

    @grp.command(cls=CustomOptionsCommand)
    def sub():
        pass

    result = runner.invoke(grp, ["sub", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE grp sub\n")
    assert "CUSTOM OPTIONS\n" in result.output
    assert "Options:" not in result.output


def test_command_format_help_override_and_direct_format_calls(runner):
    """R11: a Command.format_help override is bypassed when a page resolves and
    used as before otherwise; direct format_help/format_usage calls ignore the page."""
    calls = []

    class OverridingCommand(click.Command):
        def format_help(self, ctx, formatter):
            calls.append(ctx)
            formatter.write("OVERRIDDEN\n")

    def build(**kw):
        @click.command(context_settings={"terminal_width": 80}, **kw)
        @click.option("--name", help="Who to greet.")
        def cli(name):
            """Greet someone."""

        return cli

    default = runner.invoke(build(), ["--help"])
    paged = runner.invoke(
        build(cls=OverridingCommand, custom_help=click.HelpPage), ["--help"]
    )
    assert paged.exit_code == 0
    assert paged.output == default.output
    assert "OVERRIDDEN" not in paged.output
    assert calls == []

    class UsagePage(click.HelpPage):
        def format_usage(self, formatter):
            formatter.write(f"PAGE {self.ctx.command_path}\n")

    @click.group(custom_help=UsagePage, context_settings={"terminal_width": 80})
    def grp():
        pass

    @grp.command(cls=OverridingCommand)
    def sub():
        """Sub command."""

    result = runner.invoke(grp, ["sub", "--help"])
    assert result.exit_code == 0
    assert result.output.startswith("PAGE grp sub\n")
    assert "OVERRIDDEN" not in result.output
    assert calls == []

    unpaged = runner.invoke(
        build(cls=OverridingCommand, custom_help_settings={"k": 1}), ["--help"]
    )
    assert unpaged.exit_code == 0
    assert unpaged.output == "OVERRIDDEN\n"
    assert len(calls) == 1

    pages = []

    class LoudPage(click.HelpPage):
        def __init__(self, command, ctx, **settings):
            super().__init__(command, ctx, **settings)
            pages.append(self)

        def format_help(self, formatter):
            formatter.write("PAGE HELP\n")

        def format_usage(self, formatter):
            formatter.write("PAGE USAGE\n")

    with_page = build(custom_help=LoudPage)
    without_page = build()
    for method in ("format_help", "format_usage"):
        texts = []
        for cmd in (with_page, without_page):
            ctx = click.Context(cmd, info_name="cli", terminal_width=80)
            formatter = ctx.make_formatter()
            getattr(cmd, method)(ctx, formatter)
            texts.append(formatter.getvalue())
        assert texts[0] == texts[1], method
        assert "PAGE" not in texts[0], method
    assert pages == []


@pytest.mark.parametrize(
    "bad",
    [dict, "HelpPage", object()],
    ids=["dict-class", "string", "object-instance"],
)
def test_invalid_custom_help_is_rejected_at_construction(bad):
    """R12: a custom_help that is not a HelpPage subclass raises TypeError with
    the exact message at construction or decoration time."""
    message = "'custom_help' must be a subclass of 'HelpPage'."

    def with_command_decorator():
        @click.command(custom_help=bad)
        def cli():
            pass

    def with_group_decorator():
        @click.group(custom_help=bad)
        def cli():
            pass

    def with_group_command_decorator():
        @click.group()
        def cli():
            pass

        @cli.command(custom_help=bad)
        def sub():
            pass

    builders = {
        "Command": lambda: click.Command("cli", custom_help=bad),
        "Group": lambda: click.Group("cli", custom_help=bad),
        "command": with_command_decorator,
        "group": with_group_decorator,
        "group.command": with_group_command_decorator,
    }
    for how, build in builders.items():
        with pytest.raises(TypeError) as excinfo:
            build()
        assert str(excinfo.value) == message, how
