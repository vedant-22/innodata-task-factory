# CliRunner: answer prompts by prompt text with a `responses` argument and report unused answers

## Background

People who test interactive commands with the test runner can only feed prompts through the `input` stream, where answers are tied to prompts purely by line order. Adding, removing or reordering a prompt silently shifts every later answer, and nothing in the test says which answer belongs to which question. This feature lets a test script the answers by prompt text: `CliRunner.invoke` and `CliRunner.isolation` accept a `responses` argument that is either a mapping from a substring of the prompt text to one answer or a list of answers, or a callable that receives the prompt text. Scripted answers are echoed into the captured output exactly like typed lines, prompts without a scripted answer still read from `input`, and the `Result` gains `unused_responses` so a test can assert that every scripted prompt really appeared. Because `invoke` already accepts arbitrary extra keyword arguments and hands them to the command's `main()`, a `responses` keyword is not rejected at the call today: it is forwarded, fails inside the command as an unexpected argument and that failure is reported in the result (exit code 1, no output); with this feature the runner consumes that keyword itself, and this is the only existing behaviour that changes. Invocations that do not pass `responses` behave exactly as before.

## Requirements

- **R1.** GIVEN a command whose body runs `name = click.prompt("Name")`, then `ok = click.confirm("Continue?")`, then `click.echo(f"{name} {ok}")` WHEN it is run with `CliRunner().invoke(cmd, responses={"[y/N]": "y", "Name": "Alice"})` and no `input` THEN the `responses` keyword is consumed by the runner and is not forwarded to `Command.main()` (so `result.exception is None`), every prompt is answered by the entry whose key is a substring of its full prompt text (`"Name: "` and `"Continue? [y/N]: "`), independent of the order of the entries, and a visible prompt writes its prompt text followed by the answer and `"\n"`: `result.output == "Name: Alice\nContinue? [y/N]: y\nAlice True\n"`, `result.exit_code == 0`, `result.unused_responses == []`. A plain string value is exactly one answer (the same as a one-item list).
- **R2.** GIVEN a command with `@click.option("--age", prompt=True, type=int)` that echoes `f"age={age}"` WHEN it is invoked with `responses={"Age": ["abc", "42"]}` and no `input` THEN the answers of the list are consumed front to back, one per prompt whose text contains the key, so the re-prompt after the conversion error receives the second answer: `result.output == "Age: abc\nError: 'abc' is not a valid integer.\nAge: 42\nage=42\n"`, `result.exit_code == 0`, `result.unused_responses == []`.
- **R3.** GIVEN a command with `@click.password_option()` that echoes `f"pw={password}"` WHEN it is invoked with `responses={"Password": ["one", "two"], "Repeat for confirmation": ["oops", "two"]}` and no `input` THEN hidden prompts and confirmation re-prompts are matched on their own prompt text (`"Password: "`, `"Repeat for confirmation: "`) like any other prompt, and a hidden prompt writes its prompt text followed by `"\n"` and never the answer: `result.output == "Password: \nRepeat for confirmation: \nError: The two entered values do not match.\nPassword: \nRepeat for confirmation: \npw=two\n"`, `result.exit_code == 0`, `result.unused_responses == []`.
- **R4.** GIVEN a command whose body runs `a = click.prompt("First")`, `b = click.prompt("Second")`, `c = click.prompt("Third")`, `click.echo(a + b + c)` WHEN it is invoked with `responses={"Second": "B"}` and `input="A\nC\n"` THEN a prompt without a scripted answer takes the next unread line of `input` exactly as it does without `responses`, and a prompt answered from `responses` consumes nothing from `input`: `result.output == "First: A\nSecond: B\nThird: C\nABC\n"`, `result.exit_code == 0`. WHEN the same command is invoked with `responses={"Second": "B"}` and `input="A\n"` THEN the third prompt has neither a scripted answer nor an input line and aborts exactly as a prompt does today when `input` runs out: `result.exit_code == 1`, `isinstance(result.exception, SystemExit)`, `result.stdout == "First: A\nSecond: B\nThird: "`, `result.stderr == "Aborted!\n"`.
- **R5.** GIVEN a command whose body runs `first = click.prompt("First name")`, `last = click.prompt("Last name")`, `city = click.prompt("City")`, `click.echo(f"{first} {last}, {city}")` WHEN it is invoked with `responses={"name": "Ada", "Last": "Lovelace", "": "London"}` THEN for each prompt the entries are tried in the mapping's iteration order and the first entry whose key is a case-sensitive substring of the prompt text (`key in text`) and that still has an unconsumed answer supplies the answer; entries with no answer left are skipped, and the empty key matches every prompt: `result.output == "First name: Ada\nLast name: Lovelace\nCity: London\nAda Lovelace, London\n"` and `result.unused_responses == []`. WHEN it is invoked with `responses={"name": ["Ada", "Lovelace"], "Last": "X", "city": "Paris"}` and `input="London\n"` THEN `"Last name: "` is answered by the earlier key `"name"`, `"city"` does not match `"City: "` so that prompt reads `input`; `result.output` is the same string as before and `result.unused_responses == ["Last", "city"]`.
- **R6.** GIVEN a command whose body runs `name = click.prompt("Name")`, `size = click.prompt("Size", default="M")`, `click.echo(f"{name} {size}")` WHEN it is invoked with `responses={"Name": "Alice\n", "Size": ""}` THEN trailing `"\r"` and `"\n"` characters are stripped from an answer before it is used (as for a line of `input`; `"Alice"`, `"Alice\n"` and `"Alice\r\n"` are equivalent), and the empty string is a valid answer that acts as an empty line, so the prompt's default is taken and the answer counts as consumed: `result.output == "Name: Alice\nSize [M]: \nAlice M\n"`, `result.exit_code == 0`, `result.unused_responses == []`.
- **R7.** GIVEN a command whose body runs `color = click.prompt("Favorite color", type=click.Choice(["red", "blue"]))`, `size = click.prompt("Size", default="M")`, `ok = click.confirm("Submit?", default=True)`, `click.echo(f"{color} {size} {ok}")`, and a function `answer(text)` that appends `text` to a list `seen` and returns `"blue"` if `"(red, blue)" in text`, `""` if `text == "Submit? [Y/n]: "`, otherwise `None` WHEN the command is invoked with `responses=answer, input="L\n"` THEN the callable is called exactly once per prompt, in order, with the prompt text as its only positional argument (`seen == ["Favorite color (red, blue): ", "Size [M]: ", "Submit? [Y/n]: "]`); a returned string (including `""`) is the answer and `None` makes the prompt fall back to `input`: `result.output == "Favorite color (red, blue): blue\nSize [M]: L\nSubmit? [Y/n]: \nblue L True\n"`, `result.exit_code == 0`, and `result.unused_responses == []` (always `[]` for a callable).
- **R8.** GIVEN a command with `@click.option("--name", prompt=True)` and `@click.option("--age", prompt=True, type=int)` (in that order) that echoes `f"{name} is {age}"`, and `d = {"Name": "Alice", "Age": ["abc", "42", "99"], "Token": [], "City": ("x",)}` WHEN it is invoked with `responses=d` THEN `result.unused_responses == ["Age", "City"]`: a `list` of the keys, in the mapping's iteration order, that still have at least one unconsumed answer when the invocation ends (fully consumed entries and entries with an empty list are not listed; the attribute is set whatever the exit code). `d` and the lists inside it are not modified (`d` still equals its original value), and a second `invoke` with the same `d` produces the same `output` (`"Name: Alice\nAge: abc\nError: 'abc' is not a valid integer.\nAge: 42\nAlice is 42\n"`) and the same `unused_responses`. When `responses` is omitted or `None`, `result.unused_responses == []`.
- **R9.** GIVEN a command with `@click.option("--name", prompt=True, envvar="GREET_NAME")` that echoes `f"name={name}"` WHEN it is invoked with `env={"GREET_NAME": "Bob"}, responses={"Name": "Alice"}` THEN the option takes its value from the environment variable, no prompt is shown, and the scripted answer is reported as unused: `result.output == "name=Bob\n"` and `result.unused_responses == ["Name"]`. WHEN the same command is invoked with `env={"GREET_NAME": None}, responses={"Name": "Alice"}` THEN `result.output == "Name: Alice\nname=Alice\n"` and `result.unused_responses == []`.
- **R10.** GIVEN a command whose body runs `token = click.prompt("Token", err=True)` then `click.echo(f"token={token}")` WHEN it is invoked with `responses={"Token": "abc"}` THEN the prompt text and the echoed scripted answer go to the same stream they go to for an answer read from `input`, which is stderr for `err=True`: `result.stderr == "Token: abc\n"` and `result.stdout == "token=abc\n"`.
- **R11.** GIVEN `runner = CliRunner()` WHEN test code runs `with runner.isolation(responses={"Name": "Alice", "Sure": "y"}) as (out, err, mixed):` and inside the block calls `name = click.prompt("Name")`, `sure = click.confirm("Sure?")`, `sys.stdout.flush()`, `data = out.getvalue()` THEN `name == "Alice"`, `sure is True` and `data == b"Name: Alice\nSure? [y/N]: y\n"`. `isolation` still yields the same 3-tuple of byte streams as before and applies the same matching, fallback-to-`input` and validation rules as `invoke`; called without `responses` it behaves exactly as before.
- **R12.** GIVEN any command WHEN `CliRunner().invoke(cmd, responses=X)` is called with an invalid `X` THEN `invoke` itself raises `TypeError` before the command runs (no `Result` is returned, also with `catch_exceptions=True`), and `sys.stdin`, `sys.stdout` and `sys.stderr` are the same objects after the call as before it. If `X` is not `None`, not a `collections.abc.Mapping` and not callable (for example `"y\n"` or `[("Name", "x")]`), the message is exactly `'responses' must be a mapping or a callable.` If `X` is a mapping with a value that is neither a `str` nor a `list` or `tuple` containing only `str` items (for example `{"Age": 42}`, `{"Age": ["1", 2]}` or `{"Age": None}`), the message is exactly `The response for 'Age' must be a string or a list of strings.` where the key is formatted with `repr()`; every value is checked up front, also for prompts that never appear. Entering `with runner.isolation(responses=X):` raises the same `TypeError` with the same message.

## Public interface

- `CliRunner.invoke(self, cli: Command, args: str | cabc.Sequence[str] | None = None, input: str | bytes | t.IO[t.Any] | None = None, env: cabc.Mapping[str, str | None] | None = None, catch_exceptions: bool | None = None, color: bool = False, responses: cabc.Mapping[str, str | cabc.Sequence[str]] | cabc.Callable[[str], str | None] | None = None, **extra: t.Any) -> Result`: Existing method of `click.testing.CliRunner` with the new optional parameter `responses`, placed directly after `color` (callers pass it by keyword). This is the opt-in: before this feature a keyword named `responses` was just one of the extra keyword arguments and was forwarded to `Command.main()`, where it failed as an unexpected keyword argument and the returned `Result` reported that failure (exit code 1, empty output). Now it is consumed by the runner and never forwarded to `Command.main()` or the context; all other extra keyword arguments are forwarded as before. `None` (default) changes nothing. Rules: (1) A 'prompt' is every single request for a line made by `click.prompt` (visible or `hide_input=True`; each retry and each confirmation re-prompt counts separately) or by `click.confirm`, whether called directly or through an option with `prompt=...`. Its 'prompt text' is the complete string that prompt writes, for example `"Name: "`, `"Size [M]: "`, `"Favorite color (red, blue): "`, `"Continue? [y/N]: "`, `"Repeat for confirmation: "`; with the default `color=False` ANSI style codes are already removed from it, with `color=True` they are still part of it. (2) Mapping (a `collections.abc.Mapping`, checked before callability): keys are `str`; a value is a `str` (one answer, same as a one-item list) or a `list`/`tuple` of `str` (answers consumed front to back). For each prompt, entries are tried in the mapping's iteration order; the first entry whose key is a case-sensitive substring of the prompt text and that still has an unconsumed answer supplies its next answer. (3) Callable: called once per prompt as `responses(text)`; a returned `str` is the answer, `None` means no answer. (4) Trailing `\r` and `\n` characters are stripped from an answer; `""` is a valid answer (an empty line). Output is written exactly as for a line read from `input`: a visible prompt writes prompt text + answer + `"\n"`, a hidden prompt writes prompt text + `"\n"` only, to the stream the prompt uses (stdout, or stderr for `err=True`). With `CliRunner(echo_stdin=True)` a scripted answer still appears exactly once. (5) A prompt without an answer behaves exactly as today: it reads the next line of `input` and aborts when `input` is exhausted. (6) The caller's mapping and its lists are never modified. (7) Invalid `responses` raise `TypeError` before the command runs, with the messages given in the requirements. The returned `Result` carries `unused_responses`.
- `CliRunner.isolation(self, input: str | bytes | t.IO[t.Any] | None = None, env: cabc.Mapping[str, str | None] | None = None, color: bool = False, responses: cabc.Mapping[str, str | cabc.Sequence[str]] | cabc.Callable[[str], str | None] | None = None) -> ContextManager[tuple[io.BytesIO, io.BytesIO, io.BytesIO]]`: Existing context manager of `click.testing.CliRunner` with the new optional parameter `responses`, placed directly after `color`. While the block is active, `click.prompt` and `click.confirm` are answered by the same rules as described for `invoke` (matching, echo, fallback to `input`, validation with `TypeError` when the context is entered). The yielded value is unchanged: the 3-tuple `(stdout, stderr, mixed output)` of byte streams.
- `Result.unused_responses: list[str]`: New attribute on `click.testing.Result`. For a mapping passed as `responses` to `CliRunner.invoke`: the keys, in the mapping's iteration order, that still had at least one unconsumed answer when the invocation ended (regardless of exit code). Always `[]` when `responses` was omitted, `None`, or a callable.
- `Result(runner: CliRunner, stdout_bytes: bytes, stderr_bytes: bytes, output_bytes: bytes, return_value: t.Any, exit_code: int, exception: BaseException | None, exc_info: ExceptionInfo | None = None, unused_responses: cabc.Iterable[str] | None = None)`: The existing constructor gains the optional trailing parameter `unused_responses`. It is stored on the instance as a `list` (`[]` when `None` is passed), so every `Result`, including ones built without the new argument, has the `unused_responses` attribute.

## Examples

### Example 1: Answers keyed on prompt text, with an invalid value first and a valid one on the retry

```python
import click
from click.testing import CliRunner


@click.command()
@click.option("--name", prompt=True)
@click.option("--age", prompt=True, type=int)
def greet(name, age):
    click.echo(f"{name} is {age}")


@click.command()
def cli():
    result = CliRunner().invoke(
        greet, responses={"Age": ["abc", "42"], "Name": "Alice"}
    )
    click.echo(result.output, nl=False)
    click.echo(f"exit={result.exit_code} unused={result.unused_responses}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
Name: Alice
Age: abc
Error: 'abc' is not a valid integer.
Age: 42
Alice is 42
exit=0 unused=[]
```

The exit code is 0.

### Example 2: Hidden prompt, confirmation re-prompt and confirm are matched; an unmatched prompt reads `input`; an unused key is reported

```python
import click
from click.testing import CliRunner


@click.command()
@click.option("--user", prompt=True)
@click.password_option()
def login(user, password):
    if click.confirm("Save credentials?"):
        click.echo(f"saved {user}:{password}")


@click.command()
def cli():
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
    click.echo(result.output, nl=False)
    click.echo(f"exit={result.exit_code} unused={result.unused_responses}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
User: bob
Password: 
Repeat for confirmation: 
Save credentials? [y/N]: y
saved bob:s3cret
exit=0 unused=['Token']
```

The exit code is 0.

### Example 3: A callable chooses the answer from the prompt text; None falls back to `input`, an empty string accepts the default

```python
import click
from click.testing import CliRunner


@click.command()
def survey():
    color = click.prompt("Favorite color", type=click.Choice(["red", "blue"]))
    size = click.prompt("Size", default="M")
    submit = click.confirm("Submit?", default=True)
    click.echo(f"{color} {size} {submit}")


def answer(text):
    if "(red, blue)" in text:
        return "blue"
    if text == "Submit? [Y/n]: ":
        return ""
    return None


@click.command()
def cli():
    result = CliRunner().invoke(survey, input="L\n", responses=answer)
    click.echo(result.output, nl=False)
    click.echo(f"exit={result.exit_code} unused={result.unused_responses}")

```

Running `click.testing.CliRunner().invoke(cli, [])` gives this `result.output` (the text ends with a newline):

```text
Favorite color (red, blue): blue
Size [M]: L
Submit? [Y/n]: 
blue L True
exit=0 unused=[]
```

The exit code is 0.

### Example 4: An environment variable skips a prompt (its answer is unused); a single string answers once, then the retry aborts. The wrapper command `cli` completes normally, so the exit code is 0; the exit code 1 of the inner `greet` invocation is the one shown in the output as `exit=1`

```python
import click
from click.testing import CliRunner


@click.command()
@click.option("--name", prompt=True, envvar="GREET_NAME")
@click.option("--age", prompt=True, type=int)
def greet(name, age):
    click.echo(f"{name} is {age}")


@click.command()
def cli():
    result = CliRunner().invoke(greet, responses={"Name": "Alice", "Age": "abc"})
    click.echo(f"stdout={result.stdout!r}")
    click.echo(f"stderr={result.stderr!r}")
    click.echo(f"exit={result.exit_code} unused={result.unused_responses}")

```

Running `click.testing.CliRunner().invoke(cli, [], env={"GREET_NAME": "Bob"})` gives this `result.output` (the text ends with a newline):

```text
stdout="Age: abc\nError: 'abc' is not a valid integer.\nAge: "
stderr='Aborted!\n'
exit=1 unused=['Name']
```

The exit code is 0.

## Repository rules

- Every existing test must keep passing.
- click keeps its import-time dependencies small (tests/test_imports.py). Import any other module inside the function that needs it.
- Do not add new dependencies.

## Not in scope

- Answering `click.getchar()`, `click.pause()`, the builtin `input()` or direct reads of `sys.stdin`: these are not prompts in the sense of this feature and keep reading from `input` as before.
- Regular expressions, glob patterns, case-insensitive or fuzzy matching: keys are plain case-sensitive substrings only.
- A runner-wide default such as `CliRunner(responses=...)`; `responses` is passed per `invoke` / `isolation` call only.
- Failing the invocation or raising automatically when scripted answers are left over; they are only reported through `Result.unused_responses`.
- Exposing unused responses to code that uses `CliRunner.isolation` directly; the yielded tuple is unchanged.
- Validating mapping keys or the callable's return value: the behaviour for non-string keys, and for a callable that returns something other than a `str` or `None` or that raises, is unspecified.
- Answers that contain line breaks other than trailing ones.
- The relative order of stdout and stderr text inside `Result.output` when a prompt aborts; only `Result.stdout`, `Result.stderr` and the exit code are specified for that case.
- Any change to how `click.prompt` and `click.confirm` behave outside the test runner, or to invocations that do not pass `responses`.
- A way to still forward a keyword argument named `responses` to `Command.main()` or to a custom context class through `invoke`; that keyword now always belongs to the runner.
- Documentation pages and changelog entries are welcome but are not checked.
