from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from app.sandbox.base import BaseSandbox
from app.sandbox.docker_sandbox import DockerSandbox
from app.sandbox.local import LocalSandbox


def is_docker_available(image: str | None = None) -> bool:
    """Return True if the Docker CLI can talk to the daemon (and optional image exists)."""
    if shutil.which("docker") is None:
        return False
    try:
        info = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
        if info.returncode != 0:
            return False
        if image:
            inspect = subprocess.run(
                ["docker", "image", "inspect", image],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            return inspect.returncode == 0
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def create_sandbox(
    source_repo: Path,
    mode: str = "auto",
    docker_image: str = "issue-solver-sandbox:latest",
    timeout_seconds: int = 30,
) -> BaseSandbox:
    """Instantiate either a DockerSandbox or LocalSandbox based on mode and availability."""
    normalized = mode.strip().lower()
    if normalized == "docker":
        return DockerSandbox(
            source_repo=source_repo,
            image=docker_image,
            timeout_seconds=timeout_seconds,
        )
    if normalized == "local":
        return LocalSandbox(
            source_repo=source_repo,
            timeout_seconds=timeout_seconds,
        )
    if normalized == "auto":
        if is_docker_available(image=docker_image):
            return DockerSandbox(
                source_repo=source_repo,
                image=docker_image,
                timeout_seconds=timeout_seconds,
            )
        return LocalSandbox(
            source_repo=source_repo,
            timeout_seconds=timeout_seconds,
        )
    raise ValueError(f"Unsupported sandbox mode: {mode}")
