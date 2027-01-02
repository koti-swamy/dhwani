import type { Track } from "../types";
import type { GivenSong } from "./phoneApp.ts";

/** The address under which a song is saved here, perhaps an older version of it. */
export const savedCopy = (saved: Set<string>, streamUrl: string): string | undefined =>
  saved.has(streamUrl) ? streamUrl : [...saved].find((url) => url.split("?")[0] === streamUrl.split("?")[0]);

/** Whether a song that another phone offers is here already: the same video, or a file of the same size and length. */
export const isHere = (song: Pick<GivenSong, "video" | "size" | "duration">, tracks: Pick<Track, "yt_id" | "file_size" | "duration">[]): boolean =>
  tracks.some((t) => (song.video && t.yt_id === song.video) || (t.file_size === song.size && Math.abs(t.duration - song.duration) < 1.5));
