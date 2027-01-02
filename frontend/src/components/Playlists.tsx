import React, { useState } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, ListMusic, Play, Plus, Shuffle, Trash2, X } from "lucide-react";
import type { Playlist, Track } from "../types";
import { MoveHint, SortableList } from "./SortableList";

interface PlaylistsViewProps {
  playlists: Playlist[];
  trackMap: Map<number, Track>;
  queueCount: number;
  queueLabel: string;
  readOnly: boolean;
  onPlay: (playlist: Playlist, startId?: number, shuffle?: boolean) => void;
  onSaveQueue: (name: string) => Promise<boolean>;
  onDelete: (playlist: Playlist) => void;
  onRemoveTrack: (playlist: Playlist, trackId: number) => void;
  /** Put a song in the place of another one */
  onMoveTrack: (playlist: Playlist, trackId: number, targetId: number) => void;
}

/** Moves a song without dragging it. Shown only when the keyboard reaches it. */
function KeyboardMove({ title, up = false, onMove }: { title: string; up?: boolean; onMove: () => void }) {
  return (
    <button
      type="button"
      data-move
      aria-label={`Move ${title} ${up ? "up" : "down"}`}
      onClick={(e) => {
        const button = e.currentTarget;
        const row = button.closest("li");
        onMove();
        // Moving the row may take the focus away, and at either end of the list this button is gone
        requestAnimationFrame(() => (button.isConnected ? button : row?.querySelector<HTMLElement>("[data-move]"))?.focus());
      }}
      className="sr-only focus:not-sr-only focus:p-1.5 t-main shrink-0"
    >
      {up ? <ArrowUp className="w-3.5 h-3.5" /> : <ArrowDown className="w-3.5 h-3.5" />}
    </button>
  );
}

export function PlaylistsView(props: PlaylistsViewProps) {
  const { playlists, trackMap, queueCount, queueLabel, readOnly } = props;
  const [name, setName] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [confirmId, setConfirmId] = useState<number | null>(null);

  return (
    <main className="space-y-4">
      <section className="glass rounded-3xl p-5 space-y-3">
        <div>
          <h2 className="text-base font-bold t-main">Playlists</h2>
          <p className="text-xs t-sub mt-0.5">
            {readOnly
              ? "Your laptop is not reachable, so playlists can be played but not changed."
              : "Save the current queue, or use Add to playlist in a song's ⋮ menu."}
          </p>
        </div>
        {!readOnly && (
          <form
            className="flex gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              if (name.trim() && (await props.onSaveQueue(name.trim()))) setName("");
            }}
          >
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={80}
              aria-label="New playlist name"
              placeholder={`Name for "${queueLabel}" (${queueCount} songs)`}
              className="flex-1 min-w-0 px-3.5 py-2 rounded-full bg-black/30 border border-white/15 text-xs t-main outline-none"
            />
            <button
              type="submit"
              disabled={!name.trim() || !queueCount}
              className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 shrink-0"
            >
              Save queue
            </button>
          </form>
        )}
      </section>

      {!playlists.length && (
        <div className="glass rounded-3xl text-center py-10 text-xs t-sub">No playlists yet.</div>
      )}

      {playlists.map((p) => {
        const songs = p.track_ids.map((id) => trackMap.get(id)).filter(Boolean) as Track[];
        const open = openId === p.id;
        return (
          <section key={p.id} className="glass rounded-3xl p-4">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                aria-expanded={open}
                onClick={() => setOpenId(open ? null : p.id)}
                className="flex items-center gap-2.5 flex-1 min-w-0 text-left"
              >
                <ListMusic className="w-5 h-5 accent-text shrink-0" />
                <span className="min-w-0">
                  <span className="block text-sm font-semibold t-main truncate">{p.name}</span>
                  <span className="block text-xs t-sub">{songs.length} songs</span>
                </span>
                {open ? <ChevronUp className="w-4 h-4 t-sub shrink-0" /> : <ChevronDown className="w-4 h-4 t-sub shrink-0" />}
              </button>
              <button
                type="button"
                title={`Play ${p.name}`}
                disabled={!songs.length}
                onClick={() => props.onPlay(p)}
                className="w-9 h-9 rounded-full accent-bg flex items-center justify-center shrink-0 disabled:opacity-50"
              >
                <Play className="w-4 h-4" />
              </button>
              <button
                type="button"
                title={`Shuffle ${p.name}`}
                disabled={!songs.length}
                onClick={() => props.onPlay(p, undefined, true)}
                className="w-9 h-9 rounded-full glass t-main flex items-center justify-center shrink-0 disabled:opacity-50"
              >
                <Shuffle className="w-4 h-4" />
              </button>
              {!readOnly &&
                (confirmId === p.id ? (
                  <button
                    type="button"
                    onClick={() => {
                      setConfirmId(null);
                      props.onDelete(p);
                    }}
                    onBlur={() => setConfirmId(null)}
                    className="px-3 h-9 rounded-full bg-rose-600 text-white text-xs font-semibold shrink-0"
                  >
                    Delete?
                  </button>
                ) : (
                  <button
                    type="button"
                    title={`Delete ${p.name}`}
                    onClick={() => setConfirmId(p.id)}
                    className="w-9 h-9 rounded-full glass t-sub flex items-center justify-center shrink-0"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                ))}
            </div>
            {open && (
              <div className="mt-3 space-y-2">
                {!readOnly && songs.length > 1 && <MoveHint />}
                <SortableList
                  disabled={readOnly}
                  className="space-y-0.5"
                  onMove={(id, targetId) => props.onMoveTrack(p, id, targetId)}
                  items={songs.map((t, i) => ({ id: t.id, row: (
                  <div className="flex items-center gap-2 row-hover rounded-xl px-2.5 py-1.5">
                    <button type="button" onClick={() => props.onPlay(p, t.id)} className="flex-1 min-w-0 text-left">
                      <span className="block text-xs sm:text-sm t-main truncate">{t.title}</span>
                      <span className="block text-xs t-sub truncate">{t.artist}</span>
                    </button>
                    {!readOnly && i > 0 && <KeyboardMove title={t.title} up onMove={() => props.onMoveTrack(p, t.id, songs[i - 1].id)} />}
                    {!readOnly && i + 1 < songs.length && <KeyboardMove title={t.title} onMove={() => props.onMoveTrack(p, t.id, songs[i + 1].id)} />}
                    {!readOnly && (
                      <button
                        type="button"
                        title={`Remove ${t.title}`}
                        onClick={() => props.onRemoveTrack(p, t.id)}
                        className="p-1.5 t-sub shrink-0"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  ) }))}
                />
              </div>
            )}
          </section>
        );
      })}
    </main>
  );
}

interface AddToPlaylistProps {
  track: Track;
  playlists: Playlist[];
  onAdd: (playlist: Playlist) => void;
  onCreate: (name: string) => void;
  onClose: () => void;
}

export function AddToPlaylistDialog({ track, playlists, onAdd, onCreate, onClose }: AddToPlaylistProps) {
  const [name, setName] = useState("");
  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div role="dialog" aria-label="Add to playlist" className="glass-strong rounded-3xl p-5 w-full max-w-md space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-bold t-main truncate">Add to playlist — {track.title}</h3>
          <button type="button" onClick={onClose} title="Close" className="t-sub">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="max-h-60 overflow-y-auto space-y-1">
          {playlists.map((p) => {
            const added = p.track_ids.includes(track.id);
            return (
              <button
                key={p.id}
                type="button"
                disabled={added}
                onClick={() => onAdd(p)}
                className="w-full flex justify-between gap-2 px-3 py-2 rounded-xl row-hover text-xs t-main disabled:opacity-50"
              >
                <span className="truncate">{p.name}</span>
                <span className="t-sub shrink-0">{added ? "Already added" : `${p.track_ids.length} songs`}</span>
              </button>
            );
          })}
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) onCreate(name.trim());
          }}
        >
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            aria-label="New playlist name"
            placeholder="New playlist"
            className="flex-1 min-w-0 px-3 py-2 rounded-xl bg-black/30 border border-white/15 text-xs t-main outline-none"
          />
          <button
            type="submit"
            disabled={!name.trim()}
            title="Create playlist"
            className="px-3 rounded-xl accent-bg disabled:opacity-50"
          >
            <Plus className="w-4 h-4" />
          </button>
        </form>
      </div>
    </div>
  );
}
