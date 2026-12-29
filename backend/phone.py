"""Setting up a phone or tablet: its address, and a page that explains the steps on the device itself.

The page is served over plain http, because the device doesn't trust Dhwani's certificate yet.
"""
from __future__ import annotations

import html
import os
import re


def addresses() -> dict[str, str] | None:
    """Where a phone finds Dhwani. None if the computer's Wi-Fi address isn't set, or without Docker, which serves only one port."""
    host = re.split(r"[,\s]+", os.environ.get("DHWANI_HOST", "").strip())[0]
    ports = re.fullmatch(r"(\d+),(\d+)", os.environ.get("DHWANI_PHONE_PORTS", ""))
    if not host or not ports:
        return None
    return {"start": f"http://{host}:{ports[1]}/phone", "app": f"https://{host}:{ports[2]}"}


def page(app: str) -> str:
    app = html.escape(app)
    return PAGE.replace("APP_ADDRESS", app)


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
<script>
const apple = /iPhone|iPad/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)
document.getElementById(apple ? 'apple' : 'android').open = true
</script>
</body>
</html>
"""
