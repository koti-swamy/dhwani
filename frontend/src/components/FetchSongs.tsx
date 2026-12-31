import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Mic2 } from "lucide-react";
import { sendJson } from "../lib/api";

interface Progress {
  running: boolean;
  /** Whether details are being fetched now */
  fetching: boolean;
  /** Songs with an empty film, composer, singer or language, and songs without lyrics */
  gaps: number;
  missing: number;
  /** Songs whose details, or lyrics, are still to be looked up. Not running, but some left: the last fetch was stopped */
  details: number;
  lyrics: number;
  /** Results of the last fetch, also from before it was stopped and continued */
  filled: number;
  found: number;
  failed: number;
  problem: string;
}

const songs = (n: number) => `${n} song${n === 1 ? "" : "s"}`;

/** Fills in empty details with the best answer there is, then looks for missing lyrics. Asks nothing. */
export function FetchSongs({ onFound, onFetching, scanned }: { onFound: () => unknown; onFetching: (on: boolean) => void; scanned: unknown }) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const results = useRef<number | null>(null);

  const call = useCallback(
    async (path = "", method: "GET" | "POST" = "GET") => {
      try {
        const next: Progress = await sendJson(`/api/fetch${path}`, method);
        setProgress(next);
        onFetching(next.fetching);
        setError("");
        const now = next.filled + next.found;
        if (results.current !== null && now > results.current) onFound();
        results.current = now;
      } catch (err) {
        setError(err instanceof Error ? err.message : "Something went wrong");
      }
    },
    [onFound, onFetching]
  );

  useEffect(() => void call(), [call, scanned]);
  const running = Boolean(progress?.running);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void call(), 4000);
    return () => window.clearInterval(timer);
  }, [running, call]);

  const press = async (path: string) => {
    setAsking(true);
    await call(path, "POST");
    setAsking(false);
  };

  if (!progress) return error ? <p role="alert" className="text-xs text-rose-300">{error}</p> : null;
  const { gaps, missing, details, lyrics, filled, found, failed, problem } = progress;
  const stopped = !running && details + lyrics > 0;
  const both = (d: number, l: number) => [d > 0 && `details for ${songs(d)}`, l > 0 && `lyrics for ${songs(l)}`].filter(Boolean).join(", ");
  const unmatched = both(gaps - details, missing - lyrics);
  const summary = [filled > 0 && `details found for ${songs(filled)}`, found > 0 && `lyrics found for ${songs(found)}`].filter(Boolean);

  return (
    <section className="glass rounded-3xl p-5 space-y-3">
      <div>
        <h2 className="text-base font-bold t-main">Fetch details and lyrics</h2>
        <p className="text-xs t-sub mt-0.5">
          Fills in an empty film, composer, singer or language with the best match and tidies titles that are only a file&apos;s name, then
          looks for missing lyrics. Nothing else is replaced. Some matches may be wrong; you can correct them in the song&apos;s details. If a song&apos;s name says too little,
          Dhwani listens to it to find out what it is.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {running ? (
          <button type="button" disabled={asking} onClick={() => void press("/stop")} className="px-4 py-2 rounded-full glass t-main disabled:opacity-50 flex items-center gap-1.5">
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Stop fetching
          </button>
        ) : (
          <button
            type="button"
            disabled={asking || gaps + missing === 0}
            onClick={() => void press("")}
            className="px-4 py-2 rounded-full accent-bg font-semibold disabled:opacity-50 flex items-center gap-1.5"
          >
            <Mic2 className="w-3.5 h-3.5" /> {stopped ? "Continue fetching" : "Fetch details and lyrics"}
          </button>
        )}
        <span role="status" className="t-sub">
          {running
            ? `Still to do: details for ${songs(details)}, lyrics for ${songs(lyrics)}`
            : stopped
            ? `Stopped · not checked yet: ${both(details, lyrics)}${unmatched && ` · checked, but no full match: ${unmatched}`}`
            : gaps + missing === 0
            ? "Every song has details and lyrics"
            : `${songs(gaps)} with missing details · ${songs(missing)} without lyrics`}
          {summary.length > 0 && ` · ${summary.join(", ")}`}
        </span>
      </div>
      {running && <p className="text-xs t-sub">Your laptop does this in the background, and it can take a few minutes per song. You can leave this page.</p>}
      {failed > 0 && <p className="text-xs text-amber-300">Lyrics of {songs(failed)} could not be checked now. Dhwani tries again later.</p>}
      {(error || problem) && <p role="alert" className="text-xs text-amber-300">{error || problem}</p>}
    </section>
  );
}
