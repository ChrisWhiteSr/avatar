"""Work out when each word and mouth shape happens in speech from a model that doesn't say.
A small speech recogniser (wav2vec2) hears which letter is likely at every moment. The text is already known, so the
best path of its letters through the audio gives their times. Kokoro's dictionary then supplies the sounds of each word,
and each sound is pinned to the letters that spell it."""
import re

import numpy as np
import torch

from speech import RATE, SOUNDS

VOWELS = set("ɑaæeɛəʌɐᵊᵻoɔɒɜɚiɪuʊAIWOQY")
# Which letters usually spell a sound. Only used to pair letters with sounds inside one word.
SPELL = {**{c: c for c in "pbmfvtdnszlwhr"}, "k": "kcqx", "ɡ": "g", "f": "fpg", "v": "vf", "s": "scxz", "z": "zsx", "ɹ": "r", "ɾ": "td", "T": "td", "ʔ": "t",
         "θ": "t", "ð": "t", "ʃ": "stc", "ʒ": "sgz", "ʧ": "ct", "ʤ": "jgd", "ŋ": "n", "j": "yui", "w": "wuoq"}


class Aligner:
    def __init__(self, device="cuda", name="facebook/wav2vec2-base-960h"):
        from misaki import en, espeak
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
        self.device = device
        self.model = Wav2Vec2ForCTC.from_pretrained(name, dtype=torch.float16 if device == "cuda" else torch.float32).to(device).eval()
        self.vocab = Wav2Vec2Processor.from_pretrained(name).tokenizer.get_vocab()
        self.g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False), unk="")

    def read(self, text):
        """The words of a sentence, as [shown text, letters to listen for, sounds], and the sentence with its numbers
        written out. Punctuation joins the word before it."""
        out, said = [], ""
        for t in self.g2p(text)[1]:
            spoken = say_number(t.text)
            said += spoken + (t.whitespace or "")
            if re.search(r"\w", spoken):
                out.append([t.text, re.sub(r"[^A-Za-z']", "", spoken), (t.phonemes or "").replace("ˈ", "").replace("ˌ", "")])
            elif out and t.text in ".,;:!?\u2026":
                out[-1][0] += t.text
        return out, said

    @torch.inference_mode()
    def letters(self, audio):
        """How likely each letter is, for every 20 ms step."""
        n = len(audio) * 2 // 3  # 24 kHz to the 16 kHz it expects
        a = torch.fft.irfft(torch.fft.rfft(torch.from_numpy(audio).to(self.device))[:n // 2 + 1], n)
        a = (a - a.mean()) / (a.std() + 1e-7)
        dtype = next(self.model.parameters()).dtype
        return torch.log_softmax(self.model(a[None].to(dtype)).logits[0].float(), -1).cpu().numpy()

    def __call__(self, audio, words, finished=True):
        """words comes from read(). Return words [[text, start, end]] and shapes [[shape, start, end, word]] in seconds. With finished=False the audio
        may stop anywhere in the text, and only the words heard to their end are returned. The fourth item of a shape is
        the number of its word."""
        if not words or len(audio) < RATE // 10:
            return [], []
        ids, owner = [], []
        bar = self.vocab["|"]
        for i, (_, spoken, _) in enumerate(words):
            for c in spoken.upper():
                if c in self.vocab:
                    ids.append(self.vocab[c])
                    owner.append(i)
            ids.append(bar)
            owner.append(i)
        logp = self.letters(audio)
        spans = best_path(logp, ids, self.vocab["<pad>"], finished)
        step = len(audio) / RATE / len(logp)
        loud = np.sqrt(np.convolve(audio ** 2, np.ones(480) / 480, "same"))[::240]  # every 10 ms
        ends = np.flatnonzero(loud > max(0.01, loud.max() * 0.04)) / 100
        first, last = (ends[0], ends[-1]) if len(ends) else (0, len(audio) / RATE)
        found = []
        for i, w in enumerate(words):
            mine = [(s, e) for (s, e), o, k in zip(spans, owner, ids) if o == i and k != bar and s is not None]
            total = sum(o == i and k != bar for o, k in zip(owner, ids))
            found.append((mine[0][0] * step, mine[-1][1] * step, mine) if mine and len(mine) == total else None)
        if not finished:
            known = next((i for i, f in enumerate(found) if not f), len(found))
            if known and not paused(audio):  # the last word may still be going on
                known -= 1
            words, found = words[:known], found[:known]
        fill(found, first, last)
        out, shapes = [], []
        for i, ((shown, spoken, phones), (s, e, mine)) in enumerate(zip(words, found)):
            nxt = found[i + 1][0] if i + 1 < len(found) else last
            # The recogniser marks a letter's peak, so a word really runs a little past its last letter
            s, e = max(first, s - 0.03), min(max(e + 0.05, min(nxt - 0.02, e + 0.16)), max(last, e))
            out.append([shown, s, max(e, s + 0.04)])
            shapes += [[*x, i] for x in word_shapes(phones, spoken, s, max(e, s + 0.04), [(a * step, b * step) for a, b in mine])]
        # Match Kokoro's own habits, which the faces are tuned to: it calls words a little early and sounds a little late
        for w in out:
            w[1] = max(0, w[1] - 0.04)
        for x in shapes:
            x[1], x[2] = x[1] + 0.065, x[2] + 0.065
        for a, b in zip(shapes, shapes[1:]):  # mouths don't shut between words said in one breath
            if b[1] - a[2] < 0.12:
                a[2] = b[1]
        return out, shapes


def paused(audio):
    """Whether the speaker has just fallen silent: the last tenth of a second is much quieter than the rest."""
    tail = audio[-RATE // 10:]
    return np.sqrt(np.mean(tail ** 2)) < 0.05 * np.sqrt(np.mean(audio ** 2))


def say_number(word):
    """Write out numbers, since the models read them in different ways: 22nd, $25, 40%, 2026, 3:30, v0.6."""
    if not re.search(r"\d", word):
        return {"%": "percent", "&": "and", "+": "plus", "=": "equals"}.get(word, word)
    from num2words import num2words

    def number(m):
        n, year = m[0].replace(",", ""), "," not in m[0]
        if "." in n:
            return num2words(float(n)) if n.count(".") == 1 else " point ".join(num2words(int(x)) for x in n.split("."))
        if year and len(n) == 4 and (1100 <= int(n) < 2000 or 2010 <= int(n) < 2100):
            return num2words(int(n), to="year")
        if len(n) > 1 and n[0] == "0" or len(n) > 12:
            return " ".join(num2words(int(d)) for d in n)
        return num2words(int(n))

    word = re.sub(r"\$(\d[\d,]*)\.(\d\d)\b", lambda m: f"{number(re.match('.*', m[1]))} dollars and {num2words(int(m[2]))} cents", word)
    word = re.sub(r"\$(\d[\d,.]*\d|\d)", lambda m: number(re.match(".*", m[1])) + (" dollar" if m[1] == "1" else " dollars"), word)
    word = re.sub(r"\b(\d{1,2}):(\d\d)\b", lambda m: num2words(int(m[1])) + ("" if m[2] == "00" else " " + ("oh " if m[2][0] == "0" else "") + num2words(int(m[2]))), word)
    word = re.sub(r"(\d+)(?:st|nd|rd|th)\b", lambda m: num2words(int(m[1]), to="ordinal"), word)
    word = re.sub(r"\d[\d,]*(?:\.\d+)*", lambda m: f" {number(m)} ", word.replace("%", " percent"))
    word = re.sub(r"y s\b", "ies", re.sub(r"\s+", " ", word)).strip()
    return re.sub(r"(?<=[a-z]) (?=[,.;:!?'])", "", word)


def best_path(logp, ids, blank, finished):
    """Viterbi over blank, letter, blank, letter ... Returns [start, end) steps for each letter, or (None, None) if not reached."""
    T, N = len(logp), len(ids)
    states = np.full(2 * N + 1, blank)
    states[1::2] = ids
    S = len(states)
    emit = logp[:, states]
    # A letter can follow another directly, skipping the blank, unless they are the same letter
    skip = np.zeros(S, bool)
    skip[3::2] = states[3::2] != states[1:-2:2]
    score = np.full(S, -np.inf)
    score[:2] = emit[0, :2]
    back = np.zeros((T, S), np.int8)
    for t in range(1, T):
        one = np.concatenate([[-np.inf], score[:-1]])
        two = np.where(skip, np.concatenate([[-np.inf, -np.inf], score[:-2]]), -np.inf)
        choice = np.stack([score, one, two])
        back[t] = choice.argmax(0)
        score = choice.max(0) + emit[t]
    s = (S - 2 + int(score[-1] >= score[-2])) if finished and np.isfinite(score[-2:]).any() else int(score.argmax())
    path = np.empty(T, int)
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans = []
    for n in range(N):
        at = np.flatnonzero(path == 2 * n + 1)
        spans.append((int(at[0]), int(at[-1]) + 1) if len(at) else (None, None))
    return spans


def fill(found, first, last):
    """Give words that were not heard an even share of the gap they are in."""
    i = 0
    while i < len(found):
        if found[i]:
            i += 1
            continue
        j = i
        while j < len(found) and not found[j]:
            j += 1
        a = found[i - 1][1] if i else first
        b = max(a + 0.05, found[j][0] if j < len(found) else last)
        for k in range(i, j):
            found[k] = (a + (b - a) * (k - i) / (j - i), a + (b - a) * (k - i + 1) / (j - i), [])
        i = j


def word_shapes(phones, letters, start, end, spans):
    """Spread a word's sounds over its time, pinned where a sound and the letter that spells it can be matched."""
    phones = [p for p in phones if p in SOUNDS]
    if not phones:
        return []
    n, m = len(phones), len(letters) if len(spans) == len(letters) else 0
    pins = {}
    if m:
        cost = np.zeros((n + 1, m + 1))
        cost[:, 0], cost[0] = np.arange(n + 1), np.arange(m + 1) * 0.6
        fits = lambda i, j: letters[j].lower() in SPELL.get(phones[i], "aeiouy")
        for i in range(n):
            for j in range(m):
                cost[i + 1, j + 1] = min(cost[i, j] + (0 if fits(i, j) else 1.7), cost[i, j + 1] + 1, cost[i + 1, j] + 0.6)
        i, j = n, m
        while i and j:
            if cost[i, j] == cost[i - 1, j - 1] + (0 if fits(i - 1, j - 1) else 1.7):
                i, j = i - 1, j - 1
                if fits(i, j):
                    pins[i] = max(start, spans[j][0] - 0.03)
            elif cost[i, j] == cost[i - 1, j] + 1:
                i -= 1
            else:
                j -= 1
    size = np.array([1.7 if p in VOWELS else 1.0 for p in phones])
    starts = [None] * n + [end]
    for i, t in pins.items():
        starts[i] = t
    starts[0] = start
    known = [i for i, t in enumerate(starts) if t is not None]
    for a, b in zip(known, known[1:]):  # sounds without a pin share the time between their neighbours
        if starts[b] < starts[a] + 0.02 * (b - a):
            starts[b] = min(end, starts[a] + 0.02 * (b - a)) if b < n else max(end, starts[a] + 0.02)
        share = np.cumsum(size[a:b]) / size[a:b].sum()
        for k in range(a + 1, b):
            starts[k] = starts[a] + (starts[b] - starts[a]) * share[k - a - 1]
    out = []
    for i, p in enumerate(phones):
        names, a, b = SOUNDS[p], starts[i], max(starts[i + 1], starts[i])
        out += [[s, a + (b - a) * k / len(names), a + (b - a) * (k + 1) / len(names)] for k, s in enumerate(names)]
    return out
