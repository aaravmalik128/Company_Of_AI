// The Manager's way to the whiteboard and back, and where he is at each moment of it.
// Only maths: Manager.tsx runs the clock, Agent.tsx draws. Must match infra/blender/build_office.py.
import type { Pose } from "./meeting.ts";
import { smooth, TURN, walkTo, within } from "./walk.ts";

/** To write a card, or only to read what is there. While he reads, somebody waits for the answer, so he hurries. */
export type Errand = "write" | "read";
const SPEED = { write: 2.2, read: 3.2 }; // metres a second
const STAY = { write: 1.8, read: 2 }; // seconds at the board

/** From his place, through the door in the glass, to the right end of the whiteboard, where he hides none of it. */
const WAY: [number, number][] = [
  [7.55, -1.9],
  [6.2, -1.78],
  [5.2, -1.86], // the door: posts at -1.44 and -2.28
  [3.9, -2.3],
  [2.2, -3.1],
  [1.25, -3.95],
];
const AT_BOARD = -Math.PI + 0.45; // his back to us, turned a little towards what he writes
const way = walkTo(WAY, AT_BOARD);
const walkOf = (errand: Errand) => way.metres / SPEED[errand];

/** When the card is on the wall: he has written most of it. */
export const WRITTEN = walkOf("write") + TURN + STAY.write * 0.7;
export const lengthOf = (errand: Errand) =>
  2 * walkOf(errand) + STAY[errand] + 3 * TURN;

/** Where he is `t` seconds after he set off. `home`: how he stands at his place, facing you. */
export function boardPose(t: number, home: number, errand: Errand): Pose {
  const [walk, stay] = [walkOf(errand), STAY[errand]];
  const pose = way.poseAt(t, home, walk, stay);
  const there = t - walk - TURN; // seconds he has stood in front of it
  const reach =
    smooth(within(there / TURN)) * smooth(within((stay - there) / TURN));
  // reading goes from line to line
  if (errand === "read") pose.turn += Math.sin(there * 4) * 0.16 * reach;
  pose.writing = errand === "write" ? reach && { reach, stroke: there * 9 } : 0;
  return pose;
}
