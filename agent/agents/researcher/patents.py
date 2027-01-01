"""A whole patent, as Google Patents shows it. Plain code, no model. One can be 440,000 characters long, and nearly all of it
is description. So the model gets the claims, which say what is protected, and of the description only what fits the
questions. The whole text is saved, and a quote is looked for in all of it (check.py).

The class codes and the patents it cites are the trail: they lead to close patents that use other words.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

CLAIMS, DESCRIPTION, MOST_CITED = 30_000, 40_000, 40  # characters, characters, patents
ADDRESS = re.compile(r"https?://patents\.google\.com/patent/([A-Z]{2}[A-Z0-9]+)")
HEADING = re.compile(r"^### (Abstract|Classifications|Landscapes|Description|Claims|Patent Citations|Cited By|Similar Documents)\b.*$", re.MULTILINE)
CODE = re.compile(r"^\[([A-HY](?:\d\d[A-Z]?(?:\d+/\d+)?)?)\]\([^)]*\)", re.MULTILINE)
CITED = re.compile(r"^\[([A-Z]{2}\d{5,}[A-Z]\d?)\]\([^)]*\)((?:(?!^\[).*\n?)*)", re.MULTILINE)
DATES = re.compile(r"\d{4}-\d\d-\d\d|\\\*")


@dataclass
class Patent:
    number: str
    abstract: str = ""
    claims: str = ""
    description: str = ""
    owner: str = ""
    codes: list[str] = field(default_factory=list)  # the exact ones only, such as G06N3/082
    cited: dict[str, str] = field(default_factory=dict)  # address -> owner and title, of those it cites and those that cite it


def is_patent(url: str) -> bool:
    return ADDRESS.match(url) is not None


def address(number: str) -> str:
    return f"https://patents.google.com/patent/{number}/en"


def read(url: str, text: str) -> Patent:
    found = ADDRESS.match(url)
    number = found[1] if found else ""
    parts: dict[str, str] = {}
    heads = list(HEADING.finditer(text))
    for head, after in zip(heads, [*heads[1:], None], strict=True):
        parts.setdefault(head[1], text[head.end() : after.start() if after else len(text)].strip())
    owner = re.search(r"^(?:Current|Original) Assignee\s*\n+\[?([^\]\n]+)", text, re.MULTILINE)
    cited = {
        address(c[1]): " ".join(DATES.sub("", c[2]).split())
        for name in ("Patent Citations", "Cited By")
        for c in CITED.finditer(parts.get(name, ""))
        if c[1] != number
    }
    return Patent(
        number, parts.get("Abstract", ""), parts.get("Claims", ""), parts.get("Description", ""), owner[1].strip() if owner else "",
        exact(CODE.findall(parts.get("Classifications", ""))), dict(list(cited.items())[:MOST_CITED]),
    )  # fmt: skip


def exact(codes: list[str]) -> list[str]:
    """The page walks down from G to G06N3/082, then starts again at a letter. Only the last of each walk says something."""
    last = [code for code, after in zip(codes, [*codes[1:], "G"], strict=True) if len(after) == 1 and "/" in code]
    return list(dict.fromkeys(last))


def shown(url: str, text: str, questions: list[str]) -> str:
    """What the model reads of it. A page we can't take apart is cut."""
    p = read(url, text)
    if not p.claims and not p.description:
        return text[: CLAIMS + DESCRIPTION]
    return f"ABSTRACT\n{p.abstract}\n\nCLAIMS\n{p.claims[:CLAIMS]}\n\nFROM THE DESCRIPTION\n{fitting(p.description, questions, DESCRIPTION)}"


def fitting(text: str, questions: list[str], most: int) -> str:
    """The paragraphs with the rarest words of the questions, in their own order."""
    wanted = {word for q in questions for word in stems(q)}
    pieces = [(piece, stems(piece) & wanted) for piece in text.split("\n\n") if piece.strip()]
    often = Counter(word for _, words in pieces for word in words)
    best, room = [], most
    for n in sorted(range(len(pieces)), key=lambda n: -sum(1 / often[word] ** 0.5 for word in pieces[n][1])):
        if len(pieces[n][0]) <= room:
            best.append(n)
            room -= len(pieces[n][0])
    return "\n\n".join(pieces[n][0] for n in sorted(best))


def stems(text: str) -> set[str]:
    """The first six letters, so memory and memories are one word. Short words say nothing."""
    return {word[:6] for word in re.findall(r"\w{4,}", text.lower())}
