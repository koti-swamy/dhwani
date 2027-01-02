# Setup help

Start with the [quick start](https://github.com/koti-swamy/dhwani#quick-start-with-docker). This page has the details.

## If it doesn't start

| Message | What to do |
|---|---|
| `docker` is not recognized, or command not found | Run the setup, which offers to install Docker, then open a new window. If Docker is only inside WSL, run `wsl` first, then your command |
| `unknown command: docker compose`, or `unknown shorthand flag: 'f' in -f` | On Ubuntu, run `sudo apt install docker-compose-v2`, or use `docker-compose` with a hyphen |
| `permission denied` with `docker.sock` | Run `bash setup.sh`, which offers to fix it, then log out and in again |
| `port is already allocated`, or `address already in use` | Run the setup again, or put `DHWANI_HTTP_PORT=8001` and `DHWANI_HTTPS_PORT=8444` in `.env` and start again |

## What the setup does

It checks Docker, or installs it if you say yes, and starts it if needed. It makes `.env` for your settings, asks about your phone and your music folder, picks other ports if 8000 or 8443
is taken, gets the newest version (about 420 MB the first time), and starts it. If you have an NVIDIA graphics card, it asks whether to use it.

## Without the script

Install [Docker Desktop](https://docs.docker.com/get-docker/) and open it. Then, in a terminal:

```
git clone https://github.com/koti-swamy/dhwani.git
cd dhwani
mkdir songs
docker compose up -d
```

Copy your music into the `songs` folder, open http://localhost:8000 and choose **Add** > **Scan for new songs**.

- **To use another music folder,** copy `.env.example` to `.env` and put its path in `DHWANI_SONGS`. Then run `docker compose up -d` again.
- **For phones,** put the computer's Wi-Fi address in `DHWANI_HOST` in the same file. On a Mac, `ipconfig getifaddr en0` usually shows it.
- **To update,** run `git pull`, `docker compose pull` and `docker compose up -d`.

## Back up your library

Likes, playlists, lyrics and corrections are in one file, apart from your music. In the `dhwani` folder:

```
docker compose stop
docker compose cp dhwani:/data/dhwani.db dhwani-backup.db
docker compose start
```

Keep `dhwani-backup.db`, your music folder and `.env` somewhere safe. Don't share `.env`: it can hold a password.

**To restore it, or to move to another computer,** set up Dhwani there with the same music folder, put `dhwani-backup.db` in the `dhwani` folder, and run the commands
below. This replaces the library that is there now. Use the same version of Dhwani or a newer one.

```
docker compose stop
docker compose cp dhwani-backup.db dhwani:/data/dhwani.db
docker compose start
```

On another computer, set up your phones again too: the certificate is a new one.

## A forgotten PIN of a space

In the folder of Dhwani on your computer, with the name of the space:

```
docker compose exec dhwani python spaces.py reset-pin "Amma"
```

The space then opens without a PIN. Its songs, likes and playlists stay, and you can set a new PIN in Dhwani.

## Uninstall

1. If your music is in the `songs` folder inside `dhwani`, move it somewhere else first. [Back up your library](#back-up-your-library) if you may come back.
2. In the `dhwani` folder, run the command below. It **deletes your library**, the speech models and the app, but not your music files.

   ```
   docker compose down -v --rmi all
   ```

3. Remove [the icons](#dhwani-in-the-start-menu-on-the-desktop-and-on-the-taskbar). If Docker is inside WSL, also undo
   [the phone connection](#phones-with-docker-inside-wsl) and [the start with Windows](#keep-dhwani-running-inside-wsl).
   On Windows, this command removes the link that the **Update** button used: `Remove-Item HKCU:\Software\Classes\dhwani-update -Recurse`
4. Delete the `dhwani` folder.
5. On each phone or tablet, remove the app, and the certificate in the settings where you installed it.

Docker stays, as other programs may use it. If you don't need it, uninstall it like any other program.

## Phones with Docker inside WSL

Docker inside WSL is only open to the computer itself. If you say yes to the phone question, Windows passes on what devices on your Wi-Fi send to
Dhwani's two ports, and a firewall rule named "Dhwani for phones" lets them in. If the computer gets another address, run the setup again.
A restart of the computer can break this connection, so a scheduled task, also named "Dhwani for phones", checks it when you log in and repairs it.

To undo it, open PowerShell as administrator, and use your computer's Wi-Fi address and Dhwani's ports:

```powershell
netsh interface portproxy delete v4tov4 listenaddress=192.168.1.20 listenport=8000
netsh interface portproxy delete v4tov4 listenaddress=192.168.1.20 listenport=8443
Remove-NetFirewallRule -DisplayName "Dhwani for phones"
Unregister-ScheduledTask -TaskName "Dhwani for phones"
```

## Keep Dhwani running inside WSL

Windows stops Ubuntu, and Dhwani with it, soon after you close its last window. The setup can start Dhwani with Windows and keep it running without a
window. This uses some memory all the time. To undo it, press **Windows + R**, type `shell:startup`, and delete the shortcut named **Keep Dhwani running**.

## Dhwani in the Start menu, on the desktop and on the taskbar

On Windows, the setup can add Dhwani to the Start menu and the desktop. It then opens in its own window, in Chrome or Edge.

- **To pin it to the taskbar,** press the Windows key, type `dhwani`, right-click **Dhwani** and choose **Pin to taskbar**. Windows doesn't let the setup do this.
- **To remove it,** delete the icon on the desktop. In the Start menu, right-click **Dhwani**, choose **Open file location** and delete the shortcut.

On other computers, use your browser's option to install Dhwani as an app.

## NVIDIA graphics card

Voice commands are faster and lyrics better. This version is built on your computer and takes several GB.

1. Update your NVIDIA driver.
2. Run the setup and answer **y** when it asks to use the graphics card. On Ubuntu, it can also install the
   [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) that Docker needs.

To choose without being asked, use `bash setup.sh --gpu` or `--no-gpu` on Ubuntu, and add `-Gpu` or `-NoGpu` on Windows.

**For the best lyrics in Indian languages** (4 GB graphics card, about 20 GB of disk space), answer **y** when the setup asks about better lyrics.
Without this, Dhwani works too, and Whisper writes missing lyrics, with more mistakes. The setup tells you to:

1. Log in to [Hugging Face](https://huggingface.co/join) and accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core).
2. Make a **Read** [token](https://huggingface.co/settings/tokens) and paste it into the setup, which saves it in `.env` as `HF_TOKEN`. Don't share it.
3. Wait for the download. `docker compose logs -f` shows `[lyrics models] Ready` when the models (about 5.5 GB) are there.

If lyrics are slow, give Docker 6 GB of memory or more.
