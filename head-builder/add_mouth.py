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


# Actual splat centers at neutral pose (mesh vertex + Gaussian offset)
P = V + G[:, :3]
top, bottom = edge(1, P), edge(2, P)
top[:, 0] = bottom[:, 0] = xs
move = {n: (edge(1, morphs[n]), edge(2, morphs[n])) for n in MOUTH}
new = []  # position, size, colour, opacity, movement for each mouth shape

# The raw head has a few near-white points just inside the lower lip, seen as pale bumps when the mouth opens. Shade them like the inside of a lip
rgb = [col[f"f_dc_{k}"] for k in range(3)]
rim = np.stack([np.interp(P[:, 0], xs, bottom[:, k]) for k in (1, 2)], 1)
pale = ((abs(P[:, 0]) < 0.019) & (abs(P[:, 1] - rim[:, 0]) < 0.004) & (P[:, 2] < rim[:, 1] + 0.0008) & (P[:, 2] > rim[:, 1] - 0.012)
        & (drop > 0.5 * drop[columns[len(xs) // 2][2]]) & (G[:, rgb[1]] > 0.7 * G[:, rgb[0]]) & (G[:, rgb[0]] > 0.3))
G[np.ix_(pale, rgb)] = (0.36, 0.14, 0.13)
print(f"shaded {pale.sum()} pale points inside the lower lip")

# The cavity hangs strictly inside the lip edges (f in [0.10, 0.96]) and well behind all lip/teeth splats,
# so static neutral-pose sorting always draws it behind lips & teeth, and forward lip pucker never pushes it through teeth.
reach = max(abs(xs[0]), abs(xs[-1]))
front = top[len(xs) // 2]
for i, x in enumerate(xs):
    if abs(x) > 0.0185:
        continue
    lat = abs(x) / 0.0185
    edge_op = 4.5 * (1 - 0.85 * lat ** 3) + 0.3
    for f in np.linspace(0.10, 0.96, 14):
        p = top[i] * (1 - f) + bottom[i] * f
        # Place cavity behind the teeth arch and deeper toward the back of the mouth
        arch_z = front[2] - 0.0145 - (x / 0.022) ** 2 * 0.012
        # Lower it by 3 mm, 5 at the corners. The camera looks slightly down, and he tilts his head to think, so things this far back appear higher:
        # level with the lips, it showed as dark gaps through the thin lower edge of the moustache
        p = np.array((p[0] * (1 - 0.08 * lat ** 2), p[1] - 0.003 - 0.002 * lat ** 2, min(p[2] - 0.013, arch_z)), "<f4")
        # Smooth, rounded warm tongue in the lower center; darker warm shadow above/behind
        tf = np.clip((f - 0.36 - 0.32 * lat ** 2) / 0.50, 0, 1)
        tf = tf * tf * (3 - 2 * tf)
        tongue = tf * np.exp(-((x / (0.72 * reach)) ** 2))
        depth_shade = 0.68 + 0.32 * f + 0.45 * lat ** 2
        cav_col = np.array((0.18, 0.066, 0.058)) * depth_shade
        tongue_col = np.array((0.33, 0.145, 0.135))
        colour = cav_col * (1 - tongue) + tongue_col * tongue
        # Clamp forward (+Z) cavity motion so mouthPucker/mouthFunnel never push the cavity through static teeth
        moves = {}
        for n, (a, b) in move.items():
            d = (a[i] * (1 - f) + b[i] * f).copy()
            if d[2] > 0:
                d[2] = 0.0
            moves[n] = d
        new.append((p, (0.0009, 0.0009, 0.0006), colour, edge_op, moves))

# Upper teeth stay still while the lips move around them.
# Placed strictly below the translucent moustache band (top <= front[1]+0.0028) and safely behind all lip splats (Z <= 83mm).
x = 0.0
for w, drop_mm in ((0.0074, 0.0010), (0.0054, 0.0006)):
    for side in (-1, 1):
        c = side * (x + w / 2)
        for u in (-0.34, -0.12, 0.12, 0.34):
            # Subtle inter-tooth crevice shading & gentle corner rounding at biting edge
            edge_u = 0.78 if abs(u) > 0.25 else 1.0
            for v in np.linspace(0, 1, 5):
                px = c + u * w
                biting_lift = 0.00035 if (abs(u) > 0.25 and v > 0.8) else 0.0
                top_y = front[1] + 0.0028 - 0.0008 * (abs(px) / 0.013) ** 2
                py = top_y - (top_y - (front[1] - drop_mm + biting_lift)) * v
                pz = front[2] - 0.0115 - (px / 0.023) ** 2 * 0.016
                side_shade = 1 - 0.75 * (abs(px) / 0.019) ** 1.6
                vert_shade = 0.80 + 0.20 * v
                shade = max(0.22, side_shade) * vert_shade * edge_u
                new.append(((px, py, pz), (w * 0.12, 0.00065, 0.00045), np.array((0.75, 0.69, 0.60)) * shade, 4.8, {}))
    x += w

# Points to reuse: faintest first, moved by no expression, in the back of the head (not neck/chest)
total = sum(np.linalg.norm(m, axis=1) for m in morphs.values())
free = np.flatnonzero((total < 2e-5) & (alpha < 0.08) & (V[:, 2] < front[2] - 0.05) & (V[:, 1] > 1.60))
free = free[np.argsort(alpha[free])]
assert len(free) >= len(new), f"need {len(new)} spare points, found {len(free)}"
for i, (p, sigma, colour, op, moves) in zip(free, new):
    G[i, :3] = p - V[i]
    G[i, rgb] = colour
    G[i, col["opacity"]] = op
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
