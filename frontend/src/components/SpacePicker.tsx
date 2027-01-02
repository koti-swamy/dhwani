import React, { useEffect, useState } from "react";
import { Check, CircleHelp, Edit3, Loader2, Lock, Plus, Share2, Trash2, X } from "lucide-react";
import { sendJson } from "../lib/api";
import { SPACE_COLORS, changeKey, chooseSpace, keyForPin, leaveSpace, rememberPin, type Scope, type Space } from "../lib/spaces";

const message = (err: unknown) => (err instanceof TypeError ? "Your laptop is not reachable" : err instanceof Error ? err.message : "Something went wrong");
const field = "w-full px-3 py-2.5 rounded-xl bg-black/30 border border-white/15 text-sm t-main outline-none focus-visible:border-white/60";

/** The round picture of a space: its first letter on its colour. */
export function SpaceAvatar({ space, size = 36 }: { space: Pick<Space, "name" | "color">; size?: number }) {
  return (
    <span
      aria-hidden="true"
      className="rounded-full flex items-center justify-center font-bold shrink-0 select-none"
      style={{ width: size, height: size, background: space.color, color: "#14100e", fontSize: size * 0.44 }}
    >
      {[...space.name.trim()][0]?.toUpperCase()}
    </span>
  );
}

export function ScopeSwitch({ scope, onChange, label, mine = "My space" }: { scope: Scope; onChange: (scope: Scope) => void; label: string; mine?: string }) {
  return (
    <div role="group" aria-label={label} className="inline-flex glass rounded-full p-1">
      {(["space", "all"] as const).map((id) => (
        <button
          key={id}
          type="button"
          aria-pressed={scope === id}
          onClick={() => onChange(id)}
          className={`px-4 min-h-9 rounded-full text-xs transition ${scope === id ? "accent-bg font-semibold" : "t-sub"}`}
        >
          {id === "space" ? mine : "All songs"}
        </button>
      ))}
    </div>
  );
}

function Colors({ value, onChange }: { value: string; onChange: (color: string) => void }) {
  return (
    <div role="group" aria-label="Colour" className="flex flex-wrap gap-2">
      {SPACE_COLORS.map((color, i) => (
        <button
          key={color}
          type="button"
          aria-label={`Colour ${i + 1}`}
          aria-pressed={value === color}
          onClick={() => onChange(color)}
          className={`w-9 h-9 rounded-full flex items-center justify-center ${value === color ? "ring-2 ring-white/90" : ""}`}
          style={{ background: color, color: "#14100e" }}
        >
          {value === color && <Check className="w-4 h-4" strokeWidth={3} />}
        </button>
      ))}
    </div>
  );
}

function PinField({ label, value, onChange, focus }: { label: string; value: string; onChange: (pin: string) => void; focus?: boolean }) {
  return (
    <label className="block space-y-1 text-xs">
      <span className="t-sub">{label}</span>
      <input
        type="password"
        inputMode="numeric"
        autoComplete="off"
        maxLength={8}
        autoFocus={focus}
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, ""))}
        className={field}
      />
    </label>
  );
}

const pinProblem = (pin: string) => (pin && pin.length < 4 ? "A PIN has 4 to 8 digits" : "");

interface SpacePickerProps {
  spaces: Space[];
  currentId: number | null;
  /** Songs on the laptop that a new space can start with */
  songCount: number;
  offline: boolean;
  /** The space on screen needs its PIN first, so this can't just be closed */
  locked: boolean;
  onChanged: () => void;
  onTour?: () => void;
  /** In the Android app */
  onShare?: () => void;
  onClose: () => void;
}

/** Who is listening: switch to another space, make one, or change the one on screen. */
export function SpacePicker({ spaces, currentId, songCount, offline, locked, onChanged, onTour, onShare, onClose }: SpacePickerProps) {
  const mine = spaces.find((s) => s.id === currentId);
  const [page, setPage] = useState<"list" | "new" | "edit" | "pin">(locked && mine ? "pin" : "list");
  const [opening, setOpening] = useState<Space | null>(locked && mine ? mine : null);
  const [name, setName] = useState("");
  const [color, setColor] = useState(SPACE_COLORS[0]);
  const [pin, setPin] = useState("");
  const [start, setStart] = useState<"all" | "empty">("all");
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !locked) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, locked]);

  const go = (to: typeof page) => {
    setPage(to);
    setError("");
    setPin("");
    setRemoving(false);
  };

  const enter = (id: number, key = "") => {
    chooseSpace(id, key);
    window.location.reload();
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  const pick = (space: Space) => {
    if (space.id === currentId && !locked) {
      chooseSpace(space.id, localStorage.getItem("dhwani_space_key") || "");
      onClose();
    } else if (space.locked) {
      setOpening(space);
      go("pin");
    } else enter(space.id);
  };

  const unlock = () =>
    run(async () => {
      if (!opening) return;
      let key: string | null | undefined;
      if (offline) {
        key = await keyForPin(opening.id, pin);
        if (key === undefined) throw new Error("Open this space once with your laptop on, then it also opens without it");
        if (key === null) throw new Error("That PIN is not right");
      } else {
        key = (await sendJson(`/api/spaces/${opening.id}/open`, "POST", { pin })).key as string;
        await rememberPin(opening.id, pin, key);
      }
      enter(opening.id, key);
    });

  const create = () =>
    run(async () => {
      if (!name.trim()) throw new Error("Give the space a name");
      if (pinProblem(pin)) throw new Error(pinProblem(pin));
      const made = await sendJson("/api/spaces", "POST", { name, color, pin, start });
      await rememberPin(made.id, pin, made.key);
      enter(made.id, made.key);
    });

  const save = (newPin?: string) =>
    run(async () => {
      if (!mine) return;
      if (!name.trim()) throw new Error("Give the space a name");
      if (newPin && pinProblem(newPin)) throw new Error(pinProblem(newPin));
      const made = await sendJson(`/api/spaces/${mine.id}`, "PATCH", { name, color, ...(newPin === undefined ? {} : { pin: newPin }) });
      if (made.key !== undefined) {
        changeKey(made.key);
        await rememberPin(mine.id, newPin || "", made.key);
      }
      onChanged();
      go("list");
    });

  const remove = () =>
    run(async () => {
      if (!mine) return;
      await sendJson(`/api/spaces/${mine.id}`, "DELETE");
      await rememberPin(mine.id, "", "");
      leaveSpace();
      window.location.reload();
    });

  const title = page === "new" ? "New space" : page === "edit" ? "Edit my space" : page === "pin" ? `Open ${opening?.name}` : "Who is listening?";
  const errorLine = (
    <p role="alert" className="text-xs text-rose-300 min-h-4">
      {error}
    </p>
  );
  const back = (
    <button type="button" onClick={() => go("list")} className="px-4 min-h-10 rounded-full glass text-xs t-sub">
      {locked ? "Other spaces" : "Back"}
    </button>
  );
  const submit = (label: string) => (
    <button type="submit" disabled={busy} className="px-5 min-h-10 rounded-full accent-bg text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60">
      {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
      {label}
    </button>
  );

  return (
    <div onClick={() => !locked && onClose()} className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
        className="glass-strong rounded-3xl p-5 w-full max-w-md max-h-full overflow-y-auto space-y-4"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-bold t-main truncate">{title}</h2>
          {!locked && (
            <button type="button" onClick={onClose} aria-label="Close" className="t-sub w-10 h-10 -m-2 flex items-center justify-center">
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {page === "list" && (
          <>
            <div className="grid grid-cols-2 gap-2.5">
              {spaces.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={s.id === currentId}
                  onClick={() => pick(s)}
                  className={`min-w-0 rounded-2xl p-3.5 flex flex-col items-center gap-2 text-center ${s.id === currentId ? "glass accent-border" : "glass row-hover"}`}
                >
                  <SpaceAvatar space={s} size={52} />
                  <span className="w-full text-sm font-semibold t-main flex items-center justify-center gap-1.5">
                    <span className="truncate">{s.name}</span>
                    {s.locked && <Lock className="w-3.5 h-3.5 t-sub shrink-0" aria-label="has a PIN" />}
                  </span>
                  <span className="text-xs t-sub">
                    {s.songs} song{s.songs === 1 ? "" : "s"}
                  </span>
                </button>
              ))}
            </div>
            {offline ? (
              <p className="text-xs t-sub">New spaces and changes need your laptop.</p>
            ) : (
              <div className="space-y-1">
                <button
                  type="button"
                  onClick={() => {
                    setName("");
                    setColor(SPACE_COLORS.find((c) => !spaces.some((s) => s.color === c)) ?? SPACE_COLORS[0]);
                    go("new");
                  }}
                  className="w-full flex items-center gap-3 px-3 min-h-11 rounded-xl row-hover text-sm t-main"
                >
                  <Plus className="w-4 h-4 accent-text" /> New space
                </button>
                {mine && !locked && (
                  <button
                    type="button"
                    onClick={() => {
                      setName(mine.name);
                      setColor(mine.color);
                      go("edit");
                    }}
                    className="w-full flex items-center gap-3 px-3 min-h-11 rounded-xl row-hover text-sm t-main"
                  >
                    <Edit3 className="w-4 h-4 accent-text" /> Edit my space
                  </button>
                )}
              </div>
            )}
            {onShare && (
              <button type="button" onClick={onShare} className="w-full flex items-center gap-3 px-3 min-h-11 rounded-xl row-hover text-sm t-main">
                <Share2 className="w-4 h-4 accent-text" /> Share Dhwani
              </button>
            )}
            {onTour && (
              <button type="button" onClick={onTour} className="w-full flex items-center gap-3 px-3 min-h-11 rounded-xl row-hover text-sm t-main">
                <CircleHelp className="w-4 h-4 accent-text" /> Show me around
              </button>
            )}
          </>
        )}

        {page === "pin" && opening && (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (pin && !busy) void unlock();
            }}
          >
            <div className="flex justify-center">
              <SpaceAvatar space={opening} size={64} />
            </div>
            <PinField label="PIN" value={pin} onChange={setPin} focus />
            {errorLine}
            <div className="flex justify-between gap-2">
              {back}
              {submit("Open")}
            </div>
          </form>
        )}

        {(page === "new" || page === "edit") && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (!busy) void (page === "new" ? create() : save(pin || undefined));
            }}
          >
            <label className="block space-y-1 text-xs">
              <span className="t-sub">Name</span>
              <input value={name} maxLength={40} autoFocus={page === "new"} onChange={(e) => setName(e.target.value)} className={field} />
            </label>
            <Colors value={color} onChange={setColor} />
            {page === "new" && (
              <fieldset className="space-y-2">
                <legend className="text-xs t-sub mb-1">Which songs should it start with?</legend>
                {(
                  [
                    ["all", `Add all ${songCount} songs`, "Remove what you don't like later"],
                    ["empty", "Start empty", "Pick songs yourself from All songs"],
                  ] as const
                ).map(([id, label, sub]) => (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={start === id}
                    onClick={() => setStart(id)}
                    className={`w-full rounded-2xl px-4 py-2.5 text-left border ${start === id ? "glass accent-border" : "border-white/10"}`}
                  >
                    <span className="flex items-center justify-between text-sm font-semibold t-main">
                      {label}
                      {start === id && <Check className="w-4 h-4 accent-text" />}
                    </span>
                    <span className="block text-xs t-sub">{sub}</span>
                  </button>
                ))}
              </fieldset>
            )}
            <div className="space-y-1">
              <PinField label={page === "edit" && mine?.locked ? "New PIN (leave empty to keep it)" : "PIN (optional, 4 to 8 digits)"} value={pin} onChange={setPin} />
              <p className="text-xs t-sub">A PIN gives privacy within the family. It is not strong security, and All songs still shows every song.</p>
              {page === "edit" && mine?.locked && (
                <button type="button" disabled={busy} onClick={() => void save("")} className="text-xs accent-text underline min-h-9">
                  Remove the PIN
                </button>
              )}
            </div>
            {errorLine}
            <div className="flex justify-between gap-2">
              {back}
              {submit(page === "new" ? "Create space" : "Save")}
            </div>
            {page === "edit" && spaces.length > 1 && (
              <div className="border-t border-white/10 pt-3">
                {removing ? (
                  <div className="space-y-2">
                    <p className="text-sm t-main">Delete this space with its likes, playlists and Up Next? This can&apos;t be undone. The songs stay on your laptop.</p>
                    <div className="flex justify-end gap-2">
                      <button type="button" autoFocus onClick={() => setRemoving(false)} className="px-4 min-h-10 rounded-full glass text-xs t-sub">
                        Cancel
                      </button>
                      <button type="button" disabled={busy} onClick={() => void remove()} className="px-4 min-h-10 rounded-full bg-rose-600 text-white text-xs font-semibold">
                        Delete space
                      </button>
                    </div>
                  </div>
                ) : (
                  <button type="button" onClick={() => setRemoving(true)} className="flex items-center gap-2 text-xs t-sub min-h-10">
                    <Trash2 className="w-3.5 h-3.5" /> Delete this space
                  </button>
                )}
              </div>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
