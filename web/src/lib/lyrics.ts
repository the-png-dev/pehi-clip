import type { LyricSequence, LyricStyleInfo } from "./api";

export function normalizeLyricSequences(
  sequences: LyricSequence[],
  duration?: number,
): LyricSequence[] {
  const total = duration && duration > 0 ? duration : 0;
  const round3 = (value: number) => Math.round(value * 1000) / 1000;
  const cleaned: LyricSequence[] = [];
  for (const item of sequences) {
    let start = Number(item.start);
    let end = Number(item.end);
    if (!Number.isFinite(start) || !Number.isFinite(end)) continue;
    if (total > 0) {
      start = Math.max(0, Math.min(total, start));
      end = Math.max(0, Math.min(total, end));
    }
    if (end - start < 0.2) continue;
    cleaned.push({ start: round3(start), end: round3(end) });
  }
  cleaned.sort((a, b) => a.start - b.start);
  const merged: LyricSequence[] = [];
  for (const item of cleaned) {
    const last = merged[merged.length - 1];
    if (last && item.start <= last.end + 0.05) {
      last.end = round3(Math.max(last.end, item.end));
    } else {
      merged.push({ ...item });
    }
  }
  if (
    total > 0 &&
    merged.length === 1 &&
    merged[0].start <= 0.05 &&
    merged[0].end >= total - 0.05
  ) {
    return [];
  }
  return merged;
}

export const FALLBACK_STYLES: LyricStyleInfo[] = [
  {
    id: "viral",
    label: "Viral",
    description: "Bold capitals, yellow active word, beat bars",
    colors: { ground: "#09060F", ink: "#FFFFFF", accent: "#FFE14D", accent2: "#FF3D7F", outline: "#07050B" },
    animation: "pop",
    uppercase: true,
    font: "inter",
    max_words: 4,
    max_chars: 22,
  },
  {
    id: "neon",
    label: "Neon",
    description: "Cyan glow, magenta halo, electric night",
    colors: { ground: "#04070F", ink: "#E9FBFF", accent: "#38F2FF", accent2: "#FF4FF2", outline: "#04141F" },
    animation: "neon",
    uppercase: true,
    font: "geist",
    max_words: 4,
    max_chars: 22,
  },
  {
    id: "aura",
    label: "Aura",
    description: "Pastel glow, soft blobs, floating words",
    colors: { ground: "#150A28", ink: "#FFF6FB", accent: "#FF9BD2", accent2: "#8B7BFF", outline: "#1A0B2E" },
    animation: "float",
    uppercase: false,
    font: "inter",
    max_words: 5,
    max_chars: 26,
  },
  {
    id: "punch",
    label: "Punch",
    description: "Cream and coral, slammed caps, hard beat",
    colors: { ground: "#F4EDE0", ink: "#111111", accent: "#FF4A2A", accent2: "#111111", outline: "#F4EDE0" },
    animation: "slam",
    uppercase: true,
    font: "inter",
    max_words: 3,
    max_chars: 18,
  },
  {
    id: "cinema",
    label: "Cinema",
    description: "Light caps, wide tracking, quiet elegance",
    colors: { ground: "#0A0A0C", ink: "#F4EFE4", accent: "#E6C47A", accent2: "#F4EFE4", outline: "#000000" },
    animation: "fade",
    uppercase: false,
    font: "inter",
    max_words: 6,
    max_chars: 32,
  },
  {
    id: "karaoke",
    label: "Karaoke",
    description: "Progressive fill word by word, amber in the night",
    colors: { ground: "#0D1018", ink: "#F3F5FB", accent: "#FFC24B", accent2: "#FF6B4A", outline: "#070910" },
    animation: "karaoke",
    uppercase: false,
    font: "inter",
    max_words: 5,
    max_chars: 28,
  },
  {
    id: "retro",
    label: "Retro",
    description: "VHS scanlines, chromatic split, neon-pink night",
    colors: { ground: "#130720", ink: "#FAF2FF", accent: "#FF3FA4", accent2: "#33F0FF", outline: "#050208" },
    animation: "glitch",
    uppercase: true,
    font: "geist",
    max_words: 4,
    max_chars: 22,
  },
];

export const LANGUAGES = [
  "auto",
  "en",
  "fr",
  "es",
  "de",
  "pt",
  "it",
  "nl",
  "ar",
  "ja",
  "ko",
  "zh",
  "ru",
  "tr",
  "hi",
];

export function languageLabel(code: string, intl: string, autoLabel: string): string {
  if (code === "auto") return autoLabel;
  try {
    const name = new Intl.DisplayNames([intl], { type: "language" }).of(code);
    return name ? name.charAt(0).toUpperCase() + name.slice(1) : code.toUpperCase();
  } catch {
    return code.toUpperCase();
  }
}
