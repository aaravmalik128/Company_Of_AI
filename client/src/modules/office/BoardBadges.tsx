"use client";

// The badges on the top edge of the whiteboard, each a tiny, quiet cloud with an icon: red for tasks that went wrong, yellow for tasks that wait
// for your OK, blue for tasks that were done since you last looked. No tasks of a kind, no cloud. Several lie over each other.
// How many there are is in the tooltip. Plain HTML, like Label.tsx.
import { useEffect, useMemo } from "react";
import { alertsOf } from "@/modules/board/progress";
import { useBoard } from "@/modules/board/store";
import { usePinned } from "./Label";

const CLOUD = "M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z";

/** The one that needs you most lies on top. */
const KINDS = [
  {
    key: "failed",
    color: "#dc5b5b",
    ink: "#ffffff",
    icon: "M11.5 9v4.2M11.5 16v.01", // !
    says: (n: number) =>
      n === 1 ? "1 task has a problem" : `${n} tasks have a problem`,
  },
  {
    key: "waiting",
    color: "#efc25a",
    ink: "#171717",
    icon: "M8 12.5a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0M11.5 10.8v1.9l1.2.8", // a clock
    says: (n: number) =>
      n === 1 ? "1 task waits for your OK" : `${n} tasks wait for your OK`,
  },
  {
    key: "done",
    color: "#5f8fdc",
    ink: "#ffffff",
    icon: "m8.5 13 2.1 2.1 4-4.2", // a check mark
    says: (n: number) =>
      n === 1 ? "1 task is newly done" : `${n} tasks are newly done`,
  },
] as const;

export function BoardBadges({
  at,
  onOpen,
}: {
  at: [number, number, number];
  onOpen: (list: "open" | "done") => void;
}) {
  const cards = useBoard((s) => s.cards);
  const el = useMemo(() => {
    const row = document.createElement("div");
    row.className = "absolute left-0 top-0 z-20 flex -space-x-1.5";
    return row;
  }, []);
  const anchor = usePinned(el);

  useEffect(() => {
    const alerts = alertsOf(cards ?? []);
    const shown = KINDS.filter(({ key }) => alerts[key]);
    el.replaceChildren(
      ...shown.map(({ key, color, ink, icon, says }, i) => {
        const badge = document.createElement("button");
        badge.type = "button";
        badge.className =
          "relative size-5 shrink-0 cursor-pointer rounded-full outline-none transition-transform hover:z-10! hover:scale-125 focus-visible:z-10! focus-visible:ring-2 focus-visible:ring-neutral-900 motion-reduce:transition-none starting:scale-0";
        badge.style.zIndex = String(shown.length - i);
        badge.title = says(alerts[key]);
        badge.ariaLabel = badge.title;
        badge.innerHTML = `<svg viewBox="0 1 24 21" class="size-full" aria-hidden="true" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${CLOUD}" fill="${color}" stroke="#fff" stroke-width="1.3"/><path d="${icon}" stroke="${ink}" stroke-width="2"/></svg>`;
        badge.onclick = (e) => {
          e.stopPropagation(); // the office under it would take the click as one beside everything, and close the board
          onOpen(key === "done" ? "done" : "open");
        };
        return badge;
      }),
    );
  }, [cards, el, onOpen]);

  return <group ref={anchor} position={at} />;
}
