export type TourView = "stage" | "realms" | "playlists" | "offline" | "add";
export interface TourStep {
  /** The `data-tour` mark of what is shown; without one the card stands in the middle */
  target?: string;
  /** The page it is on */
  view: TourView;
  title: string;
  text: string;
}
export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

const STEPS: TourStep[] = [
  { view: "stage", title: "Welcome to Dhwani", text: "Your own music, played from your own computer. Here is a quick look around. It takes about a minute." },
  { target: "search", view: "stage", title: "Find any song", text: "Search by song, film, singer or composer. Spelling mistakes are fine." },
  { target: "mic", view: "stage", title: "Or just ask", text: "Tap the microphone and say what you want to hear. “Hey Dhwani” works too." },
  { target: "player", view: "stage", title: "The player", text: "Play, skip, repeat, or set a sleep timer. Songs with lyrics show them as they are sung." },
  { target: "next", view: "stage", title: "Choose what comes next", text: "Hold a song and drag it up or down. The ⋮ menu has more, such as Play next." },
  { target: "profile", view: "stage", title: "A space for everyone", text: "Each person at home can have their own songs, likes and playlists. Tap your picture to switch or to make a new one." },
  { target: "nav-realms", view: "realms", title: "Realms", text: "Browse your songs by category, artist, mood or language." },
  { target: "nav-playlists", view: "playlists", title: "Playlists", text: "Save the songs that are playing as a playlist, and drag them into the order you like." },
  { target: "nav-offline", view: "offline", title: "Listen anywhere", text: "Keep songs on this device, to play them when your computer is off or you are away." },
  { target: "add", view: "add", title: "Add songs", text: "From a link, this device or a list. Further down, Dhwani can find missing details and lyrics for you." },
];

/** The steps whose targets can be shown now. */
export const tourSteps = (missing: string[]) => STEPS.filter((s) => !s.target || !missing.includes(s.target));

const SEEN_KEY = "dhwani_tour_done";
export const tourSeen = (storage: Pick<Storage, "getItem">) => storage.getItem(SEEN_KEY) === "1";
export const markTourSeen = (storage: Pick<Storage, "setItem">) => storage.setItem(SEEN_KEY, "1");

const MARGIN = 12;
const GAP = 14;

/** Where the card goes: below what it explains, else above it, else over its lower part. Always on the screen. */
export function placeCard(hole: Box | null, card: { width: number; height: number }, screen: { width: number; height: number }) {
  const inside = (at: number, size: number, whole: number) => Math.max(MARGIN, Math.min(at, whole - size - MARGIN));
  if (!hole) return { left: inside((screen.width - card.width) / 2, card.width, screen.width), top: inside((screen.height - card.height) / 2, card.height, screen.height) };
  const below = hole.top + hole.height + GAP;
  const above = hole.top - GAP - card.height;
  const top = below + card.height + MARGIN <= screen.height ? below : above >= MARGIN ? above : screen.height;
  return { left: inside(hole.left + (hole.width - card.width) / 2, card.width, screen.width), top: inside(top, card.height, screen.height) };
}
