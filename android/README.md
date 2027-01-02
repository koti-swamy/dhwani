# Dhwani on Android: a feasibility test

A small app that answers one question: can Dhwani become a real Android app, with the downloader inside? It is not the full app.

## Results

**Yes, it can.** Every point passed on a real phone: a Samsung Galaxy S25 with Android 17, on 2 January 2027.

| | Real phone | Emulator (Android 14) |
|---|---|---|
| 1. Search YouTube and download a song on the device | Passed, in about 9 seconds | Passed |
| 2. Three songs in a row, screen off | Passed, with deep sleep forced on | Passed |
| 3. Play and pause on the lock screen | Passed, pressed by hand on the locked phone | Passed with Android's media controls |
| 4. Reach a Dhwani on the laptop over https, trusted by fingerprint | Passed, over Wi-Fi | Passed |
| 4. Microphone in the page | Passed | Records, but an emulator hears only silence |
| yt-dlp updates itself inside the app | Passed: 2026.11.23 to 2026.12.12, and the next download worked | Failed, see below |

What these runs don't show:

- **The laptop was on during the download**, because it ran the test. The app had no laptop connected then and talked to YouTube directly.
- **Screen off was tested for 2½ minutes**, with the phone on a USB cable and "unplugged" only pretended. The songs came from the laptop, over Wi-Fi.
  A whole evening on battery was not tried.
- **Only one phone was tried.** Other makers stop apps in the background more eagerly.
- **The first microphone test measured silence.** It used a live meter and ran right after Android's permission question. Measuring the recording instead
  gave a clear voice. A paused meter is the likely cause, but this was not proven. The voice features should be tried right after the first permission.
- **On the emulator the update broke off** with a TLS error ("record layer failure") on larger answers from PyPI and GitHub, with every cipher tried. The
  phone did not have this problem. The cause is not known.

## Size

The APK for phones (arm64) is **27 MB** as a release and 28 MB as the debug build. Python takes 11.7 MB, FFmpeg 8.2 MB, yt-dlp 5.7 MB and QuickJS
0.5 MB. Dhwani's own web pages are not in it yet.

## What is inside

| Part | Used here | Licence |
|---|---|---|
| Python 3.13 in the app | [Chaquopy](https://github.com/chaquo/chaquopy) 17.2 | MIT; Python PSF; OpenSSL Apache 2.0 |
| Downloader | yt-dlp 2026.11.23 from PyPI | Unlicense |
| YouTube puzzle scripts | yt-dlp-ejs 0.8.0 | Unlicense, with parts under ISC and MIT |
| JavaScript runtime | [quickjs-ng](https://github.com/quickjs-ng/quickjs) 0.19.0, compiled here from its source | MIT |
| FFmpeg 8.1 | `dev.ffmpegkit-maintained:ffmpeg-kit-min` 8.1.9 | LGPL 3 or later |

Nothing here is GPL, so Dhwani can stay MIT. A released app must show these licences, offer the source of FFmpeg, and let people replace FFmpeg (it is
in separate `.so` files, which helps).

### The two libraries that were compared

| | `yausername/youtubedl-android` 0.18.1 | `dev.ffmpegkit-maintained:yt-dlp-android` 2.0.2 |
|---|---|---|
| Licence | GPL 3. Its FFmpeg is GPL 3 too (`--enable-gpl`, x264, x265) | MIT, as listed. No FFmpeg inside |
| JavaScript runtime | QuickJS is included | None, and no puzzle scripts |
| Update yt-dlp in the app | Yes, by its own description | Not supported, says its README |
| Size of the download | 59 MB, and 139 MB for FFmpeg (four kinds of processor) | 23 MB (two kinds) |
| yt-dlp inside | November 2025 or older | June 2026 |

The MIT one is only a thin layer over Chaquopy. Using Chaquopy directly gives the same permissive licence, and room for the JavaScript runtime and
updates. So neither library is used.

### Good to know

- **The puzzle scripts must be exactly the version that yt-dlp asks for.** With another version the download still worked, but only because YouTube
  offered a format without the puzzle. Check the log for "Using challenge solver", not only for a saved song.
- **Don't add Mutagen or yt-dlp's `default` extras:** Mutagen is GPL. FFmpeg writes the titles instead.
- **`ffmpeg-kit-min` has no MP3 encoder.** Songs are kept as M4A, as YouTube sends them, without loss. Dhwani on the laptop plays M4A. The
  `ffmpeg-kit-audio` version is LGPL too and has one.
- **The FFmpeg package comes from a small, new group** (its GitHub account is from June 2026), and its note on where to get the source still points to
  the old, closed project. For a release it is safer to compile FFmpeg ourselves.
- **Android only runs programs that were installed with the app.** So yt-dlp, which is Python, can be updated, but QuickJS and FFmpeg only with a new APK.
- **Android 17:** an app made for it must ask for permission to reach the home network. This one is made for Android 16, and runs on Android 17 without that.

## How it works

- `LocalServer` answers on `127.0.0.1:18127` only, and only to the app's own page: it needs a random key, sent as a cookie, and the right Host and
  Origin. To the page this is a safe address, so the microphone is allowed. It passes `/api` on to the laptop.
- The laptop sees its own address as Host and as Origin, but Origin is only changed after the request was found to come from the app's page.
  `home_only` in `backend/main.py` is unchanged and still decides.
- `HomeServer` fetches Dhwani's certificate authority and keeps it only if its SHA-256 is the one given. Android then checks every connection in the
  normal way. Tried on the emulator: a wrong fingerprint, a certificate from another authority, and one made for another address were all refused.
- The sound comes from the page. `PlayerService` keeps the app awake and shows the controls. Swiping the app away stops the music.
- `downloader.py` runs yt-dlp. An update is checked against PyPI's SHA-256 and used from the next start. If it can't be loaded, the built-in one is used.

## Build and run

You need the Android SDK with NDK 27.1.12297006, Java 17 or newer, and Python 3.13. Put `sdk.dir=...` in `android/local.properties`.

    cd android
    ./gradlew assembleDebug                 # add -Pemulator to run on a PC's emulator too
    adb install app/build/outputs/apk/debug/app-debug.apk

A Dhwani to test with, with its own songs and database, on ports 8100 and 8543. It never opens your library, and prints the fingerprint to enter:

    python android/tools/demo_server.py 192.168.1.20

`tools/page.py` runs JavaScript in the app's page on a connected phone. It works with the debug build only.
Signing keys are ignored by git. Debug builds are signed with the key Android makes on each PC.
