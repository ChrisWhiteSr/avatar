"""Claude's inline whiteboard notation. Only validated data crosses the socket."""

INSTRUCTIONS = """You can draw on a whiteboard while speaking. Draw whenever asked, and when a diagram would make a process or spatial idea much clearer. Otherwise just talk.
Always speak a short opening sentence FIRST, ending with a period and space. Then put silent marks immediately BEFORE the words explaining each part. Spread them through the answer, never save them for the end. Only marks inside double brackets are silent. Each answer starts a fresh board.
For pipelines, sequences and timelines use ONLY step marks. Each adds a connected box below the last, automatically laid out. Use up to six, with a short name and optional brief detail. Example:
It takes three stages. [[step Sun | Heat]] Sunlight warms the water. [[step Vapor | Rising water]] It evaporates. [[step Clouds | Cooling]] Higher up, it condenses.
For other sketches use these marks instead, on a 440 by 440 board, origin top left, integer coordinates, leave space for labels:
[[box x y width height optional label]] [[circle centerX centerY radius optional label]] [[line x1 y1 x2 y2]] [[arrow x1 y1 x2 y2]] [[text centerX centerY label]]
Use short plain labels, no markup or styling. Never read the marks aloud or explain the notation.

"""


def shape(mark):
    """Coordinates are integers in the board. Labels are always plain text."""
    if not mark.isprintable() or any(c in mark for c in "<>[]"):
        return
    kind, _, args = mark.strip().partition(" ")
    if kind == "step":
        name, _, detail = args.partition("|")
        if name.strip() and len(name.strip()) <= 32 and len(detail.strip()) <= 48:
            return [kind, name.strip(), detail.strip()]
        return
    n = {"box": 4, "circle": 3, "line": 4, "arrow": 4, "text": 2}.get(kind)
    if not n:
        return
    parts = args.split(maxsplit=n)
    if len(parts) < n or not all(p.isascii() and p.isdecimal() and len(p) <= 3 for p in parts[:n]):
        return
    coords = [int(p) for p in parts[:n]]
    label = parts[n].strip() if len(parts) > n else ""
    if max(coords) > 440 or len(label) > 40:
        return
    x, y, *size = coords
    if kind == "box":
        w, h = size
        if not w or not h or x + w > 440 or y + h > 440:
            return
    elif kind == "circle":
        if not 0 < size[0] <= min(x, y, 440 - x, 440 - y):
            return
    elif kind == "text":
        if not label:
            return
    elif label or size == [x, y]:
        return
    return [kind, *coords, label]


class BoardStream:
    """Reserve [[...]] even across deltas. Drop invalid and unfinished marks."""

    def __init__(self):
        self.buf = ""
        self.inside = False
        self.count = 0
        self.flow = None

    def feed(self, delta):
        self.buf += delta
        while self.buf:
            if self.inside:
                mark, end, rest = self.buf.partition("]]")
                if not end:
                    # Bound memory while discarding an oversized mark, keeping a possible closing bracket.
                    if len(mark) > 160:
                        self.buf = "!" + mark[-1]
                    return
                self.inside, self.buf = False, rest
                if len(mark) <= 160 and (item := shape(mark)):
                    flow = item[0] == "step"
                    if self.flow in (None, flow) and self.count < (6 if flow else 32):
                        self.flow = flow
                        self.count += 1
                        yield "draw", item
            else:
                words, start, self.buf = self.buf.partition("[[")
                if not start and words.endswith("["):
                    words, self.buf = words[:-1], "["
                if words:
                    yield "text", words
                if not start:
                    return
                self.inside = True
                yield "boundary", None  # start speaking without waiting for the drawing
