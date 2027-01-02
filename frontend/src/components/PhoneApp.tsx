import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Check, Download, Laptop, Loader2, Search, Share2, Smartphone, X } from "lucide-react";
import type { Playlist, Track } from "../types";
import { sendJson } from "../lib/api";
import { keepSong } from "../lib/deviceSongs";
import { LYRICS_CACHE_NAME, lyricsUrl, type Lyrics } from "../lib/lyrics";
import { appInfo, askApp, inApp, isNewer, keepScreenOn, listFrom, openNetworkSettings, takeFrom, type GivenSong } from "../lib/phoneApp";
import { isHere, savedCopy } from "../lib/sharing";
import { QrCode } from "./PhoneSetup";

const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");
const songs = (n: number) => `${n} song${n === 1 ? "" : "s"}`;
const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);
const main = "min-h-11 px-5 rounded-full accent-bg text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-50";
const other = "min-h-11 px-5 rounded-full glass t-main text-sm flex items-center justify-center gap-2 disabled:opacity-50";

/** Says so when the laptop brings a newer app than this one. */
export function AppUpdate({ offline }: { offline: boolean }) {
  const [version, setVersion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [later, setLater] = useState(false);

  useEffect(() => {
    if (!inApp || offline || !appInfo().laptop) return;
    const look = () => {
      if (document.hidden) return;
      sendJson("/api/app", "GET", undefined, 15000)
        .then((r) => setVersion(isNewer(r.version, appInfo().version) ? r.version : ""))
        .catch(() => {}); // an older laptop doesn't know the question
    };
    look();
    // The laptop was updated while the app stayed open, perhaps in the background
    const timer = window.setInterval(look, 30 * 60 * 1000);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [offline]);

  if (!version || later || offline) return null;
  const update = async () => {
    setBusy(true);
    setError("");
    try {
      await askApp("update", "POST");
    } catch (err) {
      setError(message(err));
    }
    setBusy(false);
  };
  return (
    <section role="status" aria-label="Update" className="glass rounded-2xl px-4 py-3 flex flex-wrap items-center gap-3">
      <Smartphone className="w-4 h-4 accent-text shrink-0" />
      <p className="text-xs t-main flex-1 min-w-52">
        Dhwani {version} is ready for this phone. Your songs stay. Android asks you to confirm.
        {error && <span className="block text-rose-300 mt-1">{error}</span>}
      </p>
      <span className="ml-auto flex gap-2">
      <button type="button" onClick={() => setLater(true)} className="min-h-10 px-4 rounded-full glass text-xs t-sub">
        Later
      </button>
      <button type="button" disabled={busy} onClick={() => void update()} className="min-h-10 px-4 rounded-full accent-bg text-xs font-semibold flex items-center gap-2 disabled:opacity-60">
        {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
        {busy ? "Getting it…" : "Update"}
      </button>
      </span>
    </section>
  );
}

/** The first page of an app that has no songs yet. */
export function AppWelcome({ onAdd }: { onAdd: () => void }) {
  return (
    <section className="glass rounded-3xl p-6 space-y-5">
      <div>
        <h2 className="text-lg font-bold t-main">Welcome to Dhwani</h2>
        <p className="text-sm t-sub mt-1">There are no songs on this phone yet. Here is how to get some:</p>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold t-main flex items-center gap-2">
          <Laptop className="w-4 h-4 accent-text" /> From Dhwani on your computer
        </h3>
        <p className="text-xs t-sub">There, open Offline and scan the code with this phone&apos;s camera. On the page that opens, choose Connect.</p>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold t-main flex items-center gap-2">
          <Share2 className="w-4 h-4 accent-text" /> From a phone that has Dhwani
        </h3>
        <p className="text-xs t-sub">On that phone, choose Share Dhwani and scan its code with this phone&apos;s camera.</p>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold t-main flex items-center gap-2">
          <Download className="w-4 h-4 accent-text" /> On this phone
        </h3>
        <p className="text-xs t-sub">No computer is needed for this.</p>
        <button type="button" onClick={onAdd} className={main}>
          Add songs
        </button>
      </div>
    </section>
  );
}

/** What this app is connected to, and giving it to someone else. */
export function ThisPhone({ onShare }: { onShare: () => void }) {
  const { laptop, version } = appInfo();
  return (
    <section className="glass rounded-3xl p-5 space-y-3">
      <h2 className="text-base font-bold t-main flex items-center gap-2">
        <Smartphone className="w-4 h-4 accent-text" /> Dhwani on this phone
      </h2>
      <p className="text-xs t-sub">
        {laptop
          ? `Connected to your computer at ${laptop.split(":")[0]}. If it gets another address, scan the code on its Offline page again.`
          : "Not connected to a computer. To connect it, open Offline in Dhwani on the computer and scan the code with this phone's camera."}
      </p>
      <button type="button" onClick={onShare} className={other}>
        <Share2 className="w-4 h-4 accent-text" /> Share Dhwani
      </button>
      <p className="text-xs t-sub">
        Version {version} ·{" "}
        <a href="/licences.txt" className="underline">
          Licences
        </a>
      </p>
    </section>
  );
}

function Sheet({ title, onClose, onBack, children }: { title: string; onClose: () => void; onBack?: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
      <div role="dialog" aria-modal="true" aria-label={title} className="glass-strong rounded-3xl p-5 w-full max-w-md max-h-full overflow-y-auto space-y-4">
        <div className="flex items-center gap-2">
          {onBack && (
            <button type="button" onClick={onBack} aria-label="Back" className="t-sub w-10 h-10 -ml-2 flex items-center justify-center">
              <ArrowLeft className="w-4 h-4" />
            </button>
          )}
          <h2 className="text-base font-bold t-main flex-1 truncate">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="t-sub w-10 h-10 -m-2 flex items-center justify-center">
            <X className="w-4 h-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function CheckRow({ on, title, sub, onToggle, disabled }: { on: boolean; title: string; sub: string; onToggle: () => void; disabled?: boolean }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} disabled={disabled} onClick={onToggle} className="w-full min-h-12 py-1.5 flex items-center gap-3 text-left disabled:opacity-50">
      <span className={`w-5 h-5 shrink-0 rounded-md flex items-center justify-center ${on ? "accent-bg" : "border-2 border-white/50"}`}>
        {on && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
      </span>
      <span className="min-w-0">
        <span className="block text-sm t-main truncate">{title}</span>
        <span className="block text-xs t-sub truncate">{sub}</span>
      </span>
    </button>
  );
}

const VIDEO = /^[\w-]{11}$/;

/** What the other phone needs to know about a song. Its sound and cover are found by the app. */
async function describe(track: Track, saved: string): Promise<object> {
  const { title, artist, singer, music_director, movie, language, category, mood, gain_db } = track;
  let lyrics: Lyrics | null = null;
  try {
    const kept = await (await caches.open(LYRICS_CACHE_NAME)).match(lyricsUrl(track), { ignoreSearch: true });
    const found: Lyrics | null = kept ? await kept.json() : null;
    if (found?.stream_url === saved) lyrics = found; // times of another copy would not fit
  } catch {
    // the song goes without
  }
  return {
    saved, cover: track.cover_url, name: title, video: VIDEO.test(track.yt_id) ? track.yt_id : "", duration: track.duration,
    details: { title, artist, singer, music_director, movie, language, category, mood, gain_db }, lyrics,
  };
}

interface ShareProps {
  tracks: Track[];
  spaceTracks: Track[];
  playlists: Playlist[];
  saved: Set<string>;
  onClose: () => void;
}

/** Give Dhwani, and songs if wanted, to a phone that is next to this one. */
export function ShareDhwani({ tracks, spaceTracks, playlists, saved, onClose }: ShareProps) {
  const [page, setPage] = useState<"what" | "songs" | "code">("what");
  const [what, setWhat] = useState<string>("app");
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [term, setTerm] = useState("");
  const [shared, setShared] = useState<{ addresses: string[]; count: number; bytes: number } | null>(null);
  const [at, setAt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Only songs saved on this phone can be given: the laptop may be far away
  const here = useMemo(() => tracks.filter((t) => savedCopy(saved, t.stream_url)), [tracks, saved]);
  const hereIds = useMemo(() => new Map(here.map((t) => [t.id, t])), [here]);
  const mine = spaceTracks.filter((t) => hereIds.has(t.id));
  const lists = playlists.map((p) => ({ ...p, songs: p.track_ids.map((id) => hereIds.get(id)).filter((t): t is Track => Boolean(t)) })).filter((p) => p.songs.length);
  const found = here.filter((t) => `${t.title} ${t.artist} ${t.movie}`.toLowerCase().includes(term.trim().toLowerCase()));

  useEffect(() => {
    if (page !== "code") return;
    keepScreenOn(true);
    return () => {
      keepScreenOn(false);
      void askApp("share", "DELETE").catch(() => {});
    };
  }, [page]);

  const open = async () => {
    setBusy(true);
    setError("");
    try {
      const give = what === "app" ? [] : what === "space" ? mine : what === "choose" ? here.filter((t) => chosen.has(t.id)) : lists.find((p) => String(p.id) === what)?.songs ?? [];
      const described = [];
      for (const t of give) described.push(await describe(t, savedCopy(saved, t.stream_url)!));
      const result = await (await askApp("share", "POST", JSON.stringify({ songs: described }))).json();
      setShared(result);
      setAt(0);
      setPage("code");
    } catch (err) {
      setError(message(err));
    }
    setBusy(false);
  };

  const option = (id: string, title: string, sub: string, disabled = false) => (
    <button
      key={id}
      type="button"
      aria-pressed={what === id}
      disabled={disabled}
      onClick={() => setWhat(id)}
      className={`w-full rounded-2xl px-4 py-2.5 text-left border disabled:opacity-50 ${what === id ? "glass accent-border" : "border-white/10"}`}
    >
      <span className="flex items-center justify-between gap-2 text-sm font-semibold t-main">
        <span className="truncate">{title}</span>
        {what === id && <Check className="w-4 h-4 accent-text shrink-0" />}
      </span>
      <span className="block text-xs t-sub">{sub}</span>
    </button>
  );
  const problem = error && (
    <p role="alert" className="text-xs text-rose-300">
      {error}
    </p>
  );
  const go = (
    <button type="button" disabled={busy || (what === "choose" && page === "songs" && !chosen.size)} onClick={() => void open()} className={`${main} w-full`}>
      {busy && <Loader2 className="w-4 h-4 animate-spin" />}
      {page === "songs" ? `Share ${songs(chosen.size)}` : "Show the code"}
    </button>
  );

  if (page === "songs")
    return (
      <Sheet title="Choose songs" onClose={onClose} onBack={() => setPage("what")}>
        <label className="flex items-center gap-2 px-4 min-h-11 rounded-full bg-black/30 border border-white/15">
          <Search className="w-4 h-4 t-sub" />
          <input value={term} onChange={(e) => setTerm(e.target.value)} aria-label="Find a song" placeholder="Find a song" className="flex-1 min-w-0 bg-transparent text-sm t-main outline-none" />
        </label>
        <div className="max-h-[45vh] overflow-y-auto">
          {found.slice(0, 200).map((t) => (
            <CheckRow
              key={t.id}
              on={chosen.has(t.id)}
              title={t.title}
              sub={t.artist}
              onToggle={() =>
                setChosen((prev) => {
                  const next = new Set(prev);
                  if (!next.delete(t.id)) next.add(t.id);
                  return next;
                })
              }
            />
          ))}
          {found.length > 200 && <p className="text-xs t-sub py-2">Type a name to see more songs.</p>}
        </div>
        {problem}
        {go}
      </Sheet>
    );

  if (page === "code" && shared)
    return (
      <Sheet title="Scan this with the other phone" onClose={onClose} onBack={() => setPage("what")}>
        {shared.addresses.length ? (
          <>
            <div className="flex justify-center">
              <QrCode text={shared.addresses[at]} />
            </div>
            <p className="text-center text-sm t-main">{shared.count ? `Dhwani and ${songs(shared.count)}, ${size(shared.bytes)}` : "Dhwani"}</p>
            <ol className="list-decimal pl-5 text-xs t-sub space-y-1.5">
              <li>Connect the other phone to the same Wi-Fi as this one, or to this phone&apos;s hotspot. Internet is not needed.</li>
              <li>Scan the code with its camera and open the page.</li>
              <li>Keep this screen open until it has finished.</li>
            </ol>
            <p className="text-xs t-sub">
              If the page doesn&apos;t open, turn off mobile data on the other phone for a moment, or type: <span className="t-main break-all select-all">{shared.addresses[at]}</span>
            </p>
            {shared.addresses.length > 1 && (
              <button type="button" onClick={() => setAt((at + 1) % shared.addresses.length)} className={`${other} w-full`}>
                Try this phone&apos;s other network
              </button>
            )}
          </>
        ) : (
          <>
            <p className="text-sm t-main">This phone isn&apos;t on a network. Turn on its hotspot, or connect both phones to the same Wi-Fi. Then try again.</p>
            <button type="button" onClick={openNetworkSettings} className={`${other} w-full`}>
              Open network settings
            </button>
          </>
        )}
        {problem}
        <button type="button" disabled={busy} onClick={() => void open()} className={`${other} w-full`}>
          Make a new code
        </button>
      </Sheet>
    );

  return (
    <Sheet title="Share Dhwani" onClose={onClose}>
      <p className="text-xs t-sub">For a phone that is next to you. No internet and no laptop needed.</p>
      <div className="space-y-2">
        {option("app", "Only Dhwani", "They add their own songs")}
        {option("space", "Dhwani and my songs", mine.length ? `${songs(mine.length)} saved on this phone` : "No songs are saved on this phone yet", !mine.length)}
        {lists.map((p) => option(String(p.id), `Dhwani and ${p.name}`, `${songs(p.songs.length)} saved on this phone`))}
        {option("choose", "Dhwani and songs I choose", `From ${songs(here.length)} saved on this phone`, !here.length)}
      </div>
      {what !== "app" && <p className="text-xs t-sub">Only share songs you have the right to share. Your likes, spaces and computer are never shared.</p>}
      {problem}
      {what === "choose" ? (
        <button type="button" onClick={() => setPage("songs")} className={`${main} w-full`}>
          Choose songs
        </button>
      ) : (
        go
      )}
    </Sheet>
  );
}

const BROKE_OFF = "The connection to the other phone broke off. Keep the phones close together and try again: what arrived stays.";

/** Songs from a phone whose code was scanned. */
export function TakeSongs({ from, tracks, onChanged, onClose }: { from: string; tracks: Track[]; onChanged: () => void; onClose: () => void }) {
  const [list, setList] = useState<{ from: string; songs: GivenSong[] } | null>(null);
  const [left, setLeft] = useState<Set<number>>(new Set()); // not wanted
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState<number | null>(null);
  const closed = useRef(false);
  const tracksRef = useRef(tracks);
  tracksRef.current = tracks;

  useEffect(() => {
    closed.current = false;
    listFrom(from).then(setList, (err) => setError(message(err)));
    return () => {
      closed.current = true;
    };
  }, [from]);

  const known = (s: GivenSong) => isHere(s, tracksRef.current);
  const wanted = list?.songs.map((s, n) => ({ s, n })).filter(({ s, n }) => !left.has(n) && !known(s)) ?? [];
  const take = async () => {
    setError("");
    keepScreenOn(true);
    let got = 0;
    try {
      for (const [i, { s, n }] of wanted.entries()) {
        if (closed.current) break;
        setStep(`Song ${i + 1} of ${wanted.length}`);
        const sound = await takeFrom(from, "song", n);
        if (sound.size !== s.size) throw new Error(BROKE_OFF);
        const cover = s.cover ? await takeFrom(from, "cover", n).catch(() => null) : null;
        const added = await keepSong(new File([sound], s.name, { type: s.type }), {
          video: VIDEO.test(s.video) ? s.video : undefined, details: s.details, cover, lyrics: s.lyrics as Lyrics | null,
        });
        if (added) got += 1;
        onChanged();
      }
      setDone(got);
    } catch (err) {
      // The browser's own words for a download that stopped halfway say nothing to anyone
      setError(err instanceof TypeError ? BROKE_OFF : message(err));
    }
    keepScreenOn(false);
    setStep("");
  };

  return (
    <Sheet title={list ? `Songs from ${list.from}` : "Songs from another phone"} onClose={onClose}>
      {!list && !error && <Loader2 className="w-5 h-5 animate-spin accent-text" aria-label="Looking" />}
      {list && done === null && (
        <>
          {list.songs.length === 0 && <p className="text-sm t-main">Only Dhwani was shared, and you have it already.</p>}
          <div className="max-h-[50vh] overflow-y-auto">
            {list.songs.map((s, n) => (
              <CheckRow
                key={n}
                on={!left.has(n) && !known(s)}
                disabled={Boolean(step) || known(s)}
                title={String(s.details.title || s.name)}
                sub={known(s) ? "You have this song" : String(s.details.artist || "")}
                onToggle={() =>
                  setLeft((prev) => {
                    const next = new Set(prev);
                    if (!next.delete(n)) next.add(n);
                    return next;
                  })
                }
              />
            ))}
          </div>
        </>
      )}
      {done !== null && (
        <p role="status" className="text-sm t-main">
          {songs(done)} saved on this phone. You can play {done === 1 ? "it" : "them"} now.
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-rose-300">
          {error}
        </p>
      )}
      {list && list.songs.length > 0 && done === null ? (
        <button type="button" disabled={!wanted.length || Boolean(step)} onClick={() => void take()} className={`${main} w-full`}>
          {step ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
          {step || (wanted.length ? `Get ${songs(wanted.length)}, ${size(wanted.reduce((sum, { s }) => sum + s.size, 0))}` : "Nothing new to get")}
        </button>
      ) : (
        <button type="button" onClick={onClose} className={`${main} w-full`}>
          Close
        </button>
      )}
    </Sheet>
  );
}
