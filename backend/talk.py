"""Tell singing from speaking, such as a film scene inside a song, so that nobody's dialogue is shown as lyrics.

Uses AST, a model that knows 527 kinds of sounds (MIT, trained on AudioSet, BSD licence). It runs inside indic.py, on the
voices without the music, where only singing sounds different from speech, and on the full sound: rap goes with the music
there, while music is kept low behind a film scene.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from settings import INDIC_DIR as HOME

RATE = 16000
TALK_WINDOW, TALK_STEP = 5.0, 2.5  # seconds judged at once, and from one to the next
SUNG = 0.3  # film dialogue gave up to 0.04, and 9 of 10 sung parts more than 0.35
MUSICAL = 0.7  # in the full sound; speech over music gave more in 1 of 100 parts, and rap less in 1 of 50
OWN = 0.97  # least 2 * voices + music for rap in lines that LRCLIB doesn't have. It keeps 8 to 10 of 10 rapped lines
SONG = ("Singing", "Choir", "Yodeling", "Chant", "Mantra", "Male singing", "Female singing", "Child singing", "Synthetic singing",
        "Rapping", "Humming", "Vocal music")


def folder() -> Path | None:
    """Where the model is on this PC, if it is."""
    found = sorted((HOME / "hf" / "hub" / "models--MIT--ast-finetuned-audioset-10-10-0.4593" / "snapshots").glob("*/model.safetensors"))
    return found[-1].parent if found else None


def is_sung(talk: list[float], start: float, end: float, music: list[float] | None = None, own: bool = False) -> bool:
    """Whether a part of the song is sung or rapped and not spoken. `talk` and `music` are what Talk.listen() gave.

    With `own` the words are only what Dhwani heard, so nothing else speaks for them being lyrics. Rap must be clearer
    then: a film scene with loud music sounds like music too, but its voices don't sound like singing at all."""
    first = max(0, round((start - TALK_WINDOW / 2) / TALK_STEP))
    last = max(first + 1, round((end - TALK_WINDOW / 2) / TALK_STEP) + 1)

    def average(scores: list[float]) -> float:
        near = scores[first:last]
        return sum(near) / len(near) if near else 0.0

    voices, full = average(talk), average(music or [])
    return voices >= SUNG or full >= MUSICAL and (not own or 2 * voices + full >= OWN)


class Talk:
    """Tells singing from speaking (AST, trained on AudioSet; BSD licence)."""

    def __init__(self) -> None:
        import torch
        from transformers import ASTFeatureExtractor, ASTForAudioClassification

        self.torch = torch
        self.prepare = ASTFeatureExtractor.from_pretrained(str(folder()))
        self.model = ASTForAudioClassification.from_pretrained(str(folder()), dtype=torch.float16).cuda().eval()
        names = self.model.config.label2id
        self.song, self.speech = [names[name] for name in SONG], names["Speech"]
        self.music = names["Music"]

    def listen(self, voices: Any, full: Any) -> tuple[list[float], list[float]]:
        """For each TALK_STEP seconds, 0 to 1: how much the voices sound like singing rather than speaking, and the full sound
        like music rather than speaking."""
        return self._share(voices, self.song), self._share(full, [self.music])

    def _share(self, sound: Any, kinds: list[int]) -> list[float]:
        import numpy as np

        size, step = int(TALK_WINDOW * RATE), int(TALK_STEP * RATE)
        sound = np.pad(sound, (0, size))
        starts = range(0, len(sound) - size, step)
        out: list[float] = []
        for n in range(0, len(starts), 16):
            parts = [sound[at : at + size] for at in starts[n : n + 16]]
            features = self.prepare(parts, sampling_rate=RATE, return_tensors="pt").input_values.cuda().half()
            with self.torch.inference_mode():
                heard = self.torch.sigmoid(self.model(features).logits.float())
            wanted = heard[:, kinds].sum(1)
            out += (wanted / (wanted + heard[:, self.speech] + 0.01)).cpu().tolist()  # silence is neither
        return [round(x, 3) for x in out]
