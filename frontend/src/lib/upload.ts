import { spaceHeaders } from "./spaces.ts";

const SONG = /\.(mp3|flac|m4a|ogg|opus|wav)$/i;

export const isSong = (name: string) => SONG.test(name) && !name.startsWith(".");

/** All files in what was dropped, also those in folders. Must be called before the drop event ends. */
export async function droppedFiles(data: DataTransfer): Promise<File[]> {
  const entries = [...data.items].map((item) => item.webkitGetAsEntry?.()).filter((e): e is FileSystemEntry => Boolean(e));
  if (!entries.length) return [...data.files];
  const files: File[] = [];
  const walk = async (entry: FileSystemEntry): Promise<void> => {
    if (entry.isFile) {
      files.push(await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject)));
      return;
    }
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    for (;;) {
      // A browser gives a folder in parts of about 100
      const part = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
      if (!part.length) return;
      for (const inside of part) await walk(inside);
    }
  };
  for (const entry of entries) await walk(entry);
  return files;
}

/** Send one song to the laptop. */
export async function uploadSong(file: File): Promise<void> {
  const resp = await fetch(`/api/songs?name=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { ...spaceHeaders(), "Content-Type": "application/octet-stream" },
    body: file,
  });
  if (resp.ok) return;
  const detail = (await resp.json().catch(() => null))?.detail;
  throw new Error(typeof detail === "string" ? detail : `HTTP ${resp.status}`);
}
