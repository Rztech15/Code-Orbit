"""Admin rules that need no database. Kept pure so they can be tested without PostgreSQL."""

import re
import uuid
from collections.abc import Iterable, Mapping, Sequence

from app.services import assessment_logic, execution_logic  # pure modules

ROLE_KEYS = ("student", "instructor", "admin", "super_admin")
PRIVILEGED_ROLES = frozenset({"admin", "super_admin"})
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SECRET_FIELDS = frozenset({"password_hash", "refresh_token_hash", "token_hash"})
DIFF_TEXT_LIMIT = 200


def slugify(text: str) -> str:
    """Lower-case ASCII slug. Non-ASCII letters are dropped, so callers must check the result is valid."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:100].strip("-")


def is_valid_slug(slug: str) -> bool:
    return 2 <= len(slug) <= 100 and bool(SLUG_RE.match(slug))


# ---- publishing ----


def lesson_publish_blockers(title: str, content_md: str) -> list[str]:
    blockers = []
    if not title.strip():
        blockers.append("The lesson needs a title.")
    if not content_md.strip():
        blockers.append("The lesson has no content.")
    return blockers


def course_publish_blockers(title: str, description: str | None, published_lessons: int) -> list[str]:
    """A course goes live only when a student could actually start learning."""
    blockers = []
    if not title.strip():
        blockers.append("The course needs a title.")
    if not (description or "").strip():
        blockers.append("The course needs a description.")
    if published_lessons < 1:
        blockers.append("Publish at least one lesson in the course first.")
    return blockers


def path_publish_blockers(title: str) -> list[str]:
    return [] if title.strip() else ["The learning path needs a title."]


def faq_publish_blockers(question: str, answer: str) -> list[str]:
    blockers = []
    if len(question.strip()) < 3:
        blockers.append("The question is too short.")
    if not answer.strip():
        blockers.append("The answer is empty.")
    return blockers


def article_publish_blockers(title: str, body_md: str) -> list[str]:
    blockers = []
    if not title.strip():
        blockers.append("The article needs a title.")
    if not body_md.strip():
        blockers.append("The article has no body.")
    return blockers


# ---- ordering ----


def validate_reorder(requested: Sequence[uuid.UUID], existing: Iterable[uuid.UUID]) -> str | None:
    """A reorder must list every sibling exactly once. Returns an error message or None."""
    existing_set = set(existing)
    if len(set(requested)) != len(requested):
        return "The list contains the same item more than once."
    if set(requested) != existing_set:
        return "The list must contain every item in this group, and nothing else."
    return None


# ---- audit diff ----


def _shorten(value):
    if isinstance(value, str) and len(value) > DIFF_TEXT_LIMIT:
        return value[:DIFF_TEXT_LIMIT] + "…"
    return value


def make_diff(before: Mapping | None, after: Mapping | None) -> dict:
    """Changed fields as {field: [old, new]}. Secrets are never recorded and long text is shortened."""
    before = before or {}
    after = after or {}
    diff = {}
    for key in sorted(set(before) | set(after)):
        if key in SECRET_FIELDS:
            continue
        old, new = before.get(key), after.get(key)
        if old != new:
            diff[key] = [_shorten(old), _shorten(new)]
    return diff


# ---- users and roles ----


def validate_role_change(
    *,
    actor_id: uuid.UUID,
    actor_roles: Iterable[str],
    target_id: uuid.UUID,
    target_roles: Iterable[str],
    new_roles: Iterable[str],
) -> str | None:
    """Returns a reason the role change is refused, or None when it is allowed.

    Only a super admin may grant or remove admin-level roles, and nobody may remove their own
    admin access (this stops an admin locking everyone out by accident).
    """
    actor, current, new = set(actor_roles), set(target_roles), set(new_roles)
    if not new <= set(ROLE_KEYS):
        return "Unknown role."
    if "student" not in new:
        return "Every account keeps the student role."
    changed = current ^ new
    if changed & PRIVILEGED_ROLES and "super_admin" not in actor:
        return "Only a super admin can grant or remove admin roles."
    if actor_id == target_id and (current & PRIVILEGED_ROLES) - new:
        return "You cannot remove your own admin access."
    return None


def validate_status_change(*, actor_id: uuid.UUID, actor_roles: Iterable[str], target_id: uuid.UUID,
                           target_roles: Iterable[str], is_active: bool) -> str | None:
    if is_active:
        return None
    if actor_id == target_id:
        return "You cannot deactivate your own account."
    if set(target_roles) & PRIVILEGED_ROLES and "super_admin" not in set(actor_roles):
        return "Only a super admin can deactivate an admin."
    return None


# ---- quizzes and exercises ----

STRUCTURAL_QUESTION_FIELDS = frozenset({"type", "points", "options", "accepted_answers"})
MAX_HINTS = 10
MAX_HINT_CHARS = 1000
MAX_EXPECTED_BYTES = 64 * 1024


def quiz_publish_blockers(title: str, pass_score: int, questions: Sequence[Mapping]) -> list[str]:
    """Each question is {type, prompt, points, options: [(text, is_correct)], accepted_answers}."""
    blockers = []
    if not title.strip():
        blockers.append("The quiz needs a title.")
    if not 1 <= pass_score <= 100:
        blockers.append("The pass mark must be between 1 and 100 percent.")
    if not questions:
        blockers.append("Add at least one question.")
    for number, q in enumerate(questions, start=1):
        for problem in assessment_logic.validate_question(
            q["type"], q["prompt"], q["points"], list(q["options"]), q.get("accepted_answers")
        ):
            blockers.append(f"Question {number}: {problem}.")
    return blockers


def attempts_lock_violation(has_attempts: bool, changed_fields: Iterable[str]) -> str | None:
    """Once students have submitted attempts, a question's grading cannot change under them.
    Wording fixes (prompt, explanation) stay allowed."""
    if has_attempts and set(changed_fields) & STRUCTURAL_QUESTION_FIELDS:
        return ("Students have already taken this quiz, so the answers, points and question type are locked. "
                "You can still fix the wording. To change the grading, unpublish this quiz and create a new one.")
    return None


def validate_hints(hints: Sequence[str]) -> str | None:
    if len(hints) > MAX_HINTS:
        return f"Use at most {MAX_HINTS} hints."
    if any(not h.strip() for h in hints):
        return "A hint is empty."
    if any(len(h) > MAX_HINT_CHARS for h in hints):
        return f"A hint is longer than {MAX_HINT_CHARS} characters."
    return None


def validate_exercise_language(language: str) -> str | None:
    if language in execution_logic.EXECUTABLE_LANGUAGES:
        return None
    if language in execution_logic.BROWSER_ONLY_LANGUAGES:
        return "HTML and CSS exercises cannot be graded on the server yet."
    return f"Unsupported language: {language}."


def validate_test_case(stdin: str, expected_output: str, points: int) -> list[str]:
    errors = []
    if len(stdin.encode("utf-8")) > execution_logic.MAX_STDIN_BYTES:
        errors.append("The input is too large.")
    if not expected_output.strip():
        errors.append("The expected output is empty.")
    if len(expected_output.encode("utf-8")) > MAX_EXPECTED_BYTES:
        errors.append("The expected output is too large.")
    if points < 1:
        errors.append("Points must be at least 1.")
    return errors


def exercise_publish_blockers(title: str, prompt: str, language: str, test_count: int) -> list[str]:
    blockers = []
    if not title.strip():
        blockers.append("The exercise needs a title.")
    if not prompt.strip():
        blockers.append("The exercise needs instructions for the student.")
    problem = validate_exercise_language(language)
    if problem:
        blockers.append(problem)
    if test_count < 1:
        blockers.append("Add at least one test case.")
    return blockers
