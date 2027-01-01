"""The report. The model writes sentences and says which facts each one stands on. Everything else is plain code: the links,
the list of sources, what is still open and where sources disagree. So nothing gets in that has no fact behind it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from pydantic import BaseModel, Field, field_validator

from .case import TEXT, TEXTS, Proof, Question, Scope, Verdict, count, line_of, link, shape
from .chart import LIMITS, WORDS, Chart, conclusion
from .check import numbers

UNKNOWN, UNVERIFIED = "unknown", " (unverified)"
LEFT_OPEN = {"weak": "only weak proof", "missing": "no proof found", "unknown": "not public"}


class Line(BaseModel):
    """One sentence, or one cell of a table."""

    text: str
    facts: list[int] = []  # 1, 2, 3 in the order of Cases.proofs
    unverified: bool = Field(default=False, exclude=True)  # set by the last check, never by the model

    @field_validator("text")
    @classmethod
    def no_fact_numbers(cls, text: str) -> str:
        """Some models write "[9, 19]" behind a sentence. Left in, it looks like numbers that no fact has."""
        return re.sub(r"\s*\[\d+(?:\s*,\s*\d+)*\]", "", text)


class Row(BaseModel):
    cells: list[Line]


class Table(BaseModel):
    columns: list[str] = []  # empty: no table
    rows: list[Row] = []


class Section(BaseModel):
    heading: str
    lines: list[Line] = []
    table: Table = Table()


class Report(BaseModel):
    short: list[Line]  # the answer, before the details
    sections: list[Section] = []


class Bad(BaseModel):
    n: int  # which line, counted by lines_in
    text: str
    why: str


class Audit(BaseModel):
    bad: list[Bad]


NUMBERS = {"type": "array", "items": {"type": "integer"}}
LINES = {"type": "array", "items": shape(text=TEXT, facts=NUMBERS)}
TABLE = shape(columns=TEXTS, rows={"type": "array", "items": shape(cells=LINES)})
REPORT_SHAPE = shape(short=LINES, sections={"type": "array", "items": shape(heading=TEXT, lines=LINES, table=TABLE)})
AUDIT_SHAPE = shape(wrong={"type": "array", "items": shape(n={"type": "integer"}, why=TEXT)})


def lines_in(report: Report) -> Iterator[tuple[int, Line]]:
    """Every line that has to be proven, with its number. The first cell of a row is only its name."""
    lines = list(report.short)
    for section in report.sections:
        lines += section.lines
        lines += [cell for row in section.table.rows for cell in row.cells[1:]]
    yield from enumerate(lines, 1)


def by_code(report: Report, proofs: list[Proof], known: str) -> list[Bad]:
    """What a model is not needed for: a line without a fact, and a number that none of its facts has. known: the founder's own words."""
    bad = []
    for n, line in lines_in(report):
        if line.text.strip().lower() in ("", UNKNOWN):
            continue
        facts = [proofs[i - 1] for i in line.facts if 1 <= i <= len(proofs)]
        extra = numbers(line.text) - numbers(known)
        for p in facts:
            extra -= numbers(f"{p.fact} {p.quote} {p.title} {p.published}")
        if not facts:
            bad.append(Bad(n=n, text=line.text, why="It names no fact"))
        elif extra:
            bad.append(Bad(n=n, text=line.text, why=f"Its facts do not say {', '.join(sorted(extra))}"))
    return bad


def marked(report: Report, bad: list[Bad]) -> Report:
    """Nothing is taken out. What the last check could not prove says so, and the founder decides."""
    report, numbers_ = report.model_copy(deep=True), {b.n for b in bad}
    for n, line in lines_in(report):
        if n in numbers_:
            line.unverified = True
    return report


def render(
    report: Report, scope: Scope, questions: list[Question], last: dict[str, Verdict], proofs: list[Proof],
    tail: str, chart: Chart | None = None, gone: list[tuple[str, str]] = [], searched: str = "",  # noqa: B006, only read
) -> str:  # fmt: skip
    """As Markdown. last: the newest verdict of each question. gone: what changed since an earlier research. tail: how the work went."""
    sources: dict[str, Proof] = {}

    def cited(line: Line) -> str:
        text = plain(line.text) + (UNVERIFIED if line.unverified else "")
        if scope.quick:  # its sources are in the trace
            return text
        used = dict.fromkeys(proofs[i - 1].url for i in line.facts if 1 <= i <= len(proofs))
        for p in proofs:
            if p.url in used:
                sources.setdefault(p.url, p)
        places = list(sources)
        return text + "".join(f" [{places.index(url) + 1}]({link(url)})" for url in used)

    said = [" ".join(cited(line) for line in report.short if line.text.strip()) or f"Here is what I found. {scope.goal}"]
    if chart:
        said.append("### The parts of the idea\n\n" + "\n\n".join([*conclusion(chart), *([drawn(chart, cited)] if chart.rows else [])]))
    for section in report.sections:
        parts = [f"- {cited(line)}" for line in section.lines if line.text.strip()]
        if section.table.columns and section.table.rows:
            wide = len(section.table.columns)
            rows = [[cited(c) if c.text.strip() else UNKNOWN for c in row.cells[:wide]] for row in section.table.rows]
            table = [[plain(c) for c in section.table.columns], ["---"] * wide, *(row + [UNKNOWN] * (wide - len(row)) for row in rows)]
            parts += [*([""] if parts else []), *(f"| {' | '.join(row)} |" for row in table)]
        if parts:
            said.append(f"### {plain(section.heading)}\n\n" + "\n".join(parts))
    clashes = [(q, last[q.id]) for q in questions if q.id in last and last[q.id].verdict == "contradiction"]
    if clashes:
        said.append("### Sources disagree\n\n" + "\n\n".join(
            f"**{q.question}**\n\n" + "\n".join(line_of(proofs[i - 1]) for i in v.clash if 1 <= i <= len(proofs)) for q, v in clashes
        ))  # fmt: skip
    left = [(q, LEFT_OPEN[last[q.id].verdict] if q.id in last else "not looked at") for q in questions if q.id not in last or last[q.id].verdict in LEFT_OPEN]
    if left:
        said.append("### Still open\n\n" + "\n".join(f"- {q.question} ({why})" for q, why in left))
    if gone:
        said.append("### Changed since the last research\n\n" + "\n".join(f"- {plain(what)} ([no longer on the page]({link(url)}))" for url, what in gone))
    if "patents" in scope.kinds:
        said += [part for part in (searched, LIMITS) if part]
    if sources:
        said.append("### Sources\n\n" + "\n".join(f"{n}. {title_of(p)}" for n, p in enumerate(sources.values(), 1)))
    return "\n\n".join([*said, tail])


def drawn(chart: Chart, cited: Callable[[Line], str]) -> str:
    """What was found before, against each part."""
    rows = [[plain(r.title)[:80], *(cited(Line(text=WORDS[c.shows], facts=c.facts)) for c in r.cells)] for r in chart.rows]
    table = [["Source", *(plain(p) for p in chart.parts)], ["---"] * (len(chart.parts) + 1), *rows]
    return "\n".join(f"| {' | '.join(row)} |" for row in table)


def title_of(p: Proof) -> str:
    title = re.sub(r"[\[\]\n]", " ", p.title).strip()[:80] or "source"  # it comes from a website
    return f"[{title}]({link(p.url)})" + (f", {p.published[:10]}" if p.published else "")


def plain(text: str) -> str:
    """One line, and no links of the model's own: only code makes links."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return " ".join(text.replace("|", "/").split())


def tail_of(questions: int, rounds: int, pages: int, failed: int, unproven: int) -> str:
    said = f"I looked at {count(questions, 'question')} in {count(rounds, 'round')} and used {count(pages, 'page')}."
    if failed:
        said += f" {count(failed, 'search or page', 'searches or pages')} did not work."
    if unproven:
        said += f" {count(unproven, 'statement')} could not be proven by the sources and {'is' if unproven == 1 else 'are'} marked as unverified."
    return said
