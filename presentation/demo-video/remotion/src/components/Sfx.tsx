import React from "react";
import { Sequence, staticFile, useVideoConfig } from "remotion";
import { Audio } from "@remotion/media";
import { FPS } from "../theme";

export type SfxName =
  | "click" | "typing" | "whoosh_in" | "whoosh_out" | "pop" | "blip" | "ding" | "chime" | "alert" | "impact" | "riser" | "thud" | "shimmer";

/** One sound effect at `at` seconds into the surrounding scene. Fades out over 5 frames if the scene ends before the sound does. */
export const Sfx: React.FC<{ name: SfxName; at: number; vol?: number; rate?: number; dur?: number }> = ({ name, at, vol = 0.6, rate = 1, dur }) => (
  <Sequence from={Math.max(0, Math.round(at * FPS))} durationInFrames={dur ? Math.max(2, Math.round(dur * FPS)) : undefined} layout="none">
    <SfxInner name={name} vol={vol} rate={rate} loop={name === "typing"} />
  </Sequence>
);

const SfxInner: React.FC<{ name: SfxName; vol: number; rate: number; loop: boolean }> = ({ name, vol, rate, loop }) => {
  const { durationInFrames } = useVideoConfig();
  return (
    <Audio
      src={staticFile(`sfx/${name}.wav`)}
      playbackRate={rate}
      loop={loop}
      volume={(f) => vol * Math.min(1, Math.max(0, (durationInFrames - f) / 5), Math.min(1, (f + 1) / 2))}
    />
  );
};
