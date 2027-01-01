// Somebody walks from their place to a spot in the office, does something there, and walks back. Only maths: boardWalk.ts
// and vaultWalk.ts say where to and what they do there.
import { CatmullRomCurve3, Vector3 } from "three";
import type { Pose } from "./meeting.ts";

const STEP = 0.42; // metres
/** Seconds to turn around. */
export const TURN = 0.3;

export const within = (t: number) => Math.min(1, Math.max(0, t));
export const smooth = (t: number) => t * t * (3 - 2 * t);
/** From one direction to another, the short way round. */
const between = (a: number, b: number, k: number) =>
  a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * k;

const [spot, ahead] = [new Vector3(), new Vector3()];
const still = [
  { ahead: 0, up: 0 },
  { ahead: 0, up: 0 },
];

/** `way`: [x, z] from their place to the spot. `facing`: where they look once they are there. */
export function walkTo(way: [number, number][], facing: number) {
  const curve = new CatmullRomCurve3(
    way.map(([x, z]) => new Vector3(x, 0, z)),
    false,
    "centripetal",
  );
  const metres = curve.getLength();

  /** `t` seconds after they set off. `walk` and `stay`: seconds. `home`: how they stand at their place, facing you. */
  function poseAt(t: number, home: number, walk: number, stay: number): Pose {
    const back = t - (walk + TURN + stay); // seconds since they turned away from the spot
    const leaving = back > 0;
    const walked = leaving
      ? 1 - within((back - TURN) / walk)
      : within(t / walk);
    curve.getPointAt(walked, spot);
    curve.getTangentAt(walked, ahead);
    const way = leaving ? -1 : 1;
    const walking = Math.atan2(ahead.x * way, ahead.z * way);

    const moving = walked > 0 && walked < 1;
    let turn = walking;
    if (!leaving) {
      turn = between(home, turn, smooth(within(t / TURN)));
      turn = between(turn, facing, smooth(within((t - walk) / TURN)));
    } else {
      turn = between(facing, turn, smooth(within(back / TURN)));
      turn = between(turn, home, smooth(within((back - TURN - walk) / TURN)));
    }
    const step = ((walked * metres) / STEP) * Math.PI * way;
    const foot = (phase: number) => ({
      ahead: Math.sin(phase) * 0.15,
      up: Math.max(0, Math.cos(phase)) * 0.1,
    });
    return {
      x: spot.x,
      y: moving ? Math.abs(Math.sin(step)) * 0.04 : 0,
      z: spot.z,
      turn,
      sway: moving ? Math.sin(step) * 0.07 : 0,
      feet: moving ? [foot(step), foot(step + Math.PI)] : still,
    };
  }
  return { metres, poseAt };
}
