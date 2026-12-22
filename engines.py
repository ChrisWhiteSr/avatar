"""The larger voice models, for a graphics card: Chatterbox Turbo and Qwen3-TTS.
One is loaded at a time, beside Whisper and Kokoro. Both speak with the invented voices in the voices folder, which
scripts/design_voices.py made. Neither reports timings, so align.py works out the words and mouth shapes."""
import gc
import json
import logging
import re
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch

from align import paused
from speech import RATE, pack

LOUDNESS = 0.055  # how loud Kokoro is, so a change of model doesn't change the volume
IDLE = 30 * 60  # seconds without use before the graphics memory is given back


def level(a):
    """Loudness of the parts with speech in them."""
    r = np.sqrt(np.convolve(a ** 2, np.ones(600) / 600, "same"))
    return float(np.sqrt(np.mean(a[r > r.max() * 0.1] ** 2)))


class Stopped(Exception):
    pass


class Chatterbox:
    needs = 4.5  # GB of free graphics memory to load and use

    def __init__(self, voices):
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        from huggingface_hub import hf_hub_download
        # Not from_pretrained: it insists on a 1 GB file that Turbo never reads
        folder = Path(hf_hub_download("ResembleAI/chatterbox-turbo", "t3_turbo_v1.safetensors")).parent
        self.model = ChatterboxTurboTTS.from_local(folder, "cuda")
        self.voices = {}
        even = self.model.norm_loudness
        self.model.norm_loudness = lambda *a: even(*a).astype(np.float32)  # newer numpy makes it a type the model refuses
        for name, v in voices.items():
            self.model.prepare_conditionals(v["file"])
            self.voices[name] = self.model.conds
        turbo = self.model.t3.inference_turbo
        # Stop a runaway: 25 steps are one second, and speech runs at about 15 letters a second
        self.model.t3.inference_turbo = lambda **k: turbo(**k, max_gen_len=self.most)
        self.model.t3.speech_head.register_forward_pre_hook(self._check)

    def _check(self, *_):
        if self.stop.is_set():  # it makes a whole sentence at once, so look in between its steps
            raise Stopped

    def stream(self, text, voice, stop):
        self.model.conds, self.stop = self.voices[voice], stop
        for part in clauses(text):
            self.most = 75 + 4 * len(part)
            yield self.model.generate(part).squeeze().numpy()


def clauses(text, least=24):
    """Split a long sentence at its commas, so the first part can be heard while the rest is made."""
    parts = [""]
    for bit in re.split(r"(?<=[,;:\u2014])\s+", text):
        if len(parts[-1]) >= least and len(bit) >= least // 2:
            parts.append("")
        parts[-1] = (parts[-1] + " " + bit).strip()
    return parts


class Qwen:
    needs = 5.5
    size = "1.7B"

    def __init__(self, voices):
        from faster_qwen3_tts import FasterQwen3TTS
        self.model = FasterQwen3TTS.from_pretrained(f"Qwen/Qwen3-TTS-12Hz-{self.size}-Base", max_seq_len=1024)
        self.voices = voices

    def stream(self, text, voice, stop):
        v = self.voices[voice]
        for audio, _, _ in self.model.generate_voice_clone_streaming(
                text=text, language="English", ref_audio=v["file"], ref_text=v["text"], chunk_size=6,
                max_new_tokens=36 + 2 * len(text)):  # 12 steps are one second
            yield audio
            if stop.is_set():
                return


MODELS = {"chatterbox": Chatterbox, "qwen": Qwen}


class Engines:
    def __init__(self, aligner, folder="voices"):
        self.aligner = aligner
        folder = Path(folder)
        self.voices = {k: dict(v, file=str(folder / f"{k}.wav")) for k, v in json.loads((folder / "voices.json").read_text()).items()}
        self.work = ThreadPoolExecutor(1)  # everything that touches the models happens in this one thread
        self.lock = threading.Lock()
        self.name = self.model = self.problem = None  # name is what was asked for, model is there once it's loaded
        self.used = self.failed_at = 0
        self.gain = {}
        # Qwen records its work on the card once. Without this, Whisper or Kokoro working at that moment would fail
        graph = torch.cuda.graph.__init__
        torch.cuda.graph.__init__ = lambda s, g, pool=None, stream=None, capture_error_mode="thread_local", **k: graph(s, g, pool, stream, capture_error_mode, **k)
        threading.Thread(target=self._tidy, daemon=True).start()

    def prepare(self, name):
        """Start loading a model if needed. Returns ready, loading or failed at once."""
        if name not in MODELS:
            raise KeyError(name)
        with self.lock:
            self.used = time.monotonic()
            if self.name != name or (self.problem and time.monotonic() - self.failed_at > 60):
                self.name, self.problem = name, None
                self.model = None
                self.work.submit(self._load, name)
            return {"state": "ready" if self.model else "failed" if self.problem else "loading", "problem": self.problem}

    def release(self):
        """Give the graphics memory back."""
        with self.lock:
            self.name = self.model = self.problem = None
        self.work.submit(self._clear)

    def _clear(self):
        gc.collect()
        torch.cuda.empty_cache()

    def _load(self, name):
        if self.name != name:
            return
        self._clear()
        start = time.monotonic()
        try:
            free = torch.cuda.mem_get_info()[0] / 2 ** 30
            if free < MODELS[name].needs:
                raise torch.cuda.OutOfMemoryError(f"only {free:.1f} GB free")
            model = MODELS[name](self.voices)
            for voice in self.voices:  # the first use of a voice is slow, and shows how loud it is
                a = np.concatenate(list(model.stream("Okay, that all sounds good to me. Let's take a look.", voice, threading.Event())))
                self.gain[name, voice] = min(4, LOUDNESS / max(level(a), 1e-3))
            with self.lock:
                if self.name == name:
                    self.model = model
            logging.info("%s loaded in %.0f s", name, time.monotonic() - start)
        except Exception as e:
            model = None
            self._fail(name, e)

    def _fail(self, name, e):
        logging.exception("%s failed", name)
        full = isinstance(e, torch.cuda.OutOfMemoryError) or "out of memory" in str(e)
        with self.lock:
            if self.name == name:
                self.model, self.failed_at = None, time.monotonic()
                self.problem = "the graphics card is full" if full else "it could not start"
        e.__traceback__ = None  # it keeps the model's memory alive
        self._clear()

    def _tidy(self):
        while True:
            time.sleep(60)
            if self.model and time.monotonic() - self.used > IDLE:
                logging.info("%s unloaded, not used for a while", self.name)
                self.release()

    def say(self, name, voice, text, stop, put):
        """Speak one sentence in the background. put gets each piece as soon as it's ready, then None, or an exception.
        Set stop to give up early."""
        voice = voice if voice in self.voices else next(iter(self.voices))

        def run():
            model = self.model
            try:
                if self.name != name or not model:
                    raise RuntimeError("not loaded")
                if not stop.is_set():
                    words, said = self.aligner.read(text)
                    audio = (np.asarray(a, np.float32).ravel() for a in model.stream(said, voice, stop))
                    for piece in pieces(audio, words, self.aligner, self.gain[name, voice]):
                        put(piece)
                put(None)
            except Stopped:
                put(None)
            except Exception as e:
                put(RuntimeError(type(e).__name__))
                if model:
                    model = audio = None  # so the memory can be given back
                    self._fail(name, e)

        self.used = time.monotonic()
        self.work.submit(run)


def pieces(chunks, words, align, gain=1, clock=time.monotonic):
    """Turn audio that arrives bit by bit into pieces the page can play, cut in the quiet between two words.
    left is what remains to be said after a piece, in case the rest never comes."""
    heard, sent, said, runs_out = np.zeros(0, np.float32), 0, 0, None
    shown = [w[0] for w in words]
    for a in chunks:
        heard = np.concatenate([heard, a * gain])
        if not sent and len(heard) > 0.6 * RATE:  # even out the sentence too, then leave it alone once it has started
            more = min(1.6, max(0.6, LOUDNESS / max(level(heard), 1e-3)))
            gain, heard = gain * more, heard * more
        shortest = 0.35 if sent else 0.8  # a longer start, so the next piece is there in time
        if len(heard) - sent < (shortest + 0.2) * RATE:
            continue
        w, s = align(heard, words, finished=False)
        # When the page is waiting or about to run out of sound, a less quiet spot between words is better than a gap
        late = runs_out - clock() < 0.7 if runs_out else len(heard) > 1.4 * RATE
        hush = 0.4 if late else 0.12
        for k in range(len(w), said, -1):  # the latest quiet spot, with at least one word before it
            if k < len(w):
                cut = quiet(heard, w[k - 1][2], w[k][1] + 0.08, hush)
            else:
                cut = len(heard) if paused(heard) and silent_after(heard, w[k - 1][2] + 0.15) else None
            if cut and cut - sent > shortest * RATE:
                if p := piece(heard, sent, cut, w[said:k], [x for x in s if said <= x[3] < k], first=not sent, last=k == len(words)):
                    yield {**p, "left": " ".join(shown[k:])}
                    runs_out = (runs_out or clock()) + (cut - sent) / RATE
                    sent, said = cut, k
                break
    if said == len(words):
        return
    w, s = align(heard, words)
    p = piece(heard, sent, len(heard), w[said:], [x for x in s if x[3] >= said], first=not sent, last=True) if len(heard) > sent else None
    if not p and sent:  # their sound went out with the piece before, so only the captions are missing
        p = {"pcm": bytes(RATE // 10), "words": shown[said:], "wtimes": [0] * len(shown[said:]), "wdurations": [40] * len(shown[said:]), "shapes": []}
    if p:
        yield {**p, "left": ""}


def silent_after(a, t):
    """Whether nothing more was said after a time. If something was, a word was missed."""
    rest = a[int(t * RATE):]
    return not len(rest) or np.sqrt(np.convolve(rest ** 2, np.ones(480) / 480, "same")).max() < 0.25 * level(a)


def piece(heard, start, end, words, shapes, first, last):
    t = start / RATE
    return pack(heard[start:end], [[w, max(0, a - t), b - t] for w, a, b in words],
                [[v, max(0, a - t), max(0, b - t)] for v, a, b, _ in shapes], first, last)


def quiet(a, start, end, hush):
    """The quietest moment between two times, or None if the voice never lets up there."""
    lo, hi = max(0, int((min(start, end) - 0.06) * RATE)), int((max(start, end) + 0.02) * RATE)
    r = np.sqrt(np.convolve(a[lo:hi] ** 2, np.ones(480) / 480, "same"))
    if len(r) < 960:
        return None
    r = r[240:-240]  # the ends only see half a window
    return lo + 240 + int(r.argmin()) if r.min() < hush * level(a) else None
