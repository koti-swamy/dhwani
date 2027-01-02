import React, { useEffect, useState } from "react";
import { Smartphone } from "lucide-react";
import { sendJson } from "../lib/api";
import { qrCode } from "../lib/qr";

const GUIDE = "https://github.com/koti-swamy/dhwani#phone-and-tablet";

export function QrCode({ text }: { text: string }) {
  const rows = qrCode(text);
  const border = 4; // readers need this much light around it
  const size = rows.length + 2 * border;
  const path = rows.flatMap((row, r) => row.map((dark, c) => (dark ? `M${c + border} ${r + border}h1v1h-1z` : ""))).join("");
  return (
    <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`QR code for ${text}`} shapeRendering="crispEdges" className="w-44 h-44 rounded-2xl shrink-0">
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

/** On the computer: how to get Dhwani on a phone or tablet. */
export function PhoneSetup() {
  const [start, setStart] = useState<string | null>();

  useEffect(() => {
    sendJson("/api/phone", "GET")
      .then((r) => setStart(r.addresses?.start ?? null))
      .catch(() => {});
  }, []);

  if (start === undefined) return null;
  return (
    <section className="glass rounded-3xl p-5 flex flex-col sm:flex-row gap-5 sm:items-center">
      {start && <QrCode text={start} />}
      <div className="min-w-0 space-y-2">
        <h2 className="text-base font-bold t-main flex items-center gap-2">
          <Smartphone className="w-4 h-4 accent-text" /> Dhwani on your phone or tablet
        </h2>
        {start ? (
          <>
            <p className="text-xs t-sub">
              Connect it to the same Wi-Fi as this computer, scan the code with its camera, and follow the steps it shows. You do this only once.
            </p>
            <p className="text-xs t-sub">
              Or type this address there: <span className="t-main break-all select-all">{start}</span>
            </p>
          </>
        ) : (
          <p className="text-xs t-sub">
            Run Dhwani&apos;s setup again and answer yes to the phone question. A code to scan then appears here.{" "}
            <a href={GUIDE} target="_blank" rel="noreferrer" className="accent-text underline">
              Other ways
            </a>
          </p>
        )}
      </div>
    </section>
  );
}
