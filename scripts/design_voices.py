"""Invent the voices that Chatterbox and Qwen3-TTS speak with. No real person is copied: Qwen's VoiceDesign model makes
each one up from a written description. Needs the GPU worker's setup (SPEECH.md) and about 5 GB of free graphics memory.
  python design_voices.py out-folder [takes] [voice id ...]"""
import sys
import wave
from pathlib import Path

import numpy as np
import torch

# What each voice says in its reference clip. The models copy its pace and mood as well as its sound.
VOICES = {
    "willow": ("A woman in her early thirties with a warm, smooth, slightly low American voice. Relaxed, friendly and natural, "
               "like chatting with a good friend, clear studio recording.",
               "Hey, good to see you. So I had a look at the project this morning, and honestly, it's coming together really nicely. "
               "There are a couple of small things left, but nothing to worry about."),
    "june": ("A woman in her twenties with a bright, clear, lively American voice. Upbeat but natural and conversational, clear studio recording.",
             "Oh, good, you're back! Okay, so I found the thing that was breaking the build, and it was tiny. "
             "I fixed it, ran everything again, and it all looks great now."),
    "sam": ("A man in his thirties with a clear, friendly, mid-low American voice. Calm, confident and conversational, clear studio recording.",
            "Morning. So here's where we are. The new version is running, the tests are passing, and there's one decision I need from you. "
            "It's a quick one, so let's get it out of the way."),
    "dude": ("A man in his early fifties with a deep, slightly gravelly, laid-back West Coast American voice. Slow, unhurried and mellow, "
             "a little sleepy, amused, warm and easygoing. Clear studio recording.",
             "Yeah, well, you know, I took a look at the whole thing, man, and it's all good. "
             "There's a couple of loose ends, sure, but, uh, nothing that's gonna ruin anybody's afternoon."),
    "dude-gravel": ("A man in his late fifties with a low, raspy, weathered American voice. Very relaxed and slow, dry sense of humour, "
                    "speaks quietly and close to the microphone. Clear studio recording.",
                    "Yeah, well, you know, I took a look at the whole thing, man, and it's all good. "
                    "There's a couple of loose ends, sure, but, uh, nothing that's gonna ruin anybody's afternoon."),
}


def main():
    from faster_qwen3_tts import FasterQwen3TTS
    out = Path(sys.argv[1])
    takes = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    out.mkdir(parents=True, exist_ok=True)
    model = FasterQwen3TTS.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign")
    for name in sys.argv[3:] or VOICES:
        description, text = VOICES[name]
        for take in range(takes):
            torch.manual_seed(100 + take)
            audio, rate = model.generate_voice_design(text=text, instruct=description, language="English")
            a = np.concatenate([np.asarray(x).ravel() for x in audio])
            a = a / np.abs(a).max() * 0.9
            with wave.open(str(out / f"{name}-{take}.wav"), "wb") as f:
                f.setnchannels(1), f.setsampwidth(2), f.setframerate(rate)
                f.writeframes((a * 32767).astype("<i2").tobytes())
            print(name, take, f"{len(a) / rate:.1f}s", flush=True)


if __name__ == "__main__":
    main()
