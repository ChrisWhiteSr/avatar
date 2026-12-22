"""Speech to text and text to speech, local or on a private GPU worker."""
import re
import warnings

import numpy as np
import torch

warnings.filterwarnings("ignore")
RATE = 24_000


class Speech:
    def __init__(self, whisper_model, vocabulary="", *, device="cpu"):
        from faster_whisper import WhisperModel
        from kokoro import KPipeline

        torch.set_num_threads(8)
        self.vocabulary = vocabulary
        precision = "int8_float16" if device == "cuda" else "int8"
        self.whisper = WhisperModel(whisper_model, device=device, compute_type=precision, cpu_threads=8)
        self.tts = KPipeline(device=device, lang_code="a", repo_id="hexgrad/Kokoro-82M")
        self.speak("Ready to talk.", "af_heart")
        self.hear(np.zeros(16_000, dtype=np.float32))

    def hear(self, audio):
        """16 kHz mono float32 in, text out."""
        segs, _ = self.whisper.transcribe(audio, language="en", beam_size=1, hotwords=self.vocabulary or None,
                                          condition_on_previous_text=False, without_timestamps=True)
        return "".join(s.text for s in segs if s.no_speech_prob < 0.6).strip()

    @torch.inference_mode()
    def speak(self, text, voice):
        """Return 16-bit PCM plus word timings in milliseconds, with edge silence trimmed.
        voice is a Kokoro name, or a recipe from the voices list in config.yaml."""
        v = voice if isinstance(voice, dict) else {"blend": voice}
        pitch = v.get("pitch", 1)
        audio, words, shapes, offset = [], [], [], 0.0
        for r in self.tts(text, voice=v["blend"], speed=v.get("speed", 1) / pitch):
            a = roughen(deepen(r.audio.numpy(), pitch), v.get("grit", 0))
            for t in r.tokens or []:
                if t.start_ts is None or t.end_ts is None:
                    continue
                if re.search(r"\w", t.text):
                    words.append([t.text, offset + t.start_ts / pitch, offset + t.end_ts / pitch])
                elif words and t.text in ".,;:!?\u2026":
                    words[-1][0] += t.text
            if r.pred_dur is not None:
                shapes += [[shape, offset + s / pitch, offset + e / pitch] for shape, s, e in sounds(r.phonemes, r.pred_dur.tolist())]
            audio.append(a)
            offset += len(a) / RATE
        return pack(np.concatenate(audio), words, shapes) if audio else None


def pack(a, words, shapes, first=True, last=True):
    """Speech as the page wants it: 16-bit PCM, and times in milliseconds. Silence is trimmed off the ends, or off the
    outer end only when this is one piece of a sentence. words and shapes are [text or shape, start, end] in seconds."""
    loud = np.flatnonzero(np.abs(a) > 0.01)
    if not len(loud):
        return None
    lo = max(0, loud[0] - 1_200) if first else 0
    hi = min(len(a), loud[-1] + 3_600) if last else len(a)
    cut = lo / RATE
    end = round((loud[-1] - lo) / RATE * 1000)
    return {
        "pcm": (np.clip(a[lo:hi], -1, 1) * 32767).astype("<i2").tobytes(),
        "words": [w for w, _, _ in words],
        "wtimes": [max(0, round((s - cut) * 1000)) for _, s, _ in words],
        "wdurations": [max(40, round((e - s) * 1000)) for _, s, e in words],
        "shapes": [[v, round((s - cut) * 1000), min(round((e - cut) * 1000), end)] for v, s, e in shapes],
    }


def deepen(a, pitch):
    """Lower the voice by playing it slower. speak() asks Kokoro to talk faster by the same amount, so the pace is kept."""
    if pitch == 1:
        return a
    n = round(len(a) / pitch)
    return np.fft.irfft(np.fft.rfft(a), n).astype(np.float32) * (n / len(a))


def roughen(a, grit):
    """Add gravel: an uneven 25 to 70 Hz flutter in loudness, like loose vocal cords."""
    if not grit:
        return a
    f = np.fft.rfft(np.random.default_rng(1).standard_normal(len(a)))
    hz = np.fft.rfftfreq(len(a), 1 / RATE)
    f[(hz < 25) | (hz > 70)] = 0
    flutter = np.fft.irfft(f, len(a))
    return (a * (1 + grit * np.clip(flutter / flutter.std(), -2, 2) / 2)).astype(np.float32)


# Kokoro's phonemes as mouth shapes. Two-part vowels glide from one shape to the next.
SOUNDS = {
    **dict.fromkeys("pbm", ["PP"]), **dict.fromkeys("fv", ["FF"]), **dict.fromkeys("θð", ["TH"]), **dict.fromkeys("tdɾlTʔ", ["DD"]),
    **dict.fromkeys("nŋ", ["nn"]), **dict.fromkeys("kɡh", ["kk"]), **dict.fromkeys("sz", ["SS"]), **dict.fromkeys("ʃʒʧʤ", ["CH"]),
    **dict.fromkeys("ɹr", ["RR"]), **dict.fromkeys("wuʊ", ["U"]), **dict.fromkeys("ijɪ", ["I"]), **dict.fromkeys("ɑaæ", ["aa"]),
    **dict.fromkeys("eɛəʌɐᵊᵻ", ["E"]), **dict.fromkeys("oɔɒ", ["O"]), **dict.fromkeys("ɜɚ", ["RR"]),
    "A": ["E", "I"], "I": ["aa", "I"], "W": ["aa", "U"], "O": ["O", "U"], "Q": ["O", "U"], "Y": ["O", "I"],
}
FRAME = 600 / RATE  # one step of Kokoro's duration predictor


def sounds(phonemes, durations):
    """List [mouth shape, start, end] in seconds. Durations carry one extra step at each end."""
    out, t = [], durations[0] * FRAME
    begin = t
    for p, d in zip(phonemes, durations[1:]):
        t += d * FRAME
        if p in "ˈˌ":  # a stress mark's time belongs to the vowel after it
            continue
        shapes = SOUNDS.get(p, [])
        for i, shape in enumerate(shapes):
            out.append([shape, begin + (t - begin) * i / len(shapes), begin + (t - begin) * (i + 1) / len(shapes)])
        begin = t
    for a, b in zip(out, out[1:]):  # mouths don't shut between words said in one breath
        if b[1] - a[2] < 0.12:
            a[2] = b[1]
    return out


ABBREV = re.compile(r"(?:\b(?:Dr|Mr|Mrs|Ms|St|vs|e\.g|i\.e|etc)|\b[A-Z])\.$")


class Chunker:
    """Split streamed text into speakable pieces. The first piece is kept short."""

    def __init__(self):
        self.buf, self.first = "", True

    def feed(self, text):
        self.buf += text
        out = []
        while (cut := self._cut()) is not None:
            piece, self.buf = self.buf[:cut], self.buf[cut:]
            if clean(piece):
                out.append(clean(piece))
                self.first = False
        return out

    def _cut(self):
        for m in re.finditer(r"[.!?]+[\"')\u201d]*\s|\n", self.buf):
            if not ABBREV.search(self.buf[: m.end()].rstrip()):
                return m.end()
        if self.first:  # start on a clause if the opening sentence is long
            m = re.search(r"[,;:\u2014]\s", self.buf[12:])
            if m:
                return 12 + m.end()
            # No pause coming soon: break before a joining word instead
            m = re.search(r"\s(?=(?:that|which|who|and|but|because|so|with|for|from|where|when|if|to|in|on)\s)", self.buf[28:])
            if m:
                return 28 + m.end()
        return None

    def flush(self):
        piece, self.buf = clean(self.buf), ""
        return [piece] if piece else []


def clean(s):
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_`#]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if re.search(r"\w", s) else ""
