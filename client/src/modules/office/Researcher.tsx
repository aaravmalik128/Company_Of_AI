"use client";

// A research is saved as a file: the Researcher carries it to the Vault, the doors open, he puts it in, and they shut. Then
// he walks back, jumps and waves. The file was saved before he set off (db/0027_research_files.sql), so nothing waits for him.
import { useFrame } from "@react-three/fiber";
import { type ComponentProps, useEffect, useRef, useState } from "react";
import { useFiled, useFinished } from "@/modules/activity/useLive";
import { useOfficeDialog } from "@/modules/vault/store";
import { Agent, calm, facing } from "./Agent";
import type { Pose } from "./meeting";
import { ARRIVED, LENGTH, vaultPose } from "./vaultWalk";

export function Researcher(props: Omit<ComponentProps<typeof Agent>, "pose">) {
  const { look } = props;
  const hasFile = useFiled((s) => s.agent === look.id);
  const [away, setAway] = useState(false);
  const clock = useRef({ t: 0, last: 0 });
  const pose = useRef<Pose | null>(null);

  useEffect(() => {
    if (away || !hasFile) return;
    // no walking for who asked for less motion
    if (calm()) return putAway(look.id);
    clock.current = { t: 0, last: performance.now() };
    pose.current = vaultPose(0, 0);
    setAway(true);
  }, [away, hasFile, look.id]);

  // before the agent, which reads the pose
  useFrame(({ camera, invalidate }) => {
    if (!away) return;
    const c = clock.current;
    const now = performance.now();
    const before = c.t;
    // a slow moment in the browser must not make him jump
    c.t += Math.min(0.1, (now - c.last) / 1000);
    c.last = now;
    pose.current = vaultPose(c.t, facing(camera));
    if (before < ARRIVED && c.t >= ARRIVED)
      useOfficeDialog.getState().noteSave(); // opens the doors once
    if (c.t >= LENGTH) {
      putAway(look.id);
      setAway(false);
    }
    invalidate();
  }, -1);

  return <Agent {...props} pose={away ? () => pose.current : undefined} />;
}

function putAway(agent: string) {
  useFiled.setState({ agent: null });
  useFinished.setState({ agent });
}
