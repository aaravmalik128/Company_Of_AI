// Listens to one of our event streams. No connection while the tab is hidden: a browser only allows a few at once.
import { useEffect } from "react";

const AGAIN_MS = 5000;

/** What to do with each event. `on` has to stay the same object between renders. */
export function useStream(
  url: string,
  on: Record<string, (data: unknown) => void>,
) {
  useEffect(() => {
    let events: EventSource | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const stop = () => {
      clearTimeout(retry);
      events?.close();
    };
    const start = () => {
      stop();
      if (document.hidden) return;
      events = new EventSource(url);
      for (const [event, take] of Object.entries(on))
        events.addEventListener(event, (e) => take(JSON.parse(e.data)));
      events.onerror = () => {
        // after an error page the browser gives up, so we ask again ourselves
        if (events?.readyState === EventSource.CLOSED)
          retry = setTimeout(start, AGAIN_MS);
      };
    };
    start();
    document.addEventListener("visibilitychange", start);
    return () => {
      document.removeEventListener("visibilitychange", start);
      stop();
    };
  }, [url, on]);
}
