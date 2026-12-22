import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))
from board import COLORS, INSTRUCTIONS, LONGEST, MARKS, POINTS, BoardStream, shape


class Marks(unittest.TestCase):
    def test_packet_boundaries(self):
        reply = "Let's see. [[step Light | Sun]]Water warms. [[step Vapor]]It rises."
        for i in range(len(reply) + 1):
            stream = BoardStream()
            events = [*stream.feed(reply[:i]), *stream.feed(reply[i:])]
            self.assertEqual("".join(v for k, v in events if k == "text"), "Let's see. Water warms. It rises.")
            self.assertEqual([v for k, v in events if k == "draw"], [["step", "Light", "Sun"], ["step", "Vapor", ""]])
        self.assertEqual(list(BoardStream().feed("Start now.[[")), [("text", "Start now."), ("boundary", None)])

    def test_ordinary_words_do_not_wait_for_a_mark(self):
        stream = BoardStream()
        self.assertEqual(list(stream.feed("Right away. ")), [("text", "Right away. ")])
        self.assertEqual(list(stream.feed("See [")), [("text", "See ")])
        self.assertEqual(list(stream.feed("page 1].")), [("text", "[page 1].")])

    def test_invalid_marks_are_silent_and_bounded(self):
        stream = BoardStream()
        events = []
        for c in "ok [[bad]] [[step " + "a" * 10000 + "]][[poly " + "1 2 " * 5000 + "]]yes[[step unfinished":
            events.extend(stream.feed(c))
            self.assertLessEqual(len(stream.buf), LONGEST)
        self.assertEqual("".join(v for k, v in events if k == "text"), "ok  yes")
        self.assertFalse(any(k == "draw" for k, v in events))
        for mark, limit in (("step See", 6), ("circle 100 100 40 Moon", MARKS)):
            events = BoardStream().feed(f"[[{mark}]]" * 300)
            self.assertEqual(sum(k == "draw" for k, _ in events), limit)

    def test_geometry_and_hostile_input(self):
        for invalid in ("step ", "step a\nb", "box 0 0 1 441", "box 400 400 41 20", "line 1 2 1 2",
                        "text 120 80 <script>", "step <img onerror=alert(1)>", "circle 0 0 100",
                        "line 10 20 30 40 red", "text 1 1 " + "Z" * 41, "path M1,2", "use href",
                        "circle NaN 1 1", "arrow 1 -2 3 4", "text 1 3", "box 2 3 0 3"):
            self.assertIsNone(shape(invalid), invalid)
        for mark in ("box 0 0 440 440 Box", "line 0 0 1 1", "arrow 4 4 23 45",
                     "circle 220 220 220", "text 40 40 A & B"):
            self.assertEqual(shape(mark)[0], mark.split()[0])

    def test_outlines_and_styles(self):
        self.assertEqual(shape("curve red thin 0 10.5 20 30.25 440 440"), ["curve", [0, 10.5, 20, 30.2, 440, 440], "", {"stroke": "red", "width": "thin"}])
        self.assertEqual(shape("blob soft-green bare 1 1 50 1 25 40 | Leaf"), ["blob", [1, 1, 50, 1, 25, 40], "Leaf", {"soft": "green", "stroke": "bare"}])
        self.assertEqual(shape("shape 1 1 50 1 25 40"), ["shape", [1, 1, 50, 1, 25, 40], ""])
        self.assertEqual(shape("ellipse fill-ink 220 100 200 50.5 Pond"), ["ellipse", 220, 100, 200, 50.5, "Pond", {"fill": "ink"}])
        self.assertEqual(shape("text red 40 40 red car"), ["text", 40, 40, "red car", {"stroke": "red"}])
        self.assertEqual(shape("box 1 2 3 4 Box"), ["box", 1, 2, 3, 4, "Box"])
        full = " ".join(["439.9"] + ["123.4"] * (2 * POINTS - 1))
        self.assertIsNotNone(shape("poly fill-yellow thick " + full))
        self.assertIsNone(shape(f"poly {full} 1 1"))

    def test_malformed_outlines_and_styles(self):
        for invalid in ("curve 1 1", "curve 5 5 5 5", "poly 1 1 2", "shape 1 1 2 2", "shape 1 1 1 1 2 2", "blob 1 1 2 2 3 441", "poly 1 1 -2 3", "poly 1 1 2e2 3",
                        "poly 1 1 2 3 | label", "poly 1,1 2,3", "shape 1 1 9 1 5 5 Roof", "shape 1 1 9 1 5 5 | " + "Z" * 41, "shape M0 0 L 1 1 2 2",
                        "poly #ff0000 1 1 2 2", "poly url(x) 1 1 2 2", "poly fill-lime 1 1 2 2", "poly fill- 1 1 2 2", "poly red", "blob", "ellipse 10 10 11 5",
                        "ellipse 10 10 0 5", "circle 1.2.3 1 1", "circle 100 100 \u0665", "poly 1.234 1 2 2", "poly " + "1 2 3 4 " * 100, "image 1 1 2 2", "step"):
            self.assertIsNone(shape(invalid), invalid)

    def test_the_page_knows_every_color(self):
        page = (Path(__file__).parent.parent / "web/board.js").read_text()
        for table in ("INK", "FILL"):
            names = page.split(f"const {table} = {{")[1].split("}")[0]
            for color in COLORS:
                self.assertIn(f"{color}: ", names)
        self.assertIn(" ".join(COLORS), INSTRUCTIONS)


class Playback(unittest.IsolatedAsyncioTestCase):
    async def reply(self, interrupt=False):
        import server
        from brain import Brain, StreamEvent

        talk = server.Talk(AsyncMock(headers={}))
        brain = Brain({}, None)
        brain.client, brain.transcript = AsyncMock(), Mock(failed=False)
        speech = []

        async def response():
            for delta in ["Here it is.[", "[step Silent | Board only]]", "Hello. [[bogus]]", " Bye."]:
                yield Mock(spec=StreamEvent, event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": delta}})

        async def speak(turn, text):
            speech.append(text)
            if interrupt and text == "Hello.":
                await talk.stop()
            for word in text.split():
                yield {"pcm": b"12", "words": [word], "left": ""}

        brain.client.receive_response = response
        with (patch.dict(server.brains, {talk.session: brain}), patch.object(talk, "_speak", speak),
              patch.object(server, "get_brain", AsyncMock(return_value=brain))):
            await talk.reply(0, "show me")
        messages = [json.loads(c.args[0]) for c in talk.ws.send_text.call_args_list]
        transcript = "".join(c.args[0] for c in brain.transcript.answer.call_args_list)
        self.assertEqual(transcript, "Here it is.Hello.  Bye.")
        self.assertFalse(any(m["type"] == "looking" for m in messages))
        return speech, messages

    async def test_speech_captions_and_transcript(self):
        spoken, messages = await self.reply()
        self.assertEqual(spoken, ["Here it is.", "Hello.", "Bye."])
        self.assertEqual([w for m in messages for w in m.get("words", [])], "Here it is. Hello. Bye.".split())
        self.assertEqual([(m["text"], m["board"]) for m in messages if "board" in m],
                         [("Hello.", [["step", "Silent", "Board only"]])])

    async def test_trailing_sketch_keeps_turn_and_epoch(self):
        import asyncio
        import server
        talk = server.Talk(AsyncMock(headers={}))
        talk.turn, talk.epoch = 8, 5
        queue = asyncio.Queue()
        item = ["line", 0, 10, 40, 20, ""]
        queue.put_nowait(item)
        queue.put_nowait(None)
        await talk._voice(8, queue, 0, {})
        self.assertEqual(json.loads(talk.ws.send_text.call_args.args[0]),
                         {"type": "draw", "turn": 8, "epoch": 5, "board": [item]})

    async def test_a_dense_drawing_does_not_wait_for_words(self):
        import asyncio
        import server
        talk = server.Talk(AsyncMock(headers={}))
        queue = asyncio.Queue()
        for i in range(14):
            queue.put_nowait(["line", 0, i, 40, 20, ""])
        queue.put_nowait(None)
        await talk._voice(0, queue, 0, {})
        sent = [json.loads(c.args[0])["board"] for c in talk.ws.send_text.call_args_list]
        self.assertEqual([len(b) for b in sent], [6, 6, 2])
        self.assertEqual([m[2] for b in sent for m in b], list(range(14)))

    async def test_a_mark_does_not_wait_long_for_its_words(self):
        import asyncio
        import server
        for mark, sent in ((["line", 0, 0, 40, 20, ""], 1), (["step", "One", ""], 0)):
            talk = server.Talk(AsyncMock(headers={}))
            queue = asyncio.Queue()
            queue.put_nowait(mark)
            voice = asyncio.create_task(talk._voice(0, queue, 0, {}))
            await asyncio.sleep(1)
            self.assertEqual(talk.ws.send_text.call_count, sent)  # steps still wait
            queue.put_nowait(None)
            await voice
            self.assertEqual(talk.ws.send_text.call_count, 1)

    async def test_interrupted_during_synthesis(self):
        spoken, messages = await self.reply(True)
        self.assertEqual(spoken, ["Here it is.", "Hello."])
        self.assertFalse(any("board" in m for m in messages))


if __name__ == "__main__":
    unittest.main()
