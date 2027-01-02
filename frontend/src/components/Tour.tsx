import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { placeCard, tourSteps, type Box, type TourView } from "../lib/tour";

interface TourProps {
  /** Marks of what can't be shown now */
  missing: string[];
  onView: (view: TourView) => void;
  onClose: () => void;
}

const AROUND = 6;

/** The tabs exist twice, for wide and for narrow screens: only one of them is shown. */
const find = (target?: string) =>
  target ? [...document.querySelectorAll<HTMLElement>(`[data-tour="${target}"]`)].find((el) => el.getClientRects().length > 0) : undefined;

/** Shows the app part by part: everything but one part is dark, and a card says what it is for. */
export function Tour({ missing, onView, onClose }: TourProps) {
  const [steps] = useState(() => tourSteps(missing));
  const [at, setAt] = useState(0);
  const [hole, setHole] = useState<Box | null>(null);
  const [spot, setSpot] = useState<{ left: number; top: number } | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const step = steps[at];
  const last = at === steps.length - 1;

  const go = (to: number) => {
    if (to < 0) return;
    if (to >= steps.length) onClose();
    else setAt(to);
  };
  const goRef = useRef(go);
  goRef.current = go;
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const viewRef = useRef(onView);
  viewRef.current = onView;

  // Only the card can be used, and it has the focus
  useEffect(() => {
    const app = document.getElementById("root");
    const before = document.activeElement as HTMLElement | null;
    const scrolled = window.scrollY;
    if (app) app.inert = true;
    const onKey = (e: KeyboardEvent) => {
      e.stopPropagation(); // the arrows would change songs
      if (e.key === "Escape") closeRef.current();
      else if (e.key === "ArrowRight") goRef.current(atRef.current + 1);
      else if (e.key === "ArrowLeft") goRef.current(atRef.current - 1);
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (app) app.inert = false;
      before?.focus({ preventScroll: true });
      requestAnimationFrame(() => window.scrollTo({ top: scrolled })); // once the page it began on is back
    };
  }, []);
  const atRef = useRef(at);
  atRef.current = at;

  useLayoutEffect(() => viewRef.current(step.view), [step]);
  // At the start, and when the button that had the focus is gone
  useEffect(() => {
    if (!cardRef.current?.contains(document.activeElement)) nextRef.current?.focus({ preventScroll: true });
  }, [step]);

  useEffect(() => {
    const measure = () => {
      const box = find(step.target)?.getBoundingClientRect();
      const { clientWidth: width, clientHeight: height } = document.documentElement;
      let next: Box | null = null;
      if (box) {
        const left = Math.max(2, box.left - AROUND);
        const top = Math.max(2, box.top - AROUND);
        next = { left, top, width: Math.min(width - 2, box.right + AROUND) - left, height: Math.min(height - 2, box.bottom + AROUND) - top };
        if (next.width <= 0 || next.height <= 0) next = null; // scrolled away
      }
      setHole(next);
      const card = cardRef.current;
      if (card) setSpot(placeCard(next, { width: card.offsetWidth, height: card.offsetHeight }, { width, height }));
    };
    const target = find(step.target);
    if (!target || target.closest(".app-header, [data-dock]")) window.scrollTo({ top: 0 });
    else target.scrollIntoView({ block: target.offsetHeight > window.innerHeight / 2 ? "start" : "center" });
    measure();
    const resized = new ResizeObserver(measure); // parts of a page appear once they are loaded
    resized.observe(document.body);
    if (target) resized.observe(target);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      resized.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [step]);

  const button = "min-h-9 px-4 py-1.5 rounded-full text-xs font-semibold";
  return createPortal(
    <div className="fixed inset-0 z-[60]">
      <div
        aria-hidden="true"
        className={`fixed rounded-3xl motion-safe:transition-all motion-safe:duration-200 ${hole ? "border-2" : ""}`}
        style={{ ...(hole ?? { left: "50%", top: "50%", width: 0, height: 0 }), borderColor: "var(--accent)", boxShadow: "0 0 0 200vmax rgba(0,0,0,0.72)" }}
      />
      <div
        ref={cardRef}
        role="dialog"
        aria-modal="true"
        aria-label="Tour of Dhwani"
        className="fixed w-[min(22rem,calc(100vw-1.5rem))] glass-strong accent-border rounded-3xl p-5 space-y-4 shadow-2xl"
        style={spot ?? { left: 12, top: 12, opacity: 0 }}
      >
        <div aria-live="polite" aria-atomic="true">
          <h2 className="text-base font-bold t-main">{step.title}</h2>
          <p className="text-sm t-sub mt-1">{step.text}</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="flex-1 text-xs t-sub tabular-nums">
            {at + 1} of {steps.length}
          </span>
          {!last && (
            <button type="button" onClick={onClose} className={`${button} t-sub`}>
              Skip
            </button>
          )}
          {at > 0 && (
            <button type="button" onClick={() => go(at - 1)} className={`${button} glass t-main`}>
              Back
            </button>
          )}
          <button ref={nextRef} type="button" onClick={() => go(at + 1)} className={`${button} accent-bg`}>
            {last ? "Done" : "Next"}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
