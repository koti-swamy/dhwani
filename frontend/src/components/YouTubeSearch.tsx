import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, Download, Loader2, Plus, X } from "lucide-react";
import { sendJson } from "../lib/api";
import { searchYouTube } from "../lib/phoneApp";

export interface Result {
  id: string;
  title: string;
  channel: string;
  seconds: number;
  /** "space": in the space on screen; "laptop": only in others */
  have: "" | "space" | "laptop";
}

const clock = (s: number) => {
  const [h, m, sec] = [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60];
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
};
const message = (err: unknown) => (err instanceof TypeError ? "Your laptop is not reachable" : err instanceof Error ? err.message : "Something went wrong");
const songs = (n: number) => `${n} song${n === 1 ? "" : "s"}`;
const link = (id: string) => `https://www.youtube.com/watch?v=${id}`;

function Row({ result, children }: { result: Result; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-2.5 border-b border-white/10 last:border-0">
      <span className="relative w-28 sm:w-32 aspect-video shrink-0 rounded-xl overflow-hidden bg-black/40">
        <img
          src={`https://i.ytimg.com/vi/${result.id}/mqdefault.jpg`}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          className="w-full h-full object-cover"
        />
        <span className="absolute right-1 bottom-1 px-1.5 rounded bg-black/85 text-white text-[11px] tabular-nums">{clock(result.seconds)}</span>
      </span>
      <span className="min-w-0 flex-1">
        <span className="text-sm font-semibold t-main line-clamp-2 break-words">{result.title}</span>
        <span className="block text-xs t-sub truncate">{result.have === "space" ? "In your library" : result.have ? "On your laptop already" : result.channel}</span>
      </span>
      {children}
    </li>
  );
}

/** Milliseconds without a key before it searches. Each search asks YouTube, so not after every letter. */
const TYPING_PAUSE = 600;
const round = "w-11 h-11 shrink-0 rounded-full flex items-center justify-center disabled:opacity-50";

interface YouTubeSearchProps {
  lyricsChoice?: React.ReactNode;
  lyrics?: boolean;
  /** In the Android app without the laptop: this phone searches, and downloads with `get` */
  phone?: { have: (video: string) => boolean; get: (video: string, onPercent: (percent: number) => void) => Promise<unknown> };
  onBusy: (busy: boolean) => void;
  /** A song that was there already is in the space now */
  onAdded: () => unknown;
  /** Songs are on the download list now */
  onQueued: () => unknown;
}

/** Find songs on YouTube, choose some, look them over, and only then download them. */
export function YouTubeSearch({ lyricsChoice, lyrics, phone, onBusy, onAdded, onQueued }: YouTubeSearchProps) {
  const [term, setTerm] = useState("");
  const [asked, setAsked] = useState("");
  const [results, setResults] = useState<Result[] | null>(null);
  const [chosen, setChosen] = useState<Result[]>([]);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState<"" | "search" | "add">("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [step, setStep] = useState("");
  const wanted = term.trim();
  const tried = useRef(""); // what was searched last, also if it failed
  const cleared = useRef(0); // an answer that comes after the text was cleared is not shown
  // The laptop can search and download at the same time, the phone can't
  const blocking = busy === "add" || (Boolean(phone) && busy === "search");
  useEffect(() => onBusy(blocking), [blocking, onBusy]);

  const search = async () => {
    const mine = cleared.current;
    tried.current = wanted;
    setBusy("search");
    setError("");
    setDone("");
    try {
      const found: Result[] = phone
        ? (await searchYouTube(wanted)).map((r: Result) => (phone.have(r.id) ? { ...r, have: "space" } : r))
        : (await sendJson(`/api/imports/search?q=${encodeURIComponent(wanted)}`, "GET", undefined, 60000)).results;
      if (mine !== cleared.current) return;
      setResults(found);
      setAsked(wanted);
    } catch (err) {
      if (mine === cleared.current) setError(message(err));
    } finally {
      setBusy("");
    }
  };

  // Search by itself once the typing stops. One at a time: if the text changed meanwhile, the next one starts after it.
  const searchRef = useRef(search);
  searchRef.current = search;
  useEffect(() => {
    if (!wanted) {
      cleared.current += 1;
      tried.current = "";
      setResults(null);
      setError("");
      setDone("");
      return;
    }
    if (busy || wanted.length < 2 || wanted === tried.current) return;
    const timer = window.setTimeout(() => void searchRef.current(), TYPING_PAUSE);
    return () => window.clearTimeout(timer);
  }, [wanted, busy]);

  const toggle = (r: Result) => setChosen((prev) => (prev.some((c) => c.id === r.id) ? prev.filter((c) => c.id !== r.id) : [...prev, r]));
  const mark = (ids: string[]) => setResults((prev) => prev && prev.map((r) => (ids.includes(r.id) ? { ...r, have: "space" } : r)));

  const take = async (r: Result) => {
    setBusy("add");
    setError("");
    try {
      await sendJson("/api/imports", "POST", { url: link(r.id) });
      mark([r.id]);
      setDone(`${r.title} is in your space now`);
      await onAdded();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy("");
    }
  };

  const download = async () => {
    setBusy("add");
    setError("");
    let started = 0;
    const failed: Result[] = [];
    let why = "";
    for (const [i, r] of chosen.entries()) {
      try {
        const say = (percent: number) => setStep(`${chosen.length > 1 ? `Song ${i + 1} of ${chosen.length}: ` : ""}${percent ? `${percent}%` : "starting…"}`);
        if (phone) {
          say(0);
          await phone.get(r.id, say);
          mark([r.id]);
          await onQueued();
        } else await sendJson("/api/imports", "POST", { url: link(r.id), lyrics });
        started += 1;
      } catch (err) {
        failed.push(r);
        why = message(err);
      }
    }
    setBusy("");
    setStep("");
    setChosen(failed);
    setChecking(failed.length > 0);
    if (failed.length) setError(`${songs(failed.length)} could not be added: ${why}`);
    if (started) setDone(phone ? `${songs(started)} saved on this phone. You can play ${started === 1 ? "it" : "them"} now` : `${songs(started)} on the download list below`);
    await onQueued();
  };

  const notes = (
    <>
      {error && (
        <p role="alert" className="text-xs text-rose-300">
          {error}
        </p>
      )}
      {done && (
        <p role="status" className="text-xs t-main">
          {done}
        </p>
      )}
    </>
  );

  if (checking)
    return (
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <button type="button" onClick={() => setChecking(false)} aria-label="Back to the results" className={`${round} glass t-main`}>
            <ArrowLeft className="w-4 h-4" />
          </button>
          <h3 className="text-sm font-bold t-main">Check and add</h3>
        </div>
        <ul>
          {chosen.map((r) => (
            <Row key={r.id} result={r}>
              <button
                type="button"
                disabled={Boolean(busy)}
                aria-label={`Leave out ${r.title}`}
                onClick={() => {
                  toggle(r);
                  if (chosen.length === 1) setChecking(false);
                }}
                className={`${round} t-sub`}
              >
                <X className="w-4 h-4" />
              </button>
            </Row>
          ))}
        </ul>
        {lyricsChoice}
        <p className="text-xs t-sub">Only add songs you have the right to download.</p>
        {notes}
        <button
          type="button"
          disabled={Boolean(busy) || !chosen.length}
          onClick={() => void download()}
          className="w-full min-h-11 rounded-full accent-bg text-sm font-semibold disabled:opacity-50 flex items-center justify-center gap-2"
        >
          {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
          {step || `Download ${songs(chosen.length)}`}
        </button>
      </div>
    );

  return (
    <div className="space-y-3">
      <form
        className="relative"
        onSubmit={(e) => {
          e.preventDefault();
          if (wanted && !busy) void search();
        }}
      >
        <input
          value={term}
          maxLength={200}
          enterKeyHint="search"
          onChange={(e) => setTerm(e.target.value)}
          aria-label="Search YouTube"
          placeholder="Song, film or singer"
          className="w-full pl-4 pr-12 min-h-11 rounded-full bg-black/30 border border-white/15 text-sm t-main outline-none focus-visible:border-white/60"
        />
        {wanted && busy === "search" ? (
          <Loader2 role="status" aria-label="Searching" className="absolute right-4 top-3.5 w-4 h-4 t-sub animate-spin" />
        ) : (
          term && (
            <button type="button" onClick={() => setTerm("")} aria-label="Clear the search" className="absolute right-0 top-0 w-11 h-11 flex items-center justify-center t-sub">
              <X className="w-4 h-4" />
            </button>
          )
        )}
      </form>
      {notes}
      {!results && !error && <p className="text-xs t-sub">Nothing downloads until you choose.</p>}
      {results && (
        <>
          <p role="status" className="text-xs t-sub">
            {results.length ? `${results.length} result${results.length === 1 ? "" : "s"} for “${asked}”` : `YouTube found nothing up to 30 minutes long for “${asked}”`}
          </p>
          <ul>
            {results.map((r) => {
              const on = chosen.some((c) => c.id === r.id);
              return (
                <Row key={r.id} result={r}>
                  {r.have === "space" ? (
                    <span className={`${round} accent-text`}>
                      <Check className="w-5 h-5" aria-hidden="true" />
                    </span>
                  ) : r.have ? (
                    <button
                      type="button"
                      disabled={Boolean(busy)}
                      onClick={() => void take(r)}
                      className="px-3 min-h-11 shrink-0 max-w-24 rounded-2xl accent-bg text-xs font-semibold disabled:opacity-50"
                    >
                      Add to my space
                    </button>
                  ) : (
                    <button
                      type="button"
                      aria-pressed={on}
                      aria-label={`Choose ${r.title}`}
                      onClick={() => toggle(r)}
                      className={`${round} ${on ? "accent-bg" : "glass t-main"}`}
                    >
                      {on ? <Check className="w-4 h-4" strokeWidth={3} /> : <Plus className="w-4 h-4" />}
                    </button>
                  )}
                </Row>
              );
            })}
          </ul>
        </>
      )}
      {(results?.length || chosen.length || 0) > 0 && (
        <button
          type="button"
          disabled={!chosen.length || Boolean(busy)}
          onClick={() => {
            setDone("");
            setChecking(true);
          }}
          className={`w-full min-h-11 rounded-full text-sm font-semibold ${chosen.length ? "accent-bg sticky bottom-28 xl:bottom-4 shadow-xl" : "glass t-sub"}`}
        >
          {chosen.length ? `Add ${songs(chosen.length)} to my space` : "Choose one or more songs"}
        </button>
      )}
    </div>
  );
}
