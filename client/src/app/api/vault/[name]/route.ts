// GET: one file of this user's Vault as a download, made from its text at that moment.
import { owner } from "@/modules/auth/session";
import { make } from "@/modules/vault/make";
import { readFile } from "@/modules/vault/server";

export async function GET(
  _: Request,
  { params }: { params: Promise<{ name: string }> },
) {
  const me = await owner();
  if (!me) return new Response("not logged in", { status: 401 });

  const file = await readFile(me, (await params).name);
  if (!file) return new Response("no such file", { status: 404 });
  const { type, bytes } = await make(file);
  return new Response(bytes, {
    headers: {
      "Content-Type": type,
      // only letters, numbers and dashes can be in a name
      "Content-Disposition": `attachment; filename="${file.name}"`,
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
