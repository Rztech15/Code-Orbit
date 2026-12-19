import uuid

import pytest

from app.services import admin_logic as al

A, B = uuid.uuid4(), uuid.uuid4()


@pytest.mark.parametrize("text,expected", [
    ("Intro to Python", "intro-to-python"),
    ("  C++ Basics!  ", "c-basics"),
    ("a---b", "a-b"),
    ("日本語", ""),
])
def test_slugify(text, expected):
    assert al.slugify(text) == expected


def test_slugify_is_length_limited_and_valid():
    slug = al.slugify("word " * 60)
    assert len(slug) <= 100 and al.is_valid_slug(slug)


@pytest.mark.parametrize("slug,ok", [
    ("python-basics", True), ("a1", True), ("a", False), ("", False), ("Bad", False),
    ("-lead", False), ("trail-", False), ("dou--ble", False), ("has space", False), ("x" * 101, False),
])
def test_is_valid_slug(slug, ok):
    assert al.is_valid_slug(slug) is ok


def test_lesson_needs_title_and_content():
    assert al.lesson_publish_blockers("Loops", "Body") == []
    assert len(al.lesson_publish_blockers("  ", "")) == 2


def test_course_needs_description_and_a_published_lesson():
    assert al.course_publish_blockers("Python", "Learn it", 1) == []
    blockers = al.course_publish_blockers("Python", None, 0)
    assert len(blockers) == 2
    assert any("lesson" in b for b in blockers)


def test_faq_and_article_blockers():
    assert al.faq_publish_blockers("What is it?", "A thing") == []
    assert al.faq_publish_blockers("?", " ")
    assert al.article_publish_blockers("T", "B") == []
    assert len(al.article_publish_blockers("", "")) == 2
    assert al.path_publish_blockers(" ")


def test_reorder_must_be_an_exact_permutation():
    ids = [uuid.uuid4() for _ in range(3)]
    assert al.validate_reorder(list(reversed(ids)), ids) is None
    assert al.validate_reorder(ids[:2], ids)  # missing one
    assert al.validate_reorder(ids + [uuid.uuid4()], ids)  # extra one
    assert al.validate_reorder([ids[0], ids[0], ids[1]], ids)  # duplicate


def test_diff_lists_only_changes_and_hides_secrets():
    diff = al.make_diff({"title": "A", "same": 1, "password_hash": "x"}, {"title": "B", "same": 1, "password_hash": "y"})
    assert diff == {"title": ["A", "B"]}


def test_diff_handles_creation_deletion_and_long_text():
    assert al.make_diff(None, {"title": "A"}) == {"title": [None, "A"]}
    assert al.make_diff({"title": "A"}, None) == {"title": ["A", None]}
    long = al.make_diff({"body": ""}, {"body": "x" * 1000})["body"][1]
    assert len(long) == al.DIFF_TEXT_LIMIT + 1


def change(actor_roles, target_roles, new_roles, same=False):
    return al.validate_role_change(
        actor_id=A, actor_roles=actor_roles, target_id=A if same else B,
        target_roles=target_roles, new_roles=new_roles,
    )


def test_admin_can_manage_instructors_but_not_admins():
    assert change({"admin"}, {"student"}, {"student", "instructor"}) is None
    assert change({"admin"}, {"student"}, {"student", "admin"})
    assert change({"admin"}, {"student", "admin"}, {"student"})


def test_super_admin_can_grant_admin():
    assert change({"super_admin"}, {"student"}, {"student", "admin"}) is None


def test_unknown_roles_and_missing_student_are_refused():
    assert change({"super_admin"}, {"student"}, {"student", "owner"})
    assert change({"super_admin"}, {"student"}, {"instructor"})


def test_nobody_removes_their_own_admin_access():
    assert change({"super_admin"}, {"student", "super_admin"}, {"student"}, same=True)
    assert change({"super_admin"}, {"student", "super_admin"}, {"student", "super_admin", "instructor"}, same=True) is None


def test_deactivation_rules():
    kw = dict(actor_id=A, actor_roles={"admin"}, target_id=B, target_roles={"student"})
    assert al.validate_status_change(**kw, is_active=False) is None
    assert al.validate_status_change(**kw, is_active=True) is None
    assert al.validate_status_change(**{**kw, "target_id": A}, is_active=False)  # self
    assert al.validate_status_change(**{**kw, "target_roles": {"admin"}}, is_active=False)  # admin by admin
    assert al.validate_status_change(**{**kw, "actor_roles": {"super_admin"}, "target_roles": {"admin"}}, is_active=False) is None


# ---- quizzes and exercises ----

GOOD_SINGLE = {"type": "single", "prompt": "2+2?", "points": 1, "options": [("3", False), ("4", True)]}


def test_quiz_ready_when_title_questions_and_pass_mark_are_valid():
    assert al.quiz_publish_blockers("Quiz", 70, [GOOD_SINGLE]) == []


def test_quiz_blockers_name_the_broken_question():
    bad = {**GOOD_SINGLE, "options": [("3", False), ("4", False)]}  # no correct option
    blockers = al.quiz_publish_blockers("Quiz", 70, [GOOD_SINGLE, bad])
    assert len(blockers) == 1 and blockers[0].startswith("Question 2:")


def test_quiz_blockers_for_empty_quiz_and_bad_pass_mark():
    assert len(al.quiz_publish_blockers(" ", 0, [])) == 3
    assert al.quiz_publish_blockers("Q", 101, [GOOD_SINGLE])


def test_fill_blank_quiz_question_is_checked():
    q = {"type": "fill_blank", "prompt": "Print?", "points": 1, "options": [], "accepted_answers": {"answers": [" "]}}
    assert al.quiz_publish_blockers("Q", 50, [q])


def test_grading_is_locked_after_attempts_but_wording_is_not():
    assert al.attempts_lock_violation(False, {"options", "points"}) is None
    assert al.attempts_lock_violation(True, {"prompt", "explanation"}) is None
    for field in ("options", "points", "type", "accepted_answers"):
        assert al.attempts_lock_violation(True, {"prompt", field})


def test_hint_rules():
    assert al.validate_hints(["a", "b"]) is None
    assert al.validate_hints([]) is None
    assert al.validate_hints(["a", " "])
    assert al.validate_hints(["x"] * 11)
    assert al.validate_hints(["x" * 1001])


def test_exercise_language_rules():
    assert al.validate_exercise_language("python") is None
    assert al.validate_exercise_language("html")
    assert al.validate_exercise_language("cobol")


def test_test_case_rules():
    assert al.validate_test_case("1 2", "3", 1) == []
    assert al.validate_test_case("", "  ", 0) and len(al.validate_test_case("", "  ", 0)) == 2
    assert al.validate_test_case("x" * (64 * 1024 + 1), "3", 1)


def test_exercise_needs_a_test_case_to_publish():
    assert al.exercise_publish_blockers("Sum", "Add", "python", 1) == []
    assert len(al.exercise_publish_blockers("", "", "html", 0)) == 4
