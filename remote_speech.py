"""Optional private worker. Keep both local models warm for immediate failover."""
import base64
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit


class RemoteSpeech:
    def __init__(self, local, url):
        self.local = local
        self.url = url.rstrip("/")
        self.retry_at = 0
        self.working = None  # only changes are logged
        self.pool = ThreadPoolExecutor(2)

    def _request(self, operation, payload):
        token = Path(__file__).with_name("speech.key").read_text().strip()
        if not token:
            raise ValueError("missing speech key")
        url = urlsplit(self.url)
        if url.scheme != "http":
            raise ValueError("expected private HTTP endpoint")
        client = HTTPConnection(url.hostname, url.port, timeout=0.15)
        try:
            client.connect()
            client.sock.settimeout(1)
            client.request("POST", "/" + operation, json.dumps(payload),
                           {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            response = client.getresponse()
            if response.status != 200:
                raise ValueError("worker error")
            result = json.loads(response.read(16_000_000))
        finally:
            client.close()
        if operation == "hear":
            if not isinstance(result, str):
                raise ValueError("invalid transcript")
        else:
            if set(result) != {"pcm", "words", "wtimes", "wdurations", "shapes"}:
                raise ValueError("invalid synthesis")
            result["pcm"] = base64.b64decode(result["pcm"], validate=True)
            if not result["pcm"] or len(result["pcm"]) % 2:
                raise ValueError("invalid audio")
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
                self.retry_at = time.monotonic() + 10
                logging.warning("Speech worker unavailable (%s), using CPU", type(exc).__name__)
                self.working = False
        return getattr(self.local, operation)(*args)

    def hear(self, audio):
        payload = {"audio": base64.b64encode(audio.astype("<f4", copy=False)).decode(),
                   "vocabulary": self.local.vocabulary}
        return self._call("hear", payload, 0.45, audio)

    def speak(self, text, voice):
        return self._call("speak", {"text": text, "voice": voice}, 0.65, text, voice)
