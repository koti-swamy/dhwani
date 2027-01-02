# Dhwani for Android

The same Dhwani as in the browser, as an app. It opens without the computer, searches and downloads from YouTube by itself, keeps playing with the
screen off, and gives itself and songs to other phones. It is for Android 8 and newer, on phones with a 64-bit ARM processor.

## How it works

- **The pages** are the web app in `frontend/`, built with `--mode android` and packed into the app. `frontend/src/lib/phoneApp.ts` connects them to it.
- **`LocalServer`** answers on `127.0.0.1:18127`, only to the app's own page: it needs a random key, sent as a cookie, and the right Host and Origin. To
  the page this is a safe address, so the microphone works. It passes `/api` on to the computer. If that is off, the connection just ends, and the page
  does the same as in the browser.
- **`HomeServer`** knows the computer. The code on its screen has the SHA-256 of its certificate authority. Only that one is trusted, and Android then
  checks every connection in the normal way. `home_only` in `backend/main.py` is unchanged and still decides.
- **`Store`** keeps songs and covers as the app's own files. Android doesn't clear them, unlike a browser's storage.
- **`Downloader`** and `downloader.py` run yt-dlp, which solves YouTube's puzzles with QuickJS. Songs stay M4A or Opus, as YouTube sends them. The app
  gets newer versions of yt-dlp from PyPI, checked by their SHA-256. If one can't be loaded, the built-in one is used.
- **`PlayerService`** keeps the music going and shows the lock screen controls. The sound comes from the page. Swiping the app away stops it.
- **`ShareServer`** runs only while the Share screen is open, on port 18128. Everything is behind a random code that is new each time, and it gives out
  only the app and the chosen songs: no likes, no spaces, nothing about the computer.
- **`Updates`** installs the app that the computer offers. Android asks first, and only accepts an app with the same signature.

## Releases and the signing key

The workflow `docker.yml` builds the app for every version tag, signs it, and puts it into the Docker image as `docker/dhwani.apk`. The computer then
offers it to phones. Without the key, everything else works, but there is no app in the image.

**Make the key once, and keep a backup of the file and its password somewhere safe.** If it is lost, no phone can update: everyone must remove the app, with
the songs in it, and install it again. Never put it into the repository. The commands ask for the password; choose one with 6 letters or more.

    keytool -genkeypair -keystore dhwani-key.p12 -storetype PKCS12 -alias dhwani -keyalg RSA -keysize 4096 -validity 20000 -dname "CN=Dhwani"

Give both to GitHub, in PowerShell, from the folder with the file:

    [Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD\dhwani-key.p12")) | gh secret set ANDROID_KEYSTORE --repo koti-swamy/dhwani
    gh secret set ANDROID_KEYSTORE_PASSWORD --repo koti-swamy/dhwani

Never change the `applicationId`: phones would take it for another app.

## Build and run

You need the Android SDK with NDK 27.1.12297006, Java 17 or newer, Python 3.13 and Node.js. Put `sdk.dir=...` in `android/local.properties`.

    npm --prefix frontend ci
    cd android
    ./gradlew assembleDebug                 # add -Pemulator to run on a PC's emulator too
    adb install app/build/outputs/apk/debug/app-debug.apk

The debug app is called "Dhwani debug" and stays apart from the real one. To try it, start a Dhwani with its own songs and database, on ports 8100 and
8543. It never opens your library, and prints the address to open on the phone:

    python android/tools/demo_server.py 192.168.1.20

To try an update, build with `-PtestVersion=9.9.9` and start the demo with the environment variable `TEST_VERSION=9.9.9`.

`tools/page.py` runs JavaScript in the app's page on a connected phone. It works with the debug build only.

### Good to know

- **The puzzle scripts (`yt-dlp-ejs`) must be exactly the version that yt-dlp asks for.** With another version, downloads may still work for a while, only because
  YouTube offers some formats without a puzzle.
- **Don't add Mutagen or yt-dlp's `default` extras:** Mutagen is GPL, and nothing in this app is.
- **Android only runs programs that were installed with the app.** So yt-dlp, which is Python, can be updated alone, but QuickJS only with a new app.
- **The emulator's network can lose single bytes** (seen with Android 14: even its own `nc` got damaged files). Downloads then end with "record layer failure",
  and songs from another phone with "broke off". `adb reverse` avoids it. Real phones didn't show this.
- **Android 17:** an app made for it must ask for permission to reach the home network. This one is made for Android 16, and runs on Android 17 without that.

## Licences

What is inside besides Dhwani is in [licences](licences). The app shows all of them under **Add** > **Licences**.
