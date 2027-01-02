import React, { useId, useState } from "react";
import { ChevronDown } from "lucide-react";

const OPEN_KEY = "dhwani_add_open";

function savedOpen(): string[] {
  try {
    const names = JSON.parse(localStorage.getItem(OPEN_KEY) || "[]");
    return Array.isArray(names) ? names : [];
  } catch {
    return [];
  }
}

interface FoldableProps {
  /** Under this name the device remembers whether it is open */
  name: string;
  title: string;
  /** Seen also while it is closed */
  status: string;
  /** The status is a problem */
  warning?: boolean;
  children: React.ReactNode;
}

/** A part of a page that opens and closes. What is in it goes on working while it is closed. */
export function Foldable({ name, title, status, warning = false, children }: FoldableProps) {
  const [open, setOpen] = useState(() => savedOpen().includes(name));
  const id = useId();
  const toggle = () => {
    const others = savedOpen().filter((n) => n !== name);
    localStorage.setItem(OPEN_KEY, JSON.stringify(open ? others : [...others, name]));
    setOpen(!open);
  };
  return (
    <div>
      <h3>
        <button type="button" aria-expanded={open} aria-controls={id} onClick={toggle} className="w-full min-h-14 px-5 py-3 flex items-center gap-3 text-left">
          <span className="flex-1 min-w-0 sm:flex sm:items-center sm:justify-between sm:gap-3">
            <span className="block text-sm font-semibold t-main">{title}</span>
            <span className={`block text-xs ${warning ? "text-amber-300" : "t-sub"}`}>{status}</span>
          </span>
          <ChevronDown aria-hidden="true" className={`w-4 h-4 t-sub shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
      </h3>
      <div id={id} hidden={!open} className="px-5 pb-5 space-y-3">
        {children}
      </div>
    </div>
  );
}
