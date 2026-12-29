/** A WAV file of silence, 8-bit mono. */
export function silentWav(seconds: number, rate = 8000): ArrayBuffer {
  const samples = seconds * rate;
  const buffer = new ArrayBuffer(44 + samples);
  const view = new DataView(buffer);
  const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + samples, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate, true); // bytes per second
  view.setUint16(32, 1, true);
  view.setUint16(34, 8, true);
  text(36, "data");
  view.setUint32(40, samples, true);
  new Uint8Array(buffer, 44).fill(128); // the middle of the 8-bit range
  return buffer;
}

let player: HTMLAudioElement | null = null;

/**
 * Plays silence next to the music. Between two songs nothing else plays, and a locked phone or tablet may then
 * take the sound away from the app or suspend it before the next song starts.
 */
export function keepAlive(on: boolean): void {
  if (!on) {
    player?.pause();
    return;
  }
  if (!player) {
    // Browsers don't count sounds of a few seconds as music
    player = new Audio(URL.createObjectURL(new Blob([silentWav(30)], { type: "audio/wav" })));
    player.loop = true;
  }
  if (player.paused) player.play().catch(() => {}); // not allowed before the first tap: the next tap tries again
}
