import React from "react";
import { AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FPS, outfit, mono } from "../theme";
import { Sfx } from "./Sfx";

const out = Easing.bezier(0.16, 1, 0.3, 1);

/** Lower-third caption that appears only at the moment it explains something. */
export const Cap: React.FC<{ at: number; dur: number; children: React.ReactNode; tone?: "blue" | "danger" | "safe"; n?: string; pos?: "bottom" | "top" | "topleft" }> = ({ at, dur, children, tone = "blue", n, pos = "bottom" }) => (
  <Sequence from={Math.round(at * FPS)} durationInFrames={Math.round(dur * FPS)} premountFor={FPS}>
    <CapInner tone={tone} n={n} pos={pos}>{children}</CapInner>
  </Sequence>
);

const toneColor = { blue: C.accent, danger: C.danger, safe: C.safe } as const;

const CapInner: React.FC<{ children: React.ReactNode; tone: "blue" | "danger" | "safe"; n?: string; pos: "bottom" | "top" | "topleft" }> = ({ children, tone, n, pos }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const inP = interpolate(frame, [0, 9], [0, 1], { easing: out, extrapolateRight: "clamp" });
  const outP = interpolate(frame, [durationInFrames - 7, durationInFrames], [1, 0], { extrapolateLeft: "clamp" });
  const col = toneColor[tone];
  return (
    <AbsoluteFill style={{ justifyContent: pos === "bottom" ? "flex-end" : "flex-start", alignItems: pos === "topleft" ? "flex-start" : "center", paddingLeft: pos === "topleft" ? 56 : 0, paddingBottom: pos === "bottom" ? 92 : 0, paddingTop: pos === "bottom" ? 0 : 128 }}>
      <div
        style={{
          opacity: inP * outP,
          translate: `0px ${(1 - inP) * (pos === "bottom" ? 34 : -34)}px`,
          display: "flex",
          alignItems: "center",
          gap: 22,
          padding: "22px 44px 22px 26px",
          borderRadius: 999,
          background: "rgba(6,17,42,0.88)",
          border: `2px solid ${col}66`,
          boxShadow: `0 18px 60px rgba(0,0,0,0.45), 0 0 0 1px rgba(255,255,255,0.04) inset`,
          fontFamily: outfit,
          fontSize: 54,
          fontWeight: 600,
          letterSpacing: -0.5,
          color: C.text,
          maxWidth: 1640,
        }}
      >
        {n ? (
          <span style={{ width: 62, height: 62, borderRadius: 31, background: col, color: C.navy, display: "grid", placeItems: "center", fontSize: 36, fontWeight: 800, flex: "none" }}>{n}</span>
        ) : (
          <span style={{ width: 16, height: 16, borderRadius: 8, background: col, boxShadow: `0 0 22px ${col}`, flex: "none", marginLeft: 8 }} />
        )}
        <span>{children}</span>
      </div>
      {tone === "safe" ? <Sfx name="ding" at={0.05} vol={0.3} /> : <Sfx name="pop" at={0.03} vol={0.4} rate={tone === "danger" ? 0.7 : 1} />}
    </AbsoluteFill>
  );
};

const STEPS = ["Register", "Approve", "Install", "Set up", "Protect", "Monitor"] as const;

/** Slim progress tracker so the viewer always knows where they are in the journey. */
export const Stepper: React.FC<{ active: number }> = ({ active }) => {
  const frame = useCurrentFrame();
  const inP = interpolate(frame, [0, 12], [0, 1], { easing: out, extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ alignItems: "center", paddingTop: 38, pointerEvents: "none" }}>
      <div
        style={{
          opacity: inP,
          translate: `0px ${(1 - inP) * -20}px`,
          display: "flex",
          alignItems: "center",
          gap: 8,
          padding: "12px 18px",
          borderRadius: 999,
          background: "rgba(6,17,42,0.82)",
          border: `1.5px solid ${C.line}`,
          fontFamily: outfit,
          fontSize: 28,
          fontWeight: 600,
        }}
      >
        {STEPS.map((label, i) => {
          const done = i < active;
          const on = i === active;
          return (
            <React.Fragment key={label}>
              {i > 0 && <span style={{ width: 28, height: 3, borderRadius: 2, background: done || on ? C.accent : C.line }} />}
              <span
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  padding: "8px 18px",
                  borderRadius: 999,
                  background: on ? C.accent : "transparent",
                  color: on ? C.navy : done ? C.accent : C.mute,
                }}
              >
                <span style={{ fontFamily: mono, fontSize: 24, fontWeight: 700 }}>{done ? "✓" : i + 1}</span>
                {label}
              </span>
            </React.Fragment>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

/** Address pill shown over browsing footage (the screen recorder has no browser chrome). */
export const UrlPill: React.FC<{ url: string; tone: "safe" | "danger" | "neutral"; at: number; dur: number }> = ({ url, tone, at, dur }) => (
  <Sequence from={Math.round(at * FPS)} durationInFrames={Math.round(dur * FPS)}>
    <UrlInner url={url} tone={tone} />
  </Sequence>
);

const UrlInner: React.FC<{ url: string; tone: "safe" | "danger" | "neutral" }> = ({ url, tone }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = interpolate(frame, [0, 8, durationInFrames - 6, durationInFrames], [0, 1, 1, 0], { extrapolateRight: "clamp" });
  const col = tone === "danger" ? C.danger : tone === "safe" ? C.safe : C.mute;
  return (
    <AbsoluteFill style={{ alignItems: "flex-start", justifyContent: "flex-start", paddingLeft: 56, paddingTop: 128 }}>
      <div style={{ opacity: p, display: "flex", alignItems: "center", gap: 16, padding: "14px 28px", borderRadius: 999, background: "rgba(6,17,42,0.9)", border: `2px solid ${col}`, fontFamily: mono, fontSize: 32, fontWeight: 600, color: C.text }}>
        <span style={{ color: col, fontSize: 30 }}>{tone === "danger" ? "⚠" : "🔒"}</span>
        {url}
      </div>
    </AbsoluteFill>
  );
};

/** Cross-fades a scene in and out at the cut points. */
export const Fade: React.FC<{ dur: number; ov: number; first?: boolean; last?: boolean; children: React.ReactNode }> = ({ dur, ov, first, last, children }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame, [0, ov, dur - ov, dur], [first ? 1 : 0, 1, 1, last ? 1 : 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return <AbsoluteFill style={{ opacity: o }}>{children}</AbsoluteFill>;
};

/** Pulsing ring that points at the thing to notice (positions are screen pixels). */
export const Ring: React.FC<{ x: number; y: number; w: number; h: number; at: number; dur: number; color?: string }> = ({ x, y, w, h, at, dur, color = C.accent }) => (
  <Sequence from={Math.round(at * FPS)} durationInFrames={Math.round(dur * FPS)}>
    <RingInner x={x} y={y} w={w} h={h} color={color} />
  </Sequence>
);

const RingInner: React.FC<{ x: number; y: number; w: number; h: number; color: string }> = ({ x, y, w, h, color }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = interpolate(frame, [0, 8, durationInFrames - 6, durationInFrames], [0, 1, 1, 0], { extrapolateRight: "clamp" });
  const pulse = 0.5 + 0.5 * Math.sin(frame / 4);
  return (
    <div style={{ position: "absolute", left: x - 10, top: y - 10, width: w + 20, height: h + 20, borderRadius: 24, border: `4px solid ${color}`, opacity: p * (0.7 + 0.3 * pulse), boxShadow: `0 0 ${24 + pulse * 28}px ${color}` }} />
  );
};
