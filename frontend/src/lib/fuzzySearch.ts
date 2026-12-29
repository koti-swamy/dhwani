import Fuse, { type FuseOptionKey } from "fuse.js";
import type { Track } from "../types";

export type SearchScope =
  | "all"
  | "title"
  | "cast"
  | "music_director"
  | "movie"
  | "singer"
  | "language";

export const SEARCH_SCOPES: { id: SearchScope; label: string }[] = [
  { id: "all", label: "All" },
  { id: "title", label: "Song" },
  { id: "cast", label: "Hero" },
  { id: "music_director", label: "Composer" },
  { id: "movie", label: "Movie" },
  { id: "singer", label: "Singer" },
  { id: "language", label: "Language" },
];

export interface FuzzyMatchResult {
  score: number;
  matchedField: string;
  matchedValue: string;
  exact: boolean;
}

/** Indian-English friendly phonetic normalization (matches voice_resolver.py). */
export function phoneticKey(text: string): string {
  let s = (text || "").toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
  const rules: [string, string][] = [
    ["ph", "f"],
    ["bh", "b"],
    ["dh", "d"],
    ["th", "t"],
    ["kh", "k"],
    ["gh", "g"],
    ["ch", "c"],
    ["sh", "s"],
    ["zh", "l"],
    ["aa", "a"],
    ["ee", "i"],
    ["oo", "u"],
    ["ou", "u"],
    ["ey", "e"],
    ["w", "v"],
  ];
  for (const [src, dst] of rules) {
    s = s.split(src).join(dst);
  }
  return s.replace(/(.)\1+/g, "$1");
}

function keysForScope(scope: SearchScope): FuseOptionKey<Track>[] {
  if (scope === "title") return [{ name: "title", weight: 1.0 }];
  if (scope === "cast") return [{ name: "cast", weight: 1.0 }];
  if (scope === "music_director") return [{ name: "music_director", weight: 0.7 }, { name: "artist", weight: 0.3 }];
  if (scope === "movie") return [{ name: "movie", weight: 1.0 }];
  if (scope === "singer") return [{ name: "singer", weight: 1.0 }];
  if (scope === "language") return [{ name: "language", weight: 1.0 }];
  return [
    { name: "title", weight: 0.32 },
    { name: "cast", weight: 0.22 },
    { name: "music_director", weight: 0.18 },
    { name: "language", weight: 0.14 },
    { name: "movie", weight: 0.12 },
    { name: "singer", weight: 0.16 },
    { name: "artist", weight: 0.08 },
    { name: "category", weight: 0.05 },
    { name: "mood", weight: 0.05 },
  ];
}

const FIELD_LABELS: Record<string, string> = {
  title: "Song",
  cast: "Hero",
  music_director: "Composer",
  movie: "Movie",
  singer: "Singer",
  artist: "Artist",
  category: "Category",
  mood: "Mood",
  language: "Language",
};

/**
 * Search a list of tracks using Fuse.js (Bitap fuzzy matching + field weights)
 * combined with Indian-English phonetic boosting for transliteration variants.
 */
export function searchTracksWithFuse(
  tracks: Track[],
  rawQuery: string,
  scope: SearchScope = "all"
): { items: { track: Track; match: FuzzyMatchResult }[]; fuzzyUsed: boolean } {
  const query = (rawQuery || "").trim();
  if (!query) {
    return { items: [], fuzzyUsed: false };
  }
  const lowQ = query.toLowerCase();
  const qPhon = phoneticKey(query);

  const fuse = new Fuse(tracks, {
    keys: keysForScope(scope),
    includeScore: true,
    includeMatches: true,
    ignoreLocation: true,
    threshold: 0.38,
    minMatchCharLength: 2,
    findAllMatches: true,
  });

  const fuseHits = fuse.search(query);
  const byId = new Map<number, { track: Track; match: FuzzyMatchResult }>();

  for (const hit of fuseHits) {
    const fuseScore = hit.score ?? 0.5;
    const baseScore = Math.max(0, 1 - fuseScore);
    const firstMatch = hit.matches?.[0];
    const keyName = String(firstMatch?.key || "title");
    const matchedValue = String(firstMatch?.value || hit.item.title || "");
    const exact = matchedValue.toLowerCase().includes(lowQ);
    byId.set(hit.item.id, {
      track: hit.item,
      match: {
        score: exact ? Math.max(baseScore, 0.96) : baseScore,
        matchedField: FIELD_LABELS[keyName] || keyName,
        matchedValue,
        exact,
      },
    });
  }

  // Phonetic sweep: catch Indian transliteration swaps Fuse might miss
  if (qPhon.length >= 3) {
    const scopeKeys = keysForScope(scope).map((k) =>
      typeof k === "string" ? k : String((k as { name: string }).name)
    );
    for (const track of tracks) {
      if (byId.has(track.id)) continue;
      for (const k of scopeKeys) {
        const val = String((track as unknown as Record<string, unknown>)[k] || "");
        if (!val) continue;
        if (phoneticKey(val).includes(qPhon)) {
          byId.set(track.id, {
            track,
            match: {
              score: 0.86,
              matchedField: FIELD_LABELS[k] || k,
              matchedValue: val,
              exact: val.toLowerCase().includes(lowQ),
            },
          });
          break;
        }
      }
    }
  }

  const items = Array.from(byId.values()).sort(
    (a, b) => b.match.score - a.match.score || a.track.title.localeCompare(b.track.title)
  );
  const fuzzyUsed = items.length > 0 && !items.some((x) => x.match.exact);
  return { items, fuzzyUsed };
}

/** Convenience single-track matcher (used by top omnibar count toast). */
export function fuzzyMatchTrack(
  track: Track,
  rawQuery: string,
  scope: SearchScope = "all"
): FuzzyMatchResult | null {
  const { items } = searchTracksWithFuse([track], rawQuery, scope);
  return items[0]?.match ?? null;
}
