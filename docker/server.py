"""Start Dhwani in its container: http on port 8000, and https on 8443 for phones and tablets.

Both ports are served by one process, because the song worker and the device list must exist only once.
serve.py starts it again if it crashes or hangs.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
from pathlib import Path
import re
import subprocess
import sys

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path[:0] = [str(BACKEND), str(Path(__file__).resolve().parent)]

import serve  # noqa: E402

DATA = Path(os.environ.get("DHWANI_DATA_DIR", "/data"))
PUBLIC = DATA / "certs"  # the app offers rootCA.pem from here to phones
PRIVATE = DATA / "private"
CA, CA_KEY = PUBLIC / "rootCA.pem", PRIVATE / "rootCA-key.pem"
CERT, KEY = PRIVATE / "dhwani.pem", PRIVATE / "dhwani-key.pem"
NAMES = PRIVATE / "names.txt"  # what CERT was made for
HOME = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
CERT_DAYS = 800  # iPhones refuse more than 825
RENEW_SECONDS = 60 * 24 * 60 * 60


def addresses(text: str) -> list[str]:
    """The home addresses in DHWANI_HOST. Others are refused: the app only lets home addresses add songs."""
    found = []
    for part in filter(None, re.split(r"[,\s]+", text)):
        try:
            ip = ipaddress.IPv4Address(part)
        except ValueError:
            sys.exit(f"[dhwani] DHWANI_HOST must be an address like 192.168.1.20, not {part!r}")
        if not any(ip in ipaddress.ip_network(net) for net in HOME):
            sys.exit(f"[dhwani] DHWANI_HOST must be an address on your home network, not {part}")
        found.append(str(ip))
    return found


def _openssl(*args: str) -> None:
    done = subprocess.run(["openssl", *args], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"[dhwani] The certificate could not be made: {done.stderr.strip()}")


def _request(config: Path, name: str, key: Path, out: Path, extensions: str, *args: str) -> None:
    config.write_text(f"[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\nCN={name}\n[ext]\n{extensions}\n")
    _openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-sha256",
             "-config", str(config), "-keyout", str(key), "-out", str(out), *args)
    config.unlink()


def make_certificates(hosts: list[str]) -> None:
    """A certificate for this computer, signed by an authority that is made once and stays in the data volume."""
    PUBLIC.mkdir(parents=True, exist_ok=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    PRIVATE.chmod(0o700)
    config = PRIVATE / "openssl.cnf"
    if not (CA.is_file() and CA_KEY.is_file()):
        # Phones trust this authority, so it is limited to home addresses: it can't vouch for any website
        limits = ",".join(f"permitted;IP:{net.network_address}/{net.netmask}" for net in map(ipaddress.ip_network, HOME))
        _request(config, "Dhwani home CA", CA_KEY, CA,
                 "basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n"
                 f"nameConstraints=critical,permitted;DNS:localhost,{limits}", "-days", "3650")
        NAMES.unlink(missing_ok=True)
    names = ",".join(["DNS:localhost", *(f"IP:{ip}" for ip in dict.fromkeys(["127.0.0.1", *hosts]))])
    if NAMES.is_file() and NAMES.read_text() == names and CERT.is_file() and KEY.is_file():
        if subprocess.run(["openssl", "x509", "-checkend", str(RENEW_SECONDS), "-noout", "-in", str(CERT)], capture_output=True).returncode == 0:
            return
    _request(config, "Dhwani", KEY, CERT,
             "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
             f"subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\nsubjectAltName={names}",
             "-days", str(CERT_DAYS), "-CA", str(CA), "-CAkey", str(CA_KEY))
    NAMES.write_text(names)


async def _both() -> None:
    import uvicorn

    import main

    common = {"host": "0.0.0.0", "timeout_graceful_shutdown": 3}
    http = uvicorn.Server(uvicorn.Config(main.app, port=8000, **common))
    # The app itself is started and stopped by the first server only
    https = uvicorn.Server(uvicorn.Config(main.app, port=8443, lifespan="off", ssl_certfile=CERT, ssl_keyfile=KEY, **common))
    first = asyncio.create_task(http.serve())
    while not http.started:
        if first.done():
            sys.exit(3)
        await asyncio.sleep(0.05)
    second = asyncio.create_task(https.serve())
    import importer
    import models

    models.start(Path(os.environ["DHWANI_INDIC_DIR"]), importer.start_worker)
    await asyncio.wait({first, second}, return_when=asyncio.FIRST_COMPLETED)
    http.should_exit = https.should_exit = True
    await asyncio.gather(first, second)


def _server() -> None:
    logging.getLogger("uvicorn.access").addFilter(lambda record: "/api/health" not in record.getMessage())
    try:
        asyncio.run(_both())
    except KeyboardInterrupt:  # docker stop
        pass


if __name__ == "__main__":
    os.chdir(BACKEND)
    if sys.argv[1:2] == ["--server"]:
        _server()
    else:
        hosts = addresses(os.environ.get("DHWANI_HOST", ""))
        make_certificates(hosts)
        print("[dhwani] On this computer:  http://localhost:8000", flush=True)
        for host in hosts:
            print(f"[dhwani] Phone or tablet:   https://{host}:8443   (trust it once: https://{host}:8443/dhwani-ca.crt)", flush=True)
        sys.exit(serve.run(["--port", "8000"], program=__file__))
