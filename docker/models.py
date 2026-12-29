"""Download the models for lyrics in Indian languages into the data volume, once, while Dhwani already runs.

Only in an image that has their packages (docker-compose.gpu.yml with HF_TOKEN in .env), and only with an NVIDIA graphics card.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import threading
from typing import Callable

RETRY_SECONDS = 30 * 60
MODEL_PAGE = "https://huggingface.co/bodhan-ai/indic-transcribe-core"
# The versions that Dhwani was tested with. The second one comes with program code, so a newer one is never taken by itself
AST = ("MIT/ast-finetuned-audioset-10-10-0.4593", "f826b80d28226b62986cc218e5cec390b1096902")
INDIC = ("bodhan-ai/indic-transcribe-core", "fbc3f7fa0c35b68b5a1ee08f5dfd7c4d8099b0f0")

UNUSED = ["nemo/*", "triton/*", "*.bin", "*.onnx"]  # the same models for other programs


class NoAccess(Exception):
    """Hugging Face doesn't let this token have the model."""


def _say(text: str) -> None:
    print(f"[lyrics models] {text}", flush=True)


def _fetch(home: Path, repo: str, revision: str, token: str) -> None:
    """Put a model where the app looks for it, but only once all of it is there."""
    from huggingface_hub import snapshot_download

    name = "models--" + repo.replace("/", "--")
    unfinished, finished = home / "hf" / "unfinished", home / "hf" / "hub" / name
    if finished.is_dir():
        return
    # Real files: the usual download only links to a folder shared by all models, and those links break when a model is moved
    place = unfinished / name / "snapshots" / revision
    snapshot_download(repo, revision=revision, local_dir=str(place), token=token or None, ignore_patterns=UNUSED)
    shutil.rmtree(place / ".cache", ignore_errors=True)  # notes about the download
    (unfinished / name / "refs").mkdir(exist_ok=True)
    (unfinished / name / "refs" / "main").write_text(revision)
    finished.parent.mkdir(parents=True, exist_ok=True)
    (unfinished / name).rename(finished)


def fetch_all(home: Path, token: str) -> None:
    from demucs.pretrained import get_model
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError, RepositoryNotFoundError

    _say("Downloading, about 5.5 GB. Dhwani works meanwhile, and better lyrics follow by themselves")
    get_model("htdemucs")  # kept in HF_HOME
    _fetch(home, *AST, "")
    try:
        _fetch(home, *INDIC, token)  # last: the app starts to use them when this one is there
    except (GatedRepoError, RepositoryNotFoundError) as exc:
        raise NoAccess from exc
    except HfHubHTTPError as exc:
        if exc.response is not None and exc.response.status_code in (401, 403):
            raise NoAccess from exc
        raise


def start(home: Path, ready: Callable[[], None]) -> threading.Thread | None:
    """Download what is missing in the background, then call `ready`. Returns None if there is nothing to do."""
    import indic
    import joint
    import voice

    if not joint.python().is_file() or indic.folder() is not None:
        return None
    if not voice.has_graphics_card():
        _say("No NVIDIA graphics card was found, so the simpler lyrics are used")
        return None
    token = os.environ.get("HF_TOKEN", "").strip()
    if not token:
        _say("HF_TOKEN is not set in .env, so the simpler lyrics are used")
        return None

    def work() -> None:
        while True:
            try:
                fetch_all(home, token)
                _say("Ready")
                ready()
                return
            except NoAccess:
                _say(f"Hugging Face refused the download. Accept the terms on {MODEL_PAGE} with the account of your HF_TOKEN,"
                     " check the token, then restart Dhwani")
                return
            except Exception as exc:
                _say(f"The download stopped and goes on in {RETRY_SECONDS // 60} minutes: {type(exc).__name__}: {str(exc)[:200]}")
                threading.Event().wait(RETRY_SECONDS)

    thread = threading.Thread(target=work, name="lyrics-models", daemon=True)
    thread.start()
    return thread
