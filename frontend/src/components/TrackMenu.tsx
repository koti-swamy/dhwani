import React, { useEffect, useState } from "react";
import { X, type LucideIcon } from "lucide-react";

export interface MenuAction {
  label: string;
  icon: LucideIcon;
  onSelect: () => void;
  /** Ask first, with this question */
  confirm?: string;
}

interface TrackMenuProps {
  title: string;
  subtitle: string;
  actions: MenuAction[];
  onClose: () => void;
}

/** What can be done with one song. A sheet rather than a dropdown, so the scrolling lists can't cut it off. */
export function TrackMenu({ title, subtitle, actions, onClose }: TrackMenuProps) {
  const [asking, setAsking] = useState<MenuAction | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const run = (action: MenuAction) => {
    onClose();
    action.onSelect();
  };

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
      <div
        role="dialog"
        aria-label={`Options for ${title}`}
        onClick={(e) => e.stopPropagation()}
        className="glass-strong rounded-3xl p-4 w-full max-w-sm max-h-full overflow-y-auto space-y-2"
      >
        <div className="flex items-center justify-between gap-2 px-2">
          <div className="min-w-0">
            <h3 className="text-sm font-bold t-main truncate">{title}</h3>
            <p className="text-xs t-sub truncate">{subtitle}</p>
          </div>
          <button type="button" onClick={onClose} title="Close" className="t-sub p-1">
            <X className="w-4 h-4" />
          </button>
        </div>
        {asking ? (
          <div className="px-2 py-2 space-y-3">
            <p className="text-sm t-main">{asking.confirm}</p>
            <div className="flex justify-end gap-2">
              <button type="button" autoFocus onClick={() => setAsking(null)} className="px-4 py-2 rounded-full glass text-xs t-sub">
                Cancel
              </button>
              <button
                type="button"
                onClick={() => run(asking)}
                className="px-4 py-2 rounded-full bg-rose-600 text-white text-xs font-semibold"
              >
                {asking.label}
              </button>
            </div>
          </div>
        ) : (
          actions.map((action) => (
            <button
              key={action.label}
              type="button"
              onClick={() => (action.confirm ? setAsking(action) : run(action))}
              className="w-full flex items-center gap-3 px-3 py-3 rounded-xl row-hover text-sm t-main text-left"
            >
              <action.icon className="w-4 h-4 accent-text shrink-0" />
              {action.label}
            </button>
          ))
        )}
      </div>
    </div>
  );
}
