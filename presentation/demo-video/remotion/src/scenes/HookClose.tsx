import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FPS, mono, outfit } from "../theme";
import { Sfx } from "../components/Sfx";

const out = Easing.bezier(0.16, 1, 0.3, 1);

const Backdrop: React.FC<{ glow?: string }> = ({ glow = C.accentDeep }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ background: `radial-gradient(1300px 800px at 50% 42%, ${glow}55 0%, ${C.navy} 55%, ${C.bg} 100%)` }}>
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${C.line}55 1px, transparent 1px), linear-gradient(90deg, ${C.line}55 1px, transparent 1px)`,
          backgroundSize: "96px 96px",
          backgroundPosition: `${-frame * 0.6}px ${-frame * 0.3}px`,
          maskImage: "radial-gradient(ellipse at 50% 45%, black 20%, transparent 72%)",
          opacity: 0.55,
        }}
      />
    </AbsoluteFill>
  );
};

const Logo: React.FC<{ size: number }> = ({ size }) => (
  <Img src={staticFile("img/logo.png")} style={{ width: size * 1.5, height: size, objectFit: "contain", filter: "drop-shadow(0 0 60px rgba(93,184,255,0.55))" }} />
);

export const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const a = interpolate(frame, [3, 14], [0, 1], { easing: out, extrapolateRight: "clamp", extrapolateLeft: "clamp" });
  const aOut = interpolate(frame, [30, 38], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const b = interpolate(frame, [34, 48], [0, 1], { easing: out, extrapolateRight: "clamp", extrapolateLeft: "clamp" });
  const flash = interpolate(frame, [32, 37, 46], [0, 0.35, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ fontFamily: outfit, color: C.text }}>
      <Backdrop />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 10 }}>
        <div style={{ scale: 0.55 + 0.45 * s, opacity: Math.min(1, s * 1.4), marginTop: -150 }}>
          <Logo size={330} />
        </div>
        <div style={{ position: "absolute", top: 640, width: 1700, textAlign: "center" }}>
          <div style={{ opacity: a * aOut, translate: `0px ${(1 - a) * 30}px`, fontSize: 118, fontWeight: 800, letterSpacing: -3, color: C.warn }}>One fake email. One click.</div>
          <div style={{ position: "absolute", left: 0, right: 0, top: 0, opacity: b, translate: `0px ${(1 - b) * 30}px`, fontSize: 118, fontWeight: 800, letterSpacing: -3 }}>
            <span style={{ color: C.accent }}>AegisOne</span> stops it.
          </div>
        </div>
        <div style={{ position: "absolute", top: 860, opacity: b, fontFamily: mono, fontSize: 36, letterSpacing: 5, color: C.mute, textTransform: "uppercase" }}>sign-up to protected in 6 steps</div>
      </AbsoluteFill>
      <AbsoluteFill style={{ background: C.warn, opacity: flash, mixBlendMode: "screen" }} />
      <Sfx name="ding" at={0.12} vol={0.5} rate={0.8} />
      <Sfx name="click" at={0.95} vol={0.6} />
      <Sfx name="impact" at={1.13} vol={0.75} />
      <Sfx name="shimmer" at={1.3} vol={0.3} />
    </AbsoluteFill>
  );
};

export const Closing: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 18 } });
  const p = (d: number) => interpolate(frame, [d, d + 14], [0, 1], { easing: out, extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const chips = ["Runs on your own server", "AI models never leave your office", "Admin, manager and employee dashboards"];
  return (
    <AbsoluteFill style={{ fontFamily: outfit, color: C.text }}>
      <Backdrop glow={C.accent} />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        {/* server with a lock: the 'stays in-house' idea in one picture */}
        <div style={{ position: "absolute", top: 118, scale: 0.7 + 0.3 * s, opacity: s }}>
          <svg width="260" height="200" viewBox="0 0 260 200" fill="none">
            <rect x="20" y="20" width="220" height="48" rx="12" fill={C.panel2} stroke={C.accent} strokeWidth="3" />
            <rect x="20" y="76" width="220" height="48" rx="12" fill={C.panel2} stroke={C.accent} strokeWidth="3" />
            <circle cx="52" cy="44" r="7" fill={C.safe} />
            <circle cx="52" cy="100" r="7" fill={C.safe} />
            <rect x="92" y="38" width="110" height="12" rx="6" fill={C.line} />
            <rect x="92" y="94" width="110" height="12" rx="6" fill={C.line} />
            <rect x="92" y="122" width="76" height="62" rx="12" fill={C.navy} stroke={C.accent} strokeWidth="4" />
            <path d="M108 122 v-14 a22 22 0 0 1 44 0 v14" stroke={C.accent} strokeWidth="5" fill="none" strokeLinecap="round" />
            <circle cx="130" cy="152" r="7" fill={C.accent} />
          </svg>
        </div>
        <div style={{ position: "absolute", top: 400, width: 1700, textAlign: "center", opacity: p(5), translate: `0px ${(1 - p(5)) * 36}px`, fontSize: 112, fontWeight: 800, letterSpacing: -3, lineHeight: 1.05 }}>
          Your data stays <span style={{ color: C.accent }}>in-house.</span>
        </div>
        <div style={{ position: "absolute", top: 640, display: "flex", gap: 18 }}>
          {chips.map((t, i) => (
            <div key={t} style={{ opacity: p(14 + i * 5), translate: `0px ${(1 - p(14 + i * 5)) * 24}px`, padding: "14px 26px", borderRadius: 999, background: "rgba(15,35,64,0.9)", border: `2px solid ${C.line}`, fontSize: 32, fontWeight: 600, whiteSpace: "nowrap" }}>
              <span style={{ color: C.safe, marginRight: 12 }}>✓</span>
              {t}
            </div>
          ))}
        </div>
        <div style={{ position: "absolute", top: 790, opacity: p(34), display: "flex", alignItems: "center", gap: 20 }}>
          <Img src={staticFile("img/logo.png")} style={{ width: 150, height: 100, objectFit: "contain" }} />
          <div style={{ fontSize: 60, fontWeight: 800, letterSpacing: -1.5 }}>AegisOne</div>
          <div style={{ width: 3, height: 54, background: C.line, margin: "0 8px" }} />
          <div style={{ fontSize: 38, color: C.mute, fontWeight: 500 }}>AI phishing prevention for Pakistani companies</div>
        </div>
        <Sfx name="impact" at={0.05} vol={0.35} rate={1.2} />
        {chips.map((t, i) => <Sfx key={t} name="pop" at={(14 + i * 5) / FPS} vol={0.35} rate={1 + i * 0.12} />)}
        <Sfx name="shimmer" at={34 / FPS} vol={0.45} />
        <div style={{ position: "absolute", bottom: 54, opacity: p(42), fontFamily: mono, fontSize: 28, letterSpacing: 2, color: C.mute }}>
          Air University · Ahmed Raza · Muhammad Muhid · Ali Bin Mohsin
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const hookFrames = Math.round(3.4 * FPS);
export const closingFrames = Math.round(4.6 * FPS);
