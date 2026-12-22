"""Seconds from the end of your speech reaching the server to the first reply audio.
Usage: python tests/latency.py question.wav [ws://127.0.0.1:8996/ws]"""
import asyncio
import json
import sys
import time

import numpy as np
import soundfile as sf
import websockets


async def main(wav, url="ws://127.0.0.1:8996/ws"):
    a, rate = sf.read(wav, dtype="float32")
    a = np.interp(np.arange(0, len(a), rate / 16000), np.arange(len(a)), a)
    pcm = (a * 32767).astype("<i2").tobytes()
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "setup", "fresh": True}))
        while json.loads(await ws.recv())["type"] != "ready":
            pass
        for q in (pcm, "What is the biggest open decision on it right now?", "Which one would you tackle first, and why?", pcm):
            t, first, said = time.monotonic(), None, []
            await ws.send(q if isinstance(q, bytes) else json.dumps({"type": "text", "text": q}))
            while (m := json.loads(await ws.recv()))["type"] != "done":
                if m["type"] == "say":
                    first = first or time.monotonic() - t
                    said.append(m["text"])
                elif m["type"] in ("looking", "error"):
                    print("  ", m)
            print(f"first sound {first:.2f}s {m['times']} | {' / '.join(said)[:400]}")


asyncio.run(main(*sys.argv[1:]))
