import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))
from board import COLORS, DIRECTIONS, INSTRUCTIONS, LONGEST, MARKS, PIECES, POINTS, VALUES, BoardStream, shape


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

    def test_style_words_after_the_coordinates(self):
        for mark, item in {
                "circle 250 220 14 fill-gray": ["circle", 250, 220, 14, "", {"fill": "gray"}],
                "circle 60 220 45 Sun fill-yellow": ["circle", 60, 220, 45, "Sun", {"fill": "yellow"}],
                "circle red 60 220 45 fill-blue thick | Red Sun": ["circle", 60, 220, 45, "Red Sun", {"stroke": "red", "fill": "blue", "width": "thick"}],
                "blob 1 1 50 1 25 40 fill-green | Red leaf": ["blob", [1, 1, 50, 1, 25, 40], "Red leaf", {"fill": "green"}],
                "text 40 40 red": ["text", 40, 40, "red"], "text 40 40 A thin line": ["text", 40, 40, "A thin line"]}.items():
            self.assertEqual(shape(mark), item)
        for invalid in ("text 40 40 fill-red", "line 1 1 9 9 | Label", "blob 1 1 50 1 25 40 leaf fill-green"):
            self.assertIsNone(shape(invalid), invalid)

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

    def test_ready_made_pieces(self):
        for mark, item in {
                "show atom | Atom": ["show", {"kind": "atom", "name": "atom", "label": "Atom"}],
                "show string =a 3 teal big | Photon": ["show", {"kind": "string", "name": "a", "label": "Photon", "color": "teal", "size": "big", "numbers": [3]}],
                "show bars 4 7.5 -2 | Sales: May, June, July": ["show", {"kind": "bars", "name": "bars", "label": "Sales: May, June, July", "numbers": [4, 7.5, -2]}],
                "show Quarks": ["show", {"kind": "quark", "name": "quarks"}],
                "show microscope": ["show", {"kind": "card", "name": "microscope", "label": "microscope"}],  # no picture of one, so its name on a card
                "zoom atom | Atom": ["zoom", {"kind": "atom", "name": "atom", "label": "Atom"}, ""],
                "zoom into quark in proton": ["zoom", {"kind": "quark", "name": "quark"}, "proton"],
                "zoom out": ["zoom", "out"],
                "morph apple heart red | Love": ["morph", "apple", {"kind": "heart", "name": "heart", "label": "Love", "color": "red"}],
                "morph a 5 2": ["morph", "a", {"numbers": [5, 2]}],
                "orbit moon earth": ["orbit", "moon", "earth", ""], "link a b | asks": ["link", "a", "b", "asks"], "move rocket moon": ["move", "rocket", "moon", ""],
                "vibrate a": ["vibrate", "a"], "spin a": ["spin", "a"], "pulse a": ["pulse", "a"], "fade a": ["fade", "a"], "clear": ["clear"],
                "title Hidden dimensions": ["title", "Hidden dimensions"], "sketch fox | Fox": ["sketch", {"name": "fox", "label": "Fox"}]}.items():
            self.assertEqual(shape(mark), item, mark)

    def test_malformed_pieces(self):
        for invalid in ("show", "show | Atom", "show a_b", "show ../x", "show constructor()", "show " + "a" * 30, "show atom | " + "Z" * 41, "show atom | <b>", "show bars " + "1 " * (VALUES + 1),
                        "zoom", "zoom | Atom", "zoom quark in pro_ton", "morph", "morph apple", "morph a_b heart", "orbit moon", "orbit moon moon", "orbit moon earth sun", "link a", "vibrate", "vibrate a b",
                        "fade url(#x)", "clear all", "title", "title " + "Z" * 41, "title a | b", "sketch a b", "sketch a.b", "show atom\n", "explode atom"):
            self.assertIsNone(shape(invalid), invalid)
        # Anything odd among the options is left out, never passed on
        self.assertEqual(shape("show atom href=x onload=y 1e9 99999999999 =bad_name #fff"), ["show", {"kind": "atom", "name": "atom"}])
        for mark in ("show __proto__", "show tostring", "show constructor"):
            self.assertIn((shape(mark) or [0, {"kind": "card"}])[1]["kind"], ("card",))

    def test_steps_may_follow_pieces_on_an_empty_board(self):
        kinds = lambda text: [v[0] for k, v in BoardStream().feed(text) if k == "draw"]
        self.assertEqual(kinds("[[show atom]][[step One]][[clear]][[step Two]][[show sun]][[step Three]]"), ["show", "clear", "step", "step"])
        self.assertEqual(kinds("[[step a]]" * 9 + "[[clear]]" + "[[step b]]" * 9), ["step"] * 6 + ["clear"] + ["step"] * 6)
        self.assertEqual(len(kinds("[[clear]][[show atom]]" * 200)), MARKS)

    def test_the_page_knows_every_piece_and_motion(self):
        web = Path(__file__).parent.parent / "web"
        table = (web / "pieces.js").read_text().split("export const PIECES = {")[1].split("\n};")[0]
        self.assertEqual(sorted(PIECES), sorted(re.findall(r"^  (\w+): \{", table, re.M)))
        acts = (web / "stage.js").read_text().split("const acts = {")[1].split("\n  };")[0]
        self.assertEqual(sorted(DIRECTIONS), sorted(re.findall(r"^    (\w+)[:(]", acts, re.M)))
        for kind in DIRECTIONS:
            self.assertIn(f"[[{kind}", INSTRUCTIONS)
        self.assertIn(" ".join(PIECES), INSTRUCTIONS)
        self.assertLess(len(INSTRUCTIONS), 4500)  # it is in every prompt
        for example in re.findall(r"\[\[(.+?)\]\]", INSTRUCTIONS):
            if not re.search(r"PIECE|\b[AB]\b|\bx[12]?\b|\bc?x\b|\.\.\.", example):
                self.assertIsNotNone(shape(example), example)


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
        for mark, sent in ((["line", 0, 0, 40, 20, ""], 1), (["step", "One", ""], 0), (["zoom", {"kind": "atom", "name": "atom"}, ""], 0)):
            talk = server.Talk(AsyncMock(headers={}))
            queue = asyncio.Queue()
            queue.put_nowait(mark)
            voice = asyncio.create_task(talk._voice(0, queue, 0, {}))
            await asyncio.sleep(1)
            self.assertEqual(talk.ws.send_text.call_count, sent)  # steps and pieces still wait
            queue.put_nowait(None)
            await voice
            self.assertEqual(talk.ws.send_text.call_count, 1)

    async def test_interrupted_during_synthesis(self):
        spoken, messages = await self.reply(True)
        self.assertEqual(spoken, ["Here it is.", "Hello."])
        self.assertFalse(any("board" in m for m in messages))


if __name__ == "__main__":
    unittest.main()
