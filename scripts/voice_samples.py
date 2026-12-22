"""Record the samples for web/voices.html from the voices list in config.yaml."""
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
from speech import RATE, Speech

LINE = ("Yeah, well, that's a pretty laid back project, man. Three pages are done, "
        "and the last one can wait until tomorrow. You want me to walk you through it, or should we just take it easy?")
cfg = yaml.safe_load((HERE / "config.yaml").read_text())
speech = Speech(cfg["whisper_model"])
out = HERE / "web/voices"
out.mkdir(exist_ok=True)
for v in cfg["voices"]:
    pcm = speech.speak(LINE, v)["pcm"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af", "loudnorm=I=-18",
                    "-ar", "48000", "-b:a", "128k", str(out / f"{v['id']}.mp3")], input=pcm, check=True)
    print(v["id"], f"{len(pcm) / 2 / RATE:.1f}s")
