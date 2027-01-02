export interface Track {
  id: number;
  yt_id: string;
  title: string;
  artist: string;
  singer: string;
  music_director: string;
  cast: string;
  movie: string;
  release_date: string;
  language: string;
  category: string;
  mood: string;
  tags: string[];
  duration: number;
  bitrate: number;
  file_size: number;
  cover_url: string;
  liked: boolean;
  plays: number;
  last_played_at?: string | null;
  added_at?: string | null;
  gain_db?: number | null;
  /** 0 or missing: no lyrics to show */
  lyrics_version?: number;
  /** Cut to fit its lyrics; the uncut MP3 is kept on the laptop */
  trimmed?: boolean;
  /** The spaces that have this song. Missing in a library saved before there were spaces */
  space_ids?: number[];
  stream_url: string;
}

export interface BrowseData {
  categories: { name: string; count: number }[];
  moods: { name: string; count: number }[];
  artists: { name: string; count: number }[];
  languages: { name: string; count: number }[];
  all_categories: string[];
  all_moods: string[];
  total_bytes: number;
}

export interface Playlist {
  id: number;
  name: string;
  description: string;
  cover_url: string;
  ai_prompt: string;
  track_ids: number[];
}

export interface AIPlaylistResult {
  title: string;
  note: string;
  prompt: string;
  scene: string;
  cover_url: string;
  engine: string;
  track_ids: number[];
  count: number;
}
