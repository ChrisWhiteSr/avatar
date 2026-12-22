# Optional speech worker

The avatar always warms its CPU models. Set `speech_url` in the private
config only after the GPU worker is ready. Remove the setting to stay local.
A failed request retries on CPU and bypasses both remote operations for ten
seconds. Deadlines are 450 ms for transcription and 650 ms for synthesis.
Long utterances may therefore finish on CPU. The worker hears and speaks at
the same time, but does one of each, and returns 503 when busy. The larger
voice models have their own deadlines, in `WAIT` in remote_speech.py.

On a trusted GPU machine, copy speech.py, speech_worker.py and health.py into a private
directory. Use Python 3.12 and a CUDA-compatible driver. For example on Linux
with uv and CUDA 12:

```sh
uv venv --python 3.12
uv pip install torch==2.8.0 kokoro==0.9.4 faster-whisper==1.2.1 transformers==5.27.1 psutil fastapi uvicorn https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
umask 077
openssl rand -hex 32 > speech.key
export LD_LIBRARY_PATH=$(echo .venv/lib/python*/site-packages/nvidia/*/lib | tr ' ' :)
.venv/bin/python speech_worker.py base.en
```

Keep the same private speech.key beside server.py on the avatar host.
Transfer it over SSH. The worker downloads missing models and voices on
first use. Choose large-v3-turbo instead of base.en for a larger recognizer.
Check free VRAM before starting. Allow room for other processes and longer
sentences. Stop with Ctrl-C before loading another large GPU model.

Use an unused tailnet port on the worker host, with localhost forwarding
enabled for WSL. Check existing routes with `tailscale serve status`.
Run `tailscale serve --bg --tcp=18792 tcp://127.0.0.1:8792`.
Set `speech_url: http://speech-worker:18792` using the worker's actual
tailnet IP or MagicDNS name. HTTP carries voice, text and a bearer token,
so use only the encrypted private tailnet. Never use Funnel.
Remove this route with `tailscale serve --tcp=18792 off`.

## Native Windows with NVIDIA

Use a private folder containing the worker files and shared key described
above. In Command Prompt with uv installed, run these commands instead of
the Linux setup. The CUDA wheel is large and needs a compatible driver.

```bat
uv venv --python 3.12
uv pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install kokoro==0.9.4 faster-whisper==1.2.1 transformers==5.27.1 psutil fastapi uvicorn https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
set "PATH=%CD%\.venv\Lib\site-packages\torch\lib;%PATH%"
.venv\Scripts\python.exe speech_worker.py base.en
```

The PATH setting lets CTranslate2 find the CUDA libraries in PyTorch.
Repeat it in each new shell. Use the same Tailscale Serve command above
from Windows. No WSL installation or port forwarding into WSL is needed.

### Start it with Windows

Copy `deploy/windows/` into the same folder, then run once in an administrator PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File install-speech-task.ps1
tailscale set --unattended
```

The first line adds a scheduled task, AvatarSpeech, that starts at boot before anyone signs in and restarts the
worker if it stops. The second keeps Tailscale connected when nobody is signed in. Without it the
avatar uses its own CPU until someone does. The Tailscale Serve route above is remembered across restarts.

To give the card to something else, double-click `speech-off.cmd` in that folder, and `speech-on.cmd` to take it back.
The avatar switches over by itself both ways. Stopping the scheduled task alone is not enough: Python keeps running and keeps the memory.
`Disable-ScheduledTask AvatarSpeech` keeps it off after a reboot.
The latest output is in `worker.log`, and the run before it in `worker.previous.log`.

## The larger voice models (Windows)

Chatterbox Turbo and Qwen3-TTS need about 20 GB of disk and, with Whisper and Kokoro, up to 7 GB of graphics memory.
Set up as above, also copy align.py, engines.py and the `voices` folder, then:

```bat
uv pip install torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install faster-qwen3-tts==0.5.4 transformers==5.15.1 num2words librosa==0.11.0 pyloudnorm omegaconf einops onnx safetensors importlib-metadata
uv pip install --no-deps chatterbox-tts==0.1.7 s3tokenizer conformer==0.3.2 resemble-perth diffusers==0.29.0
set "HF_HUB_CACHE=%CD%\models"
.venv\Scripts\hf.exe download Qwen/Qwen3-TTS-12Hz-1.7B-Base
.venv\Scripts\hf.exe download ResembleAI/chatterbox-turbo --exclude s3gen.safetensors
.venv\Scripts\hf.exe download facebook/wav2vec2-base-960h --exclude "*.h5" --exclude "*.msgpack"
.venv\Scripts\hf.exe download hexgrad/Kokoro-82M --exclude "samples/*"
.venv\Scripts\hf.exe download Systran/faster-whisper-base.en
```

Keep transformers at 5.15.1: Qwen3-TTS fails to load with 5.24. The worker offers the larger models when it finds `voices/voices.json`.
To invent other voices, edit and run `scripts/design_voices.py` there (it also needs Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign; with `CUDA_VISIBLE_DEVICES=-1` it runs on the processor, about a minute for each take), copy the takes you
like into `voices/`, add their words to `voices/voices.json`, and list them under `designed_voices` in `config.yaml`.
