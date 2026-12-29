/** Random id that also works over plain http, where crypto.randomUUID is missing. */
export function randomId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Apple phones and tablets. The names below are what browsers send, so they have to stay. */
const isAppleTablet = (userAgent: string, touchPoints: number): boolean =>
  /iPad/.test(userAgent) || (/Macintosh/.test(userAgent) && touchPoints > 1); // these tablets claim to be Macs

export const isAppleMobile = (userAgent: string, touchPoints = 0): boolean =>
  /iPhone/.test(userAgent) || isAppleTablet(userAgent, touchPoints);

export function guessDeviceName(userAgent: string, touchPoints = 0): string {
  if (isAppleTablet(userAgent, touchPoints)) return "Tablet";
  if (/iPhone/.test(userAgent)) return "Phone";
  if (/Android/.test(userAgent)) return /Mobile/.test(userAgent) ? "Phone" : "Tablet";
  // Android tablets often ask for the desktop site, which hides "Android" but not the touch screen
  if (/X11; Linux/.test(userAgent) && touchPoints > 1) return "Tablet";
  return "Laptop";
}

export const deviceName = (): string =>
  localStorage.getItem("dhwani_device_name") || guessDeviceName(navigator.userAgent, navigator.maxTouchPoints);

export function renameDevice(name: string): string {
  const clean = name.trim().slice(0, 32);
  if (clean) localStorage.setItem("dhwani_device_name", clean);
  else localStorage.removeItem("dhwani_device_name");
  return deviceName();
}
