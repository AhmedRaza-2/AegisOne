import React from "react";
import { AbsoluteFill, Easing, interpolate, Sequence, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FPS, mono, outfit } from "../theme";
import { Sfx } from "./Sfx";

const out = Easing.bezier(0.16, 1, 0.3, 1);

export type IconName = "engines" | "explain" | "incident" | "chat" | "learn" | "drill" | "audit" | "api" | "scan";

/** Small line icons, drawn once, reused by the feature wall and the feature tags. */
export const Icon: React.FC<{ name: IconName; size?: number; color?: string }> = ({ name, size = 64, color = C.accent }) => {
  const p = { fill: "none", stroke: color, strokeWidth: 1.7, strokeLinecap: "round", strokeLinejoin: "round" } as const;
  const paths: Record<IconName, React.ReactNode> = {
    engines: (<><rect x="3" y="4" width="18" height="6" rx="1.5" {...p} /><rect x="3" y="14" width="18" height="6" rx="1.5" {...p} /><path d="M7 7h.01M7 17h.01M11 7h6M11 17h6" {...p} /></>),
    explain: (<><path d="M12 3l7 3v5c0 4.4-3 8-7 9.5C8 19 5 15.4 5 11V6z" {...p} /><path d="M9.5 11.5l2 2 3.5-4" {...p} /></>),
    incident: (<><path d="M12 3l9.5 17h-19z" {...p} /><path d="M12 10v4M12 17.2h.01" {...p} /></>),
    chat: (<><path d="M4 5h16v11H9l-5 4z" {...p} /><path d="M8 9.5h8M8 12.5h5" {...p} /></>),
    learn: (<><circle cx="6" cy="7" r="2" {...p} /><circle cx="18" cy="7" r="2" {...p} /><circle cx="12" cy="17" r="2.2" {...p} /><circle cx="12" cy="9" r="1.6" {...p} /><path d="M7.7 8l3 .8M16.3 8l-3 .8M11.2 10.4L10.6 15M12.8 10.4l.6 4.6" {...p} /></>),
    drill: (<><circle cx="12" cy="12" r="8.5" {...p} /><circle cx="12" cy="12" r="4.5" {...p} /><circle cx="12" cy="12" r="1" {...p} /></>),
    audit: (<><rect x="5" y="3" width="14" height="18" rx="2" {...p} /><path d="M8.5 8h7M8.5 12h7M8.5 16h4" {...p} /></>),
    api: (<><path d="M9 7l-5 5 5 5M15 7l5 5-5 5M13.5 5l-3 14" {...p} /></>),
    scan: (<><path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3" {...p} /><path d="M7 12h10" {...p} /></>),
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24">
      {paths[name]}
    </svg>
  );
};

const WALL: { icon: IconName; label: string }[] = [
  { icon: "engines", label: "5 AI engines: links, email, text, files, images" },
  { icon: "explain", label: "Explains every alert in plain words" },
  { icon: "incident", label: "Incident reports & review queue" },
  { icon: "chat", label: "Secure team chat & broadcasts" },
  { icon: "learn", label: "AI that learns on your own server" },
  { icon: "drill", label: "Phishing drills for staff" },
  { icon: "audit", label: "Plain-English audit trail" },
  { icon: "api", label: "SIEM & API integrations" },
];

/** "Everything included" wall: the whole feature list in one animated beat. */
export const FeatureWall: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const head = interpolate(frame, [0, 12], [0, 1], { easing: out, extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ fontFamily: outfit, color: C.text, background: `radial-gradient(1300px 800px at 50% 40%, ${C.accentDeep}55 0%, ${C.navy} 58%, ${C.bg} 100%)` }}>
      <div style={{ position: "absolute", top: 150, width: "100%", textAlign: "center", opacity: head, translate: `0px ${(1 - head) * 24}px`, fontSize: 88, fontWeight: 800, letterSpacing: -2.5 }}>
        And everything else is <span style={{ color: C.accent }}>built in</span>
      </div>
      <div style={{ position: "absolute", left: 130, top: 330, width: 1660, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 26 }}>
        {WALL.map((w, i) => {
          const s = spring({ frame: frame - 6 - i * 3, fps, config: { damping: 16, stiffness: 150 } });
          return (
            <div key={w.label} style={{ opacity: Math.min(1, s * 1.5), scale: 0.88 + 0.12 * s, display: "flex", alignItems: "center", gap: 26, padding: "26px 34px", borderRadius: 26, background: "rgba(15,35,64,0.92)", border: `2px solid ${C.line}` }}>
              <span style={{ width: 92, height: 92, borderRadius: 22, display: "grid", placeItems: "center", background: `${C.accent}1f`, border: `1.5px solid ${C.accent}55`, flex: "none" }}>
                <Icon name={w.icon} size={58} />
              </span>
              <span style={{ fontSize: 40, fontWeight: 600, lineHeight: 1.15 }}>{w.label}</span>
            </div>
          );
        })}
      </div>
      <Sfx name="whoosh_in" at={0} vol={0.4} rate={1.3} />
      {WALL.map((w, i) => <Sfx key={w.label} name="pop" at={(6 + i * 3) / FPS} vol={0.34} rate={0.9 + i * 0.07} />)}
    </AbsoluteFill>
  );
};

/** Big, readable feature label that rides on top of a real screen shot. */
export const FeatureTag: React.FC<{ at: number; dur: number; icon: IconName; title: string; sub: string }> = ({ at, dur, icon, title, sub }) => (
  <Sequence from={Math.round(at * FPS)} durationInFrames={Math.round(dur * FPS)} premountFor={FPS}>
    <TagInner icon={icon} title={title} sub={sub} />
  </Sequence>
);

const TagInner: React.FC<{ icon: IconName; title: string; sub: string }> = ({ icon, title, sub }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = interpolate(frame, [0, 10, durationInFrames - 7, durationInFrames], [0, 1, 1, 0], { easing: out, extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "flex-start", padding: "0 0 84px 70px", fontFamily: outfit }}>
      <div style={{ opacity: p, translate: `${(1 - p) * -40}px 0px`, display: "flex", alignItems: "center", gap: 26, padding: "22px 40px 22px 24px", borderRadius: 30, background: "rgba(6,17,42,0.92)", border: `2px solid ${C.accent}88`, boxShadow: "0 24px 70px rgba(0,0,0,0.55)" }}>
        <span style={{ width: 96, height: 96, borderRadius: 24, display: "grid", placeItems: "center", background: `${C.accent}22`, flex: "none" }}>
          <Icon name={icon} size={62} />
        </span>
        <span>
          <div style={{ fontSize: 56, fontWeight: 800, letterSpacing: -1, color: C.text, lineHeight: 1.05 }}>{title}</div>
          <div style={{ fontFamily: mono, fontSize: 28, color: C.accent, marginTop: 6, letterSpacing: 0.5 }}>{sub}</div>
        </span>
      </div>
      <Sfx name="pop" at={0.05} vol={0.4} rate={1.1} />
    </AbsoluteFill>
  );
};

export const wallFrames = Math.round(1.4 * FPS);
