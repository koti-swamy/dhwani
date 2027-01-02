import React, { useCallback, useEffect, useRef, useState } from "react";
import { Check, Clock, Download, FileSpreadsheet, FileUp, FolderOpen, FolderSearch, Link2, Loader2, Mic2, RotateCcw, Search, Trash2, X } from "lucide-react";
import { sendJson } from "../lib/api";
import { DetailOptions, type Options } from "./DetailOptions";
import { FetchSongs } from "./FetchSongs";
import { Foldable } from "./Foldable";
import { ReviewSongs } from "./ReviewSongs";
import { UploadSongs } from "./UploadSongs";
import { YouTubeSearch } from "./YouTubeSearch";

const FIELDS = [
  ["title", "Title"],
  ["music_director", "Composer (music director)"],
  ["singer", "Singer"],
  ["movie", "Film"],
  ["language", "Language"],
  ["category", "Category"],
  ["mood", "Mood"],
] as const;

type Details = Record<(typeof FIELDS)[number][0], string>;
type Status = "waiting" | "downloading" | "done" | "failed";
interface ImportItem {
  id: number;
  video_id: string;
  title: string;
  status: Status;
  error: string;
  track_id: number | null;
  step: string;
  note: string;
  /** Whether the music catalogue confirmed the details; empty if the user looked them over */
  checked?: string;
  trimmed: number;
  /** It has no lyrics, and none are on their way */
  no_lyrics?: boolean;
}
interface Progress {
  counts: Record<Status, number>;
  /** Songs in the library whose lyrics are still being written */
  /** Songs whose lyrics are still being written, and whose words are still being timed */
  writing?: number;
  timing?: number;
  items: ImportItem[];
}
interface CsvResult {
  queued: number;
  duplicate: number;
  waiting: number;
  /** Already on the laptop: only put in this space */
  added?: number;
  problems: { row: number; value: string; problem: string }[];
}

const WAYS = [
  ["search", "Search YouTube", Search],
  ["link", "From a link", Link2],
  ["device", "From this device", FolderOpen],
  ["list", "From a list", FileSpreadsheet],
] as const;
type Way = (typeof WAYS)[number][0];
const WAY_KEY = "dhwani_add_way";

const TEMPLATE = "url,title,composer,singer,movie,language,category,mood\r\nhttps://www.youtube.com/watch?v=VIDEO_ID,,,,,,,\r\n";
const inputClass = "w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 text-xs t-main outline-none";

/** Excel saves CSVs in several encodings; plain UTF-8 reading would garble names. */
async function readCsvFile(file: File): Promise<string> {
  const bytes = await file.arrayBuffer();
  const head = new Uint8Array(bytes.slice(0, 2));
  if (head[0] === 0xff && head[1] === 0xfe) return new TextDecoder("utf-16le").decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");

interface ScanResult {
  added: number;
  moved: number;
  removed: number;
  returned: number;
  unreadable: string[];
  unreadable_count: number;
  problem: string;
}

function scanSummary(r: ScanResult): string {
  if (r.problem) return r.problem;
  const parts = [
    r.added && `${plural(r.added, "new song")} added`,
    r.moved && `${plural(r.moved, "moved song")} found again`,
    r.returned && `${plural(r.returned, "song")} back`,
    r.removed && `${plural(r.removed, "song")} hidden, because the file is gone`,
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "No new songs found";
}

interface AddSongsProps {
  onAdded: () => unknown;
  onUndoTrim: (trackId: number) => Promise<void>;
  /** A link that another app shared with Dhwani */
  link?: string;
}

/** Whether songs from YouTube also get their lyrics. */
function LyricsChoice({ wanted, onChange, time }: { wanted: boolean; onChange: (wanted: boolean) => void; time: string }) {
  return (
    <label className="relative flex items-start gap-3 py-2 cursor-pointer">
      <input
        type="checkbox"
        checked={wanted}
        onChange={(e) => onChange(e.target.checked)}
        className="peer sr-only"
      />
      <span
        aria-hidden="true"
        className={`mt-0.5 w-5 h-5 shrink-0 rounded-md flex items-center justify-center transition peer-focus-visible:ring-2 peer-focus-visible:ring-white/70 ${
          wanted ? "accent-bg" : "border-2 border-white/50"
        }`}
      >
        {wanted && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
      </span>
      <span className="text-sm t-main">
        Get lyrics too
        <span className="block text-xs t-sub mt-0.5">
          {wanted
            ? time
            : "Faster: adds only the cover and details. You can get lyrics later with “Fetch details and lyrics”."}
        </span>
      </span>
    </label>
  );
}

export function AddSongsView({ onAdded, onUndoTrim, link }: AddSongsProps) {
  const [way, setWay] = useState<Way>(() => WAYS.find(([id]) => id === localStorage.getItem(WAY_KEY))?.[0] ?? "search");
  useEffect(() => {
    if (!link) return;
    setWay("link");
    setUrl(link);
    setDetails(null);
  }, [link]);
  const [uploading, setUploading] = useState(false);
  const [searching, setSearching] = useState(false);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<"" | "check" | "add" | "csv" | "scan">("");
  const [error, setError] = useState("");
  const [details, setDetails] = useState<Details | null>(null);
  const [checked, setChecked] = useState<{ text: string; confirmed: boolean; options?: Options } | null>(null);
  const [similar, setSimilar] = useState<string[]>([]);
  const [existing, setExisting] = useState(""); // title of a song that only other spaces have
  const [scanResult, setScanResult] = useState<ScanResult | null>(null);
  const [fetching, setFetching] = useState(false);
  const [csvResult, setCsvResult] = useState<CsvResult | null>(null);
  const [linkLyrics, setLinkLyrics] = useState(true);
  const [csvLyrics, setCsvLyrics] = useState(true);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [learned, setLearned] = useState<{ heard: string; meant: string }[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const seenRef = useRef<{ done: number; writing: number; timing: number } | null>(null);

  // The rows below count the songs again when some were added
  const [changes, setChanges] = useState(0);
  const added = useCallback(() => {
    setChanges((n) => n + 1);
    return onAdded();
  }, [onAdded]);

  const refresh = useCallback(async () => {
    try {
      const next: Progress = await sendJson("/api/imports", "GET");
      setProgress(next);
      const now = { done: next.counts.done, writing: next.writing || 0, timing: next.timing || 0 };
      const before = seenRef.current;
      if (before && (now.done > before.done || now.writing < before.writing || now.timing < before.timing)) added();
      seenRef.current = now;
    } catch (err) {
      setError(message(err));
    }
  }, [added]);

  useEffect(() => {
    void refresh();
    sendJson("/api/voice/learned", "GET")
      .then((r) => setLearned(r.learned || []))
      .catch(() => {});
  }, [refresh]);

  const active = (progress?.counts.waiting || 0) + (progress?.counts.downloading || 0);
  const busyNow = active + (progress?.writing || 0) + (progress?.timing || 0);
  useEffect(() => {
    if (!busyNow) return;
    const timer = window.setInterval(() => void refresh(), 2000);
    return () => window.clearInterval(timer);
  }, [busyNow, refresh]);

  const run = async (kind: "check" | "add" | "csv" | "scan", work: () => Promise<void>) => {
    setBusy(kind);
    setError("");
    try {
      await work();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy("");
    }
  };

  const chooseWay = (id: Way) => {
    localStorage.setItem(WAY_KEY, id);
    setWay(id);
  };

  const check = () =>
    run("check", async () => {
      setDetails(null);
      setExisting("");
      const found = await sendJson("/api/imports/preview", "POST", { url });
      if (found.existing) {
        setExisting(found.existing.title);
        return;
      }
      setSimilar(found.similar || []);
      setChecked({ text: found.checked || "", confirmed: Boolean(found.confirmed), options: found.options });
      setDetails(Object.fromEntries(FIELDS.map(([f]) => [f, String(found[f] || "")])) as Details);
    });

  const add = () =>
    run("add", async () => {
      const { status } = await sendJson("/api/imports", "POST", { url, details: details ?? {}, lyrics: linkLyrics });
      if (status === "added") added();
      setDetails(null);
      setExisting("");
      setUrl("");
      await refresh();
    });

  const uploadCsv = (file: File) =>
    run("csv", async () => {
      setCsvResult(null);
      const result: CsvResult = await sendJson("/api/imports/csv", "POST", { csv: await readCsvFile(file), lyrics: csvLyrics });
      setCsvResult(result);
      if (result.added) added();
      await refresh();
    });

  const change = async (path: string, method: string) => {
    try {
      await sendJson(path, method);
      await refresh();
    } catch (err) {
      setError(message(err));
    }
  };

  const scan = () =>
    run("scan", async () => {
      setScanResult(null);
      setScanResult(await sendJson("/api/reindex", "POST"));
      added();
    });

  const forget = async (heard: string) => {
    try {
      await sendJson(`/api/voice/learned?heard=${encodeURIComponent(heard)}`, "DELETE");
      setLearned((prev) => prev.filter((x) => x.heard !== heard));
    } catch (err) {
      setError(message(err));
    }
  };

  const counts = progress?.counts;

  return (
    <main className="space-y-4">
      {error && (
        <div role="alert" className="glass rounded-2xl px-4 py-2.5 text-xs text-rose-300 flex items-center justify-between gap-2">
          <span>{error}</span>
          <button type="button" aria-label="Dismiss" onClick={() => setError("")}>
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <section data-tour="add" className="space-y-3">
        <h2 className="text-base font-bold t-main">Add songs</h2>
        <div role="group" aria-label="Where the songs come from" className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {WAYS.map(([id, label, Icon]) => {
            const busyHere = id === "search" ? searching : id === "device" ? uploading || busy === "scan" : id === "list" ? busy === "csv" : busy === "check" || busy === "add";
            const Shown = busyHere ? Loader2 : Icon;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={way === id}
                onClick={() => chooseWay(id)}
                className={`min-h-20 px-2 py-3 rounded-2xl text-xs sm:text-sm font-semibold flex flex-col items-center justify-center gap-2 text-center transition ${
                  way === id ? "accent-bg" : "glass t-main"
                }`}
              >
                <Shown className={`w-5 h-5 ${busyHere ? "animate-spin" : ""}`} />
                {label}
              </button>
            );
          })}
        </div>

        <div hidden={way !== "search"} className="glass rounded-3xl p-5">
          <YouTubeSearch
            lyrics={linkLyrics}
            lyricsChoice={<LyricsChoice wanted={linkLyrics} onChange={setLinkLyrics} time="Takes a few minutes per song." />}
            onBusy={setSearching}
            onAdded={added}
            onQueued={refresh}
          />
        </div>

        <div hidden={way !== "link"} className="glass rounded-3xl p-5 space-y-3">
          <p className="text-xs t-sub">Paste a YouTube link. The song downloads to your laptop. Only add songs you have the right to download.</p>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (url.trim() && !busy) void check();
            }}
          >
            <input
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                setDetails(null);
                setExisting("");
              }}
              aria-label="YouTube link"
              placeholder="https://www.youtube.com/watch?v=…"
              className="flex-1 min-w-0 px-3.5 py-2 rounded-full bg-black/30 border border-white/15 text-xs t-main outline-none"
            />
            <button
              type="submit"
              disabled={!url.trim() || Boolean(busy)}
              className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 shrink-0 flex items-center gap-1.5"
            >
              {busy === "check" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Link2 className="w-3.5 h-3.5" />}
              Check link
            </button>
          </form>

          {existing && (
            <div role="status" className="flex flex-wrap items-center gap-2 text-xs t-main">
              <span>“{existing}” is already on your laptop, but not in your space.</span>
              <button type="button" disabled={Boolean(busy)} onClick={() => void add()} className="px-4 py-2 rounded-full accent-bg font-semibold disabled:opacity-50">
                Add to my space
              </button>
            </div>
          )}

          {details && (
            <div className="space-y-3">
              {similar.length > 0 && (
                <p className="text-xs text-amber-300">You may already have this song: {similar.join(", ")}</p>
              )}
              {checked?.text && (
                <p role="status" className={`text-xs ${checked.confirmed ? "text-emerald-400" : "text-amber-300"}`}>
                  {checked.text}
                </p>
              )}
              {checked?.options && (
                <details open={!checked.confirmed} className="rounded-2xl border border-white/10 p-3">
                  <summary className="text-xs t-main cursor-pointer">Compare YouTube and Apple</summary>
                  <div className="mt-3">
                    <DetailOptions options={checked.options} values={details} onPick={(field, value) => setDetails({ ...details, [field]: value })} />
                  </div>
                </details>
              )}
              <div className="grid sm:grid-cols-2 gap-3">
                {FIELDS.map(([field, label]) => (
                  <label key={field} className="block space-y-1 text-xs">
                    <span className="t-sub">{label}</span>
                    <input
                      value={details[field]}
                      onChange={(e) => setDetails({ ...details, [field]: e.target.value })}
                      className={inputClass}
                    />
                  </label>
                ))}
              </div>
              <LyricsChoice wanted={linkLyrics} onChange={setLinkLyrics} time="Takes a few minutes." />
              <button
                type="button"
                disabled={Boolean(busy) || !details.title.trim()}
                onClick={() => void add()}
                className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 flex items-center gap-1.5"
              >
                <Download className="w-3.5 h-3.5" /> Download and add
              </button>
            </div>
          )}
        </div>

        <div hidden={way !== "device"} className="glass rounded-3xl p-5 space-y-3">
          <p className="text-xs t-sub">
            MP3, FLAC, M4A, OGG, Opus and WAV files work. If you copied songs into Dhwani&apos;s music folder yourself, scan for them.
          </p>
          <UploadSongs onAdded={added} onBusy={setUploading} />
          <button
            type="button"
            disabled={Boolean(busy)}
            onClick={() => void scan()}
            className="px-4 py-2 rounded-full glass text-xs t-main disabled:opacity-50 flex items-center gap-1.5"
          >
            {busy === "scan" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderSearch className="w-3.5 h-3.5" />}
            {busy === "scan" ? "Scanning…" : "Scan for new songs"}
          </button>
          {scanResult && (
            <div className="text-xs t-sub space-y-1" role="status">
              <p className="t-main">{scanSummary(scanResult)}</p>
              {scanResult.unreadable_count > 0 && (
                <p className="break-words">
                  {plural(scanResult.unreadable_count, "file")} could not be read: {scanResult.unreadable.join(", ")}
                  {scanResult.unreadable_count > scanResult.unreadable.length && " and more"}
                </p>
              )}
            </div>
          )}
        </div>

        <div hidden={way !== "list"} className="glass rounded-3xl p-5 space-y-3">
          <p className="text-xs t-sub">
            A CSV file with one YouTube link per row, up to 500 rows. Title, composer, singer, film, language, category and mood columns are optional.
            Only add songs you have the right to download.
          </p>
          <LyricsChoice wanted={csvLyrics} onChange={setCsvLyrics} time="Takes a few minutes per song." />
          <div className="flex flex-wrap gap-2">
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.txt,text/csv,text/plain,text/comma-separated-values,application/csv,application/vnd.ms-excel"
              aria-label="CSV file of YouTube links"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void uploadCsv(file);
              }}
            />
            <button
              type="button"
              disabled={Boolean(busy)}
              onClick={() => fileRef.current?.click()}
              className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 flex items-center gap-1.5"
            >
              {busy === "csv" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileUp className="w-3.5 h-3.5" />}
              Upload CSV
            </button>
            <a
              href={`data:text/csv;charset=utf-8,${encodeURIComponent(TEMPLATE)}`}
              download="dhwani-songs.csv"
              className="px-4 py-2 rounded-full glass text-xs t-main"
            >
              Get a blank template
            </a>
          </div>
          {csvResult && (
            <div className="text-xs t-sub space-y-1" role="status">
              <p className="t-main">
                {plural(csvResult.queued, "song")} added to the list
                {(csvResult.added || 0) > 0 && `, ${csvResult.added} already on your laptop and now in your space`}
                {csvResult.duplicate > 0 && `, ${csvResult.duplicate} already in your library`}
                {csvResult.waiting > 0 && `, ${csvResult.waiting} already waiting`}
                {csvResult.problems.length > 0 && `, ${plural(csvResult.problems.length, "row")} skipped`}
              </p>
              {csvResult.problems.slice(0, 10).map((p) => (
                <p key={p.row}>
                  Row {p.row}: {p.problem} ({p.value})
                </p>
              ))}
              {csvResult.problems.length > 10 && <p>…and {csvResult.problems.length - 10} more</p>}
            </div>
          )}
        </div>
      </section>

      {counts && progress.items.length > 0 && (
        <section className="glass rounded-3xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold t-main" role="status">
              {active > 0 ? `Adding songs: ${active} left` : "Finished adding songs"}
              <span className="text-xs t-sub font-normal ml-2">
                {counts.done} done{counts.failed > 0 && `, ${counts.failed} failed`}
              </span>
            </h2>
            <div className="flex gap-2 text-xs">
              {counts.failed > 0 && (
                <button type="button" onClick={() => void change("/api/imports/retry", "POST")} className="px-3 py-1.5 rounded-full glass t-main flex items-center gap-1">
                  <RotateCcw className="w-3 h-3" /> Retry failed
                </button>
              )}
              {counts.waiting > 0 && (
                <button type="button" onClick={() => void change("/api/imports/waiting", "DELETE")} className="px-3 py-1.5 rounded-full glass t-main">
                  Cancel waiting
                </button>
              )}
              {counts.done + counts.failed > 0 && (
                <button type="button" onClick={() => void change("/api/imports/finished", "DELETE")} className="px-3 py-1.5 rounded-full glass t-main">
                  Clear finished
                </button>
              )}
            </div>
          </div>
          <ul className="space-y-2 max-h-96 overflow-y-auto">
            {progress.items.map((item) => (
              <li key={item.id} className="flex items-start gap-2 text-xs">
                <span className="mt-0.5 shrink-0">
                  {item.status === "downloading" && <Loader2 className="w-3.5 h-3.5 animate-spin accent-text" />}
                  {item.status === "waiting" && <Clock className="w-3.5 h-3.5 t-sub" />}
                  {item.status === "done" && <Check className="w-3.5 h-3.5 text-emerald-400" />}
                  {item.status === "failed" && <X className="w-3.5 h-3.5 text-rose-400" />}
                </span>
                <span className="min-w-0">
                  <span className="block t-main truncate">{item.title || `youtu.be/${item.video_id}`}</span>
                  {(item.step || item.note) && <span className="block t-sub">{item.step ? `${item.step}…` : item.note}</span>}
                  {item.checked && <span className="block t-sub">{item.checked}</span>}
                  {item.trimmed > 0 && item.track_id && (
                    <button
                      type="button"
                      onClick={() => void onUndoTrim(item.track_id!).then(refresh)}
                      className="mt-1 px-2.5 py-1 rounded-full glass t-main inline-flex items-center gap-1"
                    >
                      <RotateCcw className="w-3 h-3" /> Undo cut
                    </button>
                  )}
                  {item.no_lyrics && item.track_id && (
                    <button
                      type="button"
                      aria-label={`Get lyrics for ${item.title}`}
                      onClick={() => void change(`/api/lyrics/${item.track_id}`, "POST")}
                      className="mt-1 min-h-8 px-3 py-1 rounded-full glass t-main inline-flex items-center gap-1.5"
                    >
                      <Mic2 className="w-3 h-3 accent-text" /> Get lyrics
                    </button>
                  )}
                  {item.error && <span className="block text-rose-300 break-words">{item.error}</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="space-y-3">
        <h2 className="text-base font-bold t-main pt-2">Look after your library</h2>
        <div className="glass rounded-3xl divide-y divide-white/10">
          <FetchSongs onFound={onAdded} onFetching={setFetching} scanned={changes} />
          <ReviewSongs onSaved={onAdded} fetching={fetching} scanned={changes} />
          {learned.length > 0 && (
            <Foldable name="voice" title="Voice corrections" status={`${learned.length} saved`}>
              <p className="text-xs t-sub">What you picked when asked “Did you mean…?”. Remove any that are wrong.</p>
              <ul className="space-y-1.5">
                {learned.map((x) => (
                  <li key={x.heard} className="flex items-center justify-between gap-2 text-xs t-main">
                    <span className="truncate">
                      “{x.heard}” → {x.meant}
                    </span>
                    <button type="button" aria-label={`Forget ${x.heard}`} onClick={() => void forget(x.heard)} className="t-sub shrink-0">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            </Foldable>
          )}
        </div>
      </section>
    </main>
  );
}
