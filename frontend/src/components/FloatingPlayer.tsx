import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ChevronDown, Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { getPosition, onPosition } from "../lib/position";
import type { Track } from "../types";
import { SeekBar } from "./SeekBar";

interface FloatingPlayerProps {
  /** The buttons of the big player; null while another page is open */
  controls: HTMLElement | null;
  track: Track;
  art: string;
  credits: string;
  duration: number;
  isPlaying: boolean;
  onTogglePlay: () => void;
  onPrevious: () => void;
  onNext: () => void;
  onSeek: (seconds: number) => void;
  /** Go to the big player */
  onShowPlayer: () => void;
}

const AROUND = 2 * Math.PI * 30;
const SPOT_KEY = "dhwani_player_spot";

/** Where its middle is, as parts of the screen's width and height, so that it stays on a screen that is turned. */
type Spot = { x: number; y: number };

function savedSpot(): Spot | null {
  try {
    const { x, y } = JSON.parse(localStorage.getItem(SPOT_KEY) || "");
    return x >= 0 && x <= 1 && y >= 0 && y <= 1 ? { x, y } : null;
  } catch {
    return null; // never moved: the corner
  }
}

/** Lets a finger or the mouse move the player anywhere. A short press still works as a press. */
function useDrag() {
  const [spot, setSpot] = useState(savedSpot);
  const moved = useRef(false);
  const letGo = useRef<(() => void) | null>(null);
  useEffect(() => () => letGo.current?.(), []);

  // After a move the browser may think the page still glides, and drops the click of the next tap. So a tap
  // presses the button from here, in place of that click
  const ref = useCallback((player: HTMLElement | null) => {
    player?.addEventListener(
      "touchend",
      (e) => {
        if (!e.cancelable || e.touches.length || e.target instanceof HTMLInputElement) return;
        e.preventDefault();
        if (!moved.current) (e.target as Element).closest("button")?.click();
      },
      { passive: false }
    );
  }, []);

  const onPointerDown = (e: React.PointerEvent<HTMLElement>) => {
    if (!e.isPrimary) return;
    moved.current = false;
    if (e.button !== 0 || e.target instanceof HTMLInputElement) return; // the seek bar has its own drag
    const box = e.currentTarget.getBoundingClientRect();
    const [fromX, fromY] = [e.clientX, e.clientY];
    const { clientWidth, clientHeight } = document.documentElement;
    const part = (at: number, whole: number) => Math.min(1, Math.max(0, at / whole));
    let last: Spot | null = null;

    // The whole window is followed: a fast mouse leaves the small icon at once
    const move = (to: PointerEvent) => {
      if (!to.isPrimary || (!last && Math.hypot(to.clientX - fromX, to.clientY - fromY) < 8)) return;
      moved.current = true;
      last = {
        x: part(box.left + box.width / 2 + to.clientX - fromX, clientWidth),
        y: part(box.top + box.height / 2 + to.clientY - fromY, clientHeight),
      };
      setSpot(last);
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      letGo.current = null;
      if (last) localStorage.setItem(SPOT_KEY, JSON.stringify(last));
    };
    letGo.current?.();
    letGo.current = stop;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };
  const onClickCapture = (e: React.MouseEvent) => {
    if (moved.current && e.detail > 0) e.stopPropagation(); // the end of a move, not a press
    moved.current = false;
  };
  return { spot, handlers: { ref, onPointerDown, onClickCapture } };
}

/** How far the song is, drawn around the cover. Redraws 100 times per song at most. */
function Ring({ duration }: { duration: number }) {
  const percent = useSyncExternalStore(onPosition, () => Math.min(100, Math.round((getPosition() / Math.max(1, duration)) * 100)));
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" className="absolute inset-0 w-full h-full -rotate-90 pointer-events-none">
      <circle cx="32" cy="32" r="30" fill="none" stroke="rgba(255,255,255,0.2)" strokeWidth="3" />
      <circle cx="32" cy="32" r="30" fill="none" stroke="var(--accent)" strokeWidth="3" strokeLinecap="round"
        strokeDasharray={AROUND} strokeDashoffset={AROUND * (1 - percent / 100)} />
    </svg>
  );
}

/** The song's cover in the corner while the big player is out of sight. It opens into a small player. */
export function FloatingPlayer({ controls, track, art, credits, duration, isPlaying, onTogglePlay, onPrevious, onNext, onSeek, onShowPlayer }: FloatingPlayerProps) {
  const [inSight, setInSight] = useState(true);
  const [open, setOpen] = useState(false);
  const { spot, handlers } = useDrag();

  useEffect(() => {
    if (!controls) return setInSight(false);
    // The header covers the top of the page
    const observer = new IntersectionObserver(([entry]) => setInSight(entry.isIntersecting), { rootMargin: "-90px 0px 0px 0px" });
    observer.observe(controls);
    return () => observer.disconnect();
  }, [controls]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (inSight) return null;
  const place = {
    ...handlers,
    "data-moved": spot ? "" : undefined,
    style: spot ? ({ "--x": `${spot.x * 100}%`, "--y": `${spot.y * 100}%` } as React.CSSProperties) : undefined,
  };
  if (!open)
    return (
      <button
        {...place}
        type="button"
        onClick={() => setOpen(true)}
        title={`${track.title}: press to open, hold and move to place it`}
        aria-label={`Open the small player: ${track.title}`}
        className="floating-player floating-icon rounded-full shadow-2xl bg-black p-1"
      >
        <img src={art} alt="" draggable={false} className="w-full h-full rounded-full object-cover" />
        <span className="absolute inset-0 m-auto w-7 h-7 rounded-full bg-black/60 text-white flex items-end justify-center gap-0.5 p-2">
          {[1, 2, 3].map((n) => (
            <span key={n} className={`w-0.5 rounded-full bg-white bar${n} ${isPlaying ? "" : "paused-bar"}`} />
          ))}
        </span>
        <Ring duration={duration} />
      </button>
    );

  const round = "rounded-full flex items-center justify-center shrink-0";
  return (
    <section {...place} aria-label="Small player" className="floating-player floating-open rounded-3xl overflow-hidden border border-white/15 shadow-2xl bg-black">
      <img src={art} alt="" className="absolute inset-0 w-full h-full object-cover opacity-40 blur-2xl scale-110 pointer-events-none" />
      <div className="relative bg-black/55 p-3.5 space-y-2.5">
        <div className="flex items-center gap-3">
          <button type="button" onClick={onShowPlayer} title="Show the player" className="flex items-center gap-3 min-w-0 flex-1 text-left">
            <img src={art} alt="" draggable={false} className="w-12 h-12 rounded-xl object-cover border border-white/20 shrink-0" />
            <span className="min-w-0">
              <span className="block text-sm font-bold text-white truncate">{track.title}</span>
              <span className="block text-xs text-white/75 truncate">{credits}</span>
            </span>
          </button>
          <button type="button" onClick={() => setOpen(false)} title="Make it small" className={`${round} w-9 h-9 text-white/80 hover:bg-white/10`}>
            <ChevronDown className="w-5 h-5" />
          </button>
        </div>
        <SeekBar duration={duration} onSeek={onSeek} />
        <div className="flex items-center justify-center gap-4">
          <button type="button" onClick={onPrevious} title="Previous" className={`${round} w-10 h-10 text-white hover:bg-white/10`}>
            <SkipBack className="w-4 h-4" />
          </button>
          <button type="button" autoFocus onClick={onTogglePlay} title={isPlaying ? "Pause" : "Play"} className={`${round} w-11 h-11 accent-bg shadow-lg`}>
            {isPlaying ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 ml-0.5" />}
          </button>
          <button type="button" onClick={onNext} title="Next" className={`${round} w-10 h-10 text-white hover:bg-white/10`}>
            <SkipForward className="w-4 h-4" />
          </button>
        </div>
      </div>
    </section>
  );
}
