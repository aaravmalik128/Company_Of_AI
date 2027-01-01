"""The case file: what the Researcher writes down while it works. Contract: shared/research.schema.json.

The model writes it, and `tidy` repairs what a model gets wrong: a question that waits for one that does not exist, or two
that wait for each other, would never be looked at.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from string import ascii_uppercase
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, Field

from ..shared.run import Run
from ..shared.tools.policy import Page

START, SAVE_SCOPE, SAVE_QUESTIONS = "start_research", "save_scope", "save_questions"
SAVE_VERDICTS, SAVE_REPORT, SAVE_AUDIT = "save_verdicts", "save_report", "save_audit"
SAVE_CHALLENGE, SAVE_CHART = "save_challenge", "save_chart"
SAVE_FILE = "save_file"
AT_ONCE = 3  # questions that are looked at together
LONGEST = 1_000  # characters of a question

# Days after which a page from an earlier research is opened again. A start, until we have measured it
PRICES_DAYS, OTHER_DAYS, PATENT_DAYS, PAPER_DAYS = 7, 30, 90, 36_500

FileKind = Literal["pdf", "docx", "md", "txt"]
Kind = Literal["pricing", "website", "patents", "legal", "comparison", "general"]
TEXT: dict[str, Any] = {"type": "string"}
TEXTS: dict[str, Any] = {"type": "array", "items": TEXT}


class Start(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    task: str = Field(min_length=1)
    instead_of: list[UUID] = []  # researches of this chat that are stopped, because this one does their work too
    save_as: FileKind | None = None  # the founder wants it as a file in the Vault


class SaveFile(BaseModel):
    """The newest research of this chat, as a file in the Vault."""

    kind: FileKind


class Scope(BaseModel):
    goal: str
    decision: str = ""
    assumptions: list[str] = []
    kinds: list[Kind] = Field(min_length=1)
    single: bool = False  # one question, so nothing has to be split
    quick: bool = False  # only a quick question, so the answer comes without its sources


class Question(BaseModel):
    id: str  # A1, A2, B1: the letter is the track
    track: str
    question: str
    why: str = ""
    important: bool = False
    waits_for: list[str] = []
    part: str = ""  # short name of the part of an idea it is about: a column of the table of parts (chart.py)


class Questions(BaseModel):
    questions: list[Question] = Field(min_length=1)


class Fact(BaseModel):
    question: str  # its id
    fact: str
    quote: str  # word for word from the page
    why_not: str = ""  # empty: it may be used (check.py)


class PageRead(BaseModel):
    id: UUID  # of the step that read it
    url: str
    title: str
    published: str
    text: str
    copy_of: str = ""  # the address of a page with the same text
    opened_at: datetime | None = None  # None: just now
    gone: list[str] = []  # what an earlier research read here and is no longer there
    facts: list[Fact]


class Opened(BaseModel):
    """The text of a page that was opened before, by this research or an earlier one."""

    page: Page
    at: datetime
    earlier: bool  # by another research


class Known(BaseModel):
    """A page in which an earlier research found something."""

    url: str
    title: str
    opened_at: datetime
    facts: list[str]


class Proof(BaseModel):
    """A fact that was not thrown out, with its page."""

    question: str
    fact: str
    quote: str
    url: str
    title: str
    published: str
    copy_of: str


class Verdict(BaseModel):
    """Is a question proven, after one round of looking?"""

    question: str  # its id
    verdict: Literal["enough", "weak", "missing", "contradiction", "unknown"]
    why: str = ""
    look: str = ""  # what the next round should look for
    clash: list[int] = []  # the facts that disagree: 1, 2, 3 in the order of Cases.proofs


class Verdicts(BaseModel):
    round: int
    facts: int  # how many there were in all after this round
    verdicts: list[Verdict]
    new: list[Question] = []  # what nobody thought of before
    chosen: list[str] = []  # some of many were asked for, such as five companies: the ones this research is about


class Challenge(BaseModel):
    """A fresh look for what could prove the answer wrong."""

    why: str
    new: list[Question] = []  # empty: nothing left to doubt


class Cases(Protocol):
    """Where the case file is kept: infra/workers/context.py. Doing any of these twice changes nothing."""

    async def start(self, run: Run, start: Start) -> None: ...
    async def save_file(self, run: Run, kind: str) -> str | None: ...  # its name, "later" when the research still goes on, None without one
    async def save_scope(self, run: Run, scope: Scope) -> None: ...
    async def save_questions(self, run: Run, questions: list[Question]) -> None: ...
    async def page(self, run: Run, id: UUID) -> PageRead | None: ...
    async def text_of(self, run: Run, url: str, days: int) -> Opened | None: ...  # days: how old one of another research may be
    async def known(self, run: Run, words: str) -> list[Known]: ...  # from earlier researches, what fits these words best
    async def facts_before(self, run: Run, url: str) -> list[tuple[Fact, datetime]]: ...  # of the last research that read it
    async def texts(self, run: Run, urls: list[str]) -> list[Page]: ...  # of this research
    async def gone(self, run: Run) -> list[tuple[str, str]]: ...  # address, and what is no longer there
    async def save_page(self, run: Run, page: PageRead) -> str: ...
    async def proofs(self, run: Run) -> list[Proof]: ...  # in the order they were read, so a number stays the same fact
    async def save_verdicts(self, run: Run, found: Verdicts) -> None: ...


def fresh_days(url: str, kinds: Sequence[Kind]) -> int:
    """How long a page may be used again. Prices change fast, a paper never does."""
    if "arxiv.org/" in url:
        return PAPER_DAYS
    if "patents.google.com/" in url:
        return PATENT_DAYS
    return PRICES_DAYS if "pricing" in kinds else PATENT_DAYS if set(kinds) <= {"legal", "patents"} else OTHER_DAYS


def shape(**fields: dict[str, Any]) -> dict[str, Any]:
    """A JSON schema as OpenAI wants it: every field is required, and no others."""
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


START_SHAPE = shape(ask=TEXT, title=TEXT, task=TEXT)
SCOPE_SHAPE = shape(goal=TEXT, decision=TEXT, assumptions=TEXTS)
QUESTION = shape(id=TEXT, question=TEXT, why=TEXT, important={"type": "boolean"}, waits_for=TEXTS, part=TEXT)
TRACKS_SHAPE = shape(tracks={"type": "array", "items": shape(name=TEXT, questions={"type": "array", "items": QUESTION})})


SEARCH = shape(source={"type": "string", "enum": ["web", "news", "papers", "patents", "law"]}, query=TEXT, days={"type": "integer"})


# The ids are part of these shapes. So the model can't write one in its own way, and can't leave a question out
def route_shape(ids: list[str]) -> dict[str, Any]:
    return shape(**{id: shape(first=SEARCH, more={"type": "array", "items": SEARCH}) for id in ids})


def pick_shape(ids: list[str]) -> dict[str, Any]:
    return shape(pages={"type": "array", "items": shape(n={"type": "integer"}, questions={"type": "array", "items": one_of(ids)})})


def facts_shape(ids: list[str]) -> dict[str, Any]:
    return shape(facts={"type": "array", "items": shape(question=one_of(ids), quote=TEXT, fact=TEXT)})


def challenge_shape(ids: list[str]) -> dict[str, Any]:
    return shape(why=TEXT, new=new_shape(ids))


def new_shape(ids: list[str]) -> dict[str, Any]:
    new = shape(belongs_to=one_of(ids), question=TEXT, why=TEXT, important={"type": "boolean"})
    return {"type": "array", "items": new}


def verify_shape(ids: list[str]) -> dict[str, Any]:
    kinds = ["enough", "weak", "missing", "contradiction", "unknown"]
    verdict = shape(why=TEXT, verdict=one_of(kinds), look=TEXT, clash={"type": "array", "items": {"type": "integer"}})
    return shape(verdicts=shape(**dict.fromkeys(ids, verdict)), new=new_shape(ids), chosen=TEXTS)


def one_of(values: list[str]) -> dict[str, Any]:
    return {"type": "string", "enum": values}


def tidy(tracks: list[dict[str, Any]]) -> list[Question]:
    """New ids in order, no empty or double questions, and no waiting that never ends."""
    kept: list[Question] = []
    now: dict[str, str] = {}  # the model's id -> ours
    asked: dict[str, str] = {}  # the words -> our id
    place = 0
    for track in tracks:
        number = 0
        for q in track["questions"]:
            text = " ".join(q["question"].split())[:LONGEST]
            if not text:
                continue
            if text.lower() not in asked:
                number += 1
                id = f"{letters(place)}{number}"
                asked[text.lower()] = id
                kept.append(Question(id=id, track=track["name"].strip() or "Questions", question=text, why=q["why"].strip(),
                                     important=q["important"], waits_for=q["waits_for"], part=" ".join(q["part"].split())[:40]))  # fmt: skip
            now.setdefault(q["id"].strip(), asked[text.lower()])
        place += number > 0
    for q in kept:
        q.waits_for = [id for id in dict.fromkeys(now.get(w.strip(), "") for w in q.waits_for) if id and id != q.id]
    for q in kept:
        # Whoever can be reached from itself is in a circle: it no longer waits, which opens the circle
        if reaches(q.id, {k.id: k.waits_for for k in kept}):
            q.waits_for = []
    return kept


def added(questions: list[Question], new: list[dict[str, Any]]) -> list[Question]:
    """Questions that came up on the way: the next free number in the track of the one they belong to, and none twice."""
    all, asked = list(questions), {q.question.lower() for q in questions}
    for n in new:
        text = " ".join(n["question"].split())[:LONGEST]
        parent = next((q for q in questions if q.id == n["belongs_to"]), None)
        if not text or not parent or text.lower() in asked:
            continue
        letter = parent.id.rstrip("0123456789")
        number = max(int(q.id[len(letter) :]) for q in all if q.id.rstrip("0123456789") == letter) + 1
        asked.add(text.lower())
        all.append(Question(id=f"{letter}{number}", track=parent.track, question=text, why=n["why"].strip(), important=n["important"]))
    return all[len(questions) :]


def letters(place: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA"""
    return (letters(place // 26 - 1) if place >= 26 else "") + ascii_uppercase[place % 26]


def reaches(id: str, waits: dict[str, list[str]]) -> bool:
    seen: set[str] = set()
    look = list(waits[id])
    while look:
        at = look.pop()
        if at == id:
            return True
        if at not in seen:
            seen.add(at)
            look += waits[at]
    return False


def ready(questions: list[Question], closed: set[str]) -> list[Question]:
    """What can be looked at now: important ones first, then in the order of the plan."""
    free = [q for q in questions if q.id not in closed and closed.issuperset(q.waits_for)]
    return sorted(free, key=lambda q: not q.important)  # sorted keeps the order of equals


def facts_only(questions: list[Question], scope: Scope, proofs: list[Proof], failed: int, why: str) -> str:
    """Without a model: every fact under its question. For when no report could be written. failed: pages and searches."""
    pages = len({p.url for p in proofs})
    head = f"{why} For {count(len(questions), 'question')} there are {count(len(proofs), 'fact')} from {count(pages, 'page')}."
    if failed:
        head += f" {count(failed, 'search or page', 'searches or pages')} did not work."
    said = [head, f"**Goal:** {scope.goal}"]
    for q in questions:
        mine = [p for p in proofs if p.question == q.id]
        said.append(f"**{q.id} {q.question}**\n\n" + ("\n".join(line_of(p) for p in mine) or "No proof found."))
    return "\n\n".join(said)


def count(number: int, one: str, many: str = "") -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def line_of(p: Proof) -> str:
    title = re.sub(r"[\[\]\n]", " ", p.title).strip()[:80] or "source"  # it comes from a website
    date = f", {p.published[:10]}" if p.published else ""
    copy = ", same text as another page" if p.copy_of else ""
    return f"- {p.fact} ([{title}]({link(p.url)}){date}{copy})"


def link(url: str) -> str:
    return url.replace("(", "%28").replace(")", "%29")
