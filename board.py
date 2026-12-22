"""Claude's inline whiteboard notation. Only validated data crosses the socket."""
import re

SIZE = 440  # the board is square. Coordinates may have a decimal, so there are 4401 steps each way
MARKS = 160  # in one sketch
POINTS = 40  # in one outline
LONGEST = 600  # characters in one mark, enough for 40 points with decimals
COLORS = "ink gray blue teal green yellow orange red purple pink brown white".split()

INSTRUCTIONS = """You can draw on a whiteboard while speaking. Draw whenever asked, and when a diagram would make a process or spatial idea much clearer. Otherwise just talk.
Always speak a short opening sentence FIRST, ending with a period and space. Then put silent marks immediately BEFORE the words explaining each part. Spread them through the answer, never save them for the end. Only marks inside double brackets are silent. Each answer starts a fresh board.
For pipelines, sequences and timelines use ONLY step marks. Each adds a connected box below the last, automatically laid out. Use up to six, with a short name and optional brief detail. Example:
It takes three stages. [[step Sun | Heat]] Sunlight warms the water. [[step Vapor | Rising water]] It evaporates. [[step Clouds | Cooling]] Higher up, it condenses.
For anything else, sketch on a 440 by 440 board, origin top left, x y pairs, decimals allowed:
[[line x1 y1 x2 y2]] [[arrow x1 y1 x2 y2]] [[box x y width height label]] [[circle cx cy radius label]] [[ellipse cx cy radiusX radiusY label]] [[text cx cy label]]
[[poly x y x y ...]] open corners, [[curve x y x y ...]] open and smooth through the points, [[shape x y x y ... | label]] closed corners, [[blob x y x y ... | label]] closed and smooth. Up to 40 points. Labels are optional except on text.
Style words may follow the mark's name: an outline color, thin or thick, fill-COLOR for solid, soft-COLOR for light shading, bare for no outline. Colors: ink gray blue teal green yellow orange red purple pink brown white. Example: [[blob brown fill-orange 150 200 220 150 290 200 220 260 | Fox]]
Later marks cover earlier ones, so go from background and big shapes to small details. Prefer one blob or shape with many points to a pile of boxes. Shade with bare soft- shapes, add detail with thin lines, and put labels where nothing else is, allowing 12 units of width per letter. Use white text on fill-ink.
Match the detail to the request: a few marks for a quick sketch, 20 to 80 when asked for a detailed drawing (160 at most). Put no more than 3 marks before each short sentence, and keep talking about what you are drawing, so there are no long silences.
Use short plain labels, no markup. Never read the marks aloud or explain the notation.

"""

NUMBER = re.compile(r"\d{1,3}(\.\d{1,2})?", re.ASCII)
STYLES = {**{c: ("stroke", c) for c in COLORS}, **{f"fill-{c}": ("fill", c) for c in COLORS}, **{f"soft-{c}": ("soft", c) for c in COLORS},
          "thin": ("width", "thin"), "thick": ("width", "thick"), "bare": ("stroke", "bare")}
SIZES = {"box": 4, "circle": 3, "ellipse": 4, "line": 4, "arrow": 4, "text": 2}
OUTLINES = {"poly": 2, "curve": 2, "shape": 3, "blob": 3}  # and the fewest points each needs


def number(text):
    """A coordinate on the board, or None."""
    if NUMBER.fullmatch(text) and (n := round(float(text), 1)) <= SIZE:
        return int(n) if n == int(n) else n


def shape(mark):
    """[kind, numbers..., label], or [kind, [numbers], label] for an outline. A style, if any, comes last as a dict of
    names from the lists above. Labels are always plain text."""
    if len(mark) > LONGEST or not mark.isprintable() or any(c in mark for c in "<>[]"):
        return
    kind, _, args = mark.strip().partition(" ")
    if kind == "step":
        name, _, detail = args.partition("|")
        if name.strip() and len(name.strip()) <= 32 and len(detail.strip()) <= 48:
            return [kind, name.strip(), detail.strip()]
        return
    style = {}
    while (word := args.split(maxsplit=1)) and word[0] in STYLES:
        key, value = STYLES[word[0]]
        style[key], args = value, word[1] if len(word) > 1 else ""
    end = [style] if style else []
    if kind in OUTLINES:
        numbers, _, label = args.partition("|")
        points, label = [number(p) for p in numbers.split()], label.strip()
        if None in points or len(points) % 2 or not OUTLINES[kind] <= len(points) // 2 <= POINTS or len(label) > 40:
            return
        if len(set(zip(points[::2], points[1::2]))) < OUTLINES[kind] or label and kind in ("poly", "curve"):
            return
        return [kind, points, label, *end]
    n = SIZES.get(kind)
    if not n:
        return
    parts = args.split(maxsplit=n)
    coords = [number(p) for p in parts[:n]]
    label = parts[n].strip().removeprefix("|").strip() if len(parts) > n else ""
    if len(coords) < n or None in coords or len(label) > 40:
        return
    x, y, *size = coords
    if kind == "box":
        w, h = size
        if not w or not h or x + w > SIZE or y + h > SIZE:
            return
    elif kind == "circle":
        if not 0 < size[0] <= min(x, y, SIZE - x, SIZE - y):
            return
    elif kind == "ellipse":
        if not 0 < size[0] <= min(x, SIZE - x) or not 0 < size[1] <= min(y, SIZE - y):
            return
    elif kind == "text":
        if not label:
            return
    elif label or size == [x, y]:
        return
    return [kind, *coords, label, *end]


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
                    if len(mark) > LONGEST:
                        self.buf = "!" + mark[-1]
                    return
                self.inside, self.buf = False, rest
                if item := shape(mark):
                    flow = item[0] == "step"
                    if self.flow in (None, flow) and self.count < (6 if flow else MARKS):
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
