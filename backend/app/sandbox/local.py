from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from app.sandbox.base import BaseSandbox, CommandResult


class LocalSandbox(BaseSandbox):
    """Isolated temporary directory copy sandbox using local subprocesses."""

    kind = "local"

    async def run_command(
        self,
        command: str,
        timeout: int | None = None,
    ) -> CommandResult:
        effective_timeout = timeout or self.timeout_seconds
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONWARNINGS"] = "ignore::DeprecationWarning"
        python_paths = [str(self.workspace_path)]
        src_dir = self.workspace_path / "src"
        if src_dir.is_dir():
            python_paths.insert(0, str(src_dir))
        env["PYTHONPATH"] = os.pathsep.join(python_paths)

        # Ensure `pytest` resolves using the active Python interpreter and skips host-only plugins.
        normalized = command.strip()
        if normalized == "pytest" or normalized.startswith("pytest "):
            normalized = f"{sys.executable} -m {normalized} -p no:asyncio"

        proc = await asyncio.create_subprocess_shell(
            normalized,
            cwd=str(self.workspace_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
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
                    + f"\nCommand timed out after {effective_timeout}s."
                ).strip(),
                timed_out=True,
            )
