// POST: you have looked at the done tasks, so the blue badge goes.
import { owner } from "@/modules/auth/session";
import { markSeen } from "@/modules/board/server";

export async function POST() {
  const me = await owner();
  if (!me) return new Response("not logged in", { status: 401 });
  await markSeen(me.tenantId);
  return new Response(null, { status: 204 });
}
