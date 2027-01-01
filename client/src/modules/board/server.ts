// Server only. Reads the whiteboard of one company, as its tenant.
import { asTenant } from "@/modules/db/tenant";
import type { Card } from "./types";

const MOST = { open: 200, done: 50 };

/** Every open card and the newest done ones, oldest first. */
export function loadBoard(tenantId: string): Promise<Card[]> {
  return asTenant(tenantId, async (db) => {
    const { rows } = await db.query<Card>(
      `SELECT c.id, c.title, c.brief AS goal, c.done_when AS "doneWhen", c.status, c.status_reason AS reason,
              c.for_role AS "forRole", owner.name AS owner, maker.name AS "madeBy",
              (extract(epoch FROM c.deadline) * 1000)::float8 AS deadline,
              (extract(epoch FROM c.created_at) * 1000)::float8 AS "createdAt",
              (extract(epoch FROM c.status_at) * 1000)::float8 AS "statusAt", c.seen_at IS NOT NULL AS seen
         FROM ((SELECT * FROM cards WHERE status NOT IN ('done', 'cancelled') ORDER BY created_at DESC LIMIT ${MOST.open})
               UNION ALL
               (SELECT * FROM cards WHERE status = 'done' ORDER BY status_at DESC LIMIT ${MOST.done})) c
         LEFT JOIN agents owner ON owner.id = c.owner_id
         LEFT JOIN agents maker ON maker.id = c.made_by
        ORDER BY c.created_at`,
    );
    return rows;
  });
}

/** You have looked at the done cards, so the blue badge goes. The change itself is sent to every open page (NOTIFY). */
export const markSeen = (tenantId: string) =>
  asTenant(tenantId, (db) =>
    db.query(
      "UPDATE cards SET seen_at = now() WHERE status = 'done' AND seen_at IS NULL",
    ),
  );
