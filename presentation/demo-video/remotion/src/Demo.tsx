import React from "react";
import { AbsoluteFill, interpolate, Sequence, Series, useCurrentFrame } from "remotion";
import { Audio } from "@remotion/media";
import { C, FPS } from "./theme";
import { Sfx } from "./components/Sfx";
import { staticFile } from "remotion";
import { Fade, Cap, Stepper } from "./components/Overlay";
import { Closing, closingFrames, Hook, hookFrames } from "./scenes/HookClose";
import { Approve, approveFrames, Install, installFrames } from "./scenes/ApproveInstall";
import { Emails, emailFrames } from "./scenes/Emails";
import {
  Admin, adminFrames, Creds, credsFrames, EmpLogin, empLoginFrames, EmpPopup, Explain, explainFrames, FeaturesScene, featuresFrames,
  Landing, landingFrames, Phish, Portal, portalFrames, phishFrames, popupFrames, Safe, safeFrames, Wizard, wizardFrames,
} from "./scenes/Footage";

const OV = 6; // cross-fade overlap between scenes, in frames

const Employee: React.FC = () => (
  <Series>
    <Series.Sequence durationInFrames={empLoginFrames} premountFor={FPS}><EmpLogin /></Series.Sequence>
    <Series.Sequence durationInFrames={popupFrames} premountFor={FPS}><EmpPopup /></Series.Sequence>
    <Series.Sequence durationInFrames={safeFrames} premountFor={FPS}><Safe /></Series.Sequence>
    <Series.Sequence durationInFrames={phishFrames} premountFor={FPS}><Phish /></Series.Sequence>
    <Series.Sequence durationInFrames={explainFrames} premountFor={FPS}><Explain /></Series.Sequence>
    <Series.Sequence durationInFrames={credsFrames} premountFor={FPS}><Creds /></Series.Sequence>
  </Series>
);
const employeeFrames = empLoginFrames + popupFrames + safeFrames + phishFrames + explainFrames + credsFrames;

type Sc = { key: string; dur: number; step: number | null; node: React.ReactNode };
const SCENES: Sc[] = [
  { key: "hook", dur: hookFrames, step: null, node: <Hook /> },
  { key: "landing", dur: landingFrames, step: 0, node: <Landing /> },
  { key: "portal", dur: portalFrames, step: 0, node: <Portal /> },
  { key: "approve", dur: approveFrames, step: 1, node: (<><Approve /><Cap at={0.15} dur={1.35} n="2">AegisOne reviews and approves</Cap></>) },
  { key: "install", dur: installFrames, step: 2, node: (<><Install /><Cap at={0.2} dur={1.9} n="3">One command installs it on their own server</Cap></>) },
  { key: "wizard", dur: wizardFrames, step: 3, node: <Wizard /> },
  { key: "emails", dur: emailFrames, step: 3, node: (<><Emails /><Cap at={0.15} dur={1.5}>Every employee gets their login by email</Cap></>) },
  { key: "employee", dur: employeeFrames, step: 4, node: <Employee /> },
  { key: "admin", dur: adminFrames, step: 5, node: <Admin /> },
  { key: "features", dur: featuresFrames, step: 5, node: <FeaturesScene /> },
  { key: "closing", dur: closingFrames, step: null, node: <Closing /> },
];

const starts: number[] = [];
SCENES.reduce((acc, s, i) => {
  starts.push(acc);
  return acc + s.dur - (i < SCENES.length - 1 ? OV : 0);
}, 0);
export const TOTAL = starts[starts.length - 1] + SCENES[SCENES.length - 1].dur;

/** One continuous tracker across all footage scenes. */
const GlobalStepper: React.FC = () => {
  const frame = useCurrentFrame();
  let active = 0;
  SCENES.forEach((s, i) => {
    if (s.step !== null && frame >= starts[i] + OV) active = s.step;
  });
  const on = starts[1];
  const off = starts[SCENES.length - 1];
  const o = interpolate(frame, [on, on + 12, off - 10, off], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ opacity: o, pointerEvents: "none" }}>
      <Stepper active={active} />
    </AbsoluteFill>
  );
};

/** Very fine film grain over everything: stops dark gradients from banding into visible blocks after video compression. */
const Grain: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ pointerEvents: "none", mixBlendMode: "overlay", opacity: 0.07 }}>
      <svg width="100%" height="100%">
        <filter id="n">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={frame % 8} stitchTiles="stitch" />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="100%" height="100%" filter="url(#n)" />
      </svg>
    </AbsoluteFill>
  );
};

export const Demo: React.FC = () => (
  <AbsoluteFill style={{ background: C.bg }}>
    {SCENES.map((s, i) => (
      <Sequence key={s.key} from={starts[i]} durationInFrames={s.dur} premountFor={FPS}>
        <Fade dur={s.dur} ov={OV} first={i === 0} last={i === SCENES.length - 1}>{s.node}</Fade>
      </Sequence>
    ))}
    <GlobalStepper />
    <Grain />
    <Audio src={staticFile("sfx/music.wav")} volume={0.3} />
    {/* a soft whoosh on every scene change, a tick when the step tracker moves on */}
    {SCENES.map((s, i) => (i > 0 && s.key !== "closing" ? (
      <Sequence key={`w${s.key}`} from={Math.max(0, starts[i] - 4)} durationInFrames={FPS}><Sfx name="whoosh_in" at={0} vol={0.28} rate={1.6} /></Sequence>
    ) : null))}
  </AbsoluteFill>
);
