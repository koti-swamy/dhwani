"""Hear a song with Indic-Transcribe, a model for 22 Indian languages (Built with Indic-Transcribe-core from Bodhan AI / AI4Bharat).

It needs packages that Dhwani itself doesn't have, so it runs with its own Python and prints what it heard as JSON:
    lyrics-models\\venv\\Scripts\\python.exe backend\\indic.py SONG [language code]
With --ahead SONG CODE SONG CODE ... ("-" for no code) it keeps what it heard in files instead (.heard, see kept()):
starting the models takes about as long as hearing a song, so several at once are much faster.
Each word is [from, to, word, how clearly it was placed]. The program ends afterwards, which frees the graphics card.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Callable

from settings import INDIC_DIR as HOME

VERSION = 2  # of what is kept; a higher number makes every song be listened to again
NEEDS_GB = 2.4  # of free graphics memory
RATE = 16000
VOICE_SECONDS = 6.0  # the longest stretch of singing reported as one
LONG = 6.0  # seconds
FEW = 2  # different words
PAUSE = 0.35  # seconds between phrases
PHRASE = 5.0
SHORT = 0.8  # seconds; the language of less can't be told
SURE = 0.9  # that a phrase is English
ALIKE = 45  # of 100; how much an English version must sound like the first one
OWN_ALIKE = 55  # the same for this model's own English, which it invents more often
CLEARLY = 0.6  # share of a song that must sound like another language than its label
UNLIKELY = 0.15  # and the most that may sound like the label
STRETCHES = 4  # parts of the song to have heard before its label is doubted
NO_ROOM = 3  # exit code: too little graphics memory is free
MIXED_UP = {"hi", "mr", "sa", "ur", "pa", "bho", "mai", "hne", "bgc", "ne", "doi"}  # they sound close, and Hindi is often taken for another
SOUTH = {"te", "ta", "kn", "ml"}
OTHER = 0.8  # how sure the model must be that a part of a southern song is sung in a northern language
QUIET = 0.25  # how much of the full sound to mix with the voices: separating them damages some singing
MOST_LETTERS = 256  # pieces of words in one part; stops a model that is stuck on one sound
GAP = 1.0  # seconds without voices that end a part
AT_ONCE = 8  # parts of a song that are written at the same time; the graphics card has room for them
SPARE = 0.04  # share of the graphics memory to leave free
SILENT = 0.004  # loudness of the voices; music alone leaves less than 0.001
CERTAIN = 0.6  # Whisper's average certainty: 0.44 for Telugu taken for English, 0.67 and more for English
EDGE = 2  # words
ENDS = {"t", "s", "m", "ll", "re", "ve", "d"}

Heard = tuple[float, float, str, float]


def made_up(words: list[str], seconds: float, voices: bool = False) -> bool:
    """Over music without singing it writes one filler word, or one sound again and again.

    Where only voices are heard, two words again and again are real ("hare krishna"), but one word alone is a stray."""
    from sounds import sound_key

    different = len({sound_key(w) for w in words})
    if voices:
        return len(words) <= 1 or seconds >= LONG and different <= 1
    return seconds >= LONG and different <= FEW


def phrases(words: list[Heard]) -> list[list[Heard]]:
    """Words sung together: up to PHRASE seconds, ending at pauses."""
    out: list[list[Heard]] = []
    for w in words:
        if not out or w[0] - out[-1][-1][1] >= PAUSE or w[1] - out[-1][0][0] > PHRASE:
            out.append([])
        out[-1].append(w)
    return out


def apostrophes(words: list[Heard]) -> list[Heard]:
    """The model writes "don t" and "you ll": put such ends back on their word."""
    out: list[Heard] = []
    for w in words:
        before = out[-1][2].lower() if out else ""
        if w[2].lower() in ENDS and before.isalpha() and (w[2].lower() != "t" or before.endswith("n") or before == "can"):
            out[-1] = (out[-1][0], w[1], f"{out[-1][2]}'{w[2].lower()}", out[-1][3])
        else:
            out.append(w)
    return out


def alike(one: list[Heard], other: list[Heard]) -> float:
    """How much two versions of the same singing sound alike, 0 to 100."""
    from rapidfuzz import fuzz
    from letters import english_letters
    from sounds import sound_key

    a, b = (sound_key(english_letters(" ".join(w[2] for w in words))) for words in (one, other))
    return fuzz.ratio(a, b) if a and b else 0.0


def english_parts(words: list[Heard], sure: Callable[[float, float], float], pieces: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """Which words are sung in English, as (first, one past the last). `sure` says how sure the model is of a stretch.

    Asked for each piece of the song, and for each phrase in the others. A word or two between English phrases belong to them."""
    whole = [(a, b) for a, b in pieces if sure(a, b) >= SURE]
    marks: list[tuple[int, int, bool]] = []
    at = 0
    for phrase in phrases(words):
        start, end = phrase[0][0], phrase[-1][1]
        middle = (start + end) / 2
        english = sure(start, end) if end - start >= SHORT else 0.5
        yes = english >= SURE or any(a <= middle < b for a, b in whole) and (english > 1 - SURE or len(phrase) <= 2)
        marks.append((at, at + len(phrase), yes))
        at += len(phrase)
    out: list[tuple[int, int]] = []
    for n, (a, b, yes) in enumerate(marks):
        between = 0 < n < len(marks) - 1 and marks[n - 1][2] and marks[n + 1][2] and b - a <= 2
        if not yes and not between:
            continue
        if out and out[-1][1] == a and words[b - 1][1] - span(words, out[-1])[0] <= 28:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def span(words: list[Heard], part: tuple[int, int]) -> tuple[float, float]:
    """From when to when to listen. A first word that seems to last for long is really sung at its end."""
    first, last = words[part[0]], words[part[1] - 1]
    return (max(first[0], first[1] - 2.0) if first[1] - first[0] > 3 else first[0]), last[1]


def replace(words: list[Heard], versions: list[tuple[tuple[int, int], list[list[Heard]]]]) -> list[Heard]:
    """Put English in place of the parts sung in English: Whisper's version if it sounds enough like what was there, or else the model's own.

    None is taken if they all sound different, because a model made to write English invents it. Up to
    EDGE words at either end may belong to the song's own language, and then they stay."""
    out: list[Heard] = []
    done = 0
    for (a, b), found in versions:
        for n, new in enumerate(found):
            fits = [(alike(words[a + i : b - j], new) - 2 * (i + j), a + i, b - j)
                    for i in range(min(EDGE, b - a - 1) + 1) for j in range(min(EDGE, b - a - 1 - i) + 1)]
            score, first, last = max(fits, key=lambda fit: fit[0])
            if new and score >= (OWN_ALIKE if n else ALIKE):
                out += words[done:first] + new
                done = last
                break
    return out + words[done:]


def finish(audio: Any, found: dict[str, Any], whisper: Any) -> list[Heard]:
    """The words of hear(), with its English parts written by Whisper, which hears English singing better."""
    words = [tuple(w) for w in found["words"]]

    def listen(start: float, end: float) -> list[Heard]:
        begin = max(0.0, start - 0.2)
        segments, _ = whisper.transcribe(
            audio[int(begin * RATE) : int((end + 0.3) * RATE)], language="en", beam_size=5, temperature=0.0,
            word_timestamps=True, condition_on_previous_text=False,
        )
        new = [(round(begin + w.start, 2), round(begin + w.end, 2), w.word.strip(), round(float(w.probability), 3))
               for s in segments for w in s.words or [] if any(ch.isalnum() for ch in w.word)]
        letters = sum(len(w[2]) for w in new)
        return new if letters and sum(w[3] * len(w[2]) for w in new) / letters >= CERTAIN else []

    versions = []
    for part, own in found["english"]:
        first, last = part
        start, end = span(words, (first, last))
        new = listen(start, end)
        stretched = [w[1] - 2.0 for w in words[first : last - 1] if w[1] - w[0] > 3]
        if not new and stretched:  # music before the singing makes Whisper give up: start where the singing does
            new = listen(stretched[-1], end)
        versions.append(((first, last), [new, [tuple(w) for w in own]]))
    return replace(words, versions)


def folder() -> Path | None:
    """Where the model is on this PC, if it is."""
    found = sorted((HOME / "hf" / "hub" / "models--bodhan-ai--indic-transcribe-core" / "snapshots").glob("*/model.safetensors"))
    return found[-1].parent if found else None


def sung_language(label: str | None, heard: list[dict[str, float]]) -> str | None:
    """The language to write a song in: its label, unless most of the song clearly sounds like another one.

    `heard` has the likely languages of a few stretches. English is no reason to change, since many songs have
    some, and neither is one of the languages around Hindi: the model mixes those up, and takes chants for them."""
    total: dict[str, float] = {}
    for stretch in heard:
        for code, share in stretch.items():
            if code != "en":
                total[code] = total.get(code, 0.0) + share
    whole = sum(total.values())
    if not whole:
        return label
    best = max(total, key=lambda code: total[code])
    if label is None:
        return best
    if total[best] / whole >= CLEARLY and total.get(label, 0.0) / whole < UNLIKELY and best not in MIXED_UP and len(heard) >= STRETCHES:
        return best
    return label


def stretches(audio: Any) -> list[Any]:
    """A few parts of a song to tell its language from."""
    size = 20 * RATE
    if len(audio) <= 2 * size:
        return [audio[:size]]
    step = max(size, (len(audio) - 2 * size) // 6)
    return [audio[at : at + size] for at in range(size, len(audio) - size + 1, step)][:6]


def kept(source: str | Path) -> Path:
    """Where what was heard in a song is kept (.json), and its voices without the music (.flac): listening is slow.

    The name comes from the file's contents, so a changed MP3 is listened to again."""
    with open(source, "rb") as file:
        return HOME / "cache" / hashlib.file_digest(file, "sha1").hexdigest()


def certainty(words: list[Heard]) -> float:
    """How sure the model is of the words, long ones counting more."""
    letters = sum(len(w[2]) for w in words)
    return sum(w[3] * len(w[2]) for w in words) / letters if letters else 0.0


def part_languages(language: str, heard: dict[str, float]) -> list[str]:
    """The languages to try for one part of a song that mixes them. Only between the south and the north of India:
    neighbours such as Telugu and Kannada are mixed up too easily, and what is written sounds the same anyway.

    A northern part is tried in the likeliest language and in Hindi, since those are mixed up too."""
    north = {code: share for code, share in heard.items() if code in MIXED_UP}
    if language in SOUTH and sum(north.values()) >= OTHER:
        return list(dict.fromkeys([max(north, key=lambda code: north[code]), "hi"]))
    if language in MIXED_UP and language != "sa":  # sung Sanskrit is often taken for Kannada or Telugu
        best = max(heard, key=lambda code: heard[code], default="")
        if best in SOUTH and heard[best] >= SURE:
            return [best]
    return [language]


def separate(source: str) -> Any:
    """Only the voices of a song, without the music (Demucs)."""
    import numpy as np
    import torch
    import torchaudio.functional
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    from faster_whisper import decode_audio

    model = get_model("htdemucs")
    song = torch.from_numpy(np.stack(decode_audio(source, sampling_rate=44100, split_stereo=True)))
    middle, spread = song.mean(), song.mean(0).std() + 1e-8
    with torch.no_grad():
        parts = apply_model(model, ((song - middle) / spread)[None], device="cuda", split=True, overlap=0.1)[0]
    voices = (parts[model.sources.index("vocals")] * spread).mean(0)
    del model, parts
    torch.cuda.empty_cache()
    return torchaudio.functional.resample(voices, 44100, RATE).numpy()


def sung_parts(voices: Any, most: float = 15.0) -> list[tuple[float, float]]:
    """Where somebody sings, from the voices alone: without the music between, in parts of up to `most` seconds.

    A long part is cut where it is quietest, so that no word is cut and each part has one language."""
    import numpy as np

    step = RATE // 20
    frames = len(voices) // step
    loud = np.sqrt((np.asarray(voices[: frames * step], dtype="float32").reshape(frames, step) ** 2).mean(axis=1))
    parts: list[list[int]] = []
    for at in np.flatnonzero(loud >= SILENT):
        if parts and at - parts[-1][1] <= GAP * 20:
            parts[-1][1] = int(at) + 1
        else:
            parts.append([int(at), int(at) + 1])
    out: list[tuple[float, float]] = []
    smooth = np.convolve(loud, np.ones(5) / 5, mode="same")
    for a, b in parts:
        if b - a < 0.3 * 20:
            continue
        while b - a > most * 20:
            low, high = a + int(most * 10), a + int(most * 20)
            cut = low + int(np.argmin(smooth[low:high]))
            out.append((a / 20, cut / 20))
            a = cut
        out.append((a / 20, b / 20))
    joined: list[tuple[float, float]] = []
    for a, b in out:  # words sung alone are heard better with what is near them
        if joined and a - joined[-1][1] <= 2.0 and b - joined[-1][0] <= most:
            joined[-1] = (joined[-1][0], b)
        else:
            joined.append((a, b))
    return [(max(0.0, a - 0.2), b + 0.2) for a, b in joined]


def together(aligner: Any, jobs: list[tuple[list[Any], str]]) -> list[tuple[list[Any], list[float]]]:
    """Words with times for several parts of a song. Each part is (recordings of the same singing, language code).

    Each letter is chosen by all recordings of a part together, and its time comes from the first one. Also returns
    how sure the model was of each letter (log). The parts are listened to one by one, but written at the same time."""
    import torch
    from attention_timestamps import capture
    from transformers import LogitsProcessor, LogitsProcessorList

    asr = aligner.asr
    itn, romanized = sys.modules["indic_transcribe"].MODES["native"]
    prompts = [asr.tokenizer.encode_prompt(code, itn=itn, romanized=romanized) for _, code in jobs]
    rows = [n for n, (sounds, _) in enumerate(jobs) for _ in sounds]
    firsts = [rows.index(n) for n in range(len(jobs))]
    groups = [torch.tensor([row for row, n in enumerate(rows) if n == job], device=asr.device) for job in range(len(jobs))]
    sure: list[Any] = []

    class Average(LogitsProcessor):
        def __call__(self, ids: Any, scores: Any) -> Any:
            scores = torch.log_softmax(scores.float(), -1)
            means = torch.stack([scores[group].mean(0) for group in groups])
            sure.append(means.max(-1).values)
            return means[torch.tensor(rows, device=scores.device)].to(scores.dtype)

    heads = capture.HeadRecorder(asr.model, aligner.heads)
    heads.close()  # only its list of heads is used: it can't record several parts at once
    seen: dict[int, list[Any]] = {layer: [] for layer in heads.by_layer}
    layers = asr.model.model.decoder.layers

    def record(layer: int, picked: list[int]) -> Callable[[], None]:
        part, usual = layers[layer].second_sub_layer, layers[layer].second_sub_layer.attend

        def attend(asked: Any, keys: Any, values: Any, mask: Any, sdpa: bool = True) -> Any:
            wanted = (part._split(part.query_net(asked[firsts, -1:])) / part.attn_scale)[:, picked]
            score = torch.matmul(wanted.float(), keys[firsts][:, picked].float().transpose(-1, -2))
            if mask is not None:
                score = score + mask[firsts].float()
            seen[layer].append(torch.softmax(score, -1)[:, :, 0])
            return usual(asked, keys, values, mask, sdpa)

        part.attend = attend
        return lambda: setattr(part, "attend", usual)

    with torch.inference_mode():
        states = []
        for sounds, _ in jobs:  # by themselves: silence added to a part would change what is heard at its end
            features, masks = zip(*[asr._features(torch.from_numpy(sound)) for sound in sounds])
            states.append(asr.model.model.encoder(torch.cat(features), attention_mask=torch.cat(masks)))
        longest = max(state.last_hidden_state.shape[1] for state in states)
        heard = type(states[0])(
            last_hidden_state=torch.cat([torch.nn.functional.pad(s.last_hidden_state, (0, 0, 0, longest - s.last_hidden_state.shape[1])) for s in states]),
            lengths=torch.cat([s.lengths for s in states]),
        )
        undo = [record(layer, picked) for layer, picked in heads.by_layer.items()]
        try:
            out = asr.model.generate(
                encoder_outputs=heard, decoder_input_ids=torch.tensor([prompts[n] for n in rows], device=asr.device),
                max_new_tokens=MOST_LETTERS, logits_processor=LogitsProcessorList([Average()]),
            )
        finally:
            for back in undo:
                back()
    certain = torch.stack(sure, 1).cpu()
    looks = {layer: torch.stack(steps, 2) for layer, steps in seen.items()}  # part, head, step, moment
    end = asr.model.generation_config.eos_token_id
    ends = set(end if isinstance(end, (list, tuple)) else [end])
    results = []
    for n, (sounds, code) in enumerate(jobs):
        text = out[firsts[n]].tolist()[len(prompts[n]) :]
        steps = next((at + 1 for at, letter in enumerate(text) if letter in ends), len(text))
        order = {layer: iter(range(len(picked))) for layer, picked in heads.by_layer.items()}
        length = states[n].last_hidden_state.shape[1]
        attention = torch.stack([looks[layer][n, next(order[layer]), :steps, :length] for layer, _ in heads.heads]).half().cpu().numpy()
        results.append((_timed(aligner, sounds[0], code, prompts[n], text[:steps], attention), certain[n, :steps].tolist()))
    return results


_too_much = float("inf")  # the least that didn't fit, as parts times the longest one; it isn't tried again


def _together(aligner: Any, jobs: list[tuple[list[Any], str]]) -> list[tuple[list[Any], list[float]]]:
    """together(), with fewer parts at once if the graphics card has too little memory for all.

    Without a limit Windows would lend it normal memory, which is many times slower. Only a single part may use that."""
    import torch

    global _too_much
    size = len(jobs) * max(len(sounds[0]) for sounds, _ in jobs)
    if len(jobs) == 1 or size < _too_much:
        free, total = torch.cuda.mem_get_info()
        limit = (free + torch.cuda.memory_reserved()) / total - SPARE if len(jobs) > 1 else 1.0
        torch.cuda.set_per_process_memory_fraction(min(1.0, max(0.1, limit)))
        try:
            return together(aligner, jobs)
        except torch.cuda.OutOfMemoryError:
            if len(jobs) == 1:
                raise
            _too_much = size
        finally:
            torch.cuda.set_per_process_memory_fraction(1.0)
        torch.cuda.empty_cache()  # outside of the except, which would keep the failed try in memory
    half = len(jobs) // 2
    return _together(aligner, jobs[:half]) + _together(aligner, jobs[half:])


def _timed(aligner: Any, sound: Any, code: str, prompt: list[int], text: list[int], attention: Any) -> list[Any]:
    """The words of `text` with times, from what the model looked at while it wrote them.

    The aligner writes a part again by itself if it finds the model stuck in it."""
    from attention_timestamps import capture

    usual, asr, first = capture.decode_with_capture, aligner.asr, [True]

    def known(asr_: Any, recorder: Any, piece: Any, lang: str, mode: str = "native", **options: Any) -> dict[str, Any]:
        if not first or piece.shape[0] != len(sound):
            return usual(asr_, recorder, piece, lang, mode, **options)
        first.clear()
        ids = asr.tokenizer.strip_prompt_and_trim(prompt + text, prompt)
        size = len(sound)
        return {"text": asr.tokenizer.decode(ids), "ids": [int(i) for i in ids], "attn": attention,
                "pad": round((RATE - size) / 2) / RATE if size < RATE else 0.0, "dur": size / RATE, "T": attention.shape[2]}

    capture.decode_with_capture = known
    try:
        return aligner.align(sound, lang=code).words
    finally:
        capture.decode_with_capture = usual


def _written(words: list[Any], begin: int) -> list[Heard]:
    return [(round(begin / RATE + w.start, 2), round(begin / RATE + w.end, 2), w.word, round(float(w.score), 3)) for w in words]


def hear(aligner: Any, audio: Any, language: str | None, voices: Any = None) -> dict[str, Any]:
    """The words, and the parts sung in English with an English version of each.

    With `voices` (the song without its music) only those are listened to: a loud beat hides singing, and
    music alone makes the model invent words. The voices are heard twice at once, alone and with quiet music."""
    import numpy as np
    import torch
    from long_form import split_on_silence

    if voices is not None:
        length = min(len(audio), len(voices))
        audio, voices = audio[:length], voices[:length]
        mixed = (1 - QUIET) * voices + QUIET * audio
    clear = audio if voices is None else voices
    language = sung_language(language, [dict(aligner.asr.identify(part, topk=3)) for part in stretches(clear)]) or "te"

    surely: dict[tuple[Heard, ...], list[float]] = {}  # for what was written: how sure the model was of each letter
    letters_sure: list[float] = []

    def write_all(sound: Any, parts: list[tuple[float, float, str]]) -> list[list[Heard]]:
        out: list[list[Heard]] = [[] for _ in parts]
        both = []
        for n, (start, end, code) in enumerate(parts):
            begin = max(0, int(start * RATE))
            part = sound[begin : int(end * RATE)]
            if voices is None or len(part) < RATE // 2:
                out[n] = _written(aligner.align(part, lang=code).words, begin)
            else:
                both.append((len(part), n, begin, ([np.ascontiguousarray(part), np.ascontiguousarray(mixed[begin : begin + len(part)])], code)))
        both.sort(key=lambda x: x[:2])  # parts of about the same length end at about the same time
        for at in range(0, len(both), AT_ONCE):
            some = both[at : at + AT_ONCE]
            for (_, n, begin, _), (words, letters) in zip(some, _together(aligner, [job for *_, job in some])):
                out[n] = _written(words, begin)
                surely[tuple(out[n])] = letters
        return out

    def write(sound: Any, start: float, end: float, code: str) -> list[Heard]:
        return write_all(sound, [(start, end, code)])[0]

    def whole(sound: Any, cuts: list[tuple[float, float]]) -> list[Heard]:
        parts = []
        for a, b in cuts:
            if b - a < 0.5:
                continue
            codes = [language]
            if b - a >= LONG and language != "en":
                codes = part_languages(language, dict(aligner.asr.identify(clear[int(a * RATE) : int(b * RATE)], topk=5)))
            parts += [(a, b, code) for code in codes]
        versions: dict[tuple[float, float], list[list[Heard]]] = {}
        for (a, b, _), words in zip(parts, write_all(sound, parts)):
            versions.setdefault((a, b), []).append(words)
        out: list[Heard] = []
        for (a, b), written in versions.items():
            words = max(written, key=certainty)
            if not made_up([w[2] for w in words], b - a, sound is not audio):
                out += words
                letters_sure.extend(surely.get(tuple(words), []))
        return out

    if voices is None:
        sound = audio
        cuts = [(a / RATE, b / RATE) for a, b in split_on_silence(torch.from_numpy(audio))]
    else:
        sound = voices
        cuts = sung_parts(voices)
    out = whole(sound, cuts)

    def sure(start: float, end: float) -> float:
        part = sound[int(max(0, start - 0.1) * RATE) : int((end + 0.1) * RATE)]
        return dict(aligner.asr.identify(part, topk=2, allowed_langs=[language, "en"])).get("en", 0.0)

    parts = english_parts(out, sure, cuts) if language != "en" else []
    versions = [(part, apostrophes(write(sound, span(out, part)[0] - 0.2, span(out, part)[1] + 0.3, "en"))) for part in parts]
    return {"language": language, "words": out, "english": versions, "voices": sound is not audio,
            "sure": round(sum(letters_sure) / len(letters_sure), 3) if letters_sure else 0.0}


def load(model: Path) -> Any:
    """The model on the graphics card. Its own loader builds it in normal memory first, which takes 2.3 GB more for a moment:
    too much for Docker with 4 GB."""
    from importlib.util import find_spec

    from attention_timestamps import AttentionAligner

    if find_spec("accelerate"):  # needed for loading it straight onto the card
        from modeling_indic_canary import IndicCanaryForConditionalGeneration as Model

        usual = Model.from_pretrained
        Model.from_pretrained = lambda path, **options: usual(path, device_map="cuda", **options)
    return AttentionAligner.from_pretrained(str(model))


def main(songs: list[tuple[str, str | None]], ahead: bool = False) -> None:
    import torch
    import transformers.generation.utils  # noqa: F401  first: the model's folder has a "triton" that PyTorch would take for its own

    model = folder()
    if model is None:
        sys.exit("Indic-Transcribe isn't on this PC")
    free = torch.cuda.mem_get_info()[0] / 1e9 if torch.cuda.is_available() else 0
    if free < NEEDS_GB:
        print(f"{free:.1f} GB of graphics memory is free, {NEEDS_GB} GB is needed", file=sys.stderr)
        sys.exit(NO_ROOM)
    sys.path += [str(model), str(model / "timestamps")]
    import voice

    voice._patch_pyav_19()
    from faster_whisper import decode_audio

    import talk

    # First the voices of all songs, and only then the big model: together they don't fit next to the one for spoken commands
    talker = talk.Talk() if talk.folder() else None
    parted: dict[str, tuple[Any, ...]] = {}
    for source, _ in songs:
        try:
            if ahead and kept(source).with_suffix(".heard").is_file():
                continue  # a spoken command stopped this program after that song
            voices = separate(source)
            _keep(source, voices)
            parted[source] = voices, *(talker.listen(voices, decode_audio(source)) if talker else (None, None))
        except Exception as exc:
            _skip(source, exc, ahead)
        torch.cuda.empty_cache()
    del talker
    torch.cuda.empty_cache()
    aligner = load(model) if parted else None
    for source, language in songs:
        if source not in parted:
            continue
        try:
            voices, singing, music = parted.pop(source)
            found = hear(aligner, decode_audio(source), language, voices)
            found["sung"] = [(round(a, 2), round(b, 2)) for a, b in sung_parts(voices, VOICE_SECONDS)]
            found["talk"], found["music"] = singing, music
            if not ahead:
                print(json.dumps(found, ensure_ascii=False))
                return
            place = kept(source).with_suffix(".heard")
            unfinished = place.with_suffix(".heard.part")
            unfinished.write_text(json.dumps({**found, "label": language, "version": VERSION}, ensure_ascii=False), "utf-8")
            unfinished.replace(place)
        except Exception as exc:
            _skip(source, exc, ahead)
        torch.cuda.empty_cache()
    print("null")


def _skip(source: str, problem: Exception, ahead: bool) -> None:
    """A song that fails when several are heard is listened to by itself later, and the problem is told then."""
    if not ahead:
        raise problem
    print(f"{source}: {type(problem).__name__}: {problem}", file=sys.stderr)


def _keep(source: str, voices: Any) -> None:
    import soundfile

    place = kept(source)
    place.parent.mkdir(exist_ok=True)
    unfinished = place.with_suffix(".part")
    soundfile.write(str(unfinished), voices.clip(-1, 1), RATE, format="FLAC")
    unfinished.replace(place.with_suffix(".flac"))


def end_with(program: int) -> None:
    """Stop when `program` (a process id) ends: nobody waits for the words then, and the graphics card stays taken."""
    if os.name != "nt":
        import select

        def watch() -> None:
            try:
                program_ends = select.poll()
                program_ends.register(os.pidfd_open(program), select.POLLIN)
                program_ends.poll()
            except ProcessLookupError:
                pass  # it ended already
            os._exit(1)

        threading.Thread(target=watch, daemon=True).start()
        return
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x00100000, False, program)  # SYNCHRONIZE: may wait for it

    def wait() -> None:
        if handle:
            kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0xFFFFFFFF)
        os._exit(1)

    threading.Thread(target=wait, daemon=True).start()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("DHWANI_PARENT"):
        end_with(int(os.environ["DHWANI_PARENT"]))
    if sys.argv[1] == "--ahead":
        main([(song, None if code == "-" else code) for song, code in zip(sys.argv[2::2], sys.argv[3::2])], ahead=True)
    else:
        main([(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)])
