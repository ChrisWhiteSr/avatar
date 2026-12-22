import asyncio
import base64
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import uvicorn
import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from brain import Brain
from builders import Builders
import health
import transcripts
from subscriptions import SubscriptionBrain
from knowledge import discover_projects
from remote_speech import RemoteSpeech, Stop, Unavailable
from speech import Chunker, Speech

HERE = Path(__file__).parent
CFG = yaml.safe_load((HERE / "config.yaml").read_text())


def projects():
    return discover_projects("~/Code", CFG["projects"])


def default_project(items):
    return next((p["id"] for p in CFG["projects"] if p["id"] in items), min(items, default=None))



FACES = {f["id"]: f for f in CFG["faces"]}
VOICES = {v["id"]: v for v in CFG.get("voices", [])}
# The larger voice models need the GPU worker. Kokoro is always there
VOICE_MODELS = {m["id"]: m for m in CFG.get("voice_models", [])} if CFG.get("speech_url") else {}
DESIGNED = {v["id"]: v for v in CFG.get("designed_voices", [])}
log = logging.getLogger("avatar")
ears, mouth = ThreadPoolExecutor(1), ThreadPoolExecutor(1)
speech = None
builders = Builders(CFG)
MODELS = {m["id"]: m for m in CFG["models"]}
brains: dict[tuple[str, str], Brain] = {}
brains_lock = asyncio.Lock()
current: "Talk | None" = None


@asynccontextmanager
async def life(app):
    global speech
    vocab = ", ".join([CFG["name"], *(p["label"] for p in CFG["projects"])])
    speech = await asyncio.to_thread(Speech, CFG["whisper_model"], vocab)
    if CFG.get("speech_url"):
        speech = RemoteSpeech(speech, CFG["speech_url"])
    log.info("ready")
    watcher = asyncio.create_task(watch_jobs())
    yield
    watcher.cancel()
    for b in brains.values():
        await b.close()


app = FastAPI(lifespan=life)


async def watch_jobs():
    while True:
        try:
            if await builders.check() and current:
                await current.send(type="news")
        except Exception:
            log.exception("checking jobs failed")
        await asyncio.sleep(8)


async def show_job(**m):
    if current:
        await current.send(type="job", **m)


def web_version():
    """Changes when a file of the page changes, so an open page knows to reload."""
    return str(max(p.stat().st_mtime_ns for p in (HERE / "web").iterdir() if p.is_file()))


def finish(pieces):
    pieces.close()  # hangs up, which stops the model


async def get_brain(pid, fresh=False):
    async with brains_lock:
        if fresh and pid in brains:
            await brains.pop(pid).close()
        if pid not in brains:
            project, model = pid
            backend = SubscriptionBrain if "/" in model else Brain
            b = backend(dict(CFG, model=model), projects()[project])
            b.builders, b.notify = builders, show_job
            b.may_build = lambda: bool(current and current.may_build)
            b.transcript = transcripts.Transcript(b.project, model, CFG["user_name"], CFG["name"])
            b.health = lambda: health.report(speech, current.engine if current else "kokoro", current.engine_note if current else "")
            await b.start()
            brains[pid] = b
        return brains[pid]


class Talk:
    """One browser connection. A newer connection replaces an older one."""

    def __init__(self, ws):
        self.ws = ws
        self.turn = 0
        self.project = default_project(projects())
        self.model = CFG["model"]
        self.voice = next(iter(FACES.values()))["voice"]  # for Kokoro
        self.engine, self.designed = "kokoro", None  # another voice model, and the voice it speaks with
        self.engine_note = ""
        self.cut_off = None
        self.tasks = set()
        self.epoch = 0
        self.unasked = []  # said by the user, but cut short before Claude got it
        self.may_build = builders.permits(ws.headers)
        self.scope = 0  # changes with the topic, so old words don't carry over

    @property
    def session(self):
        return self.project, self.model

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self._done)

    def _done(self, t):
        self.tasks.discard(t)
        if not t.cancelled() and t.exception():
            log.error("turn failed", exc_info=t.exception())

    async def send(self, **m):
        try:
            await self.ws.send_text(json.dumps(dict(m, epoch=self.epoch)))
        except (RuntimeError, WebSocketDisconnect):
            pass  # browser went away

    async def stop(self):
        self.turn += 1
        if b := brains.get(self.session):
            try:
                await b.interrupt()
            except Exception:
                log.exception("interrupt failed")

    async def begin(self, message):
        if self.project is None:
            return await self.send(type="error", text="Select a project first.")
        await self.stop()
        if current is self:
            if isinstance(message, bytes):
                self.spawn(self.heard(self.turn, message))
            else:
                self.spawn(self.reply(self.turn, message))

    async def heard(self, turn, pcm):
        t0, scope = time.monotonic(), self.scope
        try:
            audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
            text = await asyncio.get_running_loop().run_in_executor(ears, speech.hear, audio)
        except Exception:
            log.exception("transcription failed")
            if turn == self.turn:
                await self.send(type="error", text="Could not transcribe that. Please try again.")
            return
        if turn != self.turn:
            # They paused, then carried on. Keep the first part for the next question.
            if text and scope == self.scope:
                self.unasked.append(text)
            return
        if not text and not self.unasked:
            return await self.send(type="nothing")
        await self.reply(turn, text, t0, time.monotonic() - t0)

    async def reply(self, turn, text, t0=None, stt=0.0, news=False):
        t0 = t0 or time.monotonic()
        if turn != self.turn:
            return
        pid, brain, scope = self.session, None, self.scope
        if not news:
            text = " ".join([*self.unasked, text]).strip()
            self.unasked.clear()
        question, asked, problem = text, False, ""
        await self.send(type="you", text="" if news else text, turn=turn)
        if turn != self.turn:
            if scope == self.scope and not news:
                self.unasked.append(question)
            return
        if self.cut_off is not None:
            said = self.cut_off or "nothing yet"
            text = f"[{CFG['user_name']} interrupted you. What they had heard of your last reply: {said}]\n{text}"
            self.cut_off = None
        times = {"hear": round(stt, 2)}
        queue: asyncio.Queue = asyncio.Queue()
        voice = asyncio.create_task(self._voice(turn, queue, t0, times))
        chunks = Chunker()
        try:
            brain = await get_brain(pid)
            if brain.notes:
                text = "\n".join([*brain.notes, text])
                brain.notes.clear()

            def valid():
                nonlocal asked
                is_current = turn == self.turn and brains.get(pid) is brain
                if is_current and not asked:
                    asked = True
                    brain.user_turn = not news
                    brain.asked = "" if news else question
                    brain.turns += not news
                    if not news:
                        brain.transcript.question(question)
                return is_current

            async for kind, data in brain.ask(text, valid):
                if kind == "text":
                    brain.transcript.answer(data)
                elif kind == "tool":
                    brain.transcript.pause()
                elif kind == "error":
                    problem = data
                if turn != self.turn:
                    continue  # interrupted: let the session finish this turn quietly
                if kind == "text":
                    times.setdefault("think", round(time.monotonic() - t0 - stt, 2))
                    for c in chunks.feed(data):
                        queue.put_nowait(c)
                elif kind == "draw":
                    queue.put_nowait(data)
                elif kind in ("tool", "boundary"):
                    for c in chunks.flush():
                        queue.put_nowait(c)
                    if kind == "tool":
                        await self.send(type="looking")
                elif kind == "error":
                    await self.send(type="error", text=data)
            if not asked and scope == self.scope and not news:
                self.unasked.append(question)
            for c in chunks.flush():
                queue.put_nowait(c)
        except Exception as e:
            log.exception("model session failed")
            problem = "The model session was lost"
            if brain and brains.get(pid) is brain:
                brains.pop(pid)
                await brain.close()
            if turn != self.turn:
                return
            await self.send(type="error", text=f"Lost the model session ({type(e).__name__}). Try again.")
        finally:
            if asked:
                brain.transcript.end(problem or ("interrupted" if turn != self.turn else ""))
                if brain.transcript.failed and turn == self.turn:
                    await self.send(type="notice", text="This conversation could not be saved. The server log says why.")
            queue.put_nowait(None)
            await voice
        if turn == self.turn:
            await self.send(type="done", turn=turn, times=times)
            log.info("turn times %s", times)

    async def _voice(self, turn, queue, t0, times):
        marks = []
        while True:
            try:  # the next words may be a while on a detailed drawing, so a mark doesn't wait long for them
                text = await asyncio.wait_for(queue.get(), 0.8 if marks and marks[0][0] != "step" else None)
            except TimeoutError:
                if turn == self.turn:
                    await self.send(type="draw", turn=turn, board=marks)
                marks = []
                continue
            if text is None:
                break
            if turn != self.turn:
                continue
            if isinstance(text, list):  # silent mark for the next spoken words
                marks.append(text)
                if len(marks) >= 6 and text[0] != "step":
                    await self.send(type="draw", turn=turn, board=marks)
                    marks = []
                continue
            try:
                async for a in self._speak(turn, text):
                    if turn != self.turn:
                        break
                    times.setdefault("first_sound", round(time.monotonic() - t0, 2))
                    part = a.pop("left", None) is not None
                    if marks and a["words"]:
                        a["board"], marks = marks, []
                    await self.send(type="say", turn=turn, text=text, part=part, pcm=base64.b64encode(a.pop("pcm")).decode(), **a)
            except Exception:
                log.exception("could not speak a sentence")

        if marks and turn == self.turn:  # a sketch without accompanying words
            await self.send(type="draw", turn=turn, board=marks)

    async def _speak(self, turn, text):
        """The sentence in one or more pieces. Whatever the chosen voice model can't say, Kokoro does."""
        loop = asyncio.get_running_loop()
        if self.engine != "kokoro":
            stop = Stop()
            pieces = speech.say(text, self.engine, self.designed, stop)
            ask = None
            try:
                while True:
                    ask = loop.run_in_executor(mouth, next, pieces, None)
                    while not (await asyncio.wait([ask], timeout=0.05))[0]:
                        if turn != self.turn:
                            stop.set()
                            return
                    if (a := ask.result()) is None:
                        await self.voice_note("")
                        return
                    text = a["left"]
                    yield a
            except Unavailable as e:
                await self.voice_note(str(e))
                if not text:
                    return
            finally:
                stop.set()
                loop.run_in_executor(mouth, finish, pieces)
        a = await loop.run_in_executor(mouth, speech.speak, text, self.voice)
        if a:
            yield a

    async def voice_note(self, problem):
        """Tell the page when Kokoro stands in for the chosen voice model, and when that is over."""
        note = f"Speaking with Kokoro. {VOICE_MODELS[self.engine]['label']}: {problem}" if problem else ""
        if note != self.engine_note:
            self.engine_note = note
            log.info("voice model %s: %s", self.engine, problem or "in use")
            await self.send(type="voice", text=note)

    async def load_voice(self, scope):
        """Get the chosen voice model ready, and say so when it is."""
        while scope == self.scope and current is self and self.engine != "kokoro":
            state = await asyncio.to_thread(speech.prepare, self.engine)
            if scope != self.scope:
                return
            await self.voice_note({"ready": "", "loading": "it is still loading"}.get(state["state"], state.get("problem")))
            await asyncio.sleep({"ready": 600, "loading": 2}.get(state["state"], 30))

    async def control(self, m):
        kind = m.get("type")
        if kind == "text" and m.get("text", "").strip():
            await self.begin(m["text"].strip()[:4000])
        elif kind == "interrupt":
            self.epoch = m.get("epoch", 0)
            self.cut_off = str(m.get("heard", ""))[-600:]
            await self.stop()
        elif kind == "news":  # the page is quiet, so tell what the builders reported
            if self.may_build and self.project and (text := builders.news()):
                await self.stop()
                self.spawn(self.reply(self.turn, text, news=True))
        elif kind == "job":
            await self.answer_draft(bool(m.get("send")))
        elif kind == "mic":
            log.info("mic %s", json.dumps({k: str(v)[:200] for k, v in m.items() if k != "type"}))
        elif kind == "setup":
            self.epoch = m.get("epoch", 0)
            self.cut_off = None
            self.unasked.clear()
            self.scope += 1
            await self.stop()
            model = m.get("model", CFG["model"])
            if not isinstance(model, str) or model not in MODELS:
                return await self.send(type="error", text="Unknown model. Reload the page.")
            self.model = model
            project = m.get("project", self.project)
            if not isinstance(project, str) or project not in projects():
                self.project = None
                return await self.send(type="error", text="Project unavailable. Reload and select another topic.")
            self.project = project
            if m.get("face") in FACES:
                face = FACES[m["face"]]
                self.voice = VOICES.get(m.get("voice")) or face["voice"]
                self.designed = m["designed"] if m.get("designed") in DESIGNED else face.get("designed", next(iter(DESIGNED), None))
            self.engine = m["speech"] if m.get("speech") in VOICE_MODELS else "kokoro"
            self.engine_note = ""
            if self.engine != "kokoro":
                self.spawn(self.load_voice(self.scope))
            self.spawn(self.warm(self.turn, self.session, bool(m.get("fresh"))))

    async def answer_draft(self, send):
        """The Send and Cancel buttons on a drafted job."""
        brain = brains.get(self.session)
        if not (brain and brain.draft and self.may_build):
            return await self.send(type="job", state="gone")
        if not send:
            brain.draft = None
            brain.notes.append(f"[{CFG['user_name']} pressed Cancel. The drafted job was not sent.]")
            return await self.send(type="job", state="gone")
        try:
            await brain.send_draft()
            brain.notes.append(f"[{CFG['user_name']} pressed Send. The drafted job has been sent.]")
        except Exception:
            log.exception("could not send the job")

    async def warm(self, turn, pid, fresh):
        try:
            brain = await get_brain(pid, fresh)
            if turn != self.turn:
                return
            await self.send(type="ready", project=pid[0], model=pid[1])
            await brain.show_draft()
            if self.may_build and builders.waiting():
                await self.send(type="news")
        except Exception as e:
            log.exception("could not open model session")
            if turn != self.turn:
                return
            await self.send(type="error", text=f"Could not open a model session: {e}")


@app.websocket("/ws")
async def ws(sock: WebSocket):
    global current
    # Browsers send Origin; refuse other sites so they can't drive the avatar.
    origin = sock.headers.get("origin", "")
    if origin and origin.split("//")[-1] != sock.headers.get("host"):
        return await sock.close(1008)
    await sock.accept()
    old = current
    me = current = Talk(sock)
    log.info("page connected, may start agents: %s", me.may_build)
    if old:
        await old.stop()
        await old.send(type="replaced")
    try:
        while current is me:
            m = await sock.receive()
            if current is not me or m["type"] == "websocket.disconnect":
                break
            if m.get("bytes"):
                await me.begin(m["bytes"])
            elif m.get("text"):
                await me.control(json.loads(m["text"]))
    except WebSocketDisconnect:
        pass
    finally:
        if current is me:
            current = None
            await me.stop()


@app.get("/config")
def config():
    items = projects()
    ordered = sorted(items.values(), key=lambda p: (-p.activity_ns(), p.label.casefold(), p.id))
    return {"version": web_version(), "models": CFG["models"], "defaultModel": CFG["model"], "name": CFG["name"],
            "defaultProject": default_project(items),
            "projects": [{"id": p.id, "label": p.label} for p in ordered], "faces": CFG["faces"],
            "voices": [{k: v[k] for k in ("id", "label", "note")} for v in VOICES.values()],
            "voiceModels": [{"id": m["id"], "label": m["label"]} for m in VOICE_MODELS.values()], "designedVoices": list(DESIGNED.values())}


@app.get("/transcripts")
def transcript_list(project: str):
    p = projects().get(project)
    return transcripts.listing(p) if p else JSONResponse([], 404)


@app.get("/transcript")
def transcript_text(project: str, name: str):
    p = projects().get(project)
    text = transcripts.read(p, name) if p else None
    return PlainTextResponse("No such conversation" if text is None else text, 404 if text is None else 200, {"Cache-Control": "no-store"})


@app.get("/")
def index():
    return FileResponse(HERE / "web/index.html", headers={"Cache-Control": "no-cache"})


class Page(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"  # pick up changes on reload
        return r


app.mount("/", Page(directory=HERE / "web"))

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger().addHandler(health.Remember())
    uvicorn.run(app, host=CFG["host"], port=int(os.environ.get("AVATAR_PORT", CFG["port"])), ws_max_size=16_000_000, log_level="warning")
