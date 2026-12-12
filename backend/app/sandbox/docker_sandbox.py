from __future__ import annotations

import asyncio
from pathlib import Path

from app.sandbox.base import BaseSandbox, CommandResult


class DockerSandbox(BaseSandbox):
    """Hardened Docker container sandbox with network disabled and resource limits."""

    kind = "docker"

    def __init__(
        self,
        source_repo: Path,
        image: str = "issue-solver-sandbox:latest",
        timeout_seconds: int = 30,
    ) -> None:
        super().__init__(source_repo=source_repo, timeout_seconds=timeout_seconds)
        self.image = image

    def build_docker_args(self, command: str) -> list[str]:
        return [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--memory=512m",
            "--cpus=1.0",
            "--pids-limit=128",
            "-v",
            f"{self.workspace_path}:/workspace",
            "-w",
            "/workspace",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTHONPATH=/workspace",
            self.image,
            "sh",
            "-c",
            command,
        ]

    async def run_command(
        self,
        command: str,
        timeout: int | None = None,
    ) -> CommandResult:
        effective_timeout = timeout or self.timeout_seconds
        args = self.build_docker_args(command)
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=effective_timeout,
            )
            return CommandResult(
                exit_code=proc.returncode or 0,
                stdout=stdout_bytes.decode("utf-8", errors="replace"),
                stderr=stderr_bytes.decode("utf-8", errors="replace"),
                timed_out=False,
            )
        except asyncio.TimeoutError:
            proc.kill()
            stdout_bytes, stderr_bytes = await proc.communicate()
            return CommandResult(
                exit_code=124,
                stdout=stdout_bytes.decode("utf-8", errors="replace"),
                stderr=(
                    stderr_bytes.decode("utf-8", errors="replace")
                    + f"\nDocker command timed out after {effective_timeout}s."
                ).strip(),
                timed_out=True,
            )
