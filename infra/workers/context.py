"""What an agent gets to know before it decides, and the whiteboard it writes on. All of it from Postgres.

Agents have no database access of their own: agent/agents/ only sees the `Run` that is put together here.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from agent_runtime.manager import Card, Days
from agent_runtime.researcher import Question, Scope
from agent_runtime.researcher.case import Start
from agent_runtime.shared.run import PastStep, Run
from psycopg.types.json import Jsonb

from database import Connection, Pool, as_tenant

CHAT, CHAT_TEXT = 10, 2_000  # messages, and characters of each
COMPANY = 4_000  # characters
WORKS, WORK_TEXT = 8, 3_000  # background runs, and characters of each result
OPEN, DONE, LOOKED_UP = 100, 60, 100  # cards

RUN = """
SELECT r.tenant_id, r.id, r.agent_id, r.session_id, r.kind, r.task, r.created_at, v.role, v.role_config, v.apps, a.name,
       coalesce((SELECT settings ->> 'timeZone' FROM company_settings), 'UTC') AS zone
  FROM runs r
  JOIN agents a ON a.tenant_id = r.tenant_id AND a.id = r.agent_id
  JOIN agent_versions v ON v.tenant_id = r.tenant_id AND v.agent_id = r.agent_id AND v.version = r.agent_version
 WHERE r.id = %s"""
STEPS = "SELECT turn, place, tool, status, output, title, input FROM run_steps WHERE run_id = %s ORDER BY turn, place"
EARLIER = """
SELECT m.from_user_id IS NOT NULL AS founder, left(m.text, %s) AS text FROM messages m
  JOIN runs r ON r.tenant_id = m.tenant_id AND r.id = m.run_id
 WHERE r.session_id = %s AND (r.created_at, r.id) < (%s, %s) ORDER BY m.created_at DESC, m.id DESC LIMIT %s"""
WAITS = """
SELECT s.title FROM approvals p JOIN runs r ON r.tenant_id = p.tenant_id AND r.id = p.run_id
  JOIN run_steps s ON s.tenant_id = p.tenant_id AND s.run_id = p.run_id AND s.turn = p.turn AND s.place = p.place
 WHERE r.session_id = %s AND r.id <> %s AND p.status = 'waiting' ORDER BY p.asked_at"""
WORK = """
SELECT r.title, r.status, r.created_at, left(r.result, %s) AS result FROM runs r
 WHERE r.agent_id = %s AND r.kind = 'background' ORDER BY r.created_at DESC LIMIT %s"""
ABOUT = """
SELECT left(f.content, %s) AS text FROM vault_files f JOIN sessions s ON s.tenant_id = f.tenant_id AND s.user_id = f.user_id
 WHERE s.id = %s AND f.name = 'company-info.md'"""
# Work from a card has no chat, so nobody to take it from: then it is the file that was changed last
ABOUT_ANY = "SELECT left(content, %s) AS text FROM vault_files WHERE name = 'company-info.md' ORDER BY updated_at DESC LIMIT 1"
CARD = """
SELECT c.title, c.status, c.status_reason, c.deadline, c.status_at, c.created_at, a.name AS owner, jsonb_array_length(c.done_when) AS points,
       (SELECT count(*) FROM jsonb_array_elements(c.done_when) d WHERE d ->> 'done' = 'true') AS checked
  FROM cards c LEFT JOIN agents a ON a.tenant_id = c.tenant_id AND a.id = c.owner_id
"""
ON_BOARD = CARD + "WHERE c.status NOT IN ('done', 'cancelled') ORDER BY c.created_at DESC LIMIT %s"
# Since the start of last month, so "last month" can be answered without another look
LATELY_DONE = CARD + """WHERE c.status = 'done' AND c.status_at >= (date_trunc('month', %s AT TIME ZONE %s) - interval '1 month') AT TIME ZONE %s
 ORDER BY c.status_at DESC LIMIT %s"""
COUNTS = "SELECT period, done, added FROM app.tasks_by_period(%s, %s)"
IN_DAYS = """WHERE c.status <> 'cancelled' AND (c.created_at >= %(since)s AND c.created_at < %(until)s
    OR c.status = 'done' AND c.status_at >= %(since)s AND c.status_at < %(until)s) ORDER BY c.created_at DESC"""


async def load_run(db: Connection, id: str) -> Run:
    async def rows(text: str, *values: Any) -> list[dict[str, Any]]:
        return await (await db.execute(text, values)).fetchall()

    found = await rows(RUN, id)
    if not found:
        raise LookupError("this run was deleted")
    run, zone = found[0], zone_of(found[0]["zone"])
    steps = [PastStep(**row) for row in await rows(STEPS, id)]
    session = run["session_id"]
    chat = await rows(EARLIER, CHAT_TEXT, session, run["created_at"], id, CHAT) if session else []
    waits = await rows(WAITS, session, id) if session else []
    about = await (rows(ABOUT, COMPANY, session) if session else rows(ABOUT_ANY, COMPANY))
    work = await rows(WORK, WORK_TEXT, run["agent_id"], WORKS) if run["kind"] == "chat" else []
    asked, open_cards = run["created_at"], await rows(ON_BOARD, OPEN)
    done = await rows(LATELY_DONE, asked, zone.key, zone.key, DONE)
    states = Counter(state_of(card) for card in open_cards)
    counts = [f"now open: {len(open_cards)}" + "".join(f"; {state}: {n}" for state, n in states.items())]
    counts += [f"{row['period']}: {row['done']} done, {row['added']} added" for row in await rows(COUNTS, asked, zone.key)]
    return Run(
        run["tenant_id"], run["id"], run["agent_id"], run["role"], run["task"], steps,
        name=run["name"],
        kind=run["kind"],
        depth=run["role_config"].get("depth") or "neutral",
        model=run["role_config"].get("model") or "",
        wishes=run["role_config"].get("instructions") or "",
        apps=run["apps"],
        asked_at=run["created_at"].astimezone(zone),
        chat=[f"{'Founder' if m['founder'] else 'You'}: {m['text']}" for m in reversed(chat)]
        + [f"You: This is not done yet. It waits until you press Accept or Reject on its card, words don't count: {w['title']}" for w in waits],
        board=[line_of(card, zone) for card in reversed(open_cards)],
        done=[line_of(card, zone) for card in done],
        counts=counts,
        work=[f"“{w['title']}”, asked {w['created_at'].astimezone(zone):%d %B, %H:%M}: {w['status']}\n{w['result']}".strip() for w in work],
        company=about[0]["text"] if about else "",
    )  # fmt: skip


def zone_of(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def state_of(card: dict[str, Any]) -> str:
    words = {"ready": "waiting, nobody has started", "needs_approval": "NEEDS THE FOUNDER'S OK"}
    return words.get(card["status"], card["status"].replace("_", " "))


def line_of(card: dict[str, Any], zone: ZoneInfo) -> str:
    """One card as the Manager reads it: "Leads board updated": waiting, nobody has started, due Friday 02 January."""
    if card["status"] == "done":
        return f'"{card["title"]}"{f" ({card['owner']})" if card["owner"] else ""}: done {card["status_at"].astimezone(zone):%A %d %B %Y, %H:%M}'
    status = state_of(card)
    who = f" ({card['owner']})" if card["owner"] else ""
    checked = f", {card['checked']} of {card['points']} points checked" if card["checked"] else ""
    due = f", due {card['deadline'].astimezone(zone):%A %d %B %Y, %H:%M}" if card["deadline"] else ""
    why = f": {card['status_reason']}" if card["status_reason"] else ""
    return f'"{card["title"]}"{who}: {status}{checked}{due}{why}'


class Whiteboard:
    """Where add_card ends up. The office sees the new row by itself (NOTIFY in db/0017_whiteboard.sql)."""

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    async def look(self, run: Run, days: Days) -> str:
        zone = run.asked_at.tzinfo
        since = datetime.combine(days.since, time(), zone)
        until = datetime.combine(days.until + timedelta(days=1), time(), zone)
        async with as_tenant(self.pool, run.tenant_id) as db:
            cards = await (await db.execute(CARD + IN_DAYS, {"since": since, "until": until})).fetchall()
        done = [c for c in cards if c["status"] == "done" and since <= c["status_at"] < until]
        added = [c for c in cards if since <= c["created_at"] < until]
        shown = "\n".join(f"- {line_of(c, zone)}" for c in cards[:LOOKED_UP]) or "No tasks in these days."
        more = f"\nand {len(cards) - LOOKED_UP} more" if len(cards) > LOOKED_UP else ""
        return f"{days.since} to {days.until}: {len(done)} done, {len(added)} added.\n{shown}{more}"

    async def add(self, run: Run, call_id: UUID, card: Card) -> None:
        key = f"add_card:{call_id}"  # the same when the step is done again, so there is never a second card
        points = Jsonb([{"text": text, "done": False} for text in card.done_when])
        deadline = datetime.fromisoformat(card.deadline) if card.deadline else None
        async with as_tenant(self.pool, run.tenant_id) as db:
            await db.execute(
                """INSERT INTO cards (tenant_id, title, brief, done_when, for_role, made_by, deadline, idempotency_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, idempotency_key) DO NOTHING""",
                (run.tenant_id, card.title, card.goal, points, card.for_role, run.agent_id, deadline, key),
            )
            await db.execute(
                """INSERT INTO card_events (tenant_id, card_id, agent_id, kind, text, idempotency_key)
                   SELECT tenant_id, id, %s, 'created', title, %s FROM cards WHERE idempotency_key = %s
                   ON CONFLICT (tenant_id, idempotency_key) DO NOTHING""",
                (run.agent_id, f"{key}:created", key),
            )


class CaseFile:
    """Where the Researcher writes things down (db/0022_research.sql). Every row has a fixed key, so twice is once."""

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    async def start(self, run: Run, start: Start) -> None:
        async with as_tenant(self.pool, run.tenant_id) as db:
            await db.execute("SELECT app.start_research(%s, %s, %s)", (run.id, start.title, start.task))

    async def save_scope(self, run: Run, scope: Scope) -> None:
        async with as_tenant(self.pool, run.tenant_id) as db:
            await db.execute(
                """INSERT INTO research (tenant_id, run_id, depth, goal, decision, kinds, assumptions)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, run_id) DO NOTHING""",
                (run.tenant_id, run.id, run.depth, scope.goal, scope.decision, list(scope.kinds), scope.assumptions),
            )

    async def save_questions(self, run: Run, questions: list[Question]) -> None:
        async with as_tenant(self.pool, run.tenant_id) as db, db.cursor() as cursor:
            await cursor.executemany(
                """INSERT INTO research_questions (tenant_id, run_id, id, track, question, why, important, waits_for)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, run_id, id) DO NOTHING""",
                [(run.tenant_id, run.id, q.id, q.track, q.question, q.why, q.important, q.waits_for) for q in questions],
            )
