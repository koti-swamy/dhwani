# Setup guide for coding agents

You are a coding agent, and your user wants Dhwani on this computer. Dhwani is a music player that runs in Docker. Follow the steps in order.

## Rules

- **Ask, don't assume.** Ask the user every question in step 2 that applies. Don't pick an answer for them.
- **Never run `docker compose down -v`** or remove Docker volumes. That deletes the user's library.
- **Never move, rename or delete music.**
- **Never ask for a password or token in the chat,** and never print `.env` or run `docker compose config`: both can show them.
- **Leave to the user:** passwords, Windows permission windows, the terms of Docker and Hugging Face, and restarts.
- **Keep Dhwani on the home network.** Don't open it to the internet.

## 1. Look at the computer

Only read; change nothing yet.

| Check | How |
|---|---|
| System | Windows, WSL, Ubuntu or macOS. On other Linux systems, the user installs Docker first |
| Docker | `docker info`. On Windows without it, also try `wsl -e docker info` |
| Is Dhwani there already? | `docker ps -a --filter label=com.docker.compose.project=dhwani --format "{{.Labels}}"` shows its folder after `working_dir=`. On Windows with Docker in WSL, put `wsl -e` in front |
| NVIDIA card | `nvidia-smi` |
| Space | About 8 GB of memory and 5 GB of free disk space. With a graphics card, about 25 GB |

If Dhwani is there already, tell the user where, and use that folder. A second copy would replace the first one.

## 2. Ask the user

Tell the user what you found, then ask the questions that apply. If you have a tool for asking questions, use it.

| Ask | Only if | Answer |
|---|---|---|
| Which folder should Dhwani go in? | It is not there yet | |
| Where is your music? Dhwani also saves covers and new songs there, and moves songs deleted in Dhwani to `.deleted` inside it | Always | `--music PATH`, or `--music songs` for an empty folder inside Dhwani |
| May I install or start Docker? | It is missing or not running | `docker=` |
| Use the graphics card? Better lyrics and faster voice commands, but a long build and several GB more | There is an NVIDIA card | `gpu=` |
| May I install the NVIDIA Container Toolkit? It restarts Docker and all its containers | Ubuntu or WSL, with the graphics card, if Docker can't use the card yet | `nvidia-toolkit=` |
| Set up better lyrics for Indian languages? It needs a free Hugging Face account and about 15 GB more | The graphics card has 4 GB of memory or more and will be used | `better-lyrics=` |
| Use Dhwani on a phone or tablet on the same Wi-Fi? | Always | `phone=` |
| Let Windows pass on what phones send to Dhwani? It adds a firewall rule and a task. Not on public Wi-Fi | Docker is inside WSL, and phone is yes | `firewall=` |
| Start Dhwani with Windows and keep it running? | Docker is inside WSL | `keep-running=` |
| Add Dhwani to the Start menu? | Windows or WSL | `start-menu=` |
| Put Dhwani on the desktop too? | Windows or WSL | `desktop=` |

Each answer is `yes` or `no`. Then show the user your plan and wait for their OK.

## 3. Run the setup

Use the user's answers. A first start can take several minutes, and 30 or more with the graphics card, so run it in the background if you can.

**Windows,** in PowerShell, in the folder that will hold the `dhwani` folder. This downloads Dhwani and starts the setup, also when Docker is inside WSL:

```powershell
$env:DHWANI_ANSWERS = "docker=yes gpu=no phone=yes start-menu=yes desktop=no"
$env:DHWANI_MUSIC = "D:\Music"
irm https://koti-swamy.github.io/dhwani/install.ps1 | iex
```

To run it again later, use the same commands.

**Ubuntu, also inside WSL:**

```bash
git clone https://github.com/koti-swamy/dhwani.git
cd dhwani
bash setup.sh --answers "docker=yes gpu=no phone=yes" --music "/home/me/Music"
```

**macOS** has no setup script. Follow [without the script](setup-help.md#without-the-script), and put the music folder in `.env` as `DHWANI_SONGS`.

The setup asks nothing when it has answers. If it stops:

| It says | Do this |
|---|---|
| "An answer is missing" (exit code 3) | Ask the user that question, add the answer and run it again |
| "This needs the user's password" | Give the user the command it shows, for their own terminal. Wait until they say it is done |
| "The Hugging Face token is not in .env yet" | Go to step 4 |
| Restart, or open Docker Desktop | Ask the user to do it and to tell you when it is done. Then run it again |
| Anything else | Read the message, then [setup help](setup-help.md#if-it-doesnt-start). Don't guess |

## 4. Hugging Face, only for better lyrics

Dhwani needs access to one model, `bodhan-ai/indic-transcribe-core`. The other models are open. Give the user these steps, with the full path of `.env`:

1. **Log in** to [Hugging Face](https://huggingface.co/login), or [sign up](https://huggingface.co/join) for free and confirm your email address.
2. **Get access:** open [the model's page](https://huggingface.co/bodhan-ai/indic-transcribe-core). Read the licence, fill in the short form (organisation, country and what you will use it for), tick
   the box and send it. Access is given at once. The makers of the model get your details.
3. **Make a token:** open [this page](https://huggingface.co/settings/tokens/new?tokenType=read&displayName=Dhwani) with the same account. The type **Read** is already chosen. Create the token and copy it: it starts with `hf_` and is shown only once.
4. **Save it:** open the file `.env` in the `dhwani` folder, paste the token directly after `HF_TOKEN=`, and save.
   On Windows: `notepad .env`. On Ubuntu: `nano .env`.

Then say this, and **stop and wait**:

> Please don't paste the token here in the chat. Tell me when you have added it to `.env`, and I'll continue.

Don't go on, and don't read `.env`, until the user says that it is added. Then run the setup from step 3 again with `better-lyrics=yes`. It tests the token:

| It says | Ask the user to |
|---|---|
| "The Hugging Face token is not in .env yet" | Check that they saved the file, and that it is the right `.env` |
| "Hugging Face doesn't know this token" | Copy it again, or make a new one |
| "The token can't open the model yet" | Do step 2 with the account that made the token |

Wait for the user each time. If they change their mind, use `better-lyrics=no`. The models are downloaded after Dhwani has started, about 5.5 GB: `docker compose logs dhwani` then shows `[lyrics models] Ready`.

## 5. Check that it works

The setup ends with "Dhwani is ready" and the address, usually http://localhost:8000. Use the port it shows.

1. Open `/api/health` there. It should say `"status": "ok"`. If the user has set a password, it asks for it: let the user check in the browser.
2. If `tracks` is 0 although there is music, send an empty POST request to `/api/reindex`, then look again.
3. Compare the number of songs with the music files in the folder: MP3, FLAC, M4A, OGG, Opus and WAV.

## 6. Tell the user

- The address, how many songs were found, and what you installed or changed.
- **For lyrics:** choose **Add** > **Fetch details and lyrics**.
- **For the phone:** open **Offline** on the computer, scan the code and follow the three steps.
- **To update:** choose **Update** in Dhwani when it says that there is a new version.
- **Anything you skipped** or could not check.
