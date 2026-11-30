import React from "react";
import { AbsoluteFill, Easing, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Video } from "@remotion/media";
import { C, FPS, mono, outfit } from "../theme";
import { M } from "../marks";
import { SegSeries, segsDuration, segStart, type Cam, type Move, type SegSpec } from "../components/Seg";
import { Cap, Ring, UrlPill } from "../components/Overlay";
import { FeatureTag, FeatureWall, wallFrames } from "../components/Feature";
import { Sfx } from "../components/Sfx";

const WIDE: Cam = [1, 0.5, 0.5];
/** playback-speed multiplier per clip: < 1 = slower, so every step is easy to follow in a ~2 minute film */
const SLOW: Record<string, number> = { "landing.mp4": 0.8, "setup.mp4": 0.7, "emp_login.mp4": 0.4, "emp_browse.mp4": 0.28, "admin.mp4": 0.4 };
const sg = (clip: string, from: number, to: number, rate: number, cam: Cam, moves?: Move[]): SegSpec => ({ clip, from, to, rate: rate * (SLOW[clip] ?? 1), cam, moves });
const EB = SLOW["emp_browse.mp4"];
const mv = (t: number, s: number, fx: number, fy: number): Move => ({ t, cam: [s, fx, fy] });

const Scrim: React.FC = () => (
  <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(6,17,42,0.5) 0%, rgba(6,17,42,0) 14%, rgba(6,17,42,0) 70%, rgba(6,17,42,0.62) 100%)", pointerEvents: "none" }} />
);

/** Pulsing "LIVE" badge for the real-time moment. */
const Live: React.FC<{ at: number; dur: number; text: string }> = ({ at, dur, text }) => (
  <Sequence from={Math.round(at * FPS)} durationInFrames={Math.round(dur * FPS)}>
    <LiveInner text={text} />
  </Sequence>
);
const LiveInner: React.FC<{ text: string }> = ({ text }) => {
  const frame = useCurrentFrame();
  const { durationInFrames, fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 14 } });
  const o = interpolate(frame, [durationInFrames - 8, durationInFrames], [1, 0], { extrapolateLeft: "clamp" });
  const pulse = 0.5 + 0.5 * Math.sin(frame / 3);
  return (
    <AbsoluteFill style={{ alignItems: "flex-end", paddingRight: 70, paddingTop: 136, fontFamily: outfit }}>
      <Sfx name="alert" at={0} vol={0.5} />
      <div style={{ opacity: s * o, scale: 0.9 + 0.1 * s, display: "flex", alignItems: "center", gap: 18, padding: "16px 34px", borderRadius: 999, background: "rgba(6,17,42,0.92)", border: `2px solid ${C.danger}`, color: C.text, fontSize: 40, fontWeight: 700 }}>
        <span style={{ width: 20, height: 20, borderRadius: 10, background: C.danger, boxShadow: `0 0 ${12 + pulse * 22}px ${C.danger}` }} />
        <span style={{ fontFamily: mono, color: C.danger, letterSpacing: 3, fontSize: 32 }}>LIVE</span>
        {text}
      </div>
    </AbsoluteFill>
  );
};

/* ───────────── 1 · landing page, then the registration form ───────────── */
const LD = M.landing;
export const landingSegs: SegSpec[] = [
  sg("landing.mp4", 0.3, LD.hero + 0.15, 1.1, WIDE, [mv(1, 1.3, 0.5, 0.34)]),                                          // hero, push in on the headline
  sg("landing.mp4", LD.features + 1.6, LD.more - 0.2, 0.9, [1.0, 0.5, 0.5], [mv(0.6, 1.25, 0.5, 0.5), mv(1, 1.3, 0.5, 0.48)]), // the feature cards settle
  sg("landing.mp4", LD.more - 0.1, LD.end, 0.9, WIDE, [mv(0.5, 1.2, 0.5, 0.5)]),                                         // more of the page
];
export const landingFrames = segsDuration(landingSegs);
export const Landing: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={landingSegs} />
    <Scrim />
    <Cap at={0.2} dur={2.2} n="1">A company finds AegisOne</Cap>
    <Cap at={segStart(landingSegs, 1) + 0.2} dur={2.4} n="1">Phishing protection that runs on their own server</Cap>
  </AbsoluteFill>
);

const PO = M.portal;
export const portalSegs: SegSpec[] = [
  sg("portal.mp4", PO.start, PO.step1_filled + 0.3, 1.9, [1.1, 0.5, 0.5], [mv(0.2, 1.35, 0.5, 0.5)]),       // company details
  sg("portal.mp4", PO.step2 - 0.2, PO.step2_filled + 0.3, 1.9, [1.1, 0.5, 0.5], [mv(0.2, 1.35, 0.5, 0.5)]),  // admin details
];
export const portalFrames = segsDuration(portalSegs);
export const Portal: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={portalSegs} />
    <Scrim />
    <Cap at={0.2} dur={3.2} n="1">Registers the company: name, industry, country</Cap>
    <Cap at={segStart(portalSegs, 1) + 0.2} dur={3.2} n="1">and the person who will be the admin</Cap>
  </AbsoluteFill>
);

/* ───────────── 4 · setup wizard ───────────── */
const S = M.setup;
export const wizardSegs: SegSpec[] = [
  sg("setup.mp4", S.start + 0.3, S.welcome + 1.5, 3.4, [1.0, 0.5, 0.5], [mv(0.3, 1.45, 0.5, 0.5), mv(0.85, 1.45, 0.5, 0.5)]),
  sg("setup.mp4", S.welcome + 1.5, S.step2, 3.4, [1.2, 0.6, 0.5]),
  sg("setup.mp4", S.csv_loaded - 1.4, S.csv_loaded + 2.4, 1.8, [1.0, 0.55, 0.5], [mv(0.4, 1.25, 0.6, 0.55), mv(0.9, 1.25, 0.6, 0.55)]),
  sg("setup.mp4", S.step3 - 2.2, S.step3 + 0.2, 1.3, [1.0, 0.55, 0.5], [mv(0.3, 1.2, 0.56, 0.3), mv(0.85, 1.2, 0.56, 0.45)]),
  sg("setup.mp4", S.step4, S.dispatch + 1.6, 4.0, [1.2, 0.6, 0.52], [mv(1, 1.0, 0.5, 0.5)]),
];
export const wizardFrames = segsDuration(wizardSegs);
export const Wizard: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={wizardSegs} />
    <Scrim />
    <Cap at={0.2} dur={3.2}>Admin creates the account on their own server</Cap>
    <Cap at={segStart(wizardSegs, 2) + 0.1} dur={2.6}>Upload the staff list (CSV)</Cap>
    <Cap at={segStart(wizardSegs, 3) + 0.15} dur={2.4} tone="safe">10 accounts checked · 0 errors</Cap>
    <Cap at={segStart(wizardSegs, 4) + 0.1} dur={3}>Accounts created · logins sent</Cap>
  </AbsoluteFill>
);

/* ───────────── 5 · employee ───────────── */
const L = M.emp_login;
const B = M.emp_browse;
export const empLoginSegs: SegSpec[] = [sg("emp_login.mp4", 0.9, L.modal + 0.2, 7.0, [1.0, 0.5, 0.5], [mv(0.25, 1.4, 0.5, 0.5), mv(0.85, 1.4, 0.5, 0.52)])];
export const empLoginFrames = segsDuration(empLoginSegs);
export const EmpLogin: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={empLoginSegs} />
    <Scrim />
    <Cap at={0.2} dur={3.2}>Employees sign in to their dashboard</Cap>
  </AbsoluteFill>
);

/** The extension popup being signed in. */
export const popupFrames = Math.round(3.5 * FPS);
export const EmpPopup: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = interpolate(frame, [0, 8, durationInFrames - 6, durationInFrames], [0, 1, 1, 0], { extrapolateRight: "clamp" });
  const ease = Easing.bezier(0.16, 1, 0.3, 1);
  const s = interpolate(frame, [0, 14], [0.9, 1], { easing: ease, extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: `radial-gradient(1000px 700px at 50% 50%, ${C.panel} 0%, ${C.navy} 65%, ${C.bg} 100%)`, alignItems: "center", justifyContent: "center", fontFamily: outfit }}>
      <div style={{ opacity: p, scale: s, display: "flex", alignItems: "center", gap: 80 }}>
        <div style={{ position: "relative", width: 600, height: 930, borderRadius: 30, overflow: "hidden", border: `3px solid ${C.line}`, boxShadow: "0 40px 120px rgba(0,0,0,0.6)" }}>
          <Sfx name="click" at={0.39} vol={0.5} />
          <Sfx name="typing" at={0.56} dur={1.0} vol={0.4} />
          <Sfx name="click" at={1.99} vol={0.5} />
          <Sfx name="typing" at={2.16} dur={0.6} vol={0.4} />
          <Sfx name="chime" at={2.8} vol={0.4} />
          <Video src={staticFile("clips/emp_popup.mp4")} trimBefore={Math.round(0.6 * FPS)} playbackRate={1.5} muted objectFit="cover" style={{ position: "absolute", left: 0, top: 0, width: 2160, height: 1215 }} />
        </div>
        <div style={{ width: 640 }}>
          <div style={{ fontSize: 80, fontWeight: 800, letterSpacing: -2, lineHeight: 1.05, color: C.text }}>Sign in once, <span style={{ color: C.accent }}>protection is on</span></div>
          <div style={{ fontSize: 42, color: C.mute, marginTop: 22 }}>Every page they open is now checked.</div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const safeSegs: SegSpec[] = [sg("emp_browse.mp4", Math.max(0.2, B.safe - 1.0), B.nav_phish - 0.1, 1.6, WIDE, [mv(0.4, 1.9, 0.9, 0.86), mv(1, 1.9, 0.9, 0.86)])];
export const phishSegs: SegSpec[] = [sg("emp_browse.mp4", B.nav_phish + 0.2, B.detected + 0.9, 2.1, [1.2, 0.7, 0.6], [mv(0.4, 1.9, 0.9, 0.86), mv(0.8, 1.9, 0.9, 0.86), mv(1, 1.5, 0.8, 0.75)])];
export const explainSegs: SegSpec[] = [sg("emp_browse.mp4", B.explain - 1.2, B.explain + 4.6, 4.8, WIDE, [mv(0.3, 1.55, 0.84, 0.5), mv(0.9, 1.55, 0.84, 0.55)])];
export const credsSegs: SegSpec[] = [sg("emp_browse.mp4", B.typed_creds - 2.4, B.alert + 0.8, 5.0, WIDE, [mv(0.4, 1.5, 0.7, 0.68), mv(1, 1.5, 0.7, 0.68)])];
export const safeFrames = segsDuration(safeSegs);
export const phishFrames = segsDuration(phishSegs);
export const explainFrames = segsDuration(explainSegs);
export const credsFrames = segsDuration(credsSegs);

export const Safe: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={safeSegs} />
    <Scrim />
    <UrlPill url="portal.novalogistics.pk/docs.html" tone="safe" at={0} dur={safeFrames / FPS} />
    <Cap at={0.1} dur={safeFrames / FPS - 0.1} tone="safe">Normal page → safe</Cap>
  </AbsoluteFill>
);
export const Phish: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={phishSegs} />
    <Scrim />
    <Sfx name="alert" at={(B.detected - (B.nav_phish + 0.2)) / (2.1 * EB)} vol={0.6} />
    <UrlPill url="hbl-corp-verify.info/login" tone="danger" at={0} dur={phishFrames / FPS} />
    <Cap at={0.1} dur={phishFrames / FPS - 0.1} tone="danger">Fake bank page → caught in real time</Cap>
  </AbsoluteFill>
);
export const Explain: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={explainSegs} />
    <Scrim />
    <Cap at={0.1} dur={explainFrames / FPS - 0.1} pos="topleft">AI explains why, in plain words</Cap>
  </AbsoluteFill>
);
export const Creds: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={credsSegs} />
    <Scrim />
    <Sfx name="alert" at={(B.alert - (B.typed_creds - 2.4)) / (5.0 * EB)} vol={0.65} />
    <Cap at={0.1} dur={credsFrames / FPS - 0.1} tone="danger" pos="topleft">Typing a password? Warned before it's sent</Cap>
  </AbsoluteFill>
);

/* ───────────── 6 · admin: real-time monitoring ───────────── */
const A = M.admin;
export const adminSegs: SegSpec[] = [
  sg("admin.mp4", A.home - 0.2, A.stats_swept + 0.1, 2.4, WIDE, [mv(0.32, 1.25, 0.6, 0.3), mv(0.95, 1.25, 0.6, 0.3)]),          // wide, then in on the five stat cards
  sg("admin.mp4", A.live - 2.6, A.live + 0.3, 1.25, [1.25, 0.6, 0.3], [mv(0.25, 2.0, 0.75, 0.38), mv(1, 2.0, 0.75, 0.38)]),   // an attack lands; Refresh; scans and threats tick up
  sg("admin.mp4", A.live + 0.9, A.depts + 1.9, 2.6, [1.0, 0.5, 0.5], [mv(0.4, 1.25, 0.6, 0.6), mv(0.75, 1.25, 0.6, 0.6), mv(1, 1.0, 0.5, 0.5)]), // departments, then zoom out
  sg("admin.mp4", A.incidents - 0.6, A.detail + 1.6, 2.6, [1.15, 0.5, 0.45], [mv(0.5, 1.15, 0.5, 0.45), mv(0.72, 1.6, 0.5, 0.5), mv(1, 1.6, 0.5, 0.5)]), // incident queue -> explained
  sg("admin.mp4", A.users - 0.3, A.add_filled + 0.2, 8.0, [1.1, 0.5, 0.5], [mv(0.2, 1.3, 0.5, 0.52), mv(1, 1.3, 0.5, 0.52)]),    // add a person
  sg("admin.mp4", A.user_created + 0.5, A.user_disabled, 4.0, [1.5, 0.62, 0.38], [mv(1, 1.7, 0.66, 0.4)]),                           // ...and disable them
];
export const adminFrames = segsDuration(adminSegs);
export const Admin: React.FC = () => (
  <AbsoluteFill>
    <SegSeries segs={adminSegs} />
    <Scrim />
    <Cap at={0.2} dur={3.4}>Admin sees the whole company live</Cap>
    <Live at={segStart(adminSegs, 1) + 0.4} dur={3.6} text="two employees just got phished" />
    <Cap at={segStart(adminSegs, 1) + 4.1} dur={2.4} tone="safe">numbers update as it happens</Cap>
    <Sfx name="blip" at={segStart(adminSegs, 1) + 4.6} vol={0.5} rate={1.2} />
    <Sfx name="blip" at={segStart(adminSegs, 1) + 4.75} vol={0.5} rate={1.5} />
    <Cap at={segStart(adminSegs, 3) + 2.2} dur={3}>Every incident, explained</Cap>
    <Cap at={segStart(adminSegs, 4) + 0.2} dur={4.5}>Add or disable people in seconds</Cap>
  </AbsoluteFill>
);

/* ───────────── 7 · the rest of the platform ───────────── */
const shot = (from: number, to: number, rate: number, cam: Cam, moves: Move[]) => [sg("admin.mp4", from, to, rate, cam, moves)];
export const commSegs = shot(A.comm + 2.4, A.chat_sent + 1.1, 3.6, [1.0, 0.5, 0.5], [mv(0.25, 1.5, 0.6, 0.6), mv(1, 1.5, 0.6, 0.6)]);
export const modelsSegs = shot(A.models - 0.3, A.models + 1.5, 1.5, [1.0, 0.5, 0.45], [mv(0.35, 1.4, 0.5, 0.36), mv(1, 1.4, 0.5, 0.36)]);
export const awarenessSegs = shot(A.exercise - 1.6, A.exercise + 0.4, 1.7, [1.0, 0.5, 0.5], [mv(0.3, 1.5, 0.5, 0.58), mv(1, 1.5, 0.5, 0.58)]);
export const auditSegs = shot(A.audit - 1.0, A.audit + 0.25, 1.1, [1.0, 0.5, 0.5], [mv(0.3, 1.45, 0.55, 0.45), mv(1, 1.45, 0.55, 0.5)]);
export const scanSegs = shot(A.scan_done - 3.6, A.scan_done + 0.6, 3.6, [1.0, 0.5, 0.5], [mv(0.4, 1.4, 0.5, 0.68), mv(1, 1.4, 0.5, 0.68)]);

const FeatureShot: React.FC<{ segs: SegSpec[]; icon: React.ComponentProps<typeof FeatureTag>["icon"]; title: string; sub: string }> = ({ segs, icon, title, sub }) => {
  const d = segsDuration(segs) / FPS;
  return (
    <AbsoluteFill>
      <SegSeries segs={segs} />
      <Scrim />
      <FeatureTag at={0.12} dur={d - 0.12} icon={icon} title={title} sub={sub} />
    </AbsoluteFill>
  );
};

export const Comm: React.FC = () => <FeatureShot segs={commSegs} icon="chat" title="Secure team chat" sub="admin ↔ managers ↔ employees · org broadcast" />;
export const Models: React.FC = () => <FeatureShot segs={modelsSegs} icon="learn" title="AI that learns from your team" sub="report → verify → learn → safety check" />;
export const Awareness: React.FC = () => <FeatureShot segs={awarenessSegs} icon="drill" title="Phishing drills for staff" sub="safe exercises · click & report rates" />;
export const Audit: React.FC = () => <FeatureShot segs={auditSegs} icon="audit" title="Plain-English audit trail" sub="who did what, always on record" />;
export const Scan: React.FC = () => <><Sfx name="chime" at={1.0} vol={0.4} /><FeatureShot segs={scanSegs} icon="scan" title="Scan anything, instantly" sub="links · text · files · images, on local AI" /></>;

export const commFrames = segsDuration(commSegs);
export const modelsFrames = segsDuration(modelsSegs);
export const awarenessFrames = segsDuration(awarenessSegs);
export const auditFrames = segsDuration(auditSegs);
export const scanFrames = segsDuration(scanSegs);

export const FeaturesScene: React.FC = () => (
  <AbsoluteFill>
    <Sequence durationInFrames={wallFrames}><FeatureWall /></Sequence>
    <Sequence from={wallFrames} durationInFrames={commFrames} premountFor={FPS}><Comm /></Sequence>
    <Sequence from={wallFrames + commFrames} durationInFrames={modelsFrames} premountFor={FPS}><Models /></Sequence>
    <Sequence from={wallFrames + commFrames + modelsFrames} durationInFrames={awarenessFrames} premountFor={FPS}><Awareness /></Sequence>
    <Sequence from={wallFrames + commFrames + modelsFrames + awarenessFrames} durationInFrames={auditFrames} premountFor={FPS}><Audit /></Sequence>
    <Sequence from={wallFrames + commFrames + modelsFrames + awarenessFrames + auditFrames} durationInFrames={scanFrames} premountFor={FPS}><Scan /></Sequence>
  </AbsoluteFill>
);
export const featuresFrames = wallFrames + commFrames + modelsFrames + awarenessFrames + auditFrames + scanFrames;

export { Ring };
