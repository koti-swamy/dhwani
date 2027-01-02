"""Setting up a phone or tablet: its address, and a page that explains the steps on the device itself.

The page is served over plain http, because the device doesn't trust Dhwani's certificate yet.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
from pathlib import Path
import re
import ssl

from indexer import APP_DIR, CERTS_DIR

# Dhwani for Android. Releases have it; without it phones use the web app, as iPhones always do
APK = Path(os.environ.get("DHWANI_APK") or APP_DIR / "docker" / "dhwani.apk")


def fingerprint() -> str:
    """SHA-256 of this Dhwani's certificate authority, or "". The Android app trusts the authority that has it."""
    try:
        der = ssl.PEM_cert_to_DER_cert((CERTS_DIR / "rootCA.pem").read_text())
    except (OSError, ValueError):
        return ""
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")


def addresses() -> dict[str, str] | None:
    """Where a phone finds Dhwani. None if the computer's Wi-Fi address isn't set, or without Docker, which serves only one port."""
    host = re.split(r"[,\s]+", os.environ.get("DHWANI_HOST", "").strip())[0]
    ports = re.fullmatch(r"(\d+),(\d+)", os.environ.get("DHWANI_PHONE_PORTS", ""))
    if not host or not ports:
        return None
    # After the #, so that it comes from the screen of this computer and not over the network
    mark = f"#{fingerprint()}" if APK.is_file() and fingerprint() else ""
    return {"start": f"http://{host}:{ports[1]}/phone{mark}", "app": f"https://{host}:{ports[2]}"}


def page(app: str) -> str:
    known = fingerprint() if APK.is_file() else ""
    return PAGE.replace("APP_ADDRESS", html.escape(app)).replace("FINGERPRINT", json.dumps(known))


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dhwani on this device</title>
<link rel="icon" href="/icons/icon-192.png">
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0 auto;max-width:560px;padding:24px 18px 48px;background:#181312;color:#f3ede6;font:17px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
h1{font-size:28px;line-height:1.15;margin:0 0 8px}h2{font-size:20px;margin:0 0 6px}
p{margin:0 0 12px}.sub{color:#c2b6ab}
section{margin-top:18px;padding:18px;border:1px solid #3d322d;border-radius:18px;background:#251d1a}
.btn{display:flex;align-items:center;justify-content:center;min-height:50px;border-radius:99px;background:#e0a458;color:#1a120b;font-weight:700;text-decoration:none}
summary{min-height:44px;padding:10px 0;font-weight:700;cursor:pointer}
ol{margin:0;padding-left:22px}li{margin-bottom:8px}
</style>
</head>
<body>
<h1>Dhwani on this device</h1>
<p class="sub">Do this once, on the same Wi-Fi as your computer.</p>
<div id="app" hidden>
<section>
<h2>1. Install Dhwani</h2>
<p>Download it, open the file, and choose <b>Install</b>. Android asks once whether this browser may install apps: allow it, then go back.</p>
<a class="btn" href="/dhwani.apk">Download Dhwani</a>
</section>
<section>
<h2>2. Connect it</h2>
<p>When it is installed, come back to this page. Dhwani then asks whether it may connect to this computer.</p>
<a class="btn" id="connect">Connect</a>
</section>
<p class="sub" style="margin-top:18px">You can also <a id="web" href="#" style="color:#eab975">use Dhwani in the browser</a> instead. Songs then can't be downloaded while the computer is off.</p>
</div>
<div id="steps">
<section>
<h2>1. Download the certificate</h2>
<p>It lets this device open Dhwani securely, which saving songs and the microphone need. It works only for home addresses, not for websites.</p>
<a class="btn" href="/dhwani-ca.crt">Download certificate</a>
</section>
<section>
<h2>2. Trust it</h2>
<details id="apple"><summary>iPhone or iPad</summary><ol>
<li>Download it with Safari, and choose <b>Allow</b>.</li>
<li>Open Settings &gt; General &gt; <b>VPN &amp; Device Management</b>, choose Dhwani home CA and install it.</li>
<li>Go to General &gt; About &gt; <b>Certificate Trust Settings</b> and switch it on.</li>
</ol></details>
<details id="android"><summary>Android</summary><ol>
<li>Open Settings and search for <b>CA certificate</b>.</li>
<li>Choose <b>Install anyway</b>, then the file dhwani-ca.crt from your downloads.</li>
</ol></details>
</section>
<section>
<h2>3. Open Dhwani and install it</h2>
<p>In Safari, choose Share &gt; <b>Add to Home Screen</b>. In Chrome, choose the menu &gt; <b>Add to Home screen</b> &gt; <b>Install</b>.</p>
<a class="btn" href="APP_ADDRESS">Open Dhwani</a>
<p class="sub" style="margin:12px 0 0">If you see a security warning, step 2 isn't finished yet.</p>
</section>
</div>
<script>
const apple = /iPhone|iPad/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)
document.getElementById(apple ? 'apple' : 'android').open = true
// The code on the computer's screen has the fingerprint; without it, this page was opened by typing its address
const known = FINGERPRINT, mark = /^#[\\w-]{43}$/.test(location.hash) ? location.hash.slice(1) : known
const show = app => { document.getElementById('app').hidden = !app; document.getElementById('steps').hidden = app }
if (known && /Android/.test(navigator.userAgent)) {
  const there = new URL('APP_ADDRESS')
  document.getElementById('connect').href = 'dhwani://connect?host=' + location.hostname + '&http=' + (location.port || 80) + '&https=' + there.port + '&mark=' + mark
  document.getElementById('web').onclick = () => { show(false); return false }
  show(true)
}
</script>
</body>
</html>
"""
