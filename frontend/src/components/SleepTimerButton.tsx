import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Moon } from "lucide-react";
import { durationText, savedMinutes, timeLeft, type SleepCommand, type SleepTimer } from "../lib/sleepTimer";
import { TimeWheel } from "./TimeWheel";

const SAVED = "dhwani_sleep_minutes";
const WIDE = "(min-width: 640px)"; // Tailwind's sm
const GAP = 8;

interface SleepTimerProps {
  timer: SleepTimer | null;
  onChoose: (c: SleepCommand) => void;
}

export function SleepTimerButton({ timer, onChoose }: SleepTimerProps) {
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!timer) return;
    setNow(Date.now());
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [timer]);

  const close = () => {
    setOpen(false);
    button.current?.focus({ preventScroll: true });
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
        title="Sleep timer"
        className={`px-3 h-9 rounded-full bg-black/45 border border-white/20 text-xs font-medium flex items-center gap-1.5 ${
          timer ? "accent-text" : "text-white/85"
        }`}
      >
        <Moon className="w-4 h-4" />
        {timer && timeLeft(timer, now)}
      </button>
      {open && <SleepPicker anchor={button} running={!!timer} onChoose={onChoose} onClose={close} />}
    </>
  );
}

interface PickerProps {
  anchor: React.RefObject<HTMLButtonElement>;
  running: boolean;
  onChoose: (c: SleepCommand) => void;
  onClose: () => void;
}

/** A dropdown at the button on wide screens, a sheet with wheels at the bottom on phones. */
function SleepPicker({ anchor, running, onChoose, onClose }: PickerProps) {
  const panel = useRef<HTMLDivElement>(null);
  const [minutes, setMinutes] = useState(() => savedMinutes(localStorage.getItem(SAVED)));
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  const [place, setPlace] = useState({ left: 0, top: 0 });
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const query = window.matchMedia(WIDE);
    const onWidth = () => setWide(query.matches);
    // Every other key is kept from the player's shortcuts below
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
    };
    query.addEventListener("change", onWidth);
    window.addEventListener("keydown", onKey);
    panel.current?.focus({ preventScroll: true });
    return () => {
      query.removeEventListener("change", onWidth);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  useLayoutEffect(() => {
    if (!wide) return;
    const move = () => {
      const at = anchor.current?.getBoundingClientRect();
      const size = panel.current?.getBoundingClientRect();
      if (!at || !size) return;
      const below = at.bottom + GAP;
      const top = below + size.height + GAP <= window.innerHeight ? below : at.top - GAP - size.height;
      const inside = (v: number, room: number) => Math.max(GAP, Math.min(v, room - GAP));
      setPlace({
        left: inside(at.left + at.width / 2 - size.width / 2, window.innerWidth - size.width),
        top: inside(top, window.innerHeight - size.height),
      });
    };
    move();
    window.addEventListener("resize", move);
    window.addEventListener("scroll", move, true);
    return () => {
      window.removeEventListener("resize", move);
      window.removeEventListener("scroll", move, true);
    };
  }, [wide, anchor]);

  const choose = (c: SleepCommand) => {
    onClose();
    onChoose(c);
  };
  const start = () => {
    localStorage.setItem(SAVED, String(minutes));
    choose({ minutes });
  };
  const hours = Math.floor(minutes / 60);
  const other = "h-10 px-4 rounded-full glass text-xs font-medium t-main whitespace-nowrap";

  // Drawn on the page itself, so the player card can't cut it off
  return createPortal(
    <div
      onClick={(e) => {
        e.stopPropagation();
        onClose();
      }}
      className={`fixed inset-0 z-50 ${wide ? "" : "bg-black/70 backdrop-blur-sm flex items-end"}`}
    >
      <div
        ref={panel}
        role="dialog"
        aria-label="Sleep timer"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key !== "Escape") e.stopPropagation();
        }}
        style={wide ? place : { paddingBottom: "calc(1rem + env(safe-area-inset-bottom))" }}
        className={`glass-strong p-4 space-y-3 outline-none ${wide ? "fixed w-64 rounded-2xl shadow-2xl" : "w-full rounded-t-3xl"}`}
      >
        <div className="flex gap-3">
          <TimeWheel label="Hours" count={12} value={hours} wheel={!wide} onChange={(h) => setMinutes((m) => h * 60 + (m % 60))} />
          <TimeWheel
            label="Minutes"
            count={60}
            value={minutes % 60}
            wheel={!wide}
            onChange={(n) => setMinutes((m) => Math.floor(m / 60) * 60 + n)}
          />
        </div>
        <button
          type="button"
          disabled={!minutes}
          onClick={start}
          className="w-full h-10 rounded-full accent-bg text-sm font-semibold disabled:opacity-50"
        >
          {minutes ? `Start ${durationText(minutes)}` : "Choose a time"}
        </button>
        <div className="flex gap-2">
          <button type="button" onClick={() => choose("song")} className={`${other} flex-1`}>
            End of song
          </button>
          {running && (
            <button type="button" onClick={() => choose("cancel")} className={`${other} flex-1`}>
              Turn off
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
