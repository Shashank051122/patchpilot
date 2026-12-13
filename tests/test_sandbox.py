from __future__ import annotations

from pathlib import Path

import pytest

from app.sandbox.docker_sandbox import DockerSandbox
from app.sandbox.factory import create_sandbox
from app.sandbox.local import LocalSandbox

SAMPLE_REPO = Path(__file__).resolve().parent.parent / "examples" / "sample_coupon_repo"


async def test_local_sandbox_isolation_and_path_guards() -> None:
    sandbox = LocalSandbox(SAMPLE_REPO)
    try:
        files = sandbox.list_files()
        assert "pricing.py" in files
        assert "tests/test_pricing.py" in files

        with pytest.raises(ValueError, match="escapes sandbox"):
            sandbox.resolve_path("../outside.txt")

        with pytest.raises(ValueError, match="escapes sandbox"):
            sandbox.read_file("/etc/passwd")

        # Edit inside sandbox and ensure original repo remains untouched.
        original_before = (SAMPLE_REPO / "pricing.py").read_text(encoding="utf-8")
        msg = sandbox.edit_file(
            "pricing.py",
            "    if discount_percent >= 100:\n        return price",
            "    if discount_percent == 100:\n        return 0.0",
        )
        assert "Updated pricing.py" in msg
        assert (SAMPLE_REPO / "pricing.py").read_text(encoding="utf-8") == original_before

        diff = sandbox.get_diff()
        assert "--- a/pricing.py" in diff
        assert "+++ b/pricing.py" in diff
        assert "-        return price" in diff
        assert "+        return 0.0" in diff
    finally:
        await sandbox.cleanup()


async def test_local_sandbox_search_and_read_lines() -> None:
    sandbox = LocalSandbox(SAMPLE_REPO)
    try:
        matches = sandbox.search_code("apply_discount")
        assert any(m.startswith("pricing.py:") for m in matches)

        excerpt = sandbox.read_file("pricing.py", start_line=4, end_line=7)
        assert "4: def apply_discount" in excerpt
        assert "5: " in excerpt
    finally:
        await sandbox.cleanup()


async def test_docker_sandbox_command_hardening() -> None:
    sandbox = DockerSandbox(SAMPLE_REPO, image="issue-solver-sandbox:latest")
    try:
        args = sandbox.build_docker_args("pytest -q")
        assert args[:4] == ["docker", "run", "--rm", "--network=none"]
        assert "--memory=512m" in args
        assert f"{sandbox.workspace_path}:/workspace" in args
        assert args[-3:] == ["sh", "-c", "pytest -q"]
    finally:
        await sandbox.cleanup()


async def test_create_sandbox_auto_falls_back_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.sandbox.factory.is_docker_available", lambda image=None: False)
    sandbox = create_sandbox(SAMPLE_REPO, mode="auto")
    try:
        assert isinstance(sandbox, LocalSandbox)
    finally:
        await sandbox.cleanup()


async def test_local_sandbox_adds_src_to_pythonpath(tmp_path: Path) -> None:
    repo = tmp_path / "src_repo"
    (repo / "src" / "mypkg").mkdir(parents=True)
    (repo / "src" / "mypkg" / "__init__.py").write_text("VALUE = 42\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_pkg.py").write_text(
        "from mypkg import VALUE\n\ndef test_val():\n    assert VALUE == 42\n",
        encoding="utf-8",
    )
    sandbox = LocalSandbox(repo)
    try:
        res = await sandbox.run_command("pytest -q")
        assert res.exit_code == 0
    finally:
        await sandbox.cleanup()
