import type { Track } from "../types";

export interface Mix {
  key: "recent" | "most" | "forgotten" | "new";
  label: string;
  sub: string;
  tracks: Track[];
}

const DAY = 24 * 60 * 60 * 1000;
const SIZE = 30;
const FEWEST = 3; // fewer songs than this isn't a mix

/** The laptop stores times as "2026-12-24 18:30:00" in UTC. */
const time = (s?: string | null): number => (s ? Date.parse(`${s.replace(" ", "T")}Z`) || 0 : 0);

/** Mixes from what you play. Worked out on the device, so they are there away from home too. */
export function buildMixes(tracks: Track[], now: number): Mix[] {
  const played = tracks.filter((t) => time(t.last_played_at));
  const added = tracks.map((t) => time(t.added_at)).filter(Boolean);
  // The songs the library started with aren't new
  const start = added.length ? added.reduce((a, b) => Math.min(a, b)) + DAY : Infinity;
  const newest = (a: Track, b: Track) => time(b.last_played_at) - time(a.last_played_at);
  const mixes: Mix[] = [
    { key: "recent", label: "Recently played", sub: "Pick up where you were", tracks: [...played].sort(newest) },
    {
      key: "most",
      label: "Most played",
      sub: "Your favourites by count",
      tracks: tracks.filter((t) => t.plays > 1).sort((a, b) => b.plays - a.plays || newest(a, b)),
    },
    {
      key: "forgotten",
      label: "Forgotten favourites",
      sub: "Not played for a month",
      tracks: played
        .filter((t) => (t.liked || t.plays >= 3) && now - time(t.last_played_at) > 30 * DAY)
        .sort((a, b) => Number(b.liked) - Number(a.liked) || b.plays - a.plays),
    },
    {
      key: "new",
      label: "New songs",
      sub: "Latest additions",
      tracks: tracks.filter((t) => time(t.added_at) > start).sort((a, b) => time(b.added_at) - time(a.added_at)),
    },
  ];
  return mixes.filter((m) => m.tracks.length >= FEWEST).map((m) => ({ ...m, tracks: m.tracks.slice(0, SIZE) }));
}
