"""The case file: what the Researcher writes down while it works. Contract: shared/research.schema.json.

The model writes it, and `tidy` repairs what a model gets wrong: a question that waits for one that does not exist, or two
that wait for each other, would never be looked at.
"""

from __future__ import annotations

from string import ascii_uppercase
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from ..shared.run import Run

START, SAVE_SCOPE, SAVE_QUESTIONS = "start_research", "save_scope", "save_questions"
AT_ONCE = 3  # questions that are looked at together
LONGEST = 1_000  # characters of a question

Kind = Literal["pricing", "website", "patents", "comparison", "general"]
TEXT: dict[str, Any] = {"type": "string"}
TEXTS: dict[str, Any] = {"type": "array", "items": TEXT}


class Start(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    task: str = Field(min_length=1)


class Scope(BaseModel):
    goal: str
    decision: str = ""
    assumptions: list[str] = []
    kinds: list[Kind] = Field(min_length=1)
    single: bool = False  # one question, so nothing has to be split


class Question(BaseModel):
    id: str  # A1, A2, B1: the letter is the track
    track: str
    question: str
    why: str = ""
    important: bool = False
    waits_for: list[str] = []


class Questions(BaseModel):
    questions: list[Question] = Field(min_length=1)


class Cases(Protocol):
    """Where the case file is kept: infra/workers/context.py. Doing any of these twice changes nothing."""

    async def start(self, run: Run, start: Start) -> None: ...
    async def save_scope(self, run: Run, scope: Scope) -> None: ...
    async def save_questions(self, run: Run, questions: list[Question]) -> None: ...


def shape(**fields: dict[str, Any]) -> dict[str, Any]:
    """A JSON schema as OpenAI wants it: every field is required, and no others."""
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


START_SHAPE = shape(title=TEXT, task=TEXT)
SCOPE_SHAPE = shape(goal=TEXT, decision=TEXT, assumptions=TEXTS)
QUESTION = shape(id=TEXT, question=TEXT, why=TEXT, important={"type": "boolean"}, waits_for=TEXTS)
TRACKS_SHAPE = shape(tracks={"type": "array", "items": shape(name=TEXT, questions={"type": "array", "items": QUESTION})})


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
                                     important=q["important"], waits_for=q["waits_for"]))  # fmt: skip
            now.setdefault(q["id"].strip(), asked[text.lower()])
        place += number > 0
    for q in kept:
        q.waits_for = [id for id in dict.fromkeys(now.get(w.strip(), "") for w in q.waits_for) if id and id != q.id]
    for q in kept:
        # Whoever can be reached from itself is in a circle: it no longer waits, which opens the circle
        if reaches(q.id, {k.id: k.waits_for for k in kept}):
            q.waits_for = []
    return kept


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


def ready(questions: list[Question], answered: set[str]) -> list[Question]:
    """What can be looked at now: important ones first, then in the order of the plan."""
    free = [q for q in questions if q.id not in answered and answered.issuperset(q.waits_for)]
    return sorted(free, key=lambda q: not q.important)  # sorted keeps the order of equals


def tell(questions: list[Question], scope: Scope) -> str:
    """The plan as the founder reads it. From code, so it says exactly what is saved."""
    tracks = list(dict.fromkeys(q.id.rstrip("0123456789") for q in questions))
    many, parts = len(questions), len(tracks)
    size = f"{many} questions" if many > 1 else "1 question"
    said = [f"The plan is ready: {size}{f' in {parts} parts' if parts > 1 else ''}. Nothing has been searched yet.", f"**Goal:** {scope.goal}"]
    for track in tracks:
        mine = [q for q in questions if q.id.rstrip("0123456789") == track]
        lines = [f"- **{q.id}** {q.question}" + (f" *(after {', '.join(q.waits_for)})*" if q.waits_for else "") for q in mine]
        said.append("\n".join(([f"**{mine[0].track}**", ""] if parts > 1 else []) + lines))
    if scope.assumptions:
        said.append("**I assumed:**\n\n" + "\n".join(f"- {a}" for a in scope.assumptions))
    if many > 1:
        said.append(f"**First:** {', '.join(q.id for q in ready(questions, set())[:AT_ONCE])}")
    return "\n\n".join(said)
