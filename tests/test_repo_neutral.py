"""Section 10: stages, gates, lanes, grader and reports never name the repository. Only adapters/ do."""
from pathlib import Path

import yaml

SRC = Path(__file__).resolve().parents[1] / "src" / "taskfactory"
ADAPTERS = Path(__file__).resolve().parents[1] / "adapters"


def repo_names():
    names = set()
    for y in ADAPTERS.glob("*.yaml"):
        d = yaml.safe_load(y.read_text())
        names.add(d["name"].lower())
        names.add(d["package"].lower())
    return names


def test_no_repository_name_in_factory_source():
    hits = []
    for p in SRC.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".sh", ".j2", ".md", ".yaml"):
            text = p.read_text(errors="replace").lower()
            for n in repo_names():
                if n in text:
                    hits.append(f"{p.relative_to(SRC)}: {n}")
    assert not hits, hits
