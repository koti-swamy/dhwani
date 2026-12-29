import { useSyncExternalStore } from "react";
import { getPosition, onPosition } from "../lib/position";

export function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

/** The only part of the player that redraws as the song moves on */
export function SeekBar({ duration, onSeek }: { duration: number; onSeek: (seconds: number) => void }) {
  const time = useSyncExternalStore(onPosition, getPosition);
  return (
    <div className="flex items-center gap-2.5">
      <span className="text-xs text-white/75 tabular-nums w-9 text-right">{fmtTime(time)}</span>
      <input
        type="range"
        min={0}
        max={Math.max(1, duration)}
        step={0.5}
        value={Math.min(time, Math.max(1, duration))}
        onChange={(e) => onSeek(Number(e.target.value))}
        className="flex-1 h-1 dhwani-range cursor-pointer"
      />
      <span className="text-xs text-white/75 tabular-nums w-9">{fmtTime(duration)}</span>
    </div>
  );
}
