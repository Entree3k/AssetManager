// Catppuccin flavors and Rosé Pine variants as CSS variables, with an accent
// that follows the server: Plex gold → Yellow, Jellyfin purple → Mauve.
// Each brand also gets a second color for gradients, echoing the real logos:
// Plex yellow→peach, Jellyfin mauve→sapphire.
// Rosé Pine is mapped onto Catppuccin's color names so the whole app reads it
// through the same --ctp-* variables.
import { flavors } from "@catppuccin/palette";
import type { Flavor, Server } from "./types";

export const FLAVORS: { id: Flavor; name: string; note: string; family: "Catppuccin" | "Rosé Pine" }[] = [
  { id: "latte", name: "Latte", note: "Light", family: "Catppuccin" },
  { id: "frappe", name: "Frappé", note: "Muted dark", family: "Catppuccin" },
  { id: "macchiato", name: "Macchiato", note: "Medium dark", family: "Catppuccin" },
  { id: "mocha", name: "Mocha", note: "Darkest", family: "Catppuccin" },
  { id: "rosepine-dawn", name: "Dawn", note: "Light", family: "Rosé Pine" },
  { id: "rosepine-moon", name: "Moon", note: "Medium dark", family: "Rosé Pine" },
  { id: "rosepine", name: "Rosé Pine", note: "Darkest", family: "Rosé Pine" },
];

type Rgb = { r: number; g: number; b: number };
type Color = { hex: string; rgb: Rgb };
type CtpName = keyof typeof flavors.mocha.colors;
export type Palette = { dark: boolean; colors: Record<CtpName, Color> };

/** The Rosé Pine palette (rosepinetheme.com), by its own role names. */
const ROSE_PINE = {
  "rosepine": { dark: true, base: "#191724", surface: "#1f1d2e", overlay: "#26233a", muted: "#6e6a86", subtle: "#908caa",
    text: "#e0def4", love: "#eb6f92", gold: "#f6c177", rose: "#ebbcba", pine: "#31748f", foam: "#9ccfd8", iris: "#c4a7e7",
    hlLow: "#21202e", hlMed: "#403d52", hlHigh: "#524f67" },
  "rosepine-moon": { dark: true, base: "#232136", surface: "#2a273f", overlay: "#393552", muted: "#6e6a86", subtle: "#908caa",
    text: "#e0def4", love: "#eb6f92", gold: "#f6c177", rose: "#ea9a97", pine: "#3e8fb0", foam: "#9ccfd8", iris: "#c4a7e7",
    hlLow: "#2a283e", hlMed: "#44415a", hlHigh: "#56526e" },
  "rosepine-dawn": { dark: false, base: "#faf4ed", surface: "#fffaf3", overlay: "#f2e9e1", muted: "#9893a5", subtle: "#797593",
    text: "#464261", love: "#b4637a", gold: "#ea9d34", rose: "#d7827e", pine: "#286983", foam: "#56949f", iris: "#907aa9",
    hlLow: "#f4ede8", hlMed: "#dfdad9", hlHigh: "#cecacd" },
} as const;

function rgbOf(hex: string): Rgb {
  const n = parseInt(hex.slice(1), 16);
  return { r: n >> 16, g: (n >> 8) & 255, b: n & 255 };
}

function color(hex: string): Color {
  return { hex, rgb: rgbOf(hex) };
}

/** `a` blended toward `b` by `t` (0–1). */
function mix(a: string, b: string, t: number): Color {
  const [x, y] = [rgbOf(a), rgbOf(b)];
  const ch = (k: keyof Rgb) => Math.round(x[k] + (y[k] - x[k]) * t);
  const rgb = { r: ch("r"), g: ch("g"), b: ch("b") };
  return { hex: "#" + [rgb.r, rgb.g, rgb.b].map((v) => v.toString(16).padStart(2, "0")).join(""), rgb };
}

function rosePine(id: keyof typeof ROSE_PINE): Palette {
  const p = ROSE_PINE[id];
  // Rosé Pine has no darker-than-base shades; the sidebar and wells need them.
  const below = (t: number) => (p.dark ? mix(p.base, "#000000", t) : mix(p.base, p.hlMed, t * 2.2));
  return {
    dark: p.dark,
    colors: {
      rosewater: color(p.rose), flamingo: color(p.rose), pink: color(p.love), mauve: color(p.iris),
      red: color(p.love), maroon: color(p.love), peach: color(p.rose), yellow: color(p.gold),
      green: color(p.foam), teal: color(p.foam), sky: color(p.foam), sapphire: color(p.pine),
      blue: color(p.pine), lavender: color(p.iris),
      text: color(p.text), subtext1: mix(p.text, p.subtle, 0.4), subtext0: color(p.subtle),
      overlay2: color(p.subtle), overlay1: color(p.muted), overlay0: mix(p.muted, p.hlHigh, 0.5),
      surface2: color(p.hlHigh), surface1: color(p.hlMed), surface0: color(p.overlay),
      base: color(p.base), mantle: below(0.2), crust: below(0.4),
    },
  };
}

const ACCENTS: Record<Server, [CtpName, CtpName]> = {
  plex: ["yellow", "peach"],
  jellyfin: ["mauve", "sapphire"],
};

function luminance({ r, g, b }: Rgb): number {
  const ch = (v: number) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrast(a: Rgb, b: Rgb): number {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}

export function palette(flavor: Flavor): Palette {
  if (flavor in ROSE_PINE) return rosePine(flavor as keyof typeof ROSE_PINE);
  const f = flavors[flavor as keyof typeof flavors] ?? flavors.mocha;
  return { dark: f.dark, colors: Object.fromEntries(Object.entries(f.colors).map(([k, c]) => [k, color(c.hex)])) as Palette["colors"] };
}

export function accentFor(flavor: Flavor, server: Server) {
  const f = palette(flavor);
  const [main, second] = ACCENTS[server];
  const accent = f.colors[main];
  const accent2 = f.colors[second];
  // Text on an accent fill: whichever of the darkest/lightest shade reads better.
  const dark = flavors.mocha.colors.crust;
  const light = flavors.latte.colors.base;
  const onAccent = contrast(accent.rgb, dark.rgb) >= contrast(accent.rgb, light.rgb) ? dark : light;
  return { accent: accent.hex, accent2: accent2.hex, onAccent: onAccent.hex };
}

export function applyTheme(flavor: Flavor, server: Server) {
  const f = palette(flavor);
  const root = document.documentElement;
  for (const [name, color] of Object.entries(f.colors)) {
    root.style.setProperty(`--ctp-${name}`, color.hex);
  }
  const { accent, accent2, onAccent } = accentFor(flavor, server);
  root.style.setProperty("--accent", accent);
  root.style.setProperty("--accent-2", accent2);
  root.style.setProperty("--on-accent", onAccent);
  root.dataset.flavor = flavor;
  root.dataset.server = server;
  root.dataset.dark = String(f.dark);
  root.style.colorScheme = f.dark ? "dark" : "light";
}
