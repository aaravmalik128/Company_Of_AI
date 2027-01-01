// How far a card is. The whiteboard and the dialog both ask here, so they always say the same.
import type { Card } from "./types.ts";

export const STATUS: Record<Card["status"], string> = {
  ready: "Waiting",
  in_progress: "In progress",
  checking: "Being checked",
  delivering: "Handing in",
  done: "Done",
  needs_approval: "Needs your OK",
  blocked: "Blocked",
  failed: "Failed",
};

/** 0 to 1: how many of its points are checked. */
export function progressOf({ status, doneWhen }: Card): number {
  if (status === "done") return 1;
  if (!doneWhen.length) return 0;
  return doneWhen.filter((point) => point.done).length / doneWhen.length;
}

const needsYou = ({ status }: Card) =>
  status === "needs_approval" || status === "failed" || status === "blocked";

/** What is on the whiteboard: first what needs you, then the newest. A card that is done has left it. */
export const openOf = (cards: Card[]): Card[] =>
  cards
    .filter((c) => c.status !== "done")
    .sort(
      (a, b) =>
        Number(needsYou(b)) - Number(needsYou(a)) || b.createdAt - a.createdAt,
    );

/** What has left the whiteboard, the last finished on top. */
export const doneOf = (cards: Card[]): Card[] =>
  cards
    .filter((c) => c.status === "done")
    .sort((a, b) => b.statusAt - a.statusAt);

/** The three badges: how many cards went wrong, how many wait for your OK, how many were done since you looked. */
export const alertsOf = (cards: Card[]) => ({
  failed: cards.filter((c) => c.status === "failed" || c.status === "blocked")
    .length,
  waiting: cards.filter((c) => c.status === "needs_approval").length,
  done: cards.filter((c) => c.status === "done" && !c.seen).length,
});
