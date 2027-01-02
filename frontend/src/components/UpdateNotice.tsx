import React, { useEffect, useState } from "react";
import { Check, Copy, Info, Loader2, X } from "lucide-react";
import { sendJson } from "../lib/api";
import { inApp } from "../lib/phoneApp";
import {
  UPDATE_LINK, isThisComputer, remindTomorrow, skipVersion, updateCommand, updateStarted, wantsNotice, wasUpdated, type UpdateInfo,
} from "../lib/updates";

const WITHOUT_DOCKER = "https://github.com/koti-swamy/dhwani#set-up-without-docker-windows";
const button = "min-h-9 px-4 py-1.5 rounded-full glass text-xs t-main";
const mainButton = "min-h-9 px-4 py-1.5 rounded-full accent-bg text-xs font-semibold";

/** Loads the new app into the browser first: a plain reload could still show the saved old one. */
async function reloadWithNewApp() {
  try {
    const registration = await navigator.serviceWorker?.getRegistration();
    await registration?.update();
    const worker = registration?.installing ?? registration?.waiting;
    if (worker) {
      await new Promise<void>((resolve) => {
        worker.addEventListener("statechange", () => worker.state === "activated" && resolve());
        window.setTimeout(resolve, 20000);
      });
    }
  } catch {
    // the reload still helps
  }
  window.location.reload();
}

/** Says that a newer Dhwani is out. Nothing is updated until someone chooses it. */
export function UpdateNotice() {
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [step, setStep] = useState<"notice" | "command" | "updating" | "done" | "closed">("notice");
  const [showNews, setShowNews] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const look = () => {
      if (document.hidden) return;
      sendJson("/api/update", "GET", undefined, 15000)
        .then((found: UpdateInfo) => {
          setInfo(found);
          if (wasUpdated(localStorage, found.current)) setStep("done");
          else setStep((now) => (now === "closed" && wantsNotice(found, localStorage) ? "notice" : now));
        })
        .catch(() => {});
    };
    look();
    const timer = window.setInterval(look, 3600 * 1000);
    return () => window.clearInterval(timer);
  }, []);

  // While it updates, Dhwani doesn't answer for a while. A new version number means it is done
  const running = info?.current;
  useEffect(() => {
    if (!running || (step !== "updating" && step !== "command")) return;
    const timer = window.setInterval(() => {
      sendJson("/api/update", "GET", undefined, 4000)
        .then((found: UpdateInfo) => {
          if (found.current === running) return;
          window.clearInterval(timer);
          void reloadWithNewApp();
        })
        .catch(() => {});
    }, 5000);
    return () => window.clearInterval(timer);
  }, [step, running]);

  if (!info || step === "closed" || (step === "notice" && !wantsNotice(info, localStorage))) return null;

  const here = !inApp && isThisComputer(window.location.hostname);
  const { where, command } = updateCommand(navigator.userAgent);
  const update = () => {
    updateStarted(localStorage, info.current);
    setCopied(false);
    setStep(info.link ? "updating" : "command");
    if (info.link) window.location.href = UPDATE_LINK;
  };
  const copy = () => navigator.clipboard.writeText(command).then(() => setCopied(true), () => {});

  return (
    <section aria-label="Update" className="glass accent-border rounded-2xl px-4 py-3 text-sm space-y-3">
      <div aria-live="polite">
        {step === "done" && (
          <div className="flex items-center justify-between gap-3">
            <span className="t-main flex items-center gap-2">
              <Check className="w-4 h-4 text-emerald-400 shrink-0" /> Dhwani is now {info.current}
            </span>
            <button type="button" aria-label="Close" onClick={() => setStep("closed")} className="w-9 h-9 flex items-center justify-center t-sub">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}
        {step === "notice" && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="font-semibold t-main">Dhwani {info.latest} is available</p>
              <p className="text-xs t-sub">
                You have {info.current}.{!here && " Update on the computer that runs Dhwani."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                aria-label={`What's new in ${info.latest}`}
                title="What's new"
                aria-expanded={showNews}
                onClick={() => setShowNews((v) => !v)}
                className="w-9 h-9 rounded-full glass flex items-center justify-center accent-text"
              >
                <Info className="w-4 h-4" />
              </button>
              {here && info.docker && (
                <button type="button" onClick={update} className={mainButton}>
                  Update
                </button>
              )}
              {here && !info.docker && (
                <a href={WITHOUT_DOCKER} target="_blank" rel="noreferrer" className={`${mainButton} flex items-center`}>
                  How to update
                </a>
              )}
              <button
                type="button"
                onClick={() => {
                  remindTomorrow(localStorage);
                  setStep("closed");
                }}
                className={button}
              >
                Later
              </button>
            </div>
          </div>
        )}
        {step === "updating" && (
          <div className="space-y-2">
            <p className="font-semibold t-main flex items-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin accent-text shrink-0" /> Waiting for the update
            </p>
            <p className="text-xs t-sub">Allow your browser to open it. The update then runs in its own window, and this page reloads when it is done.</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => setStep("command")} className={button}>
                Nothing opened?
              </button>
              <button type="button" onClick={() => setStep("notice")} className={button}>
                Cancel
              </button>
            </div>
          </div>
        )}
        {step === "command" && (
          <div className="space-y-2">
            <p className="font-semibold t-main">Update with a command</p>
            <p className="text-xs t-sub">Paste this in {where}. This page reloads when it is done.</p>
            <code className="block rounded-xl bg-black/40 px-3 py-2 text-xs t-main break-all select-all">{command}</code>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => void copy()} className={`${mainButton} flex items-center gap-1.5`}>
                {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />} {copied ? "Copied" : "Copy"}
              </button>
              <button type="button" onClick={() => setStep("notice")} className={button}>
                Back
              </button>
            </div>
          </div>
        )}
      </div>
      {step === "notice" && showNews && (
        <div className="border-t border-white/10 pt-3 space-y-2">
          <p className="font-semibold t-main">What&apos;s new</p>
          <ul className="list-disc pl-5 space-y-1 text-xs t-main">
            {info.news.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
          <p className="text-xs t-sub">
            Your songs, settings and playlists are kept. Music stops for a few minutes.{" "}
            <a href="https://github.com/koti-swamy/dhwani/releases/latest" target="_blank" rel="noreferrer" className="accent-text underline">
              All release notes
            </a>
          </p>
          <button
            type="button"
            onClick={() => {
              if (info.latest) skipVersion(localStorage, info.latest);
              setStep("closed");
            }}
            className={button}
          >
            Skip this version
          </button>
        </div>
      )}
    </section>
  );
}
