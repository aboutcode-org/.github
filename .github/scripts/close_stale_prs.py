#
# Copyright (c) nexB Inc. and others. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
# See http://www.apache.org/licenses/LICENSE-2.0 for the license text.
# See https://aboutcode.org for more information about nexB OSS projects.
#

"""Warn and close stale pull requests across aboutcode-org.

A PR is warned (14 days before closure) and then closed only when:
- Open PR in a non-archived aboutcode-org repository
- Does not have the `keep-open` label
- Has a CHANGES_REQUESTED review past the warning/closure cutoff
- Has no commits pushed after that review (last_commit_at <= last_review_at)
"""

import os
from datetime import date, datetime, timedelta, timezone
from github import Auth, Github, GithubException
from github.Issue import Issue
from github.PullRequest import PullRequest

ORG = "aboutcode-org"
CUTOFF_DAYS = 100 # Total days with no new commits after CHANGES_REQUESTED before closing (warned at day 86, closed at day 100)
WARN_BEFORE_DAYS = 14 # Number of days after the warning comment before closing the PR
EXEMPT_LABEL = "keep-open"  # Label that prevents a PR from being warned or closed
EXEMPT_AUTHOR_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
AUTO_CLOSED_LABEL = "auto-closed"  # Applied when a PR is auto-closed
WARNING_MARKER = "<!-- stale-pr-warning -->"
CLOSE_MARKER = "<!-- stale-pr-auto-closed -->"
WARNING_MESSAGE = (
    f"{WARNING_MARKER}\n"
    f"This PR has had no new commits for {CUTOFF_DAYS - WARN_BEFORE_DAYS} days following requested changes. "
    f"It will be auto-closed in {WARN_BEFORE_DAYS} days unless updates are pushed."
)
CLOSE_MESSAGE = (
    f"{CLOSE_MARKER}\n"
    f"Auto-closing this PR after {CUTOFF_DAYS} days of inactivity following requested changes. "
    "Kindly feel free to push updates and reopen anytime."
)


def get_latest_review_at(pull_request: PullRequest) -> datetime | None:
    """Return the latest CHANGES_REQUESTED timestamp if no commits were pushed after it."""
    last_commit = pull_request.base.repo.get_commit(pull_request.head.sha)
    # Clamp to updated_at to ignore forged future git committer dates
    last_commit_at = min(last_commit.commit.committer.date, pull_request.updated_at)

    last_review_at = max(
        (
            review.submitted_at
            for review in pull_request.get_reviews()
            if review.state == "CHANGES_REQUESTED"
        ),
        default=None,
    )
    if last_review_at and last_commit_at <= last_review_at:
        return last_review_at


def get_warning_date(issue: Issue, last_review_at: datetime) -> date | None:
    """Return the date the warning comment was posted on or after last_review_at."""
    for comment in issue.get_comments():
        if WARNING_MARKER in comment.body and comment.created_at >= last_review_at:
            return comment.created_at.date()


def main():
    today: date = datetime.now(timezone.utc).date()
    warning_cutoff: date = today - timedelta(days=CUTOFF_DAYS - WARN_BEFORE_DAYS)
    close_cutoff: date = today - timedelta(days=CUTOFF_DAYS)
    query = (
        f"org:{ORG} archived:false is:pr is:open "
        f"review:changes-requested -label:{EXEMPT_LABEL} created:<{warning_cutoff}"
    )
    
    github_client = Github(auth=Auth.Token(os.environ["GITHUB_TOKEN"]))
    warned_urls = []
    closed_urls = []

    for issue in github_client.search_issues(query):
        if issue.raw_data.get("author_association") in EXEMPT_AUTHOR_ASSOCIATIONS:
            continue
        try:
            pull_request = issue.as_pull_request()  # Issue -> PullRequest
            last_review_at = get_latest_review_at(pull_request)
            if last_review_at is None or last_review_at.date() >= warning_cutoff:
                continue

            warned_on = get_warning_date(issue, last_review_at)
            if warned_on is None:
                issue.create_comment(WARNING_MESSAGE)
                warned_urls.append(issue.html_url)
            elif last_review_at.date() < close_cutoff and warned_on <= today - timedelta(days=WARN_BEFORE_DAYS):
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
