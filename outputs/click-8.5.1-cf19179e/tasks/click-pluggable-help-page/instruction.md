# Pluggable help page class via `custom_help` / `custom_help_settings` on commands and groups

## Background

Applications that want a different help layout (sections in another order, a branded usage line, an extra footer) currently have to subclass every command class and every group class and override their formatting methods, which does not compose and cannot be switched on for a whole command tree at once. Click already lets users swap a class to customize contexts, formatters and subcommands, but there is no equivalent for the structure of the help page. This feature adds a small public help-page class that owns the page layout, plus two command keywords to choose the page class and to pass it settings. A group's choice is inherited by its subcommands through the context chain, and every place that shows help or a usage line (the help option, no-arguments help, the usage line above errors, and the context helpers) goes through the chosen page. When the new keywords are not used, nothing changes.

## Requirements

- **R1.** GIVEN the `click.Command` constructor (also reached through `click.Group(...)`, `@click.command(...)`, `@click.group(...)`, `@group.command(...)` and `@group.group(...)`, which all forward keywords) WHEN it is called with `custom_help=P` (where P is `click.HelpPage` or a subclass of it) and/or `custom_help_settings=S` (a mapping with string keys) THEN the created command has the plain attributes `cmd.custom_help is P` and `cmd.custom_help_settings == S`; when a keyword is omitted or passed as `None` the attributes are `cmd.custom_help is None` and `cmd.custom_help_settings == {}`. Adding a command to a group never modifies the command's own attributes (a subcommand created without `custom_help` still has `custom_help is None` after registration).
- **R2.** GIVEN a command `cmd` created with `custom_help=P` and `custom_help_settings={"a": 1, "b": 2}` and a context `ctx` for it WHEN `ctx.get_help()` or `cmd.get_help(ctx)` is called THEN that call constructs exactly one new page as `P(cmd, ctx, a=1, b=2)` (command and context positional, each setting as a keyword argument; with empty settings the call is `P(cmd, ctx)`), calls `page.format_help(formatter)` exactly once with the formatter returned by `ctx.make_formatter()`, and returns `formatter.getvalue().rstrip("\n")`. `ctx.get_usage()` and `cmd.get_usage(ctx)` do the same but call `page.format_usage(formatter)` instead. Pages are not cached: every such call builds a new page. The base `HelpPage.__init__` stores `page.command is cmd`, `page.ctx is ctx` and `page.settings == {"a": 1, "b": 2}` (a dict of the keyword settings, `{}` when there are none).
- **R3.** GIVEN a command or group created with `custom_help=click.HelpPage` (the base class), with any mix of help text, a documented argument, options, an epilog and subcommands WHEN its help or its usage line is rendered by any path THEN the text is character-for-character identical to the same command created without `custom_help`. This holds because base `HelpPage.format_help(formatter)` calls, in this order and with the same formatter, `self.format_usage`, `self.format_help_text`, `self.format_arguments`, `self.format_options`, `self.format_epilog`, and never calls the command's own `format_help`; and each base method `X(formatter)` among `format_usage`, `format_help_text`, `format_arguments`, `format_options`, `format_epilog` does nothing but call `self.command.X(self.ctx, formatter)`. For a group, the `Commands:` listing is therefore written as part of the page's `format_options`.
- **R4.** GIVEN `@click.command(custom_help=Page, context_settings={"terminal_width": 80})` named `cli` with docstring `Greet someone.` and `@click.option("--name", help="Who to greet.")`, where `Page.format_help(self, formatter)` calls `self.format_help_text(formatter)`, `formatter.write_paragraph()`, `self.format_usage(formatter)`, `self.format_options(formatter)` in that order WHEN it is invoked with `--help` THEN the exit code is 0 and the output is exactly `"  Greet someone.\n\nUsage: cli [OPTIONS]\n\nOptions:\n  --name TEXT  Who to greet.\n  --help       Show this message and exit.\n"`. In general the `--help` output is exactly what the page's `format_help` wrote into the formatter, with trailing newlines stripped and one newline appended; sections that the page's `format_help` does not call do not appear.
- **R5.** GIVEN a group `cli` created with `custom_help=Page`, `custom_help_settings={"label": "USAGE"}` and `context_settings={"terminal_width": 80}`, where `Page` overrides only `format_usage(self, formatter)` to do `formatter.write(f"{self.settings['label']}: {self.ctx.command_path}\n")`, and a subcommand `greet` with a required argument `name` and no help text WHEN `cli greet` is invoked without the argument THEN the exit code is 2 and the output is exactly `"USAGE: cli greet\nTry 'cli greet --help' for help.\n\nError: Missing argument 'NAME'.\n"` (only the usage line comes from the page; the `Try ...` hint and the `Error: ...` line are unchanged). The same override also supplies the first line of the full help page, because base `format_help` calls `self.format_usage`: `cli greet --help` prints exactly `"USAGE: cli greet\n\nOptions:\n  --help  Show this message and exit.\n"` with exit code 0.
- **R6.** GIVEN a command created with `no_args_is_help=True`, or a group (which shows help when called without arguments by default), that has `custom_help=Page` WHEN it is invoked with no arguments THEN the text printed is exactly the page-rendered help, i.e. identical to what `--help` prints for that same command, and the exit code is 2 (unchanged from the existing no-arguments behaviour).
- **R7.** GIVEN a group created with `custom_help=Page` and a subcommand (directly below it or nested in subgroups) whose own `custom_help` is `None` WHEN the subcommand's help or usage line is rendered (`cli sub --help`, a usage error raised in `sub`, no-arguments help of `sub`, `sub_ctx.get_help()`, `sub_ctx.get_usage()`) THEN the page class is taken from the nearest context whose command has `custom_help` not `None`, looking at the subcommand's own context first, then `ctx.parent`, then its parent, and so on; so a nearer subgroup's class wins over the root group's. The page is built for the subcommand, not the group: `page.command` is the subcommand and `page.ctx` is the subcommand's context (for example `page.ctx.command_path == "cli sub"`). Resolution happens at render time, not at registration time: assigning `group.custom_help = Page` after subcommands were registered affects the next render, and one command object attached to two groups is rendered with each group's page when reached through that group. If no context on the chain has a command with `custom_help` set, no page is constructed, any `custom_help_settings` are ignored, and help and usage are produced exactly as before this feature.
- **R8.** GIVEN a context chain on which the nearest command with `custom_help` not `None` (own context first) belongs to context C WHEN a page is built for a command at or below C THEN the settings passed are an empty dict updated, in order, with the `custom_help_settings` of each command from C's command down to the rendered command itself (nearer commands override farther ones key by key; no deep merge). `custom_help_settings` of commands above C are not passed. Example: root group `cli` with `custom_help=Page` and settings `{"title": "Main", "style": "plain"}`, subgroup `db` with only `custom_help_settings={"title": "Database"}`, command `migrate` with only `custom_help_settings={"style": "fancy"}`: the page for `migrate` has `settings == {"title": "Database", "style": "fancy"}`, the page for `db` has `{"title": "Database", "style": "plain"}`, the page for `cli` has `{"title": "Main", "style": "plain"}`. If `db` is instead created with `custom_help=Other` and `custom_help_settings={"title": "Database"}` and `migrate` has no settings, the page for `migrate` is an `Other` with `settings == {"title": "Database"}` (the root's `style` is not passed).
- **R9.** GIVEN a group `cli` with a custom page class and settings (and `context_settings={"terminal_width": 80}`), and a subcommand created with `custom_help=click.HelpPage` WHEN that subcommand's help or usage is rendered THEN the default layout is restored for it and the group's settings are not passed to its page (its page's `settings` contain only the subcommand's own `custom_help_settings`). For example with `@cli.command(custom_help=click.HelpPage)` on a function `status` with docstring `Show the status.`, `cli status --help` prints exactly `"Usage: cli status [OPTIONS]\n\n  Show the status.\n\nOptions:\n  --help  Show this message and exit.\n"` with exit code 0. Sibling subcommands without their own `custom_help` still use the group's page.
- **R10.** GIVEN a command whose context class sets `formatter_class = F` (a `click.HelpFormatter` subclass) and that is created with `context_settings={"terminal_width": 60}` and a `custom_help` page WHEN help or usage is rendered THEN the `formatter` argument received by the page's `format_help`, `format_usage` and section methods is the object returned by `ctx.make_formatter()`: an instance of `F` with `formatter.width == 60`. Example: `F.write_heading(self, heading)` calls `super().write_heading(heading.upper())`, a `click.Context` subclass sets `formatter_class = F`, a `click.Command` subclass sets `context_class` to it, and a command named `cli` with no help text and no parameters is created with that class and `custom_help=click.HelpPage`; `--help` then prints exactly `"Usage: cli [OPTIONS]\n\nOPTIONS:\n  --help  Show this message and exit.\n"`.
- **R11.** GIVEN a `click.Command` subclass that overrides a section method, for example `format_options(self, ctx, formatter)` doing `formatter.write("CUSTOM OPTIONS\n")`, used for a command named `cli` with no help text, created with `custom_help=click.HelpPage` (or resolving to any page that does not override that section) and `context_settings={"terminal_width": 80}` WHEN help is rendered THEN the command's override is still used for that section: `--help` prints exactly `"Usage: cli [OPTIONS]\nCUSTOM OPTIONS\n"`. When a page is resolved for a command, an override of `format_help` on the Command subclass is NOT called by `get_help` (the page's `format_help` is used instead); when no page is resolved it is called exactly as before. Direct calls to `cmd.format_help(ctx, formatter)` and `cmd.format_usage(ctx, formatter)` never consult the page: they write the same text as before this feature even when `custom_help` is set.
- **R12.** GIVEN a `custom_help` value that is not `None` and is not a class deriving from `click.HelpPage` (for example `custom_help=dict`, `custom_help="HelpPage"` or `custom_help=object()`) WHEN a command or group is constructed with it (directly or through a decorator, at decoration time) THEN a `TypeError` is raised immediately, before any help is rendered, with the exact message `'custom_help' must be a subclass of 'HelpPage'.`

## Public interface

- `class HelpPage:
    def __init__(self, command: click.Command, ctx: click.Context, **settings: typing.Any) -> None`: New public class, importable as `click.HelpPage`. Represents the help page of one command in one context. The base constructor stores three attributes: `command` (the command being rendered), `ctx` (its context) and `settings` (a dict of the keyword settings, `{}` when none). Users subclass it and override `format_help`, `format_usage` or the section methods. A subclass may override `__init__` to declare explicit keyword settings as long as it accepts `(command, ctx, **keywords)`. With no overrides the rendered output is identical to Click's default help.
- `def format_usage(self, formatter: click.HelpFormatter) -> None`: Writes the usage line into the formatter. Base implementation calls `self.command.format_usage(self.ctx, formatter)`. Used for `get_usage()` (and so for the usage line above usage errors) and called first by the base `format_help`.
- `def format_help(self, formatter: click.HelpFormatter) -> None`: Writes the whole help page into the formatter. Base implementation calls, in order, `self.format_usage(formatter)`, `self.format_help_text(formatter)`, `self.format_arguments(formatter)`, `self.format_options(formatter)`, `self.format_epilog(formatter)`. It never calls the command's own `format_help`.
- `def format_help_text(self, formatter: click.HelpFormatter) -> None`: Writes the command's help text section. Base implementation calls `self.command.format_help_text(self.ctx, formatter)`.
- `def format_arguments(self, formatter: click.HelpFormatter) -> None`: Writes the positional arguments section. Base implementation calls `self.command.format_arguments(self.ctx, formatter)`.
- `def format_options(self, formatter: click.HelpFormatter) -> None`: Writes the options section. Base implementation calls `self.command.format_options(self.ctx, formatter)`; for a group this also writes the `Commands:` listing, as the group's own method does today.
- `def format_epilog(self, formatter: click.HelpFormatter) -> None`: Writes the epilog section. Base implementation calls `self.command.format_epilog(self.ctx, formatter)`.
- `click.Command(name, context_settings=None, callback=None, params=None, help=None, epilog=None, short_help=None, options_metavar="[OPTIONS]", add_help_option=True, no_args_is_help=False, hidden=False, deprecated=False, custom_help: type[click.HelpPage] | None = None, custom_help_settings: collections.abc.Mapping[str, typing.Any] | None = None)`: Two new optional keyword parameters, added after the existing ones. Because groups and decorators forward keywords, they are also accepted by `click.Group(...)`, `click.CommandCollection(...)`, `@click.command(...)`, `@click.group(...)`, `@group.command(...)` and `@group.group(...)`. `custom_help` selects the page class for this command and, through the context chain, for subcommands that do not set their own. `custom_help_settings` supplies keyword settings passed to the page constructor. A `custom_help` that is not `None` and not a `HelpPage` subclass raises `TypeError("'custom_help' must be a subclass of 'HelpPage'.")` at construction.
- `custom_help: type[click.HelpPage] | None`: Instance attribute holding the page class given to the constructor, `None` when not given. Read at render time, so assigning it later affects subsequent help output.
- `custom_help_settings: collections.abc.Mapping[str, typing.Any]`: Instance attribute holding the settings mapping given to the constructor; equal to `{}` when omitted or `None`. Keys are used as keyword argument names for the page constructor.

## Examples

### Example 1: Reordered sections on a single command via --help

```python
import click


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

```

Running `click.testing.CliRunner().invoke(cli, ["--help"])` gives this `result.output` (the text ends with a newline):

```text
  Greet someone.

Usage: cli [OPTIONS]

Options:
  --name TEXT  Who to greet.
  --help       Show this message and exit.
```

The exit code is 0.

### Example 2: Group page and settings inherited by a subcommand for the usage line above an error

```python
import click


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

```

Running `click.testing.CliRunner().invoke(cli, ["greet"])` gives this `result.output` (the text ends with a newline):

```text
USAGE: cli greet
Try 'cli greet --help' for help.

Error: Missing argument 'NAME'.
```

The exit code is 2.

### Example 3: Settings merged along three levels, nearest command wins

```python
import click


class Page(click.HelpPage):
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

```

Running `click.testing.CliRunner().invoke(cli, ["db", "migrate", "--help"])` gives this `result.output` (the text ends with a newline):

```text
== Database (fancy) ==
Usage: cli db migrate [OPTIONS]

Options:
  --force  Overwrite.
  --help   Show this message and exit.
```

The exit code is 0.

### Example 4: Group called without arguments shows the page-rendered help

```python
import click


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

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
Run: cli <command>

  Manage things.

Options:
  --help  Show this message and exit.

Commands:
  init    Create a project.
  status  Show the status.

See the manual for more.
```

The exit code is 2.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- A separate `format_commands` hook on the page: a group's `Commands:` listing stays part of the page's `format_options`, written by the group's own method.
- Any other way to select the page class (no class attribute such as a default page class on `Group` or `Context`, no `context_settings` key, no environment variable); only the two constructor keywords and the two instance attributes exist.
- A public helper to resolve or build the page from a context or command; the page is only observable through rendered help/usage and through the page object's own methods.
- Validating `custom_help_settings` keys or values at definition time. A setting the page constructor does not accept surfaces as the ordinary Python error from that constructor when help is rendered; it is not caught or reworded.
- Changing `to_info_dict()` output, shell completion, or the short help shown for a command in its parent's `Commands:` listing; none of these go through the page.
- Changing the signatures or default output of the existing `Command.format_*`, `get_help`, `get_usage` methods or of `HelpFormatter`; calling `Command.format_help` or `Command.format_usage` directly keeps today's behaviour and does not consult the page.
- Caching or reusing page instances between renders.
- Special handling for `CommandCollection` sources: only commands that are on the context chain are consulted when resolving the page class and settings.
- Colours, styling, paging or rich-text output in the base page.
- Documentation and changelog entries.
