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


_LIMIT = re.compile(r"hit your [a-z0-9 -]*limit|usage limit|rate limit|limit reached|overloaded|529|429", re.I)
_AUTH = re.compile(r"not logged in|unauthor|invalid api key|please (log|sign) ?in|authentication_error|oauth", re.I)


def classify(text: str, returncode: int | None) -> InfraError | None:
    """Map CLI output to an infrastructure error class, or None when the call looks fine."""
    t = text or ""
    if _AUTH.search(t[-4000:]):
        return AuthError(t[-500:])
    if _LIMIT.search(t[-4000:]):
        return UsageLimit(t[-500:])
    if returncode not in (0, None):
        return CliCrash(f"exit {returncode}: {t[-500:]}")
    return None
