"""Infrastructure errors. They never count as a repair attempt or a drop: the model layer waits and retries."""
from __future__ import annotations

import re


class InfraError(Exception):
    kind = "infra"


class UsageLimit(InfraError):
    kind = "usage_limit"


class AuthError(InfraError):
    kind = "auth"


class CliCrash(InfraError):
    kind = "cli_crash"


class CallTimeout(InfraError):
    kind = "timeout"


class Malformed(InfraError):
    kind = "malformed"


class ReplayMissing(Exception):
    """Replay mode found no recorded response for a call. Inside a task this marks the task diverged."""


class CallFailed(Exception):
    """A deterministic failure of one call (for example a prompt longer than the context window).
    Retrying cannot help, so it is not an infrastructure error: the task is marked failed instead."""


_LIMIT = re.compile(r"hit your [a-z0-9 -]*limit|usage limit|rate[ _]limit|limit reached|overloaded_error|"
                    r"\b(?:API Error|status|error)[: ]+(?:429|529)\b|\b(?:429|529) (?:Too Many|Overloaded)", re.I)
_TOO_LONG = re.compile(r"prompt is too long|context (?:length|window) exceeded|maximum context length|"
                       r"input length and `max_tokens` exceed", re.I)
_RESET = re.compile(r"resets (?:at )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", re.I)


def reset_wait_sec(text: str, now: float | None = None) -> int | None:
    """Seconds until the reset time named in a usage-limit message ("resets 9:20am"), local time, plus 90 s."""
    import time as _t
    m = _RESET.search(text or "")
    if not m:
        return None
    h, mi, ap = int(m.group(1)) % 12, int(m.group(2) or 0), m.group(3).lower()
    h += 12 if ap == "pm" else 0
    now = now or _t.time()
    lt = _t.localtime(now)
    target = _t.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, mi, 0, 0, 0, -1))
    if target <= now - 60:
        target += 86400
    return int(max(60, target - now + 90))
_AUTH = re.compile(r"not logged in|unauthor|invalid api key|please (log|sign) ?in|authentication_error|oauth", re.I)


def classify(text: str, returncode: int | None) -> InfraError | None:
    """Map CLI output to an infrastructure error class, or None when the call looks fine."""
    t = text or ""
    if _TOO_LONG.search(t[-4000:]):
        raise CallFailed(t[-500:])
    if _AUTH.search(t[-4000:]):
        return AuthError(t[-500:])
    if _LIMIT.search(t[-4000:]):
        return UsageLimit(t[-500:])
    if returncode not in (0, None):
        return CliCrash(f"exit {returncode}: {t[-500:]}")
    return None
