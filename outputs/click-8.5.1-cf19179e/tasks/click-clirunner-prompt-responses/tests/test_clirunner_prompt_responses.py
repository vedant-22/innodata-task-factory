"""Acceptance tests for ``CliRunner`` ``responses`` and ``Result.unused_responses``."""

import collections.abc
import copy
import io
import sys

import pytest

import click
from click.testing import CliRunner
from click.testing import Result

MAPPING_MESSAGE = "'responses' must be a mapping or a callable."
AGE_MESSAGE = "The response for 'Age' must be a string or a list of strings."

INVALID_CASES = [
    ("y\n", MAPPING_MESSAGE),
    ([("Name", "x")], MAPPING_MESSAGE),
    ({"Age": 42}, AGE_MESSAGE),
    ({"Age": ["1", 2]}, AGE_MESSAGE),
    ({"Age": None}, AGE_MESSAGE),
    ({"Name": "Alice", "Age": ("1", 2)}, AGE_MESSAGE),
    (
        {"it's": 7},
        "The response for \"it's\" must be a string or a list of strings.",
    ),
]
INVALID_IDS = [
    "string",
    "list-of-pairs",
    "int-value",
    "list-with-int",
    "none-value",
    "later-tuple-with-int",
    "repr-formatted-key",
]


def _name_confirm_command():
    @click.command()
    def cmd():
        name = click.prompt("Name")
        ok = click.confirm("Continue?")
        click.echo(f"{name} {ok}")

    return cmd


def _three_prompts_command():
    @click.command()
    def cmd():
        a = click.prompt("First")
        b = click.prompt("Second")
        c = click.prompt("Third")
        click.echo(a + b + c)

    return cmd


def _first_last_city_command():
    @click.command()
    def cmd():
        first = click.prompt("First name")
        last = click.prompt("Last name")
        city = click.prompt("City")
        click.echo(f"{first} {last}, {city}")

    return cmd


@pytest.mark.parametrize(
    "responses",
    [
        {"[y/N]": "y", "Name": "Alice"},
        {"[y/N]": ["y"], "Name": ["Alice"]},
    ],
    ids=["string-values", "one-item-lists"],
)
def test_mapping_answers_prompts_by_substring_of_prompt_text(responses):
    """R1: responses is consumed by the runner (no exception), keys match
    substrings of the full prompt text regardless of entry order, a visible
    prompt echoes the answer, and a string equals a one-item list."""
    result = CliRunner().invoke(_name_confirm_command(), responses=responses)
    assert result.exception is None
    assert result.output == "Name: Alice\nContinue? [y/N]: y\nAlice True\n"
    assert result.exit_code == 0
    assert result.unused_responses == []


def test_responses_keyword_not_forwarded_but_other_extras_are():
    """R1: the responses keyword is never forwarded to Command.main(), while
    other extra keyword arguments still reach main() as before."""
    received = []

    class RecordingCommand(click.Command):
        def main(self, *args, **kwargs):
            received.append((args, dict(kwargs)))
            return super().main(*args, **kwargs)

    @click.command(cls=RecordingCommand)
    def cmd():
        return click.prompt("Name")

    result = CliRunner().invoke(
        cmd, responses={"Name": "Alice"}, standalone_mode=False
    )
    assert result.exception is None
    assert result.exit_code == 0
    assert result.return_value == "Alice"
    assert result.output == "Name: Alice\n"
    assert len(received) == 1
    assert "responses" not in received[0][1]
    assert result.unused_responses == []


@pytest.mark.parametrize(
    "answers",
    [["abc", "42"], ("abc", "42")],
    ids=["list", "tuple"],
)
def test_answers_consumed_front_to_back_on_reprompt(answers):
    """R2: answers of a sequence are consumed front to back, so the re-prompt
    after a conversion error receives the second answer."""

    @click.command()
    @click.option("--age", prompt=True, type=int)
    def cmd(age):
        click.echo(f"age={age}")

    result = CliRunner().invoke(cmd, responses={"Age": answers})
    assert result.output == (
        "Age: abc\nError: 'abc' is not a valid integer.\nAge: 42\nage=42\n"
    )
    assert result.exit_code == 0
    assert result.unused_responses == []


def test_hidden_and_confirmation_prompts_matched_on_own_text():
    """R3: hidden prompts and confirmation re-prompts are matched on their own
    text, and a hidden prompt writes only its text and a newline."""

    @click.command()
    @click.password_option()
    def cmd(password):
        click.echo(f"pw={password}")

    result = CliRunner().invoke(
        cmd,
        responses={
            "Password": ["one", "two"],
            "Repeat for confirmation": ["oops", "two"],
        },
    )
    assert result.output == (
        "Password: \n"
        "Repeat for confirmation: \n"
        "Error: The two entered values do not match.\n"
        "Password: \n"
        "Repeat for confirmation: \n"
        "pw=two\n"
    )
    assert result.exit_code == 0
    assert result.unused_responses == []


def test_unanswered_prompt_reads_next_input_line():
    """R4: a prompt without a scripted answer reads the next input line, and a
    scripted answer consumes nothing from input."""
    result = CliRunner().invoke(
        _three_prompts_command(), responses={"Second": "B"}, input="A\nC\n"
    )
    assert result.output == "First: A\nSecond: B\nThird: C\nABC\n"
    assert result.exit_code == 0


def test_unanswered_prompt_aborts_when_input_runs_out():
    """R4: a prompt with neither a scripted answer nor an input line aborts as
    it does today."""
    result = CliRunner().invoke(
        _three_prompts_command(), responses={"Second": "B"}, input="A\n"
    )
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stdout == "First: A\nSecond: B\nThird: "
    assert result.stderr == "Aborted!\n"


def test_entries_tried_in_order_skipping_exhausted_and_empty_key_matches_all():
    """R5: the first matching entry with an answer left wins, exhausted entries
    are skipped, and the empty key matches every prompt."""
    result = CliRunner().invoke(
        _first_last_city_command(),
        responses={"name": "Ada", "Last": "Lovelace", "": "London"},
    )
    assert result.output == (
        "First name: Ada\nLast name: Lovelace\nCity: London\nAda Lovelace, London\n"
    )
    assert result.unused_responses == []


def test_earlier_key_wins_and_matching_is_case_sensitive():
    """R5: an earlier key with answers left wins over a later matching key, and
    matching is case-sensitive so an unmatched prompt reads input."""
    result = CliRunner().invoke(
        _first_last_city_command(),
        responses={"name": ["Ada", "Lovelace"], "Last": "X", "city": "Paris"},
        input="London\n",
    )
    assert result.output == (
        "First name: Ada\nLast name: Lovelace\nCity: London\nAda Lovelace, London\n"
    )
    assert result.unused_responses == ["Last", "city"]


@pytest.mark.parametrize(
    "name_answer",
    ["Alice", "Alice\n", "Alice\r\n"],
    ids=["plain", "lf", "crlf"],
)
def test_trailing_newlines_stripped_and_empty_answer_takes_default(name_answer):
    """R6: trailing CR/LF are stripped from an answer, and the empty string is
    a consumed answer that selects the prompt's default."""

    @click.command()
    def cmd():
        name = click.prompt("Name")
        size = click.prompt("Size", default="M")
        click.echo(f"{name} {size}")

    result = CliRunner().invoke(cmd, responses={"Name": name_answer, "Size": ""})
    assert result.output == "Name: Alice\nSize [M]: \nAlice M\n"
    assert result.exit_code == 0
    assert result.unused_responses == []


def test_callable_responses_called_once_per_prompt_with_none_fallback():
    """R7: a callable is called once per prompt with the prompt text as its
    only positional argument, a string (including "") is the answer, None
    falls back to input, and unused_responses is []."""
    seen = []

    def answer(text, /):
        seen.append(text)
        if "(red, blue)" in text:
            return "blue"
        if text == "Submit? [Y/n]: ":
            return ""
        return None

    @click.command()
    def cmd():
        color = click.prompt("Favorite color", type=click.Choice(["red", "blue"]))
        size = click.prompt("Size", default="M")
        ok = click.confirm("Submit?", default=True)
        click.echo(f"{color} {size} {ok}")

    result = CliRunner().invoke(cmd, responses=answer, input="L\n")
    assert seen == ["Favorite color (red, blue): ", "Size [M]: ", "Submit? [Y/n]: "]
    assert result.output == (
        "Favorite color (red, blue): blue\nSize [M]: L\nSubmit? [Y/n]: \nblue L True\n"
    )
    assert result.exit_code == 0
    assert result.unused_responses == []


@pytest.mark.parametrize("color", [False, True], ids=["color-off", "color-on"])
def test_prompt_text_ansi_codes_follow_color_setting(color):
    """R1, R7: with color=False the prompt text has ANSI codes removed, with
    color=True they are still part of it."""
    styled = click.style("Name", fg="red")
    seen = []

    def answer(text):
        seen.append(text)
        return "Alice"

    @click.command()
    def cmd():
        value = click.prompt(styled)
        click.echo(f"value={value}")

    result = CliRunner().invoke(cmd, responses=answer, color=color)
    expected_text = f"{styled}: " if color else "Name: "
    assert seen == [expected_text]
    assert "value=Alice\n" in result.output
    assert result.exit_code == 0


def test_unused_responses_lists_leftover_keys_and_mapping_is_not_modified():
    """R8: unused_responses lists keys with answers left in iteration order,
    the caller's mapping and lists are untouched, and a repeat invoke gives
    the same result."""

    @click.command()
    @click.option("--name", prompt=True)
    @click.option("--age", prompt=True, type=int)
    def greet(name, age):
        click.echo(f"{name} is {age}")

    d = {"Name": "Alice", "Age": ["abc", "42", "99"], "Token": [], "City": ("x",)}
    original = copy.deepcopy(d)
    age_list = d["Age"]
    expected = (
        "Name: Alice\nAge: abc\nError: 'abc' is not a valid integer.\n"
        "Age: 42\nAlice is 42\n"
    )
    runner = CliRunner()

    first = runner.invoke(greet, responses=d)
    assert first.output == expected
    assert isinstance(first.unused_responses, list)
    assert first.unused_responses == ["Age", "City"]
    assert d == original
    assert d["Age"] is age_list
    assert age_list == ["abc", "42", "99"]

    second = runner.invoke(greet, responses=d)
    assert second.output == expected
    assert second.unused_responses == ["Age", "City"]
    assert d == original


@pytest.mark.parametrize("pass_none", [False, True], ids=["omitted", "none"])
def test_unused_responses_empty_without_responses(pass_none):
    """R8: when responses is omitted or None, prompts read input as before and
    unused_responses is []."""

    @click.command()
    @click.option("--name", prompt=True)
    def cmd(name):
        click.echo(f"name={name}")

    kwargs = {"responses": None} if pass_none else {}
    result = CliRunner().invoke(cmd, input="Bob\n", **kwargs)
    assert result.output == "Name: Bob\nname=Bob\n"
    assert result.exit_code == 0
    assert result.unused_responses == []


def test_result_constructor_stores_unused_responses_as_list():
    """R8: Result accepts an optional unused_responses iterable and stores it as
    a list, [] when omitted or None."""
    runner = CliRunner()

    plain = Result(runner, b"", b"", b"", None, 0, None)
    assert plain.unused_responses == []

    explicit_none = Result(
        runner, b"", b"", b"", None, 0, None, exc_info=None, unused_responses=None
    )
    assert explicit_none.unused_responses == []

    from_tuple = Result(
        runner, b"", b"", b"", None, 0, None, unused_responses=("Age", "City")
    )
    assert isinstance(from_tuple.unused_responses, list)
    assert from_tuple.unused_responses == ["Age", "City"]

    from_generator = Result(
        runner, b"", b"", b"", None, 0, None, unused_responses=(k for k in ["Token"])
    )
    assert isinstance(from_generator.unused_responses, list)
    assert from_generator.unused_responses == ["Token"]


@pytest.mark.parametrize(
    ("env_value", "expected_output", "expected_unused"),
    [
        ("Bob", "name=Bob\n", ["Name"]),
        (None, "Name: Alice\nname=Alice\n", []),
    ],
    ids=["envvar-set", "envvar-unset"],
)
def test_envvar_value_skips_prompt_and_answer_is_unused(
    env_value, expected_output, expected_unused
):
    """R9: an option filled from its envvar shows no prompt and its scripted
    answer is reported unused; without the envvar the answer is used."""

    @click.command()
    @click.option("--name", prompt=True, envvar="GREET_NAME")
    def cmd(name):
        click.echo(f"name={name}")

    result = CliRunner().invoke(
        cmd, env={"GREET_NAME": env_value}, responses={"Name": "Alice"}
    )
    assert result.output == expected_output
    assert result.unused_responses == expected_unused


def test_unused_reported_when_invocation_aborts():
    """R4, R8, R9: a single string answers once, the retry aborts on exhausted
    input, and unused_responses is still set for a failing invocation."""

    @click.command()
    @click.option("--name", prompt=True, envvar="GREET_NAME")
    @click.option("--age", prompt=True, type=int)
    def greet(name, age):
        click.echo(f"{name} is {age}")

    result = CliRunner().invoke(
        greet,
        env={"GREET_NAME": "Bob"},
        responses={"Name": "Alice", "Age": "abc"},
    )
    assert result.stdout == "Age: abc\nError: 'abc' is not a valid integer.\nAge: "
    assert result.stderr == "Aborted!\n"
    assert result.exit_code == 1
    assert result.unused_responses == ["Name"]


def test_err_prompt_writes_scripted_answer_to_stderr():
    """R10: a prompt with err=True writes its text and the scripted answer to
    stderr, like an answer read from input."""

    @click.command()
    def cmd():
        token = click.prompt("Token", err=True)
        click.echo(f"token={token}")

    result = CliRunner().invoke(cmd, responses={"Token": "abc"})
    assert result.stderr == "Token: abc\n"
    assert result.stdout == "token=abc\n"


def test_isolation_answers_prompts_from_responses():
    """R11: isolation(responses=...) answers click.prompt and click.confirm and
    echoes the answers into the captured stdout bytes."""
    runner = CliRunner()
    with runner.isolation(responses={"Name": "Alice", "Sure": "y"}) as (
        out,
        err,
        mixed,
    ):
        name = click.prompt("Name")
        sure = click.confirm("Sure?")
        sys.stdout.flush()
        data = out.getvalue()
    assert name == "Alice"
    assert sure is True
    assert data == b"Name: Alice\nSure? [y/N]: y\n"


def test_isolation_falls_back_to_input_and_yields_byte_streams():
    """R11: inside isolation an unmatched prompt reads input, and the yielded
    value is still a 3-tuple of byte streams."""
    runner = CliRunner()
    with runner.isolation(input="Bob\n", responses={"Sure": "y"}) as streams:
        name = click.prompt("Name")
        sure = click.confirm("Sure?")
        sys.stdout.flush()
        data = streams[0].getvalue()
    assert isinstance(streams, tuple)
    assert len(streams) == 3
    assert all(isinstance(stream, io.BytesIO) for stream in streams)
    assert name == "Bob"
    assert sure is True
    assert data == b"Name: Bob\nSure? [y/N]: y\n"


@pytest.mark.parametrize(("responses", "message"), INVALID_CASES, ids=INVALID_IDS)
def test_invoke_rejects_invalid_responses_before_running(responses, message):
    """R12: invoke raises TypeError with the stated message before the command
    runs, even with catch_exceptions=True, checks all values up front, and
    leaves the standard streams untouched."""
    ran = []

    @click.command()
    def cmd():
        ran.append(True)

    runner = CliRunner(catch_exceptions=True)
    before = (sys.stdin, sys.stdout, sys.stderr)
    try:
        with pytest.raises(TypeError) as excinfo:
            runner.invoke(cmd, responses=responses, catch_exceptions=True)
        after = (sys.stdin, sys.stdout, sys.stderr)
    finally:
        sys.stdin, sys.stdout, sys.stderr = before
    assert str(excinfo.value) == message
    assert ran == []
    assert after[0] is before[0]
    assert after[1] is before[1]
    assert after[2] is before[2]


@pytest.mark.parametrize(("responses", "message"), INVALID_CASES, ids=INVALID_IDS)
def test_isolation_rejects_invalid_responses_on_enter(responses, message):
    """R12: entering isolation with invalid responses raises the same TypeError
    with the same message."""
    runner = CliRunner()
    entered = []
    saved = (sys.stdin, sys.stdout, sys.stderr)
    try:
        with pytest.raises(TypeError) as excinfo:
            with runner.isolation(responses=responses):
                entered.append(True)
    finally:
        sys.stdin, sys.stdout, sys.stderr = saved
    assert str(excinfo.value) == message
    assert entered == []


def test_callable_mapping_is_treated_as_mapping():
    """R1, R8: any collections.abc.Mapping is used as a mapping (checked before
    callability), so a callable mapping is matched by key and never called."""
    calls = []

    class CallableMapping(collections.abc.Mapping):
        def __init__(self, data):
            self._data = dict(data)

        def __getitem__(self, key):
            return self._data[key]

        def __iter__(self):
            return iter(self._data)

        def __len__(self):
            return len(self._data)

        def __call__(self, text):
            calls.append(text)
            return "from-call"

    @click.command()
    def cmd():
        value = click.prompt("Name")
        click.echo(f"got={value}")

    responses = CallableMapping({"Name": "Alice", "Extra": "z"})
    result = CliRunner().invoke(cmd, responses=responses)
    assert result.output == "Name: Alice\ngot=Alice\n"
    assert result.exit_code == 0
    assert calls == []
    assert result.unused_responses == ["Extra"]


def test_echo_stdin_shows_scripted_answer_once():
    """R1: with CliRunner(echo_stdin=True) a scripted answer still appears
    exactly once after its prompt."""

    @click.command()
    def cmd():
        name = click.prompt("Name")
        city = click.prompt("City")
        click.echo(f"{name} {city}")

    result = CliRunner(echo_stdin=True).invoke(
        cmd, responses={"Name": "Alice", "City": "Paris"}
    )
    assert result.output == "Name: Alice\nCity: Paris\nAlice Paris\n"
    assert result.exit_code == 0


def test_hidden_confirm_and_unmatched_prompt_with_unused_key():
    """R3, R4, R8: password and confirm prompts are answered by key, an
    unmatched prompt reads input, and a key that never matched is reported
    unused."""

    @click.command()
    @click.option("--user", prompt=True)
    @click.password_option()
    def login(user, password):
        if click.confirm("Save credentials?"):
            click.echo(f"saved {user}:{password}")

    result = CliRunner().invoke(
        login,
        input="bob\n",
        responses={
            "Password": "s3cret",
            "Repeat for confirmation": "s3cret",
            "Save": "y",
            "Token": "t0ken",
        },
    )
    assert result.output == (
        "User: bob\n"
        "Password: \n"
        "Repeat for confirmation: \n"
        "Save credentials? [y/N]: y\n"
        "saved bob:s3cret\n"
    )
    assert result.exit_code == 0
    assert result.unused_responses == ["Token"]
