import type { Choices, ChoiceField } from "../components/DetailOptions";

const FIELDS: ChoiceField[] = ["title", "movie", "music_director", "singer", "language"];

/** What the library has now, so every song starts out unchanged. */
export const currentChoices = (song: Choices): Choices =>
  Object.fromEntries(FIELDS.map((f) => [f, song[f] || ""])) as Choices;

/** Only the details the user picked something else for. */
export function changedChoices(song: Choices, picked: Choices): Partial<Choices> {
  return Object.fromEntries(FIELDS.filter((f) => picked[f].trim() !== (song[f] || "").trim()).map((f) => [f, picked[f]]));
}
