"""Claude's inline whiteboard notation. Only validated data crosses the socket."""
import re

SIZE = 440  # the board is square. Coordinates may have a decimal, so there are 4401 steps each way
MARKS = 160  # in one sketch
POINTS = 40  # in one outline
LONGEST = 600  # characters in one mark, enough for 40 points with decimals
COLORS = "ink gray blue teal green yellow orange red purple pink brown white".split()

# Ready-made pieces the page can draw and animate (web/pieces.js), and what can be done with them
PIECES = ("apple atom nucleus proton quark electron string loop dimension tube wave molecule dna cell sun earth moon planet star galaxy blackhole rocket "
          "person people heart brain house tree computer phone database cloud gear bulb book coin lock bars graph pie ball card").split()
ALONE, PAIRS = ("vibrate", "spin", "pulse", "fade"), ("orbit", "move", "link")
VALUES = 8  # numbers for one piece, such as the bars of a chart

INSTRUCTIONS = """You can draw on a whiteboard while speaking. Draw whenever asked, and when a diagram would make a process or spatial idea much clearer. Otherwise just talk.
Always speak ONE short opening sentence FIRST, ending with a period and space, and put the first marks right after it. Then put silent marks immediately BEFORE the words explaining each part, spread through the answer, never saved for the end. Only marks inside double brackets are silent. Each answer starts a fresh board.
For pipelines, sequences and timelines use ONLY step marks. Each adds a connected box below the last. Up to six, with a short name and optional brief detail. Example:
It takes three stages. [[step Sun | Heat]] Sunlight warms the water. [[step Vapor | Rising water]] It evaporates.
To explain anything else, prefer ready-made animated pieces. The app draws them well, places them without overlaps and moves them, so give no coordinates:
[[show PIECE | Label]] adds one next to the others. Pieces: """ + " ".join(PIECES) + """. card is a box holding its label, for a word, formula or anything missing here.
Optional words after the piece: a color, big or small, =name when you need two of a kind, and numbers: waves in a string, loop or wave, electrons in an atom, values for bars, graph and pie. Example: [[show string =a 3 teal | Photon]] [[show bars 4 7 9 | Sales: May, June, July]]
[[zoom PIECE | Label]] dives into the last piece (or: zoom PIECE in OTHER) and finds the new one inside. Great for going smaller or deeper. Naming a piece already shown goes to it, also back to an earlier one. [[zoom out]] goes back one level.
Two or three pieces stand in one straight line in the order shown, as for an eclipse: sun, moon, earth.
[[orbit A B]] A circles B, and B may circle something too. [[move A B]] A travels to B. [[link A B | label]] arrow. [[morph A PIECE | Label]] turns A into something else, [[morph A 5 2]] changes its numbers. [[vibrate A]] [[spin A]] [[pulse A]] draws attention. [[fade A]] removes it. [[title Words]] heading. [[clear]] empties the board for the next idea.
A and B are piece names, or the =name you gave. Atoms, strings, planets and the like move by themselves. Keep at most four pieces on the board, then clear or zoom. One to three marks per sentence, right before the words they show. Example:
Let's shrink. [[show apple | Apple]] Here's an apple. [[zoom atom | Atom]] Inside are atoms. [[clear]] [[show sun big | Sun]] [[show earth]] [[orbit earth sun]] Now the big picture: we circle the sun.
For pictures of particular things, sketch by hand on a 440 by 440 board, origin top left, x y pairs. To put a sketch beside pieces, start it with [[sketch name | Label]].
[[line x1 y1 x2 y2]] [[arrow x1 y1 x2 y2]] [[box x y width height label]] [[circle cx cy radius label]] [[ellipse cx cy radiusX radiusY label]] [[text cx cy label]]
[[poly x y x y ...]] open corners, [[curve x y x y ...]] open and smooth, [[shape x y x y ... | label]] closed corners, [[blob x y x y ... | label]] closed and smooth. Up to 40 points. Labels are optional except on text.
Style words may follow the mark's name: an outline color, thin or thick, fill-COLOR for solid, soft-COLOR for light shading, bare for no outline. Colors: ink gray blue teal green yellow orange red purple pink brown white. Example: [[blob brown fill-orange 150 200 220 150 290 200 220 260 | Fox]]
Later marks cover earlier ones, so go from big shapes to small details. Prefer one blob or shape with many points to a pile of boxes. Shade with bare soft- shapes, and put labels where nothing else is, allowing 12 units of width per letter. Use white text on fill-ink.
Match the detail to the request: a few marks for a quick sketch, 20 to 80 for a detailed drawing (160 at most). Put no more than 3 marks before each short sentence, and keep talking about what you are drawing, so there are no long silences.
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


VALUE = re.compile(r"-?\d{1,7}(\.\d{1,3})?", re.ASCII)
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,23}")


def piece(args, label):
    """What to draw: the kind, and only the options given. A kind the page has no picture for becomes a card with its name."""
    word, *rest = args.lower().split() or [""]
    if not NAME.fullmatch(word):
        return
    kind = word if word in PIECES else word[:-1] if word.endswith("s") and word[:-1] in PIECES else "card"
    out = {"kind": kind, "name": word}
    if label or kind == "card":
        out["label"] = label or word
    for w in rest:
        if w in COLORS:
            out["color"] = w
        elif w in ("big", "small"):
            out["size"] = w
        elif w[0] == "=" and NAME.fullmatch(w[1:]):
            out["name"] = w[1:]
        elif VALUE.fullmatch(w):
            out.setdefault("numbers", []).append(float(w) if "." in w else int(w))
    return out if len(out.get("numbers", [])) <= VALUES else None


def direction(kind, args):
    """A mark about ready-made pieces: [kind, names or piece..., label]. The page works out where things go."""
    args, _, label = (part.strip() for part in args.partition("|"))
    if len(label) > 40:
        return
    names = args.lower().split()
    named = all(NAME.fullmatch(n) for n in names)
    if kind == "clear":
        return [kind] if not args and not label else None
    if kind == "title":
        return [kind, args] if 0 < len(args) <= 40 and not label else None
    if kind == "sketch":
        return [kind, {"name": names[0] if names else "sketch", "label": label}] if named and len(names) < 2 else None
    if kind in ALONE:
        return [kind, names[0]] if len(names) == 1 and named else None
    if kind in PAIRS:
        return [kind, *names, label] if len(names) == 2 and named and names[0] != names[1] else None
    if kind == "morph":
        if not names or not NAME.fullmatch(names[0]):
            return
        same = len(names) > 1 and VALUE.fullmatch(names[1])
        new = piece(" ".join(["same", *names[1:]] if same else names[1:]), label)
        if new and same:
            new = {k: v for k, v in new.items() if k in ("numbers", "color")} | ({"label": label} if label else {})
        return [kind, names[0], new] if new else None
    if kind == "zoom":
        if names == ["out"]:
            return [kind, "out"]
        if names and names[0] in ("in", "into", "to"):
            names = names[1:]
        inside = None
        if len(names) > 2 and names[-2] == "in":
            *names, _, inside = names
        new = piece(" ".join(names), label)
        return [kind, new, inside or ""] if new and (not inside or NAME.fullmatch(inside)) else None
    return [kind, new] if (new := piece(args, label)) else None


DIRECTIONS = {"show", "zoom", "morph", "clear", "title", "sketch", *ALONE, *PAIRS}


def freehand(item):
    """Hand-drawn marks take long to write, so they may appear before their words. Steps and pieces keep to the words."""
    return item[0] != "step" and item[0] not in DIRECTIONS


def styled(text, style):
    """Take style words written after the coordinates out of the text, and return the label left. A bare word like red
    may be the label itself, so it only counts next to a | or a fill- or soft- word."""
    before, bar, label = text.partition("|")
    words = before.split()
    if (bar or any("-" in w for w in words if w in STYLES)) and any(w in STYLES for w in words):
        style.update(STYLES[w] for w in words if w in STYLES)
        words = [w for w in words if w not in STYLES]
        return " ".join([*words, label.strip()]).strip()
    return text.strip().removeprefix("|").strip()


def shape(mark):
    """[kind, numbers..., label], or [kind, [numbers], label] for an outline. A style, if any, comes last as a dict of
    names from the lists above. Labels are always plain text."""
    if len(mark) > LONGEST or not mark.isprintable() or any(c in mark for c in "<>[]"):
        return
    kind, _, args = mark.strip().partition(" ")
    if kind in DIRECTIONS:
        return direction(kind, args)
    if kind == "step":
        name, _, detail = args.partition("|")
        if name.strip() and len(name.strip()) <= 32 and len(detail.strip()) <= 48:
            return [kind, name.strip(), detail.strip()]
        return
    style = {}
    while (word := args.split(maxsplit=1)) and word[0] in STYLES:
        key, value = STYLES[word[0]]
        style[key], args = value, word[1] if len(word) > 1 else ""
    if kind in OUTLINES:
        numbers, _, label = args.partition("|")
        words = numbers.split()
        style.update(STYLES[w] for w in words if w in STYLES)
        points, label = [number(w) for w in words if w not in STYLES], label.strip()
        if None in points or len(points) % 2 or not OUTLINES[kind] <= len(points) // 2 <= POINTS or len(label) > 40:
            return
        if len(set(zip(points[::2], points[1::2]))) < OUTLINES[kind] or label and kind in ("poly", "curve"):
            return
        return [kind, points, label, *([style] if style else [])]
    n = SIZES.get(kind)
    if not n:
        return
    parts = args.split(maxsplit=n)
    coords = [number(p) for p in parts[:n]]
    label = styled(parts[n], style) if len(parts) > n else ""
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
    return [kind, *coords, label, *([style] if style else [])]


class BoardStream:
    """Reserve [[...]] even across deltas. Drop invalid and unfinished marks."""

    def __init__(self):
        self.buf = ""
        self.inside = False
        self.count = self.steps = 0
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
                    if item[0] == "clear":
                        self.flow, self.steps = None, 0  # steps may follow a picture, on an empty board
                    if self.flow in (None, flow) and self.count < MARKS and self.steps < 6:
                        self.flow = None if item[0] == "clear" else flow
                        self.count += 1
                        self.steps += flow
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
