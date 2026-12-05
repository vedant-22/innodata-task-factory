"""Prompt templates live in prompts/*.md (Jinja2). Rendering is deterministic, so request hashes are stable."""
from __future__ import annotations

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .util import ROOT

_env = Environment(loader=FileSystemLoader(str(ROOT / "prompts")), undefined=StrictUndefined,
                   keep_trailing_newline=True, autoescape=False, trim_blocks=False)


def render(name: str, **ctx) -> str:
    return _env.get_template(f"{name}.md").render(**ctx)
