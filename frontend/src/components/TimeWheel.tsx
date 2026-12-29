import React, { useId, useLayoutEffect, useRef } from "react";

const ITEM = 36;

interface TimeWheelProps {
  label: string;
  /** Numbers offered: 0 to count - 1 */
  count: number;
  value: number;
  onChange: (value: number) => void;
  /** A wheel to slide, where the middle number is chosen. Otherwise a scrolling list to click. */
  wheel: boolean;
}

/** One scrolling column of numbers. */
export function TimeWheel({ label, count, value, onChange, wheel }: TimeWheelProps) {
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  // Where to scroll so the number is in the middle
  const top = (n: number) => (wheel ? n * ITEM : Math.max(0, n * ITEM - 1.5 * ITEM));

  useLayoutEffect(() => {
    if (box.current) box.current.scrollTop = top(value);
    // Only when it opens: afterwards the scrolling decides the number, not the other way round
  }, [wheel]);

  const pick = (n: number, smooth: boolean) => {
    const next = Math.max(0, Math.min(count - 1, n));
    onChange(next);
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    box.current?.scrollTo({ top: top(next), behavior: smooth && !calm ? "smooth" : "auto" });
  };

  return (
    <div className="flex-1 min-w-0">
      <div className="text-xs t-sub text-center mb-1.5">{label}</div>
      <div className="relative">
        {wheel && (
          <div
            className="absolute inset-x-0 rounded-xl border accent-border"
            style={{ top: 2 * ITEM, height: ITEM, background: "var(--surface-hover)" }}
          />
        )}
        <div
          ref={box}
          role="listbox"
          aria-label={label}
          aria-activedescendant={`${id}-${value}`}
          tabIndex={0}
          onKeyDown={(e) => {
            const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
            if (!step) return;
            e.preventDefault();
            pick(value + step, false);
          }}
          onScroll={(e) => {
            if (!wheel) return;
            const n = Math.max(0, Math.min(count - 1, Math.round(e.currentTarget.scrollTop / ITEM)));
            if (n !== value) onChange(n);
          }}
          className={`relative overflow-y-auto overscroll-contain rounded-xl ${wheel ? "no-scrollbar snap-y snap-mandatory" : ""}`}
          style={{ height: (wheel ? 5 : 4) * ITEM, paddingBlock: wheel ? 2 * ITEM : 0, scrollbarWidth: wheel ? "none" : "thin", scrollbarColor: "var(--text-sub) transparent" }}
        >
          {Array.from({ length: count }, (_, n) => (
            <div
              key={n}
              id={`${id}-${n}`}
              role="option"
              aria-selected={n === value}
              onClick={() => pick(n, wheel)}
              style={{ height: ITEM }}
              className={`flex items-center justify-center rounded-lg cursor-pointer select-none tabular-nums snap-center ${
                wheel
                  ? n === value
                    ? "text-xl font-semibold t-main"
                    : "text-lg t-sub"
                  : n === value
                    ? "text-sm font-semibold accent-bg"
                    : "text-sm t-sub row-hover"
              }`}
            >
              {n}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
