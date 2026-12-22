"""Record the samples for web/voices.html from the voices list in config.yaml.
With "qwen" as argument: the Dude's designed voices instead, spoken by Qwen3-TTS on the GPU worker (needs speech_url)."""
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
from remote_speech import RemoteSpeech, Stop
from speech import RATE, Speech

LINE = ("Yeah, well, that's a pretty laid back project, man. Three pages are done, "
        "and the last one can wait until tomorrow. You want me to walk you through it, or should we just take it easy?")
cfg = yaml.safe_load((HERE / "config.yaml").read_text())
QWEN_LINE = ("So, what do you think, should we go with Kimi K3.2 Flash? It came in at 47 points, and it's cheaper than the others. "
             "No rush. It'll still be there after lunch.")
out = HERE / "web/voices"


def save(pcm, path):
    path.parent.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af", "loudnorm=I=-18",
                    "-ar", "48000", "-b:a", "128k", str(path)], input=pcm, check=True)
    print(path.stem, f"{len(pcm) / 2 / RATE:.1f}s", flush=True)


if sys.argv[1:] == ["qwen"]:
    worker = RemoteSpeech(None, cfg["speech_url"])
    while (state := worker.prepare("qwen"))["state"] == "loading":
        time.sleep(2)
    if state["state"] != "ready":
        sys.exit(state["problem"])
    for v in cfg["designed_voices"]:
        if v.get("face") == "dude":
            # A sentence at a time, as in a conversation
            save(b"".join(p["pcm"] for s in QWEN_LINE.replace("? ", "?|").replace(". ", ".|").split("|") for p in worker.say(s, "qwen", v["id"], Stop())), out / "qwen" / f"{v['id']}.mp3")
else:
    speech = Speech(cfg["whisper_model"])
    for v in cfg["voices"]:
        save(speech.speak(LINE, v)["pcm"], out / f"{v['id']}.mp3")
