"""The research itself, as a LangGraph. It runs in the background, one node per step:

    scope -> split -> next        (searching, checking and writing come after this)

LangGraph knows which node follows which. The worker saves the result of every node in Postgres, and Temporal brings the run
back after a crash. So a node that is done is never done, or paid, again: `step` rebuilds the state from what is saved,
tells the graph which node was the last, and lets it do exactly one more.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..shared.brain import LOW, Brain
from ..shared.live import Live
from ..shared.run import MayNotGoOn, Run, ToolCall
from ..shared.tools import Caller
from . import prompts
from .case import SAVE_QUESTIONS, SAVE_SCOPE, SCOPE_SHAPE, TRACKS_SHAPE, Question, Questions, Scope, tell, tidy

LIKELY = 0.5  # a kind of research that is there but missed costs more than one too many
SURELY_SINGLE = 0.8  # taking a big question for a small one costs more than the other way round
SCOPE_TOKENS, SPLIT_TOKENS = 1_000, 10_000


class State(TypedDict, total=False):
    scope: Scope
    questions: list[Question]
    line: str  # for the side panel: what this node came to
    save: list[ToolCall]  # what this node wants to keep
    answer: str


@dataclass(frozen=True)
class Work:
    run: Run
    at: Caller
    brain: Brain
    live: Live


async def scope(state: State, runtime: Runtime[Work]) -> State:
    """Two at once. The Decision API sorts: which kinds of research, and is it only one question. The model writes the rest."""
    w = runtime.context
    about = {"what has to be found out": w.run.task, "the company that asks": w.run.company}
    found, reply = await asyncio.gather(
        w.brain.judge(w.at, about, prompts.QUESTIONS),
        w.brain.think(w.at, prompts.scope(w.run), schema=SCOPE_SHAPE, most_out=SCOPE_TOKENS, model=w.run.model, effort=LOW, live=w.live),
    )
    kinds = [kind for kind in prompts.KINDS if (found[kind] or 0.0) >= LIKELY] or ["general"]
    single = len(kinds) == 1 and (found["single"] or 0.0) >= SURELY_SINGLE
    made = Scope.model_validate(json.loads(reply.text) | {"kinds": kinds, "single": single})
    return {"scope": made, "line": "Wrote down what has to be found out", "save": [ToolCall("Save the goal", SAVE_SCOPE, made.model_dump())]}


async def split(state: State, runtime: Runtime[Work]) -> State:
    """Into questions, and which waits for which. In neutral mode one small question stays one, without asking a model."""
    w, about = runtime.context, state["scope"]
    if about.single and w.run.depth == "neutral":
        tracks = [{"name": "", "questions": [{"id": "A1", "question": w.run.task, "why": "", "important": True, "waits_for": []}]}]
        line = "One question, so there is nothing to split"
    else:
        reply = await w.brain.think(
            w.at, prompts.split(w.run, about), schema=TRACKS_SHAPE, most_out=SPLIT_TOKENS, model=w.run.model, effort=LOW, live=w.live
        )
        tracks, line = json.loads(reply.text)["tracks"], ""
    questions = tidy(tracks)
    if not questions:
        raise ValueError("the model wrote no questions")  # the worker tries this step again
    line = line or (f"Split it into {len(questions)} questions" if len(questions) > 1 else "It stays one question")
    call = ToolCall("Save the questions", SAVE_QUESTIONS, Questions(questions=questions).model_dump())
    return {"questions": questions, "line": line, "save": [call]}


async def next_ones(state: State) -> State:
    """Plain code, no model: which questions can be looked at now. Until searching is built, the plan is the result."""
    return {"line": "Chose what to look at first", "save": [], "answer": tell(state["questions"], state["scope"])}


GRAPH = (
    StateGraph(State, context_schema=Work)
    .add_node("scope", scope)
    .add_node("split", split)
    .add_node("next", next_ones)
    .add_edge(START, "scope")
    .add_edge("scope", "split")
    .add_edge("split", "next")
    .add_edge("next", END)
)
NODE_OF = {SAVE_SCOPE: "scope", SAVE_QUESTIONS: "split"}  # the tool that kept the result of a node


async def step(run: Run, at: Caller, brain: Brain, live: Live) -> State:
    """One node: the one after the last that was saved."""
    last, state = saved(run)
    graph = GRAPH.compile(checkpointer=InMemorySaver(), interrupt_after="*")  # only for this step: Postgres is what stays
    config: Any = {"configurable": {"thread_id": str(run.id)}}
    given: State | None = {}
    if last:
        await graph.aupdate_state(config, state, as_node=last)
        given = None  # go on after `last`
    return await graph.ainvoke(given, config, context=Work(run, at, brain, live))  # type: ignore[return-value]


def saved(run: Run) -> tuple[str, State]:
    last, state = "", State()
    for s in run.steps:
        if s.tool not in NODE_OF:
            continue
        if s.status != "done":
            raise MayNotGoOn("the research could not be saved")
        last = NODE_OF[s.tool]
        if s.tool == SAVE_SCOPE:
            state["scope"] = Scope.model_validate(s.input)
        else:
            state["questions"] = Questions.model_validate(s.input).questions
    return last, state
