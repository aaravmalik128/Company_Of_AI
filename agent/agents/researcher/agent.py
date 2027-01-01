"""The Researcher. Two kinds of runs, and both are this class:

chat        what the founder says. It answers, asks back, or calls start_research. That only starts a run in the
            background, so it is free to talk again after a few seconds
background  one research, from the chat or from a card on the whiteboard: graph.py

It has no tools that change anything outside: it only searches and reads (web.py). What it writes down goes into its own case file (case.py).
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from ..shared.brain import LOW, Brain, Choice, MayNotThink
from ..shared.live import SILENT, Held, Live, quiet, stop
from ..shared.loop import tools_used, turn_of
from ..shared.run import Decision, MayNotGoOn, Place, Run, ToolCall, ToolFailed, ToolResult
from ..shared.tools import Caller, Policy
from . import graph, prompts, web
from .case import (
    SAVE_AUDIT,
    SAVE_CHALLENGE,
    SAVE_CHART,
    SAVE_QUESTIONS,
    SAVE_REPORT,
    SAVE_SCOPE,
    SAVE_VERDICTS,
    START,
    START_SHAPE,
    Cases,
    Challenge,
    Questions,
    Scope,
    Start,
    Verdicts,
    fresh_days,
)
from .chart import Chart
from .report import Audit, Report, lines_in

ANSWER_TOKENS, START_TOKENS = 1_200, 2_000
TITLE = 120
POINTS_BACK = 0.3  # low, because without the chat "yes, do it" means nothing
OWN_WORDS = "In the founder's own words, which count more than the above:"
SAME = 0.5  # two researches for one wish cost more than one that looks at two things


class Researcher:
    def __init__(self, policy: Policy, brain: Brain, cases: Cases) -> None:
        self.policy, self.brain, self.cases = policy, brain, cases

    async def decide(self, run: Run, live: Live = SILENT) -> Decision:
        at = Caller(run.tenant_id, run.id, turn_of(run), 0)
        try:
            if run.kind == "chat":
                line, tools, answer = await self.talk(run, at, live)
            else:
                state = await graph.step(run, at, self.brain, self.cases, live)
                line, tools, answer = state["line"], state["save"], state.get("answer", "")
        except MayNotThink as why:
            raise MayNotGoOn(str(why)) from why
        return Decision(line, tools, answer, {}, at.spent.tokens_in, at.spent.tokens_out, at.spent.tokens_thinking, at.spent.usd)

    async def use(self, run: Run, tool: str, input: dict[str, Any], at: Place) -> ToolResult:
        if tool == START:
            start = Start.model_validate(input)
            await self.cases.start(run, start)
            return ToolResult(f"Started: {start.title}")
        if tool == SAVE_SCOPE:
            await self.cases.save_scope(run, Scope.model_validate(input))
            return ToolResult("Saved")
        if tool == SAVE_QUESTIONS:
            await self.cases.save_questions(run, Questions.model_validate(input).questions)
            return ToolResult("Saved")
        if tool == SAVE_VERDICTS:
            found = Verdicts.model_validate(input)
            await self.cases.save_verdicts(run, found)
            said = [f"- {v.question}: {v.verdict}. {v.why}" + (f" Next: {v.look}" if v.look else "") for v in found.verdicts]
            return ToolResult("\n".join([*said, *(f"- New question {q.id}: {q.question}" for q in found.new)]))
        if tool == SAVE_CHALLENGE:
            doubt = Challenge.model_validate(input)
            await self.cases.save_questions(run, doubt.new)
            return ToolResult("\n".join([doubt.why, *(f"- New question {q.id}: {q.question}" for q in doubt.new)]))
        # These three are kept by the step itself: a draft is only needed until the report is done
        if tool == SAVE_REPORT:
            return ToolResult("\n".join(f"- {line.text}" for _, line in lines_in(Report.model_validate(input)) if line.text))
        if tool == SAVE_CHART:
            return ToolResult(Chart.model_validate(input).told())
        if tool == SAVE_AUDIT:
            return ToolResult("\n".join(f"- {b.text}\n  {b.why}" for b in Audit.model_validate(input).bad))
        if tool in web.SOURCES:
            return await web.search(self.policy, self.brain, run, tool, web.Search.model_validate(input), at)
        if tool == web.READ:
            page = web.Read.model_validate(input)
            state = graph.saved(run)[1]
            questions = [q for q in state["questions"] if q.id in page.questions]
            days = fresh_days(page.url, state["scope"].kinds)
            return await web.read(self.policy, self.brain, self.cases, run, page, questions, days, at)
        raise ToolFailed("FAILED: you don't have this tool")

    async def talk(self, run: Run, at: Caller, live: Live) -> tuple[str, list[ToolCall], str]:
        """The answer is started together with the decision, and shown only when the decision says so."""
        if used := tools_used(run):
            return "Told you that it has started", [], started(run, used[-1].status == "done", used[-1].input or {})
        held = Held(live, "")
        answer = quiet(self.brain.think(at, prompts.talk(run), most_out=ANSWER_TOKENS, model=run.model, live=held))
        try:
            about = {"founder says": run.task, "earlier in this chat": run.chat[-6:], "researches until now": [w.split("\n")[0] for w in run.work]}
            found = await self.brain.judge(at, about | prompts.going(run), [prompts.WAYS, prompts.POINTS_BACK, *prompts.same(run)])
            way = found["way"] or Choice("answer")
            if way.value == "research":
                await stop(answer)
                # One wish, said with a pause in it, arrives as two messages. Then one research does both
                joined = [id for n, id in enumerate(run.going, 1) if (found[f"same_{n}"] or 0.0) >= SAME]
                # Without need the writer does not see the chat: it took names from there for those it did not know
                back = found["points_back"]
                asks = prompts.start(run, joined, back is None or back >= POINTS_BACK)
                reply = await self.brain.think(at, asks, schema=START_SHAPE, most_out=START_TOKENS, model=run.model, effort=LOW, live=live)
                line = "This belongs to what you just asked, so I make one research of both" if joined else "This takes a research, so I start one"
                return line, [start_call(json.loads(reply.text), run, joined)], ""
            held.open()
            line = "I can answer this right away" if way.value == "answer" else "I need to know more first"
            return line, [], (await answer).text.strip()
        finally:
            await stop(answer)


def start_call(written: dict[str, str], run: Run, joined: list[UUID]) -> ToolCall:
    """The founder's own words always go with it, so nothing that the model wrote wrong can replace them."""
    title = (" ".join(written["title"].split()) or run.task)[:TITLE]
    before = [run.going[id].partition(OWN_WORDS)[2].strip() or run.going[id] for id in joined]
    task = "\n\n".join(filter(None, [written["task"].strip(), OWN_WORDS, *before, run.task]))
    start = Start(title=title, task=task, instead_of=joined)
    return ToolCall(f"Start a research: {title}", START, start.model_dump(mode="json"))


def started(run: Run, worked: bool, start: dict[str, Any]) -> str:
    if not worked:
        return "I could not start the research. Please tell me again."
    if start.get("instead_of"):
        return f"I put it together with what you asked just before: one research, “{start['title']}”, in {run.depth} mode. It runs in the background, so you can keep talking to me."
    return f"I started on “{start['title']}” in {run.depth} mode. It runs in the background, so you can keep talking to me."
