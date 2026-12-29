# Dhwani

A self-hosted music player for your own songs, made for Indian music: lyrics that follow the singing in Telugu, Tamil, Hindi and
other languages, voice control ("Hey Dhwani") that finds song names by their sound, and an installable app for phone and tablet.
Your songs stay on your computer, and speech recognition runs there too.

<a href="https://koti-swamy.github.io/dhwani/tour/lyrics.mp4"><img src="docs/tour/lyrics.gif" width="720" alt="Lyrics that follow the singing: preview, click for the video"></a>

**Lyrics that follow the singing:** words take on colour as they are sung. Tap a line in full screen to jump to it.

**[Quick start with Docker](#quick-start-with-docker)** · **[Watch the full tour](https://koti-swamy.github.io/dhwani/tour/tour.mp4)**

## Tour

**[Watch the full tour](https://koti-swamy.github.io/dhwani/tour/tour.mp4)** (3 minutes, no sound), or click a preview for its video. The songs, covers and lyrics in it are made up.

| Feature | Preview |
|---|---|
| **Play and browse**<br>Your own MP3s with mixes made from what you play, colour themes for the time of day, search that forgives spelling mistakes, and a sleep timer. | <a href="https://koti-swamy.github.io/dhwani/tour/playing.mp4"><img src="docs/tour/playing.gif" width="520" alt="Play and browse: preview, click for the video"></a> |
| **Voice control**<br>Tap the mic or say "Hey Dhwani", then name a song. It is understood on your computer, not in the cloud. | <a href="https://koti-swamy.github.io/dhwani/tour/voice.mp4"><img src="docs/tour/voice.gif" width="520" alt="Voice control: preview, click for the video"></a> |
| **Add songs**<br>Paste a link and check the details first, scan your own music folder, or add many songs with a CSV file. Only add songs you have the right to download. | <a href="https://koti-swamy.github.io/dhwani/tour/adding.mp4"><img src="docs/tour/adding.gif" width="520" alt="Add songs: preview, click for the video"></a> |
| **Fetch details and lyrics**<br>One button fills in missing films, composers, singers and languages, tidies titles that are only a file's name, then finds the lyrics. It asks you nothing, and you can stop it at any time. | <a href="https://koti-swamy.github.io/dhwani/tour/fetch.mp4"><img src="docs/tour/fetch.gif" width="520" alt="Fetch details and lyrics: preview, click for the video"></a> |
| **Playlists**<br>Save the queue as a playlist, or add any song from its menu. | <a href="https://koti-swamy.github.io/dhwani/tour/playlists.mp4"><img src="docs/tour/playlists.gif" width="520" alt="Playlists: preview, click for the video"></a> |
| **Phone and tablet**<br>Install it like an app, and keep every song on the device to play away from home. | <a href="https://koti-swamy.github.io/dhwani/tour/phone.mp4"><img src="docs/tour/phone.gif" width="520" alt="Phone and tablet: preview, click for the video"></a> |

The waits for the voice command and the link check are cut from the videos. Fetching is shown with made-up answers and is much faster than in real use, where it can take a few minutes per song. Some matches can be wrong, and you can correct them in the song's details.

## What you need

A laptop or desktop computer that stays on while you listen at home. Sizes marked * are estimates.

| | With Docker | Without Docker |
|---|---|---|
| System | Windows 10/11, macOS or Linux, 64-bit | Windows 10/11 (the start scripts are for Windows) |
| Software | [Docker](https://docs.docker.com/get-docker/) with Compose; on Windows, Docker Desktop also needs WSL 2 | [Python 3.13](https://www.python.org/downloads/), [Node.js 22](https://nodejs.org/) or newer, FFmpeg |
| Memory | 8 GB* | 8 GB*, or 16 GB* with the Indian-language models |
| Disk, besides your songs | 5 GB*: the app is 1.2 GB (about 420 MB to download) and the speech model 0.5 GB. Building the app yourself needs more for a while | 3 GB*: the speech model is 1.6 GB |

- **Internet:** for setting up, adding songs by link, and finding lyrics and song details. Playing saved songs works without it.
- **NVIDIA graphics card (optional):** voice commands are faster and lyrics better. It adds a 3 GB model for lyrics. With Docker it also needs an up-to-date NVIDIA driver,
  and on Linux the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
  Without Docker, voice commands on the card need [cuBLAS for CUDA 12 and cuDNN 9](https://github.com/SYSTRAN/faster-whisper#gpu).
- **Best Indian-language lyrics (optional):** an NVIDIA card with 4 GB or more, a free Hugging Face account, and more disk space: about 10 GB without Docker, 20 GB* with it.
- **Accounts:** none for the normal setup; the Whisper speech models download without a login. Only the Indian-language model needs one: each user accepts its terms
  and logs in with their own account.
- **Phone or tablet (optional):** the same Wi-Fi as the computer, and Chrome on Android or Safari on iPhone and iPad. Saving songs takes about as much space as the MP3s.
- **Microphone (optional):** only for voice control.

## Download

With [Git](https://git-scm.com/downloads):

```
git clone https://github.com/koti-swamy/dhwani.git
cd dhwani
```

Or on the GitHub page, choose **Code** > **Download ZIP**, unpack it, and open a terminal in that folder. Then choose one of the two ways below.

## Quick start with Docker

Python, FFmpeg and yt-dlp are inside, so you only install Docker. Run from this folder:

```
docker compose up -d
```

Open http://localhost:8000. The first start downloads the ready-made app (about 420 MB), for Intel, AMD and ARM computers, including Macs with Apple chips.
If it can't be downloaded, it is built from this folder instead, which takes a few minutes. Songs that are in the `songs` folder at the first start are
added by themselves; for later ones, choose **Scan for new songs** on the **Add** page. You can also add songs by link there. The speech model (about 500 MB) is downloaded the first time it is needed.

**Settings:** copy `.env.example` to `.env`, change what you need, and run the command again.

**Details and lyrics:** nothing is searched by itself. Choose **Fetch details and lyrics** on the **Add** page when you want it. It fills in an empty film,
composer, singer or language from YouTube and Apple's catalogue, then looks for each song's lyrics under its real title (up to 1–2 minutes per song,
longer without a graphics card). If a song has no video link and Apple doesn't know its name (such as `track 01.mp3`), Dhwani listens to it and searches
for what is sung, which takes a few minutes per song. The best match is used even if it isn't certain, so some details may be
wrong; you can correct them. What a song already has is never replaced, and you are not asked anything.

**Phone and tablet:** set `DHWANI_HOST` in `.env` to this computer's Wi-Fi address (such as `192.168.1.20`) and run the command again. The certificate is made
for you. Then follow [Set up a phone or tablet](#set-up-a-phone-or-tablet-once) with these addresses:

- "Trust CA": `https://<address>:8443/dhwani-ca.crt`
- "Phone/Tablet": `https://<address>:8443`

**NVIDIA graphics card:** this uses the card and the larger speech model. This version isn't ready-made, so it is built on your computer:

```
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

**Best lyrics for Indian languages** (with that graphics card):

1. Log in to [Hugging Face](https://huggingface.co/join) and accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core) on its page.
2. Make a [token](https://huggingface.co/settings/tokens) of the type **Read**, and put it in `.env` as `HF_TOKEN=...`.
3. Run the command above. The app grows to about 10 GB, and the models (about 5.5 GB) are downloaded once, while Dhwani already works.
   `docker compose logs -f` shows `[lyrics models] Ready` when they are there.

The token stays in `.env` on your computer and is only sent to Hugging Face. To add these models later, do the same; your library is kept.
These models also need memory: with 4 GB for Docker they work but are slow (about 5 minutes a song in a test), so give it 6 GB* or more if your computer has 16 GB. On Windows, that is
`memory=6GB` under `[wsl2]` in the file `.wslconfig` in your user folder, followed by `wsl --shutdown`, which also stops everything else that runs in WSL.

| To | Run |
|---|---|
| See what it is doing | `docker compose logs -f` |
| Stop it (songs and library are kept) | `docker compose down` |
| Update to the newest version | `docker compose pull`, then `docker compose up -d` |
| Update with an NVIDIA graphics card | `git pull`, then the graphics card command above |
| Use your own changes to the code | `docker compose up -d --build` |
| Fix YouTube downloads that stopped working | `docker compose exec dhwani pip install -U "yt-dlp[default]"`, then `docker compose restart` |

- Without a graphics card and `HF_TOKEN`, Whisper alone writes missing lyrics, so lyrics for Indian languages have more mistakes, above all with the
  small speech model used without a card. Fewer unknown songs are recognised, too.
- Docker installed inside WSL, without Docker Desktop, stops soon after the last WSL window is closed, and Dhwani with it. Use Docker Desktop, or keep a WSL window open.
- `docker compose down -v` also deletes the library (likes, playlists, lyrics) and the certificate.
- Don't open these ports to the internet. Docker can hide where a visitor comes from, so the check that only home devices may add or delete songs is weaker.

## Set up without Docker

Install Python 3.13, Node.js 22 or newer, and FFmpeg (`winget install --id Gyan.FFmpeg`; it is needed for adding songs by link, trimming and even
volume). Then run from this folder:

```powershell
python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

### Certificate for phones

Phones and tablets need HTTPS. Docker makes the certificate itself; without Docker, make it once with
[mkcert](https://github.com/FiloSottile/mkcert), using this computer's Wi-Fi address in place of `192.168.1.20`:

```powershell
winget install --id FiloSottile.mkcert
mkdir certs
mkcert -cert-file certs\dhwani.pem -key-file certs\dhwani-key.pem localhost 127.0.0.1 192.168.1.20
copy "$(mkcert -CAROOT)\rootCA.pem" certs\
```

Never share `dhwani-key.pem`, or the `rootCA-key.pem` that mkcert keeps in its own folder.

## Start

| Command | Use it for |
|---|---|
| `.\start_dhwani.ps1` | Laptop only: http://localhost:8000 |
| `.\start_dhwani_https.ps1` | Phone and tablet: microphone, install and offline songs all need HTTPS |

### Set up a phone or tablet (once)

Start `.\start_dhwani_https.ps1` on the laptop, and connect the phone or tablet to the same Wi-Fi. The launcher prints the
two addresses used below.

**iPad (Safari; an iPhone works the same way):**

1. Open the "Trust CA" address, continue past the warning, and allow the download.
2. In Settings > General > VPN & Device Management, tap the downloaded profile and install it.
3. In Settings > General > About > Certificate Trust Settings, switch it on.
4. Open the "Phone/Tablet" address in Safari, then tap Share > **Add to Home Screen**.

**Android tablet or phone (Chrome):**

1. Open the "Trust CA" address, continue past the warning, and download the certificate.
2. In Settings, search for "CA certificate", choose to install one, and pick the downloaded `dhwani-ca.crt`. The menu's
   name and place differ between brands.
3. Open the "Phone/Tablet" address in Chrome, then tap ⋮ > **Add to Home screen** > **Install**.

Then open Dhwani from the home screen and allow the microphone when it asks.

**Songs on your phone or tablet:** at home, open the app over HTTPS, go to Offline and turn on **Keep all songs on this device**.
It saves every song, and any added later whenever the app is open at home. Saved songs always play from that device, so
they work away from home or with the laptop off. If the laptop can't be reached, songs that aren't saved are skipped.
Away from home, "Hey Dhwani" is off and the mic button uses the browser's speech recognition, which needs internet.

## Add songs

Choose **Add** on the laptop, or on a phone or tablet connected to your home Wi-Fi. Songs always download to the laptop:

- **Composer and singer** are separate: edit either one on a song, or search by it with the Composer and Singer filters.
- **One link:** paste a YouTube link, check the suggested details, then download.
- **Correct details:** Dhwani looks each new song up in Apple's public music catalogue, sending only words from its title. Details are
  corrected only if the title and at least two more facts agree (film, singer, length, language). Otherwise it asks you to check them.
- **Compare and choose:** what YouTube and Apple say is shown side by side with a rating, when adding a song and in Edit details.
  **Check my songs** on the Add page does this for the whole library. The first answer is saved where a detail was empty or the title was only the file's name; nothing else changes until you save.
  **Keep as it is** starts switched on for every song. Picking something else switches it off for that song, and one button keeps all the rest.
- **Fetch details and lyrics:** one button on the Add page. Fills in an empty film, composer, singer or language with the
  best match, and replaces a title that is only the file's name, then looks for missing lyrics. Nothing else is replaced, and you are not asked anything. **Check my songs** shows the uncertain ones with the other answers, if you want to choose yourself.
- **Many links:** upload a CSV with one link per row (up to 500). A plain list of links works. With a header row you
  can also give `title`, `artist`, `movie`, `language`, `category` and `mood`; anything left empty is filled in.

Songs download one at a time and carry on after a restart. Voice control knows a new song as soon as it is added.
**Only download songs that are yours, that you have permission for, or that are free to share.** YouTube's terms don't allow
downloading without permission, and you are responsible for what you download. If YouTube downloads stop working, update yt-dlp:
`python -m pip install -U "yt-dlp[default]"`.

**Lyrics and trimming:** each new song is matched with timed lyrics from [LRCLIB](https://lrclib.net) while it is added. Only its
title, artist and film are sent. Whisper on this laptop checks the singing, and FFmpeg cuts talking and other parts that the lyrics
don't have. A part stays in the song if any lyric line is heard in it. This takes about 20–60 seconds per song. Lyrics are shown in English letters below the player, also offline for saved songs.
The uncut MP3 stays in `.originals` inside the songs folder; choose **Undo cut** in the ⋮ menu to bring it back. If no lyrics fit,
the song is kept uncut. Dhwani looks again after 30 days, or within hours if LRCLIB could not be reached.

**Other versions of a song:** your MP3 may be longer, shorter or a little faster than the version LRCLIB timed. So the models described
below listen to every new song and find the parts in which the singing and LRCLIB's times are the same distance apart; each line keeps LRCLIB's spacing inside its part.
Repeats that LRCLIB leaves out are also found by their sound alone, with Whisper's features, so nobody has to understand the words.
Sung parts that LRCLIB leaves out are filled in: with LRCLIB's own line if it is a repeat, or else written from the singing and shown in italics; choose **Correct** to fix them. Film dialogue is left out; rap is kept.
What was heard is kept in `lyrics-models\cache` (3–8 MB per song), so a song is listened to only once. You can delete that folder at any time.

**Songs without timed lyrics:** several models on this laptop work together, in the background after the song is added (1–2 minutes per
song). Demucs separates the voice from the music. Indic-Transcribe hears the voice alone and with quiet music, both at once, and writes
the words in 22 Indian languages. The full Whisper model writes the parts sung in English.
Up to 8 parts of a song are written at once, and waiting LRCLIB songs are listened to five at a time, which takes under a minute per song.
- If LRCLIB has the song's lyrics without times, and they match the singing, those words are used and only the times come from the models.
- Otherwise the heard words are shown in English letters (not a translation). Mistakes are normal, so they are marked "Auto-generated,
  may have mistakes"; choose **Correct** below them to fix lines at home. If the singing is too unclear, no lyrics are shown.

LRCLIB is asked again after 30 days. Its timed lyrics replace these, but never ones you corrected. Older auto-generated lyrics are written
again the same way, once; they stay if the new ones are doubtful. Voice control works meanwhile, also hands-free. If the
graphics card hasn't enough memory for both, the command goes first and that song is started again.

These models are optional and have a folder and a Python of their own; [Models for Indian-language lyrics](#models-for-indian-language-lyrics) says how to
get them. They are Demucs, Indic-Transcribe, Whisper, and [AST](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593), which tells singing from speaking. Without that folder or an NVIDIA graphics card, Whisper alone writes the lyrics.
Built with Indic-Transcribe-core from Bodhan AI / AI4Bharat.

**Letter-by-letter lyrics:** the models above also note when each word is sung. For songs with timed lyrics, Whisper listens once more and notes when every word is sung, so the
letters take on colour with the singing. This takes about 10–60 seconds per song. Lines that can't be heard clearly are timed by estimate.

**Missing lyrics:** **Fetch details and lyrics** on the **Add** page looks for lyrics of every song that has none, on any home device. Songs with
lyrics are left alone, and no song is cut. The laptop does it in the background and continues after a restart. If the singing of a song was
already found too unclear, only LRCLIB is asked again.

**If the server crashes:** the start scripts start it again within about a minute. Checking lyrics can crash the speech library.
A song that was being added is then saved uncut, and its lyrics come later.

**Songs you already have:** copy them into your songs folder and choose **Scan for new songs** on the **Add** page. Folders inside
it are searched too. MP3, FLAC, M4A, OGG, Opus and WAV files work, but older iPhones and iPads may not play OGG and Opus. Title, singer,
composer, film, language and cover come from the file's tags; what you change in Dhwani later is never overwritten. These songs aren't
trimmed. For their lyrics, choose **Fetch details and lyrics** on the **Add** page. If you move a file, Dhwani finds it again. If a file is gone, its song is hidden, and comes back
with its likes and playlists when the file does.

**Deleting:** choose **Delete song** in a song's ⋮ menu. It disappears from every device, and the MP3 moves to `.deleted`
inside your songs folder. To free the space, empty that folder. To bring a song back, move the MP3 to your songs folder and
choose **Scan for new songs** on the **Add** page.

## Playing

- **⋮ on a song:** play next, add to or remove from the queue, add to a playlist, edit, delete.
- **Sleep timer (moon):** pick any time up to 11 h 59 min, from a dropdown or, on a phone, by sliding the wheels. The music fades
  out at the end. It can also stop at the end of the song.
- **Even volume (wave lines):** plays loud songs a little quieter. The MP3s aren't changed. iPhones and iPads don't let
  web pages set the volume, so it does nothing there.
- **Your mixes:** Recently played, Most played, Forgotten favourites and New songs appear once there are enough songs for them.
- **Away from home:** likes and plays are kept on the phone and sent to the laptop when you are back.
- **Play on another device (screen and speaker):** open Dhwani on both devices at home, then pick one to move the music
  there and control it. A device that was just opened may need one tap on play first.

## Voice

**During a song, tap the mic:** the song pauses, and you say "pause", "next song" or a name, without "Hey Dhwani". If
nothing is understood, the song carries on where it stopped. When no song is playing, just say "Hey Dhwani".

**"Hey Dhwani" during songs:** on by default. The ear icon next to the mic turns it off for that device. It keeps the mic
open while music plays, which uses more battery; if songs stutter, turn it off and tap the mic instead. With Bluetooth connected it uses the
device's own microphone, because a Bluetooth one turns music into call audio: speak towards the device.

You can also say "stop in 30 minutes", "stop after this song", "cancel sleep timer", "repeat this song" and "repeat off".

Names are matched by sound against your own library. When Dhwani isn't sure it asks "Did you mean…?"; say "yes",
"second" or "no", or tap a name. It remembers what you pick, and you can remove wrong ones under **Add**.

## Settings

Put them in a file named `.env` in this folder ([.env.example](.env.example) is a sample to copy), or set them as environment variables.

| Name | Default | Meaning |
|---|---|---|
| `DHWANI_SONGS_DIR` | `songs` here | Folder with your songs |
| `DHWANI_PASSWORD` | not set | Ask for this password (any username) before using the library |
| `DHWANI_SEARCH_KEY` | not set | Brave Search key. `python identify.py <file>` then also looks on the web for lines heard in an unknown song |
| `HF_TOKEN` | not set | Only for Docker with a graphics card: your Hugging Face token, for the best lyrics in Indian languages |
| `DHWANI_DB` | `dhwani.db` here | Library database |
| `DHWANI_METADATA_JSON` | `Downloads\youtube_urls.json` | Optional list with clean titles and cover ids |
| `OLLAMA_URL`, `OLLAMA_MODEL` | local, `llama3.1:8b` | Optional: helps the "smart playlist" builder |
| `WHISPER_MODEL` | `large-v3-turbo` | Speech recognition model |
| `WHISPER_LYRICS_MODEL` | `large-v3` | Model that writes the English parts of missing lyrics, or all of them without the models below (3 GB download, needs an NVIDIA graphics card; without one, `WHISPER_MODEL` is used) |
| `DHWANI_INDIC_DIR` | `lyrics-models` here | Folder with Demucs, Indic-Transcribe and their Python |
| `WHISPER_FALLBACK_LANGUAGES` | `te,hi` | Languages tried when a name isn't recognised in English |

Without `DHWANI_PASSWORD`, anyone on the same Wi-Fi can use the library and add songs.

## Maintenance (run inside `backend`)

| Command | What it does |
|---|---|
| `python indexer.py` | The same as **Scan for new songs** |
| `python fix_artists.py` | Preview replacements for "Various Artists"; add `--apply` to save |
| `python -m pytest tests` | Run the tests on a temporary database |
| `npm --prefix ../frontend test` | Run the web app's tests |

## Models for Indian-language lyrics

With Docker, [Quick start](#quick-start-with-docker) says how to get them. This is for Windows without Docker, with an NVIDIA graphics card (4 GB or more). First accept the terms of
[Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core) on its page, then run from this folder:

```powershell
python -m venv lyrics-models\venv
lyrics-models\venv\Scripts\python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126
lyrics-models\venv\Scripts\python -m pip install demucs transformers accelerate sentencepiece soundfile huggingface_hub -r requirements.txt
lyrics-models\venv\Scripts\hf auth login
lyrics-models\venv\Scripts\hf download bodhan-ai/indic-transcribe-core --exclude "nemo/*" --exclude "triton/*" --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\hf download MIT/ast-finetuned-audioset-10-10-0.4593 --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
```

## Licence and credits

Dhwani's own code is under the [MIT licence](LICENSE). It comes without songs, lyrics or models. What it uses has its own terms:

- **Libraries:** [Mutagen](https://github.com/quodlibet/mutagen) is GPL-2.0-or-later, so a package that includes it must follow the GPL as a whole.
  The ready-made Docker image is therefore under GPL-3.0-or-later; its licence texts and where to find the source are in `/app/licenses` ([notice](docker/NOTICE.txt)). The other Python libraries it names in `requirements.txt` have permissive licences. FFmpeg is LGPL or GPL, depending on the build.
- **Indic-Transcribe:** Built with Indic-Transcribe-core from Bodhan AI / AI4Bharat, under the Indic Open Model License. Offering it to others as a service may need their approval.
- **What is sent out:** to find lyrics and details, titles, names of films and singers, and short phrases heard in unknown songs are sent to LRCLIB, Apple and YouTube
  (and to Brave, if you set a key). Your music files and what you say to Dhwani on your home network are not.
- **Lyrics** come from [LRCLIB](https://lrclib.net), and belong to their owners. **Song details** come from Apple's search service, which has its own terms.
- **Pictures:** the logo and the scene covers were made with Google's AI.

Dhwani isn't connected with YouTube, Google or Apple. Use it at home for your own music, not as a public service.
