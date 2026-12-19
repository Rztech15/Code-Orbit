import pytest

from app.services import project_logic as pl


@pytest.mark.parametrize("url", [
    "https://github.com/me/repo", "https://gitlab.com/a/b?tab=1", "https://drive.google.com/file/d/abc/view",
    "HTTPS://Example.com/x", "https://8.8.8.8/x",
])
def test_good_links(url):
    assert pl.validate_submission_url(url) is None


@pytest.mark.parametrize("url", [
    "", "   ", "http://github.com/x", "javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd",
    "ftp://example.com/x", "//example.com", "github.com/me/repo", "https://user:pw@github.com/x",
    "https://localhost/x", "https://127.0.0.1/x", "https://10.0.0.5/x", "https://192.168.1.1/x",
    "https://169.254.169.254/latest", "https://[::1]/x", "https://intranet/x", "https://host.local/x",
    "https://exa mple.com", "https://" + "a" * 1000 + ".com",
])
def test_refused_links(url):
    assert pl.validate_submission_url(url)


def test_submission_flow():
    assert pl.can_submit([]) is None
    assert pl.can_submit(["changes_requested"]) is None
    assert pl.can_submit(["changes_requested", "submitted"])
    assert pl.can_submit(["changes_requested", "approved"])
    assert pl.can_submit(["changes_requested"] * 10)
    assert pl.can_submit(["changes_requested"] * 9) is None


def test_review_rules():
    ok = dict(current_status="submitted", reviewer_is_author=False)
    assert pl.validate_review(outcome="approved", feedback=None, **ok) is None
    assert pl.validate_review(outcome="changes_requested", feedback="Add tests", **ok) is None
    assert pl.validate_review(outcome="changes_requested", feedback="  ", **ok)
    assert pl.validate_review(outcome="rejected", feedback="x", **ok)
    assert pl.validate_review(outcome="approved", feedback="x" * 5001, **ok)
    assert pl.validate_review(outcome="approved", feedback=None, current_status="approved", reviewer_is_author=False)
    assert pl.validate_review(outcome="approved", feedback=None, current_status="submitted", reviewer_is_author=True)


def test_project_publish_blockers():
    assert pl.project_publish_blockers(True, "T", "Build X", "python", "beginner") == []
    assert len(pl.project_publish_blockers(False, " ", "", "ruby", "expert")) == 5
    assert pl.validate_criteria(["a", "b"]) is None
    assert pl.validate_criteria(["a"] * 21)
    assert pl.validate_criteria([" "])


def blockers(**kw):
    base = dict(course_published=True, enrolled=True, total_lessons=10, completed_lessons=10, quizzes_total=2, quizzes_passed=2)
    return pl.certificate_blockers(**{**base, **kw})


def test_certificate_eligibility():
    assert blockers() == []
    assert blockers(quizzes_total=0, quizzes_passed=0) == []
    assert any("9 of 10" in r for r in blockers(completed_lessons=9))
    assert any("1 of 2" in r for r in blockers(quizzes_passed=1))
    assert blockers(enrolled=False)
    assert blockers(course_published=False)
    assert blockers(total_lessons=0, completed_lessons=0)


def test_certificate_codes_are_well_formed_and_unique():
    codes = {pl.new_certificate_code() for _ in range(500)}
    assert len(codes) == 500
    for code in codes:
        assert pl.normalize_certificate_code(code) == code
        assert len(code) == 3 + 16 + 3
        assert not set(code[3:].replace("-", "")) & set("01OIL")


def test_code_normalization_accepts_sloppy_input_and_rejects_junk():
    code = pl.new_certificate_code()
    assert pl.normalize_certificate_code(code.lower()) == code
    assert pl.normalize_certificate_code(code.replace("-", " ")) == code
    assert pl.normalize_certificate_code("  " + code.replace("-", "") + " ") == code
    for bad in ["", "CO-1234", "XX-ABCD-ABCD-ABCD-ABCD", "CO-ABCD-ABCD-ABCD-ABC0", code + "A", "' OR 1=1 --"]:
        assert pl.normalize_certificate_code(bad) is None


def test_code_generator_uses_the_injected_source():
    assert pl.new_certificate_code(rng=lambda alphabet: "A") == "CO-AAAA-AAAA-AAAA-AAAA"
