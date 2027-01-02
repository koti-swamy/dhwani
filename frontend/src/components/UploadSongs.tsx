import React, { useEffect, useRef, useState } from "react";
import { FilePlus2, FolderPlus, Loader2 } from "lucide-react";
import { sendJson } from "../lib/api";
import { droppedFiles, isSong, uploadSong } from "../lib/upload";

/** Sends song files from this device to the laptop, chosen or dropped, and adds them to the library. */
export function UploadSongs({ onAdded, onBusy }: { onAdded: () => unknown; onBusy?: (busy: boolean) => void }) {
  const [step, setStep] = useState("");
  const [result, setResult] = useState("");
  const [failed, setFailed] = useState<string[]>([]);
  const [over, setOver] = useState(false);
  const filesRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const busy = Boolean(step);
  useEffect(() => onBusy?.(busy), [busy, onBusy]);

  const add = async (chosen: File[]) => {
    const songs = chosen.filter((f) => isSong(f.name));
    setFailed([]);
    if (!songs.length) {
      setResult(chosen.length ? "No songs in there. MP3, FLAC, M4A, OGG, Opus and WAV files work." : "");
      return;
    }
    setResult("");
    const problems: string[] = [];
    for (const [i, song] of songs.entries()) {
      setStep(`Adding ${i + 1} of ${songs.length}…`);
      try {
        await uploadSong(song);
      } catch (err) {
        problems.push(`${song.name}: ${err instanceof Error ? err.message : "failed"}`);
      }
    }
    setFailed(problems);
    try {
      if (problems.length < songs.length) {
        setStep("Reading the songs…");
        const scan = await sendJson("/api/reindex", "POST");
        setResult(scan.added ? `${scan.added} new song${scan.added === 1 ? "" : "s"} added` : "These songs are already in your library");
        await onAdded();
      }
    } catch (err) {
      setResult(`The songs were copied, but not added yet: ${err instanceof Error ? err.message : "failed"}. Choose Scan for new songs.`);
    } finally {
      setStep("");
    }
  };

  const picked = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = [...(e.target.files || [])];
    e.target.value = "";
    void add(files);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!step) void droppedFiles(e.dataTransfer).then(add, () => setResult("The dropped files could not be read"));
      }}
      className={`rounded-2xl border border-dashed p-4 space-y-3 ${over ? "accent-border bg-white/10" : "border-white/20"}`}
    >
      <p className="text-xs t-sub">
        <span className="hidden sm:inline">Drop songs or folders here, or choose them. </span>They are copied to Dhwani&apos;s music folder.
      </p>
      <input ref={filesRef} type="file" multiple accept="audio/*,.mp3,.flac,.m4a,.ogg,.opus,.wav" aria-label="Song files" className="hidden" onChange={picked} />
      <input ref={folderRef} type="file" {...{ webkitdirectory: "" }} aria-label="Folder with songs" className="hidden" onChange={picked} />
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={Boolean(step)}
          onClick={() => filesRef.current?.click()}
          className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50 flex items-center gap-1.5"
        >
          {step ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FilePlus2 className="w-3.5 h-3.5" />}
          {step || "Choose songs"}
        </button>
        <button
          type="button"
          disabled={Boolean(step)}
          onClick={() => folderRef.current?.click()}
          className="hidden sm:flex px-4 py-2 rounded-full glass text-xs t-main disabled:opacity-50 items-center gap-1.5"
        >
          <FolderPlus className="w-3.5 h-3.5" /> Choose a folder
        </button>
      </div>
      {(result || failed.length > 0) && (
        <div className="text-xs t-sub space-y-1" role="status">
          {result && <p className="t-main">{result}</p>}
          {failed.slice(0, 5).map((text) => (
            <p key={text} className="text-rose-300 break-words">
              {text}
            </p>
          ))}
          {failed.length > 5 && <p>…and {failed.length - 5} more</p>}
        </div>
      )}
    </div>
  );
}
