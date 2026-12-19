"""Pure rules for the knowledge-based assistant. No database or web imports.

This assistant retrieves verified content and fills fixed templates. It does not generate text,
and replies must never be presented as generative AI.
"""

import re
from dataclasses import dataclass

MIN_QUESTION_CHARS = 2
MAX_QUESTION_CHARS = 500
EXCERPT_CHARS = 300
MAX_OR_TERMS = 12

# Reply kinds, from most to least certain.
FAQ = "faq"  # a verified FAQ answer matched every search term
ARTICLES = "articles"  # verified knowledge articles matched every term
LESSONS = "lessons"  # course lessons the student can open matched every term
RELATED = "related"  # only some of the terms matched; shown as possibly helpful
NONE = "none"  # nothing found; the question is saved for staff


def normalize_question(text: str) -> str:
    return " ".join(text.split())


def validate_question(text: str) -> str | None:
    """Error message, or None if the question can be searched."""
    q = normalize_question(text)
    if len(q) < MIN_QUESTION_CHARS:
        return "Type a question first"
    if len(q) > MAX_QUESTION_CHARS:
        return f"Keep your question under {MAX_QUESTION_CHARS} characters"
    if not re.search(r"\w", q):
        return "Add some words to your question"
    return None


def title_from(question: str, max_chars: int = 60) -> str:
    q = normalize_question(question)
    return q if len(q) <= max_chars else q[: max_chars - 1].rstrip() + "…"


def to_or_query(question: str) -> str | None:
    """A looser tsquery ('a | b | c') built from plain word characters only, so it cannot inject
    tsquery syntax. None when the question has no usable words."""
    seen: list[str] = []
    for token in re.findall(r"\w+", question.lower()):
        if token not in seen:
            seen.append(token)
    seen = seen[:MAX_OR_TERMS]
    return " | ".join(seen) if seen else None


def make_excerpt(text: str, question: str, max_chars: int = EXCERPT_CHARS) -> str:
    """A short readable window of text, starting near the first matching word when there is one."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    low = text.lower()
    hits = [low.find(t) for t in re.findall(r"\w+", question.lower()) if len(t) >= 3]
    hits = [h for h in hits if h != -1]
    start = max(0, min(hits) - max_chars // 4) if hits else 0
    if start > 0:
        space = text.find(" ", start)
        start = space + 1 if space != -1 else start
    end = start + max_chars
    snippet = text[start:end]
    if end < len(text):
        space = snippet.rfind(" ")
        if space > max_chars // 2:
            snippet = snippet[:space]
    return ("… " if start > 0 else "") + snippet + (" …" if end < len(text) else "")


def compose_reply(kind: str, items: list[dict]) -> str:
    """Fixed templates. Each item has 'title' and, where relevant, 'excerpt' or 'answer'."""
    if kind == FAQ and items:
        return items[0]["answer"]
    if kind == ARTICLES and items:
        first = items[0]
        reply = f"From our knowledge base, \"{first['title']}\":\n\n{first['excerpt']}"
        if len(items) > 1:
            reply += "\n\nAlso see: " + ", ".join(i["title"] for i in items[1:])
        return reply
    if kind == LESSONS and items:
        return "These lessons cover that:\n" + "\n".join(f"- {i['title']}" for i in items)
    if kind == RELATED and items:
        return "I could not find an exact answer. These might help:\n" + "\n".join(f"- {i['title']}" for i in items)
    return (
        "I do not have a verified answer for that yet. Your question has been saved so an instructor can "
        "add one. You can also browse your course lessons."
    )


# ---- Exercise hints ----


@dataclass(frozen=True)
class NextHint:
    hint: str | None
    number: int  # 1-based number of the hint returned, or the count revealed if none is left
    total: int
    revealed_after: int


def next_hint(hints: list[str], revealed: int) -> NextHint:
    """Hints are shown one at a time, in the order staff wrote them."""
    revealed = max(0, revealed)
    total = len(hints)
    if revealed >= total:
        return NextHint(None, total, total, total)
    return NextHint(hints[revealed], revealed + 1, total, revealed + 1)


# ---- Usage limits ----


def daily_remaining(used_today: int, has_premium: bool, free_limit: int, premium_limit: int) -> int:
    limit = premium_limit if has_premium else free_limit
    return max(0, limit - used_today)
