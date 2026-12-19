import re

import pytest

from app.services import assistant_logic as a

# ---- question checks ----


def test_validate_question():
    assert a.validate_question("How do loops work?") is None
    assert a.validate_question("   ") is not None
    assert a.validate_question("a") is not None
    assert a.validate_question("???") is not None
    assert a.validate_question("x" * (a.MAX_QUESTION_CHARS + 1)) is not None
    assert a.validate_question("x" * a.MAX_QUESTION_CHARS) is None


def test_normalize_and_title():
    assert a.normalize_question("  what   is\n a  loop ") == "what is a loop"
    assert a.title_from("short") == "short"
    long = a.title_from("word " * 40)
    assert len(long) <= 60 and long.endswith("…")


# ---- looser search query ----


def test_or_query_basic_dedupes_and_lowercases():
    assert a.to_or_query("For loop FOR range") == "for | loop | range"


@pytest.mark.parametrize("hostile", ["a & b", "x | y", "!z", "foo:*", "a' OR '1'='1", "(a) <-> (b)", "a\\b"])
def test_or_query_contains_only_words_and_pipes(hostile):
    q = a.to_or_query(hostile)
    assert q is not None
    assert re.fullmatch(r"\w+( \| \w+)*", q), q


def test_or_query_none_without_words_and_capped():
    assert a.to_or_query("?!... --") is None
    assert a.to_or_query("") is None
    many = a.to_or_query(" ".join(f"w{i}" for i in range(50)))
    assert many.count("|") + 1 == a.MAX_OR_TERMS


# ---- excerpts ----


def test_short_text_is_returned_whole_with_whitespace_collapsed():
    assert a.make_excerpt("A  short\n text", "anything") == "A short text"


def test_excerpt_starts_near_first_match_and_marks_cuts():
    filler = "lorem " * 80
    text = filler + "A while loop repeats while a condition is true. " + filler
    out = a.make_excerpt(text, "while loop", max_chars=120)
    assert "while loop" in out
    assert out.startswith("… ") and out.endswith(" …")
    assert len(out) <= 120 + 4


def test_excerpt_without_match_starts_at_beginning():
    out = a.make_excerpt("alpha beta gamma " * 50, "zzzzzz", max_chars=60)
    assert out.startswith("alpha") and out.endswith(" …")


def test_excerpt_never_cuts_a_word_in_half_at_the_end():
    out = a.make_excerpt("supercalifragilistic " * 30, "nomatch", max_chars=50)
    body = out.removesuffix(" …")
    assert all(w == "supercalifragilistic" for w in body.split())


# ---- reply templates ----


def test_faq_reply_is_the_verified_answer_verbatim():
    assert a.compose_reply(a.FAQ, [{"title": "q", "answer": "Use range()."}]) == "Use range()."


def test_articles_reply_names_the_source_and_lists_others():
    items = [{"title": "Loops", "excerpt": "A loop repeats."}, {"title": "Iteration"}, {"title": "Ranges"}]
    reply = a.compose_reply(a.ARTICLES, items)
    assert reply.startswith('From our knowledge base, "Loops"')
    assert "A loop repeats." in reply and "Also see: Iteration, Ranges" in reply
    assert "Also see" not in a.compose_reply(a.ARTICLES, items[:1])


def test_lessons_and_related_replies_list_titles():
    items = [{"title": "Loops"}, {"title": "Functions"}]
    assert a.compose_reply(a.LESSONS, items).splitlines()[1:] == ["- Loops", "- Functions"]
    assert "exact answer" in a.compose_reply(a.RELATED, items)


def test_none_reply_is_honest_and_empty_results_fall_back_to_it():
    for kind in (a.NONE, a.FAQ, a.ARTICLES, a.LESSONS, a.RELATED):
        reply = a.compose_reply(kind, [])
        assert "do not have a verified answer" in reply and "saved" in reply


# ---- hints ----


def test_hints_are_revealed_in_order_one_at_a_time():
    hints = ["first", "second", "third"]
    one = a.next_hint(hints, 0)
    assert (one.hint, one.number, one.total, one.revealed_after) == ("first", 1, 3, 1)
    two = a.next_hint(hints, one.revealed_after)
    assert (two.hint, two.number) == ("second", 2)
    three = a.next_hint(hints, 2)
    assert three.hint == "third" and three.revealed_after == 3


def test_no_hint_left_or_none_written():
    done = a.next_hint(["only"], 1)
    assert done.hint is None and done.total == 1 and done.revealed_after == 1
    assert a.next_hint([], 0).hint is None
    assert a.next_hint(["x"], -5).hint == "x"  # a bad stored count cannot skip or break hints
    assert a.next_hint(["x"], 99).hint is None


# ---- daily limits ----


def test_daily_remaining():
    assert a.daily_remaining(0, False, 10, 100) == 10
    assert a.daily_remaining(4, False, 10, 100) == 6
    assert a.daily_remaining(10, False, 10, 100) == 0
    assert a.daily_remaining(50, False, 10, 100) == 0  # never negative
    assert a.daily_remaining(50, True, 10, 100) == 50
