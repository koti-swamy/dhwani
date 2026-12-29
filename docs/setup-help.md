# Setup help

Start with the [quick start](https://github.com/koti-swamy/dhwani#quick-start-with-docker). This page has the details.

## If it doesn't start

| Message | What to do |
|---|---|
| `docker` is not recognized, or command not found | Run the setup, which offers to install Docker, then open a new window. If Docker is only inside WSL, run `wsl -d Ubuntu` first |
| `unknown command: docker compose`, or `unknown shorthand flag: 'f' in -f` | On Ubuntu, run `sudo apt install docker-compose-v2`, or use `docker-compose` with a hyphen |
| `permission denied` with `docker.sock` | Run `bash setup.sh`, which offers to fix it, then log out and in again |
| `port is already allocated`, or `address already in use` | Run the setup again, or put `DHWANI_HTTP_PORT=8001` and `DHWANI_HTTPS_PORT=8444` in `.env` and start again |

## What the setup does

It checks Docker, or installs it if you say yes, and starts it if needed. It makes `.env` for your settings, picks other ports if 8000 or 8443
is taken, and starts Dhwani (about 420 MB to download). If you have an NVIDIA graphics card, it asks whether to use it.

## Without the script

Make a `songs` folder with your music in it, inside the `dhwani` folder, and run `docker compose up -d`. Then open http://localhost:8000.

## NVIDIA graphics card

Voice commands are faster and lyrics better. This version is built on your computer and takes several GB.

1. Update your NVIDIA driver.
2. Run the setup and answer **y** when it asks to use the graphics card. On Ubuntu, it can also install the
   [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) that Docker needs.

To choose without being asked, use `bash setup.sh --gpu` or `--no-gpu` on Ubuntu, and add `-Gpu` or `-NoGpu` on Windows.

**For the best lyrics in Indian languages** (4 GB graphics card, about 20 GB of disk space), do this first:

1. Log in to [Hugging Face](https://huggingface.co/join) and accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core).
2. Make a **Read** [token](https://huggingface.co/settings/tokens) and put it in `.env` as `HF_TOKEN=...` (if there is no `.env`, copy `.env.example`). Don't share it.
3. Run the setup with the graphics card. `docker compose logs -f` shows `[lyrics models] Ready` when the models (about 5.5 GB) are there.

If lyrics are slow, give Docker 6 GB of memory or more.
