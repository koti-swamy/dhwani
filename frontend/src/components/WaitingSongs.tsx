import React, { useRef, useState } from "react";
import { FilePlus2, Link2, Loader2, Music, X } from "lucide-react";
import { clearSent, dropLink, dropSong, keepLink, keepSong, videoId, waiting, type Sent } from "../lib/deviceSongs";
import { protectStorage } from "../lib/offline";
import { currentSpace } from "../lib/spaces";
import { isSong } from "../lib/upload";

const RESULTS: Record<Sent["result"], string> = {
  sent: "Now on your laptop",
  had: "Your laptop had it already",
  list: "On your laptop's download list",
  failed: "Not added",
};

/** Songs and links on this device that the laptop doesn't have yet, and what became of the last ones. */
export function WaitingSongs({ offline, problem, onChanged }: { offline: boolean; problem: string; onChanged: () => void }) {
  const now = waiting();
  const songs = now.songs.filter((s) => s.space === currentSpace());
  const links = now.links.filter((l) => l.space === currentSpace());
  if (!songs.length && !links.length && !now.sent.length) return null;
  const row = (key: string | number, Icon: typeof Music, title: string, note: string, onDrop: () => unknown) => (
    <li key={key} className="flex items-center gap-3 py-1.5">
      <Icon className="w-4 h-4 shrink-0 accent-text" />
      <span className="min-w-0 flex-1 text-xs">
        <span className="block t-main truncate">{title}</span>
        {note && <span className="block text-rose-300">{note}</span>}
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
            {songs.map((s) => row(s.id, Music, s.title, s.problem || "", () => dropSong(s.id)))}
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

/** The Add page while the laptop is away. */
export function AddAway({ onChanged }: { onChanged: () => void }) {
  const [url, setUrl] = useState("");
  const [said, setSaid] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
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

  return (
    <main className="glass rounded-3xl p-5 space-y-5">
      <div>
        <h2 className="text-base font-bold t-main">Add songs without your laptop</h2>
        <p className="text-xs t-sub mt-1">What you add here goes to your laptop when you are home again. Songs it has already are not added twice.</p>
      </div>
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
          if (!video) return;
          setSaid(keepLink(video) ? "Link saved. Your laptop downloads it later" : "That link waits already");
          setUrl("");
          onChanged();
        }}
      >
        <h3 className="text-sm font-semibold t-main">A YouTube link</h3>
        <p className="text-xs t-sub">It waits here, and your laptop downloads it later. Only add songs you have the right to download.</p>
        <div className="flex gap-2">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            inputMode="url"
            aria-label="YouTube link"
            placeholder="https://www.youtube.com/watch?v=…"
            className="flex-1 min-w-0 px-4 min-h-11 rounded-full bg-black/30 border border-white/15 text-xs t-main outline-none focus-visible:border-white/60"
          />
          <button type="submit" disabled={!url.trim()} className="px-4 min-h-11 shrink-0 rounded-full accent-bg text-xs font-semibold disabled:opacity-50">
            Save link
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
