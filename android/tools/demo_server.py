"""A Dhwani to test the app with: its own songs, database, certificate and ports. It never opens the real library.

    python android/tools/demo_server.py 192.168.1.20

Give the address of this computer on the Wi-Fi. FFmpeg and OpenSSL must be on the PATH.
"""
import asyncio
import hashlib
import os
import runpy
import ssl
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "android" / "demo"
HTTP, HTTPS = 8100, 8543
NOTES = {"Morning": 294, "Noon": 370, "Evening": 440}

host = sys.argv[1]
songs = DEMO / "songs"
songs.mkdir(parents=True, exist_ok=True)
for name, note in NOTES.items():
    if not (songs / f"Demo {name}.mp3").exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='0.2*sin(2*PI*{note}*t)*exp(-3*mod(t,0.5))':d=45",
                        "-metadata", f"title=Demo {name}", "-metadata", "artist=Dhwani", str(songs / f"Demo {name}.mp3")], check=True)

# The app folder is the demo folder too: no default can lead to the real database or songs
os.environ.update(
    DHWANI_APP_DIR=str(DEMO), DHWANI_DB=str(DEMO / "demo.db"), DHWANI_SONGS_DIR=str(songs), DHWANI_METADATA_JSON=str(DEMO / "none.json"),
    DHWANI_INDIC_DIR=str(DEMO / "none"), DHWANI_DATA_DIR=str(DEMO), DHWANI_PASSWORD="", DHWANI_UPDATE_CHECK="0", DHWANI_HOST=host,
)
docker = runpy.run_path(str(ROOT / "docker" / "server.py"), run_name="dhwani_docker")  # the same certificates as in Docker
docker["make_certificates"](docker["addresses"](host))
authority = ssl.PEM_cert_to_DER_cert((DEMO / "certs" / "rootCA.pem").read_text())
print("Fingerprint:", hashlib.sha256(authority).hexdigest(), flush=True)

os.chdir(ROOT / "backend")
sys.path.insert(0, str(ROOT / "backend"))
import uvicorn  # noqa: E402

import main  # noqa: E402


async def both() -> None:
    http = uvicorn.Server(uvicorn.Config(main.app, host="0.0.0.0", port=HTTP))
    https = uvicorn.Server(uvicorn.Config(main.app, host="0.0.0.0", port=HTTPS, lifespan="off", ssl_certfile=docker["CERT"], ssl_keyfile=docker["KEY"]))
    first = asyncio.create_task(http.serve())
    while not http.started and not first.done():
        await asyncio.sleep(0.05)
    await asyncio.gather(first, https.serve())


asyncio.run(both())
