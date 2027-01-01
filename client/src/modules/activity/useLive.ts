// The chat answer you are waiting for, live. And who just finished something in the background.
import { useMemo, useState } from "react";
import { create } from "zustand";
import { Finished, Live } from "./types";
import { useStream } from "./useStream";

/** The agent whose background work was done just now. In the office it jumps and waves, and then this is null again. */
export const useFinished = create<{ agent: string | null }>(() => ({
  agent: null,
}));

let newest: number | undefined; // when the last one we know of ended. Unknown until the first answer

function finished(data: unknown) {
  const done = Finished.parse(data);
  const at = done?.endedAt ?? 0;
  if (done && newest !== undefined && at > newest)
    useFinished.setState({ agent: done.agent });
  newest = Math.max(newest ?? 0, at);
}

export function useLive() {
  const [live, setLive] = useState<Live>(null);
  const on = useMemo(
    () => ({
      live: (data: unknown) => setLive(Live.parse(data)),
      finished,
    }),
    [],
  );
  useStream("/api/activity/live", on);
  return live;
}
