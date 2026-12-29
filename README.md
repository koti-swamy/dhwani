# Dhwani

A self-hosted music player for your own Indian music. Lyrics follow the singing, voice control finds songs by their sound, and it
installs like an app on your phone. Your songs stay on your computer.

<a href="https://koti-swamy.github.io/dhwani/tour/lyrics.mp4"><img src="docs/tour/lyrics.gif" width="720" alt="Lyrics that follow the singing: preview, click for the video"></a>

**[Quick start](#quick-start-with-docker)** · **[Watch the tour](https://koti-swamy.github.io/dhwani/tour/tour.mp4)** (3 minutes, no sound)

## Features

Click a picture for its video. The songs, covers and lyrics shown are made up.

| Feature | Preview |
|---|---|
| **Play and browse**<br>Mixes, colour themes, a sleep timer, and search that forgives spelling mistakes. | <a href="https://koti-swamy.github.io/dhwani/tour/playing.mp4"><img src="docs/tour/playing.gif" width="520" alt="Play and browse: preview, click for the video"></a> |
| **Voice control**<br>Say "Hey Dhwani" and a song's name. | <a href="https://koti-swamy.github.io/dhwani/tour/voice.mp4"><img src="docs/tour/voice.gif" width="520" alt="Voice control: preview, click for the video"></a> |
| **Add songs**<br>From your folder, a link, or a CSV list. | <a href="https://koti-swamy.github.io/dhwani/tour/adding.mp4"><img src="docs/tour/adding.gif" width="520" alt="Add songs: preview, click for the video"></a> |
| **Fetch details and lyrics**<br>One button fills in what is missing. | <a href="https://koti-swamy.github.io/dhwani/tour/fetch.mp4"><img src="docs/tour/fetch.gif" width="520" alt="Fetch details and lyrics: preview, click for the video"></a> |
| **Playlists**<br>Save the queue, or add any song. | <a href="https://koti-swamy.github.io/dhwani/tour/playlists.mp4"><img src="docs/tour/playlists.gif" width="520" alt="Playlists: preview, click for the video"></a> |
| **Phone and tablet**<br>Keep your songs on the device and play them anywhere. | <a href="https://koti-swamy.github.io/dhwani/tour/phone.mp4"><img src="docs/tour/phone.gif" width="520" alt="Phone and tablet: preview, click for the video"></a> |

The videos cut the waiting. In real use, fetching can take a few minutes per song.

## Quick start with Docker

You need about 8 GB of memory and 5 GB of free disk space. Choose your system:

- [Windows (PowerShell)](#windows-powershell)
- [Ubuntu](#ubuntu), also for Docker inside WSL
- **macOS:** install [Docker Desktop](https://docs.docker.com/get-docker/) and open it, then follow Ubuntu from step 3

### Windows (PowerShell)

1. Install Git and Docker Desktop. Restart the PC if it asks.

   ```powershell
   wsl --update
   winget install -e --id Git.Git
   winget install -e --id Docker.DockerDesktop
   ```

2. Open **Docker Desktop** from the Start menu, accept its terms, and wait until it is running.
3. Open a **new** PowerShell window and get Dhwani:

   ```powershell
   git clone https://github.com/koti-swamy/dhwani.git
   cd dhwani
   mkdir songs
   ```

4. Copy your music into the `songs` folder. This opens it:

   ```powershell
   explorer songs
   ```

5. Start Dhwani. The first start downloads about 420 MB.

   ```powershell
   docker compose up -d
   ```

6. Open http://localhost:8000.

To change [settings](#settings), run `copy .env.example .env`, then `notepad .env`.

### Ubuntu

1. Install Git and Docker. If you already have Docker with Compose, skip to step 3.

   ```bash
   sudo apt update
   sudo apt install git docker.io docker-compose-v2
   ```

2. Allow your user to run Docker, then log out and in again. In WSL, run `wsl --shutdown` in PowerShell and open Ubuntu again.

   ```bash
   sudo usermod -aG docker $USER
   ```

3. Get Dhwani:

   ```bash
   git clone https://github.com/koti-swamy/dhwani.git
   cd dhwani
   mkdir songs
   ```

4. Copy your music into the `songs` folder, with your own folder in place of `~/Music`:

   ```bash
   cp -r ~/Music/. songs/
   ```

5. Start Dhwani. The first start downloads about 420 MB.

   ```bash
   docker compose up -d
   ```

6. Open http://localhost:8000.

To change [settings](#settings), run `cp .env.example .env`, then `nano .env`.

**In WSL:** your Windows drives are under `/mnt`, so `C:\Music` is `/mnt/c/Music`. Keep the Ubuntu window open, or Dhwani stops.
Phones usually can't reach Docker inside WSL; use Docker Desktop for them.

### After the first start

For lyrics, choose **Add** > **Fetch details and lyrics**. The first voice command or lyrics search downloads a speech model (about 500 MB).

### If it doesn't start

| Message | What to do |
|---|---|
| `docker` is not recognized, or command not found | Install Docker as above and open a new window. If Docker is only inside WSL, run `wsl -d Ubuntu` first |
| `unknown command: docker compose`, or `unknown shorthand flag: 'f' in -f` | On Ubuntu, run `sudo apt install docker-compose-v2`, or use `docker-compose` with a hyphen |
| `permission denied` with `docker.sock` | Do step 2 of the Ubuntu setup |
| `port is already allocated`, or `address already in use` | Put `DHWANI_HTTP_PORT=8001` and `DHWANI_HTTPS_PORT=8444` in `.env`, start again, and use those numbers in the addresses |

### Everyday commands

The same on every system, inside the `dhwani` folder:

| To | Run |
|---|---|
| See what it is doing | `docker compose logs -f` |
| Stop it (your library is kept) | `docker compose down` |
| Update it | `docker compose pull`, then `docker compose up -d` |
| Fix YouTube downloads | `docker compose exec dhwani pip install -U "yt-dlp[default]"`, then `docker compose restart` |
| Run your own code changes | `docker compose up -d --build` |

`docker compose down -v` also **deletes your library**: likes, playlists, lyrics and the certificate. Your music files stay.

### With an NVIDIA graphics card (optional)

Voice commands are faster and lyrics better. This version is built on your computer.

1. Update your NVIDIA driver. On Linux, or with Docker inside WSL, also install the
   [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
2. Start Dhwani with this command. To update later, run `git pull` and then the same command.

   ```
   docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
   ```

**For the best lyrics in Indian languages**, do this before step 2 (4 GB graphics card, about 20 GB of disk space):

1. Log in to [Hugging Face](https://huggingface.co/join) and accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core).
2. Make a **Read** [token](https://huggingface.co/settings/tokens) and put it in `.env` as `HF_TOKEN=...`. Don't share it.
3. After the start, `docker compose logs -f` shows `[lyrics models] Ready` when the models (about 5.5 GB) are there.

If lyrics are slow, give Docker 6 GB of memory or more.

## Phone and tablet

Connect the device to the same Wi-Fi as the computer.

1. **Find the computer's Wi-Fi address**, such as `192.168.1.20`. Run `ipconfig` in PowerShell or `hostname -I` in Ubuntu.
2. **With Docker:** put `DHWANI_HOST=192.168.1.20` in `.env` with your address, and run `docker compose up -d` again.
   **Without Docker:** [make a certificate](#certificate-for-phones) and run `.\start_dhwani_https.ps1`.
3. **Trust the certificate, once.** On the device, open `https://<address>:8443/dhwani-ca.crt`, continue past the warning, and download it.
   - **iPhone and iPad:** in Settings > General, install it under **VPN & Device Management**, then switch it on under **About** > **Certificate Trust Settings**.
   - **Android:** search Settings for "CA certificate" and install the file.
4. **Install the app.** Open `https://<address>:8443`.
   - **Safari:** Share > **Add to Home Screen**.
   - **Chrome:** ⋮ > **Add to Home screen** > **Install**.
5. **To play away from home,** open **Offline** at home and turn on **Keep all songs on this device**.

Away from home, "Hey Dhwani" is off, and the mic button uses the browser's own speech recognition, which needs internet.

## Add songs

On the **Add** page, at home:

- **Your own files:** copy them into the `songs` folder and choose **Scan for new songs**. MP3, FLAC, M4A, OGG, Opus and WAV work; older iPhones may not play OGG and Opus.
- **A link:** paste a YouTube link, check the details, and download.
- **Many links:** upload a CSV with one link per row, up to 500.

**Only download songs that are yours, that you have permission for, or that are free to share.** YouTube's terms don't allow downloading
without permission, and you are responsible for what you download.

## Details and lyrics

**Fetch details and lyrics** on the **Add** page fills in missing films, composers, singers, languages and lyrics. What a song already has is kept.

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

## Set up without Docker (Windows)

You need [Git](https://git-scm.com/downloads), [Python 3.13](https://www.python.org/downloads/) and [Node.js 22](https://nodejs.org/) or newer. All commands are for PowerShell.

1. Install FFmpeg, then open a new PowerShell window:

   ```powershell
   winget install --id Gyan.FFmpeg
   ```

2. Get Dhwani and build it:

   ```powershell
   git clone https://github.com/koti-swamy/dhwani.git
   cd dhwani
   mkdir songs
   python -m pip install -r requirements.txt
   npm --prefix frontend ci
   npm --prefix frontend run build
   ```

3. Copy your music into the `songs` folder and start Dhwani, then open http://localhost:8000:

   ```powershell
   .\start_dhwani.ps1
   ```

If Windows says that running scripts is disabled, use `powershell -ExecutionPolicy Bypass -File .\start_dhwani.ps1`.
If YouTube downloads stop working, run `python -m pip install -U "yt-dlp[default]"`.
For voice commands on an NVIDIA card, install [cuBLAS for CUDA 12 and cuDNN 9](https://github.com/SYSTRAN/faster-whisper#gpu).

### Certificate for phones

Run this once in Dhwani's folder with your computer's Wi-Fi address. Docker does it for you.

```powershell
winget install --id FiloSottile.mkcert
```

Open a new PowerShell window, then:

```powershell
mkdir certs
mkcert -cert-file certs\dhwani.pem -key-file certs\dhwani-key.pem localhost 127.0.0.1 192.168.1.20
copy "$(mkcert -CAROOT)\rootCA.pem" certs\
```

Never share `dhwani-key.pem` or mkcert's `rootCA-key.pem`.

### Models for Indian-language lyrics

Optional, for an NVIDIA card with 4 GB or more and about 10 GB of disk space. Accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core), then run in Dhwani's folder:

```powershell
python -m venv lyrics-models\venv
lyrics-models\venv\Scripts\python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126
lyrics-models\venv\Scripts\python -m pip install demucs transformers accelerate sentencepiece soundfile huggingface_hub -r requirements.txt
lyrics-models\venv\Scripts\hf auth login
lyrics-models\venv\Scripts\hf download bodhan-ai/indic-transcribe-core --exclude "nemo/*" --exclude "triton/*" --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\hf download MIT/ast-finetuned-audioset-10-10-0.4593 --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
```

## Settings

All are optional. Copy [.env.example](.env.example) to `.env`, change what you need, and start Dhwani again.

| Name | Works with | Meaning |
|---|---|---|
| `DHWANI_PASSWORD` | Both | Ask for this password, with any username |
| `WHISPER_MODEL` | Both | Speech model. Default: `small` with Docker, `large-v3-turbo` with a graphics card or without Docker |
| `OLLAMA_URL` | Both | Address of Ollama, for **Ask AI** playlists |
| `DHWANI_SEARCH_KEY` | Both | Brave Search key, to find unknown songs by their lyrics |
| `DHWANI_SONGS` | Docker | Your music folder. Default: `songs` |
| `DHWANI_HOST` | Docker | This computer's Wi-Fi address, for phones |
| `DHWANI_HTTP_PORT`, `DHWANI_HTTPS_PORT` | Docker | Ports. Default: `8000` and `8443` |
| `HF_TOKEN` | Docker with an NVIDIA card | Hugging Face token, for the best lyrics |
| `DHWANI_SONGS_DIR` | Without Docker | Your music folder. Default: `songs` |
| `DHWANI_DB` | Without Docker | Library database. Default: `dhwani.db` |
| `DHWANI_INDIC_DIR` | Without Docker | Folder of the lyrics models. Default: `lyrics-models` |
| `DHWANI_METADATA_JSON` | Without Docker | List with clean titles and cover ids. Default: `Downloads\youtube_urls.json` |
| `OLLAMA_MODEL` | Without Docker | Default: `llama3.1:8b` |
| `WHISPER_LYRICS_MODEL` | Without Docker | Model that writes lyrics on an NVIDIA card. Default: `large-v3` (3 GB) |
| `WHISPER_FALLBACK_LANGUAGES` | Without Docker | Tried when a name isn't recognised in English. Default: `te,hi` |

## Safety and privacy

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
