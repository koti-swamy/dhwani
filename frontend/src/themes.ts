export type TimeThemeId = "morning" | "afternoon" | "evening" | "night";

export interface ThemePalette {
  id: TimeThemeId;
  label: string;
  range: string;
  shell: string;
  g1: string;
  g2: string;
  surface: string;
  surfaceStrong: string;
  surfaceHover: string;
  borderCol: string;
  textMain: string;
  textSub: string;
  accent: string;
  accentOn: string;
  accentText: string;
  accentBorder: string;
  logo: string;
  dot: string;
}

export const THEMES: Record<TimeThemeId, ThemePalette> = {
  morning: {
    id: "morning",
    label: "Morning",
    range: "5 AM – 12 PM",
    shell: "#111614",
    g1: "rgba(120,198,163,0.16)",
    g2: "rgba(196,170,120,0.08)",
    surface: "rgba(240,252,246,0.055)",
    surfaceStrong: "rgba(17,22,20,0.90)",
    surfaceHover: "rgba(240,252,246,0.09)",
    borderCol: "rgba(218,242,232,0.11)",
    textMain: "#eef5f2",
    textSub: "#9cb0a8",
    accent: "#78c6a3",
    accentOn: "#0c1512",
    accentText: "#8fd4b5",
    accentBorder: "rgba(120,198,163,0.44)",
    logo: "/icons/logo-morning.png",
    dot: "#78c6a3",
  },
  afternoon: {
    id: "afternoon",
    label: "Afternoon",
    range: "12 PM – 5 PM",
    shell: "#0d1519",
    g1: "rgba(86,180,200,0.16)",
    g2: "rgba(96,140,170,0.10)",
    surface: "rgba(235,248,252,0.055)",
    surfaceStrong: "rgba(13,21,25,0.90)",
    surfaceHover: "rgba(235,248,252,0.09)",
    borderCol: "rgba(210,238,246,0.11)",
    textMain: "#ebf4f7",
    textSub: "#93aeb8",
    accent: "#56b4c8",
    accentOn: "#081317",
    accentText: "#73c5d6",
    accentBorder: "rgba(86,180,200,0.44)",
    logo: "/icons/logo-afternoon.png",
    dot: "#56b4c8",
  },
  evening: {
    id: "evening",
    label: "Evening",
    range: "5 PM – 9 PM",
    shell: "#181312",
    g1: "rgba(224,164,88,0.16)",
    g2: "rgba(168,97,74,0.12)",
    surface: "rgba(255,248,240,0.06)",
    surfaceStrong: "rgba(26,20,18,0.90)",
    surfaceHover: "rgba(255,248,240,0.10)",
    borderCol: "rgba(255,245,235,0.11)",
    textMain: "#f3ede6",
    textSub: "#b3a79c",
    accent: "#e0a458",
    accentOn: "#1a120b",
    accentText: "#eab975",
    accentBorder: "rgba(224,164,88,0.45)",
    logo: "/icons/logo-evening.png",
    dot: "#e0a458",
  },
  night: {
    id: "night",
    label: "Night",
    range: "9 PM – 5 AM",
    shell: "#0b0d12",
    g1: "rgba(122,162,247,0.14)",
    g2: "rgba(148,163,184,0.08)",
    surface: "rgba(255,255,255,0.045)",
    surfaceStrong: "rgba(13,16,23,0.92)",
    surfaceHover: "rgba(255,255,255,0.08)",
    borderCol: "rgba(226,232,240,0.10)",
    textMain: "#e6edf5",
    textSub: "#94a3b8",
    accent: "#7aa2f7",
    accentOn: "#0a0f1a",
    accentText: "#9bb8fa",
    accentBorder: "rgba(122,162,247,0.42)",
    logo: "/icons/logo-night.png",
    dot: "#7aa2f7",
  },
};

export function themeForHour(hour: number): TimeThemeId {
  if (hour >= 5 && hour < 12) return "morning";
  if (hour >= 12 && hour < 17) return "afternoon";
  if (hour >= 17 && hour < 21) return "evening";
  return "night";
}

export function applyThemeToDom(id: TimeThemeId): void {
  const t = THEMES[id];
  const s = document.documentElement.style;
  s.setProperty("--shell-bg", t.shell);
  s.setProperty("--glow-1", t.g1);
  s.setProperty("--glow-2", t.g2);
  s.setProperty("--surface", t.surface);
  s.setProperty("--surface-strong", t.surfaceStrong);
  s.setProperty("--surface-hover", t.surfaceHover);
  s.setProperty("--border-col", t.borderCol);
  s.setProperty("--text-main", t.textMain);
  s.setProperty("--text-sub", t.textSub);
  s.setProperty("--accent", t.accent);
  s.setProperty("--accent-on", t.accentOn);
  s.setProperty("--accent-text", t.accentText);
  s.setProperty("--accent-border", t.accentBorder);

  const fav = document.getElementById("dynamic-favicon") as HTMLLinkElement | null;
  if (fav) fav.href = t.logo;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", t.shell);
}
