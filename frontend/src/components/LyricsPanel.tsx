import React, { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Maximize2, Pause, Pencil, Play, SkipBack, SkipForward, X } from "lucide-react";
import { fillAt, lineAt, loadLyrics, lyricsNote, splitWords, wordTimes, type Lyrics } from "../lib/lyrics";
import { getExactPosition, getPosition, onPosition, setPosition } from "../lib/position";
import type { Track } from "../types";
import { SeekBar } from "./SeekBar";

interface LyricsPanelProps {
  track: Track;
  /** Address of the copy being played */
  playing: string;
  onSeek: (seconds: number) => void;
  /** Save corrected lines. Resolves to false if that failed */
  onEdit: (trackId: number, lines: [number, string][]) => Promise<boolean>;
  /** Player controls for the full-screen view, which covers the usual ones */
  art: string;
  duration: number;
  isPlaying: boolean;
  onTogglePlay: () => void;
  onPrevious: () => void;
  onNext: () => void;
}

const REST_AFTER_SCROLL_MS = 4000;
const NO_LINES: [number, string][] = [];
const showEditor = (editor: HTMLElement | null) => editor?.scrollIntoView({ block: "nearest" });

const lessMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

interface LyricLinesProps {
  lines: [number, string][];
  words: Lyrics["words"];
  written: Lyrics["written"];
  /** The song is playing and these lines can be seen */
  moving: boolean;
  onSeek: (seconds: number) => void;
  className: string;
}

/** The line being sung. Its letters take on colour with the singing, drawn without React: a busy phone can break up the music. */
function SungLine({ lines, words, line, moving }: Pick<LyricLinesProps, "lines" | "words" | "moving"> & { line: number }) {
  const ref = useRef<HTMLSpanElement>(null);

  useLayoutEffect(() => {
    const text = ref.current;
    const box = text?.parentElement;
    if (!text || !box) return;
    const spans = [...text.children] as HTMLElement[];
    const times = wordTimes(lines, words, line);
    const steps = lessMotion();
    const drawn: number[] = [];
    let slid = 0;

    const draw = (time: number) => {
      const fills = times.map((word) => (steps ? Number(time >= word[0]) : fillAt(word, time)));
      if (fills.every((fill, i) => fill === drawn[i])) return;
      // The phone card has one line and no wrapping: slide a long one along, so what is being sung stays in view
      const style = getComputedStyle(box);
      const room = box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const over = style.whiteSpace === "nowrap" ? text.offsetWidth - room : 0;
      const at = Math.max(0, fills.filter((fill) => fill > 0).length - 1);
      const slide = over > 0 && spans[at] ? Math.min(over, Math.max(0, spans[at].offsetLeft + spans[at].offsetWidth * fills[at] - room / 2)) : 0;
      fills.forEach((fill, i) => {
        if (fill !== drawn[i]) spans[i]?.style.setProperty("--fill", fill.toFixed(3));
        drawn[i] = fill;
      });
      if (slide !== slid) text.style.transform = slide ? `translateX(${-slide}px)` : "";
      slid = slide;
    };

    if (!moving) {
      draw(getPosition());
      return onPosition(() => draw(getPosition()));
    }
    let frame = 0;
    const next = () => {
      const time = getExactPosition();
      draw(time);
      // The position is only told a few times a second: too late for the first letters of the next line
      if (lineAt(lines, time) !== line) setPosition(time);
      frame = requestAnimationFrame(next);
    };
    next();
    return () => cancelAnimationFrame(frame);
  }, [lines, words, line, moving]);

  return (
    <span ref={ref} className="lyric-text">
      {splitWords(lines[line][1]).map((word, i) => (
        <React.Fragment key={i}>
          {i > 0 && " "}
          <span className="lyric-word">{word}</span>
        </React.Fragment>
      ))}
    </span>
  );
}

/** The lines themselves, kept centred on the one being sung */
function LyricLines({ lines, words, written, moving, onSeek, className }: LyricLinesProps) {
  const boxRef = useRef<HTMLDivElement>(null);
  const scrolledAt = useRef(0);
  // Redraws when the line changes, not each time the song moves on
  const current = useSyncExternalStore(onPosition, () => lineAt(lines, getPosition()));

  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const centre = (behavior: ScrollBehavior) => {
      if (Date.now() - scrolledAt.current < REST_AFTER_SCROLL_MS) return;
      const line = box.children[Math.max(0, current)] as HTMLElement | undefined;
      if (!line) return;
      const top = line.offsetTop - box.clientHeight / 2 + line.clientHeight / 2;
      // Glides to a line in view, jumps to one far away. Moves only this box, never the page
      box.scrollTo({ top, behavior: Math.abs(top - box.scrollTop) > box.clientHeight ? "auto" : behavior });
    };
    centre(lessMotion() ? "auto" : "smooth");
    // Turning the phone or resizing the window wraps the lines differently
    let first = true;
    const resized = new ResizeObserver(() => {
      if (!first) centre("auto");
      first = false;
    });
    resized.observe(box);
    return () => resized.disconnect();
  }, [current, lines]);

  const rest = () => {
    // The one-line phone card doesn't scroll: a swipe over it moves the page, and it keeps following the song
    if (boxRef.current && getComputedStyle(boxRef.current).overflowY !== "hidden") scrolledAt.current = Date.now();
  };
  return (
    <div ref={boxRef} onWheel={rest} onTouchMove={rest} className={`lyric-lines no-scrollbar ${className}`}>
      {lines.map(([at, text], i) => (
        <button
          key={`${at}-${i}`}
          type="button"
          aria-current={i === current}
          data-sung={i < current || undefined}
          onClick={() => {
            scrolledAt.current = 0;
            onSeek(at);
          }}
          className={`lyric-line ${written?.includes(i) ? "italic" : ""}`}
        >
          {i === current ? <SungLine key={i} lines={lines} words={words} line={i} moving={moving} /> : text}
        </button>
      ))}
    </div>
  );
}

/** Lyrics that follow the song. Tap a line to jump to it. */
export function LyricsPanel({ track, playing, onSeek, onEdit, ...player }: LyricsPanelProps) {
  // undefined: still looking
  const [found, setFound] = useState<Lyrics | null | undefined>(undefined);
  const [full, setFull] = useState(false);
  const [draft, setDraft] = useState<[number, string][] | null>(null);
  const [saving, setSaving] = useState(false);
  const shown = useRef("");
  const lines = found?.lines ?? NO_LINES;

  useEffect(() => {
    let cancelled = false;
    const song = `${track.id} ${playing}`;
    if (shown.current !== song) {
      setFound(undefined);
      setDraft(null);
    }
    shown.current = song;
    // Newer lyrics of the same song replace the old ones once they are here, and leave a correction being typed alone
    loadLyrics(track, playing)
      .then((lyrics) => !cancelled && setFound((before) => lyrics ?? before ?? null))
      .catch(() => !cancelled && setFound((before) => before ?? null));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [track.id, track.lyrics_version, playing]);

  const loading = found === undefined && Boolean(track.lyrics_version);
  if (!lines.length && !loading && !full) return null;

  if (draft) {
    const save = async () => {
      setSaving(true);
      if (await onEdit(track.id, draft.filter(([, text]) => text.trim()))) setDraft(null);
      setSaving(false);
    };
    return (
      <section ref={showEditor} aria-label="Correct lyrics" className="lyrics-panel glass rounded-3xl p-4 sm:p-5 gap-3">
        <div className="lyrics-body overflow-y-auto space-y-1.5">
          {draft.map(([at, text], i) => (
            <div key={`${at}-${i}`} className="flex items-start gap-1 sm:gap-2">
              <button type="button" onClick={() => onSeek(at)} title="Play from here" className="w-11 h-11 shrink-0 text-xs t-sub tabular-nums">
                {Math.floor(at / 60)}:{String(Math.floor(at % 60)).padStart(2, "0")}
              </button>
              <textarea
                rows={1}
                aria-label={`Line ${i + 1}`}
                value={text}
                maxLength={300}
                onChange={(e) => setDraft(draft.map((line, n) => (n === i ? [at, e.target.value.replace(/\n/g, " ")] : line)))}
                className="lyric-input flex-1 min-w-0 px-3 py-2.5 rounded-lg glass t-main text-base leading-snug"
              />
              <button type="button" onClick={() => setDraft(draft.filter((_, n) => n !== i))} title="Remove line" className="w-11 h-11 shrink-0 flex items-center justify-center t-sub">
                <X className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => setDraft(null)} className="px-5 h-11 rounded-full glass text-sm t-sub">
            Cancel
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void save()}
            className="px-5 h-11 rounded-full glass-strong accent-text text-sm font-semibold disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
      </section>
    );
  }

  return (
    <>
      {(lines.length > 0 || loading) && (
        <section aria-label="Lyrics" aria-busy={loading} className="lyrics-panel lyrics-card glass rounded-3xl">
          <div className="lyrics-card-head flex items-center justify-between pl-5 pr-2 pt-2">
            <h3 className="text-sm font-semibold t-main">Lyrics</h3>
            <button
              type="button"
              disabled={loading}
              onClick={() => setFull(true)}
              title="Full-screen lyrics"
              aria-label="Full-screen lyrics"
              className="w-11 h-11 rounded-full flex items-center justify-center t-sub row-hover disabled:opacity-40"
            >
              <Maximize2 className="w-4 h-4" />
            </button>
          </div>
          {loading ? (
            <div className="lyrics-body px-5 py-6 space-y-5" aria-hidden="true">
              {["w-3/4", "w-1/2", "w-2/3", "w-5/6"].map((width) => (
                <div key={width} className={`h-4 rounded-full bg-white/10 shimmer ${width}`} />
              ))}
            </div>
          ) : (
            <LyricLines lines={lines} words={found?.words} written={found?.written} moving={player.isPlaying && !full} onSeek={onSeek} className="lyrics-body px-3" />
          )}
          {found?.editable && (
            <div className="lyrics-card-foot flex items-center justify-between gap-3 pl-5 pr-3 pb-1 border-t border-[color:var(--border-col)]">
              <p className="text-xs t-sub">{lyricsNote(found)}</p>
              <button type="button" onClick={() => setDraft(lines)} className="flex items-center gap-1.5 h-11 px-2 text-xs accent-text shrink-0">
                <Pencil className="w-3.5 h-3.5" /> Correct
              </button>
            </div>
          )}
        </section>
      )}
      {full && (
        <FullLyrics
          track={track}
          lines={lines}
          words={found?.words}
          written={found?.written}
          loading={loading}
          note={lyricsNote(found)}
          onCorrect={() => {
            setFull(false);
            setDraft(lines);
          }}
          onSeek={onSeek}
          onClose={() => setFull(false)}
          {...player}
        />
      )}
    </>
  );
}

type FullLyricsProps = Omit<LyricsPanelProps, "playing" | "onEdit"> & {
  lines: [number, string][];
  words: Lyrics["words"];
  written: Lyrics["written"];
  loading: boolean;
  /** Where the lyrics came from, if they can be corrected. Shown on phones, whose small card has no room for it */
  note: string;
  onCorrect: () => void;
  onClose: () => void;
};

/** Sing-along view over the whole screen. A <dialog>, so Escape and the phone's back gesture close it. */
function FullLyrics({ track, lines, words, written, loading, note, onCorrect, art, duration, isPlaying, onSeek, onTogglePlay, onPrevious, onNext, onClose }: FullLyricsProps) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (ref.current && !ref.current.open) ref.current.showModal();
  }, []);
  const round = "w-12 h-12 rounded-full bg-white/10 text-white flex items-center justify-center hover:bg-white/20";

  return (
    <dialog ref={ref} onClose={onClose} aria-label={`Lyrics of ${track.title}`} className="lyrics-full">
      <img src={art} alt="" className="absolute inset-0 w-full h-full object-cover blur-3xl scale-125 opacity-50 pointer-events-none" />
      <div className="absolute inset-0 bg-black/65" />
      <div className="lyrics-full-grid">
        <div className="lyrics-full-song">
          <img src={art} alt="" className="lyrics-full-art" />
          <div className="min-w-0 flex-1">
            <h2 className="font-bold text-white text-base lg:text-2xl truncate">{track.title}</h2>
            <p className="text-sm text-white/75 truncate">{track.artist}</p>
          </div>
        </div>
        <button type="button" onClick={() => ref.current?.close()} title="Close" aria-label="Close full-screen lyrics" className={`lyrics-full-close ${round}`}>
          <X className="w-5 h-5" />
        </button>
        {lines.length ? (
          <LyricLines lines={lines} words={words} written={written} moving={isPlaying} onSeek={onSeek} className="lyrics-full-lines" />
        ) : (
          <p className="lyrics-full-lines flex items-center text-lg text-white/75">{loading ? "Loading lyrics…" : "No lyrics for this song"}</p>
        )}
        <div className="lyrics-full-controls">
          {note && (
            <div className="lyrics-full-correct items-center justify-between gap-3">
              <p className="text-xs text-white/75">{note}</p>
              <button type="button" onClick={onCorrect} className="flex items-center gap-1.5 h-11 px-2 text-sm font-semibold text-white shrink-0">
                <Pencil className="w-4 h-4" /> Correct
              </button>
            </div>
          )}
          <SeekBar duration={duration} onSeek={onSeek} />
          <div className="flex items-center justify-center gap-5">
            <button type="button" onClick={onPrevious} title="Previous" aria-label="Previous" className={round}>
              <SkipBack className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={onTogglePlay}
              title={isPlaying ? "Pause" : "Play"}
              aria-label={isPlaying ? "Pause" : "Play"}
              className="w-14 h-14 rounded-full accent-bg flex items-center justify-center"
            >
              {isPlaying ? <Pause className="w-6 h-6" /> : <Play className="w-6 h-6 ml-0.5" />}
            </button>
            <button type="button" onClick={onNext} title="Next" aria-label="Next" className={round}>
              <SkipForward className="w-5 h-5" />
            </button>
          </div>
        </div>
      </div>
    </dialog>
  );
}
