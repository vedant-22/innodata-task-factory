"""Model layer: error classes and the usage-limit reset parser (no model calls)."""
import time

import pytest

from taskfactory.llm import errors


def test_429_inside_numbers_is_not_a_limit():
    assert errors.classify("Error: input_tokens 14290 exceeded budget", 1).kind == "cli_crash"


def test_real_limits_are_limits():
    for t in ["You've hit your 5-hour limit · resets 9:20am (Asia/Calcutta)", "API Error: 529 Overloaded",
              "rate_limit_error", "API Error: 429 Too Many Requests"]:
        assert errors.classify(t, 1).kind == "usage_limit", t


def test_prompt_too_long_is_not_retried():
    with pytest.raises(errors.CallFailed):
        errors.classify("Prompt is too long: 214290 tokens", 1)


def test_auth():
    assert errors.classify("Not logged in · Please run /login", 1).kind == "auth"


def test_reset_wait():
    now = time.mktime((2026, 12, 6, 9, 16, 47, 0, 0, -1))
    w = errors.reset_wait_sec("hit your 5-hour limit · resets 9:20am (Asia/Calcutta)", now)
    assert 3 * 60 < w < 6 * 60
    w = errors.reset_wait_sec("resets 2pm", now)
    assert 4.7 * 3600 < w < 4.9 * 3600
    assert errors.reset_wait_sec("no time here", now) is None
