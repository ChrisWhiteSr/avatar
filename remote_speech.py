"""Optional private worker. Keep both local models warm for immediate failover."""
import base64
import json
import logging
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

PIECE = {"pcm", "words", "wtimes", "wdurations", "shapes"}
# The larger voice models: seconds to wait for the first sound, more for each letter, and seconds between pieces
WAIT = {"chatterbox": (2, 0.03, 4), "qwen": (3, 0.01, 2.5)}


class Unavailable(Exception):
    """A voice model can't be used now. The text says why, in words for the page."""


class Stop(threading.Event):
    """Set it to hang up at once, even while waiting for sound. That also stops the model on the other end."""
    sock = None

    def set(self):
        super().set()
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already closed


class RemoteSpeech:
    def __init__(self, local, url):
        self.local = local
        self.url = url.rstrip("/")
        self.retry_at = 0
        self.working = None  # only changes are logged
        self.pool = ThreadPoolExecutor(2)

    def _open(self, operation, payload, timeout):
        """Send a request. Return the connection and its response, once that has started."""
        token = Path(__file__).with_name("speech.key").read_text().strip()
        if not token:
            raise ValueError("missing speech key")
        url = urlsplit(self.url)
        if url.scheme != "http":
            raise ValueError("expected private HTTP endpoint")
        client = HTTPConnection(url.hostname, url.port, timeout=0.15)
        try:
            client.connect()
            client.sock.settimeout(timeout)
            client.request("POST", "/" + operation, json.dumps(payload),
                           {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            response = client.getresponse()
            if response.status != 200:
                raise ValueError("worker error")
            return client, response
        except BaseException:
            client.close()
            raise

    def _request(self, operation, payload, timeout=1):
        client, response = self._open(operation, payload, timeout)
        try:
            result = json.loads(response.read(16_000_000))
        finally:
            client.close()
        if operation == "hear":
            if not isinstance(result, str):
                raise ValueError("invalid transcript")
        elif operation == "speak":
            result = unpack(result, PIECE)
        return result

    def _call(self, operation, payload, timeout, *args):
        if time.monotonic() >= self.retry_at:
            future = self.pool.submit(self._request, operation, payload)
            try:
                result = future.result(timeout)
                if not self.working:
                    logging.info("Speech is on the GPU worker")
                self.working = True
                return result
            except Exception as exc:
                future.cancel()
                self._lost(exc)
        return getattr(self.local, operation)(*args)

    def _lost(self, exc):
        self.retry_at = time.monotonic() + 10
        logging.warning("Speech worker unavailable (%s), using CPU", type(exc).__name__)
        self.working = False

    def hear(self, audio):
        payload = {"audio": base64.b64encode(audio.astype("<f4", copy=False)).decode(),
                   "vocabulary": self.local.vocabulary}
        return self._call("hear", payload, 0.45, audio)

    def speak(self, text, voice):
        return self._call("speak", {"text": text, "voice": voice}, 0.65, text, voice)

    def prepare(self, engine):
        """Ask the worker to load a voice model. Returns {state: ready, loading or failed, problem}."""
        try:
            result = self._request("prepare", {"engine": engine})
            if result["state"] in ("ready", "loading", "failed"):
                return result
        except Exception as exc:
            logging.warning("Could not prepare %s (%s)", engine, type(exc).__name__)
        return {"state": "failed", "problem": "the speech computer can't be reached"}

    def health(self):
        """The worker's own report, or a sentence on why there is none."""
        try:
            result = self._request("health", {}, 6)
            if {"running", "engine", "computer", "log"} <= set(result):
                return result
        except Exception as exc:
            logging.info("no health report from the speech computer (%s)", type(exc).__name__)
        host = urlsplit(self.url).hostname
        try:
            out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, timeout=4)
            peers = json.loads(out.stdout).get("Peer", {}).values()
            peer = next(p for p in peers if host in p["TailscaleIPs"] or host.split(".")[0] == p["DNSName"].split(".")[0])
            if not peer["Online"]:
                return "switched off or not on the private network"
            return "switched on, but its speech program does not answer. It may have been turned off to free the graphics card"
        except Exception:
            return "its speech program does not answer"

    def say(self, text, engine, voice, stop):
        """Speak with one of the larger voice models. Yields pieces of the sentence, each with the text left after it.
        Raises Unavailable, possibly after some pieces. stop is a Stop."""
        # Tried even just after another request failed: hearing can be slow while a voice model loads, and a dead worker shows in 0.15 s
        first, letter, between = WAIT[engine]
        client = None
        try:
            client, response = self._open("say", {"engine": engine, "voice": voice, "text": text}, 1)
            if response.getheader("content-type", "").startswith("application/json"):
                state = json.loads(response.read(10_000))
                raise Unavailable("it is still loading" if state["state"] == "loading" else state["problem"])
            sock = stop.sock = response.fp.raw._sock
            sock.settimeout(first + letter * len(text))
            while not stop.is_set():
                result = json.loads(response.readline(16_000_000) or "null")
                if result == {}:
                    return
                if not result or "error" in result:
                    raise Unavailable("it stopped working")
                yield unpack(result, PIECE | {"left"})
                sock.settimeout(between)
        except (Unavailable, GeneratorExit):
            if not stop.is_set():
                raise
        except socket.timeout:
            raise Unavailable("it is too slow right now")
        except Exception as exc:
            if stop.is_set():
                return
            logging.warning("%s failed (%s)", engine, type(exc).__name__)
            raise Unavailable("the speech computer can't be reached")
        finally:
            if client:
                client.close()


def unpack(result, keys):
    if not isinstance(result, dict) or set(result) != keys:
        raise ValueError("invalid synthesis")
    result["pcm"] = base64.b64decode(result["pcm"], validate=True)
    if not result["pcm"] or len(result["pcm"]) % 2:
        raise ValueError("invalid audio")
    return result
