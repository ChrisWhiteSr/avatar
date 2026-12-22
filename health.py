"""How the avatar and its two computers are doing. Fixed, read-only checks: the model can't choose a command."""
import asyncio
import logging
import os
import shutil
import subprocess
import time
from collections import deque

started = time.time()
recent = deque(maxlen=400)  # this program's own log
BORING = (" mic {", "Processing audio", "turn times")


class Remember(logging.Handler):
    def emit(self, record):
        line = f"{time.strftime('%H:%M:%S', time.localtime(record.created))} {record.levelname} {record.getMessage()}"
        if not any(b in line for b in BORING):
            recent.append(line.splitlines()[0][:240])


def graphics():
    """One line for each NVIDIA card in this computer."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ["no NVIDIA tools here"]
    ask = "name,utilization.gpu,memory.used,memory.total,temperature.gpu"
    try:
        out = subprocess.run([exe, f"--query-gpu={ask}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4)
        cards = [[x.strip() for x in r.split(",")] for r in out.stdout.strip().splitlines()]
        return [f"{n}: {busy}% busy, {int(used) / 1024:.1f} of {int(total) / 1024:.1f} GB memory used, {heat} C" for n, busy, used, total, heat in cards] or ["no card found"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ["the graphics card did not answer"]


def computer():
    import psutil
    m, d = psutil.virtual_memory(), psutil.disk_usage(os.path.abspath(os.sep))
    return [f"processor {psutil.cpu_percent(0.4):.0f}% busy, {psutil.cpu_count()} threads",
            f"memory {m.used / 2 ** 30:.0f} of {m.total / 2 ** 30:.0f} GB used, system disk {d.percent:.0f}% full, up {(time.time() - psutil.boot_time()) / 86400:.1f} days",
            *(f"graphics card {g}" for g in graphics())]


def span(seconds):
    return f"{seconds / 3600:.1f} hours" if seconds > 5400 else f"{seconds / 60:.0f} minutes"


async def report(speech, engine, note):
    """Everything, as text for the model. speech is the server's Speech or RemoteSpeech."""
    here = asyncio.to_thread(computer)
    remote = hasattr(speech, "health")
    far = asyncio.to_thread(speech.health) if remote else asyncio.sleep(0)
    here, far = await asyncio.gather(here, far)
    out = [f"THIS COMPUTER (runs the avatar, for {span(time.time() - started)} since its last start)", *here, "", "SPEECH"]
    if not remote:
        out.append("Set up to run on this computer's processor only")
    else:
        out.append({True: "The last request ran on the speech computer's graphics card", False: "The last request fell back to this computer's processor",
                    None: "Nothing has been said or heard since the last start"}[speech.working])
        out.append(f"Chosen voice model: {engine}. " + (note or "No problem noted"))
        out += ["", "SPEECH COMPUTER"]
        if isinstance(far, dict):
            out += [f"speech program answering, running for {span(far['running'])}, larger voice model loaded: {far['engine'] or 'none'}", *far["computer"]]
            out += ["its latest log lines:", *(f"  {r}" for r in far["log"])]
        else:
            out.append(far)
    trouble = [r for r in recent if " WARNING " in r or " ERROR " in r][-8:]
    out += ["", "LATEST LOG LINES HERE", *(f"  {r}" for r in list(recent)[-12:]), "WARNINGS AND ERRORS SINCE THE LAST START", *(f"  {r}" for r in trouble or ["none"])]
    return "\n".join(out)
