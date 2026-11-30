import React from "react";
import { AbsoluteFill, Easing, interpolate, Series, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Video } from "@remotion/media";
import { C, FPS, H, W } from "../theme";
import { CURSORS } from "../cursors";
import { TYPING } from "../typing";
import { Sfx } from "./Sfx";

// The recordings are 2x device-pixel-ratio captures of a 1440x810 page. Give the player the FULL source size and shrink it
// with the camera transform; if it is laid out at 1920x1080 the zoom becomes an upscale of an already-reduced image (blurry).
const SRC_W = 2880;
const SRC_H = 1620;

/** [scale, focusX 0-1, focusY 0-1] of the recorded clip. 1 = the whole screen ("wide"). */
export type Cam = readonly [number, number, number];

/** A camera waypoint: `t` is how far through the shot (0-1) the camera should have arrived. */
export type Move = { t: number; cam: Cam };

export type SegSpec = {
  /** file inside public/clips */
  clip: string;
  /** raw seconds in the recording */
  from: number;
  to: number;
  /** playback speed; the shot lasts (to-from)/rate seconds */
  rate?: number;
  /** where the camera starts */
  cam: Cam;
  /** then glides through these waypoints (wide -> push in -> hold -> pull out) */
  moves?: Move[];
};

export const segFrames = (s: SegSpec) => Math.max(2, Math.round(((s.to - s.from) / (s.rate ?? 1)) * FPS));

const TOP_BAND = 128;
const PAGE_W = 1440; // CSS-pixel width of the recorded page; cursor positions are in these units

/** Mouse position (and button state) at source time `t`, linearly interpolated from the logged path. */
const cursorAt = (track: number[][], t: number): { x: number; y: number; down: number; lastDown: number } | null => {
  if (!track.length) return null;
  let lo = 0;
  let hi = track.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (track[mid][0] <= t) lo = mid;
    else hi = mid - 1;
  }
  const a = track[lo];
  const b = track[Math.min(lo + 1, track.length - 1)];
  const k = b[0] > a[0] ? Math.min(1, Math.max(0, (t - a[0]) / (b[0] - a[0]))) : 0;
  let lastDown = -1;
  for (let i = lo; i >= 0 && t - track[i][0] < 0.7; i--) {
    if (track[i][3] === 1 && (i === 0 || track[i - 1][3] === 0)) {
      lastDown = track[i][0];
      break;
    }
  }
  return { x: a[1] + (b[1] - a[1]) * k, y: a[2] + (b[2] - a[2]) * k, down: a[3], lastDown };
};

const Cursor: React.FC<{ x: number; y: number; ripple: number }> = ({ x, y, ripple }) => (
  <>
    {ripple >= 0 && ripple < 1 && (
      <div style={{ position: "absolute", left: x - 34, top: y - 34, width: 68, height: 68, borderRadius: 34, border: `4px solid ${C.accent}`, background: `${C.accent}33`, opacity: 1 - ripple, scale: 0.35 + ripple * 1.1 }} />
    )}
    <svg width="40" height="40" viewBox="0 0 24 24" style={{ position: "absolute", left: x - 6, top: y - 3, filter: "drop-shadow(0 3px 5px rgba(0,0,0,0.5))" }}>
      <path d="M4 2 L4 19 L8.6 14.9 L11.7 21.6 L14.4 20.4 L11.4 13.9 L17.6 13.6 Z" fill="#fff" stroke="#0A1931" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  </>
);
// Slow in, slow out: the camera accelerates and settles like a real operator's move.
const camEase = Easing.bezier(0.65, 0, 0.35, 1);

const clampCam = (s: number, fx: number, fy: number) => {
  const tx = Math.min(0, Math.max(W - W * s, W / 2 - fx * W * s));
  // a small band may open above the footage so page content never slides under the step tracker
  const ty = Math.min(TOP_BAND, Math.max(H - H * s, H / 2 - fy * H * s));
  return { tx, ty };
};

const camAt = (t: number, start: Cam, moves: Move[]): Cam => {
  const pts: Move[] = [{ t: 0, cam: start }, ...moves];
  for (let i = 1; i < pts.length; i++) {
    if (t <= pts[i].t) {
      const a = pts[i - 1];
      const b = pts[i];
      const k = b.t === a.t ? 1 : camEase((t - a.t) / (b.t - a.t));
      return [a.cam[0] + (b.cam[0] - a.cam[0]) * k, a.cam[1] + (b.cam[1] - a.cam[1]) * k, a.cam[2] + (b.cam[2] - a.cam[2]) * k];
    }
  }
  return pts[pts.length - 1].cam;
};


/** Clicks, keyboard and camera whooshes for one shot, placed from the same data that drives the picture. */
const SegAudio: React.FC<SegSpec> = ({ clip, from, to, rate = 1, cam, moves = [] }) => {
  const key = clip.replace(".mp4", "");
  const track = CURSORS[key] ?? [];
  const d = (to - from) / rate;
  const out: React.ReactNode[] = [];
  // mouse clicks
  for (let i = 0; i < track.length; i++) {
    if (track[i][3] === 1 && (i === 0 || track[i - 1][3] === 0) && track[i][0] >= from && track[i][0] < to) {
      out.push(<Sfx key={`c${i}`} name="click" at={(track[i][0] - from) / rate} vol={0.5} />);
    }
  }
  // typing
  (TYPING[key] ?? []).forEach(([a, b], i) => {
    const s0 = Math.max(a, from);
    const s1 = Math.min(b, to);
    if (s1 - s0 < 0.04) return;
    const len = Math.min(2.6, Math.max(0.3, (s1 - s0) / rate));
    out.push(<Sfx key={`t${i}`} name="typing" at={(s0 - from) / rate} dur={len} vol={0.42} />);
  });
  // camera moves: a whoosh whenever the zoom or framing changes noticeably
  const pts: Move[] = [{ t: 0, cam }, ...moves];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1].cam;
    const b = pts[i].cam;
    const mag = Math.abs(b[0] - a[0]) * 1.4 + Math.abs(b[1] - a[1]) * 0.6 + Math.abs(b[2] - a[2]) * 0.6;
    const span = (pts[i].t - pts[i - 1].t) * d;
    if (mag < 0.12 || span < 0.25) continue;
    out.push(<Sfx key={`w${i}`} name={b[0] >= a[0] ? "whoosh_in" : "whoosh_out"} at={pts[i - 1].t * d} rate={Math.min(1.8, Math.max(0.75, 0.9 / span))} vol={Math.min(0.62, 0.3 + mag * 0.5)} />);
  }
  return <>{out}</>;
};

const Seg: React.FC<SegSpec> = ({ clip, from, to, rate = 1, cam, moves = [] }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const t = interpolate(frame, [0, durationInFrames], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const [s, fx, fy] = camAt(t, cam, moves);
  const { tx, ty } = clampCam(s, fx, fy);
  const k = (s * W) / SRC_W;
  const srcT = from + (frame / FPS) * rate;
  const cur = cursorAt(CURSORS[clip.replace(".mp4", "")] ?? [], srcT);
  const unit = SRC_W / PAGE_W; // CSS px -> source px
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      <SegAudio clip={clip} from={from} to={to} rate={rate} cam={cam} moves={moves} />
      <div style={{ position: "absolute", left: 0, top: 0, width: SRC_W, height: SRC_H, transformOrigin: "0 0", translate: `${tx}px ${ty}px`, scale: (s * W) / SRC_W }}>
        <Video
          src={staticFile(`clips/${clip}`)}
          trimBefore={Math.round(from * FPS)}
          playbackRate={rate}
          muted
          objectFit="cover"
          style={{ width: SRC_W, height: SRC_H }}
        />
      </div>
      {cur && <Cursor x={tx + k * cur.x * unit} y={ty + k * cur.y * unit} ripple={cur.lastDown >= 0 ? (srcT - cur.lastDown) / rate / 0.4 : -1} />}
    </AbsoluteFill>
  );
};

/** A run of cuts/zooms from one or more recordings, played back-to-back. */
export const SegSeries: React.FC<{ segs: SegSpec[] }> = ({ segs }) => (
  <Series>
    {segs.map((s, i) => (
      <Series.Sequence key={i} durationInFrames={segFrames(s)} premountFor={FPS}>
        <Seg {...s} />
      </Series.Sequence>
    ))}
  </Series>
);

export const segsDuration = (segs: SegSpec[]) => segs.reduce((a, s) => a + segFrames(s), 0);
/** seconds at which shot `i` starts inside its series */
export const segStart = (segs: SegSpec[], i: number) => segs.slice(0, i).reduce((a, s) => a + segFrames(s), 0) / FPS;
