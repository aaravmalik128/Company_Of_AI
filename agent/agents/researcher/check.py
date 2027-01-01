"""Plain code, no model: is a fact really on the page it comes from? A model that invents a price is stopped here.

It proves that the quote is there and that the fact has no other numbers. It does not prove that the page is right, or that
the quote means what the fact says.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

SHORTEST = 8  # characters of a quote. Less is on every page
WORDS, ALIKE, ENOUGH = 8, 0.5, 30  # pages are copies when half of their pieces of 8 words are the same

SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "‑": "-"})
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*")


def why_not(fact: str, quote: str, title: str, page: str) -> str:
    """Empty: it may be used."""
    if len(plain(quote)) < SHORTEST:
        return "The quote is too short to prove anything"
    if not is_on(quote, page):
        return "The quote is not on the page"
    extra = numbers(fact) - numbers(quote) - numbers(title)
    return f"The quote does not say {', '.join(sorted(extra))}" if extra else ""


def plain(text: str) -> str:
    """The words a reader sees: without Markdown, also when a quote has only half of a link, and with one kind of quote mark, dash and space."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [words](address) -> words
    text = re.sub(r"<[a-zA-Z/][^>]*>|\|", " ", text)
    text = re.sub(r"[*_`#\\~\[\]]", "", unicodedata.normalize("NFKC", text).translate(SAME))
    return " ".join(text.split()).casefold()


def is_on(quote: str, page: str) -> bool:
    """Spaces may differ, because a table or a line break moves them. "$10" is not found in "$100" or "$10.50"."""
    pieces = re.findall(r"\w+|[^\w\s]", plain(quote))
    return bool(pieces) and re.search(r"(?<!\w)" + r"\s*".join(map(re.escape, pieces)) + r"(?!\w|[.,]\d)", plain(page)) is not None


def numbers(text: str) -> set[str]:
    """1,200 and 1200.00 are the same number."""
    found = set()
    for number in NUMBER.findall(unicodedata.normalize("NFKC", text)):
        try:
            found.add(f"{Decimal(number.replace(',', '')).normalize():f}")
        except InvalidOperation:  # 2.1.0 is a version
            found.add(number)
    return found


def is_gone(fact: str, quote: str, page: str) -> bool:
    """A number that was on this page before and is not any more, such as an old price. Other changes are mostly only new words."""
    return not is_on(quote, page) and bool(numbers(fact) & numbers(quote) - numbers(page))


def same_text(one: str, other: str) -> bool:
    """Ten articles with the text of one press release are one source."""
    a, b = pieces_of(one), pieces_of(other)
    return min(len(a), len(b)) >= ENOUGH and len(a & b) / min(len(a), len(b)) >= ALIKE


def pieces_of(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", plain(text))
    return {tuple(words[i : i + WORDS]) for i in range(len(words) - WORDS + 1)}
