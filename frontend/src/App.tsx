import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  AudioLines,
  Check,
  Clock,
  Disc3,
  Download,
  Ear,
  EarOff,
  Edit3,
  EllipsisVertical,
  HardDrive,
  Heart,
  LayoutGrid,
  ListEnd,
  ListMusic,
  ListStart,
  ListX,
  Mic,
  Mic2,
  MonitorSpeaker,
  Pause,
  Play,
  Plus,
  Repeat1,
  RotateCcw,
  Search,
  Shuffle,
  SkipBack,
  SkipForward,
  Sparkles,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { composerOf, creditsOf, singerOf } from "./lib/credits";
import { deviceName, guessDeviceName, isAppleMobile, renameDevice } from "./lib/device";
import {
  DEVICE_ID, connectDevices, reportState, sendCommand, type Device, type DeviceState, type RemoteCommand,
} from "./lib/remote";
import { buildMixes } from "./lib/mixes";
import { setClock, setPosition } from "./lib/position";
import { evenFactor } from "./lib/volume";
import { THEMES, applyThemeToDom, themeForHour, type TimeThemeId } from "./themes";
import type { AIPlaylistResult, BrowseData, Playlist, Track } from "./types";
import { AddSongsView } from "./components/AddSongs";
import { PhoneSetup } from "./components/PhoneSetup";
import { UpdateNotice } from "./components/UpdateNotice";
import { Welcome } from "./components/Welcome";
import { AddToPlaylistDialog, PlaylistsView } from "./components/Playlists";
import { DevicePicker, RemotePanel } from "./components/DevicePicker";
import { DetailOptions, type Options } from "./components/DetailOptions";
import { LyricsPanel } from "./components/LyricsPanel";
import { hasNewLyrics } from "./lib/lyrics";
import { fmtTime, SeekBar } from "./components/SeekBar";
import { SleepTimerButton } from "./components/SleepTimerButton";
import { FloatingPlayer } from "./components/FloatingPlayer";
import { MoveHint, SortableList } from "./components/SortableList";
import { Tour } from "./components/Tour";
import { markTourSeen, tourSeen } from "./lib/tour";
import { TrackMenu, type MenuAction } from "./components/TrackMenu";
import { ScopeSwitch, SpaceAvatar, SpacePicker } from "./components/SpacePicker";
import { AddAway, WaitingSongs } from "./components/WaitingSongs";
import { AppUpdate, AppWelcome, ShareDhwani, TakeSongs, ThisPhone } from "./components/PhoneApp";
import { inApp, isAlone, onAppMessage } from "./lib/phoneApp";
import { deviceTracks, dropSong, renameQueue, sendSongs } from "./lib/deviceSongs";
import { SPACE_PROBLEM, SpaceProblem, fetchLibraryJson, sendJson } from "./lib/api";
import { anyWaiting, applyEvents, claimOldEvents, flushOutbox, pendingEvents, recordEvent } from "./lib/outbox";
import {
  countGroups, currentSpace, inSpace, leaveSpace, saveScope, savedScope, showSpace, spaceChosen, spaceHeaders, spaceNames, type Scope, type Space,
} from "./lib/spaces";
import { addToQueue, moveInQueue, moveTo, playNext, removeFromQueue, stepQueue, type QueuePosition } from "./lib/queue";
import { parseRepeatCommand, parseSleepCommand, sleepFade, timeLeft, type SleepCommand, type SleepTimer } from "./lib/sleepTimer";
import { startHandsFree, type HandsFree } from "./lib/handsFree";
import { keepAlive } from "./lib/keepAlive";
import {
  cacheTrack,
  clearAudioCache,
  dropDeleted,
  estimateStorage,
  getCachedUrls,
  getPlaybackUrl,
  hasCopy,
  removeCachedTrack,
  prepareSong,
  type PreparedSong,
  askLaptop,
  isStorageProtected,
  missingSpace,
  protectStorage,
  updateSaved,
} from "./lib/offline";
import {
  SEARCH_SCOPES,
  searchTracksWithFuse,
  type FuzzyMatchResult,
  type SearchScope,
} from "./lib/fuzzySearch";

type ViewId = "stage" | "realms" | "playlists" | "offline" | "add";
interface Guess {
  heard: string;
  extras: string;
  options: string[];
  /** A film that was asked for but isn't in the library */
  missing?: string;
}
type FilterGroup = "category" | "artist" | "mood" | "language";

const SCENE_CARDS = [
  { key: "journey", label: "Journey", sub: "Scenic · Drive", prompt: "Play songs of Journey", cover: "/api/covers/scene/journey.jpg" },
  { key: "gym", label: "Gym / Mass", sub: "Heavy · Energy", prompt: "Play high energy gym and mass songs", cover: "/api/covers/scene/gym.jpg" },
  { key: "chill", label: "Late Night", sub: "Calm · Melodies", prompt: "Play calm late night melody songs", cover: "/api/covers/scene/chill.jpg" },
  { key: "devotional", label: "Devotional", sub: "Morning · Peace", prompt: "Play morning devotional and classic songs", cover: "/api/covers/scene/devotional.jpg" },
];

const NAV_ITEMS: [ViewId, string, typeof Disc3][] = [
  ["stage", "Stage", Disc3],
  ["realms", "Realms", LayoutGrid],
  ["playlists", "Playlists", ListMusic],
  ["offline", "Offline", HardDrive],
  ["add", "Add", Plus],
];

// Apple phones and tablets ignore the volume a web page asks for
const canSetVolume = !isAppleMobile(navigator.userAgent, navigator.maxTouchPoints);

function fmtSize(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
  return `${(bytes / 1024 ** 2).toFixed(0)} MB`;
}

function uniqueShuffle(ids: number[], avoidFirst?: number): number[] {
  const arr = Array.from(new Set(ids));
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  if (avoidFirst !== undefined && arr.length > 1 && arr[0] === avoidFirst) {
    const swapIdx = 1 + Math.floor(Math.random() * (arr.length - 1));
    [arr[0], arr[swapIdx]] = [arr[swapIdx], arr[0]];
  }
  return arr;
}

// Wake-word detection. "Hey" is required, so ordinary talk about Dhoni (often heard as "Dhwani")
// doesn't wake the assistant. Keep in step with WAKE_RE in backend/voice_resolver.py.
const NAME = "(?:dhwani|dhvani|dvani|dwani)";
const GAP = "[\\s,.!-]";
const WAKE_RE = new RegExp(
  `^(?:(?:hey|hay|hi)${GAP}*(?:${NAME}|dwany|dhwoni|dwan|dhoni|doni|dani|dany|hwani|wani|twani|vani|johnny|joni|tony)` +
    `|(?:he|a|k|ye|ya|ed|e|i)${GAP}+${NAME}` +
    "|hedvani|hedwani|hetwani|heyvani|khedwan|edvene|edouanei|edvanei|hidwani|idwani|edhwani" +
    `|(?:హేయ్|హే|हेय|हे|है)${GAP}*(?:ధ్వని|ధవని|ద్వని|ध्वनि|ध्वनी|ध्वन|द्वनि))(?![\\p{L}\\p{N}\\p{M}_])`,
  "iu"
);

function findWakeMatch(text: string): { index: number; length: number } | null {
  // Only match wake words at the start of an utterance so titles like
  // "play Dhoni movie songs" or "play Johnny songs" are never stripped mid-sentence.
  const lead = text.match(/^[,.\s]*/)?.[0].length ?? 0;
  const head = text.slice(lead);
  const explicit = head.match(WAKE_RE);
  return explicit ? { index: lead, length: explicit[0].length } : null;
}

function stripWake(text: string): string {
  const m = findWakeMatch(text);
  if (!m) return text.trim();
  return text.slice(m.index + m.length).replace(/^[,.\s]+/, "").trim();
}

// Pick a female voice for the DJ so it sounds distinct from a default male voice.
// Falls back to the first available voice if none is clearly female.
function selectFemaleVoice(): SpeechSynthesisVoice | null {
  if (typeof speechSynthesis === "undefined") return null;
  const voices = speechSynthesis.getVoices();
  if (!voices.length) return null;
  const female = voices.find(
    (v) =>
      /female|woman|girl|zira|hazel|samantha|victoria|karen|moira|tessa|zoe|emily|olivia|anna|leila|sara|meera|priya|anya/i.test(
        v.name + " " + v.lang
      )
  );
  return female || voices[0];
}

/** The header, or only its search bar, stays at the top while the page scrolls: the styles need its height and where the search bar starts. */
function noteHeaderHeight(header: HTMLElement | null) {
  if (!header) return;
  new ResizeObserver(() => {
    const { style } = document.documentElement;
    style.setProperty("--header-height", `${header.offsetHeight}px`);
    style.setProperty("--search-top", `${header.querySelector("form")?.offsetTop ?? 0}px`);
  }).observe(header);
}

export default function App() {
  const [laptopTracks, setTracks] = useState<Track[]>([]);
  /** Songs added here while the laptop was away. Their ids are below 0 until it has them */
  const [ownTracks, setOwnTracks] = useState<Track[]>(() => applyEvents(deviceTracks(), pendingEvents()));
  const [waitingProblem, setWaitingProblem] = useState("");
  const showOwnTracks = useCallback(() => setOwnTracks(applyEvents(deviceTracks(), pendingEvents())), []);
  /** All songs; `shownTracks` are those of the space, or all of them if the user chose that */
  const tracks = useMemo(() => (ownTracks.length ? [...laptopTracks, ...ownTracks] : laptopTracks), [laptopTracks, ownTracks]);
  const [spaces, setSpaces] = useState<Space[]>([]);
  const [pickingSpace, setPickingSpace] = useState(false);
  const [spaceLocked, setSpaceLocked] = useState(false);
  const [scope, setScope] = useState<Scope>(savedScope);
  const scopeRef = useRef<Scope>(scope);
  scopeRef.current = scope;
  const [elsewhere, setElsewhere] = useState<{ text: string; count: number } | null>(null); // found only outside the space
  const spaceTracks = useMemo(() => tracks.filter((t) => inSpace(t)), [tracks]);
  const shownTracks = scope === "all" ? tracks : spaceTracks;
  const mySpace = spaces.find((s) => s.id === currentSpace());
  /** With one space that has every song there is nothing to choose */
  const canChooseScope = spaces.length > 1 || laptopTracks.some((t) => !inSpace(t));
  const [browse, setBrowse] = useState<BrowseData | null>(null);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<ViewId>("stage");

  // Theme state (auto time-of-day by default)
  const [autoTheme, setAutoTheme] = useState<boolean>(true);
  const [themeId, setThemeId] = useState<TimeThemeId>(() => themeForHour(new Date().getHours()));
  const [clockLabel, setClockLabel] = useState(() =>
    new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
  );

  // Playback + unique queue state
  const [queueIds, setQueueIds] = useState<number[]>([]);
  const [queueIndex, setQueueIndex] = useState<number>(0);
  const [queueLabel, setQueueLabel] = useState<string>("All Songs");
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const isPlayingRef = useRef<boolean>(false);
  isPlayingRef.current = isPlaying;
  const [duration, setDuration] = useState<number>(0);
  const [volume, setVolume] = useState<number>(() => {
    const v = localStorage.getItem("dhwani_vol");
    return v ? Math.max(0, Math.min(1, parseFloat(v))) : 0.85;
  });
  const [muted, setMuted] = useState<boolean>(false);
  const [playingOffline, setPlayingOffline] = useState<boolean>(false);
  const [playingCopy, setPlayingCopy] = useState<string>("");
  const [playlists, setPlaylists] = useState<Playlist[]>([]);
  const [playlistTrack, setPlaylistTrack] = useState<Track | null>(null);
  const [menuTrack, setMenuTrack] = useState<Track | null>(null);
  const [playerControls, setPlayerControls] = useState<HTMLElement | null>(null);
  const [repeatOne, setRepeatOne] = useState<boolean>(() => localStorage.getItem("dhwani_repeat_one") === "1");
  const [sleepTimer, setSleepTimer] = useState<SleepTimer | null>(null);
  // Other open Dhwani pages, and the one being controlled from here (null: play on this device)
  const [others, setOthers] = useState<Device[]>([]);
  const [target, setTarget] = useState<Device | null>(null);
  const targetRef = useRef<Device | null>(null);
  targetRef.current = target;
  const [pickingDevice, setPickingDevice] = useState<boolean>(false);
  const [myName, setMyName] = useState<string>(deviceName);
  const [blocked, setBlocked] = useState<boolean>(false);
  const onRemoteCommandRef = useRef<(c: RemoteCommand & { sender: string }) => void>(() => {});
  const [evenVolume, setEvenVolume] = useState<boolean>(() => localStorage.getItem("dhwani_even_volume") !== "0");
  const sleepTimerRef = useRef<SleepTimer | null>(null);
  sleepTimerRef.current = sleepTimer;
  // True when the library came from this device because the laptop did not answer
  const [laptopOffline, setLaptopOffline] = useState<boolean>(false);
  const noSongs = !loading && !laptopOffline && tracks.length === 0;
  const [touring, setTouring] = useState(false);
  // The Android app: giving songs to another phone, taking them from one, and links from other apps
  const [sharing, setSharing] = useState(false);
  const [takingFrom, setTakingFrom] = useState("");
  const [sharedLink, setSharedLink] = useState("");
  useEffect(
    () =>
      onAppMessage((m) => {
        if (m.do === "link" && m.url) {
          setSharedLink(m.url);
          setView("add");
        } else if (m.do === "take" && m.from) {
          setSharing(false);
          setTakingFrom(m.from);
        } else if (m.do === "problem" && m.text) setStatusMsg(m.text);
      }),
    []
  );
  const tourFromRef = useRef<ViewId>("stage");
  // Once on each device, when there are songs to show
  // An app without a laptop gets no Up Next from anywhere else: it has all songs, and new ones join at the end
  const queuedOnceRef = useRef(new Set<number>());
  useEffect(() => {
    if (!isAlone() || loading || !spaceTracks.length) return;
    const fresh = spaceTracks.map((t) => t.id).filter((id) => !queuedOnceRef.current.has(id) && !queueIdsRef.current.includes(id));
    for (const t of spaceTracks) queuedOnceRef.current.add(t.id);
    if (!fresh.length || (queueIdsRef.current.length && queueLabel !== "All Songs")) return;
    if (!queueIdsRef.current.length) setQueueIndex(0);
    setQueueIds([...queueIdsRef.current, ...fresh]);
    setQueueLabel("All Songs");
  }, [loading, spaceTracks, queueLabel]);
  const readyForTour = !loading && !laptopOffline && tracks.length > 0 && view === "stage" && !touring && !pickingSpace;
  useEffect(() => {
    if (!readyForTour || tourSeen(localStorage)) return;
    const timer = window.setTimeout(() => setTouring(true), 1000);
    return () => window.clearTimeout(timer);
  }, [readyForTour]);
  const laptopOfflineRef = useRef<boolean>(false);
  const checkingLaptopRef = useRef<Promise<boolean> | null>(null);
  const goToIndexRef = useRef<(idx: number, autoPlay?: boolean) => void>(() => {});
  const queueIndexRef = useRef<number>(0);
  const queueIdsRef = useRef<number[]>(queueIds);
  queueIdsRef.current = queueIds;
  // Bumped to load the current song again from its saved copy, carrying on at the same place
  const [sourceReload, setSourceReload] = useState<number>(0);
  const resumeAtRef = useRef<number | null>(null);
  const playCountedRef = useRef<boolean>(false);

  // Omnibar + Voice + AI DJ state
  const [commandText, setCommandText] = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [aiBanner, setAiBanner] = useState<AIPlaylistResult | null>(null);
  const [djVoiceOn, setDjVoiceOn] = useState<boolean>(true);
  const [micListening, setMicListening] = useState<boolean>(false);
  const [wakeActive, setWakeActive] = useState<boolean>(false);
  const [wakeMode, setWakeMode] = useState<boolean>(true);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [lastVoiceHeard, setLastVoiceHeard] = useState<{ raw: string; corrected: string } | null>(null);
  const [guess, setGuess] = useState<Guess | null>(null);
  const guessRef = useRef<Guess | null>(null);
  guessRef.current = guess;
  // Tap to talk: the song is fully paused first, so the song and the mic never run together.
  // Set from the tap until the command is carried out or the song carries on.
  const tapRef = useRef<{ resume: boolean; waiting: boolean } | null>(null);
  const [tapping, setTapping] = useState<boolean>(false);
  // "Hey Dhwani" during songs keeps one mic stream open. On unless switched off on this device.
  const [handsFree, setHandsFree] = useState<boolean>(() => localStorage.getItem("dhwani_hey_in_songs") !== "0");
  const micDeniedRef = useRef<boolean>(false);
  const handsFreeLiveRef = useRef<boolean>(false);
  const shownMicRef = useRef<string>("");
  const closeHandsFreeRef = useRef<() => void>(() => {});
  const openHandsFreeRef = useRef<() => void>(() => {});
  const onHandsFreeRef = useRef<(wav: Blob) => Promise<void>>(async () => {});
  const speechTokenRef = useRef<number>(0);
  const [ollamaOnline, setOllamaOnline] = useState<boolean>(false);
  const [voiceReady, setVoiceReady] = useState<boolean>(false);
  const [voiceChecked, setVoiceChecked] = useState<boolean>(false);

  const recRef = useRef<any>(null);
  const recSessionRef = useRef<number>(0);
  const recStartedAtRef = useRef<number>(0);
  const voiceReadyRef = useRef<boolean>(false);
  voiceReadyRef.current = voiceReady;
  // Local faster-whisper mic capture (primary) — browser SpeechRecognition stays as fallback
  const localStreamRef = useRef<MediaStream | null>(null);
  const localRecorderRef = useRef<MediaRecorder | null>(null);
  const localSessionRef = useRef<number>(0);
  const localBusyRef = useRef<boolean>(false);
  const localStartedAtRef = useRef<number>(0);
  const wakeModeRef = useRef<boolean>(true);
  wakeModeRef.current = wakeMode;
  const lastSpokeAtRef = useRef<number>(0);
  const wakeTimerRef = useRef<number | null>(null);
  const wakeActiveRef = useRef<boolean>(false);
  wakeActiveRef.current = wakeActive;
  const handleCommandRef = useRef<(raw?: string) => Promise<void>>(async () => {});
  const runVoiceRef = useRef<(command: string, data: any) => void>(() => {});
  const startMicRef = useRef<(continuousWake?: boolean) => void>(() => {});
  const pendingChimeRef = useRef<boolean>(false);
  const djVoiceRef = useRef<SpeechSynthesisVoice | null>(null);
  const voicesLoadedRef = useRef<boolean>(false);

  const triggerWakeGlow = useCallback((durationMs = 12000) => {
    // Update the ref synchronously: the next 3s transcript can arrive before
    // React commits the state update, and it reads wakeActiveRef directly.
    wakeActiveRef.current = true;
    setWakeActive(true);
    if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
    wakeTimerRef.current = window.setTimeout(() => {
      wakeActiveRef.current = false;
      setWakeActive(false);
    }, durationMs);
  }, []);

  // Crisp Web Audio chime so the user knows the exact moment the mic opens/closes
  const playMicChime = useCallback((kind: "open" | "close" = "open") => {
    try {
      const AC = window.AudioContext || (window as any).webkitAudioContext;
      if (!AC) return;
      const ctx = new AC();
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      if (kind === "open") {
        // Ascending two-tone ding: mic is live, speak now
        osc.frequency.setValueAtTime(587.33, now);
        osc.frequency.setValueAtTime(880, now + 0.065);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(0.12, now + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.19);
      } else {
        // Soft descending tap: stopped capturing, processing
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.setValueAtTime(440, now + 0.06);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(0.07, now + 0.012);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.15);
      }
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.21);
      window.setTimeout(() => void ctx.close().catch(() => {}), 300);
    } catch {
      // Ignore audio context errors when autoplay is restricted
    }
  }, []);

  // Select a female DJ voice when the browser's voice list loads.
  useEffect(() => {
    if (!("speechSynthesis" in window)) return;
    const pick = () => {
      djVoiceRef.current = selectFemaleVoice();
      voicesLoadedRef.current = true;
    };
    pick();
    window.speechSynthesis.addEventListener("voiceschanged", pick);
    return () => {
      window.speechSynthesis.removeEventListener("voiceschanged", pick);
    };
  }, []);

  // Realms / Browse state
  const [filterGroup, setFilterGroup] = useState<FilterGroup>("category");
  const [filterValue, setFilterValue] = useState<string>("");
  const [searchText, setSearchText] = useState<string>("");
  const [searchScope, setSearchScope] = useState<SearchScope>("all");
  const [likedOnly, setLikedOnly] = useState<boolean>(false);
  const [newTagName, setNewTagName] = useState<string>("");

  // Edit tags modal
  const [editingTrack, setEditingTrack] = useState<Track | null>(null);
  const [editCat, setEditCat] = useState("");
  const [editMood, setEditMood] = useState("");
  const [editComposer, setEditComposer] = useState("");
  const [editSinger, setEditSinger] = useState("");
  const [compared, setCompared] = useState<{ busy?: boolean; error?: string; note?: string; options?: Options }>({});
  const [editTitle, setEditTitle] = useState("");
  const [editMovie, setEditMovie] = useState("");
  const [editLanguage, setEditLanguage] = useState("");

  // Offline cache state
  const [cachedUrls, setCachedUrls] = useState<Set<string>>(new Set());
  const [cachingProgress, setCachingProgress] = useState<{ done: number; total: number } | null>(null);
  const [storageInfo, setStorageInfo] = useState<{ usageMB: number; quotaMB: number }>({ usageMB: 0, quotaMB: 0 });

  // Per device: keep every song on this phone, including ones added later
  const [keepAll, setKeepAll] = useState<boolean>(() => localStorage.getItem("dhwani_keep_all") === "1");
  const [keepScope, setKeepScope] = useState<Scope>(() => (localStorage.getItem("dhwani_keep_scope") === "all" ? "all" : "space"));
  const keptTracks = keepScope === "all" ? tracks : spaceTracks;
  const keptTracksRef = useRef<Track[]>(keptTracks);
  keptTracksRef.current = keptTracks;
  const keepAllRef = useRef<boolean>(keepAll);
  keepAllRef.current = keepAll;
  const [storageProtected, setStorageProtected] = useState<boolean>(false);
  const savingRef = useRef<boolean>(false);
  const stopSavingRef = useRef<AbortController | null>(null);
  const tracksRef = useRef<Track[]>([]);
  tracksRef.current = tracks;
  const playingIdRef = useRef<number | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  useEffect(() => {
    setClock(() => audioRef.current?.currentTime ?? 0);
    return () => setClock(null);
  }, []);
  const objectUrlRef = useRef<string | null>(null);
  const activeTheme = THEMES[themeId];

  const trackMap = useMemo(() => {
    const m = new Map<number, Track>();
    for (const t of tracks) m.set(t.id, t);
    return m;
  }, [tracks]);

  const currentTrack: Track | null = useMemo(() => {
    if (!queueIds.length) return null;
    return trackMap.get(queueIds[queueIndex] ?? queueIds[0]) ?? null;
  }, [queueIds, queueIndex, trackMap]);

  playingIdRef.current = isPlaying ? (currentTrack?.id ?? null) : null;

  // Apply time-of-day theme + dynamic logo + favicon
  useEffect(() => {
    applyThemeToDom(themeId);
  }, [themeId]);

  useEffect(() => {
    const tick = () => {
      const now = new Date();
      setClockLabel(now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      if (autoTheme) setThemeId(themeForHour(now.getHours()));
    };
    tick();
    const id = window.setInterval(tick, 30000);
    return () => window.clearInterval(id);
  }, [autoTheme]);

  const stopRecognitionRef = useRef<() => void>(() => {});

  const speakDJ = useCallback(
    (text: string, afterSpeak?: () => void) => {
      let finished = false;
      const token = ++speechTokenRef.current;
      const finish = () => {
        if (finished || token !== speechTokenRef.current) return;
        finished = true;
        lastSpokeAtRef.current = Date.now();
        // Playback is deferred here so music never talks over the DJ.
        if (afterSpeak) {
          // If this speech is starting playback, keep the mic OFF — never restart it!
          afterSpeak();
          return;
        }
        if (wakeModeRef.current && !document.hidden) {
          window.setTimeout(() => {
            const playing = isPlayingRef.current || Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
            if (!playing && wakeModeRef.current && !recRef.current && !localRecorderRef.current && !document.hidden && !window.speechSynthesis.speaking) {
              startMicRef.current(true);
            }
          }, 350);
        }
      };

      if (!djVoiceOn || !("speechSynthesis" in window)) {
        finish();
        return;
      }
      try {
        // Always pause mic capture while DJ speaks so its own voice never gets
        // transcribed or echoed back into the input box; finish() cleanly restarts it.
        stopRecognitionRef.current();
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.rate = 1.02;
        if (djVoiceRef.current) u.voice = djVoiceRef.current;
        u.onend = finish;
        u.onerror = finish;
        lastSpokeAtRef.current = Date.now();
        window.speechSynthesis.speak(u);
        // Chrome can occasionally stall without firing onend; never let that
        // block playback indefinitely (finish is idempotent).
        window.setTimeout(finish, 20000);
      } catch {
        finish();
      }
    },
    [djVoiceOn]
  );

  // Closing the wake window and stopping the mic immediately when playback starts
  // prevents the mic from staying open while audio buffers or plays.
  const startPlaybackAfterDJ = useCallback((play: () => boolean) => {
    wakeActiveRef.current = false;
    setWakeActive(false);
    isPlayingRef.current = true;
    if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
    stopRecognitionRef.current();
    if (play()) {
      if (targetRef.current) {
        isPlayingRef.current = false; // it plays on the other device
        settleTap(false);
        return;
      }
      tapRef.current = null;
      setTapping(false);
    } else {
      isPlayingRef.current = false;
      settleTap(true);
    }
  }, []);

  // End a tap: release the mic, then carry on with the paused song or go back to waiting for "Hey Dhwani"
  const settleTap = useCallback((resume: boolean) => {
    const tap = tapRef.current;
    if (!tap) return;
    tapRef.current = null;
    setTapping(false);
    stopRecognitionRef.current();
    window.setTimeout(() => {
      const audio = audioRef.current;
      if (tapRef.current) return;
      openHandsFreeRef.current(); // does nothing unless the switch is on
      if (isPlayingRef.current || !audio) return;
      if (resume && tap.resume) {
        // Same audio element and position, so this doesn't count as another play
        audio.play().then(() => setIsPlaying(true)).catch(() => setStatusMsg("Tap play to carry on"));
      } else if (audio.paused && wakeModeRef.current && !document.hidden) {
        startMicRef.current(true);
      }
    }, 250);
  }, []);

  // Pause whatever is playing before the mic opens
  const beginTap = useCallback(() => {
    const audio = audioRef.current;
    const playing = Boolean(audio && !audio.paused && !audio.ended);
    tapRef.current = { resume: tapRef.current?.resume || playing, waiting: false };
    setTapping(true);
    speechTokenRef.current += 1;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    wakeActiveRef.current = false;
    setWakeActive(false);
    if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
    isPlayingRef.current = false;
    audio?.pause();
    setIsPlaying(false);
    closeHandsFreeRef.current();
    stopRecognitionRef.current();
  }, []);

  const tapToTalk = useCallback(() => {
    const tap = tapRef.current;
    if (tap && !tap.waiting) {
      if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
        window.speechSynthesis.cancel(); // skip the announcement and get on with it
        return;
      }
      setStatusMsg("Cancelled");
      settleTap(true);
      return;
    }
    beginTap();
    startMicRef.current(false);
  }, [beginTap, settleTap]);

  // Nothing usable was heard after a tap
  const tapFailed = useCallback(
    (reason: string) => {
      const tap = tapRef.current;
      if (!tap) return;
      if (guessRef.current) {
        tap.waiting = true; // "Did you mean...?" is still open: wait for an answer
        setStatusMsg("Tap a name, or “None of these” to carry on");
        return;
      }
      setStatusMsg(tap.resume ? `${reason}, so the song carries on` : reason);
      settleTap(true);
    },
    [settleTap]
  );

  // Away from home the browser's own speech recognition takes over, but only for the mic button
  const markLaptop = useCallback((offline: boolean) => {
    laptopOfflineRef.current = offline;
    setLaptopOffline(offline);
    if (offline) stopSavingRef.current?.abort();
    if (offline && voiceReadyRef.current) {
      voiceReadyRef.current = false;
      setVoiceReady(false);
      if (!tapRef.current) stopRecognitionRef.current();
    }
  }, []);

  const checkVoice = useCallback(async () => {
    try {
      const r = await (await fetch("/api/voice/status", { signal: AbortSignal.timeout(8000) })).json();
      voiceReadyRef.current = Boolean(r?.available);
      setVoiceReady(Boolean(r?.available));
    } catch {
      // keep whatever we knew
    }
  }, []);

  // Saved copies follow the library: deleted songs go, changed songs and new lyrics are fetched
  const tidySaved = useCallback(async (loaded: Track[]) => {
    if ((await dropDeleted(loaded)) + (await updateSaved(loaded))) refreshCacheInfoRef.current();
  }, []);

  const refreshSpaces = useCallback(async () => {
    const found = await fetchLibraryJson("/api/spaces").catch(() => null);
    const list: Space[] = found?.data.spaces || [];
    if (!list.length) return;
    setSpaces(list);
    if (!found!.fromCache) claimOldEvents(list[0].id);
    if (currentSpace() !== null && !list.some((s) => s.id === currentSpace()) && !found!.fromCache) {
      leaveSpace(); // it was removed on another device
      window.location.reload();
    } else if (currentSpace() === null) {
      showSpace(list[0].id);
      if (list.length > 1) setPickingSpace(true);
    }
  }, []);

  // The laptop won't open this space: it was removed, or its PIN is new
  useEffect(() => {
    const onProblem = (e: Event) => {
      if ((e as CustomEvent).detail === "gone") void refreshSpaces();
      else {
        setSpaceLocked(true);
        setPickingSpace(true);
      }
    };
    window.addEventListener(SPACE_PROBLEM, onProblem);
    return () => window.removeEventListener(SPACE_PROBLEM, onProblem);
  }, [refreshSpaces]);

  const refreshLibrary = useCallback(async () => {
    try {
      const spacesKnown = refreshSpaces();
      if (!spaceChosen()) await spacesKnown; // the rest depends on whose space it is
      const [tracksRes, browseRes, queueRes, playlistsRes] = await Promise.all([
        fetchLibraryJson("/api/tracks"),
        fetchLibraryJson("/api/browse"),
        fetchLibraryJson("/api/queue"),
        fetchLibraryJson("/api/playlists").catch(() => ({ data: { playlists: [] }, fromCache: false })),
      ]);
      const qRes = queueRes.data;
      const loaded: Track[] = tracksRes.data.tracks || [];
      setTracks(applyEvents(loaded, pendingEvents()));
      setBrowse(browseRes.data);
      setPlaylists(playlistsRes.data.playlists || []);
      markLaptop(tracksRes.fromCache);
      if (!tracksRes.fromCache) void tidySaved(loaded);
      if (tracksRes.fromCache && !isAlone()) setStatusMsg("Laptop not reachable — playing songs saved on this device");

      const validIds = new Set(loaded.map((t) => t.id));
      const savedQ: number[] = (qRes.track_ids || []).filter((id: number) => validIds.has(id));
      if (savedQ.length > 0) {
        setQueueIds(savedQ);
        setQueueIndex(Math.min(qRes.current_index || 0, savedQ.length - 1));
        setQueueLabel(qRes.label || "All Songs");
      } else {
        const mine = [...loaded, ...deviceTracks()].filter((t) => inSpace(t));
        const shuf = uniqueShuffle(mine.map((t) => t.id));
        setQueueIds(shuf);
        setQueueIndex(0);
        setQueueLabel(loaded.some((t) => !inSpace(t)) ? "My space" : "All Songs");
      }
    } catch (err) {
      if (err instanceof SpaceProblem) return; // asked for the PIN
      markLaptop(true);
      setStatusMsg("Can't reach your laptop, and no library is saved on this device yet");
    } finally {
      setLoading(false);
    }
  }, [markLaptop, refreshSpaces]);

  // New songs only: leaves the queue and whatever is playing alone
  const refreshTracks = useCallback(async (quiet = false) => {
    void refreshSpaces(); // how many songs each has
    try {
      const [tracksRes, browseRes] = await Promise.all([fetchLibraryJson("/api/tracks"), fetchLibraryJson("/api/browse")]);
      const loaded: Track[] = tracksRes.data.tracks || [];
      setTracks(applyEvents(loaded, pendingEvents()));
      if (!tracksRes.fromCache) void tidySaved(loaded);
      setBrowse(browseRes.data);
      return loaded;
    } catch {
      if (!quiet) setStatusMsg("Added, but the song list could not be refreshed. Reload the page.");
    }
  }, [refreshSpaces]);

  // Likes and plays wait on this device until the laptop has them
  const sendWaiting = useCallback(async () => {
    if (!anyWaiting()) return;
    try {
      const changed = new Map((await flushOutbox()).map((t) => [t.id, t]));
      // Other songs already show their waiting changes, so add them only to the ones just replaced
      const waiting = pendingEvents().filter((e) => changed.has(e.track_id));
      setTracks((prev) => applyEvents(prev.map((t) => (changed.has(t.id) ? { ...t, ...changed.get(t.id) } : t)), waiting));
    } catch {
      // still waiting: sent when the laptop is back
    }
  }, []);

  const remember = useCallback(
    (kind: "like" | "play", trackId: number, liked?: boolean) => {
      const event = recordEvent(kind, trackId, liked);
      if (trackId < 0) return showOwnTracks(); // sent once the laptop has the song
      setTracks((prev) => applyEvents(prev, [event]));
      void sendWaiting();
    },
    [sendWaiting, showOwnTracks]
  );

  const refreshCacheInfoRef = useRef<() => void>(() => {});

  // Songs and links added while the laptop was away. The song that is playing goes another time.
  const sendAdded = useCallback(async () => {
    const { ids, changed, problem } = await sendSongs(playingIdRef.current);
    setWaitingProblem(problem);
    if (!changed) return;
    await refreshTracks(true); // first the songs with their new ids, then what uses them
    if (ids.size) {
      const queue = renameQueue({ ids: queueIdsRef.current, index: queueIndexRef.current }, ids);
      // A paused song is loaded again under its new id: carry on where it was
      if (ids.has(queueIdsRef.current[queueIndexRef.current])) resumeAtRef.current = audioRef.current?.currentTime ?? 0;
      setQueueIds(queue.ids);
      setQueueIndex(queue.index);
      setStatusMsg(`Your laptop has ${ids.size === 1 ? "a song" : `${ids.size} songs`} from this device now`);
    }
    showOwnTracks();
    refreshCacheInfoRef.current();
    void sendWaiting(); // their likes and plays
  }, [refreshTracks, sendWaiting, showOwnTracks]);

  // Is the laptop there? Two misses in a row mean no, one answer means yes.
  const checkLaptop = useCallback((): Promise<boolean> => {
    if (checkingLaptopRef.current) return checkingLaptopRef.current;
    const run = (async () => {
      // With the screen off, Wi-Fi sleeps and answers slowly
      const patience = document.hidden ? 15000 : 4000;
      let answer = await askLaptop(patience);
      if (!answer && !laptopOfflineRef.current) {
        await new Promise((r) => window.setTimeout(r, 800));
        answer = await askLaptop(patience);
      }
      const there = answer !== null;
      if (there === laptopOfflineRef.current) {
        markLaptop(!there);
        if (there) {
          setStatusMsg("Connected to your laptop again");
          const audio = audioRef.current;
          if (audio?.error && audio.paused) audio.load(); // it failed while away
          void checkVoice();
          if (tracksRef.current.length) void refreshTracks(true);
          else void refreshLibrary();
        } else {
          setStatusMsg("Laptop not reachable, so only songs saved on this device will play");
        }
      } else if (hasNewLyrics(tracksRef.current, answer?.lyrics)) {
        void refreshTracks(true); // lyrics are often ready some time after the song
      }
      if (there) {
        void sendWaiting();
        void sendAdded();
      }
      return there;
    })().finally(() => {
      checkingLaptopRef.current = null;
    });
    checkingLaptopRef.current = run;
    return run;
  }, [markLaptop, checkVoice, refreshTracks, refreshLibrary, sendWaiting, sendAdded]);

  useEffect(() => {
    if (loading) return;
    void sendWaiting();
    if (!laptopOfflineRef.current) void sendAdded();
    const check = () => {
      if (!document.hidden) void checkLaptop();
    };
    const onVisible = async () => {
      if (document.hidden) return;
      const wasThere = !laptopOfflineRef.current;
      // Pick up songs added on the laptop while this device was away
      if ((await checkLaptop()) && wasThere && keepAllRef.current) void refreshTracks(true);
    };
    const connection = (navigator as any).connection as EventTarget | undefined;
    const timer = window.setInterval(check, 20000);
    window.addEventListener("online", check);
    window.addEventListener("offline", check);
    connection?.addEventListener?.("change", check);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", check);
      window.removeEventListener("offline", check);
      connection?.removeEventListener?.("change", check);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [loading, checkLaptop, refreshTracks, sendWaiting, sendAdded]);

  const streamFailuresRef = useRef(0); // in a row, without any song playing in between
  const handledErrorRef = useRef<MediaError | null>(null); // one failure can be reported by several events
  // The song being streamed ran dry or failed: carry on with one that is saved here
  const onStreamTrouble = useCallback(async () => {
    const audio = audioRef.current;
    if (!audio || !audio.src || objectUrlRef.current) return; // saved songs don't need the laptop
    const src = audio.src;
    if (await checkLaptop()) {
      if (!audio.error || audio.error === handledErrorRef.current) return;
      handledErrorRef.current = audio.error;
      // The song may have been cut or restored meanwhile: carry on with the new version
      const at = audio.currentTime;
      const fresh = await refreshTracks(true);
      const now = fresh?.find((t) => new URL(audio.src).pathname === t.stream_url.split("?")[0]);
      if (audio.src !== src) return;
      if (!now || src.endsWith(now.stream_url)) {
        // The same song: the connection broke for a moment. Try it again, then move on, but not forever.
        if (!isPlayingRef.current) return;
        const failures = ++streamFailuresRef.current;
        if (failures > 6) {
          isPlayingRef.current = false;
          setIsPlaying(false);
          setStatusMsg("These songs can't be played right now");
          return;
        }
        await new Promise((r) => window.setTimeout(r, 1500));
        if (audio.src !== src || !audio.error || !isPlayingRef.current) return;
        if (failures > 2 || (fresh && !now)) {
          goToIndexRef.current(queueIndexRef.current + 1, true);
          return;
        }
      }
      resumeAtRef.current = at;
      setSourceReload((n) => n + 1);
      return;
    }
    if (audio.src !== src || !isPlayingRef.current) return;
    if (audio.error || audio.readyState < 3) goToIndexRef.current(queueIndexRef.current, true);
  }, [checkLaptop, refreshTracks]);

  // Optional helpers: never hold up the library while these are slow or missing
  useEffect(() => {
    fetch("/api/ollama/models")
      .then((r) => r.json())
      .then((r) => setOllamaOnline(Boolean(r?.online)))
      .catch(() => {});
    void checkVoice().finally(() => setVoiceChecked(true));
  }, [checkVoice]);

  const refreshCacheInfo = useCallback(async () => {
    const [urls, est, safe] = await Promise.all([getCachedUrls(), estimateStorage(), isStorageProtected()]);
    setCachedUrls(urls);
    setStorageInfo(est);
    setStorageProtected(safe);
  }, []);
  refreshCacheInfoRef.current = refreshCacheInfo;

  useEffect(() => {
    refreshLibrary();
    refreshCacheInfo();
  }, [refreshLibrary, refreshCacheInfo]);

  const persistQueue = useCallback((ids: number[], idx: number, label: string) => {
    const known = ids.filter((id) => id > 0); // the laptop can't know the others yet
    const at = ids[idx] > 0 ? known.indexOf(ids[idx]) : 0;
    sendJson("/api/queue", "PUT", { track_ids: known, current_index: Math.max(0, at), label }).catch(() => {});
  }, []);

  const seekTo = useCallback((seconds: number) => {
    if (audioRef.current) audioRef.current.currentTime = seconds;
    setPosition(seconds);
  }, []);

  // The only place that sets the volume: the slider, evening out loud songs, and the sleep timer's fade
  const applyVolumeRef = useRef<() => void>(() => {});
  applyVolumeRef.current = () => {
    const audio = audioRef.current;
    const even = evenVolume ? evenFactor(currentTrack?.gain_db) : 1;
    if (audio) audio.volume = muted ? 0 : volume * even * sleepFade(sleepTimerRef.current, Date.now());
  };

  const loadSeqRef = useRef(0); // the newest load wins
  const loadedIdRef = useRef<number | null>(null); // the song the player holds, which can be ahead of the screen
  const startedIdRef = useRef<number | null>(null); // already started by startPrepared
  const preparedRef = useRef<PreparedSong | null>(null);

  const playFailed = (err: any) => {
    if (err?.name === "AbortError") return; // paused, or another song took over
    if (err?.name === "NotAllowedError") {
      setBlocked(true);
      setStatusMsg("Tap play to start the music on this device");
    }
    if (!laptopOfflineRef.current && !audioRef.current?.error) setIsPlaying(false);
  };

  // Start the next song in the same moment the last one ends. Waiting for the network or the screen
  // leaves a silence, and phones and tablets suspend a silent page while they are locked.
  const startPrepared = (id: number): boolean => {
    const audio = audioRef.current;
    const song = preparedRef.current;
    if (!audio || !song || song.track.id !== id || trackMap.get(id)?.stream_url !== song.track.stream_url) return false;
    preparedRef.current = null;
    loadSeqRef.current += 1;
    const old = objectUrlRef.current;
    objectUrlRef.current = song.url;
    loadedIdRef.current = id;
    startedIdRef.current = id;
    resumeAtRef.current = null;
    playCountedRef.current = false;
    isPlayingRef.current = true;
    audio.src = song.url;
    audio.play().catch(playFailed);
    if (old) URL.revokeObjectURL(old);
    setPlayingOffline(song.fromCache);
    setPlayingCopy(song.copy);
    setPosition(0);
    setDuration(song.track.duration || 0);
    return true;
  };
  const startPreparedRef = useRef(startPrepared);
  startPreparedRef.current = startPrepared;

  // Load audio whenever currentTrack changes
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !currentTrack) return;
    const started = startedIdRef.current;
    startedIdRef.current = null;
    if (started === currentTrack.id) return;
    let cancelled = false;
    const seq = ++loadSeqRef.current;
    const stale = () => cancelled || seq !== loadSeqRef.current;
    (async () => {
      const { url, fromCache, copy } = await getPlaybackUrl(currentTrack, laptopOfflineRef.current);
      if (stale()) {
        if (fromCache) URL.revokeObjectURL(url);
        return;
      }
      // Not saved here: make sure the laptop is there, or a dead address leaves silence for minutes.
      // With the screen off there is no time to ask first, so that is checked after starting.
      const locked = document.hidden;
      if (!fromCache && isPlaying && !locked && !(await checkLaptop())) {
        if (!stale() && isPlayingRef.current) goToIndexRef.current(queueIndexRef.current, true);
        return;
      }
      if (stale()) return;
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
      if (fromCache) objectUrlRef.current = url;
      const resumeAt = resumeAtRef.current;
      resumeAtRef.current = null;
      if (resumeAt === null) playCountedRef.current = false;
      setPlayingOffline(fromCache);
      setPlayingCopy(copy);
      audio.src = url;
      loadedIdRef.current = currentTrack.id;
      applyVolumeRef.current();
      if (resumeAt) audio.currentTime = resumeAt;
      setPosition(resumeAt ?? 0);
      setDuration(currentTrack.duration || 0);
      if (isPlaying && isPlayingRef.current) {
        audio.play().catch(playFailed);
        if (!fromCache && locked && !(await checkLaptop()) && !stale() && isPlayingRef.current && audio.readyState < 3) {
          goToIndexRef.current(queueIndexRef.current, true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentTrack?.id, sourceReload]);

  useEffect(() => {
    applyVolumeRef.current();
    localStorage.setItem("dhwani_vol", String(volume));
  }, [volume, muted, evenVolume, currentTrack?.gain_db]);

  const togglePlay = useCallback(() => {
    const audio = audioRef.current;
    if (!audio || !currentTrack) return;
    if (isPlaying) {
      isPlayingRef.current = false;
      audio.pause();
      setIsPlaying(false);
      if (wakeModeRef.current && !document.hidden) {
        window.setTimeout(() => {
          const playing = isPlayingRef.current || Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
          if (!playing && wakeModeRef.current && !document.hidden && !recRef.current && !localRecorderRef.current) {
            startMicRef.current(true);
          }
        }, 400);
      }
    } else {
      if (laptopOfflineRef.current && !objectUrlRef.current) {
        goToIndexRef.current(queueIndexRef.current, true); // use its saved copy, or play one that is saved
        return;
      }
      isPlayingRef.current = true;
      wakeActiveRef.current = false;
      setWakeActive(false);
      if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
      stopRecognitionRef.current();
      audio.play().then(() => setIsPlaying(true)).catch(() => {
        isPlayingRef.current = false;
      });
    }
  }, [isPlaying, currentTrack]);

  // The audio only reloads when the song changes, so replaying the same song needs a push.
  const restartIfCurrent = useCallback(
    (id: number | undefined) => {
      const audio = audioRef.current;
      if (!audio || id === undefined || id !== currentTrack?.id) return;
      playCountedRef.current = false;
      audio.currentTime = 0;
      audio.play().catch(() => setIsPlaying(false));
    },
    [currentTrack?.id]
  );

  // Away from the laptop only songs saved on this device can play
  const playableIds = useCallback(
    (ids: number[]) => {
      if (!laptopOfflineRef.current) return ids;
      return ids.filter((id) => hasCopy(cachedUrls, trackMap.get(id)?.stream_url ?? ""));
    },
    [laptopOffline, cachedUrls, trackMap]
  );

  // Decided once per queue, so the first song of the next cycle can be prepared
  const nextCycleRef = useRef<{ of: number[]; ids: number[] } | null>(null);
  const newCycle = useCallback((ids: number[]) => {
    if (nextCycleRef.current?.of !== ids) nextCycleRef.current = { of: ids, ids: uniqueShuffle(ids, ids[ids.length - 1]) };
    return nextCycleRef.current.ids;
  }, []);
  const step = useCallback(
    (to: number) =>
      stepQueue({ ids: queueIds, index: queueIndex }, to, newCycle, laptopOfflineRef.current ? new Set(playableIds(queueIds)) : undefined),
    [queueIds, queueIndex, newCycle, playableIds]
  );

  // Keep the next song ready while this one plays
  const upcoming = useMemo(() => {
    const next = step(queueIndex + 1);
    return next ? (trackMap.get(next.ids[next.index]) ?? null) : null;
  }, [step, queueIndex, trackMap]);
  useEffect(() => {
    if (preparedRef.current?.track.stream_url === upcoming?.stream_url) return;
    if (preparedRef.current) URL.revokeObjectURL(preparedRef.current.url);
    preparedRef.current = null;
    if (!isPlaying || !upcoming || upcoming.id === currentTrack?.id) return;
    const stop = new AbortController();
    let timer = 0;
    const prepare = async () => {
      const song = await prepareSong(upcoming, laptopOfflineRef.current, stop.signal);
      if (stop.signal.aborted) {
        if (song) URL.revokeObjectURL(song.url);
      } else if (song) preparedRef.current = song;
      else timer = window.setTimeout(prepare, 5000); // Wi-Fi often drops out while the screen is off
    };
    timer = window.setTimeout(prepare, 2000); // the song that is starting comes first
    return () => {
      window.clearTimeout(timer);
      stop.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [upcoming?.stream_url, currentTrack?.id, isPlaying, laptopOffline]);

  const goToIndex = useCallback(
    (idx: number, autoPlay = true) => {
      if (!queueIds.length) return;
      const next = step(idx);
      if (!next) {
        isPlayingRef.current = false;
        audioRef.current?.pause();
        setIsPlaying(false);
        setStatusMsg("None of these songs are saved on this device");
        return;
      }
      const { ids: nextQueue, index: nextIdx } = next;
      if (autoPlay && nextQueue[nextIdx] !== currentTrack?.id) startPreparedRef.current(nextQueue[nextIdx]);
      if (nextQueue !== queueIds) {
        setQueueIds(nextQueue);
        setStatusMsg("New unique shuffle cycle started");
      }
      setQueueIndex(nextIdx);
      setIsPlaying(autoPlay);
      persistQueue(nextQueue, nextIdx, queueLabel);
      if (laptopOfflineRef.current && !objectUrlRef.current && nextQueue[nextIdx] === currentTrack?.id) {
        resumeAtRef.current = audioRef.current?.currentTime ?? 0; // it was streaming: switch to the saved copy
        setSourceReload((n) => n + 1);
      } else if (autoPlay) restartIfCurrent(nextQueue[nextIdx]);
    },
    [queueIds, step, queueLabel, persistQueue, restartIfCurrent, currentTrack?.id]
  );

  goToIndexRef.current = goToIndex;
  queueIndexRef.current = queueIndex;

  const control = (command: RemoteCommand) => {
    const device = targetRef.current;
    if (!device) return;
    if (command.action === "play_queue") setStatusMsg(`Playing ${command.label} on ${device.name}`);
    sendCommand(device.id, command).catch(() => {
      setStatusMsg(`Couldn't reach ${device.name}`);
      void checkLaptop();
    });
  };
  const controlRef = useRef(control);
  controlRef.current = control;

  const playCustomQueue = useCallback(
    (requestedIds: number[], label: string, startId?: number, shuffle = false) => {
      if (!requestedIds.length) return false;
      const ids = playableIds(requestedIds);
      if (!ids.length) {
        setStatusMsg("None of these songs are saved on this device");
        return false;
      }
      const finalIds = shuffle ? uniqueShuffle(ids) : Array.from(new Set(ids));
      const idx = startId !== undefined ? Math.max(0, finalIds.indexOf(startId)) : 0;
      if (targetRef.current) {
        controlRef.current({ action: "play_queue", track_ids: finalIds, index: idx, label, position: 0, playing: true });
        return true;
      }
      setQueueIds(finalIds);
      setQueueIndex(idx);
      setQueueLabel(label);
      setAiBanner((prev) => (prev?.title === label ? prev : null));
      setIsPlaying(true);
      setView("stage");
      persistQueue(finalIds, idx, label);
      restartIfCurrent(finalIds[idx]);
      return true;
    },
    [persistQueue, playableIds, restartIfCurrent]
  );

  const shuffleCurrentQueue = useCallback(() => {
    if (!queueIds.length) return;
    const curId = queueIds[queueIndex];
    const shuf = uniqueShuffle(queueIds, curId);
    setQueueIds(shuf);
    setQueueIndex(0);
    setIsPlaying(true);
    setStatusMsg(`Reshuffled ${shuf.length} unique tracks`);
    persistQueue(shuf, 0, queueLabel);
    restartIfCurrent(shuf[0]);
  }, [queueIds, queueIndex, queueLabel, persistQueue, restartIfCurrent]);

  const changeQueue = (next: QueuePosition, message: string) => {
    setQueueIds(next.ids);
    setQueueIndex(next.index);
    persistQueue(next.ids, next.index, queueLabel);
    setStatusMsg(message);
  };

  const changeRepeat = (on: boolean) => {
    localStorage.setItem("dhwani_repeat_one", on ? "1" : "0");
    setRepeatOne(on);
    setStatusMsg(on ? "Repeating this song" : "Repeat is off");
  };

  const chooseSleep = (choice: SleepCommand) => {
    const next: SleepTimer | null =
      choice === "cancel" ? null : choice === "song" ? "song" : { endsAt: Date.now() + choice.minutes * 60000 };
    sleepTimerRef.current = next;
    setSleepTimer(next);
    applyVolumeRef.current();
    setStatusMsg(
      !next ? "Sleep timer is off" : next === "song" ? "Music stops after this song" : `Music stops in ${timeLeft(next, Date.now())}`
    );
  };

  // --- Playing on another device ---
  const deviceState = (): DeviceState => ({
    name: myName,
    track_id: currentTrack && currentTrack.id > 0 ? currentTrack.id : null,
    playing: isPlaying,
    position: audioRef.current?.currentTime || 0,
    volume: canSetVolume ? (muted ? 0 : volume) : null,
    blocked,
  });
  const deviceStateRef = useRef(deviceState);
  deviceStateRef.current = deviceState;

  useEffect(() => {
    if (loading || laptopOffline) return;
    let report = 0;
    const close = connectDevices({
      onDevices: (devices) => {
        const rest = devices.filter((d) => d.id !== DEVICE_ID);
        setOthers(rest);
        setTarget((t) => (t ? (rest.find((d) => d.id === t.id) ?? t) : t));
        // Just (re)connected, and the laptop doesn't know yet what is playing here
        const state = deviceStateRef.current();
        if (devices.find((d) => d.id === DEVICE_ID)?.track_id !== state.track_id) void reportState(state);
        if (!report) {
          report = window.setInterval(() => void reportState(deviceStateRef.current()), 20000);
        }
      },
      onCommand: (command) => onRemoteCommandRef.current(command),
    });
    return () => {
      close();
      window.clearInterval(report);
      setOthers([]);
    };
  }, [loading, laptopOffline]);

  const hasOthers = others.length > 0;
  const reportSoon = useCallback(() => {
    if (hasOthers) window.setTimeout(() => void reportState(deviceStateRef.current()), 150);
  }, [hasOthers]);
  useEffect(reportSoon, [reportSoon, isPlaying, currentTrack?.id, volume, muted, blocked, myName]);

  // Reconnecting takes a few seconds, so wait before giving up on a device
  const targetLost = Boolean(target && !others.some((d) => d.id === target.id));
  useEffect(() => {
    if (!targetLost) return;
    const id = window.setTimeout(() => {
      setStatusMsg(`${targetRef.current?.name} is no longer connected. Music plays on this device again.`);
      setTarget(null);
    }, 10000);
    return () => window.clearTimeout(id);
  }, [targetLost]);

  const pauseHere = () => {
    isPlayingRef.current = false;
    if (tapRef.current) tapRef.current.resume = false;
    audioRef.current?.pause();
    setIsPlaying(false);
  };

  const playHere = (): Promise<void> | undefined => {
    isPlayingRef.current = true;
    return audioRef.current
      ?.play()
      .then(() => setIsPlaying(true))
      .catch((err) => {
        isPlayingRef.current = false;
        setIsPlaying(false);
        if (err?.name === "NotAllowedError") setBlocked(true);
      });
  };

  const takeQueue = (c: Extract<RemoteCommand, { action: "play_queue" }>) => {
    const wanted = c.track_ids[c.index];
    const ids = Array.from(new Set(c.track_ids)).filter((id) => trackMap.has(id));
    if (!ids.length) return;
    const index = Math.max(0, ids.indexOf(wanted));
    targetRef.current = null;
    setTarget(null);
    setAiBanner(null);
    setStatusMsg(`Playing ${c.label} on this device`);
    setQueueIds(ids);
    setQueueIndex(index);
    setQueueLabel(c.label);
    setView("stage");
    persistQueue(ids, index, c.label);
    const audio = audioRef.current;
    if (ids[index] === currentTrack?.id && audio) {
      audio.currentTime = c.position;
      playCountedRef.current = c.position >= 1; // moved mid-song: already counted
      if (c.playing) void playHere();
      else pauseHere();
      return;
    }
    // Moved mid-song: carry on there, and don't count it as another play
    resumeAtRef.current = c.position >= 1 ? c.position : null;
    playCountedRef.current = c.position >= 1;
    isPlayingRef.current = c.playing;
    setIsPlaying(c.playing);
  };

  const queueToSend = (): RemoteCommand => ({
    action: "play_queue",
    track_ids: queueIds,
    index: queueIndex,
    label: queueLabel,
    position: audioRef.current?.currentTime || 0,
    playing: isPlayingRef.current,
  });

  onRemoteCommandRef.current = (c) => {
    if (c.action === "play_queue") takeQueue(c);
    else if (c.action === "play") void playHere();
    else if (c.action === "pause") pauseHere();
    else if (c.action === "next") goToIndex(queueIndex + 1, true);
    else if (c.action === "previous") goToIndex(queueIndex - 1, true);
    else if (c.action === "seek" && audioRef.current) audioRef.current.currentTime = c.position;
    else if (c.action === "volume") {
      setMuted(false);
      setVolume(c.volume);
    } else if (c.action === "hand_over" && queueIds.length) {
      const command = queueToSend();
      pauseHere();
      sendCommand(c.sender, command).catch(() => setStatusMsg("Couldn't move the music to the other device"));
    }
  };

  const pickDevice = (device: Device) => {
    setPickingDevice(false);
    if (device.id === target?.id) return;
    if (isPlayingRef.current && queueIds.length) {
      const command = queueToSend();
      sendCommand(device.id, command).catch(() => setStatusMsg(`Couldn't reach ${device.name}`));
      pauseHere();
      setStatusMsg(`Moved the music to ${device.name}`);
    } else {
      pauseHere();
      setStatusMsg(`Controlling ${device.name}`);
    }
    setTarget(device);
  };

  // Called often: phones slow down timers while the screen is off, but not the playing song's own events
  const checkSleep = useCallback(() => {
    const timer = sleepTimerRef.current;
    if (!timer || timer === "song") return;
    if (Date.now() >= timer.endsAt) {
      isPlayingRef.current = false;
      if (tapRef.current) tapRef.current.resume = false;
      audioRef.current?.pause();
      setIsPlaying(false);
      sleepTimerRef.current = null;
      setSleepTimer(null);
      setStatusMsg("Sleep timer: music stopped");
    }
    applyVolumeRef.current();
  }, []);

  useEffect(() => {
    if (!sleepTimer) return;
    const id = window.setInterval(checkSleep, 1000);
    return () => window.clearInterval(id);
  }, [sleepTimer, checkSleep]);

  // Media Session API for the phone/tablet notification bar, lock screen, earbuds and control center
  useEffect(() => {
    if (!("mediaSession" in navigator) || !currentTrack) return;
    const artSrc = currentTrack.cover_url || activeTheme.logo;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: currentTrack.title,
      artist: currentTrack.artist,
      album: `${currentTrack.category} · ${currentTrack.mood} · Dhwani`,
      artwork: [
        { src: artSrc, sizes: "512x512", type: artSrc.endsWith(".png") ? "image/png" : "image/jpeg" },
      ],
    });
    navigator.mediaSession.setActionHandler("play", () => {
      isPlayingRef.current = true;
      stopRecognitionRef.current();
      audioRef.current?.play().then(() => setIsPlaying(true)).catch(() => {
        isPlayingRef.current = false;
      });
    });
    navigator.mediaSession.setActionHandler("pause", () => {
      isPlayingRef.current = false;
      audioRef.current?.pause();
      setIsPlaying(false);
    });
    navigator.mediaSession.setActionHandler("nexttrack", () => goToIndex(queueIndex + 1, true));
    navigator.mediaSession.setActionHandler("previoustrack", () => goToIndex(queueIndex - 1, true));
    navigator.mediaSession.setActionHandler("seekto", (d) => {
      if (typeof d.seekTime === "number") seekTo(d.seekTime);
    });
  }, [currentTrack, activeTheme.logo, goToIndex, queueIndex]);

  useEffect(() => {
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = !currentTrack ? "none" : isPlaying ? "playing" : "paused";
  }, [isPlaying, currentTrack]);

  // Stay awake between songs. A tap is what allows sound on phones and tablets, so each one tries again.
  useEffect(() => {
    keepAlive(isPlaying);
    if (!isPlaying) return;
    const onTap = () => window.setTimeout(() => keepAlive(isPlayingRef.current), 0);
    document.addEventListener("click", onTap);
    return () => document.removeEventListener("click", onTap);
  }, [isPlaying]);
  useEffect(() => () => keepAlive(false), []);

  // The lock screen can't tell by itself which of the two players has the song
  const showPosition = () => {
    const audio = audioRef.current;
    if (!audio || !("mediaSession" in navigator) || !(audio.duration > 0) || !Number.isFinite(audio.duration)) return;
    navigator.mediaSession.setPositionState?.({
      duration: audio.duration,
      position: Math.min(audio.currentTime, audio.duration),
      playbackRate: audio.playbackRate,
    });
  };

  // Screen locked or another app in front. Apple devices treat an app that used the microphone as a call and
  // silence it then, so let go of the microphone first and say that this is music.
  const micClosedAtRef = useRef(0);
  useEffect(() => {
    const onVisibility = () => {
      if (document.hidden) {
        micClosedAtRef.current = handsFreeLiveRef.current ? Date.now() : 0;
        closeHandsFreeRef.current();
      }
      const session = (navigator as any).audioSession;
      if (session) session.type = document.hidden && isPlayingRef.current ? "playback" : "auto"; // "playback" blocks the microphone
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  // Keyboard shortcuts (Laptop)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.code === "Space") {
        e.preventDefault();
        if (target) controlRef.current({ action: target.playing ? "pause" : "play" });
        else togglePlay();
      } else if (e.code === "ArrowRight") {
        if (target) controlRef.current({ action: "next" });
        else goToIndex(queueIndex + 1, true);
      } else if (e.code === "ArrowLeft") {
        if (target) controlRef.current({ action: "previous" });
        else goToIndex(queueIndex - 1, true);
      } else if (e.code === "ArrowUp") {
        e.preventDefault();
        setVolume((v) => Math.min(1, +(v + 0.1).toFixed(2)));
      } else if (e.code === "ArrowDown") {
        e.preventDefault();
        setVolume((v) => Math.max(0, +(v - 0.1).toFixed(2)));
      } else if (e.key.toLowerCase() === "s") {
        shuffleCurrentQueue();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [togglePlay, goToIndex, queueIndex, shuffleCurrentQueue, target]);

  // Toggle like
  const handleToggleLike = (trackId: number) => {
    remember("like", trackId, !trackMap.get(trackId)?.liked);
    if (laptopOfflineRef.current && !isAlone()) setStatusMsg("Saved on this device. Your laptop gets it when you are home");
  };

  // Playlists
  const createPlaylist = async (name: string, ids: number[]): Promise<boolean> => {
    try {
      const made: Playlist = await sendJson("/api/playlists", "POST", { name, track_ids: ids });
      setPlaylists((prev) => [made, ...prev]);
      setStatusMsg(`Saved playlist ${made.name}`);
      return true;
    } catch {
      setStatusMsg("Couldn't save the playlist — your laptop is not reachable");
      return false;
    }
  };

  const playlistChangeRef = useRef(0);
  const setPlaylistTracks = async (playlist: Playlist, ids: number[], message: string) => {
    const change = ++playlistChangeRef.current;
    const show = (track_ids: number[]) => setPlaylists((prev) => prev.map((p) => (p.id === playlist.id ? { ...p, track_ids } : p)));
    show(ids);
    try {
      const saved = await sendJson(`/api/playlists/${playlist.id}`, "PATCH", { track_ids: ids });
      if (change === playlistChangeRef.current) show(saved.track_ids); // not over a newer change
      setStatusMsg(message);
    } catch {
      if (change === playlistChangeRef.current) show(playlist.track_ids);
      setStatusMsg("Couldn't change the playlist — your laptop is not reachable");
    }
  };

  const deletePlaylist = async (playlist: Playlist) => {
    try {
      await sendJson(`/api/playlists/${playlist.id}`, "DELETE");
      setPlaylists((prev) => prev.filter((p) => p.id !== playlist.id));
      setStatusMsg(`Deleted playlist ${playlist.name}`);
    } catch {
      setStatusMsg("Couldn't delete the playlist — your laptop is not reachable");
    }
  };

  // Run AI / Voice Command
  const askGuess = (next: Guess) => {
    guessRef.current = next;
    setGuess(next);
    setStatusMsg("");
    const missing = next.missing ? `${next.missing} isn't in your library. ` : "";
    speakDJ(`${missing}Did you mean ${next.options[0]}?`, () => {
      if (tapRef.current) {
        startMicRef.current(false); // listen for the answer; the song stays paused
        return;
      }
      triggerWakeGlow(12000);
      pendingChimeRef.current = true;
      startMicRef.current(true);
    });
  };

  const acceptGuess = (g: Guess, name: string) => {
    guessRef.current = null;
    setGuess(null);
    // Remembered on the laptop, so the same mishearing works straight away next time.
    // Not for a missing film: "Mirchi" must not become another film for good.
    if (g.heard && !g.missing) sendJson("/api/voice/learn", "POST", { heard: g.heard, meant: name }).catch(() => {});
    void handleCommand(["play", name, g.extras].filter(Boolean).join(" "));
  };

  const dismissGuess = () => {
    guessRef.current = null;
    setGuess(null);
    speechTokenRef.current += 1;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    settleTap(true);
  };

  const handleCommand = async (raw?: string, where: Scope = scopeRef.current) => {
    const isVoiceCall = raw !== undefined;
    const text = (raw ?? commandText).trim();
    if (!text) return;
    // Prefill the input box with the clean/corrected command (DJ TTS is hard-paused
    // so only the user's own command ever lands here).
    setCommandText(text);
    if (isVoiceCall) {
      setStatusMsg(`Searching for "${text}"…`);
    }
    const lower = text.toLowerCase();
    const tap = tapRef.current;
    const carryOn = tap ? () => settleTap(true) : undefined;

    // Answers to "Did you mean...?"
    if (guess) {
      const answer = lower.replace(/[^a-z ]/g, "").trim();
      const pick = /^(yes|yeah|yep|correct|right|first|one)( one)?$/.test(answer)
        ? 0
        : /^(second|two)( one)?$/.test(answer)
          ? 1
          : /^(third|three)( one)?$/.test(answer)
            ? 2
            : -1;
      if (guess.options[pick]) {
        acceptGuess(guess, guess.options[pick]);
        return;
      }
      guessRef.current = null;
      setGuess(null);
      if (/^(no|nope|cancel)$/.test(answer)) {
        setCommandText("");
        setStatusMsg("Okay, say it again or type it");
        settleTap(true);
        return;
      }
    }

    if (target) {
      const action = /^(pause|stop)( the)?( song| music)?$/.test(lower.replace(/[^a-z ]/g, "").trim())
        ? "pause"
        : /^(resume|continue)\b/.test(lower) || lower === "play"
          ? "play"
          : /\b(next|skip)\b/.test(lower)
            ? "next"
            : /\b(previous|prev|back)\b/.test(lower)
              ? "previous"
              : null;
      if (action) {
        control({ action });
        setStatusMsg(`${action[0].toUpperCase()}${action.slice(1)} on ${target.name}`);
        settleTap(false);
        return;
      }
    }

    // Before the plain "stop" below: "stop in 30 minutes" is a timer
    const sleep = parseSleepCommand(text);
    const repeat = parseRepeatCommand(text);
    if (sleep || repeat !== null) {
      if (sleep) chooseSleep(sleep);
      else changeRepeat(Boolean(repeat));
      setCommandText("");
      settleTap(true);
      return;
    }

    // Direct transport commands
    if (/^(pause|stop)\b/.test(lower)) {
      audioRef.current?.pause();
      setIsPlaying(false);
      setStatusMsg("Paused");
      settleTap(false);
      return;
    }
    if (/^(resume|continue)\b/.test(lower) || lower === "play") {
      setStatusMsg("Playing");
      if (tap) {
        tap.resume = true;
        settleTap(true);
        return;
      }
      audioRef.current?.play().then(() => setIsPlaying(true)).catch(() => {});
      return;
    }
    if (/\bnext\b/.test(lower) || /\bskip\b/.test(lower)) {
      goToIndex(queueIndex + 1, true);
      setStatusMsg("Next song");
      settleTap(false);
      return;
    }
    if (/\b(previous|prev|back)\b/.test(lower)) {
      goToIndex(queueIndex - 1, true);
      setStatusMsg("Previous song");
      settleTap(false);
      return;
    }
    if (/\bshuffle\b/.test(lower) && !/\b(play|gym|journey|mass|classic|beat)\b/.test(lower)) {
      shuffleCurrentQueue();
      settleTap(false);
      return;
    }

    // Time-of-day voice theme switching
    if (lower.includes("auto theme") || lower.includes("auto mode")) {
      const next = themeForHour(new Date().getHours());
      setAutoTheme(true);
      setThemeId(next);
      setStatusMsg(`Auto theme enabled (${THEMES[next].label})`);
      speakDJ(`Auto theme enabled. Switched to ${THEMES[next].label}.`, carryOn);
      return;
    }
    const timeSlot: TimeThemeId | null = lower.includes("morning")
      ? "morning"
      : lower.includes("afternoon")
        ? "afternoon"
        : lower.includes("evening")
          ? "evening"
          : lower.includes("night")
            ? "night"
            : null;
    if (timeSlot) {
      setAutoTheme(false);
      setThemeId(timeSlot);
      setStatusMsg(`${THEMES[timeSlot].label} theme active`);
      if (!/(play|song|mix|music)/.test(lower)) {
        speakDJ(`${THEMES[timeSlot].label} theme activated.`, carryOn);
        return;
      }
    }

    // Voice/text request → local library search on the laptop
    setAiLoading(true);
    setElsewhere(null);
    setStatusMsg("Searching your library…");
    try {
      if (laptopOfflineRef.current) throw new Error("laptop offline");
      const res = await sendJson("/api/rag/query", "POST", { query: text, limit: 20, scope: where }, 10000);
      if (tap && tapRef.current !== tap) return; // cancelled while searching

      console.info("[Dhwani search]", text, res.intent);
      if (res.track_ids?.length) {
        setAiBanner({
          title: res.title || "Local Mix",
          note: res.note || `Matched ${res.count} local songs`,
          prompt: text,
          scene: "journey",
          cover_url: "",
          engine: res.engine || "local",
          track_ids: res.track_ids,
          count: res.count,
        });
      }

      if (res.track_ids?.length) {
        setStatusMsg(res.note || `${res.title || "Local Mix"} · ${res.count} song${res.count === 1 ? "" : "s"}`);
        // Announce first, then start playback when the DJ finishes speaking.
        speakDJ(
          `Playing ${res.title || "local mix"}, ${res.count} song${res.count === 1 ? "" : "s"} from your library.${res.note ? " " + res.note : ""}`,
          () => startPlaybackAfterDJ(() => playCustomQueue(res.track_ids, res.title || "Local Mix", res.track_ids[0], false))
        );
      } else if (res.suggestions?.length) {
        askGuess({ heard: res.heard || "", extras: res.extras || "", options: res.suggestions, missing: res.missing });
      } else {
        if (res.elsewhere) setElsewhere({ text, count: res.elsewhere });
        setStatusMsg(res.elsewhere ? "Not in your space" : res.note || "No matching local songs found");
        speakDJ(
          res.elsewhere ? "That isn't in your space, but All songs has it." : res.missing ? res.note : "Sorry, I couldn't find that in your library.",
          carryOn
        );
      }
    } catch {
      if (!laptopOfflineRef.current) await checkLaptop();
      if (tap && tapRef.current !== tap) return;
      // Offline fallback: keyword filter against local track list
      setStatusMsg("Local search fallback…");
      try {
        const skip = new Set(["play", "song", "songs", "music", "mix", "and", "the", "from", "some", "high"]);
        const qWords = lower.split(/[^\p{L}\p{N}]+/u).filter((w) => w.length >= 3 && !skip.has(w));
        const ranked = (where === "all" ? tracks : tracks.filter((t) => inSpace(t)))
          .map((t) => {
            const blob = `${t.title} ${t.artist} ${t.singer} ${t.music_director} ${t.cast} ${t.movie} ${t.category} ${t.mood} ${t.language}`.toLowerCase();
            return { id: t.id, hits: qWords.filter((w) => blob.includes(w)).length };
          })
          .filter((x) => x.hits > 0)
          .sort((a, b) => b.hits - a.hits);
        const best = ranked[0]?.hits ?? 0;
        let ids = playableIds(ranked.filter((x) => x.hits === best).map((x) => x.id));
        // No word matches exactly: try names spelled or sounding nearly the same
        if (!ids.length && qWords.length)
          ids = playableIds(searchTracksWithFuse(where === "all" ? tracks : tracks.filter((t) => inSpace(t)), qWords.join(" "), "all").items.map((x) => x.track.id)).slice(0, 20);
        if (!ids.length) {
          setStatusMsg(laptopOfflineRef.current ? "No saved songs match that" : "No matching local songs found");
          settleTap(true);
          return;
        }
        setAiBanner({
          title: `Local Mix`,
          note: "Built locally from cached metadata (offline).",
          prompt: text,
          scene: "journey",
          cover_url: "",
          engine: "offline-filter",
          track_ids: ids,
          count: ids.length,
        });
        speakDJ(`Playing local mix with ${ids.length} song${ids.length === 1 ? "" : "s"}.`, () =>
          startPlaybackAfterDJ(() => playCustomQueue(ids, "Local Mix", ids[0], false))
        );
      } catch {
        setStatusMsg("Local search unavailable");
        settleTap(true);
      }
    } finally {
      setAiLoading(false);
    }
  };
  handleCommandRef.current = handleCommand;
  runVoiceRef.current = (command, data) => {
    if (data?.suggestions?.length) {
      setCommandText("");
      askGuess({ heard: data.heard || "", extras: data.extras || "", options: data.suggestions, missing: data.missing });
    } else {
      setCommandText(command);
      void handleCommand(command);
    }
  };

  // One utterance from the hands-free listener
  onHandsFreeRef.current = async (wav) => {
    const fd = new FormData();
    fd.append("audio", wav, "dhwani-voice.wav");
    fd.append("wake_only", "true");
    fd.append("scope", scopeRef.current);
    const res = await fetch("/api/voice/transcribe", { method: "POST", body: fd, headers: spaceHeaders(), signal: AbortSignal.timeout(20000) });
    if (!res.ok) throw new Error(`Transcription HTTP ${res.status}`);
    const data = await res.json();
    if (!data?.wake_detected || tapRef.current || !handsFreeLiveRef.current) return;
    const command = stripWake(String(data.corrected || "")).replace(/^[,.:;!?-]+|[,.:;!?-]+$/g, "").trim();
    // From here it works like a tap: the song pauses, and carries on if nothing comes of it
    if (!command) {
      tapToTalk();
      return;
    }
    beginTap();
    setLastVoiceHeard({ raw: String(data.text || "").trim(), corrected: command });
    runVoiceRef.current(command, data);
  };

  useEffect(() => {
    if (!handsFree || !wakeMode || !voiceReady || tapping || loading) return;
    let ended = false;
    let opening = false;
    let live: HandsFree | null = null;
    const close = () => {
      live?.stop();
      live = null;
      handsFreeLiveRef.current = false;
    };
    // Only until the next song or touch: a phone call or another app may just be using the microphone
    const fail = (err?: unknown) => {
      handsFreeLiveRef.current = false;
      live = null;
      if (err) console.info("[Dhwani hands-free]", err);
      if ((err as Error)?.name === "NotAllowedError") micDeniedRef.current = true; // don't keep asking
      else window.addEventListener("click", onTouch, { once: true });
      if (err && isAppleMobile(navigator.userAgent, navigator.maxTouchPoints)) {
        setStatusMsg(micDeniedRef.current ? '"Hey Dhwani" needs the microphone. Allow it, then tap the ear icon twice.' : 'Touch the screen to start "Hey Dhwani"');
      }
    };
    const onTouch = () => open();
    const open = () => {
      if (ended || opening || live || document.hidden || tapRef.current || micDeniedRef.current) return;
      opening = true;
      handsFreeLiveRef.current = true;
      stopRecognitionRef.current();
      startHandsFree({
        ignore: () =>
          ("speechSynthesis" in window && window.speechSynthesis.speaking) || Date.now() - lastSpokeAtRef.current < 600,
        onUtterance: (wav) => onHandsFreeRef.current(wav),
        onLost: () => fail(),
      })
        .then((opened) => {
          opening = false;
          live = opened;
          if (ended || document.hidden) close();
          else if (!handsFreeLiveRef.current) {
            close(); // a tap took over while the mic was opening
            open();
          } else {
            const shown = opened.bluetooth ? opened.mic || "unknown" : "";
            if (shown && shown !== shownMicRef.current) setStatusMsg(`Bluetooth connected. "Hey Dhwani" listens with: ${shown}`);
            if (!shown && shownMicRef.current) setStatusMsg("Bluetooth disconnected");
            shownMicRef.current = shown;
            onDevices();
          }
        })
        .catch((err) => {
          opening = false;
          fail(err);
        });
    };
    // Bluetooth connected or gone: change microphone once things have settled
    let deviceTimer = 0;
    const onDevices = () => {
      window.clearTimeout(deviceTimer);
      deviceTimer = window.setTimeout(async () => {
        const now = live;
        if (!now || !(await now.shouldSwitch()) || live !== now) return;
        close();
        open();
      }, 1000);
    };
    const onVisibility = () => (document.hidden ? close() : open());
    closeHandsFreeRef.current = close;
    openHandsFreeRef.current = open;
    open();
    document.addEventListener("visibilitychange", onVisibility);
    navigator.mediaDevices?.addEventListener?.("devicechange", onDevices);
    return () => {
      ended = true;
      window.clearTimeout(deviceTimer);
      window.removeEventListener("click", onTouch);
      navigator.mediaDevices?.removeEventListener?.("devicechange", onDevices);
      document.removeEventListener("visibilitychange", onVisibility);
      close();
    };
  }, [handsFree, wakeMode, voiceReady, tapping, loading]);

  const toggleHandsFree = () => {
    const on = !handsFree;
    localStorage.setItem("dhwani_hey_in_songs", on ? "1" : "0");
    micDeniedRef.current = false;
    setHandsFree(on);
    setStatusMsg(on ? '"Hey Dhwani" works during songs' : '"Hey Dhwani" is off during songs. Tap the mic instead.');
  };

  // Release the local recorder/stream WITHOUT rotating the session. Used between
  // automatic 3s cycles so an in-flight transcription is never invalidated.
  const stopLocalOnly = useCallback(() => {
    const localRec = localRecorderRef.current;
    localRecorderRef.current = null;
    if (localRec) {
      try {
        localRec.onstop = null;
        localRec.ondataavailable = null;
        localRec.onerror = null;
        if (localRec.state !== "inactive") localRec.stop();
      } catch {
        // ignore
      }
    }
    const stream = localStreamRef.current;
    localStreamRef.current = null;
    stream?.getTracks().forEach((t) => t.stop());
  }, []);

  const stopRecognition = useCallback(() => {
    recSessionRef.current += 1; // invalidate any pending async onend/onerror from old instance
    const old = recRef.current;
    recRef.current = null;
    if (old) {
      try {
        old.onend = null;
        old.onerror = null;
        old.onresult = null;
        old.abort();
      } catch {
        // ignore
      }
    }

    localSessionRef.current += 1; // invalidate any in-flight local transcription
    stopLocalOnly();
    setMicListening(false);
  }, [stopLocalOnly]);
  stopRecognitionRef.current = stopRecognition;

  // Shared command handling for both local Whisper and browser SpeechRecognition
  const processVoiceText = useCallback(
    (rawText: string, session: number) => {
      if (session !== localSessionRef.current && session !== recSessionRef.current) return;
      let clean = (rawText || "").trim();
      if (!clean) return;
      if (("speechSynthesis" in window && window.speechSynthesis.speaking) || Date.now() - lastSpokeAtRef.current < 600) return;

      const wakeMatch = findWakeMatch(clean);
      // While music plays the mic hears the lyrics. Never treat that as a
      // command unless it contains the wake word — otherwise playback keeps
      // getting paused/skipped by its own audio.
      const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
      if (musicPlaying && !wakeMatch && !wakeActiveRef.current) return;

      console.info("[Dhwani Voice]", { source: "local-whisper", session, text: clean });
      if (wakeActiveRef.current && !wakeMatch) {
        setWakeActive(false);
        if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
        setCommandText("");
        void handleCommandRef.current(clean);
        return;
      }
      if (!wakeMatch) {
        setStatusMsg(`Heard: "${clean}"`);
        return;
      }
      const after = clean
        .slice(wakeMatch.index + wakeMatch.length)
        .replace(/^[,.\s]+/, "")
        .trim();
      if (after) {
        triggerWakeGlow(1500);
        setCommandText("");
        void handleCommandRef.current(after);
      } else {
        triggerWakeGlow(12000);
        setCommandText("");
        pendingChimeRef.current = true;
        setStatusMsg('Heard "Hey Dhwani" — opening mic…');
        speakDJ("Yes, I'm listening!");
      }
    },
    [speakDJ, triggerWakeGlow]
  );

  // Primary mic path: capture audio in the browser, transcribe it on the laptop via faster-whisper.
  const startLocalMic = useCallback(
    async (continuousWake: boolean, reuseSession = false): Promise<boolean> => {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return false;
      const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
      // Waiting for "Hey Dhwani" stays off during songs, a tap, and while hands-free has the mic
      if (continuousWake && (musicPlaying || tapRef.current || handsFreeLiveRef.current)) return false;
      // Release any prior recorder/stream but keep the session stable so an
      // in-flight transcription from the previous cycle can still be processed.
      stopLocalOnly();
      let mySession: number;
      if (reuseSession) {
        mySession = localSessionRef.current;
      } else {
        localSessionRef.current += 1;
        mySession = localSessionRef.current;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
        });
        if (mySession !== localSessionRef.current) {
          stream.getTracks().forEach((t) => t.stop());
          return true;
        }
        localStreamRef.current = stream;
        localStartedAtRef.current = Date.now();

        const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
        const mimeType = candidates.find(
          (t) => typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(t)
        );
        const suffix = mimeType?.includes("mp4") ? ".m4a" : mimeType?.includes("ogg") ? ".ogg" : ".webm";
        const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
        localRecorderRef.current = rec;

        rec.onstart = () => {
          if (mySession !== localSessionRef.current) return;
          setMicListening(true);
          if (!continuousWake) {
            playMicChime("open");
            setStatusMsg('Speak now: "pause", "next song", or a song, film or artist');
          } else if (pendingChimeRef.current) {
            pendingChimeRef.current = false;
            triggerWakeGlow(12000);
            playMicChime("open");
            setStatusMsg("Speak now — say your command…");
          }
        };

        // Each start/stop cycle produces a COMPLETE WebM file (with its header).
        // Use Web Audio RMS Voice Activity Detection (VAD) so full sentences are
        // captured cleanly instead of being sliced in half by a blind timer.
        const chunks: Blob[] = [];
        let chunkStartedAt = Date.now();
        let stopTimer = 0;
        let vadInterval = 0;
        let vadCtx: AudioContext | null = null;
        let heardSpeech = false;
        let lastSpeechAt = 0;

        const stopVad = () => {
          if (vadInterval) {
            window.clearInterval(vadInterval);
            vadInterval = 0;
          }
          if (vadCtx) {
            const c = vadCtx;
            vadCtx = null;
            void c.close().catch(() => {});
          }
        };

        const releaseLocalMic = () => {
          stopVad();
          if (localRecorderRef.current === rec) localRecorderRef.current = null;
          const stream = localStreamRef.current;
          localStreamRef.current = null;
          stream?.getTracks().forEach((t) => t.stop());
          setMicListening(false);
        };

        const restartLater = () => {
          if (!continuousWake || !wakeModeRef.current || document.hidden) return;
          const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
          if (musicPlaying) return; // never restart the mic loop while music plays
          window.setTimeout(() => {
            if (mySession === localSessionRef.current && wakeModeRef.current && !document.hidden && !window.speechSynthesis.speaking) {
              void startLocalMic(true, true);
            }
          }, 120);
        };

        const finishTap = async (blob: Blob, spoke: boolean) => {
          if (!spoke || blob.size < 600) {
            tapFailed("I didn't hear anything");
            return;
          }
          try {
            const fd = new FormData();
            fd.append("audio", blob, `dhwani-voice${suffix}`);
            fd.append("scope", scopeRef.current);
            const res = await fetch("/api/voice/transcribe", { method: "POST", body: fd, headers: spaceHeaders(), signal: AbortSignal.timeout(20000) });
            if (!res.ok) throw new Error(`Transcription HTTP ${res.status}`);
            const data = await res.json();
            if (mySession !== localSessionRef.current) return; // cancelled meanwhile
            const command = stripWake(String(data?.corrected || "")).replace(/^[,.:;!?-]+|[,.:;!?-]+$/g, "").trim();
            if (!command) {
              tapFailed("I didn't catch that");
              return;
            }
            setLastVoiceHeard({ raw: String(data?.text || "").trim(), corrected: command });
            runVoiceRef.current(command, data);
          } catch (e) {
            console.info("[Dhwani tap err]", e);
            if (mySession === localSessionRef.current) tapFailed("The laptop couldn't process that");
            void checkLaptop();
          }
        };

        rec.ondataavailable = (ev: BlobEvent) => {
          if (ev.data && ev.data.size) chunks.push(ev.data);
        };

        rec.onerror = () => {
          if (mySession !== localSessionRef.current) return;
          window.clearTimeout(stopTimer);
          releaseLocalMic();
          if (!continuousWake) {
            tapFailed("The microphone stopped");
            return;
          }
          setStatusMsg("Mic stream error — restarting listener…");
          restartLater();
        };

        rec.onstop = () => {
          if (mySession !== localSessionRef.current) return;
          window.clearTimeout(stopTimer);
          if (!continuousWake) {
            playMicChime("close");
            setStatusMsg("Processing what you said…");
          }
          releaseLocalMic();

          const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
          chunks.length = 0;
          localStartedAtRef.current = Date.now();

          if (!continuousWake) {
            void finishTap(blob, heardSpeech);
            return;
          }

          const chunkEndedAt = Date.now();
          const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
          // Only treat as echo if DJ spoke AFTER this chunk started capturing
          const spokeDuringChunk = lastSpokeAtRef.current > chunkStartedAt + 50;
          const echo =
            ("speechSynthesis" in window && window.speechSynthesis.speaking) ||
            spokeDuringChunk ||
            chunkEndedAt - lastSpokeAtRef.current < 400;
          // Never transcribe silence, music playback, or DJ self-echo
          if (musicPlaying) return;
          if (!heardSpeech) {
            restartLater();
            return;
          }
          if (blob.size >= 600 && !echo && !localBusyRef.current) {
            localBusyRef.current = true;
            void (async () => {
              try {
                const fd = new FormData();
                fd.append("audio", blob, `dhwani-voice${suffix}`);
            fd.append("scope", scopeRef.current);
                const res = await fetch("/api/voice/transcribe", { method: "POST", body: fd, headers: spaceHeaders() });
                if (!res.ok) throw new Error(`Transcription HTTP ${res.status}`);
                const data = await res.json();
                const rawHeard = String(data?.text || "");
                const corrected = String(data?.corrected || "").trim();
                const backendWake = Boolean(data?.wake_detected);
                const strippedCmd = stripWake(corrected).replace(/^[,.:;!?-]+|[,.:;!?-]+$/g, "").trim();
                const isJustWake = !strippedCmd || Boolean(findWakeMatch(strippedCmd) && stripWake(strippedCmd) === "");
                const displayCorrected = isJustWake ? "" : strippedCmd;
                console.info("[Dhwani Voice] heard", {
                  session: mySession,
                  raw: rawHeard || "(empty)",
                  corrected: displayCorrected || "(wake-only)",
                  wakeDetected: backendWake,
                  lang: data?.language || "",
                });
                if (mySession === localSessionRef.current) {
                  if (rawHeard.trim() && !isJustWake) {
                    setLastVoiceHeard({ raw: rawHeard.trim(), corrected: displayCorrected });
                  }
                  if (backendWake) {
                    // Simple flow: wake -> beep -> immediately listen -> 1s silence -> fill input box & run query
                    if (!isJustWake) {
                      triggerWakeGlow(1500);
                      runVoiceRef.current(displayCorrected, data);
                    } else {
                      triggerWakeGlow(12000);
                      pendingChimeRef.current = true;
                      setCommandText("");
                      setStatusMsg("Speak now — say your command…");
                    }
                  } else if (wakeActiveRef.current) {
                    // Follow-up command right after beep: fill input box & run query immediately
                    if (!rawHeard.trim() || isJustWake) return;
                    wakeActiveRef.current = false;
                    setWakeActive(false);
                    if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
                    runVoiceRef.current(displayCorrected, data);
                  } else {
                    // Pass rawHeard (WITH wake word intact) so findWakeMatch() never misses it
                    processVoiceText(rawHeard, mySession);
                  }
                }
              } catch (e) {
                console.info("[Dhwani Voice local err]", e);
                if (mySession === localSessionRef.current) {
                  voiceReadyRef.current = false;
                  setVoiceReady(false);
                  setStatusMsg("Local Whisper unavailable — falling back to browser voice.");
                }
              } finally {
                localBusyRef.current = false;
              }
            })();
          }
          restartLater();
        };

        chunkStartedAt = Date.now();
        rec.start();

        // Start Web Audio RMS Voice Activity Detection (captures full utterance, stops on ~0.9s silence)
        try {
          const AC = window.AudioContext || (window as any).webkitAudioContext;
          if (AC) {
            vadCtx = new AC();
            const source = vadCtx.createMediaStreamSource(stream);
            const analyser = vadCtx.createAnalyser();
            analyser.fftSize = 1024;
            source.connect(analyser);
            const data = new Float32Array(analyser.fftSize);
            // Measured on user's laptop: ambient noise 0.009-0.019, real speech 0.13-0.20
            const threshold = continuousWake ? 0.032 : 0.025;
            const silenceMs = 1000;
            let peakRms = 0;
            vadInterval = window.setInterval(() => {
              if (mySession !== localSessionRef.current || rec.state === "inactive") {
                stopVad();
                return;
              }
              analyser.getFloatTimeDomainData(data);
              let sum = 0;
              for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
              const rms = Math.sqrt(sum / data.length);
              if (rms > peakRms) peakRms = rms;
              const now = Date.now();
              if (rms >= threshold) {
                heardSpeech = true;
                lastSpeechAt = now;
              } else if (!continuousWake && !heardSpeech && now - chunkStartedAt >= 6000) {
                stopVad();
                rec.stop(); // silence after a tap: don't keep the song waiting
              } else if (heardSpeech && now - lastSpeechAt >= silenceMs && now - chunkStartedAt >= 850) {
                console.info("[Dhwani VAD] utterance ended", { peakRms: Number(peakRms.toFixed(4)), ms: now - chunkStartedAt });
                stopVad();
                rec.stop();
              }
            }, 60);
          }
        } catch {
          // Fallback to safety max timer if AudioContext is unavailable
          heardSpeech = true;
        }

        // Safety cap: recycle silently after 6s if no speech, or finalize long sentences at 10s
        stopTimer = window.setTimeout(() => {
          stopVad();
          if (mySession === localSessionRef.current && rec.state !== "inactive") rec.stop();
        }, continuousWake ? 6500 : 10000);
        return true;
      } catch (e) {
        console.info("[Dhwani Voice local start err]", e);
        if (mySession !== localSessionRef.current) return true; // cancelled or replaced meanwhile
        if (!continuousWake && ["NotAllowedError", "NotFoundError"].includes((e as Error)?.name)) {
          tapFailed("The microphone is blocked or missing");
          return true;
        }
        if (mySession === localSessionRef.current) {
          voiceReadyRef.current = false;
          setVoiceReady(false);
        }
        return false;
      }
    },
    [stopLocalOnly, processVoiceText, triggerWakeGlow, playMicChime, tapFailed, checkLaptop]
  );

  // Voice mic input (bulletproof session-guarded lifecycle + watchdog auto-recovery)
  const startMic = useCallback(
    (continuousWake = false) => {
      const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
      if (continuousWake && (musicPlaying || tapRef.current || handsFreeLiveRef.current)) return;
      if (!continuousWake && !tapRef.current) return; // cancelled meanwhile
      // Away from home, listening all the time would send everything to the browser's speech service
      if (continuousWake && laptopOfflineRef.current) return;
      if (voiceReadyRef.current) {
        // Continuous wake keeps one session for its whole lifetime; one-shot
        // commands get a fresh session so late callbacks cannot leak in.
        void startLocalMic(continuousWake, continuousWake).then((ok) => {
          if (!ok) {
            voiceReadyRef.current = false;
            setVoiceReady(false);
            startMicRef.current(continuousWake);
          }
        });
        return;
      }
      const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (!SR) {
        setStatusMsg("SpeechRecognition isn't supported in this browser — try Chrome, Edge, or Safari.");
        settleTap(true);
        return;
      }
      stopRecognition();
      const mySession = recSessionRef.current + 1;
      recSessionRef.current = mySession;
      try {
        const rec = new SR();
        recRef.current = rec;
        recStartedAtRef.current = Date.now();
        rec.lang = "en-IN";
        rec.interimResults = true;
        rec.continuous = continuousWake;
        rec.maxAlternatives = 3;
        let gotCommand = false;

        rec.onstart = () => {
          if (mySession !== recSessionRef.current) return;
          setMicListening(true);
          if (!continuousWake) {
            playMicChime("open");
            setStatusMsg('Speak now: "pause", "next song", or a song, film or artist');
          }
        };

        rec.onresult = (ev: any) => {
          if (mySession !== recSessionRef.current) return;
          // HARD echo-guard FIRST — never refill input box or wake glow while DJ speaks
          if (("speechSynthesis" in window && window.speechSynthesis.speaking) || Date.now() - lastSpokeAtRef.current < 600) return;

          recStartedAtRef.current = Date.now(); // healthy activity heartbeat
          let finalText = "";
          let interimText = "";
          const alts: string[] = [];
          for (let i = ev.resultIndex; i < ev.results.length; i++) {
            const res = ev.results[i];
            const best = res[0]?.transcript || "";
            if (res.isFinal) {
              finalText += best;
              for (let a = 0; a < res.length; a++) {
                if (res[a]?.transcript) alts.push(String(res[a].transcript).trim());
              }
            } else {
              interimText += best;
            }
          }
          const preview = (finalText || interimText).trim();
          if (preview) {
            // Never overwrite the user's typing box during continuous wake standby
            if (!continuousWake) setCommandText(preview);
            else if (wakeActiveRef.current) setStatusMsg(`Heard: "${preview}"`);
            if (continuousWake && findWakeMatch(preview)) triggerWakeGlow(12000);
          }

          if (!finalText.trim()) return;

          let clean = finalText.trim();
          const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
          const anyWake = [clean, ...alts].some((c) => findWakeMatch(c));
          if (musicPlaying && !anyWake && !wakeActiveRef.current) return;
          console.info("[Dhwani Voice]", { session: mySession, clean, alts, wakeActive: wakeActiveRef.current });

          if (continuousWake) {
            setLastVoiceHeard({ raw: clean, corrected: clean });
            if (wakeActiveRef.current && !anyWake) {
              setWakeActive(false);
              if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
              setCommandText("");
              handleCommandRef.current(clean);
              return;
            }
            let matchedStr = "";
            let matchedIdx = 0;
            let matchedText = clean;
            for (const cand of [clean, ...alts]) {
              const m = findWakeMatch(cand);
              if (m) {
                matchedStr = cand.slice(m.index, m.index + m.length);
                matchedIdx = m.index;
                matchedText = cand;
                break;
              }
            }
            if (!matchedStr) {
              setStatusMsg(`Heard: "${clean}"`);
              return;
            }
            const after = matchedText.slice(matchedIdx + matchedStr.length).replace(/^[,.\s]+/, "").trim();
            if (after) {
              triggerWakeGlow(1500);
              setCommandText("");
              handleCommandRef.current(after);
            } else {
              triggerWakeGlow(12000);
              setCommandText("");
              setStatusMsg('Heard "Hey Dhwani" — wait for chime, then speak…');
              speakDJ("Yes, I'm listening!", () => {
                playMicChime("open");
                setStatusMsg("Speak now — say your command…");
              });
            }
          } else {
            const stripped = stripWake(clean) || clean;
            setLastVoiceHeard({ raw: clean, corrected: stripped });
            setCommandText("");
            setWakeActive(false);
            gotCommand = true;
            handleCommandRef.current(stripped);
          }
        };

        rec.onerror = (ev: any) => {
          if (mySession !== recSessionRef.current) return;
          const err = ev?.error || "unknown";
          console.info("[Dhwani Voice err]", err, "session:", mySession);
          if (!continuousWake) {
            recSessionRef.current += 1;
            recRef.current = null;
            setMicListening(false);
            if (gotCommand) return;
            tapFailed(
              err === "no-speech" ? "I didn't hear anything" : err === "not-allowed" ? "The microphone is blocked" : "Listening failed"
            );
            return;
          }
          if (err === "not-allowed" || err === "service-not-allowed") {
            recRef.current = null;
            setWakeMode(false);
            setMicListening(false);
            setStatusMsg("Mic blocked by Chrome — click the lock icon in the address bar and allow Microphone.");
            return;
          }
          if (err === "audio-capture") {
            recRef.current = null;
            setMicListening(false);
            setStatusMsg("No microphone input available — close other apps using the mic.");
            return;
          }
          if (err === "aborted") {
            recRef.current = null;
            setMicListening(false);
            const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
            if (musicPlaying) return;
            if (wakeModeRef.current && !document.hidden) {
              window.setTimeout(() => {
                if (wakeModeRef.current && !recRef.current && !document.hidden) {
                  startMicRef.current(true);
                }
              }, 1200);
            }
            return;
          }
          // For no-speech, network, etc. let onend / watchdog restart cleanly
        };

        rec.onend = () => {
          if (mySession !== recSessionRef.current) return;
          recRef.current = null;
          setMicListening(false);
          if (!continuousWake) {
            if (!gotCommand) tapFailed("I didn't hear anything");
            return;
          }
          if (wakeModeRef.current) {
            const musicPlaying = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
            if (musicPlaying) return; // never restart mic while music plays
            window.setTimeout(() => {
              if (wakeModeRef.current && !recRef.current && !document.hidden) {
                startMicRef.current(true);
              }
            }, 400);
          }
        };

        rec.start();
      } catch (e) {
        console.info("[Dhwani Voice start err]", e);
        recRef.current = null;
        setMicListening(false);
        if (!continuousWake) tapFailed("Listening failed");
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [stopRecognition, speakDJ, triggerWakeGlow, startLocalMic, playMicChime, tapFailed, settleTap]
  );
  startMicRef.current = startMic;

  // Auto-start + 4s Watchdog + visibility recovery for continuous "Hey Dhwani" listening
  useEffect(() => {
    // Wait for the Whisper check so listening never starts with the browser's cloud speech by accident
    if (loading || !voiceChecked || !wakeMode) {
      if (!wakeMode) stopRecognition();
      return;
    }
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR && !voiceReadyRef.current) return;

    const isListening = () => Boolean(recRef.current || localRecorderRef.current);
    const isMusicPlaying = () =>
      isPlayingRef.current || Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
    const wake = () => {
      if (wakeModeRef.current && !isMusicPlaying() && !isListening()) startMicRef.current(true);
    };

    const timer = window.setTimeout(wake, 600);
    const onFirstGesture = () => wake();
    const onVisible = () => {
      if (!document.hidden) wake();
    };

    // Watchdog: keep mic OFF while music plays; restart when idle if dead/stale
    const watchdog = window.setInterval(() => {
      if (!wakeModeRef.current || document.hidden || tapRef.current || handsFreeLiveRef.current) return;
      if (isMusicPlaying()) {
        if (isListening()) stopRecognitionRef.current();
        return;
      }
      const staleBrowser = Boolean(recRef.current && Date.now() - recStartedAtRef.current > 50000);
      const staleLocal = Boolean(localRecorderRef.current && Date.now() - localStartedAtRef.current > 50000);
      if (!isListening() || staleBrowser || staleLocal) {
        if (staleBrowser) console.info("[Dhwani Voice] refreshing stale browser speech session");
        if (staleLocal) console.info("[Dhwani Voice] refreshing stale local Whisper stream");
        startMicRef.current(true);
      }
    }, 4000);

    window.addEventListener("pointerdown", onFirstGesture, { passive: true });
    window.addEventListener("keydown", onFirstGesture, { passive: true });
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      window.clearTimeout(timer);
      window.clearInterval(watchdog);
      window.removeEventListener("pointerdown", onFirstGesture);
      window.removeEventListener("keydown", onFirstGesture);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [loading, voiceChecked, wakeMode, stopRecognition]);

  const editingIdRef = useRef(0);

  // Save edited track tags
  const saveTrackTags = async () => {
    if (!editingTrack) return;
    let updated: Track;
    try {
      updated = await sendJson(`/api/tracks/${editingTrack.id}/tags`, "PATCH", {
        title: editTitle,
        movie: editMovie,
        language: editLanguage,
        category: editCat,
        mood: editMood,
        // Only what changed: the name shown under the song follows from these
        ...(editComposer !== composerOf(editingTrack) && { music_director: editComposer }),
        ...(editSinger !== singerOf(editingTrack) && { singer: editSinger }),
      });
    } catch {
      setStatusMsg("Couldn't save the details — your laptop is not reachable");
      return;
    }
    setTracks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    setEditingTrack(null);
    const bRes = await fetch("/api/browse").then((r) => r.json());
    setBrowse(bRes);
    setStatusMsg(`Updated tags for ${updated.title}`);
  };

  const addCustomTag = async (kind: "category" | "mood") => {
    const name = newTagName.trim();
    if (!name) return;
    await fetch("/api/tags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, name }),
    });
    setNewTagName("");
    const bRes = await fetch("/api/browse").then((r) => r.json());
    setBrowse(bRes);
    setStatusMsg(`Added custom ${kind}: ${name}`);
  };

  // Offline caching actions
  const handleToggleCacheTrack = async (track: Track) => {
    if (track.id < 0) return setStatusMsg(isAlone() ? `${track.title} is saved on this phone` : `${track.title} stays here until your laptop has it`);
    if (cachedUrls.has(track.stream_url)) {
      await removeCachedTrack(track);
    } else {
      if (!(await cacheTrack(track))) setStatusMsg("Couldn't save this song. Offline saving needs the HTTPS address.");
    }
    refreshCacheInfo();
  };

  // Saves whatever is missing, one song at a time. `wanted` is asked again before each song, so songs
  // added meanwhile are included. Safe to run again: it carries on where it stopped.
  const saveMissing = async (wanted: () => Track[], carryOn: () => boolean = () => true) => {
    if (savingRef.current || !("caches" in window)) return;
    savingRef.current = true;
    let wakeLock: any = null;
    try {
      const have = await getCachedUrls();
      const failed = new Set<string>();
      const missing = () => wanted().filter((t) => !have.has(t.stream_url) && !failed.has(t.stream_url));
      const first = missing();
      if (!first.length) return;
      const space = await estimateStorage();
      const short = missingSpace(first, space.usageMB, space.quotaMB);
      if (short) {
        setStatusMsg(`Not enough space to save ${first.length} song${first.length === 1 ? "" : "s"}: free up about ${fmtSize(short)}`);
        return;
      }
      // The screen going off would pause a long save
      wakeLock = await (navigator as any).wakeLock?.request("screen").catch(() => null);
      let done = 0;
      let inARow = 0;
      let stopped = "";
      for (let left = first; left.length && carryOn(); left = missing()) {
        setCachingProgress({ done, total: done + left.length });
        const { stream_url } = left[0];
        const stop = new AbortController();
        stopSavingRef.current = stop;
        if (!laptopOfflineRef.current && (await cacheTrack(left[0], stop))) {
          have.add(stream_url);
          setCachedUrls(new Set(have));
          done += 1;
          inARow = 0;
          continue;
        }
        if (laptopOfflineRef.current || !(await checkLaptop())) {
          stopped = "the laptop can't be reached. It carries on when you are home again";
          break;
        }
        failed.add(stream_url);
        if (++inARow === 3) {
          stopped = "songs could not be saved. Check the free space on this device";
          break;
        }
      }
      setStatusMsg(
        stopped
          ? `Saved ${done} song${done === 1 ? "" : "s"}, then stopped: ${stopped}`
          : `Saved ${done} song${done === 1 ? "" : "s"} on this device${failed.size ? `; ${failed.size} could not be saved` : ""}`
      );
    } finally {
      savingRef.current = false;
      setCachingProgress(null);
      void wakeLock?.release().catch(() => {});
      refreshCacheInfo();
    }
  };

  const handleCacheBatch = (batch: Track[]) => {
    void protectStorage().then(refreshCacheInfo);
    void saveMissing(() => batch).then(() => {
      if (keepAllRef.current && !laptopOfflineRef.current) void saveMissing(() => keptTracksRef.current, () => keepAllRef.current);
    });
  };

  const toggleKeepAll = () => {
    const on = !keepAll;
    localStorage.setItem("dhwani_keep_all", on ? "1" : "0");
    setKeepAll(on);
    if (on) void protectStorage().then(refreshCacheInfo);
  };

  // At home, fill in whatever is missing: at start, when the laptop is back, and when songs are added
  useEffect(() => {
    if (!keepAll || laptopOffline || loading || cachingProgress) return;
    void saveMissing(
      () => keptTracksRef.current,
      () => keepAllRef.current
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [keepAll, keepScope, laptopOffline, loading, tracks]);

  // Filtered tracks for Realms view (offline typo-tolerant fuzzy + phonetic search)
  const searchResults = useMemo(() => {
    const base = shownTracks.filter((t) => {
      if (likedOnly && !t.liked) return false;
      if (filterValue) {
        if (filterGroup === "category" && t.category !== filterValue) return false;
        if (filterGroup === "mood" && t.mood !== filterValue) return false;
        if (filterGroup === "artist" && t.artist !== filterValue) return false;
        if (filterGroup === "language" && t.language !== filterValue) return false;
      }
      return true;
    });
    const q = searchText.trim();
    if (!q) {
      return {
        items: base.map((track) => ({ track, match: null as FuzzyMatchResult | null })),
        fuzzyUsed: false,
      };
    }
    return searchTracksWithFuse(base, q, searchScope);
  }, [shownTracks, likedOnly, filterGroup, filterValue, searchText, searchScope]);

  const filteredTracks = useMemo(
    () => searchResults.items.map((x) => x.track),
    [searchResults]
  );

  const runNormalSearch = useCallback(
    (raw?: string) => {
      const q = (raw ?? commandText).trim();
      setFilterValue("");
      setLikedOnly(false);
      setSearchText(q);
      setView("realms");
      if (q) {
        const count = searchTracksWithFuse(shownTracks, q, searchScope).items.length;
        setStatusMsg(`Search: "${q}" — ${count} match${count === 1 ? "" : "es"}`);
      } else {
        setStatusMsg("Showing full library — type to filter by song, hero, or music director");
      }
    },
    [commandText, shownTracks, searchScope]
  );

  const mixes = useMemo(() => buildMixes(shownTracks, Date.now()), [shownTracks]);

  const groupItems = useMemo(() => countGroups(shownTracks, filterGroup), [shownTracks, filterGroup]);

  const changeScope = (next: Scope) => {
    saveScope(next);
    setScope(next);
    setElsewhere(null);
  };

  const changeSpaceSongs = async (ids: number[], add: boolean, done: string) => {
    const space = currentSpace();
    try {
      const now: Space = await sendJson("/api/spaces/songs", "POST", { track_ids: ids, add });
      const changed = new Set(ids);
      setTracks((prev) =>
        prev.map((t) =>
          changed.has(t.id) && space !== null
            ? { ...t, space_ids: [...(t.space_ids || []).filter((i) => i !== space), ...(add ? [space] : [])] }
            : t
        )
      );
      setSpaces((prev) => prev.map((s) => (s.id === now.id ? now : s)));
      setStatusMsg(done);
      // While Up Next holds the whole space, as in one just started, new songs join it
      if (add && spaceTracks.every((t) => queueIds.includes(t.id)))
        setQueueIds((prev) => [...prev, ...uniqueShuffle(ids.filter((id) => !prev.includes(id)))]);
      void refreshTracks(true); // also keeps the saved copy of the library right
    } catch (err) {
      setStatusMsg(err instanceof TypeError ? "Couldn't change your space: your laptop is not reachable" : `Couldn't change your space: ${(err as Error).message}`);
    }
  };

  const heroArt = aiBanner?.cover_url || currentTrack?.cover_url || activeTheme.logo;

  const deleteTrack = async (track: Track) => {
    // Leave the song first: the laptop can't move a file that is playing
    if (queueIds.length > 1) {
      if (queueIds.includes(track.id)) changeQueue(removeFromQueue({ ids: queueIds, index: queueIndex }, track.id), "Deleting…");
    } else if (track.id === currentTrack?.id) {
      const audio = audioRef.current;
      isPlayingRef.current = false;
      setIsPlaying(false);
      audio?.pause();
      audio?.removeAttribute("src");
      audio?.load();
      const others = uniqueShuffle(spaceTracks.map((t) => t.id).filter((id) => id !== track.id));
      setQueueLabel("All Songs");
      setQueueIds(others);
      setQueueIndex(0);
      persistQueue(others, 0, "All Songs");
    }
    try {
      await sendJson(`/api/tracks/${track.id}`, "DELETE");
    } catch (err) {
      setStatusMsg(err instanceof TypeError ? "Couldn't delete it: your laptop is not reachable" : `Couldn't delete it: ${(err as Error).message}`);
      return;
    }
    setTracks((prev) => prev.filter((t) => t.id !== track.id));
    setPlaylists((prev) => prev.map((p) => ({ ...p, track_ids: p.track_ids.filter((id) => id !== track.id) })));
    await removeCachedTrack(track);
    refreshCacheInfo();
    void refreshTracks(true);
    setStatusMsg(`Deleted ${track.title}`);
  };

  const correctLyrics = async (trackId: number, lines: [number, string][]): Promise<boolean> => {
    try {
      const track: Track = await sendJson(`/api/lyrics/${trackId}`, "PUT", { lines });
      setTracks((prev) => applyEvents(prev.map((t) => (t.id === trackId ? track : t)), pendingEvents()));
      setStatusMsg("Lyrics saved");
      void refreshTracks(true);
      return true;
    } catch (err) {
      setStatusMsg(err instanceof TypeError ? "Couldn't save the lyrics: your laptop is not reachable" : `Couldn't save the lyrics: ${(err as Error).message}`);
      return false;
    }
  };

  const getLyrics = async (track: Track) => {
    try {
      const { status } = await sendJson(`/api/lyrics/${track.id}`, "POST");
      setStatusMsg(status === "working" ? `Dhwani is already working on the lyrics of ${track.title}` : `Getting lyrics for ${track.title}. This can take a few minutes`);
    } catch (err) {
      setStatusMsg(err instanceof TypeError ? "Couldn't get lyrics: your laptop is not reachable" : `Couldn't get lyrics: ${(err as Error).message}`);
    }
  };

  const undoTrim = async (trackId: number) => {
    const audio = audioRef.current;
    const current = trackId === currentTrack?.id;
    const wasPlaying = isPlaying;
    if (current) {
      // Let go of the song: the laptop can't replace a file that is playing
      audio?.pause();
      audio?.removeAttribute("src");
      audio?.load();
    }
    try {
      const track: Track = await sendJson(`/api/tracks/${trackId}/undo-trim`, "POST");
      setTracks((prev) => applyEvents(prev.map((t) => (t.id === trackId ? track : t)), pendingEvents()));
      setStatusMsg(`The uncut version of ${track.title} is back`);
      void refreshTracks(true);
    } catch (err) {
      setStatusMsg(err instanceof TypeError ? "Couldn't undo the cut: your laptop is not reachable" : `Couldn't undo the cut: ${(err as Error).message}`);
    }
    if (current) {
      isPlayingRef.current = wasPlaying;
      setIsPlaying(wasPlaying);
      setSourceReload((n) => n + 1);
    }
  };

  const compareTrack = async (track: Track) => {
    setCompared({ busy: true });
    const found = await sendJson(`/api/tracks/${track.id}/compare`, "POST").catch((err) => ({ error: err instanceof Error ? err.message : "Something went wrong" }));
    // The dialog may show another song by now
    setCompared((prev) => (prev.busy && editingIdRef.current === track.id ? found : prev));
  };

  const editTrack = (track: Track) => {
    setCompared({});
    editingIdRef.current = track.id;
    setEditingTrack(track);
    setEditCat(track.category);
    setEditMood(track.mood);
    setEditComposer(composerOf(track));
    setEditSinger(singerOf(track));
    setEditTitle(track.title);
    setEditMovie(track.movie);
    setEditLanguage(track.language);
  };

  // What Up Next shows after the current song
  const nextTracks = queueIds.slice(queueIndex + 1, queueIndex + 30).flatMap((id) => trackMap.get(id) ?? []);
  const moveNext = (id: number, targetId: number) =>
    changeQueue(moveInQueue({ ids: queueIds, index: queueIndex }, id, targetId), `Moved ${trackMap.get(id)?.title ?? "the song"}`);

  const menuActions = (track: Track): MenuAction[] => {
    const queue = { ids: queueIds, index: queueIndex };
    const actions: MenuAction[] = [];
    if (track.id !== currentTrack?.id) {
      actions.push(
        { label: "Play next", icon: ListStart, onSelect: () => changeQueue(playNext(queue, track.id), `Next: ${track.title}`) },
        { label: "Add to end of queue", icon: ListEnd, onSelect: () => changeQueue(addToQueue(queue, track.id), `Added ${track.title}`) }
      );
    }
    const at = view === "stage" ? nextTracks.findIndex((t) => t.id === track.id) : -1;
    if (at > 0) actions.push({ label: "Move up", icon: ArrowUp, onSelect: () => moveNext(track.id, nextTracks[at - 1].id) });
    if (at >= 0 && at + 1 < nextTracks.length)
      actions.push({ label: "Move down", icon: ArrowDown, onSelect: () => moveNext(track.id, nextTracks[at + 1].id) });
    if (queueIds.length > 1 && queueIds.includes(track.id))
      actions.push({
        label: "Remove from queue",
        icon: ListX,
        onSelect: () => changeQueue(removeFromQueue(queue, track.id), `Removed ${track.title} from the queue`),
      });
    if (track.id < 0) {
      if (track.id !== currentTrack?.id)
        actions.push({
          label: "Remove from this device",
          icon: Trash2,
          confirm: `Remove “${track.title}”? Your laptop doesn't have it, so this copy in Dhwani is deleted.`,
          onSelect: () => {
            if (queueIds.includes(track.id)) changeQueue(removeFromQueue(queue, track.id), `Removed ${track.title}`);
            void dropSong(track.id).then(showOwnTracks).then(refreshCacheInfo);
          },
        });
      return actions;
    }
    if (!laptopOffline && track.trimmed)
      actions.push({ label: "Undo cut", icon: RotateCcw, onSelect: () => void undoTrim(track.id) });
    if (!laptopOffline && !track.lyrics_version) actions.push({ label: "Get lyrics", icon: Mic2, onSelect: () => void getLyrics(track) });
    if (!laptopOffline && mySpace && canChooseScope && !inSpace(track))
      actions.push({ label: "Add to my space", icon: Plus, onSelect: () => void changeSpaceSongs([track.id], true, `Added ${track.title} to your space`) });
    if (!laptopOffline && mySpace && spaces.length > 1 && inSpace(track))
      actions.push({
        label: "Remove from my space",
        icon: X,
        onSelect: () => void changeSpaceSongs([track.id], false, `Removed ${track.title} from your space. It is still in All songs`),
      });
    const others = spaces.filter((s) => s.id !== currentSpace() && track.space_ids?.includes(s.id));
    if (!laptopOffline)
      actions.push(
        { label: "Add to playlist", icon: Plus, onSelect: () => setPlaylistTrack(track) },
        { label: "Edit details", icon: Edit3, onSelect: () => editTrack(track) },
        {
          label: spaces.length > 1 ? "Delete from laptop" : "Delete song",
          icon: Trash2,
          confirm: `Delete “${track.title}” from Dhwani on all devices?${others.length ? ` Also in the space${others.length === 1 ? "" : "s"}: ${spaceNames(others)}.` : ""} The MP3 is kept in the .deleted folder on your laptop.`,
          onSelect: () => void deleteTrack(track),
        }
      );
    return actions;
  };

  const renderTrackRow = (track: Track, idx: number, onSelect: () => void) => {
    const active = currentTrack?.id === track.id;
    const isCached = cachedUrls.has(track.stream_url);
    return (
      <div
        key={`${track.id}-${idx}`}
        onClick={onSelect}
        className={`flex items-center gap-3 px-2.5 py-2 rounded-2xl cursor-pointer transition ${
          active ? "glass accent-border" : "row-hover border border-transparent"
        }`}
      >
        <span className={`w-5 text-center text-xs tabular-nums ${active ? "accent-text font-bold" : "t-sub"}`}>
          {active && isPlaying ? "♪" : idx + 1}
        </span>
        <img
          src={track.cover_url || activeTheme.logo}
          alt=""
          loading="lazy"
          className="w-10 h-10 rounded-lg object-cover shrink-0 border border-white/10"
        />
        <div className="min-w-0 flex-1">
          <div className={`text-xs sm:text-sm font-semibold truncate ${active ? "accent-text" : "t-main"}`}>
            {track.title}
          </div>
          <div className="text-xs t-sub truncate">
            {creditsOf(track)} · {track.category} · <span className="accent-text">{track.mood}</span>
          </div>
        </div>
        {mySpace && !laptopOffline && track.id > 0 && !inSpace(track) && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              void changeSpaceSongs([track.id], true, `Added ${track.title} to your space`);
            }}
            title="Add to my space"
            aria-label={`Add ${track.title} to my space`}
            className="p-1.5 rounded-full accent-text"
          >
            <Plus className="w-4 h-4" />
          </button>
        )}
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            handleToggleLike(track.id);
          }}
          title="Like"
          className={`p-1.5 rounded-full ${track.liked ? "accent-text" : "t-sub"}`}
        >
          <Heart className="w-3.5 h-3.5" fill={track.liked ? "currentColor" : "none"} />
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            handleToggleCacheTrack(track);
          }}
          title={isCached ? "Cached offline" : "Save offline"}
          className={`p-1.5 rounded-full ${isCached ? "accent-text" : "t-sub"}`}
        >
          {isCached ? <Check className="w-3.5 h-3.5" /> : <Download className="w-3.5 h-3.5" />}
        </button>
        <span className="text-xs t-sub w-9 text-right tabular-nums hidden sm:inline">
          {fmtTime(track.duration)}
        </span>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setMenuTrack(track);
          }}
          title="More"
          aria-label={`More options for ${track.title}`}
          className="p-1.5 rounded-full t-sub"
        >
          <EllipsisVertical className="w-4 h-4" />
        </button>
      </div>
    );
  };

  const renderQueueRow = (track: Track) => {
    const at = queueIds.indexOf(track.id);
    return renderTrackRow(track, at, () => (target ? playCustomQueue(queueIds, queueLabel, track.id) : goToIndex(at, true)));
  };

  if (loading) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-6 p-6">
        <div className="relative flex items-center justify-center w-28 h-28">
          <span className="absolute inset-0 rounded-full border accent-border ripple-pulse" />
          <span className="absolute inset-0 rounded-full border accent-border ripple-pulse-delay" />
          <span
            className="absolute inset-1 rounded-full border-2 border-transparent orbit-spin"
            style={{ borderTopColor: activeTheme.accent, borderRightColor: activeTheme.accentBorder }}
          />
          <img
            src={activeTheme.logo}
            alt="Dhwani"
            className="relative w-16 h-16 rounded-2xl object-cover border accent-border shadow-2xl"
          />
        </div>

        <div className="flex flex-col items-center gap-3 w-52 text-center">
          <div className="flex items-end gap-1 h-5" aria-hidden="true">
            <span className="w-1 rounded-full bar1" style={{ background: activeTheme.accent }} />
            <span className="w-1 rounded-full bar2" style={{ background: activeTheme.accentText }} />
            <span className="w-1 rounded-full bar3" style={{ background: activeTheme.accent }} />
            <span className="w-1 rounded-full bar4" style={{ background: activeTheme.accentText }} />
            <span className="w-1 rounded-full bar2" style={{ background: activeTheme.accent }} />
          </div>
          <div>
            <div className="text-base font-bold tracking-tight t-main">Dhwani</div>
            <p className="text-xs t-sub mt-0.5">Tuning your sound realm…</p>
          </div>
          <div className="w-full h-1 rounded-full bg-white/10 overflow-hidden">
            <div className="h-full w-1/3 rounded-full accent-bg load-slide" />
          </div>
        </div>
      </div>
    );
  }

  const profileButton = mySpace && (
    <button
      type="button"
      data-tour="profile"
      onClick={() => {
        void refreshSpaces();
        setPickingSpace(true);
      }}
      title={`${mySpace.name}: switch space`}
      aria-label={`${mySpace.name}: switch space`}
      className="rounded-full shrink-0"
    >
      <SpaceAvatar space={mySpace} size={36} />
    </button>
  );

  return (
    <div className="min-h-screen pb-28 xl:pb-8">
      <audio
        ref={audioRef}
        onSeeked={() => {
          reportSoon();
          showPosition();
        }}
        onPlaying={() => {
          streamFailuresRef.current = 0;
          showPosition();
        }}
        onPlay={() => {
          setBlocked(false);
          // Immediately release hardware mic tracks when music starts playing
          isPlayingRef.current = true;
          if (!audioRef.current?.paused) keepAlive(true);
          if (!audioRef.current?.paused) setIsPlaying(true); // the phone itself may resume it, such as after a call
          tapRef.current = null; // however it was started, playing ends a tap
          setTapping(false);
          wakeActiveRef.current = false;
          setWakeActive(false);
          if (wakeTimerRef.current) window.clearTimeout(wakeTimerRef.current);
          stopRecognitionRef.current();
          openHandsFreeRef.current();
          // Count each song once per start, however it was started (resuming doesn't count)
          if (loadedIdRef.current !== null && !playCountedRef.current) {
            playCountedRef.current = true;
            remember("play", loadedIdRef.current);
          }
        }}
        onPause={() => {
          // Resume wake listening when playback is paused (ignore brief ended transition)
          const audio = audioRef.current;
          if (!audio || audio.ended || !audio.paused) return;
          if (audio.error) return; // the song broke off, which also reports a pause: onStreamTrouble carries on
          // Nobody asked for this pause: closing the microphone as the screen locked caused it
          // Shorter on Android: a pause that comes later is another app starting its own sound
          const micWindow = "audioSession" in navigator ? 3000 : 1500;
          const byMic = isPlayingRef.current && document.hidden && Date.now() - micClosedAtRef.current < micWindow;
          if (byMic) {
            micClosedAtRef.current = 0; // only once
            audio.play().catch(() => {
              isPlayingRef.current = false;
              setIsPlaying(false);
            });
            return;
          }
          isPlayingRef.current = false;
          setIsPlaying(false); // a call or another app may have paused it
          if (wakeModeRef.current && !document.hidden) {
            window.setTimeout(() => {
              const playing = isPlayingRef.current || Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
              if (!playing && wakeModeRef.current && !document.hidden && !recRef.current && !localRecorderRef.current) {
                startMicRef.current(true);
              }
            }, 400);
          }
        }}
        onError={() => void onStreamTrouble()}
        onWaiting={() => void onStreamTrouble()}
        onStalled={() => void onStreamTrouble()}
        onTimeUpdate={() => {
          setPosition(audioRef.current?.currentTime || 0);
          checkSleep();
        }}
        onLoadedMetadata={() => {
          setDuration(audioRef.current?.duration || currentTrack?.duration || 0);
          showPosition();
        }}
        onEnded={() => {
          if (sleepTimerRef.current === "song") {
            isPlayingRef.current = false;
            setSleepTimer(null);
            goToIndex(queueIndex + 1, false); // ready to carry on tomorrow
            setStatusMsg("Sleep timer: music stopped");
            return;
          }
          if (repeatOne) {
            restartIfCurrent(currentTrack?.id);
            return;
          }
          const hasNext = queueIndex + 1 < queueIds.length;
          goToIndex(queueIndex + 1, true);
          if (!hasNext && wakeModeRef.current && !document.hidden) {
            window.setTimeout(() => {
              const playing = Boolean(audioRef.current && !audioRef.current.paused && !audioRef.current.ended);
              if (!playing && wakeModeRef.current && !document.hidden && !recRef.current && !localRecorderRef.current) {
                startMicRef.current(true);
              }
            }, 450);
          }
        }}
      />

      <div className="max-w-6xl mx-auto px-3.5 sm:px-6 space-y-4">
        {/* Top Bar: Theme-tinted Dha-Ripple Logo + Omnibar + Time Theme Controls */}
        <header ref={noteHeaderHeight} className="app-header flex flex-col lg:flex-row lg:items-center gap-3 pt-3.5 sm:pt-5 pb-2 -mb-2">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <img
                src={activeTheme.logo}
                alt="Dhwani"
                className="w-10 h-10 max-[359px]:w-8 max-[359px]:h-8 shrink-0 rounded-xl object-cover border accent-border shadow-md"
              />
              <div className="min-w-0">
                <h1 className="text-base font-bold tracking-tight t-main leading-none">Dhwani</h1>
                <div className="text-xs accent-text mt-1 truncate">
                  {/* On narrow phones the lit clock button already says it's automatic */}
                  {activeTheme.label} {autoTheme && <span className="max-[399px]:hidden">· Auto </span>}· {clockLabel}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
            {/* Compact Theme Pills */}
            <div className="flex items-center gap-1 max-[359px]:gap-0 glass rounded-full p-1 text-xs">
              <button
                type="button"
                onClick={() => {
                  setAutoTheme(true);
                  setThemeId(themeForHour(new Date().getHours()));
                }}
                title="Auto switch by time"
                className={`px-2 py-1 rounded-full flex items-center gap-1 transition ${
                  autoTheme ? "glass-strong accent-text font-semibold" : "t-sub"
                }`}
              >
                <Clock className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Auto</span>
              </button>
              {(Object.keys(THEMES) as TimeThemeId[]).map((id) => {
                const pal = THEMES[id];
                const selected = !autoTheme && themeId === id;
                return (
                  <button
                    key={id}
                    type="button"
                    title={`${pal.label} (${pal.range})`}
                    onClick={() => {
                      setAutoTheme(false);
                      setThemeId(id);
                    }}
                    className={`w-6 h-6 rounded-full flex items-center justify-center transition ${
                      selected ? "ring-2 ring-white/80" : "opacity-75 hover:opacity-100"
                    }`}
                  >
                    <span className="w-3.5 h-3.5 rounded-full" style={{ background: pal.dot }} />
                  </button>
                );
              })}
            </div>
            <span className="lg:hidden contents">{profileButton}</span>
            </div>
          </div>

          {/* Signature "Hey Dhwani" Floating Omnibar */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              // Pressing Enter runs offline Fuse.js fuzzy search; Ask AI button & voice run AI DJ.
              runNormalSearch();
            }}
            data-tour="search"
            className="flex-1 lg:min-w-0 glass-strong rounded-full px-3 py-1.5 flex items-center gap-2 shadow-lg"
          >
            <img src={activeTheme.logo} alt="" className="w-6 h-6 rounded-full object-cover border accent-border shrink-0" />
            <input
              type="text"
              value={commandText}
              onChange={(e) => setCommandText(e.target.value)}
              placeholder='Search song / hero / composer — or ask AI…'
              className="flex-1 min-w-0 bg-transparent text-xs sm:text-sm t-main placeholder:opacity-50 outline-none"
            />
            <button
              type="button"
              onClick={() => runNormalSearch()}
              title="Search & filter library (typo-tolerant: song, hero, composer, movie, singer)"
              className="w-8 h-8 rounded-full glass t-main hover:opacity-80 flex items-center justify-center shrink-0 transition cursor-pointer"
            >
              <Search className="w-4 h-4" />
            </button>
            <button
              type="button"
              data-tour="mic"
              onClick={tapToTalk}
              title={tapping ? "Cancel" : wakeActive ? "Listening for your command…" : 'Say "Hey Dhwani" or tap to speak'}
              className={`relative w-8 h-8 rounded-full flex items-center justify-center shrink-0 transition cursor-pointer ${
                wakeActive || tapping
                  ? "bg-rose-600 text-white mic-glow"
                  : "glass t-main hover:opacity-80"
              }`}
            >
              {wakeActive || tapping ? (
                <>
                  <span className="absolute inset-0 rounded-full border border-rose-400/70 ripple-pulse pointer-events-none" />
                  <span className="flex items-end gap-0.5 h-3.5" aria-hidden="true">
                    <span className="w-0.5 rounded-full bg-white bar1" />
                    <span className="w-0.5 rounded-full bg-white bar2" />
                    <span className="w-0.5 rounded-full bg-white bar3" />
                  </span>
                </>
              ) : (
                <Mic className="w-4 h-4" />
              )}
            </button>
            {voiceReady && wakeMode && (
              <button
                type="button"
                role="switch"
                aria-checked={handsFree}
                aria-label="Hey Dhwani during songs"
                onClick={toggleHandsFree}
                title={`"Hey Dhwani" during songs: ${handsFree ? "on" : "off"}`}
                className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 transition ${
                  handsFree ? "glass accent-border accent-text" : "glass t-sub"
                }`}
              >
                {handsFree ? <Ear className="w-4 h-4" /> : <EarOff className="w-4 h-4" />}
              </button>
            )}
            <button
              type="button"
              onClick={() => setDjVoiceOn((v) => !v)}
              title="Toggle DJ voice"
              className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 transition ${
                djVoiceOn ? "glass accent-border accent-text" : "glass t-sub"
              }`}
            >
              {djVoiceOn ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
            </button>
            <button
              type="button"
              onClick={() => handleCommand()}
              disabled={aiLoading}
              className="px-3.5 py-1.5 rounded-full accent-bg text-xs font-semibold shrink-0 hidden sm:inline-flex items-center gap-1.5 disabled:opacity-90 transition cursor-pointer"
            >
              {aiLoading ? (
                <>
                  <span className="flex items-end gap-0.5 h-3.5" aria-hidden="true">
                    <span className="w-0.5 rounded-full bar1" style={{ background: "currentColor" }} />
                    <span className="w-0.5 rounded-full bar2" style={{ background: "currentColor" }} />
                    <span className="w-0.5 rounded-full bar3" style={{ background: "currentColor" }} />
                    <span className="w-0.5 rounded-full bar4" style={{ background: "currentColor" }} />
                  </span>
                  <span>Curating…</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Ask AI</span>
                </>
              )}
            </button>
          </form>

          {/* Desktop Navigation Pill */}
          <nav className="hidden xl:flex items-center gap-1 glass-strong rounded-full p-1 shrink-0">
            {NAV_ITEMS.map(([id, label, Icon]) => {
              const act = view === id;
              return (
                <button
                  key={id}
                  type="button"
                  title={label}
                  data-tour={`nav-${id}`}
                  onClick={() => setView(id)}
                  className={`px-3 py-1.5 rounded-full text-xs font-medium flex items-center gap-1.5 transition ${
                    act ? "accent-bg font-semibold" : "t-sub hover:opacity-100"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span className={act ? "" : "sr-only"}>{label}</span>
                </button>
              );
            })}
          </nav>
          <span className="max-lg:hidden shrink-0">{profileButton}</span>
        </header>

        <UpdateNotice />
        <AppUpdate offline={laptopOffline} />

        {canChooseScope && (view === "stage" || view === "realms") && (
          <ScopeSwitch scope={scope} onChange={changeScope} label="Songs to show and search" />
        )}

        {elsewhere && !aiLoading && (
          <div role="status" className="glass accent-border rounded-2xl px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-2">
            <span className="t-main">
              “{elsewhere.text}” isn&apos;t in your space, but All songs has {elsewhere.count}.
            </span>
            <button
              type="button"
              onClick={() => {
                const { text } = elsewhere;
                changeScope("all");
                void handleCommand(text, "all");
              }}
              className="px-3 py-1.5 rounded-full accent-bg font-semibold"
            >
              Play from All songs
            </button>
            <button type="button" onClick={() => setElsewhere(null)} className="px-3 py-1.5 rounded-full glass t-sub">
              Not now
            </button>
          </div>
        )}

        {/* Visible Last Voice Transcript Chip (keeps input box clean while showing exact search) */}
        {lastVoiceHeard && (
          <div className="glass accent-border rounded-2xl px-3.5 py-2 text-xs flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <Mic className="w-3.5 h-3.5 accent-text shrink-0" />
              <span className="t-sub shrink-0">You said:</span>
              <span className="t-main font-medium truncate">"{lastVoiceHeard.raw}"</span>
              {lastVoiceHeard.corrected &&
                lastVoiceHeard.corrected.toLowerCase() !== lastVoiceHeard.raw.toLowerCase() && (
                  <>
                    <span className="accent-text shrink-0">→</span>
                    <span className="accent-text font-semibold truncate">
                      "{lastVoiceHeard.corrected}"
                    </span>
                  </>
                )}
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => setCommandText(lastVoiceHeard.corrected || lastVoiceHeard.raw)}
                className="px-2 py-0.5 rounded-full glass t-sub hover:opacity-100 text-[11px]"
              >
                Edit
              </button>
              <button
                type="button"
                onClick={() => setLastVoiceHeard(null)}
                className="t-sub hover:opacity-100"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        {guess && (
          <div role="alert" className="glass accent-border rounded-2xl px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-2">
            <span className="t-main font-medium">
              {guess.missing && `${guess.missing} isn't in your library. `}Did you mean…?
            </span>
            {guess.options.map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => acceptGuess(guess, name)}
                className="px-3 py-1.5 rounded-full accent-bg font-semibold"
              >
                {name}
              </button>
            ))}
            <button type="button" onClick={dismissGuess} className="px-3 py-1.5 rounded-full glass t-sub">
              None of these
            </button>
          </div>
        )}

        {/* Status Toast (hidden while AI loading to avoid duplicate loaders) */}
        {statusMsg && !aiLoading && (
          <div className="glass rounded-full px-3.5 py-1.5 text-xs accent-text flex items-center justify-between gap-2">
            <span className="truncate">{statusMsg}</span>
            <button type="button" onClick={() => setStatusMsg("")} className="t-sub">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Shimmering Hero Loading Card while AI generates playlist */}
        {aiLoading && view === "stage" && (
          <div className="glass accent-border rounded-3xl p-4 sm:p-5 flex items-center gap-4">
            <div className="w-16 h-16 sm:w-20 sm:h-20 rounded-2xl bg-white/10 shimmer shrink-0 flex items-center justify-center">
              <span className="flex items-end gap-1 h-7">
                <span className="w-1 rounded-full bar1" style={{ background: activeTheme.accent }} />
                <span className="w-1 rounded-full bar2" style={{ background: activeTheme.accentText }} />
                <span className="w-1 rounded-full bar3" style={{ background: activeTheme.accent }} />
                <span className="w-1 rounded-full bar4" style={{ background: activeTheme.accentText }} />
              </span>
            </div>
            <div className="flex-1 min-w-0 space-y-2">
              <div className="text-xs sm:text-sm font-semibold accent-text">Dhwani AI DJ is building your mix…</div>
              <div className="h-2.5 w-3/4 rounded-full bg-white/10 shimmer" />
              <div className="h-2 w-1/2 rounded-full bg-white/10 shimmer" />
            </div>
          </div>
        )}

        {target && (
          <RemotePanel
            device={target}
            track={trackMap.get(target.track_id ?? -1) ?? null}
            fallbackArt={activeTheme.logo}
            onCommand={control}
            onChangeDevice={() => setPickingDevice(true)}
            onPlayHere={() => {
              control({ action: "hand_over" });
              setStatusMsg(`Bringing the music from ${target.name}…`);
            }}
            onDisconnect={() => {
              setTarget(null);
              setStatusMsg(`Stopped controlling ${target.name}`);
            }}
          />
        )}

        {/* VIEW 1: HERO SOUND STAGE */}
        {view === "stage" && inApp && !loading && laptopOffline && !tracks.length && <AppWelcome onAdd={() => setView("add")} />}
        {view === "stage" && noSongs && (
          <Welcome
            onAdded={refreshLibrary}
            onAddLink={() => {
              localStorage.setItem("dhwani_add_way", "link");
              setView("add");
            }}
          />
        )}
        {view === "stage" && !noSongs && !loading && tracks.length > 0 && spaceTracks.length === 0 && scope === "space" && (
          <section className="glass rounded-3xl p-5 space-y-3">
            <h2 className="text-base font-bold t-main">This space has no songs yet</h2>
            <p className="text-sm t-sub">Pick the ones you like from All songs, or start with everything and remove what you don&apos;t like.</p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  changeScope("all");
                  setView("realms");
                }}
                className="px-4 py-2 rounded-full accent-bg text-xs font-semibold"
              >
                Pick from All songs
              </button>
              {!laptopOffline && (
                <button
                  type="button"
                  onClick={() => void changeSpaceSongs(laptopTracks.map((t) => t.id), true, "All songs are in your space now")}
                  className="px-4 py-2 rounded-full glass text-xs t-main"
                >
                  Add all {laptopTracks.length} songs
                </button>
              )}
              <button type="button" onClick={() => setView("add")} className="px-4 py-2 rounded-full glass text-xs t-main">
                Add new songs
              </button>
            </div>
          </section>
        )}
        {view === "stage" && !noSongs && !(inApp && laptopOffline && !tracks.length) && (
          <main className="stage-grid">
            {currentTrack && !target && (
              <section data-tour="player" className="relative rounded-3xl overflow-hidden border border-white/10 shadow-2xl">
                <img
                  src={heroArt}
                  alt=""
                  className="absolute inset-0 w-full h-full object-cover opacity-35 blur-2xl scale-110 pointer-events-none"
                />
                <div className="relative bg-black/50 p-4 sm:p-6 flex flex-col sm:flex-row items-center gap-5">
                  <img
                    src={currentTrack.cover_url || heroArt}
                    alt={currentTrack.title}
                    className="w-40 h-40 sm:w-44 sm:h-44 rounded-2xl object-cover shadow-2xl border border-white/20 shrink-0"
                  />
                  <div className="flex-1 min-w-0 w-full space-y-3 text-center sm:text-left">
                    <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2.5">
                      <span className="px-2.5 py-0.5 rounded-full bg-black/40 border border-white/15 text-xs accent-text font-medium">
                        {aiBanner ? aiBanner.title : queueLabel}
                      </span>
                      <div className="flex items-end gap-1 h-4">
                        <span className={`w-1 rounded-full bar1 ${isPlaying ? "" : "paused-bar"}`} style={{ background: activeTheme.accent }} />
                        <span className={`w-1 rounded-full bar2 ${isPlaying ? "" : "paused-bar"}`} style={{ background: activeTheme.accentText }} />
                        <span className={`w-1 rounded-full bar3 ${isPlaying ? "" : "paused-bar"}`} style={{ background: activeTheme.accent }} />
                        <span className={`w-1 rounded-full bar4 ${isPlaying ? "" : "paused-bar"}`} style={{ background: activeTheme.accentText }} />
                      </div>
                      <span className="text-xs text-white/70">
                        {playingOffline ? "Offline Cache" : "Streaming"}
                      </span>
                    </div>

                    <div>
                      <h2 className="text-xl sm:text-2xl font-bold text-white truncate">{currentTrack.title}</h2>
                      <p className="text-xs sm:text-sm text-white/75 mt-0.5">
                        {creditsOf(currentTrack)} · {currentTrack.category} · <span className="accent-text">{currentTrack.mood}</span> · {currentTrack.language}
                      </p>
                    </div>

                    {/* Seek Bar */}
                    <SeekBar duration={duration} onSeek={seekTo} />

                    {/* Transport Controls */}
                    <div ref={setPlayerControls} className="flex flex-wrap items-center justify-center sm:justify-between gap-3 pt-1">
                      <div className="flex items-center gap-2.5">
                        <button
                          type="button"
                          onClick={() => goToIndex(queueIndex - 1, true)}
                          className="w-10 h-10 rounded-full bg-black/45 border border-white/20 text-white flex items-center justify-center hover:bg-black/65"
                          title="Previous"
                        >
                          <SkipBack className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={togglePlay}
                          className="w-12 h-12 rounded-full accent-bg flex items-center justify-center shadow-lg"
                          title={isPlaying ? "Pause" : "Play"}
                        >
                          {isPlaying ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 ml-0.5" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => goToIndex(queueIndex + 1, true)}
                          className="w-10 h-10 rounded-full bg-black/45 border border-white/20 text-white flex items-center justify-center hover:bg-black/65"
                          title="Next"
                        >
                          <SkipForward className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={shuffleCurrentQueue}
                          className="px-3 h-10 rounded-full bg-black/45 border border-white/20 text-white text-xs font-medium flex items-center gap-1.5 hover:bg-black/65"
                          title="Unique Reshuffle"
                        >
                          <Shuffle className="w-3.5 h-3.5" />
                          Shuffle
                        </button>
                        <button
                          type="button"
                          aria-pressed={repeatOne}
                          onClick={() => changeRepeat(!repeatOne)}
                          className={`w-10 h-10 rounded-full bg-black/45 border flex items-center justify-center hover:bg-black/65 ${
                            repeatOne ? "accent-border accent-text" : "border-white/20 text-white"
                          }`}
                          title="Repeat this song"
                        >
                          <Repeat1 className="w-4 h-4" />
                        </button>
                      </div>

                      <div className="flex flex-wrap items-center justify-center gap-2">
                        <SleepTimerButton timer={sleepTimer} onChoose={chooseSleep} />
                        {!laptopOffline && (
                          <button
                            type="button"
                            onClick={() => setPickingDevice(true)}
                            title="Play on another device"
                            className={`w-9 h-9 rounded-full bg-black/45 border border-white/20 flex items-center justify-center ${
                              hasOthers ? "accent-text" : "text-white/80"
                            }`}
                          >
                            <MonitorSpeaker className="w-4 h-4" />
                          </button>
                        )}
                        {canSetVolume && (
                          <button
                            type="button"
                            role="switch"
                            aria-checked={evenVolume}
                            aria-label="Even volume"
                            onClick={() => {
                              localStorage.setItem("dhwani_even_volume", evenVolume ? "0" : "1");
                              setEvenVolume(!evenVolume);
                              setStatusMsg(evenVolume ? "Even volume is off" : "Even volume is on: loud songs play a little quieter");
                            }}
                            title={`Even volume: ${evenVolume ? "on" : "off"}`}
                            className={`w-9 h-9 rounded-full bg-black/45 border border-white/20 flex items-center justify-center ${
                              evenVolume ? "accent-text" : "text-white/80"
                            }`}
                          >
                            <AudioLines className="w-4 h-4" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleToggleLike(currentTrack.id)}
                          className={`w-9 h-9 rounded-full bg-black/45 border border-white/20 flex items-center justify-center ${
                            currentTrack.liked ? "accent-text" : "text-white/80"
                          }`}
                        >
                          <Heart className="w-4 h-4" fill={currentTrack.liked ? "currentColor" : "none"} />
                        </button>
                        <div className="hidden sm:flex items-center gap-2 bg-black/40 border border-white/15 rounded-full px-2.5 py-1.5">
                          <button type="button" onClick={() => setMuted((m) => !m)} className="text-white/85">
                            {muted || volume === 0 ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                          </button>
                          <input
                            type="range"
                            min={0}
                            max={1}
                            step={0.02}
                            value={muted ? 0 : volume}
                            onChange={(e) => {
                              setMuted(false);
                              setVolume(Number(e.target.value));
                            }}
                            className="w-20 h-1 dhwani-range cursor-pointer"
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            )}

            {currentTrack && !target && (
              <LyricsPanel
                track={currentTrack}
                playing={playingCopy}
                onSeek={seekTo}
                onEdit={correctLyrics}
                art={currentTrack.cover_url || heroArt}
                duration={duration}
                isPlaying={isPlaying}
                onTogglePlay={togglePlay}
                onPrevious={() => goToIndex(queueIndex - 1, true)}
                onNext={() => goToIndex(queueIndex + 1, true)}
              />
            )}

            {/* Mixes from what you play */}
            {mixes.length > 0 && (
              <section className="space-y-2.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider t-sub">Your mixes</h3>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {mixes.map((m) => (
                    <button
                      key={m.key}
                      type="button"
                      onClick={() => playCustomQueue(m.tracks.map((t) => t.id), m.label)}
                      className="group relative rounded-2xl overflow-hidden h-24 text-left border border-white/10 hover:border-white/30 transition"
                    >
                      <img
                        src={m.tracks[0].cover_url || activeTheme.logo}
                        alt=""
                        className="w-full h-full object-cover opacity-65 group-hover:scale-105 transition duration-300"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/35 to-transparent p-3 flex flex-col justify-end">
                        <div className="text-sm font-bold text-white">{m.label}</div>
                        <div className="text-xs text-white/75">
                          {m.tracks.length} songs · {m.sub}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            )}

            {/* Quick Mood / AI Scene Portals */}
            <section className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider t-sub">Sound Realms</h3>
                <span className="text-xs t-sub">
                  {voiceReady ? "Local Whisper ready" : "Browser voice ready"} · {" "}
                  {ollamaOnline ? "Ollama ready" : "Smart local matching ready"} · {shownTracks.length} songs
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {SCENE_CARDS.map((s) => (
                  <button
                    key={s.key}
                    type="button"
                    onClick={() => handleCommand(s.prompt)}
                    className="group relative rounded-2xl overflow-hidden h-24 text-left border border-white/10 hover:border-white/30 transition"
                  >
                    <img src={s.cover} alt={s.label} className="w-full h-full object-cover opacity-65 group-hover:scale-105 transition duration-300" />
                    <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/35 to-transparent p-3 flex flex-col justify-end">
                      <div className="text-sm font-bold text-white">{s.label}</div>
                      <div className="text-xs text-white/75">{s.sub}</div>
                    </div>
                  </button>
                ))}
              </div>
            </section>

            {/* Unique Non-Repeating Queue */}
            <section data-tour="next" className="glass rounded-3xl p-4 space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold t-main">
                  Up Next — {queueLabel} <span className="text-xs t-sub font-normal">({queueIndex + 1}/{queueIds.length} · No repeats)</span>
                </h3>
                <button
                  type="button"
                  onClick={() => playCustomQueue(shownTracks.map((t) => t.id), canChooseScope && scope === "space" ? "My space" : "All Songs", undefined, true)}
                  className="text-xs accent-text font-medium hover:underline"
                >
                  Shuffle All {shownTracks.length}
                </button>
              </div>
              {nextTracks.length > 1 && <MoveHint />}
              <div className="-mx-2 px-2 space-y-0.5 max-h-[380px] overflow-y-auto overflow-x-hidden no-scrollbar">
                {currentTrack && renderQueueRow(currentTrack)}
                <SortableList items={nextTracks.map((t) => ({ id: t.id, row: renderQueueRow(t) }))} onMove={moveNext} className="space-y-0.5" />
              </div>
            </section>
          </main>
        )}

        {/* VIEW 2: REALMS / CATEGORY, ARTIST, MOOD & LANGUAGE BROWSER */}
        {view === "realms" && (
          <main className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex flex-wrap gap-1 glass rounded-full p-1">
                {(
                  [
                    ["category", "Category"],
                    ["artist", "Artist"],
                    ["mood", "Mood"],
                    ["language", "Language"],
                  ] as const
                ).map(([g, label]) => (
                  <button
                    key={g}
                    type="button"
                    onClick={() => {
                      setFilterGroup(g);
                      setFilterValue("");
                    }}
                    className={`px-3 py-1 rounded-full text-xs font-medium transition ${
                      filterGroup === g ? "accent-bg font-semibold" : "t-sub hover:opacity-100"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setLikedOnly((v) => !v)}
                  className={`px-3 py-1.5 rounded-full text-xs flex items-center gap-1.5 glass ${
                    likedOnly ? "accent-border accent-text font-semibold" : "t-sub"
                  }`}
                >
                  <Heart className="w-3.5 h-3.5" fill={likedOnly ? "currentColor" : "none"} />
                  Liked
                </button>
                <button
                  type="button"
                  onClick={() =>
                    playCustomQueue(
                      filteredTracks.map((t) => t.id),
                      filterValue || (likedOnly ? "Liked Songs" : "Filtered Mix"),
                      undefined,
                      true
                    )
                  }
                  className="px-3.5 py-1.5 rounded-full accent-bg text-xs font-semibold flex items-center gap-1.5"
                >
                  <Shuffle className="w-3.5 h-3.5" />
                  Shuffle ({filteredTracks.length})
                </button>
              </div>
            </div>

            {/* Search + Scope Filter Pills + Add Custom Tag */}
            <div className="space-y-2">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div className="sm:col-span-2 glass rounded-full px-3.5 py-2 flex items-center gap-2">
                  <Search className="w-4 h-4 t-sub shrink-0" />
                  <input
                    type="text"
                    value={searchText}
                    onChange={(e) => setSearchText(e.target.value)}
                    placeholder="Filter song, hero (e.g. prabhos), composer, movie, singer…"
                    className="w-full bg-transparent text-xs sm:text-sm t-main outline-none"
                  />
                  {searchText && (
                    <button
                      type="button"
                      onClick={() => setSearchText("")}
                      title="Clear search"
                      className="t-sub hover:opacity-100 shrink-0"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>
                {(filterGroup === "category" || filterGroup === "mood") && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      addCustomTag(filterGroup);
                    }}
                    className="glass rounded-full px-3 py-1.5 flex items-center gap-2"
                  >
                    <input
                      type="text"
                      value={newTagName}
                      onChange={(e) => setNewTagName(e.target.value)}
                      placeholder={`+ New ${filterGroup}`}
                    className="flex-1 min-w-0 bg-transparent text-xs t-main outline-none"
                  />
                  <button type="submit" className="w-6 h-6 rounded-full accent-bg flex items-center justify-center shrink-0">
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                  </form>
                )}
              </div>

              {/* Search Scope Filter Pills */}
              <div className="flex flex-wrap items-center gap-1.5">
                {SEARCH_SCOPES.map((sc) => {
                  const act = searchScope === sc.id;
                  return (
                    <button
                      key={sc.id}
                      type="button"
                      onClick={() => setSearchScope(sc.id)}
                      className={`px-3 py-1 rounded-full text-xs font-medium transition cursor-pointer ${
                        act ? "accent-bg font-semibold" : "glass t-sub hover:opacity-100"
                      }`}
                    >
                      {sc.label}
                    </button>
                  );
                })}
                {searchText.trim() && (
                  <span className="text-xs t-sub ml-1">
                    {filteredTracks.length} match{filteredTracks.length === 1 ? "" : "es"}
                    {searchResults.fuzzyUsed ? " (fuzzy)" : ""}
                  </span>
                )}
              </div>
            </div>

            {/* Bento Filter Cards */}
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
              {groupItems.slice(0, 16).map((item) => {
                const act = filterValue === item.name;
                return (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => setFilterValue(act ? "" : item.name)}
                    className={`glass rounded-2xl p-3 text-left transition ${
                      act ? "accent-border" : "row-hover"
                    }`}
                  >
                    <div className={`text-sm font-semibold truncate ${act ? "accent-text" : "t-main"}`}>{item.name}</div>
                    <div className="text-xs t-sub mt-0.5">{item.count} tracks</div>
                  </button>
                );
              })}
            </div>

            {/* Matching Song List */}
            <div className="glass rounded-3xl p-4 space-y-1">
              {filteredTracks.map((t, idx) =>
                renderTrackRow(t, idx, () =>
                  playCustomQueue(
                    filteredTracks.map((x) => x.id),
                    filterValue || "Library",
                    t.id,
                    false
                  )
                )
              )}
              {!filteredTracks.length && (
                <div className="text-center py-8 text-xs t-sub space-y-3">
                  <p>{scope === "space" && canChooseScope ? "No songs in your space match that." : "No songs match that filter."}</p>
                  {scope === "space" && canChooseScope && (
                    <button type="button" onClick={() => changeScope("all")} className="px-4 py-2 rounded-full glass t-main">
                      Look in All songs
                    </button>
                  )}
                </div>
              )}
            </div>
          </main>
        )}

        {view === "playlists" && (
          <PlaylistsView
            playlists={playlists}
            trackMap={trackMap}
            queueCount={queueIds.length}
            queueLabel={queueLabel}
            readOnly={laptopOffline}
            onPlay={(p, startId, shuffle) => {
              playCustomQueue(p.track_ids.filter((id) => trackMap.has(id)), p.name, startId, shuffle);
            }}
            onSaveQueue={(name) => createPlaylist(name, queueIds)}
            onDelete={deletePlaylist}
            onMoveTrack={(p, id, targetId) =>
              void setPlaylistTracks(p, moveTo(p.track_ids, id, targetId), `Moved ${trackMap.get(id)?.title ?? "the song"}`)
            }
            onRemoveTrack={(p, id) =>
              setPlaylistTracks(p, p.track_ids.filter((x) => x !== id), `Removed from ${p.name}`)
            }
          />
        )}

        {view === "add" &&
          (laptopOffline ? (
            <AddAway
              tracks={tracks}
              link={sharedLink}
              onChanged={() => {
                showOwnTracks();
                void refreshCacheInfo();
              }}
            />
          ) : (
            <AddSongsView onAdded={noSongs ? refreshLibrary : refreshTracks} onUndoTrim={undoTrim} link={sharedLink} />
          ))}

        {(view === "add" || view === "offline") && (
          <WaitingSongs
            offline={laptopOffline}
            problem={waitingProblem}
            onChanged={() => {
              showOwnTracks();
              void refreshCacheInfo();
            }}
          />
        )}

        {inApp && (view === "add" || view === "offline") && <ThisPhone onShare={() => setSharing(true)} />}

        {/* VIEW 3: OFFLINE STORAGE & DEVICE SYNC */}
        {view === "offline" && (
          <main className="space-y-4">
            <section className="glass rounded-3xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold t-main">Offline Playback &amp; Cache</h2>
                  <p className="text-xs t-sub mt-0.5">
                    Save songs on your phone or tablet to listen anywhere with your laptop turned off.
                  </p>
                </div>
                <span className="px-3 py-1 rounded-full glass accent-text text-xs font-semibold">
                  {keptTracks.filter((t) => cachedUrls.has(t.stream_url)).length} / {keptTracks.length} Cached
                </span>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={keepAll}
                onClick={toggleKeepAll}
                className="w-full rounded-2xl bg-black/25 border border-white/10 px-4 py-3 flex items-center justify-between gap-3 text-left"
              >
                <span className="min-w-0">
                  <span className="block text-sm font-semibold t-main">
                    {canChooseScope && keepScope === "space" ? "Keep my space's songs on this device" : "Keep all songs on this device"}
                  </span>
                  <span className="block text-xs t-sub mt-0.5">
                    At home, saves every song and any you add later. Keep Dhwani open the first time.
                  </span>
                </span>
                <span
                  aria-hidden="true"
                  className={`w-10 h-6 rounded-full p-0.5 shrink-0 transition ${keepAll ? "accent-bg" : "bg-white/15"}`}
                >
                  <span className={`block w-5 h-5 rounded-full bg-white transition-transform ${keepAll ? "translate-x-4" : ""}`} />
                </span>
              </button>
              {canChooseScope && (
                <div className="flex flex-wrap items-center gap-2 text-xs t-sub">
                  Songs to save:
                  <ScopeSwitch
                    scope={keepScope}
                    label="Songs to save on this device"
                    onChange={(next) => {
                      localStorage.setItem("dhwani_keep_scope", next);
                      setKeepScope(next);
                    }}
                  />
                </div>
              )}
              <p className="text-xs t-sub">
                {storageProtected
                  ? "Protected: this device won't clear saved songs by itself when space runs low."
                  : "Not protected: this device may clear saved songs if space runs very low. Installing Dhwani to the home screen helps."}
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div className="rounded-2xl bg-black/25 border border-white/10 p-3.5">
                  <div className="t-sub">Full Library Size</div>
                  <div className="text-lg font-bold t-main mt-1">{fmtSize(browse?.total_bytes || 0)}</div>
                </div>
                <div className="rounded-2xl bg-black/25 border border-white/10 p-3.5">
                  <div className="t-sub">Browser Storage Used</div>
                  <div className="text-lg font-bold accent-text mt-1">{storageInfo.usageMB} MB</div>
                </div>
                <div className="rounded-2xl bg-black/25 border border-white/10 p-3.5">
                  <div className="t-sub">Available Quota</div>
                  <div className="text-lg font-bold t-main mt-1">{storageInfo.quotaMB ? `${(storageInfo.quotaMB / 1024).toFixed(1)} GB` : "Dynamic"}</div>
                </div>
              </div>

              {cachingProgress && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs accent-text">
                    <span>Downloading offline…</span>
                    <span>{cachingProgress.done} / {cachingProgress.total}</span>
                  </div>
                  <div className="h-2 rounded-full bg-white/10 overflow-hidden">
                    <div
                      className="h-full accent-bg transition-all"
                      style={{ width: `${(cachingProgress.done / Math.max(1, cachingProgress.total)) * 100}%` }}
                    />
                  </div>
                </div>
              )}

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={Boolean(cachingProgress)}
                  onClick={() => handleCacheBatch(tracks.filter((t) => t.liked))}
                  className="px-4 py-2 rounded-full glass accent-border accent-text text-xs font-semibold disabled:opacity-50"
                >
                  Cache Liked Songs ({tracks.filter((t) => t.liked).length})
                </button>
                <button
                  type="button"
                  disabled={Boolean(cachingProgress)}
                  onClick={() => handleCacheBatch(keptTracks)}
                  className="px-4 py-2 rounded-full accent-bg text-xs font-semibold disabled:opacity-50"
                >
                  Cache All {keptTracks.length} Songs
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (keepAll) toggleKeepAll(); // or they would all be saved again
                    await clearAudioCache();
                    refreshCacheInfo();
                    setStatusMsg(
                      ownTracks.length
                        ? `Saved songs cleared, except ${ownTracks.length} that your laptop doesn't have yet`
                        : "Offline audio cache cleared"
                    );
                  }}
                  className="px-4 py-2 rounded-full glass t-sub text-xs flex items-center gap-1.5"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Clear Cache
                </button>
              </div>
            </section>

            {!laptopOffline && guessDeviceName(navigator.userAgent, navigator.maxTouchPoints) === "Laptop" && <PhoneSetup />}

            <section hidden={inApp} className="glass rounded-3xl p-4 text-xs t-sub space-y-1.5">
              <div className="font-semibold t-main">Phone &amp; Tablet Setup Notes</div>
              <p>• <strong>Phone / tablet (Safari):</strong> Tap <strong>Share → Add to Home Screen</strong> so offline cache is exempt from Safari&apos;s 7-day purge.</p>
              <p>• <strong>Phone / tablet (Chrome):</strong> Install to Home Screen over HTTPS for offline Service Worker caching &amp; lock-screen controls.</p>
              <p>• <strong>Background play:</strong> Minimizing or locking your screen keeps audio running in the notification bar via Media Session API.</p>
            </section>
          </main>
        )}
      </div>

      {/* Floating Glass Mobile / Tablet Navigation Dock */}
      <div data-dock className="xl:hidden fixed bottom-[max(0.75rem,env(safe-area-inset-bottom))] left-0 right-0 px-4 z-30 pointer-events-none">
        <div className="max-w-md mx-auto glass-strong rounded-3xl p-1.5 flex items-stretch gap-1 shadow-2xl pointer-events-auto">
          {NAV_ITEMS.map(([id, label, Icon]) => {
            const act = view === id;
            return (
              <button
                key={id}
                type="button"
                data-tour={`nav-${id}`}
                onClick={() => setView(id)}
                className={`flex-1 min-w-0 py-2 rounded-2xl text-xs font-medium flex flex-col items-center justify-center gap-1 transition ${
                  act ? "accent-bg font-semibold" : "t-sub"
                }`}
              >
                <Icon className="w-5 h-5" />
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {currentTrack && !target && (
        <FloatingPlayer
          controls={playerControls}
          track={currentTrack}
          art={currentTrack.cover_url || heroArt}
          credits={creditsOf(currentTrack)}
          duration={duration}
          isPlaying={isPlaying}
          onTogglePlay={togglePlay}
          onPrevious={() => goToIndex(queueIndex - 1, true)}
          onNext={() => goToIndex(queueIndex + 1, true)}
          onSeek={seekTo}
          onShowPlayer={() => {
            setView("stage");
            requestAnimationFrame(() => window.scrollTo({ top: 0 }));
          }}
        />
      )}

      {touring && (
        <Tour
          missing={[...(currentTrack && !target ? [] : ["player"]), ...(laptopOffline ? ["add"] : [])]}
          onView={setView}
          onClose={() => {
            markTourSeen(localStorage);
            setTouring(false);
            setView(tourFromRef.current);
          }}
        />
      )}

      {sharing && (
        <ShareDhwani tracks={tracks} spaceTracks={spaceTracks} playlists={playlists} saved={cachedUrls} onClose={() => setSharing(false)} />
      )}
      {takingFrom && (
        <TakeSongs
          key={takingFrom}
          from={takingFrom}
          tracks={tracks}
          onChanged={() => {
            showOwnTracks();
            void refreshCacheInfo();
          }}
          onClose={() => setTakingFrom("")}
        />
      )}

      {pickingSpace && spaces.length > 0 && (
        <SpacePicker
          key={String(spaceLocked)}
          spaces={spaces}
          currentId={currentSpace()}
          songCount={laptopTracks.length}
          offline={laptopOffline}
          locked={spaceLocked}
          onChanged={() => void refreshSpaces()}
          onTour={
            noSongs || !tracks.length
              ? undefined
              : () => {
                  setPickingSpace(false);
                  tourFromRef.current = view;
                  setTouring(true);
                }
          }
          onShare={
            inApp
              ? () => {
                  setPickingSpace(false);
                  setSharing(true);
                }
              : undefined
          }
          onClose={() => setPickingSpace(false)}
        />
      )}

      {pickingDevice && (
        <DevicePicker
          myName={myName}
          others={others}
          targetId={target?.id ?? null}
          trackMap={trackMap}
          onRename={(name) => setMyName(renameDevice(name))}
          onPick={pickDevice}
          onPickThis={() => {
            setPickingDevice(false);
            if (target) control({ action: "hand_over" });
          }}
          onClose={() => setPickingDevice(false)}
        />
      )}

      {menuTrack && (
        <TrackMenu
          title={menuTrack.title}
          subtitle={menuTrack.artist}
          actions={menuActions(menuTrack)}
          onClose={() => setMenuTrack(null)}
        />
      )}

      {playlistTrack && (
        <AddToPlaylistDialog
          track={playlistTrack}
          playlists={playlists}
          onClose={() => setPlaylistTrack(null)}
          onAdd={(p) => {
            void setPlaylistTracks(p, [...p.track_ids, playlistTrack.id], `Added to ${p.name}`);
            setPlaylistTrack(null);
          }}
          onCreate={(name) => {
            void createPlaylist(name, [playlistTrack.id]);
            setPlaylistTrack(null);
          }}
        />
      )}

      {/* Edit Track Tags Modal */}
      {editingTrack && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-strong rounded-3xl p-5 w-full max-w-md max-h-[90vh] overflow-y-auto space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold t-main truncate">Edit details — {editingTrack.title}</h3>
              <button type="button" onClick={() => setEditingTrack(null)} className="t-sub">
                <X className="w-4 h-4" />
              </button>
            </div>
            <button
              type="button"
              disabled={compared.busy}
              onClick={() => void compareTrack(editingTrack)}
              className="px-4 py-2 rounded-full glass text-xs t-main disabled:opacity-50"
            >
              {compared.busy ? "Checking YouTube and Apple…" : "Compare YouTube and Apple"}
            </button>
            {(compared.error || compared.note) && <p role="alert" className="text-xs text-amber-300">{compared.error || compared.note}</p>}
            {compared.options && (
              <DetailOptions
                options={compared.options}
                values={{ title: editTitle, movie: editMovie, music_director: editComposer, singer: editSinger, language: editLanguage }}
                onPick={(field, value) =>
                  ({ title: setEditTitle, movie: setEditMovie, music_director: setEditComposer, singer: setEditSinger, language: setEditLanguage })[field](value)
                }
              />
            )}
            <div className="space-y-3 text-xs">
              {(
                [
                  ["Title", editTitle, setEditTitle],
                  ["Film", editMovie, setEditMovie],
                  ["Language", editLanguage, setEditLanguage],
                ] as const
              ).map(([label, value, set]) => (
                <label key={label} className="block space-y-1">
                  <span className="t-sub">{label}</span>
                  <input
                    value={value}
                    onChange={(e) => set(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 t-main outline-none"
                  />
                </label>
              ))}
              <label className="block space-y-1">
                <span className="t-sub">Category</span>
                <input
                  value={editCat}
                  onChange={(e) => setEditCat(e.target.value)}
                  list="cat-options"
                  className="w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 t-main outline-none"
                />
                <datalist id="cat-options">
                  {(browse?.all_categories || []).map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
              </label>
              <label className="block space-y-1">
                <span className="t-sub">Mood / Activity</span>
                <input
                  value={editMood}
                  onChange={(e) => setEditMood(e.target.value)}
                  list="mood-options"
                  className="w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 t-main outline-none"
                />
                <datalist id="mood-options">
                  {(browse?.all_moods || []).map((m) => (
                    <option key={m} value={m} />
                  ))}
                </datalist>
              </label>
              <label className="block space-y-1">
                <span className="t-sub">Composer (music director)</span>
                <input
                  value={editComposer}
                  onChange={(e) => setEditComposer(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 t-main outline-none"
                />
              </label>
              <label className="block space-y-1">
                <span className="t-sub">Singer</span>
                <input
                  value={editSinger}
                  onChange={(e) => setEditSinger(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-black/30 border border-white/15 t-main outline-none"
                />
              </label>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setEditingTrack(null)} className="px-4 py-2 rounded-full glass text-xs t-sub">
                Cancel
              </button>
              <button type="button" onClick={saveTrackTags} className="px-4 py-2 rounded-full accent-bg text-xs font-semibold">
                Save
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
