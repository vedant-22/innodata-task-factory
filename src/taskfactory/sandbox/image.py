"""The task environment image. One Dockerfile per (repo, commit), shared by every task and both lanes."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from ..config import Adapter
from ..util import ROOT, docker_lock, sha256_bytes

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
_jinja = Environment(loader=FileSystemLoader(str(TEMPLATES)), undefined=StrictUndefined,
                     keep_trailing_newline=True, autoescape=False)


def render(name: str, **ctx) -> str:
    return _jinja.get_template(name).render(**ctx)


def dockerfile(a: Adapter) -> str:
    return render("Dockerfile.j2", a=a)


def image_tag(a: Adapter, platform: str | None = None) -> str:
    h = sha256_bytes((dockerfile(a) + "\0" + a.constraints_txt()).encode())[:12]
    suffix = "" if not platform or platform.endswith("arm64") else "-" + platform.split("/")[-1]
    return f"tf-env-{a.name}:{h}{suffix}"


def write_environment(a: Adapter, env_dir: Path) -> None:
    env_dir.mkdir(parents=True, exist_ok=True)
    (env_dir / "Dockerfile").write_text(dockerfile(a))
    (env_dir / "constraints.txt").write_text(a.constraints_txt())


def image_exists(tag: str) -> bool:
    return subprocess.run(["docker", "image", "inspect", tag], capture_output=True).returncode == 0


def ensure_image(a: Adapter, platform: str | None = None, log=print) -> str:
    """Build tf-env-<repo>:<hash12> once. The hash covers the Dockerfile and the constraints."""
    tag = image_tag(a, platform)
    if image_exists(tag):
        return tag
    with tempfile.TemporaryDirectory(dir=ROOT / "work" if (ROOT / "work").exists() else None) as d:
        write_environment(a, Path(d))
        cmd = ["docker", "build", "-q", "-t", tag]
        if platform:
            cmd += ["--platform", platform]
        log(f"building image {tag}")
        with docker_lock():
            r = subprocess.run(cmd + [d], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"docker build failed for {tag}:\n{r.stderr[-3000:]}")
    return tag
