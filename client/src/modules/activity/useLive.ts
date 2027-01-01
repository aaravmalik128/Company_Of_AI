// The chat answer you are waiting for, live. And who just finished something in the background, or has a file for the Vault.
import { useMemo, useState } from "react";
import { create } from "zustand";
import { Filed, Finished, Live } from "./types";
import { useStream } from "./useStream";

/** The agent whose background work was done just now. In the office it jumps and waves, and then this is null again. */
export const useFinished = create<{ agent: string | null }>(() => ({
  agent: null,
}));

/** Who has a file to carry to the Vault. It is saved already: in the office you see it being put away. */
export const useFiled = create<{ agent: string | null }>(() => ({
  agent: null,
}));

let newestFile: number | undefined; // as `newest` below

function filed(data: unknown) {
  const file = Filed.parse(data);
  const at = file?.savedAt ?? 0;
  if (file && newestFile !== undefined && at > newestFile)
    useFiled.setState({ agent: file.agent });
  newestFile = Math.max(newestFile ?? 0, at);
}

let newest: number | undefined; // when the last one we know of ended. Unknown until the first answer

function finished(data: unknown) {
  const done = Finished.parse(data);
  const at = done?.endedAt ?? 0;
  // with a file in his hands he goes to the Vault first (office/Researcher.tsx)
  const busy = done && useFiled.getState().agent === done.agent;
  if (done && !busy && newest !== undefined && at > newest)
    useFinished.setState({ agent: done.agent });
  newest = Math.max(newest ?? 0, at);
}

export function useLive() {
  const [live, setLive] = useState<Live>(null);
  const on = useMemo(
    () => ({
      live: (data: unknown) => setLive(Live.parse(data)),
      finished,
      filed,
    }),
    [],
  );
  useStream("/api/activity/live", on);
  return live;
}
