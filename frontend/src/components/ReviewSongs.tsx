import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Search } from "lucide-react";
import { sendJson } from "../lib/api";
import { changedChoices, currentChoices } from "../lib/choices";
import { Foldable } from "./Foldable";
import { DetailOptions, type Choices, type Options } from "./DetailOptions";

interface ReviewItem extends Choices {
  id: number;
  artist: string;
  options: Options;
  note: string;
}
interface Progress {
  checking: boolean;
  checked: number;
  total: number;
  open: number;
  problem: string;
  items: ReviewItem[];
}

const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");

/** Checks songs already in the library with YouTube and Apple. Only empty details are filled in; the rest is the user's choice. */
export function ReviewSongs({ onSaved, fetching, scanned }: { onSaved: () => unknown; fetching: boolean; scanned: unknown }) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [picks, setPicks] = useState<Record<number, Choices>>({});
  /** Songs whose "Keep as it is" is switched off; it starts switched on */
  const [changing, setChanging] = useState<ReadonlySet<number>>(new Set());
  /** Id of the song being saved; -1 while several are */
  const [saving, setSaving] = useState(0);
  const [error, setError] = useState("");
  const answered = useRef(new Set<number>());

  const call = useCallback(async (path = "", body?: unknown) => {
    try {
      const next: Progress = await sendJson(`/api/reviews${path}`, body === undefined ? "GET" : "POST", body);
      setProgress(next);
    } catch (err) {
      setError(message(err));
    }
  }, []);

  useEffect(() => void call(), [call, fetching, scanned]);
  useEffect(() => {
    if (!progress?.checking) return;
    const timer = window.setInterval(() => void call(), 4000);
    return () => window.clearInterval(timer);
  }, [progress?.checking, call]);

  const answer = async (item: ReviewItem, choices: Partial<Choices>) => {
    setSaving(item.id);
    setError("");
    try {
      await sendJson(`/api/reviews/${item.id}`, "POST", choices);
      answered.current.add(item.id);
      if (Object.keys(choices).length > 0) onSaved();
      await call();
    } catch (err) {
      setError(message(err));
    } finally {
      setSaving(0);
    }
  };

  const switchKeep = (ids: number[], on: boolean) =>
    setChanging((prev) => {
      const next = new Set(prev);
      ids.forEach((id) => (on ? next.delete(id) : next.add(id)));
      return next;
    });

  const keepAll = async (ids: number[]) => {
    setSaving(-1);
    setError("");
    try {
      const next: Progress = await sendJson("/api/reviews/keep", "POST", { ids });
      ids.forEach((id) => answered.current.add(id));
      setProgress(next);
    } catch (err) {
      setError(message(err));
    } finally {
      setSaving(0);
    }
  };

  if (!progress) return error ? <p role="alert" className="px-5 py-3 text-xs text-rose-300">{error}</p> : null;
  const left = progress.total - progress.checked;
  const items = progress.items.filter((i) => !answered.current.has(i.id));
  const kept = items.filter((i) => !changing.has(i.id)).map((i) => i.id);
  const short =
    error || progress.problem
      ? "Needs a look"
      : progress.checking
      ? `Checking… ${progress.checked} of ${progress.total}`
      : progress.open > 0
      ? `${progress.open} to review`
      : progress.checked > 0
      ? "Nothing to review"
      : "Not checked yet";
  const allKept = kept.length === items.length;

  return (
    <Foldable name="check" title="Check my songs" status={short} warning={Boolean(error || progress.problem)}>
      <p className="text-xs t-sub">
        For choosing details yourself: compares your songs with YouTube and Apple&apos;s catalogue and shows what differs. The first
        answer is saved where a detail was empty or the title was only the file&apos;s name. Nothing else changes until you save.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {progress.checking ? (
          <button type="button" onClick={() => void call("/stop", {})} className="px-4 py-2 rounded-full glass t-main flex items-center gap-1.5">
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Stop checking
          </button>
        ) : (
          <button
            type="button"
            disabled={fetching}
            onClick={() => void call("/start", { again: left <= 0 })}
            className="px-4 py-2 rounded-full accent-bg font-semibold disabled:opacity-50 flex items-center gap-1.5"
          >
            <Search className="w-3.5 h-3.5" /> {left <= 0 ? "Check again" : progress.checked > 0 ? "Continue checking" : "Check my songs"}
          </button>
        )}
        <span role="status" className="t-sub">
          {fetching ? "Wait until details are fetched" : `${progress.checked} of ${progress.total} checked`} · {progress.open} to review
        </span>
      </div>
      {progress.checking && <p className="text-xs t-sub">
        This runs in the background. A large library can take half an hour or more.
      </p>}
      {(error || progress.problem) && <p role="alert" className="text-xs text-amber-300">{error || progress.problem}</p>}
      {items.length > 0 && (
        <div className="sticky top-[calc(0.5rem+var(--below-header))] z-10 glass-strong rounded-2xl p-3 flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            disabled={saving !== 0 || kept.length === 0}
            onClick={() => void keepAll(kept)}
            className="px-4 py-2 rounded-full accent-bg font-semibold disabled:opacity-50"
          >
            {kept.length === 0 ? "Keep switched-on songs" : `Keep ${kept.length} ${kept.length === 1 ? "song" : "songs"} as ${kept.length === 1 ? "it is" : "they are"}`}
          </button>
          <button
            type="button"
            disabled={saving !== 0}
            onClick={() => switchKeep(items.map((i) => i.id), !allKept)}
            className="px-4 py-2 rounded-full glass t-main disabled:opacity-50"
          >
            {allKept ? "Switch all off" : `Switch all ${items.length} on`}
          </button>
        </div>
      )}
      <ul className="space-y-3">
        {items.map((item) => {
          const values = picks[item.id] ?? currentChoices(item);
          const changes = changedChoices(item, values);
          return (
            <li key={item.id} className="rounded-2xl border border-white/10 p-4 space-y-3">
              <h3 className="text-sm font-semibold t-main break-words">{item.title}</h3>
              {item.note && <p className="text-xs text-amber-300">{item.note}</p>}
              <DetailOptions
                options={item.options}
                values={values}
                onPick={(field, value) => {
                  setPicks((prev) => ({ ...prev, [item.id]: { ...values, [field]: value } }));
                  switchKeep([item.id], false);
                }}
              />
              <div className="flex flex-wrap gap-2 text-xs">
                <button
                  type="button"
                  disabled={saving !== 0 || !changing.has(item.id) || Object.keys(changes).length === 0}
                  onClick={() => void answer(item, changes)}
                  className="px-4 py-2 rounded-full accent-bg font-semibold disabled:opacity-50"
                >
                  Save my choices
                </button>
                <button
                  type="button"
                  role="switch"
                  aria-checked={!changing.has(item.id)}
                  aria-label={`Keep as it is: ${item.title}`}
                  disabled={saving !== 0}
                  onClick={() => switchKeep([item.id], changing.has(item.id))}
                  className="px-4 py-2 rounded-full glass t-main disabled:opacity-50 flex items-center gap-2"
                >
                  Keep as it is
                  <span aria-hidden="true" className={`w-9 h-5 rounded-full p-0.5 shrink-0 transition ${!changing.has(item.id) ? "accent-bg" : "bg-white/15"}`}>
                    <span className={`block w-4 h-4 rounded-full bg-white transition ${!changing.has(item.id) ? "translate-x-4" : ""}`} />
                  </span>
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      {progress.open > items.length && <p className="text-xs t-sub">{progress.open - items.length} more after these</p>}
    </Foldable>
  );
}
