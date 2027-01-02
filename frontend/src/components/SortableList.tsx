import React, { useCallback, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { Hand } from "lucide-react";

const HOLD_MS = 300;
const SETTLE_MS = 180;
/** How near the edge of the list the finger must be for it to scroll */
const EDGE = 56;
/** How much wider a lifted song may get on each side. More would be cut off by the box around the list */
const GROW = 4;
const MOVED_KEY = "dhwani_moved_song";

let hasMoved = localStorage.getItem(MOVED_KEY) === "1";
const hints = new Set<() => void>();
function noteMoved() {
  if (hasMoved) return;
  hasMoved = true;
  localStorage.setItem(MOVED_KEY, "1");
  hints.forEach((tell) => tell());
}

/** Says how to move songs, until one was moved on this device. */
export function MoveHint() {
  const known = useSyncExternalStore((tell) => (hints.add(tell), () => void hints.delete(tell)), () => hasMoved);
  if (known) return null;
  return (
    <p className="text-xs t-sub flex items-center gap-1.5">
      <Hand className="w-3.5 h-3.5 shrink-0" /> Hold a song to move it
    </p>
  );
}

const lessMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** What scrolls when the list is longer than its box: the box, or else the page. */
function scrollerOf(list: HTMLElement): HTMLElement {
  for (let el: HTMLElement | null = list; el && el !== document.body; el = el.parentElement) {
    if (el.scrollHeight > el.clientHeight && /auto|scroll/.test(getComputedStyle(el).overflowY)) return el;
  }
  return document.scrollingElement as HTMLElement;
}

/** The part of the scroller that can be seen, without the header and the tabs over the page. */
function visiblePart(scroller: HTMLElement): { top: number; bottom: number } {
  const header = document.querySelector(".app-header")?.getBoundingClientRect().bottom ?? 0;
  const dock = document.querySelector("[data-dock]")?.getBoundingClientRect();
  const page = { top: Math.max(0, header), bottom: dock?.height ? dock.top : window.innerHeight };
  if (scroller === document.scrollingElement) return page;
  const box = scroller.getBoundingClientRect();
  return { top: Math.max(page.top, box.top), bottom: Math.min(page.bottom, box.bottom) };
}

interface SortableListProps {
  items: { id: number; row: React.ReactNode }[];
  /** The song was let go in the place of `targetId` */
  onMove: (id: number, targetId: number) => void;
  disabled?: boolean;
  className?: string;
}

/** A list whose rows can be moved: hold one (or drag it with the mouse) and the others make room. */
export function SortableList({ items, onMove, disabled = false, className = "" }: SortableListProps) {
  const listRef = useRef<HTMLUListElement | null>(null);
  const onMoveRef = useRef(onMove);
  onMoveRef.current = onMove;
  /** Ends what is going on now: puts the row back, or if it was let go already, finishes the move. `now` redraws at once */
  const cancelRef = useRef<((now?: boolean) => void) | null>(null);
  const liftedRef = useRef(false);
  /** The click that follows a move is not a press */
  const skipClickRef = useRef(false);

  // Only a touchmove that isn't passive can keep the page still
  const ref = useCallback((list: HTMLUListElement | null) => {
    listRef.current = list;
    list?.addEventListener("touchmove", (e) => liftedRef.current && e.cancelable && e.preventDefault(), { passive: false });
  }, []);

  useEffect(() => () => cancelRef.current?.(), []);
  // Another song started, or a song was added or removed: the places noted at the start are no longer right
  const order = items.map((i) => i.id).join();
  useLayoutEffect(() => () => cancelRef.current?.(), [order, disabled]);

  const onPointerDown = (e: React.PointerEvent<HTMLUListElement>) => {
    if (!e.isPrimary) return;
    cancelRef.current?.(true);
    skipClickRef.current = false;
    const list = listRef.current;
    const row = (e.target as Element).closest<HTMLElement>("[data-song]");
    if (disabled || e.button !== 0 || !list || !row || items.length < 2) return;

    const rows = [...list.children] as HTMLElement[];
    const from = rows.indexOf(row);
    const pointer = e.pointerId;
    const touch = e.pointerType !== "mouse";
    const [startX, startY] = [e.clientX, e.clientY];
    let y = startY;
    let to = from;
    let tops: number[] = [];
    let scroller = list as HTMLElement;
    let scrolledFrom = 0;
    let screenTop = 0;
    let scale = 1;
    let frame = 0;
    let drawnAt = 0;
    let holding = 0;
    let settling = 0;

    const draw = () => {
      const first = tops[0] - tops[from];
      const last = tops[tops.length - 1] - tops[from];
      const scrolled = scroller.scrollTop - scrolledFrom;
      // The song stays where all of it can be seen, also when the finger leaves the list
      const seen = visiblePart(scroller);
      const highest = seen.top + GROW - screenTop;
      const lowest = Math.max(highest, seen.bottom - GROW - row.offsetHeight - screenTop);
      const moved = Math.min(lowest, Math.max(highest, y - startY));
      const by = Math.min(last, Math.max(first, moved + scrolled));
      row.style.transform = `translateY(${by}px) scale(${scale})`;
      const at = tops[from] + by;
      to = tops.reduce((best, top, i) => (Math.abs(top - at) < Math.abs(tops[best] - at) ? i : best), from);
      const room = from + 1 < tops.length ? tops[from + 1] - tops[from] : tops[from] - tops[from - 1];
      rows.forEach((other, i) => {
        if (other === row) return;
        const shift = i > from && i <= to ? -room : i < from && i >= to ? room : 0;
        other.style.transform = shift ? `translateY(${shift}px)` : "";
      });
    };

    const follow = (time: number) => {
      const passed = Math.min(50, time - (drawnAt || time)); // in ms: fast screens don't scroll faster
      drawnAt = time;
      const { top, bottom } = visiblePart(scroller);
      const speed = y < top + EDGE ? (y - top - EDGE) / 5 : y > bottom - EDGE ? (y - bottom + EDGE) / 5 : 0;
      if (speed) {
        const before = scroller.scrollTop;
        scroller.scrollTop += (Math.max(-14, Math.min(14, speed)) * passed) / 16;
        if (scroller.scrollTop !== before) draw();
      }
      frame = requestAnimationFrame(follow);
    };

    const lift = () => {
      liftedRef.current = true;
      skipClickRef.current = true;
      tops = rows.map((r) => r.offsetTop);
      scroller = scrollerOf(list);
      scrolledFrom = scroller.scrollTop;
      screenTop = row.getBoundingClientRect().top;
      scale = Math.min(1.02, 1 + (2 * GROW) / row.offsetWidth);
      list.classList.add("songs-moving");
      row.classList.add("song-lifted");
      if (touch) navigator.vibrate?.(15);
      draw();
      frame = requestAnimationFrame(follow);
    };

    const stopFollowing = () => {
      window.clearTimeout(holding);
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", drop);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", onKey, true);
    };
    const clear = () => {
      stopFollowing();
      window.clearTimeout(settling);
      cancelRef.current = null;
      liftedRef.current = false;
      list.classList.remove("songs-moving");
      row.classList.remove("song-lifted");
      rows.forEach((r) => (r.style.transform = ""));
    };
    const cancel = (ev?: Event) => {
      if (ev instanceof PointerEvent && ev.pointerId !== pointer) return;
      clear();
    };

    const move = (ev: PointerEvent) => {
      if (ev.pointerId !== pointer) return;
      y = ev.clientY;
      if (liftedRef.current) return draw();
      const moved = Math.hypot(ev.clientX - startX, ev.clientY - startY);
      if (touch) {
        if (moved > 8) cancel(); // a swipe: the page scrolls
      } else if (moved > 6) lift();
    };
    const drop = (ev: PointerEvent) => {
      if (ev.pointerId !== pointer) return;
      if (!liftedRef.current) return cancel();
      stopFollowing();
      // It glides into the gap first, and then the list really changes
      row.classList.add("song-settling");
      row.style.transform = `translateY(${tops[to] - tops[from]}px)`;
      const finish = (now?: boolean) => {
        row.classList.remove("song-settling");
        const [id, targetId] = [Number(row.dataset.song), Number(rows[to].dataset.song)];
        clear();
        if (id === targetId) return;
        if (now) flushSync(() => onMoveRef.current(id, targetId));
        else onMoveRef.current(id, targetId);
        noteMoved();
      };
      cancelRef.current = finish;
      settling = window.setTimeout(() => finish(true), lessMotion() ? 0 : SETTLE_MS);
    };
    const onKey = (ev: KeyboardEvent) => {
      if (!liftedRef.current) return;
      ev.stopPropagation();
      ev.preventDefault();
      if (ev.key === "Escape") cancel();
    };

    cancelRef.current = clear;
    if (touch) holding = window.setTimeout(lift, HOLD_MS);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", drop);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("keydown", onKey, true);
  };

  return (
    <ul
      ref={ref}
      onPointerDown={onPointerDown}
      onClickCapture={(e) => {
        if (skipClickRef.current && e.detail > 0) {
          e.stopPropagation();
          e.preventDefault();
        }
        skipClickRef.current = false;
      }}
      onDragStart={(e) => e.preventDefault()}
      onContextMenu={(e) => {
        if (liftedRef.current) e.preventDefault();
      }}
      className={`relative ${disabled ? "" : "songs-sortable"} ${className}`}
    >
      {items.map(({ id, row }) => (
        <li key={id} data-song={id}>
          {row}
        </li>
      ))}
    </ul>
  );
}
