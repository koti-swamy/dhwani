/**
 * "Hey Dhwani" listening while music plays.
 *
 * One microphone stream stays open for as long as the switch is on. Reopening it for every
 * sentence, or asking for echo cancellation, may make phones switch to call audio and stutter.
 */
import { isAppleMobile } from "./device.ts";

interface Options {
  /** How far above the usual level (the music) speech must rise. */
  ratio?: number;
  /** Quieter than this is never speech. */
  minLevel?: number;
  silenceMs?: number;
  maxMs?: number;
}

/** Finds utterances by loudness, measured against whatever is already playing. */
export class UtteranceDetector {
  private levels: { t: number; v: number }[] = [];
  private startedAt = 0;
  private loudAt = 0;
  private loudFrames = 0;
  private readonly o: Required<Options>;

  constructor(options: Options = {}) {
    this.o = { ratio: 1.6, minLevel: 0.02, silenceMs: 900, maxMs: 6000, ...options };
  }

  /** Feed one loudness reading; returns "start" or "end" when an utterance begins or finishes. */
  push(level: number, now: number): "start" | "end" | null {
    this.levels.push({ t: now, v: level });
    while (this.levels.length && now - this.levels[0].t > 4000) this.levels.shift();
    const sorted = this.levels.map((x) => x.v).sort((a, b) => a - b);
    // The median follows the song; a short sentence hardly moves it
    const usual = sorted[Math.floor(sorted.length / 2)];
    // Until there is something to compare with, assume it is only the song starting
    const ready = now - this.levels[0].t >= 1000;
    const loud = ready && level >= Math.max(this.o.minLevel, usual * this.o.ratio);
    if (loud) this.loudAt = now;

    if (!this.startedAt) {
      this.loudFrames = loud ? this.loudFrames + 1 : 0;
      if (this.loudFrames < 3) return null; // a single drum hit is not speech
      this.startedAt = now;
      return "start";
    }
    if (now - this.loudAt >= this.o.silenceMs || now - this.startedAt >= this.o.maxMs) {
      this.startedAt = 0;
      this.loudFrames = 0;
      return "end";
    }
    return null;
  }
}

/** Apple devices give a very quiet sound without echo cancellation, so speech would stay below the usual minLevel. */
export const QUIET_MIC = { minLevel: 0.004 };

/** Makes quiet speech as loud as usual, so that it is recognised. */
export function louder(chunks: Float32Array[]): Float32Array[] {
  let peak = 0;
  for (const c of chunks) for (let i = 0; i < c.length; i++) peak = Math.max(peak, Math.abs(c[i]));
  const gain = Math.min(30, 0.5 / (peak || 1));
  return gain > 1 ? chunks.map((c) => c.map((v) => v * gain)) : chunks;
}

/** Mono 16-bit WAV, reduced to roughly 16 kHz (what Whisper uses). */
export function encodeWav(chunks: Float32Array[], sampleRate: number): ArrayBuffer {
  const step = Math.max(1, Math.floor(sampleRate / 16000));
  const rate = Math.round(sampleRate / step);
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const all = new Float32Array(total);
  let at = 0;
  for (const c of chunks) {
    all.set(c, at);
    at += c.length;
  }
  const count = Math.floor(total / step);
  const view = new DataView(new ArrayBuffer(44 + count * 2));
  const text = (pos: number, s: string) => [...s].forEach((ch, i) => view.setUint8(pos + i, ch.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + count * 2, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    let sum = 0;
    for (let j = 0; j < step; j++) sum += all[i * step + j];
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sum / step)) * 32767, true);
  }
  return view.buffer as ArrayBuffer;
}

const WORKLET = `registerProcessor("dhwani-capture", class extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.buf[this.n++] = ch[i];
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice()); this.n = 0; }
    }
    return true;
  }
});`;

export interface HandsFree {
  stop: () => void;
  /** Name of the microphone in use, and whether Bluetooth audio is connected */
  mic: string;
  bluetooth: boolean;
  /** True if connecting or disconnecting a device means another microphone should be used now */
  shouldSwitch: () => Promise<boolean>;
}

// Windows calls a Bluetooth microphone "Headset (name of the earphones)"
const BLUETOOTH = /bluetooth|hands-?free|airpods|buds|headset \(/i;
const OWN = /speakerphone|built-?in|internal|microphone array|(iphone|ipad).*mic/i;
const NOT_A_MIC = /earpiece|stereo mix|virtual|cable/i;

/**
 * With Bluetooth connected, the device's own microphone: opening the Bluetooth one makes phones play
 * music as call audio, which stutters. Names are empty until the microphone has been allowed once.
 */
export function chooseMic(devices: Pick<MediaDeviceInfo, "kind" | "label" | "deviceId">[]): { bluetooth: boolean; own: string | null } {
  const mics = devices.filter((d) => d.kind === "audioinput");
  const wired = mics.filter(
    (d) => d.label && d.deviceId && !["default", "communications"].includes(d.deviceId) && !BLUETOOTH.test(d.label) && !NOT_A_MIC.test(d.label)
  );
  const isApple = mics.some((d) => /(iphone|ipad).*mic/i.test(d.label));
  // Computers name theirs in many ways, so there any microphone that isn't Bluetooth will do
  const own = wired.find((d) => OWN.test(d.label)) ?? (isApple ? undefined : wired.find((d) => !/^default$/i.test(d.label)));
  // Apple names a Bluetooth microphone after the earphones, whatever they are called
  const appleOther = isApple && mics.some((d) => d.label && !OWN.test(d.label));
  const bluetooth = appleOther || devices.some((d) => BLUETOOTH.test(d.label));
  return { bluetooth, own: bluetooth ? own?.deviceId ?? null : null };
}

// Apple tablets hide the names again whenever the microphone is closed: go by what was seen last
let lastChoice: ReturnType<typeof chooseMic> = { bluetooth: false, own: null };
async function findMic() {
  const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
  if (devices.some((d) => d.kind === "audioinput" && d.label)) lastChoice = chooseMic(devices);
  return lastChoice;
}

async function openMic(own: string | null): Promise<MediaStream> {
  const audio = { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 };
  if (own) {
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: { ...audio, deviceId: { exact: own } } });
    } catch (err) {
      if ((err as Error)?.name === "NotAllowedError") throw err;
      console.info("[Dhwani hands-free] own microphone refused", err);
    }
  }
  return navigator.mediaDevices.getUserMedia({ audio });
}

/** Opens the microphone once and reports each utterance as a WAV until stop() is called. */
export async function startHandsFree(handlers: {
  /** True while the app itself is speaking: that audio is thrown away. */
  ignore: () => boolean;
  /** Awaited, so only one utterance is checked at a time. */
  onUtterance: (wav: Blob) => Promise<void>;
  /** The microphone was taken away (unplugged, a phone call, permission removed). */
  onLost: () => void;
}): Promise<HandsFree> {
  const choice = await findMic();
  const stream = await openMic(choice.own);
  let ctx: AudioContext | null = null;
  const release = () => {
    stream.getTracks().forEach((t) => t.stop());
    void ctx?.close().catch(() => {});
    ctx = null;
  };
  try {
    // Smooth playback matters more than a quick reaction: the default leaves a busy phone too little spare time
    ctx = new AudioContext({ latencyHint: "playback" });
    const url = URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" }));
    try {
      await ctx.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const node = new AudioWorkletNode(ctx, "dhwani-capture", { numberOfOutputs: 0 });
    const apple = isAppleMobile(navigator.userAgent, navigator.maxTouchPoints);
    const detector = new UtteranceDetector(apple ? QUIET_MIC : {});
    const rate = ctx.sampleRate;
    const preRoll = Math.ceil((rate * 0.8) / 2048); // keep the "Hey" said before speech is noticed
    let recent: Float32Array[] = [];
    let current: Float32Array[] | null = null;
    let samples = 0;
    let busy = false;
    let spoiled = false;
    let stopped = false;
    let heardAt = Date.now();

    node.port.onmessage = (ev: MessageEvent<Float32Array>) => {
      if (stopped) return;
      const frame = ev.data;
      samples += frame.length;
      let sum = 0;
      for (let i = 0; i < frame.length; i++) sum += frame[i] * frame[i];
      if (sum > 0 || !apple) heardAt = Date.now(); // a call or Siri leaves complete silence
      const event = detector.push(Math.sqrt(sum / frame.length), (samples / rate) * 1000);
      if (handlers.ignore()) {
        spoiled = true;
        recent = [];
      }
      if (event === "start") {
        current = [...recent];
        spoiled = handlers.ignore();
      }
      if (current) current.push(frame);
      recent.push(frame);
      if (recent.length > preRoll) recent.shift();
      if (event === "end" && current) {
        const done = current;
        current = null;
        if (spoiled || busy) return;
        busy = true;
        handlers
          .onUtterance(new Blob([encodeWav(apple ? louder(done) : done, rate)], { type: "audio/wav" }))
          .catch((err) => console.info("[Dhwani hands-free]", err))
          .finally(() => {
            busy = false;
          });
      }
    };
    ctx.createMediaStreamSource(stream).connect(node);
    // Some browsers keep audio asleep until the page is touched. Holding the mic then would hear nothing.
    await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, 1500))]);
    if (ctx.state !== "running") throw new Error("audio is asleep until the page is touched");
    // Siri, a call or another app can put the sound to sleep without ending it
    const watch = setInterval(() => {
      const silent = Date.now() - heardAt;
      if (silent > 10000 && !document.hidden) {
        stop();
        handlers.onLost();
      } else if (silent > 4000) void ctx?.resume().catch(() => {});
    }, 3000);
    const stop = () => {
      if (stopped) return;
      stopped = true;
      clearInterval(watch);
      node.port.onmessage = null;
      release();
    };
    stream.getAudioTracks()[0]?.addEventListener("ended", () => {
      if (stopped) return;
      stop();
      handlers.onLost();
    });
    const mic = stream.getAudioTracks()[0]?.label ?? "";
    // Names may only be known now that the microphone is open
    const bluetooth = (await findMic()).bluetooth;
    return { stop, mic, bluetooth, shouldSwitch: async () => (await findMic()).own !== choice.own };
  } catch (err) {
    release();
    throw err;
  }
}
