"""Pure rules for projects and certificates. No database or web imports."""

import ipaddress
import re
import secrets
from collections.abc import Sequence
from urllib.parse import urlsplit

PROJECT_CATEGORIES = ("python", "cpp", "web", "general")
PROJECT_DIFFICULTIES = ("beginner", "intermediate", "advanced")

SUBMITTED = "submitted"
APPROVED = "approved"
CHANGES_REQUESTED = "changes_requested"
REVIEW_OUTCOMES = (APPROVED, CHANGES_REQUESTED)

MAX_URL_CHARS = 1000
MAX_SUBMISSIONS_PER_PROJECT = 10
MAX_FEEDBACK_CHARS = 5000
MAX_CRITERIA = 20

# No 0/O/1/I/L so a code read aloud or copied by hand is not misread.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 16


# ---- submission URL ----


def validate_submission_url(url: str) -> str | None:
    """Returns a reason the link is refused, or None. Reviewers click these links, so only plain
    public https links are accepted. The server never fetches them."""
    url = url.strip()
    if not url:
        return "Add a link to your project."
    if len(url) > MAX_URL_CHARS:
        return f"The link is longer than {MAX_URL_CHARS} characters."
    if re.search(r"\s", url):
        return "The link cannot contain spaces."
    try:
        parts = urlsplit(url)
    except ValueError:
        return "That is not a valid link."
    if parts.scheme.lower() != "https":
        return "The link must start with https://"
    host = (parts.hostname or "").lower()
    if not host:
        return "That is not a valid link."
    if parts.username or parts.password:
        return "The link cannot contain a username or password."
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or host.endswith((".local", ".internal", ".localhost")) or host == "localhost":
            return "Use a public website address."
    else:
        if not ip.is_global:
            return "Use a public website address."
    return None


# ---- submission flow ----


def can_submit(existing_statuses: Sequence[str]) -> str | None:
    """A student may have one submission waiting for review. After changes are requested they may
    send a new one. After approval the project is done."""
    if APPROVED in existing_statuses:
        return "This project is already approved."
    if SUBMITTED in existing_statuses:
        return "Your last submission is still waiting for review."
    if len(existing_statuses) >= MAX_SUBMISSIONS_PER_PROJECT:
        return f"You can send at most {MAX_SUBMISSIONS_PER_PROJECT} submissions for one project."
    return None


def validate_review(current_status: str, outcome: str, feedback: str | None, reviewer_is_author: bool) -> str | None:
    if reviewer_is_author:
        return "You cannot review your own submission."
    if current_status != SUBMITTED:
        return "This submission has already been reviewed."
    if outcome not in REVIEW_OUTCOMES:
        return "Choose approved or changes_requested."
    if outcome == CHANGES_REQUESTED and not (feedback or "").strip():
        return "Tell the student what to change."
    if feedback and len(feedback) > MAX_FEEDBACK_CHARS:
        return f"Feedback is longer than {MAX_FEEDBACK_CHARS} characters."
    return None


def project_publish_blockers(slug_ok: bool, title: str, requirements_md: str, category: str, difficulty: str) -> list[str]:
    blockers = []
    if not slug_ok:
        blockers.append("The project needs a valid slug.")
    if not title.strip():
        blockers.append("The project needs a title.")
    if not requirements_md.strip():
        blockers.append("Describe what the student must build.")
    if category not in PROJECT_CATEGORIES:
        blockers.append("Choose a category.")
    if difficulty not in PROJECT_DIFFICULTIES:
        blockers.append("Choose a difficulty.")
    return blockers


def validate_criteria(items: Sequence[str]) -> str | None:
    if len(items) > MAX_CRITERIA:
        return f"Use at most {MAX_CRITERIA} criteria."
    if any(not i.strip() or len(i) > 300 for i in items):
        return "Each criterion must be 1 to 300 characters."
    return None


# ---- certificates ----


def certificate_blockers(
    *, course_published: bool, enrolled: bool, total_lessons: int, completed_lessons: int,
    quizzes_total: int, quizzes_passed: int,
) -> list[str]:
    """Why a student cannot get a certificate yet. An empty list means eligible.

    Rule: every published lesson completed and every published quiz in the course passed at least once.
    Coding exercises are not required until a sandbox exists.
    """
    reasons = []
    if not course_published:
        reasons.append("This course is not available.")
    if not enrolled:
        reasons.append("You are not enrolled in this course.")
    if total_lessons < 1:
        reasons.append("This course has no lessons yet.")
    elif completed_lessons < total_lessons:
        reasons.append(f"Complete all lessons ({completed_lessons} of {total_lessons} done).")
    if quizzes_passed < quizzes_total:
        reasons.append(f"Pass every quiz ({quizzes_passed} of {quizzes_total} passed).")
    return reasons


def new_certificate_code(rng=secrets.choice) -> str:
    """CO-XXXX-XXXX-XXXX-XXXX. 16 characters from 31 symbols is about 79 bits, so codes cannot be guessed."""
    chars = "".join(rng(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    return "CO-" + "-".join(chars[i:i + 4] for i in range(0, CODE_LENGTH, 4))


def normalize_certificate_code(raw: str) -> str | None:
    """Accepts a code typed with spaces, lower case or missing dashes. Returns None if it cannot be a code."""
    text = re.sub(r"[\s-]", "", raw.upper())
    if not text.startswith("CO"):
        return None
    body = text[2:]
    if len(body) != CODE_LENGTH or any(c not in CODE_ALPHABET for c in body):
        return None
    return "CO-" + "-".join(body[i:i + 4] for i in range(0, CODE_LENGTH, 4))
