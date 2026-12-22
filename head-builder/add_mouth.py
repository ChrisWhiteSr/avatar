"""Give a LAM head an inside to its mouth. LAM heads are hollow: open the jaw and you see the back of the head.
Nearly transparent points that no expression moves are reused as a dark cavity, teeth and a tongue.
Usage: python add_mouth.py raw.zip out.zip"""
import json
import struct
import sys
import zipfile

import numpy as np

src, dst = sys.argv[1:3]
Z = zipfile.ZipFile(src)
files = {n: Z.read(n) for n in Z.namelist()}
glb_name = next(n for n in files if n.endswith("skin.glb"))
ply_name = next(n for n in files if n.endswith("offset.ply"))

glb = files[glb_name]
size = struct.unpack("<I", glb[12:16])[0]
doc, blob = json.loads(glb[20:20 + size]), glb[28 + size:]
TYPES = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1"}


def read(view, offset, kind, n):
    return np.frombuffer(blob, TYPES[kind], n, doc["bufferViews"][view].get("byteOffset", 0) + offset)


def vec3(i):
    a = doc["accessors"][i]
    out = np.zeros((a["count"], 3), "<f4")
    if "bufferView" in a:
        out[:] = read(a["bufferView"], a.get("byteOffset", 0), a["componentType"], a["count"] * 3).reshape(-1, 3)
    if s := a.get("sparse"):
        at = read(s["indices"]["bufferView"], s["indices"].get("byteOffset", 0), s["indices"]["componentType"], s["count"])
        out[at] = read(s["values"]["bufferView"], s["values"].get("byteOffset", 0), 5126, s["count"] * 3).reshape(-1, 3)
    return out


mesh = doc["meshes"][0]
prim, names = mesh["primitives"][0], mesh["extras"]["targetNames"]
V = vec3(prim["attributes"]["POSITION"])
morphs = {n: vec3(t["POSITION"]) for n, t in zip(names, prim["targets"])}

ply = files[ply_name]
start = ply.index(b"end_header\n") + 11
props = [line.split()[-1] for line in ply[:start].decode().splitlines() if line.startswith("property")]
G = np.frombuffer(ply[start:], "<f4").reshape(len(V), len(props)).copy()
col = {p: i for i, p in enumerate(props)}
alpha = 1 / (1 + np.exp(-G[:, col["opacity"]]))

MOUTH = [n for n in names if n.startswith(("mouth", "jaw"))]

# Lip edges: open the jaw, then in each narrow column find the widest gap. Its two sides are the inner lips.
drop = -morphs["jawOpen"][:, 1]
mid = (abs(V[:, 0]) < 0.006) & (V[:, 2] > np.percentile(V[:, 2], 90))
line = V[mid & (drop > 0.6 * drop[mid].max()), 1].max()
lips = (abs(V[:, 1] - line) < 0.012) & (V[:, 2] > V[mid & (abs(V[:, 1] - line) < 0.004), 2].max() - 0.03)
opened = V + 0.4 * morphs["jawOpen"]
columns = []
for x in np.arange(-0.03, 0.0301, 0.001):
    c = np.flatnonzero(lips & (abs(V[:, 0] - x) < 0.0016))
    if len(c) < 4:
        continue
    c = c[np.argsort(opened[c, 1])]
    gaps = np.diff(opened[c, 1])
    k = gaps.argmax()
    if gaps[k] > 0.003:
        columns.append((x, c[k + 1], c[k]))
# Keep the run through the middle: past the corners of the mouth the edges jump to some other fold of skin
start_at = min(range(len(columns)), key=lambda i: abs(columns[i][0]))
keep = [start_at]
for way in (1, -1):
    i = start_at
    while 0 <= i + way < len(columns) and np.linalg.norm((V[columns[i + way][1]] - V[columns[i][1]])[1:]) < 0.0025 and abs(columns[i + way][0]) < 0.021:
        i += way
        keep.append(i)
columns = [columns[i] for i in sorted(keep)]
xs = np.array([c[0] for c in columns])
print(f"lips meet at y={line:.4f}; mouth opening from x={xs[0]:.3f} to {xs[-1]:.3f}, {len(xs)} columns")


def edge(side, values):
    """A quantity along one lip edge, smoothed across the mouth."""
    v = np.pad(values[[c[side] for c in columns]], ((2, 2), (0, 0)), mode="edge")
    return sum(v[i:len(v) - 4 + i] * w for i, w in enumerate((0.1, 0.2, 0.4, 0.2, 0.1)))


top, bottom = edge(1, V), edge(2, V)
top[:, 0] = bottom[:, 0] = xs
move = {n: (edge(1, morphs[n]), edge(2, morphs[n])) for n in MOUTH}
new = []  # position, size, colour, movement for each mouth shape

# The cavity hangs between the lip edges, so it is shut when they are. The lower middle is tinted as a tongue.
reach = max(abs(xs[0]), abs(xs[-1]))
for i, x in enumerate(xs):
    for f in np.linspace(-0.06, 1.0, 14):
        p = top[i] * (1 - f) + bottom[i] * f
        p = p - (0, 0, 0.010)
        tongue = np.clip((f - 0.62) / 0.3, 0, 1) * np.clip(1.25 - (x / (0.75 * reach)) ** 2, 0, 1)
        colour = np.array((0.10, 0.035, 0.035)) * (1 - tongue) + np.array((0.40, 0.16, 0.15)) * tongue
        new.append((p, (0.0009, 0.0010, 0.0006), colour, {n: a[i] * (1 - f) + b[i] * f for n, (a, b) in move.items()}))

# Upper teeth stay still while the lips move around them
front = top[len(xs) // 2]
x = 0.0
for w in (0.0076, 0.0058):
    for side in (-1, 1):
        c = side * (x + w / 2)
        for u in (-0.3, -0.1, 0.1, 0.3):
            for v in np.linspace(0, 1, 5):
                px, py = c + u * w, front[1] + 0.0022 - 0.0052 * v
                shade = (1 - 0.75 * (abs(c) / 0.022) ** 1.5) * (0.78 + 0.22 * v)
                new.append(((px, py, front[2] - 0.0065 - (px / 0.027) ** 2 * 0.017), (w * 0.15, 0.0007, 0.0005), np.array((0.72, 0.65, 0.56)) * shade, {}))
    x += w

# Points to reuse: faintest first, moved by no expression, and not in the face
total = sum(np.linalg.norm(m, axis=1) for m in morphs.values())
free = np.flatnonzero((total < 2e-5) & (alpha < 0.08) & (V[:, 2] < front[2] - 0.05))
free = free[np.argsort(alpha[free])]
assert len(free) >= len(new), f"need {len(new)} spare points, found {len(free)}"
for i, (p, sigma, colour, moves) in zip(free, new):
    G[i, :3] = p - V[i]
    G[i, [col[f"f_dc_{k}"] for k in range(3)]] = colour
    G[i, col["opacity"]] = 5.0
    G[i, [col[f"scale_{k}"] for k in range(3)]] = np.log(sigma)
    G[i, [col[f"rot_{k}"] for k in range(4)]] = (1, 0, 0, 0)
    for n, d in moves.items():
        morphs[n][i] = d
files[ply_name] = ply[:start] + G.tobytes()

# Store the changed movements at the end of the GLB, keeping only the points that move
blob = blob[:doc["buffers"][0]["byteLength"]]


def store(data):
    global blob
    blob += b"\0" * (-len(blob) % 4)
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": data.nbytes})
    blob += data.tobytes()
    return len(doc["bufferViews"]) - 1


for n in MOUTH:
    m = morphs[n]
    at = np.flatnonzero(np.abs(m).max(1) > 1e-7).astype("<u4")
    if not len(at):
        continue
    doc["accessors"].append({"componentType": 5126, "count": len(m), "type": "VEC3", "min": m.min(0).tolist(), "max": m.max(0).tolist(),
                             "sparse": {"count": len(at), "indices": {"bufferView": store(at), "componentType": 5125}, "values": {"bufferView": store(m[at])}}})
    prim["targets"][names.index(n)]["POSITION"] = len(doc["accessors"]) - 1
doc["buffers"][0]["byteLength"] = len(blob)
text = json.dumps(doc, separators=(",", ":")).encode()
text += b" " * (-len(text) % 4)
files[glb_name] = (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON") + text
                   + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as out:
    for n, data in files.items():
        out.writestr(n, data)
print(f"added {len(new)} points out of {len(free)} spare")
