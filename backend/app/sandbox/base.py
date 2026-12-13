from __future__ import annotations

import difflib
import os
import re
import shutil
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import BaseModel

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "dist",
    "build",
}


class CommandResult(BaseModel):
    """Result of executing a command inside a sandbox."""

    exit_code: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class BaseSandbox(ABC):
    """Isolated workspace sandbox with safe file operations and command execution."""

    kind: str = "base"

    def __init__(self, source_repo: Path, timeout_seconds: int = 30) -> None:
        self.source_repo = Path(source_repo).resolve()
        if not self.source_repo.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {self.source_repo}")

        self.timeout_seconds = timeout_seconds
        self._temp_dir = Path(tempfile.mkdtemp(prefix="issue_solver_sandbox_")).resolve()
        self.workspace_path = (self._temp_dir / "repo").resolve()
        shutil.copytree(
            self.source_repo,
            self.workspace_path,
            ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "node_modules"),
        )
        self._initial_snapshot = self._snapshot_text_files()

    def _snapshot_text_files(self) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for rel_path in self.list_files(max_files=2000):
            full_path = self.workspace_path / rel_path
            try:
                snapshot[rel_path] = full_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
        return snapshot

    def resolve_path(self, relative_path: str) -> Path:
        """Resolve a relative path safely inside the sandbox workspace."""
        cleaned = relative_path.strip() or "."
        candidate = (self.workspace_path / cleaned).resolve()
        workspace_root = self.workspace_path.resolve()
        if candidate != workspace_root and workspace_root not in candidate.parents:
            raise ValueError(f"Path escapes sandbox workspace: {relative_path}")
        return candidate

    def list_files(self, directory: str = ".", max_files: int = 200) -> list[str]:
        target_dir = self.resolve_path(directory)
        if not target_dir.is_dir():
            raise NotADirectoryError(f"Not a directory: {directory}")

        files: list[str] = []
        for root, dirs, filenames in os.walk(target_dir):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
            for filename in sorted(filenames):
                full = Path(root) / filename
                rel = full.relative_to(self.workspace_path).as_posix()
                files.append(rel)
                if len(files) >= max_files:
                    return files
        return files

    def search_code(
        self,
        query: str,
        directory: str = ".",
        max_results: int = 50,
    ) -> list[str]:
        if not query.strip():
            return []

        pattern = re.compile(re.escape(query), re.IGNORECASE)
        matches: list[str] = []

        for rel_path in self.list_files(directory=directory, max_files=1000):
            full_path = self.workspace_path / rel_path
            try:
                content = full_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            for lineno, line in enumerate(content.splitlines(), start=1):
                if pattern.search(line):
                    matches.append(f"{rel_path}:{lineno}: {line.rstrip()}")
                    if len(matches) >= max_results:
                        return matches
        return matches

    def read_file(
        self,
        path: str,
        start_line: int = 1,
        end_line: int | None = None,
    ) -> str:
        target = self.resolve_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        lines = target.read_text(encoding="utf-8").splitlines()
        start = max(1, start_line)
        default_end = min(len(lines), start + 199)
        end = default_end if end_line is None else min(len(lines), end_line)
        if start > end and lines:
            return ""

        numbered = [f"{idx}: {lines[idx - 1]}" for idx in range(start, end + 1)]
        if end < len(lines):
            numbered.append(
                f"... (showing lines {start}-{end} of {len(lines)}; pass start_line/end_line to read more)"
            )
        return "\n".join(numbered)

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        target = self.resolve_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        content = target.read_text(encoding="utf-8")
        occurrences = content.count(old_text)
        if occurrences == 0:
            raise ValueError(
                f"old_text was not found in {path}. Re-read the exact lines with read_file before editing."
            )
        if occurrences > 1:
            match_lines: list[int] = []
            search_from = 0
            while len(match_lines) < 5:
                idx = content.find(old_text, search_from)
                if idx == -1:
                    break
                match_lines.append(content[:idx].count("\n") + 1)
                search_from = idx + len(old_text)
            raise ValueError(
                f"old_text matched {occurrences} times in {path} (around lines {match_lines}); "
                "include surrounding context lines so old_text matches only once."
            )

        updated = content.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"Updated {path} successfully."

    def get_diff(self) -> str:
        """Compute unified diff of all modified or added text files inside the sandbox."""
        current = self._snapshot_text_files()
        all_paths = sorted(set(self._initial_snapshot) | set(current))
        diffs: list[str] = []

        for rel_path in all_paths:
            before = self._initial_snapshot.get(rel_path, "").splitlines(keepends=True)
            after = current.get(rel_path, "").splitlines(keepends=True)
            if before == after:
                continue
            diff_lines = difflib.unified_diff(
                before,
                after,
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
            diffs.extend(diff_lines)

        return "".join(diffs)

    @abstractmethod
    async def run_command(
        self,
        command: str,
        timeout: int | None = None,
    ) -> CommandResult:
        """Execute a shell command inside the sandbox."""

    async def cleanup(self) -> None:
        """Remove temporary sandbox workspace."""
        shutil.rmtree(self._temp_dir, ignore_errors=True)
