import React from "react";
import { Check } from "lucide-react";

export const CHOICE_FIELDS = [
  ["title", "Title"],
  ["movie", "Film"],
  ["music_director", "Composer"],
  ["singer", "Singer"],
  ["language", "Language"],
] as const;

export type ChoiceField = (typeof CHOICE_FIELDS)[number][0];
export type Choices = Record<ChoiceField, string>;
export interface Option {
  value: string;
  sources: string[];
  /** 3 strong, 2 good, 1 unsure, 0 only what the library has now */
  rating: number;
  /** What agrees between Apple's entry and the song: film, singer, length, language */
  facts: string[];
}
export type Options = Record<ChoiceField, Option[]>;

const RATINGS = ["", "Unsure", "Good match", "Strong match"];
const COLOURS = ["t-sub", "text-amber-300", "text-sky-300", "text-emerald-400"];

interface DetailOptionsProps {
  options: Options;
  values: Choices;
  onPick: (field: ChoiceField, value: string) => void;
}

/** What each source says about a song, side by side with its rating. Tap one to use it. */
export function DetailOptions({ options, values, onPick }: DetailOptionsProps) {
  return (
    <div className="space-y-3 text-xs">
      {CHOICE_FIELDS.filter(([field]) => options[field]?.length > 0).map(([field, label]) => (
        <div key={field} role="group" aria-label={label} className="space-y-1.5">
          <span className="t-sub">{label}</span>
          <div className="flex flex-wrap gap-2">
            {options[field].map((o) => {
              const picked = values[field].trim() === o.value;
              return (
                <button
                  key={o.value}
                  type="button"
                  aria-pressed={picked}
                  onClick={() => onPick(field, o.value)}
                  className={`px-3 py-2 rounded-xl glass text-left max-w-full border ${picked ? "border-emerald-400" : "border-white/10"}`}
                >
                  <span className="t-main flex items-center gap-1.5 break-words">
                    {picked && <Check className="w-3 h-3 shrink-0 text-emerald-400" />}
                    {o.value}
                  </span>
                  <span className="block t-sub mt-0.5">
                    {o.sources.join(" + ")}
                    {o.rating > 0 && <span className={COLOURS[o.rating]}> · {RATINGS[o.rating]}</span>}
                    {o.facts.length > 0 && ` (same ${o.facts.join(", ")})`}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
