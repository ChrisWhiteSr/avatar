import unittest
from threading import Event
from unittest.mock import Mock

import numpy as np

from remote_speech import RemoteSpeech


class Failover(unittest.TestCase):
    def test_worker_stops_between_turns(self):
        local = Mock(vocabulary="")
        remote = RemoteSpeech(local, "http://localhost")
        remote._request = Mock(side_effect=["ready", ConnectionError()])
        audio = np.zeros(16000, dtype="f")
        self.assertEqual(remote.hear(audio), "ready")
        voice = {"blend": "af_heart", "pitch": .95}
        self.assertIs(remote.speak("Hello", voice), local.speak.return_value)
        local.speak.assert_called_once_with("Hello", voice)
        self.assertIs(remote.hear(audio), local.hear.return_value)
        self.assertEqual(remote._request.call_count, 2)

    def test_slow_worker(self):
        local = Mock(vocabulary="")
        remote = RemoteSpeech(local, "http://localhost")
        gate = Event()
        remote._request = lambda *_: gate.wait(3)
        try:
            self.assertIs(remote.hear(np.zeros(16)), local.hear.return_value)
        finally:
            gate.set()
