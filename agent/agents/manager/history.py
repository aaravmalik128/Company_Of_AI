"""The look_at_tasks tool: the cards of any days the founder asks about. The last weeks are in every prompt already, so it is
only needed for what is longer ago, or for days nobody counted. Reading and counting is code: infra/workers/context.py.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

from ..shared.loop import LOOK_AT_TASKS


class Days(BaseModel):
    since: date
    until: date  # this day is included


def tool() -> dict[str, Any]:
    day = {"type": "string", "description": "As 2026-01-31"}
    about = "The tasks of the whiteboard that were done or added in these days, already counted. Both days are included."
    fields = {"since": day, "until": day}
    parameters = {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}
    return {"type": "function", "function": {"name": LOOK_AT_TASKS, "description": about, "parameters": parameters}}
