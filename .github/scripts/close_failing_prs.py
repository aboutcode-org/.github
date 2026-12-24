#
# Copyright (c) nexB Inc. and others. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
# See http://www.apache.org/licenses/LICENSE-2.0 for the license text.
# See https://aboutcode.org for more information about nexB OSS projects.
#

"""Warn and auto-close non-draft pull requests with failing checks when the base branch is passing.

A PR is warned (14 days before closure) and then closed only when all of the following are true:
- Open, non-draft PR in a non-archived aboutcode-org repository
- Does not have the `keep-open` label
- All CI check runs on the PR head commit have completed, and at least one failed
- The target base branch (e.g., `main` or `develop`) has no failing CI checks
- The latest commit has remained un-updated past the warning and closure thresholds
"""

import os
from datetime import datetime, timedelta, timezone
from functools import cache
from github import Auth, Github, GithubException
from github.Commit import Commit
from github.Issue import Issue

ORG = "aboutcode-org"
CUTOFF_DAYS = 15
WARN_BEFORE_DAYS = 14
EXEMPT_LABEL = "keep-open"
EXEMPT_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
AUTO_CLOSED_LABEL = "auto-closed"
FAILING_CONCLUSIONS = {"failure", "timed_out"}
WARNING_MARKER = "<!-- failing-pr-warning -->"
CLOSE_MARKER = "<!-- failing-ci-pr-auto-closed -->"
WARNING_MESSAGE = (
    f"{WARNING_MARKER}\n"
    f"This PR has had failing CI checks for {CUTOFF_DAYS - WARN_BEFORE_DAYS} days while the base branch is passing. "
    f"It will be auto-closed in {WARN_BEFORE_DAYS} day{'s' if WARN_BEFORE_DAYS != 1 else ''} "
    f"unless tests are fixed, converted to Draft, or `{EXEMPT_LABEL}` is added."
)
CLOSE_MESSAGE = (
    f"{CLOSE_MARKER}\n"
    "Auto-closing this PR because CI checks are failing while the base branch is passing.\n"
    "Kindly fix the failing tests (or convert to Draft while working on it) and reopen anytime."
)


def has_failing_checks(commit: Commit) -> bool | None:
    """Return True if any check failed, False if none failed, or None if checks are still running."""
    # GitHub Actions / GitHub App check runs
    check_runs = list(commit.get_check_runs())
    if any(run.status != "completed" for run in check_runs):
        return None
    if any(run.conclusion in FAILING_CONCLUSIONS for run in check_runs):
        return True

    # Legacy commit statuses (ReadTheDocs, DCO)
    combined_status = commit.get_combined_status()
    if combined_status.state == "pending" and combined_status.total_count > 0:
        return None
    return combined_status.state == "failure"


@cache
def is_branch_failing(github_client: Github, repo_name: str, branch: str) -> bool:
    """Return True if the branch's latest commit has failing or in-progress checks."""
    base_commit = github_client.get_repo(repo_name).get_commit(branch)
    return has_failing_checks(base_commit) is not False


def get_warning_at(issue: Issue, last_commit_at: datetime) -> datetime | None:
    """Return the timestamp of the warning comment posted on or after last_commit_at."""
    for comment in issue.get_comments():
        if WARNING_MARKER in comment.body and comment.created_at >= last_commit_at:
            return comment.created_at


def main() -> None:
    now = datetime.now(timezone.utc)
    warning_cutoff = now - timedelta(days=CUTOFF_DAYS - WARN_BEFORE_DAYS)
    close_cutoff = now - timedelta(days=CUTOFF_DAYS)

    # TODO: Add created:<{warning_cutoff:%Y-%m-%d} to filter out recent PRs server-side
    # Kept unfiltered for now so existing failing PRs are picked up on the initial backrun
    query = f"org:{ORG} archived:false is:pr is:open -is:draft -label:{EXEMPT_LABEL}"

    github_client = Github(auth=Auth.Token(os.environ["GITHUB_TOKEN"]))
    warned_urls: list[str] = []
    closed_urls: list[str] = []

    for issue in github_client.search_issues(query):
        try:
            if issue.raw_data.get("author_association") in EXEMPT_ASSOCIATIONS:
                continue
            pull_request = issue.as_pull_request()
            repo = pull_request.base.repo
            latest_commit = repo.get_commit(pull_request.head.sha)
            latest_commit_at = latest_commit.commit.committer.date

            if latest_commit_at > warning_cutoff:
                continue
            if has_failing_checks(latest_commit) is not True:
                continue

            if is_branch_failing(github_client, repo.full_name, pull_request.base.ref):
                continue

            warned_at = get_warning_at(issue, latest_commit_at)
            if warned_at is None:
                issue.create_comment(WARNING_MESSAGE)
                warned_urls.append(issue.html_url)
            elif latest_commit_at < close_cutoff and warned_at <= now - timedelta(days=WARN_BEFORE_DAYS):
                issue.create_comment(CLOSE_MESSAGE)
                issue.add_to_labels(AUTO_CLOSED_LABEL)
                issue.edit(state="closed")
                closed_urls.append(issue.html_url)
        except GithubException as error:
            print(f"Skipping {issue.html_url}: {error.status} {error.data}")

    if warned_urls:
        print("Warned PRs:")
        print("\n".join(f"  {url}" for url in warned_urls))
    else: 
        print("No PRs to warn.")
    if closed_urls:
        print("Closed PRs:")
        print("\n".join(f"  {url}" for url in closed_urls))
    else:
        print("No PRs to close.")


if __name__ == "__main__":
    main()
