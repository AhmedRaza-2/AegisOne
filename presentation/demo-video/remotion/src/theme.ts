import { loadFont as loadOutfit } from "@remotion/google-fonts/Outfit";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";

export const outfit = loadOutfit("normal", { weights: ["400", "500", "600", "700", "800"], subsets: ["latin"] }).fontFamily;
export const mono = loadMono("normal", { weights: ["400", "600", "700"], subsets: ["latin"] }).fontFamily;

export const W = 1920;
export const H = 1080;
export const FPS = 30;

// AegisOne brand: deep navy + electric blue, orange for danger, green for safe.
export const C = {
  bg: "#06112A",
  navy: "#0A1931",
  panel: "#0F2340",
  panel2: "#12284A",
  line: "#24446C",
  accent: "#5DB8FF",
  accentDeep: "#2F6690",
  text: "#EEF4FB",
  mute: "#9FB6CE",
  safe: "#34D399",
  warn: "#FF9F43",
  danger: "#FF5C6C",
  paper: "#F3F7FB",
  ink: "#0A1931",
} as const;

export const sec = (s: number) => Math.round(s * FPS);
