import React, { useEffect, useRef, useState } from "react";
import type { Track } from "../types";
import { Download, FilePlus2, Link2, Loader2, Music, X } from "lucide-react";
import { clearSent, dropLink, dropSong, keepLink, keepSong, videoId, waiting, type Sent } from "../lib/deviceSongs";
import { protectStorage } from "../lib/offline";
import { downloadVideo, inApp, isAlone } from "../lib/phoneApp";
import { currentSpace } from "../lib/spaces";
import { isSong } from "../lib/upload";
import { YouTubeSearch } from "./YouTubeSearch";

const RESULTS: Record<Sent["result"], string> = {
  sent: "Now on your laptop",
  had: "Your laptop had it already",
  list: "On your laptop's download list",
  failed: "Not added",
};

/** Songs and links on this device that the laptop doesn't have yet, and what became of the last ones. */
export function WaitingSongs({ offline, problem, onChanged }: { offline: boolean; problem: string; onChanged: () => void }) {
  const now = waiting();
  const mine = (x: { space: number | null }) => x.space === null || x.space === currentSpace();
  const songs = now.songs.filter(mine);
  const links = now.links.filter(mine);
  if (isAlone()) return null; // nothing waits: this phone is where the songs live
  if (!songs.length && !links.length && !now.sent.length) return null;
  const row = (key: string | number, Icon: typeof Music, title: string, note: string, onDrop: () => unknown, fine = false) => (
    <li key={key} className="flex items-center gap-3 py-1.5">
      <Icon className="w-4 h-4 shrink-0 accent-text" />
      <span className="min-w-0 flex-1 text-xs">
        <span className="block t-main truncate">{title}</span>
        {note && <span className={`block ${fine ? "t-sub" : "text-rose-300"}`}>{note}</span>}
      </span>
      <button
        type="button"
        aria-label={`Remove ${title}`}
        onClick={() => void Promise.resolve(onDrop()).then(onChanged)}
        className="w-10 h-10 shrink-0 flex items-center justify-center t-sub"
      >
        <X className="w-4 h-4" />
      </button>
    </li>
  );
  return (
    <section className="glass rounded-3xl p-5 space-y-3">
      {songs.length + links.length > 0 && (
        <>
          <div>
            <h2 className="text-base font-bold t-main">Waiting for your laptop</h2>
            <p role="status" className="text-xs t-sub mt-0.5">
              {offline ? "They go there by themselves when you are home and the laptop is on." : problem || "They are being sent now. Keep Dhwani open. A song that is playing goes once it stops."}
            </p>
          </div>
          <ul>
            {songs.map((s) => row(s.id, Music, s.title, s.adding ? "Your laptop is adding its details and lyrics" : s.problem || "", () => dropSong(s.id), s.adding))}
            {links.map((l) => row(l.video, Link2, `youtu.be/${l.video}`, "", () => dropLink(l)))}
          </ul>
        </>
      )}
      {now.sent.length > 0 && (
        <>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold t-main">Sent from this device</h2>
            <button
              type="button"
              onClick={() => {
                clearSent();
                onChanged();
              }}
              className="px-3 min-h-9 rounded-full glass text-xs t-sub"
            >
              Clear list
            </button>
          </div>
          <ul className="space-y-1.5">
            {now.sent.map((s, i) => (
              <li key={`${s.at}-${i}`} className="text-xs">
                <span className="block t-main truncate">{s.title.replace("https://www.youtube.com/watch?v=", "youtu.be/")}</span>
                <span className={`block ${s.result === "failed" ? "text-rose-300" : "t-sub"}`}>
                  {RESULTS[s.result]}
                  {s.note && `: ${s.note}`}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/** In the Android app: this phone downloads the song by itself. */
async function downloadHere(video: string, onPercent?: (percent: number) => void): Promise<boolean> {
  const got = await downloadVideo(video, onPercent);
  const name = `${got.title.replace(/[<>:"/\\|?*\x00-\x1f]/g, " ").trim().slice(0, 100) || video}.${got.ending}`;
  return keepSong(new File([got.file], name, { type: got.file.type }), {
    video, cover: got.cover, details: { title: got.title, artist: got.artist, ...(got.album ? { movie: got.album } : {}) },
  });
}

/** The Add page while the laptop is away. */
export function AddAway({ tracks, link = "", onChanged }: { tracks: Pick<Track, "yt_id">[]; link?: string; onChanged: () => void }) {
  const [url, setUrl] = useState(link);
  useEffect(() => {
    if (link) setUrl(link);
  }, [link]);
  const [said, setSaid] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [searching, setSearching] = useState(false); // one download at a time
  const filesRef = useRef<HTMLInputElement>(null);

  const addFiles = async (files: File[]) => {
    const songs = files.filter((f) => isSong(f.name));
    setError(files.length && !songs.length ? "No songs in there. MP3, FLAC, M4A, OGG, Opus and WAV files work." : "");
    setSaid("");
    if (!songs.length) return;
    void protectStorage();
    let added = 0;
    let failed = false;
    for (const [i, song] of songs.entries()) {
      setBusy(`Saving ${i + 1} of ${songs.length}…`);
      try {
        if (await keepSong(song)) added += 1;
      } catch (err) {
        setError(`${song.name}: ${err instanceof Error ? err.message : "could not be saved"}`);
        failed = true;
        break;
      }
    }
    setBusy("");
    if (added) setSaid(`${added} song${added === 1 ? "" : "s"} saved here. Find ${added === 1 ? "it" : "them"} in Realms, under “Added on this device”`);
    else if (!failed) setSaid("Those songs are here already");
    onChanged();
  };

  const download = async (video: string) => {
    const say = (percent: number) => setBusy(percent ? `Downloading, ${percent}%` : "Downloading…");
    say(0);
    try {
      setSaid((await downloadHere(video, say)) ? "Saved on this phone. You can play it now" : "That song is here already");
      setUrl("");
    } catch (err) {
      const why = err instanceof Error ? err.message : "The download did not work";
      if (isAlone()) setError(why);
      else {
        keepLink(video);
        setUrl("");
        setError(`${why} The link waits here, and your laptop downloads it later.`);
      }
    }
    setBusy("");
    onChanged();
  };

  return (
    <main className="glass rounded-3xl p-5 space-y-5">
      <div>
        <h2 className="text-base font-bold t-main">{isAlone() ? "Add songs" : "Add songs without your laptop"}</h2>
        <p className="text-xs t-sub mt-1">
          {isAlone()
            ? "Songs are saved on this phone and play without internet."
            : "What you add here goes to your laptop when you are home again. Songs it has already are not added twice."}
        </p>
      </div>
      {inApp && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold t-main">Search YouTube</h3>
          <YouTubeSearch
            phone={{ have: (video) => tracks.some((t) => t.yt_id === video), get: downloadHere }}
            onBusy={setSearching}
            onAdded={onChanged}
            onQueued={onChanged}
          />
        </div>
      )}
      <div className="space-y-2">
        <h3 className="text-sm font-semibold t-main">Songs on this device</h3>
        <p className="text-xs t-sub">They are copied into Dhwani, and you can play them at once.</p>
        <input
          ref={filesRef}
          type="file"
          multiple
          accept="audio/*,.mp3,.flac,.m4a,.ogg,.opus,.wav"
          aria-label="Song files"
          className="hidden"
          onChange={(e) => {
            const files = [...(e.target.files || [])];
            e.target.value = "";
            void addFiles(files);
          }}
        />
        <button
          type="button"
          disabled={Boolean(busy)}
          onClick={() => filesRef.current?.click()}
          className="px-5 min-h-11 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 flex items-center gap-1.5"
        >
          {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <FilePlus2 className="w-4 h-4" />}
          {busy || "Choose songs"}
        </button>
      </div>
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          const video = videoId(url);
          setSaid("");
          setError(video ? "" : "That is not a link to a single YouTube video");
          if (!video || busy || searching) return;
          if (inApp) {
            void download(video);
            return;
          }
          setSaid(keepLink(video) ? "Link saved. Your laptop downloads it later" : "That link waits already");
          setUrl("");
          onChanged();
        }}
      >
        <h3 className="text-sm font-semibold t-main">A YouTube link</h3>
        <p className="text-xs t-sub">{inApp ? "This phone downloads it." : "It waits here, and your laptop downloads it later."} Only add songs you have the right to download.</p>
        <div className="flex gap-2">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            inputMode="url"
            aria-label="YouTube link"
            placeholder="https://www.youtube.com/watch?v=…"
            className="flex-1 min-w-0 px-4 min-h-11 rounded-full bg-black/30 border border-white/15 text-xs t-main outline-none focus-visible:border-white/60"
          />
          <button type="submit" disabled={!url.trim() || Boolean(busy) || searching} aria-label={inApp ? "Download" : undefined} className="px-4 min-h-11 shrink-0 rounded-full accent-bg text-xs font-semibold disabled:opacity-50">
            {inApp ? <Download className="w-4 h-4" /> : "Save link"}
          </button>
        </div>
      </form>
      {error && (
        <p role="alert" className="text-xs text-rose-300 break-words">
          {error}
        </p>
      )}
      {said && (
        <p role="status" className="text-xs t-main">
          {said}
        </p>
      )}
    </main>
  );
}
