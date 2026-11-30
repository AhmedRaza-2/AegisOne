import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FPS, mono, outfit } from "../theme";
import { Sfx } from "../components/Sfx";

const out = Easing.bezier(0.16, 1, 0.3, 1);
const Bg: React.FC = () => (
  <AbsoluteFill style={{ background: `radial-gradient(1200px 760px at 50% 50%, ${C.panel} 0%, ${C.navy} 60%, ${C.bg} 100%)` }} />
);

/** The portal approving a registration. A simplified illustration, not a recording. */
export const Approve: React.FC = () => {
  const frame = useCurrentFrame() / 2.2;
  const { fps } = useVideoConfig();
  const card = spring({ frame, fps, config: { damping: 16, stiffness: 110 } });
  const flip = interpolate(frame, [14, 22], [0, 1], { easing: out, extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const check = spring({ frame: frame - 20, fps, config: { damping: 12, stiffness: 160 } });
  const key = (d: number) => interpolate(frame, [d, d + 12], [0, 1], { easing: out, extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const approved = flip > 0.5;
  return (
    <AbsoluteFill style={{ fontFamily: outfit, color: C.text }}>
      <Bg />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ scale: 0.86 + 0.14 * card, opacity: card, width: 1180, borderRadius: 40, background: C.panel2, border: `2px solid ${approved ? C.safe : C.line}`, boxShadow: `0 40px 120px rgba(0,0,0,0.5), 0 0 ${approved ? 80 : 0}px ${C.safe}33`, padding: "52px 64px", marginTop: -40 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div>
              <div style={{ fontFamily: mono, fontSize: 28, letterSpacing: 4, color: C.mute, textTransform: "uppercase" }}>New organization</div>
              <div style={{ fontSize: 62, fontWeight: 800, letterSpacing: -1.5, marginTop: 6, whiteSpace: "nowrap" }}>Nova Logistics (Pvt) Ltd</div>
              <div style={{ fontSize: 38, color: C.mute, marginTop: 6 }}>Admin: Sana Malik · Pakistan</div>
            </div>
            <div style={{ position: "relative", width: 300, height: 84 }}>
              <div style={{ position: "absolute", inset: 0, borderRadius: 999, display: "grid", placeItems: "center", background: `${C.warn}22`, border: `2px solid ${C.warn}`, color: C.warn, fontSize: 36, fontWeight: 700, opacity: 1 - flip }}>Pending review</div>
              <div style={{ position: "absolute", inset: 0, borderRadius: 999, display: "flex", alignItems: "center", justifyContent: "center", gap: 14, background: `${C.safe}22`, border: `2px solid ${C.safe}`, color: C.safe, fontSize: 36, fontWeight: 700, opacity: flip }}>
                <span style={{ scale: check, display: "inline-block" }}>✓</span> Approved
              </div>
            </div>
          </div>
          <div style={{ height: 2, background: C.line, margin: "40px 0 34px" }} />
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
            {[
              ["Organization ID", "org_nova_4f2a•••", 22],
              ["License key", "lic_••••••••••9021", 27],
              ["Deployment token", "dep_••••••••••c7e1", 32],
              ["Install command", "ready · copy & run", 37],
            ].map(([k, v, d]) => (
              <div key={k as string} style={{ opacity: key(d as number), translate: `0px ${(1 - key(d as number)) * 18}px`, padding: "22px 28px", borderRadius: 22, background: C.navy, border: `1.5px solid ${C.line}` }}>
                <div style={{ fontSize: 28, color: C.mute, fontWeight: 500 }}>{k}</div>
                <div style={{ fontFamily: mono, fontSize: 38, fontWeight: 600, color: k === "Install command" ? C.safe : C.accent, marginTop: 6 }}>{v}</div>
              </div>
            ))}
          </div>
        </div>
      </AbsoluteFill>
      <Sfx name="whoosh_in" at={0} vol={0.35} rate={1.4} />
      <Sfx name="thud" at={14 / FPS * 2.2} vol={0.65} />
      <Sfx name="chime" at={20 / FPS * 2.2} vol={0.45} />
      {[22, 27, 32, 37].map((f, i) => <Sfx key={f} name="blip" at={f / FPS * 2.2} vol={0.3} rate={1 + i * 0.12} />)}
      <div style={{ position: "absolute", right: 56, bottom: 36, fontFamily: mono, fontSize: 22, letterSpacing: 2, color: C.mute, opacity: 0.8 }}>PORTAL APPROVAL · SIMPLIFIED ILLUSTRATION</div>
    </AbsoluteFill>
  );
};

type Line = { at: number; text: string; kind: "cmd" | "ok" | "dim" };
const LINES: Line[] = [
  { at: 3, text: "docker compose pull", kind: "cmd" },
  { at: 14, text: "✔ aegisone-db         pulled", kind: "ok" },
  { at: 17, text: "✔ aegisone-backend    pulled", kind: "ok" },
  { at: 20, text: "✔ aegisone-dashboard  pulled", kind: "ok" },
  { at: 26, text: "docker compose up -d", kind: "cmd" },
  { at: 42, text: "✔ aegisone-db         Healthy", kind: "ok" },
  { at: 46, text: "✔ aegisone-backend    Started", kind: "ok" },
  { at: 50, text: "✔ aegisone-dashboard  Started", kind: "ok" },
];

/** Installing the stack on the customer's own server: the real two commands the portal gives them. */
export const Install: React.FC = () => {
  const frame = useCurrentFrame() / 2.2;
  const { fps } = useVideoConfig();
  const win = spring({ frame, fps, config: { damping: 18 } });
  const srv = interpolate(frame, [54, 64], [0, 1], { easing: out, extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ fontFamily: outfit, color: C.text }}>
      <Bg />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ scale: 0.92 + 0.08 * win, opacity: win, width: 1500, borderRadius: 30, background: "#050B1C", border: `2px solid ${C.line}`, boxShadow: "0 40px 120px rgba(0,0,0,0.55)", overflow: "hidden", marginTop: -30 }}>
          <div style={{ height: 64, background: C.panel, display: "flex", alignItems: "center", gap: 14, padding: "0 26px" }}>
            {["#FF5C6C", "#FF9F43", "#34D399"].map((c) => (
              <span key={c} style={{ width: 20, height: 20, borderRadius: 10, background: c }} />
            ))}
            <span style={{ marginLeft: 18, fontFamily: mono, fontSize: 26, color: C.mute }}>company-server — bash</span>
          </div>
          <div style={{ padding: "34px 44px 40px", fontFamily: mono, fontSize: 40, lineHeight: 1.62, minHeight: 560 }}>
            {LINES.map((l) => {
              if (frame < l.at) return null;
              const full = l.text;
              const typed = l.kind === "cmd" ? full.slice(0, Math.floor((frame - l.at) * 1.7)) : full;
              return (
                <div key={l.text} style={{ color: l.kind === "ok" ? C.safe : C.text, whiteSpace: "pre" }}>
                  {l.kind === "cmd" && <span style={{ color: C.accent }}>$ </span>}
                  {typed}
                </div>
              );
            })}
            <div style={{ marginTop: 14, opacity: srv, fontFamily: outfit, fontSize: 42, fontWeight: 700, color: C.accent }}>→ Dashboard is live on the company's own server</div>
          </div>
        </div>
      </AbsoluteFill>
      <Sfx name="typing" at={3 / FPS * 2.2} dur={11 / FPS * 2.2} vol={0.4} />
      <Sfx name="typing" at={26 / FPS * 2.2} dur={12 / FPS * 2.2} vol={0.4} />
      {[14, 17, 20, 42, 46, 50].map((f) => <Sfx key={f} name="blip" at={f / FPS * 2.2} vol={0.28} rate={1.25} />)}
      <Sfx name="chime" at={55 / FPS * 2.2} vol={0.5} />
    </AbsoluteFill>
  );
};

export const approveFrames = Math.round(3.8 * FPS);
export const installFrames = Math.round(5.2 * FPS);
