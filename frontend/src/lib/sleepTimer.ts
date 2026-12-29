/** Stop at a time (milliseconds), or when the song that is playing ends. */
export type SleepTimer = { endsAt: number } | "song";
export type SleepCommand = { minutes: number } | "song" | "cancel";

export const FADE_MS = 10000;
const MAX_MINUTES = 12 * 60;

const WORDS: Record<string, number> = {
  a: 1, an: 1, one: 1, two: 2, three: 3, five: 5, ten: 10, fifteen: 15, twenty: 20, "twenty five": 25, thirty: 30,
  forty: 40, "forty five": 45, fifty: 50, sixty: 60, ninety: 90,
};
const AMOUNT = `(\\d+|${Object.keys(WORDS).sort((a, b) => b.length - a.length).join("|")})`;
const START = "(?:stop|pause|sleep|turn off|(?:set |start )?(?:a |the )?(?:sleep )?timer)";
const IN_TIME = new RegExp(
  `^${START}(?: (?:the )?(?:music|songs?|playing))?(?: (?:in|after|for|to|of))? (?:${AMOUNT} (minutes?|mins?|hours?)|(half an hour))$`
);
const AFTER_SONG = new RegExp(`^${START}(?: (?:the )?(?:music|playing))? (?:after|at the end of|when) (?:this|the) (?:song|track)(?: ends| is over)?$`);
const CANCEL = /^(?:(?:cancel|stop|turn off|remove|clear) (?:the |my )?(?:sleep )?timer|(?:sleep )?timer off)$/;

const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();

/** "stop in 30 minutes", "sleep timer 15 minutes", "stop after this song", "cancel sleep timer" */
export function parseSleepCommand(text: string): SleepCommand | null {
  const said = plain(text);
  if (CANCEL.test(said)) return "cancel";
  if (AFTER_SONG.test(said)) return "song";
  const m = said.match(IN_TIME);
  if (!m) return null;
  if (m[3]) return { minutes: 30 };
  const minutes = (WORDS[m[1]] ?? Number(m[1])) * (m[2].startsWith("hour") ? 60 : 1);
  return minutes >= 1 && minutes <= MAX_MINUTES ? { minutes } : null;
}

/** "repeat this song" is true, "repeat off" is false, anything else null */
export function parseRepeatCommand(text: string): boolean | null {
  const said = plain(text);
  if (/^(?:repeat off|(?:turn off|stop|cancel) repeat(?:ing)?|(?:don t|do not|no) repeat)$/.test(said)) return false;
  return /^repeat(?: on| one)?$|^repeat (?:this |the )?(?:song|track)$/.test(said) ? true : null;
}

/** How loud to play, 1 to 0: fades out over the last seconds. */
export function sleepFade(timer: SleepTimer | null, now: number): number {
  if (!timer || timer === "song") return 1;
  return Math.max(0, Math.min(1, (timer.endsAt - now) / FADE_MS));
}

/** 45 is "45 min", 90 is "1 h 30 min" */
export function durationText(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return [h ? `${h} h` : "", m || !h ? `${m} min` : ""].filter(Boolean).join(" ");
}

/** The time used last, or 30 minutes if there is none that can be chosen. */
export function savedMinutes(saved: string | null): number {
  const n = Number(saved);
  return Number.isInteger(n) && n >= 1 && n < 12 * 60 ? n : 30;
}

export function timeLeft(timer: SleepTimer, now: number): string {
  if (timer === "song") return "End of song";
  const s = Math.max(0, Math.ceil((timer.endsAt - now) / 1000));
  return s > 90 ? durationText(Math.ceil(s / 60)) : `${s} s`;
}
