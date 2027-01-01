"""The table of parts: an idea is cut into its parts, and each close patent, paper or product is held against every part.
The model says what shows what and names its facts. Code throws out what has no fact from that source, draws the table and
draws the conclusion, so the report can never say "no patent exists".
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from .case import Proof, Question, one_of, shape

MOST = 10  # sources, those that show most parts first
WORDS = {"yes": "yes", "partly": "partly", "no": "not found"}
LIMITS = """### What this search can't tell you

- It does not prove that nobody has it. New patent applications usually stay secret for 18 months, and no search finds everything.
- What you have published yourself, such as code or posts, can count against your own patent too.
- Whether to file is a decision for a patent attorney. This report is what you can take to them."""


class Cell(BaseModel):
    shows: Literal["yes", "partly", "no"] = "no"
    facts: list[int] = []  # 1, 2, 3 in the order of Cases.proofs


class Row(BaseModel):
    url: str
    title: str
    cells: list[Cell]  # as many as there are parts


class Chart(BaseModel):
    parts: list[str]
    rows: list[Row]

    def told(self) -> str:
        """For the side panel and for the model that writes the report."""
        return "\n".join([f"Parts: {', '.join(self.parts)}", *(f"- {r.title}: {', '.join(f'{p}: {WORDS[c.shows]}' for p, c in zip(self.parts, r.cells, strict=True))}" for r in self.rows), *conclusion(self)])


def parts_of(questions: list[Question]) -> list[str]:
    return list(dict.fromkeys(q.part for q in questions if q.part))


def sources(questions: list[Question], proofs: list[Proof]) -> list[tuple[Proof, list[int]]]:
    """Every page that says something about a part, with the numbers of those facts."""
    part = {q.id: q.part for q in questions if q.part}
    found: dict[str, list[int]] = {}
    for n, p in enumerate(proofs, 1):
        if p.question in part and not p.copy_of:
            found.setdefault(p.url, []).append(n)
    first = {p.url: p for p in reversed(proofs)}
    best = sorted(found.items(), key=lambda f: -len({part[proofs[n - 1].question] for n in f[1]}))
    return [(first[url], facts) for url, facts in best[:MOST]]


def chart_shape(many: int, parts: int) -> dict[str, Any]:
    cell = shape(shows=one_of(["yes", "partly", "no"]), facts={"type": "array", "items": {"type": "integer"}})
    return shape(**{f"S{s}": shape(**{f"P{p}": cell for p in range(1, parts + 1)}) for s in range(1, many + 1)})


def checked(written: dict[str, Any], parts: list[str], found: list[tuple[Proof, list[int]]]) -> Chart:
    """A part counts as shown only with a fact that comes from that very source."""
    rows = []
    for s, (source, facts) in enumerate(found, 1):
        cells = []
        for p in range(1, len(parts) + 1):
            cell = Cell.model_validate(written[f"S{s}"][f"P{p}"])
            mine = [n for n in dict.fromkeys(cell.facts) if n in facts]
            cells.append(Cell(shows=cell.shows, facts=mine) if mine and cell.shows != "no" else Cell())
        rows.append(Row(url=source.url, title=source.title, cells=cells))
    return Chart(parts=parts, rows=rows)


def conclusion(chart: Chart) -> list[str]:
    """Part by part, by code."""
    if not chart.rows:
        return ["Nothing that I read shows one of these parts."]
    missing = [part for n, part in enumerate(chart.parts) if all(r.cells[n].shows != "yes" for r in chart.rows)]
    if whole := [r.title for r in chart.rows if all(c.shows == "yes" for c in r.cells)]:
        return [f"**One source alone shows every part: {whole[0]}.** As described, the idea is not new."]
    if not missing:
        return ["**No single source shows every part, but together they do.** A patent office may call that obvious."]
    return [f"**Not fully shown by anything I read: {', '.join(missing)}.** If something is new, it is there."]


def searched(tried: dict[str, list[str]]) -> str:
    """Which words were searched, so an attorney can go on from there."""
    words = list(dict.fromkeys(query for all in tried.values() for query in all if query.startswith(("patents: ", "papers: "))))
    return "### What was searched\n\n" + "\n".join(f"- {plain(query)}" for query in words) if words else ""


def plain(text: str) -> str:
    return text.replace("[", "(").replace("]", ")").replace("|", "/")
