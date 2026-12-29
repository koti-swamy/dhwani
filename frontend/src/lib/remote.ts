import { sendJson } from "./api.ts";
import { deviceName, randomId } from "./device.ts";

/** What a page reports about itself. */
export interface DeviceState {
  name: string;
  track_id: number | null;
  playing: boolean;
  position: number;
  /** null when the device can't change it (Apple phones and tablets) */
  volume: number | null;
  /** The browser won't play until the page is touched */
  blocked: boolean;
}

export interface Device extends DeviceState {
  id: string;
  /** When this news arrived here, to work out the position since then */
  heardAt: number;
}

export type RemoteCommand =
  | { action: "play_queue"; track_ids: number[]; index: number; label: string; position: number; playing: boolean }
  | { action: "play" | "pause" | "next" | "previous" | "hand_over" }
  | { action: "seek"; position: number }
  | { action: "volume"; volume: number };

/** New on every page load, so two tabs are two devices. */
export const DEVICE_ID = randomId();

export function positionNow(d: Pick<Device, "playing" | "position" | "heardAt">, now: number, duration: number): number {
  const at = d.position + (d.playing ? Math.max(0, now - d.heardAt) / 1000 : 0);
  return Math.min(at, duration || at);
}

interface Handlers {
  onDevices: (devices: Device[]) => void;
  onCommand: (command: RemoteCommand & { sender: string }) => void;
}

/** Listen for other devices and commands until the returned function is called. */
export function connectDevices({ onDevices, onCommand }: Handlers): () => void {
  let source: EventSource | null = null;
  let retry = 0;
  let closed = false;
  const open = () => {
    source = new EventSource(`/api/devices/events?${new URLSearchParams({ id: DEVICE_ID, name: deviceName() })}`);
    source.onmessage = (e) => {
      const event = JSON.parse(e.data);
      if (event.type === "devices") onDevices(event.devices.map((d: Device) => ({ ...d, heardAt: Date.now() })));
      else if (event.type === "command") onCommand(event.command);
    };
    source.onerror = () => {
      // It reconnects by itself, unless the laptop refused it
      if (closed || source?.readyState !== EventSource.CLOSED) return;
      retry = window.setTimeout(open, 30000);
    };
  };
  open();
  return () => {
    closed = true;
    window.clearTimeout(retry);
    source?.close();
  };
}

export const reportState = (state: DeviceState): Promise<unknown> =>
  sendJson(`/api/devices/${DEVICE_ID}/state`, "POST", state, 5000).catch(() => {});

export const sendCommand = (deviceId: string, command: RemoteCommand): Promise<unknown> =>
  sendJson(`/api/devices/${deviceId}/command`, "POST", { sender: DEVICE_ID, ...command }, 5000);
