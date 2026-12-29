import React, { useState } from "react";
import { FolderSearch, Link2, Loader2 } from "lucide-react";
import { sendJson } from "../lib/api";
import { UploadSongs } from "./UploadSongs";

/** Shown instead of the player while the library is empty. */
export function Welcome({ onAdded, onAddLink }: { onAdded: () => unknown; onAddLink: () => void }) {
  const [scanning, setScanning] = useState(false);
  const [note, setNote] = useState("");

  const scan = async () => {
    setScanning(true);
    setNote("");
    try {
      const { added } = await sendJson("/api/reindex", "POST");
      if (added) await onAdded();
      else setNote("No songs were found in the music folder yet.");
    } catch (err) {
      setNote(err instanceof Error ? err.message : "The scan failed");
    } finally {
      setScanning(false);
    }
  };

  return (
    <main className="glass rounded-3xl p-5 sm:p-8 space-y-5 max-w-2xl mx-auto">
      <div>
        <h2 className="text-xl font-bold t-main">Welcome to Dhwani</h2>
        <p className="text-sm t-sub mt-1">Add your first songs to start listening. They stay on your own computer.</p>
      </div>
      <UploadSongs onAdded={onAdded} />
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={scanning}
          onClick={() => void scan()}
          className="px-4 py-2 rounded-full glass text-xs t-main disabled:opacity-50 flex items-center gap-1.5"
        >
          {scanning ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderSearch className="w-3.5 h-3.5" />}
          {scanning ? "Scanning…" : "I copied songs into the music folder"}
        </button>
        <button type="button" onClick={onAddLink} className="px-4 py-2 rounded-full glass text-xs t-main flex items-center gap-1.5">
          <Link2 className="w-3.5 h-3.5" /> Add from a link
        </button>
      </div>
      {note && (
        <p role="status" className="text-xs text-amber-300">
          {note}
        </p>
      )}
    </main>
  );
}
