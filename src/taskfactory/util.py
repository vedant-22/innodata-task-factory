"""Small helpers shared by every stage: hashing, stable JSON, locks, paths."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("TF_CACHE", Path.home() / ".cache" / "taskfactory"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def sha256_tree(paths: list[Path], base: Path) -> str:
    """Hash of file names and contents, independent of mtime and of the absolute location."""
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: str(x.relative_to(base))):
        h.update(str(p.relative_to(base)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def dumps(obj) -> str:
    """Stable JSON: sorted keys, two-space indent, trailing newline. Byte-identical across runs."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_json(path: Path, obj) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dumps(obj))
    tmp.replace(path)
    return path


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_text(path: Path, text: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@contextlib.contextmanager
def file_lock(path: Path, what: str = ""):
    """Blocking exclusive lock. Used for Docker work (one container workload at a time) and run dirs."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as fh:
        t0 = time.time()
        fcntl.flock(fh, fcntl.LOCK_EX)
        waited = time.time() - t0
        try:
            yield waited
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def docker_lock():
    return file_lock(CACHE / "docker.lock", "docker")


def rel(path: Path) -> str:
    """Path relative to the repo root when possible, so nothing absolute leaks into outputs."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)
