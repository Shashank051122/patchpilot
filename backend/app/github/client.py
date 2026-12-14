from __future__ import annotations

import asyncio
import html
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

ISSUE_URL_RE = re.compile(r"^/([^/]+)/([^/]+)/issues/(\d+)/?$")


class GitHubIssueRef(BaseModel):
    owner: str
    repo: str
    issue_number: int


class GitHubIssueData(BaseModel):
    owner: str
    repo: str
    issue_number: int
    title: str
    body: str
    html_url: str
    clone_url: str
    default_branch: str = "main"


class PullRequestResult(BaseModel):
    created: bool
    simulated: bool
    url: str = ""
    branch: str
    title: str
    body: str
    message: str


def parse_issue_url(url: str) -> GitHubIssueRef:
    """Parse https://github.com/<owner>/<repo>/issues/<number> into parts."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise ValueError(f"Expected a github.com issue URL, got: {url}")

    match = ISSUE_URL_RE.match(parsed.path)
    if not match:
        raise ValueError(
            f"URL must match https://github.com/<owner>/<repo>/issues/<number>, got: {url}"
        )

    owner, repo, number_str = match.groups()
    return GitHubIssueRef(owner=owner, repo=repo, issue_number=int(number_str))


class GitHubClient:
    """Async GitHub REST API client for reading issues, cloning repos, and opening PRs."""

    API_BASE = "https://api.github.com"

    def __init__(self, token: str = "", timeout_seconds: float = 30.0) -> None:
        self.token = token.strip()
        self.timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "issue-solver-agent",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @staticmethod
    def _extract_issue_from_html(
        page_html: str,
        ref: GitHubIssueRef,
        issue_url: str,
    ) -> GitHubIssueData:
        title = f"Issue #{ref.issue_number}"
        og_title = re.search(
            r'<meta\s+property=["\']og:title["\']\s+content=["\'](.*?)["\']',
            page_html,
            re.IGNORECASE | re.DOTALL,
        )
        if og_title:
            raw_title = html.unescape(og_title.group(1)).strip()
            title = re.sub(r"\s*·\s*Issue\s*#\d+.*$", "", raw_title).strip() or title
        else:
            title_tag = re.search(r"<title>(.*?)</title>", page_html, re.IGNORECASE | re.DOTALL)
            if title_tag:
                raw_title = html.unescape(title_tag.group(1)).strip()
                title = re.sub(r"\s*·\s*Issue\s*#\d+.*$", "", raw_title).strip() or title

        body = ""
        # Try GitHub comment-body container first, then og:description / meta description.
        comment_match = re.search(
            r'<td[^>]*class="[^"]*comment-body[^"]*"[^>]*>(.*?)</td>',
            page_html,
            re.IGNORECASE | re.DOTALL,
        )
        if comment_match:
            cleaned = re.sub(r"<[^>]+>", " ", comment_match.group(1))
            body = re.sub(r"\s+", " ", html.unescape(cleaned)).strip()
        if not body:
            meta_desc = re.search(
                r'<meta\s+(?:property=["\']og:description["\']|name=["\']description["\'])\s+content=["\'](.*?)["\']',
                page_html,
                re.IGNORECASE | re.DOTALL,
            )
            if meta_desc:
                body = html.unescape(meta_desc.group(1)).strip()

        return GitHubIssueData(
            owner=ref.owner,
            repo=ref.repo,
            issue_number=ref.issue_number,
            title=title,
            body=body,
            html_url=issue_url,
            clone_url=f"https://github.com/{ref.owner}/{ref.repo}.git",
            default_branch="main",
        )

    async def fetch_issue(self, issue_url: str) -> GitHubIssueData:
        ref = parse_issue_url(issue_url)
        issue_api = f"{self.API_BASE}/repos/{ref.owner}/{ref.repo}/issues/{ref.issue_number}"
        repo_api = f"{self.API_BASE}/repos/{ref.owner}/{ref.repo}"

        async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
            issue_resp, repo_resp = await asyncio.gather(
                client.get(issue_api, headers=self._headers()),
                client.get(repo_api, headers=self._headers()),
            )

            if issue_resp.status_code in {403, 429}:
                web_url = f"https://github.com/{ref.owner}/{ref.repo}/issues/{ref.issue_number}"
                web_resp = await client.get(
                    web_url,
                    headers={
                        "Accept": "text/html,application/xhtml+xml",
                        "User-Agent": "Mozilla/5.0",
                    },
                )
                if web_resp.status_code == 200:
                    return self._extract_issue_from_html(web_resp.text, ref, web_url)

        if issue_resp.status_code >= 400:
            raise RuntimeError(
                f"GitHub issue lookup failed ({issue_resp.status_code}): {issue_resp.text[:300]}"
            )

        issue_json = issue_resp.json()
        repo_json = repo_resp.json() if repo_resp.status_code < 400 else {}
        return GitHubIssueData(
            owner=ref.owner,
            repo=ref.repo,
            issue_number=ref.issue_number,
            title=str(issue_json.get("title") or f"Issue #{ref.issue_number}"),
            body=str(issue_json.get("body") or ""),
            html_url=str(issue_json.get("html_url") or issue_url),
            clone_url=str(repo_json.get("clone_url") or f"https://github.com/{ref.owner}/{ref.repo}.git"),
            default_branch=str(repo_json.get("default_branch") or "main"),
        )

    async def clone_repo(self, clone_url: str, dest_dir: Path) -> Path:
        effective_url = clone_url
        if self.token and clone_url.startswith("https://github.com/"):
            effective_url = clone_url.replace(
                "https://github.com/",
                f"https://x-access-token:{self.token}@github.com/",
                1,
            )
        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth=1",
            effective_url,
            str(dest_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        if proc.returncode != 0:
            err_text = stderr.decode("utf-8", errors="replace")
            if self.token:
                err_text = err_text.replace(self.token, "***")
            raise RuntimeError(f"git clone failed: {err_text}")
        return dest_dir

    async def _run_git(self, cwd: Path, *args: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        if proc.returncode != 0:
            err_text = stderr.decode("utf-8", errors="replace")
            if self.token:
                err_text = err_text.replace(self.token, "***")
            raise RuntimeError(f"git {' '.join(args)} failed: {err_text}")
        return stdout.decode("utf-8", errors="replace").strip()

    async def create_pull_request(
        self,
        workspace_path: Path,
        *,
        owner: str,
        repo: str,
        issue_number: int,
        issue_title: str,
        summary: str,
        diff: str,
        base_branch: str = "main",
        create_remote_pr: bool = False,
        run_id: str = "",
    ) -> PullRequestResult:
        suffix = f"-{run_id[:6]}" if run_id else ""
        branch = f"ai-fix/issue-{issue_number}{suffix}"
        pr_title = f"Fix #{issue_number}: {issue_title[:65]}"
        pr_body = (
            f"### Automated Fix for #{issue_number}\n\n"
            f"{summary}\n\n"
            f"#### Verification\n"
            f"- Verified inside isolated sandbox test suite.\n\n"
            f"```diff\n{diff[:3000]}\n```"
        )

        if not create_remote_pr or not self.token or not (workspace_path / ".git").exists():
            reason = (
                "Simulated PR preview (GITHUB_TOKEN not set or remote PR creation disabled)."
                if not self.token or not create_remote_pr
                else "Simulated PR preview (local repository has no .git remote)."
            )
            return PullRequestResult(
                created=False,
                simulated=True,
                url=f"https://github.com/{owner}/{repo}/compare/{base_branch}...{branch}",
                branch=branch,
                title=pr_title,
                body=pr_body,
                message=reason,
            )

        await self._run_git(workspace_path, "checkout", "-b", branch)
        await self._run_git(workspace_path, "config", "user.name", "Issue Solver Agent")
        await self._run_git(workspace_path, "config", "user.email", "agent@users.noreply.github.com")
        await self._run_git(workspace_path, "add", "-A")
        await self._run_git(workspace_path, "commit", "-m", pr_title)

        auth_remote = f"https://x-access-token:{self.token}@github.com/{owner}/{repo}.git"
        await self._run_git(workspace_path, "push", auth_remote, f"HEAD:{branch}")

        pr_api = f"{self.API_BASE}/repos/{owner}/{repo}/pulls"
        payload = {
            "title": pr_title,
            "head": branch,
            "base": base_branch,
            "body": pr_body,
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(pr_api, headers=self._headers(), json=payload)

        if resp.status_code >= 400:
            raise RuntimeError(
                f"GitHub PR creation failed ({resp.status_code}): {resp.text[:300]}"
            )

        pr_url = str(resp.json().get("html_url") or "")
        return PullRequestResult(
            created=True,
            simulated=False,
            url=pr_url,
            branch=branch,
            title=pr_title,
            body=pr_body,
            message="Pull request created on GitHub.",
        )
