# Dhwani

A self-hosted music player for your own Indian music. Lyrics follow the singing, voice control finds songs by their sound, and it
installs like an app on your phone. Your songs stay on your computer.

<a href="https://koti-swamy.github.io/dhwani/tour/lyrics.mp4"><img src="docs/tour/lyrics.gif" width="720" alt="Lyrics that follow the singing: preview, click for the video"></a>

**[Quick start](#quick-start-with-docker)** · **[Website](https://koti-swamy.github.io/dhwani/)** · **[Watch the tour](https://koti-swamy.github.io/dhwani/tour/tour.mp4)** (3 minutes, no sound)

## Features

Click a picture for its video. The songs, covers and lyrics shown are made up.

| Feature | Preview |
|---|---|
| **Play and browse**<br>Mixes, colour themes, a sleep timer, a small player you can move anywhere, and search that forgives spelling mistakes. | <a href="https://koti-swamy.github.io/dhwani/tour/playing.mp4"><img src="docs/tour/playing.gif" width="520" alt="Play and browse: preview, click for the video"></a> |
| **Voice control**<br>Say "Hey Dhwani" and a song's name. | <a href="https://koti-swamy.github.io/dhwani/tour/voice.mp4"><img src="docs/tour/voice.gif" width="520" alt="Voice control: preview, click for the video"></a> |
| **Add songs**<br>From your computer, a link, or a CSV list. | <a href="https://koti-swamy.github.io/dhwani/tour/adding.mp4"><img src="docs/tour/adding.gif" width="520" alt="Add songs: preview, click for the video"></a> |
| **Fetch details and lyrics**<br>One button fills in what is missing. | <a href="https://koti-swamy.github.io/dhwani/tour/fetch.mp4"><img src="docs/tour/fetch.gif" width="520" alt="Fetch details and lyrics: preview, click for the video"></a> |
| **Playlists**<br>Save the queue, or add any song. | <a href="https://koti-swamy.github.io/dhwani/tour/playlists.mp4"><img src="docs/tour/playlists.gif" width="520" alt="Playlists: preview, click for the video"></a> |
| **Phone and tablet**<br>Keep your songs on the device and play them anywhere. | <a href="https://koti-swamy.github.io/dhwani/tour/phone.mp4"><img src="docs/tour/phone.gif" width="520" alt="Phone and tablet: preview, click for the video"></a> |

The videos cut the waiting. In real use, fetching can take a few minutes per song.

## Quick start with Docker

You need about 8 GB of memory and 5 GB of free disk space. Choose your system:

- [Windows (PowerShell)](#windows-powershell)
- [Ubuntu](#ubuntu), also inside WSL
- [macOS](#macos)
- [With a coding agent](#with-a-coding-agent), such as Claude Code, Codex or Cursor

### Windows (PowerShell)

1. Open PowerShell in the folder where you want Dhwani, such as `E:\`, and run:

   ```powershell
   irm https://koti-swamy.github.io/dhwani/install.ps1 | iex
   ```

   It makes a `dhwani` folder there, downloads Dhwani into it and starts the setup. You can [read the script](docs/install.ps1) first.

2. Answer its questions. It offers to install Docker Desktop if you don't have it, and asks about your phone and where your music is.
   If Windows needs a restart, run the same command again afterwards, in the same folder.

If Docker is only inside WSL, the setup continues there by itself.

Dhwani opens in your browser when it is ready. To change [settings](#settings), run `notepad .env` in the `dhwani` folder, then the command again.

**With Git instead:** `git clone https://github.com/koti-swamy/dhwani.git`, then run `powershell -ExecutionPolicy Bypass -File .\setup.ps1` in the `dhwani` folder.

### Ubuntu

1. Get Dhwani and set it up:

   ```bash
   sudo apt update && sudo apt install git
   git clone https://github.com/koti-swamy/dhwani.git
   cd dhwani
   bash setup.sh
   ```

2. Answer its questions. It offers to install Docker if you don't have it, and asks about your phone and where your music is.

Dhwani opens in your browser when it is ready, or shows its address. To change [settings](#settings), run `nano .env`, then `bash setup.sh` again.

**In WSL:** your Windows drives are under `/mnt`, so `C:\Music` is `/mnt/c/Music`. Dhwani stops when you close Ubuntu, unless you let the setup [keep it running](docs/setup-help.md#keep-dhwani-running-inside-wsl).
For phones, the setup asks Windows to let devices on your Wi-Fi reach Dhwani.

### macOS

There is no setup script for macOS yet, so you type a few commands.

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) and open it.
2. In the Terminal app, get Dhwani and start it. If macOS offers to install its developer tools for `git`, accept, then run the commands again.

   ```bash
   git clone https://github.com/koti-swamy/dhwani.git
   cd dhwani
   mkdir songs
   docker compose up -d
   ```

3. Copy your music into the `songs` folder and open http://localhost:8000.

To use another music folder, set up your phone or update, see [without the script](docs/setup-help.md#without-the-script).

### With a coding agent

Claude Code, Codex, Cursor and similar tools can set up Dhwani for you. Paste this:

```text
Set up Dhwani on this computer. Read and follow this guide:
https://raw.githubusercontent.com/koti-swamy/dhwani/main/docs/agent-setup.md
First look at my computer, ask me the questions in the guide and show me your plan. Don't change anything before I agree.
```

It asks where your music is, about your phone and, with an NVIDIA card, about better lyrics. For those, it shows you how to get access on Hugging Face and waits while you add your token.
**Never paste a password or token into the chat.** You type those yourself, and accept Windows' permission windows.

### First steps

1. **Open Dhwani** at http://localhost:8000 on the computer that runs it. If the setup chose another port, it shows the address.
2. **Add your music:** choose **I copied songs into the music folder** to add what is already there, or choose songs to copy into it.
3. **Play a song.** You can listen while Dhwani does the next step.
4. **Get lyrics:** choose **Add** > **Fetch details and lyrics**. This can take a few minutes per song. The first time, it also downloads speech models:
   about 500 MB, or 5 GB with a graphics card. Until they are there, the page can already say that lyrics are being written.
5. **Set up your phone,** if you want: see [Phone and tablet](#phone-and-tablet).

### Good to know

- **Your music folder:** Dhwani also saves covers and new songs in it, and moves songs that you delete in Dhwani to a folder named `.deleted` inside it.
- **Run the setup again** at any time. It also gets the newest version. Your library and settings are kept.
- **NVIDIA graphics card:** optional. Voice commands are faster and lyrics better. [How to use it](docs/setup-help.md#nvidia-graphics-card)
- **Something doesn't work?** See [setup help](docs/setup-help.md#if-it-doesnt-start).

### Everyday commands

The same on every system, inside the `dhwani` folder:

| To | Run |
|---|---|
| See what it is doing | `docker compose logs -f` |
| Stop it (your library is kept) | `docker compose down` |
| Update it | Dhwani tells you when a new version is out: choose **Update** on the computer that runs it. By hand: run the Windows command again or, with Git, `git pull`, then run the setup again |
| Fix YouTube downloads | `docker compose exec dhwani pip install -U "yt-dlp[default]"`, then `docker compose restart` |
| Back it up, or move to another computer | See [back up your library](docs/setup-help.md#back-up-your-library) |
| Remove it | See [uninstall](docs/setup-help.md#uninstall) |
| Run your own code changes | `docker compose up -d --build` |

`docker compose down -v` also **deletes your library**: likes, playlists, lyrics and the certificate. Your music files stay.

## Phone and tablet

Connect the device to the same Wi-Fi as the computer.

1. Run the setup and answer **y** when it asks about your phone. If you have already set up Dhwani, run it again.
2. On the computer, open **Offline** in Dhwani and scan the code with the device's camera.
3. Follow the steps it shows. You do this once.
   - **Android:** install the Dhwani app, then choose **Connect**. Android asks whether your browser may install apps, and Play Protect may say that it
     doesn't know the app: Dhwani isn't in the Play Store.
   - **iPhone and iPad:** download the certificate, trust it, and add Dhwani to the Home Screen.
4. **To play away from home,** open **Offline** on the device while at home and turn on **Keep all songs on this device**.

Away from home, "Hey Dhwani" is off, and the mic button uses the browser's own speech recognition, which needs internet.

**The Android app can do more:**

- **Without the computer:** it searches YouTube and downloads songs by itself. At home again, they go to the computer, without duplicates.
- **Update:** when the computer has a newer version, the app shows **Update**. Your songs stay.
- **Share Dhwani:** choose your picture at the top, then **Share Dhwani**, to give the app and songs to a phone next to you. Both phones must be on the same
  Wi-Fi or on one phone's hotspot; internet isn't needed. Only share songs you have the right to share.

If the computer gets another Wi-Fi address, run the setup again and scan the new code. A fixed address, set in your router, avoids this.

**Docker inside WSL:** the setup asks for Windows' permission to let phones in. [How to undo it](docs/setup-help.md#phones-with-docker-inside-wsl)

## Add songs

On the **Add** page, at home:

- **Your own files:** choose or drop songs and folders, or copy them into your music folder and choose **Scan for new songs**. MP3, FLAC, M4A, OGG, Opus and WAV work; older iPhones may not play OGG and Opus.
- **Search YouTube:** type a song, film or singer, and choose from the results.
- **A link:** paste a YouTube link, check the details, and download.
- **Many links:** upload a CSV with one link per row, up to 500.
- **Without lyrics:** turn off **Get lyrics too** for a link or a CSV to add songs faster, with details only. For the lyrics of one song later, choose **Get lyrics** in the list of added songs or in the song's **⋮** menu.

**Only download songs that are yours, that you have permission for, or that are free to share.** YouTube's terms don't allow downloading
without permission, and you are responsible for what you download.

## Details and lyrics

**Fetch details and lyrics** on the **Add** page fills in missing films, composers, singers, languages and lyrics. What a song already has is kept. If you stop it, **Continue fetching** goes on with the songs not checked yet.

- **Wrong details?** Choose **Edit details** in the song's ⋮ menu, or **Check my songs** on the **Add** page.
- **Wrong lyrics?** Choose **Correct**. Lyrics marked "Auto-generated" were written by speech recognition and often have mistakes, more so without a graphics card.
- **Song cut too short?** Songs added by link can have talking cut out. Choose **Undo cut** in the ⋮ menu.
- **Deleted by mistake?** Move the file from `songs/.deleted` back into `songs`, then scan again.

## Voice

Say "Hey Dhwani", or tap the mic, then for example:

- a song's name
- "pause" or "next song"
- "repeat this song" or "repeat off"
- "stop in 30 minutes" or "stop after this song"

If it asks "Did you mean…?", say "yes", "second" or "no". The ear icon turns "Hey Dhwani" off, which saves battery.

## Settings

All are optional. In the `dhwani` folder, change them in the file `.env`, then run the setup again (on macOS, `docker compose up -d`). These are the common ones; see also [all settings](docs/settings.md).

| Name | Meaning |
|---|---|
| `DHWANI_SONGS` | Your music folder. Default: `songs` |
| `DHWANI_HOST` | This computer's Wi-Fi address, for phones |
| `DHWANI_PASSWORD` | Ask for this password, with any username |
| `WHISPER_MODEL` | Speech model. Larger ones hear better but are slower. Default: `small`, or `large-v3-turbo` with a graphics card |
| `DHWANI_HTTP_PORT`, `DHWANI_HTTPS_PORT` | Ports. Default: `8000` and `8443` |

## Set up without Docker (Windows)

You can also run Dhwani with Python and Node.js. It takes more steps: [set up without Docker](docs/without-docker.md).

## Safety and privacy

- **New versions:** Dhwani asks GitHub about once a day if there is one. Nothing about your library is sent. `DHWANI_UPDATE_CHECK=0` in `.env` turns it off.
- **Use Dhwani at home only.** Don't open its ports to the internet. Without a password, anyone on your Wi-Fi can use the library and add songs.
- **What is sent out:** to find details and lyrics, song titles, film and singer names, and short phrases heard in unknown songs go to LRCLIB, Apple and YouTube
  (and to Brave, if you set a key). Your music files, and what you say to Dhwani at home, are not sent.

## For developers

Run inside `backend`:

| Command | What it does |
|---|---|
| `python -m pytest tests` | Tests, on a temporary database |
| `npm --prefix ../frontend test` | Web app tests |
| `python indexer.py` | The same as **Scan for new songs** |
| `python fix_artists.py` | Shows replacements for "Various Artists"; add `--apply` to save them |

## Licence and credits

- **Dhwani's own code:** [MIT licence](LICENSE). It comes without songs, lyrics or models.
- **Docker image:** GPL-3.0-or-later as a whole, because it includes [Mutagen](https://github.com/quodlibet/mutagen) (GPL-2.0-or-later). See the [notice](docker/NOTICE.txt). The licence of FFmpeg is LGPL or GPL, depending on the build.
- **Lyrics models:** built with Indic-Transcribe-core from Bodhan AI / AI4Bharat, under the Indic Open Model License. Offering it to others as a service may need their approval.
  Also Whisper, Demucs and [AST](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593).
- **Lyrics** come from [LRCLIB](https://lrclib.net) and belong to their owners. **Song details** come from Apple's search service, which has its own terms.
- **Pictures:** the logo and scene covers were made with Google's AI.

Dhwani isn't connected with YouTube, Google or Apple.
