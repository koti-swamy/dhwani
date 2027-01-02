"""Local, offline speech transcription for Dhwani.

Uses faster-whisper (CTranslate2) on the laptop. No API key, no cloud call.
The model is downloaded once on first use and cached by Hugging Face; after
that transcription works with the internet completely disabled.
"""

from __future__ import annotations

import functools
import gc
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import settings  # noqa: F401  (reads .env first)
import spaces
import voice_resolver
from sounds import sound_similarity

DEFAULT_MODEL = os.environ.get("WHISPER_MODEL", "large-v3-turbo")
BEAM_SIZE = max(1, min(5, int(os.environ.get("WHISPER_BEAM_SIZE", "3"))))
MODEL_DIR = os.environ.get("WHISPER_MODEL_DIR", "").strip() or None
# Force English so Whisper does not misdetect Dutch/other languages from accent.
# Names it can't place are listened to again: with library names as hints, then in FALLBACK_LANGUAGES.
LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "en").strip() or None
FALLBACK_LANGUAGES = [x.strip() for x in os.environ.get("WHISPER_FALLBACK_LANGUAGES", "te,hi").split(",") if x.strip()]

ON_CARD = "int8_float16"  # half the memory of float16, so that lyrics can be written beside it on a 4 GB card

_MODELS: dict[tuple[str, str, str], Any] = {}
_LOCK = threading.Lock()
_CUDA_BROKEN = False  # CUDA device is visible but its runtime DLLs may be missing


def _patch_pyav_19() -> None:
    """faster-whisper 1.2.1 passes a kwarg removed by PyAV 19.

    Strip it only when the installed PyAV no longer advertises support.
    """
    try:
        import av
    except Exception:
        return
    if getattr(av, "_dhwani_open_patched", False):
        return
    if "metadata_errors" in (av.open.__doc__ or ""):
        av._dhwani_open_patched = True
        return
    original_open = av.open

    def open_compat(file, mode="r", *args, **kwargs):
        kwargs.pop("metadata_errors", None)
        kwargs.pop("metadata_encoding", None)
        return original_open(file, mode, *args, **kwargs)

    open_compat.__doc__ = original_open.__doc__
    av.open = open_compat
    av._dhwani_open_patched = True


_patch_pyav_19()


def _cuda_devices() -> int:
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return 0


def status() -> dict[str, Any]:
    """Report capability without loading/downloading a model."""
    try:
        import faster_whisper  # noqa: F401
    except Exception as exc:  # pragma: no cover - depends on local env
        return {
            "available": False,
            "engine": "faster-whisper",
            "error": str(exc),
            "loaded": False,
        }
    cuda = 0 if _CUDA_BROKEN else _cuda_devices()
    device = "cuda" if cuda > 0 else "cpu"
    return {
        "available": True,
        "engine": "faster-whisper",
        "model": DEFAULT_MODEL,
        "beam_size": BEAM_SIZE,
        "language": LANGUAGE or "auto",
        "device": device,
        "compute_type": ON_CARD if device == "cuda" else "int8",
        "cuda_devices": cuda,
        "cuda_runtime_ok": not _CUDA_BROKEN,
        "loaded": bool(_MODELS),
        "cache_dir": MODEL_DIR or os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub"),
    }


def _give_back_memory() -> None:
    """A model is read into normal memory on its way to the graphics card, and Linux keeps up to 3 GB of that afterwards."""
    if sys.platform == "linux":
        import ctypes

        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):  # another C library
            pass


def get_model(model_name: str = "", force_cpu: bool = False) -> Any:
    global _CUDA_BROKEN
    name = (model_name or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    cuda = 0 if force_cpu or _CUDA_BROKEN else _cuda_devices()
    device = "cuda" if cuda > 0 else "cpu"
    compute_type = ON_CARD if device == "cuda" else "int8"
    key = (name, device, compute_type)
    with _LOCK:
        model = _MODELS.get(key)
        if model is None:
            from faster_whisper import WhisperModel

            kwargs: dict[str, Any] = {
                "device": device,
                "compute_type": compute_type,
            }
            if MODEL_DIR:
                kwargs["download_root"] = MODEL_DIR
            model = WhisperModel(name, **kwargs)
            _MODELS[key] = model
            _give_back_memory()
        return model


def lyrics_model(name: str) -> Any:
    """A more careful model for writing lyrics, in the smallest form the graphics card can run.

    Without a graphics card it would take many times the song's length, so the usual model is used."""
    if _CUDA_BROKEN or _cuda_devices() == 0:
        return get_model()
    from faster_whisper import WhisperModel

    with _LOCK:
        key = (name, "cuda", "int8_float16")
        if key not in _MODELS:
            _MODELS[key] = WhisperModel(name, device="cuda", compute_type="int8_float16", **({"download_root": MODEL_DIR} if MODEL_DIR else {}))
            _give_back_memory()
        return _MODELS[key]


def forget_model(name: str) -> None:
    """Free the graphics memory of a model from lyrics_model()."""
    with _LOCK:
        _MODELS.pop((name, "cuda", "int8_float16"), None)


_listening = threading.RLock()


def one_at_a_time(listen: Callable[..., Any]) -> Callable[..., Any]:
    """Lyrics and identification both listen to songs in the background, and there is one graphics card."""
    @functools.wraps(listen)
    def alone(*args: Any, **options: Any) -> Any:
        with _listening:
            return listen(*args, **options)

    return alone


_speaking = 0
_spoke = 0.0  # when the last spoken command ended
_speaking_lock = threading.Lock()
_guest: Any = None  # a program that has the graphics card now
_guest_stopped = False


def transcribe_first(audio: bytes, **options: Any) -> dict[str, Any]:
    """transcribe() for someone who is waiting: checking lyrics pauses meanwhile."""
    global _speaking, _spoke
    with _speaking_lock:
        _speaking += 1
    try:
        return transcribe(audio, **options)
    finally:
        with _speaking_lock:
            _speaking -= 1
            _spoke = time.monotonic()


def wait_until_free() -> None:
    """Called between parts of a long job, so that spoken commands go first."""
    while _speaking:
        time.sleep(0.05)


def wait_until_quiet(seconds: float) -> None:
    """Wait until nobody has spoken a command for a while."""
    while _speaking or _spoke and time.monotonic() - _spoke < seconds:
        time.sleep(0.5)


def has_graphics_card() -> bool:
    return not _CUDA_BROKEN and _cuda_devices() > 0


def lend_graphics_card(start: Callable[[], Any]) -> Any:
    """Start a program that shares the graphics card. A spoken command stops it only if there isn't memory for both."""
    global _guest
    with _speaking_lock:
        _guest = start()
        return _guest


def _stop_guest() -> bool:
    global _guest_stopped
    with _speaking_lock:
        if _guest is None or _guest.poll() is not None:
            return False
        _guest_stopped = True
        _guest.kill()
        _guest.wait()
        return True


def free_graphics_memory() -> None:
    """Forget all models once nobody is speaking. The next command loads its model again."""
    wait_until_free()
    with _LOCK:
        _MODELS.clear()
    gc.collect()


def take_back_graphics_card(program: Any) -> bool:
    """End what lend_graphics_card() started. Returns whether a spoken command had stopped it."""
    global _guest, _guest_stopped
    with _speaking_lock:
        stopped, _guest, _guest_stopped = _guest_stopped, None, False
        if program.poll() is None:
            program.kill()
            program.wait()
    return stopped


def _is_cuda_runtime_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in ("cublas", "cudnn", "cuda", "gpu", "device not found"))


def transcribe(
    audio: bytes,
    *,
    suffix: str = ".webm",
    language: str = "",
    model_name: str = "",
    wake_only: bool = False,
    scope: spaces.Scope = "all",
) -> dict[str, Any]:
    """Transcribe one recorded audio chunk completely locally."""
    if not audio:
        raise ValueError("Empty audio chunk")
    if len(audio) > 12 * 1024 * 1024:
        raise ValueError("Audio chunk is too large")

    ext = (suffix or ".webm").lower()
    if ext not in {".webm", ".wav", ".mp3", ".m4a", ".mp4", ".ogg", ".flac"}:
        ext = ".webm"

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(prefix="dhwani-voice-", suffix=ext, delete=False) as fh:
            fh.write(audio)
            tmp_path = fh.name

        lang = (language or "").strip() or LANGUAGE
        library, everything = voice_resolver.libraries(scope)
        base_kwargs: dict[str, Any] = {
            "vad_filter": True,
            "vad_parameters": {"min_silence_duration_ms": 500, "speech_pad_ms": 200},
            "condition_on_previous_text": False,
            "no_speech_threshold": 0.6,
            "log_prob_threshold": -1.0,
        }

        def listen(model: Any, lang: str | None, prompt: str, repeat: bool = False):
            options = dict(base_kwargs, beam_size=1 if repeat else BEAM_SIZE)
            if repeat:
                options.update(temperature=0.0, max_new_tokens=48)  # no slow retries on unclear audio
            # faster-whisper is lazy: read the segments here so errors surface inside the guarded block.
            segments, info = model.transcribe(tmp_path, language=lang, initial_prompt=prompt or None, **options)
            heard = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            # Whisper can echo its own prompt on quiet clips
            return ("" if heard.lower() == prompt.lower() else heard), info

        def run(model: Any):
            text, info = listen(model, (language or "").strip() or LANGUAGE, voice_resolver.BASE_PROMPT)
            first = voice_resolver.interpret_in(text, library, everything)
            sure = first["confidence"] >= voice_resolver.STRONG and not first["suggestions"]
            if wake_only and not first["wake_detected"]:
                return first, info  # song lyrics: don't spend more listens on them
            if not text or first["confidence"] >= voice_resolver.CERTAIN and sure:
                return first, info
            guesses: list[tuple[float, str]] = []
            if first["best_name"] and first["suggestions"]:
                guesses.append((first["confidence"], first["best_name"]))
            others = list(first["suggestions"])
            tries = [(LANGUAGE, voice_resolver.names_prompt(library))] + [(code, "") for code in FALLBACK_LANGUAGES]
            for lang, prompt in tries:
                again, _ = listen(model, lang, prompt, repeat=True)
                read = voice_resolver.interpret_in(again, library, everything)
                # Hints can make Whisper list names nobody said, so it must resemble the first hearing
                plausible = not prompt or (sound_similarity(again, text) >= 45 and again.count(",") <= text.count(","))
                if sure:  # borderline match: play it only if both listens agree, otherwise ask
                    second = read if plausible and read["heard"] and not read["suggestions"] else None
                    if second and second["confidence"] >= voice_resolver.CERTAIN:
                        return {**second, "raw": text, "wake_detected": first["wake_detected"]}, info
                    if second and second["corrected"].lower() == first["corrected"].lower():
                        return first, info
                    names = [first["best_name"], *([read["best_name"]] if plausible else []), *read["suggestions"]]
                    names = list(dict.fromkeys(n for n in names if n))
                    first["suggestions"] = names[:3] if len(names) > 1 else []  # nothing competes: play it
                    return first, info
                if not plausible:
                    continue
                if not read["heard"]:
                    continue  # moods and commands were already clear the first time
                # A film that isn't here stays missing: a second guess may only add suggestions
                if read["confidence"] >= voice_resolver.SURE_ON_REPEAT and not read["suggestions"] and not first["missing"]:
                    return {**read, "raw": text, "heard": first["heard"],
                            "wake_detected": first["wake_detected"] or read["wake_detected"]}, info
                if read["best_name"] and read["confidence"] >= voice_resolver.SUGGEST:
                    guesses.append((read["confidence"], read["best_name"]))
                if not first["missing"] or read["missing"]:
                    others += read["suggestions"]
            ranked = [name for _, name in sorted(guesses, key=lambda g: -g[0])]
            first["suggestions"] = list(dict.fromkeys([*ranked, *others]))[:3]
            return first, info

        try:
            resolved, info = run(get_model(model_name))
        except RuntimeError as exc:
            if not _is_cuda_runtime_error(exc):
                raise
            full = "out of memory" in str(exc).lower()
            if full and _stop_guest():
                resolved, info = run(get_model(model_name))
            else:
                # Visible CUDA device but missing/incompatible runtime DLLs (e.g. cublas64_12.dll).
                # Fall back to CPU int8 automatically so voice never depends on a CUDA install.
                global _CUDA_BROKEN
                _CUDA_BROKEN = _CUDA_BROKEN or not full  # a full card has room again later
                resolved, info = run(get_model(model_name, force_cpu=True))

        detected = getattr(info, "language", None) or ""
        return {
            "text": resolved["raw"],
            "corrected": resolved["corrected"],
            "wake_detected": resolved["wake_detected"],
            "heard": resolved["heard"],
            "suggestions": resolved["suggestions"],
            "extras": resolved["extras"],
            "missing": resolved["missing"],
            "confidence": round(resolved["confidence"], 1),
            "language": detected,
            "engine": "faster-whisper",
            "device": status()["device"],
            "duration": round(float(getattr(info, "duration", 0.0) or 0.0), 2),
        }
    finally:
        if tmp_path:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
