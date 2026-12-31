# Set up without Docker (Windows)

Most people should use the [quick start](../README.md#quick-start-with-docker) instead: it does all of this for you.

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
To update, run `git pull` and the `pip` and `npm` commands of step 2 again.
If YouTube downloads stop working, run `python -m pip install -U "yt-dlp[default]"`.
For voice commands on an NVIDIA card, install [cuBLAS for CUDA 12 and cuDNN 9](https://github.com/SYSTRAN/faster-whisper#gpu).

## Certificate for phones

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

## Phone and tablet

[Make the certificate](#certificate-for-phones), then run `.\start_dhwani_https.ps1`. On the device, open `https://<address>:8443/dhwani-ca.crt`,
continue past the warning and download it, then:

- **iPhone and iPad:** in Settings > General, install it under **VPN & Device Management**, then switch it on under **About** > **Certificate Trust Settings**.
- **Android:** search Settings for "CA certificate" and install the file.
- **Install the app:** open `https://<address>:8443`. In Safari, choose Share > **Add to Home Screen**. In Chrome, choose ⋮ > **Add to Home screen** > **Install**.

## Models for Indian-language lyrics

Optional, for an NVIDIA card with 4 GB or more and about 10 GB of disk space. Accept the terms of [Indic-Transcribe](https://huggingface.co/bodhan-ai/indic-transcribe-core), then run in Dhwani's folder:

```powershell
python -m venv lyrics-models\venv
lyrics-models\venv\Scripts\python -m pip install torch==2.14.1 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu126
lyrics-models\venv\Scripts\python -m pip install -r docker\requirements-lyrics.txt -r requirements.txt
lyrics-models\venv\Scripts\hf auth login
lyrics-models\venv\Scripts\hf download bodhan-ai/indic-transcribe-core --exclude "nemo/*" --exclude "triton/*" --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\hf download MIT/ast-finetuned-audioset-10-10-0.4593 --cache-dir lyrics-models\hf\hub
lyrics-models\venv\Scripts\python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
```

## Settings

See [all settings](settings.md): use those marked "Both" or "Without Docker".
