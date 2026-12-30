export interface UpdateInfo {
  current: string;
  latest: string | null;
  news: string[];
  /** False when Dhwani runs directly on the computer, without Docker */
  docker: boolean;
  /** The setup added what UPDATE_LINK opens */
  link: boolean;
}

export const UPDATE_LINK = "dhwani-update:now";
const DAY = 24 * 3600 * 1000;
const LATER = "dhwani_update_later";
const SKIP = "dhwani_update_skip";
const FROM = "dhwani_updating_from";

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export const wantsNotice = (info: UpdateInfo, store: Store, now = Date.now()): boolean =>
  Boolean(info.latest) && store.getItem(SKIP) !== info.latest && now >= Number(store.getItem(LATER) || 0);

export const remindTomorrow = (store: Store, now = Date.now()): void => store.setItem(LATER, String(now + DAY));
export const skipVersion = (store: Store, version: string): void => store.setItem(SKIP, version);
export const updateStarted = (store: Store, current: string): void => store.setItem(FROM, current);

/** After the reload: true once, if Dhwani has another version than when Update was chosen. */
export function wasUpdated(store: Store, current: string): boolean {
  const from = store.getItem(FROM);
  if (!from || from === current) return false;
  store.removeItem(FROM);
  return true;
}

/** The update can only start on the computer that runs Dhwani. */
export const isThisComputer = (host: string): boolean => ["localhost", "127.0.0.1", "[::1]"].includes(host);

/** What to type when there is no Update button's link, and where. */
export function updateCommand(userAgent: string): { where: string; command: string } {
  if (/Windows/.test(userAgent)) return { where: "PowerShell", command: "irm https://koti-swamy.github.io/dhwani/install.ps1 | iex" };
  if (/Mac/.test(userAgent)) return { where: "Terminal, in the dhwani folder", command: "git pull && docker compose pull && docker compose up -d" };
  return { where: "a terminal, in the dhwani folder", command: "git pull && bash setup.sh" };
}
