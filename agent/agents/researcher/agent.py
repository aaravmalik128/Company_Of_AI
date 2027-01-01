"""The Researcher. Two kinds of runs, and both are this class:

chat        what the founder says. It answers, asks back, or calls start_research. That only starts a run in the
            background, so it is free to talk again after a few seconds
background  one research, from the chat or from a card on the whiteboard: graph.py

It has no tools that change anything outside. What it writes down goes into its own case file (case.py).
"""

from __future__ import annotations

import json
from typing import Any

from ..shared.brain import LOW, Brain, Choice, MayNotThink
from ..shared.live import SILENT, Held, Live, quiet, stop
from ..shared.loop import tools_used, turn_of
from ..shared.run import Decision, MayNotGoOn, Place, Run, ToolCall, ToolFailed, ToolResult
from ..shared.tools import Caller
from . import graph, prompts
from .case import SAVE_QUESTIONS, SAVE_SCOPE, START, START_SHAPE, Cases, Questions, Scope, Start

ANSWER_TOKENS, START_TOKENS = 1_200, 2_000
TITLE = 120


class Researcher:
    def __init__(self, brain: Brain, cases: Cases) -> None:
        self.brain, self.cases = brain, cases

    async def decide(self, run: Run, live: Live = SILENT) -> Decision:
        at = Caller(run.tenant_id, run.id, turn_of(run), 0)
        try:
            if run.kind == "chat":
                line, tools, answer = await self.talk(run, at, live)
            else:
                state = await graph.step(run, at, self.brain, live)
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
        raise ToolFailed("FAILED: you don't have this tool")

    async def talk(self, run: Run, at: Caller, live: Live) -> tuple[str, list[ToolCall], str]:
        """The answer is started together with the decision, and shown only when the decision says so."""
        if used := tools_used(run):
            return "Told you that it has started", [], started(run, used[-1].status == "done", used[-1].input or {})
        held = Held(live, "")
        answer = quiet(self.brain.think(at, prompts.talk(run), most_out=ANSWER_TOKENS, model=run.model, live=held))
        try:
            about = {"founder says": run.task, "earlier in this chat": run.chat[-6:], "researches until now": [w.split("\n")[0] for w in run.work]}
            way = (await self.brain.judge(at, about, [prompts.WAYS]))["way"] or Choice("answer")
            if way.value == "research":
                await stop(answer)
                reply = await self.brain.think(at, prompts.start(run), schema=START_SHAPE, most_out=START_TOKENS, model=run.model, effort=LOW, live=live)
                return "This takes a research, so I start one", [start_call(json.loads(reply.text), run)], ""
            held.open()
            line = "I can answer this right away" if way.value == "answer" else "I need to know more first"
            return line, [], (await answer).text.strip()
        finally:
            await stop(answer)


def start_call(written: dict[str, str], run: Run) -> ToolCall:
    """When the model leaves something empty, the founder's own words count."""
    title = (" ".join(written["title"].split()) or run.task)[:TITLE]
    start = Start(title=title, task=written["task"].strip() or run.task)
    return ToolCall(f"Start a research: {title}", START, start.model_dump())


def started(run: Run, worked: bool, start: dict[str, Any]) -> str:
    if not worked:
        return "I could not start the research. Please tell me again."
    return f"I started on “{start['title']}” in {run.depth} mode. It runs in the background, so you can keep talking to me."
