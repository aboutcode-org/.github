#
# Copyright (c) nexB Inc. and others. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
# See http://www.apache.org/licenses/LICENSE-2.0 for the license text.
# See https://aboutcode.org for more information about nexB OSS projects.
#

"""Greet first-time contributors across aboutcode-org on their first issue and first pull request."""

import os
from datetime import datetime, timedelta, timezone
from github import Auth, Github, GithubException
from github.Issue import Issue

ORG = "aboutcode-org"
LOOKBACK_HOURS = 12
GREETING_MARKER = "<!-- first-interaction-greeting -->"
ISSUE_GREETING = (
    f"{GREETING_MARKER}\n"
    "Welcome to AboutCode! Thanks for opening your first issue.\n"
    "Please review our guidelines before getting started:\n"
)
PR_GREETING = (
    f"{GREETING_MARKER}\n"
    "Welcome to AboutCode! Thanks for your first pull request.\n"
    "Please make sure your PR follows our guidelines:\n"
)


def build_message(repo_url: str, is_pr: bool) -> str:
    """Return the welcome comment with links to contributing, community, and security pages."""
    links = (
        f"- Contributing: {repo_url}/contribute\n"
        f"- Community & Code of Conduct: {repo_url}/community\n"
        f"- Security Policy: {repo_url}/security/policy"
    )
    greeting = PR_GREETING if is_pr else ISSUE_GREETING
    return f"{greeting}{links}"


def is_first_contribution(issue: Issue, creator: str) -> bool:
    """Return True if this is the creator's first issue or first PR in the repository."""
    is_pr = issue.pull_request is not None
    for item in issue.repository.get_issues(creator=creator, state="all", sort="created", direction="asc"):
        if (item.pull_request is not None) == is_pr:
            return item.number == issue.number
    return False


def already_greeted(issue: Issue) -> bool:
    """Return True if this issue or pull request already has a greeting comment"""
    return any(GREETING_MARKER in comment.body for comment in issue.get_comments())


def main() -> None:
    # Search open issues and PRs created within the lookback window
    created_after = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
    query = f"org:{ORG} archived:false is:open created:>={created_after:%Y-%m-%dT%H:%M:%SZ}"

    github_client = Github(auth=Auth.Token(os.environ["GITHUB_TOKEN"]))
    
    for issue in github_client.search_issues(query):
        try:
            creator = issue.user.login 
            if creator.endswith("[bot]"): # Skip bots
                continue
            if not is_first_contribution(issue, creator) or already_greeted(issue):
                continue

            repo_url = issue.repository.html_url
            issue.create_comment(build_message(repo_url, is_pr=issue.pull_request is not None))
            print(f"Greeted: {issue.html_url}")
        except GithubException as error:
            print(f"Skipping {issue.html_url}: {error.status} {error.data}")


if __name__ == "__main__":
    main()
