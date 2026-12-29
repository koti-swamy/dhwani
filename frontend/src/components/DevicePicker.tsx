import React, { useEffect, useState } from "react";
import { MonitorSpeaker, Pause, Play, SkipBack, SkipForward, Volume2, X } from "lucide-react";
import type { Track } from "../types";
import { positionNow, type Device, type RemoteCommand } from "../lib/remote";

interface PickerProps {
  myName: string;
  others: Device[];
  targetId: string | null;
  trackMap: Map<number, Track>;
  onRename: (name: string) => void;
  onPick: (device: Device) => void;
  onPickThis: () => void;
  onClose: () => void;
}

export function DevicePicker({ myName, others, targetId, trackMap, onRename, onPick, onPickThis, onClose }: PickerProps) {
  const [name, setName] = useState(myName);
  const row = "w-full text-left px-3 py-3 rounded-xl flex items-center gap-3";
  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
      <div
        role="dialog"
        aria-label="Play on"
        onClick={(e) => e.stopPropagation()}
        className="glass-strong rounded-3xl p-4 w-full max-w-sm space-y-2"
      >
        <div className="flex items-center justify-between px-2">
          <h3 className="text-sm font-bold t-main">Play on</h3>
          <button type="button" onClick={onClose} title="Close" className="t-sub p-1">
            <X className="w-4 h-4" />
          </button>
        </div>
        <button type="button" onClick={onPickThis} className={`${row} ${targetId ? "row-hover" : "glass accent-border"}`}>
          <MonitorSpeaker className="w-5 h-5 accent-text shrink-0" />
          <span className="text-sm font-semibold t-main">This device</span>
        </button>
        {others.map((d) => (
          <button
            key={d.id}
            type="button"
            onClick={() => onPick(d)}
            className={`${row} ${targetId === d.id ? "glass accent-border" : "row-hover"}`}
          >
            <MonitorSpeaker className="w-5 h-5 accent-text shrink-0" />
            <span className="min-w-0">
              <span className="block text-sm font-semibold t-main truncate">{d.name}</span>
              <span className="block text-xs t-sub truncate">
                {d.playing ? "Playing" : "Paused"}
                {d.track_id && trackMap.has(d.track_id) ? `: ${trackMap.get(d.track_id)!.title}` : ""}
              </span>
            </span>
          </button>
        ))}
        {!others.length && (
          <p className="text-xs t-sub px-3 py-2">Open Dhwani on another device on your home Wi-Fi and it shows up here.</p>
        )}
        <form
          className="flex gap-2 px-1 pt-2"
          onSubmit={(e) => {
            e.preventDefault();
            onRename(name);
          }}
        >
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={32}
            aria-label="Name of this device"
            className="flex-1 min-w-0 px-3 py-2 rounded-xl bg-black/30 border border-white/15 text-xs t-main outline-none"
          />
          <button type="submit" disabled={name.trim() === myName} className="px-3 rounded-xl glass text-xs t-main disabled:opacity-50">
            Rename
          </button>
        </form>
      </div>
    </div>
  );
}

interface RemotePanelProps {
  device: Device;
  track: Track | null;
  fallbackArt: string;
  onCommand: (command: RemoteCommand) => void;
  onChangeDevice: () => void;
  /** Bring the music to this device */
  onPlayHere: () => void;
  /** Stop controlling the other device and leave it as it is */
  onDisconnect: () => void;
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Takes the place of the player while another device is being controlled. */
export function RemotePanel({ device, track, fallbackArt, onCommand, onChangeDevice, onPlayHere, onDisconnect }: RemotePanelProps) {
  const [now, setNow] = useState(Date.now());
  // While dragging, show the finger's position and send only the last one
  const [seek, setSeek] = useState<number | null>(null);
  const [volume, setVolume] = useState<number | null>(null);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(id);
  }, []);
  useEffect(() => {
    if (seek === null) return;
    const id = window.setTimeout(() => {
      onCommand({ action: "seek", position: seek });
      setSeek(null);
    }, 300);
    return () => window.clearTimeout(id);
  }, [seek]);
  useEffect(() => {
    if (volume === null) return;
    const id = window.setTimeout(() => {
      onCommand({ action: "volume", volume });
      setVolume(null);
    }, 200);
    return () => window.clearTimeout(id);
  }, [volume]);

  const duration = track?.duration ?? 0;
  const position = seek ?? positionNow(device, now, duration);
  const round = "rounded-full flex items-center justify-center";
  return (
    <section aria-label={`Playing on ${device.name}`} className="glass accent-border rounded-3xl p-4 space-y-3">
      <div className="flex items-center gap-3">
        <img src={track?.cover_url || fallbackArt} alt="" className="w-16 h-16 rounded-2xl object-cover shrink-0" />
        <div className="min-w-0 flex-1">
          <button
            type="button"
            onClick={onChangeDevice}
            title="Choose another device"
            className="max-w-full text-xs accent-text font-semibold flex items-center gap-1.5"
          >
            <MonitorSpeaker className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">Playing on {device.name}</span>
          </button>
          <div className="text-base font-bold t-main truncate">{track?.title ?? "Nothing yet"}</div>
          <div className="text-xs t-sub truncate">{track?.artist ?? "Tap a song to play it there"}</div>
        </div>
      </div>
      {device.blocked && (
        <p role="alert" className="text-xs accent-text">
          {device.name} won&apos;t start by itself. Tap play on it once, then you can control it from here.
        </p>
      )}
      <div className="flex items-center gap-2.5 text-xs t-sub tabular-nums">
        <span className="w-9 text-right">{clock(position)}</span>
        <input
          type="range"
          aria-label="Position"
          min={0}
          max={Math.max(1, duration)}
          step={1}
          value={position}
          onChange={(e) => setSeek(Number(e.target.value))}
          className="flex-1 h-1 dhwani-range cursor-pointer"
        />
        <span className="w-9">{clock(duration)}</span>
      </div>
      <div className="flex flex-wrap items-center justify-center gap-2.5">
        <button type="button" title="Previous there" onClick={() => onCommand({ action: "previous" })} className={`${round} w-10 h-10 glass t-main`}>
          <SkipBack className="w-4 h-4" />
        </button>
        <button
          type="button"
          title={device.playing ? "Pause there" : "Play there"}
          onClick={() => onCommand({ action: device.playing ? "pause" : "play" })}
          className={`${round} w-12 h-12 accent-bg`}
        >
          {device.playing ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 ml-0.5" />}
        </button>
        <button type="button" title="Next there" onClick={() => onCommand({ action: "next" })} className={`${round} w-10 h-10 glass t-main`}>
          <SkipForward className="w-4 h-4" />
        </button>
        {device.volume !== null && (
          <label className="flex items-center gap-2 glass rounded-full px-3 py-2">
            <Volume2 className="w-4 h-4 t-sub" />
            <input
              type="range"
              aria-label={`Volume on ${device.name}`}
              min={0}
              max={1}
              step={0.02}
              value={volume ?? device.volume}
              onChange={(e) => setVolume(Number(e.target.value))}
              className="w-24 h-1 dhwani-range cursor-pointer"
            />
          </label>
        )}
        <button type="button" onClick={onPlayHere} className="px-4 h-10 rounded-full glass accent-text text-xs font-semibold">
          Play here
        </button>
        <button type="button" onClick={onDisconnect} className="px-4 h-10 rounded-full glass t-sub text-xs">
          Disconnect
        </button>
      </div>
    </section>
  );
}
