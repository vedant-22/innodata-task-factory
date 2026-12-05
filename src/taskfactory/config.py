"""Loads factory.yaml and an adapter yaml. Nothing outside adapters/ names a repository."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .util import ROOT


@dataclass
class Adapter:
    name: str
    repo_url: str
    repo_slug: str
    base_commit: str
    base_ref: str
    license: str
    language: str
    runner: str
    package: str
    base_image: str
    system_packages: list[str]
    install: str
    constraints: dict[str, str]
    source_paths: list[str]
    test_dir: str
    feature_test_pattern: str
    timeouts: dict[str, int]
    novelty_refs: dict[str, str]
    repository_rules: list[str]
    banned_test_calls: list[str]
    maintainers: list[str]
    excluded_issues: list[int]
    phases: str
    demand_snapshot: str
    pr_snapshot: str
    path: Path = field(default=None)
    extra: dict = field(default_factory=dict)

    @property
    def base8(self) -> str:
        return self.base_commit[:8]

    @property
    def artifact_path(self) -> str:
        return "/app/" + self.source_paths[0]

    def constraints_txt(self) -> str:
        return "".join(f"{k}=={v}\n" for k, v in self.constraints.items())


def load_adapter(path: str | Path) -> Adapter:
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    data = yaml.safe_load(path.read_text())
    known = set(Adapter.__dataclass_fields__) - {"path", "extra"}
    extra = {k: v for k, v in data.items() if k not in known}
    kwargs = {k: v for k, v in data.items() if k in known}
    for k in ("constraints",):
        kwargs[k] = {str(a): str(b) for a, b in kwargs[k].items()}
    return Adapter(**kwargs, path=path, extra=extra)


def load_factory(path: str | Path = "factory.yaml") -> dict:
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    return yaml.safe_load(path.read_text())
