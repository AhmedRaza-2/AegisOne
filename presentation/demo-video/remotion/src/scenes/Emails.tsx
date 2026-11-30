import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FPS, mono, outfit } from "../theme";
import { Sfx } from "../components/Sfx";

const out = Easing.bezier(0.16, 1, 0.3, 1);

const PEOPLE = [
  { n: "Hina Raza", r: "Employee · FIN", c: "#5DB8FF" },
  { n: "Usman Tariq", r: "Employee · FIN", c: "#34D399" },
  { n: "Ayesha Khan", r: "Manager · HR", c: "#FF9F43" },
  { n: "Zain Abbas", r: "Employee · HR", c: "#B794F6" },
  { n: "Farah Siddiqui", r: "Manager · OPS", c: "#F687B3" },
];

/** Welcome email, using the wording of the real template the server sends to every employee. */
export const Emails: React.FC = () => {
  const frame = useCurrentFrame() / 2.0;
  const { fps } = useVideoConfig();
  const mail = spring({ frame, fps, config: { damping: 17, stiffness: 120 } });
  const count = Math.min(9, Math.floor(interpolate(frame, [6, 42], [0, 9.99], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })));
  const btn = interpolate(frame, [36, 46], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ fontFamily: outfit, background: `radial-gradient(1200px 760px at 40% 50%, ${C.panel} 0%, ${C.navy} 60%, ${C.bg} 100%)` }}>
      {/* the email */}
      <div style={{ position: "absolute", left: 130, top: 120, width: 940, scale: 0.92 + 0.08 * mail, opacity: mail, borderRadius: 28, background: "#FFFFFF", boxShadow: "0 40px 120px rgba(0,0,0,0.55)", overflow: "hidden", color: "#0f172a" }}>
        <div style={{ padding: "22px 34px", background: "#F1F5F9", borderBottom: "1px solid #E2E8F0" }}>
          <div style={{ fontSize: 30, fontWeight: 700 }}>Welcome to AegisOne — Complete Your Account Setup</div>
          <div style={{ fontSize: 24, color: "#64748B", marginTop: 4 }}>AegisOne Security Team · to hina.raza@novalogistics.pk</div>
        </div>
        <div style={{ padding: "26px 40px 34px" }}>
          <div style={{ textAlign: "center", fontSize: 34, fontWeight: 800, color: "#0A5ED6" }}>🛡️ AegisOne</div>
          <div style={{ fontSize: 40, fontWeight: 800, marginTop: 14 }}>Welcome, Hina!</div>
          <div style={{ display: "inline-block", marginTop: 8, padding: "5px 16px", borderRadius: 20, background: "#EFF6FF", color: "#1D4ED8", fontSize: 21, fontWeight: 700, letterSpacing: 0.6 }}>EMPLOYEE | FIN</div>
          <div style={{ marginTop: 20, padding: "20px 24px", border: "1px solid #E2E8F0", borderLeft: "5px solid #0A5ED6", borderRadius: 12, background: "#F8FAFC" }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: "#64748B", letterSpacing: 1 }}>ACCOUNT CREDENTIALS</div>
            <div style={{ fontFamily: mono, fontSize: 25, fontWeight: 700, marginTop: 10, background: "#F1F5F9", padding: "9px 14px", borderRadius: 8, border: "1px solid #CBD5E1" }}>hina.raza@novalogistics.pk</div>
            <div style={{ fontSize: 20, fontWeight: 700, color: "#64748B", marginTop: 14 }}>TEMPORARY PASSWORD</div>
            <div style={{ fontFamily: mono, fontSize: 27, fontWeight: 700, marginTop: 6, background: "#EFF6FF", color: "#1D4ED8", padding: "9px 14px", borderRadius: 8, border: "1px solid #BFDBFE" }}>AegisPass••••!</div>
          </div>
          <div style={{ textAlign: "center", marginTop: 24 }}>
            <span style={{ display: "inline-block", padding: "16px 44px", borderRadius: 10, background: "#0A5ED6", color: "#fff", fontSize: 28, fontWeight: 700, scale: 1 + 0.06 * btn, boxShadow: `0 0 ${btn * 40}px rgba(10,94,214,0.7)` }}>Log In to AegisOne</span>
          </div>
        </div>
      </div>

      {/* everyone else gets one too */}
      <div style={{ position: "absolute", left: 1150, top: 120, width: 650 }}>
        <div style={{ fontFamily: mono, fontSize: 26, letterSpacing: 3, color: C.mute, textTransform: "uppercase", marginBottom: 20 }}>Delivered</div>
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {PEOPLE.map((p, i) => {
            const t = interpolate(frame, [6 + i * 5, 16 + i * 5], [0, 1], { easing: out, extrapolateLeft: "clamp", extrapolateRight: "clamp" });
            return (
              <div key={p.n} style={{ opacity: t, translate: `${(1 - t) * 80}px 0px`, display: "flex", alignItems: "center", gap: 20, padding: "11px 22px", borderRadius: 20, background: C.panel2, border: `1.5px solid ${C.line}` }}>
                <span style={{ width: 50, height: 50, borderRadius: 25, background: p.c, color: C.navy, display: "grid", placeItems: "center", fontSize: 28, fontWeight: 800 }}>{p.n[0]}</span>
                <span style={{ flex: 1 }}>
                  <div style={{ fontSize: 34, fontWeight: 700, color: C.text }}>{p.n}</div>
                  <div style={{ fontSize: 24, color: C.mute }}>{p.r}</div>
                </span>
                <span style={{ fontSize: 34, color: C.safe }}>✉ ✓</span>
              </div>
            );
          })}
        </div>
        <div style={{ marginTop: 22, fontSize: 40, fontWeight: 800, color: C.text }}>
          <span style={{ color: C.accent, fontFamily: mono }}>{count}</span> logins sent, one per person
        </div>
      </div>
      <Sfx name="whoosh_in" at={0} vol={0.4} rate={1.3} />
      {PEOPLE.map((p, i) => <Sfx key={p.n} name="pop" at={(8 + i * 5) / FPS * 2.0} vol={0.34} rate={0.95 + i * 0.08} />)}
      <Sfx name="ding" at={38 / FPS * 2.0} vol={0.4} />
    </AbsoluteFill>
  );
};

export const emailFrames = Math.round(3.8 * FPS);
